"""Pinned upstream known-answer recordings; no claims about live RF sensitivity."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import urllib.request

JS8 = ("js8call/js8call", "df7522c062d0aacd7c135c2735365964fce35994")
ACARS = ("luarvique/acarsdec", "dfd62e2c1a3c12866c9bb5d8c51437a5589dbb9d")
POCSAG = ("luarvique/multimon-ng", "b5a9515a91c0163314566e486458ff9900f3e59b")
JS8_FIXTURES = [
    ("A_1_4.wav", "69363b1f7fc899d07de67b6ccd8b98697f1504a6"),
    ("A_2_1.wav", "d986a4e5a9cc654dffbfadae73ec35cc9cea1d83"),
    ("A_2_3.wav", "c6a98609407ec8129838d356e4cf47b7c7e195b1"),
    ("A_2_6.wav", "8c694e51789bb15df05bef7248fc4bae803f1317"),
    ("A_2_9.wav", "0b853e4d04869ce5f842f327dbc4d01a2abc8dae"),
    ("E_1_1.wav", "411ccee88831598faefdede9693f8f39e92ef46c"),
]
POCSAG_FIXTURES = [
    (512, "744998fc74eaceb766ae8c64ac08b2b864dc7133", 273040),
    (1200, "4367edd6114a4f95acde44c75aa8c242046718cb", 273040),
    (2400, "5ac52429bab442b6fe8026f17bed254677ee5397", 1022869),
]


def fetch(source, path, blob, target):
    repo, commit = source
    url = f"https://raw.githubusercontent.com/{repo}/{commit}/{path}"
    with urllib.request.urlopen(url, timeout=60) as response:
        data = response.read()
    actual = hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
    if actual != blob:
        raise ValueError(f"Unexpected fixture blob: {path}: {actual}")
    target.write_bytes(data)
    return {"source": url, "git_blob": blob, "sha256": hashlib.sha256(data).hexdigest()}


def run(args, directory, input_data=None):
    env = {**os.environ, "OMP_NUM_THREADS": "2"}
    env.pop("DISPLAY", None)
    result = subprocess.run(args, cwd=directory, input=input_data,
                            capture_output=True, timeout=120, env=env)
    if result.returncode:
        raise RuntimeError(f"{args[0]} exited {result.returncode}: {result.stderr.decode(errors='replace')[-2000:]}")
    return result.stdout.decode(errors="replace")


def js8(root):
    from js8py import Js8
    reports = []
    for name, blob in JS8_FIXTURES:
        mode, depth, expected = Path(name).stem.split("_")
        audio = root / "261214_000000.wav"
        report = fetch(JS8, "media/tests/" + name, blob, audio)
        # A timestamp-compatible filename mirrors AudioChopper output.
        case = root / name.removesuffix(".wav")
        case.mkdir()
        out = run(["owrx-js8", "--js8", "-b", mode, "-d", depth, str(audio)], case)
        matches = re.findall(r"<DecodeFinished>\s+(\d+)", out)
        decoded = int(matches[-1]) if matches else None
        frames = []
        for line in out.splitlines():
            line = line.rstrip()
            if not line or line.lstrip().startswith(("<Decode", "EOF")):
                continue
            try:
                frame = Js8().parse_message(line)
                if frame is not None:
                    frames.append(frame)
            except (ValueError, TypeError, IndexError, AttributeError):
                continue
        status = "passed" if decoded == int(expected) and len(frames) == decoded else "failed"
        report.update(mode=mode, depth=int(depth), expected=int(expected),
                      decoded=decoded, parsed=len(frames), status=status)
        reports.append(report)
        print("JS8", name, status, "expected", expected, "decoded", decoded, "parsed", len(frames), flush=True)
        if status == "failed":
            print("JS8 decoder diagnostic:", out[-3000:], flush=True)
            # Compare configured production depth 3 and depth 1 separately;
            # never convert the upstream known-answer failure into a pass.
            report["diagnostic_depths"] = {}
            for alternative in ("1", "3"):
                probe = case / ("depth-" + alternative)
                probe.mkdir()
                trial = run(["owrx-js8", "--js8", "-b", mode, "-d", alternative, str(audio)], probe)
                found = re.findall(r"<DecodeFinished>\s+(\d+)", trial)
                report["diagnostic_depths"][alternative] = int(found[-1]) if found else None
            print("JS8 depth comparison", name, report["diagnostic_depths"], flush=True)
    return reports


def acars(root):
    audio = root / "acars.wav"
    report = fetch(ACARS, "test.wav", "70ca7c623f1bffd21c93fa03bea19e757cff1cf4", audio)
    # Production AcarsDemodulator uses 12 kHz mono float PCM (48,000 bytes/s).
    pcm = subprocess.check_output(["sox", str(audio), "-t", "f32", "-r", "12000",
                                   "-c", "1", "-L", "-"], timeout=60)
    out = run(["acarsdec", "--sndfile", "/dev/stdin,subtype=6",
               "--output", "json:file"], root, pcm)
    frames = []
    for line in out.splitlines():
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict) and "label" in item:
            frames.append(item)
    if not frames:
        raise AssertionError("No ACARS JSON frames from recorded audio")
    report["decoded"] = len(frames)
    print("ACARS", len(frames), "JSON frames", flush=True)
    return report


def pocsag(root):
    reports = []
    for baud, blob, address in POCSAG_FIXTURES:
        name = f"POCSAG_sample_-_{baud}_bps.flac"
        audio = root / name
        report = fetch(POCSAG, "test/samples/" + name, blob, audio)
        pcm = subprocess.check_output(["sox", str(audio), "-t", "s16", "-r", "22050",
                                       "-c", "1", "-L", "-"], timeout=60)
        out = run(["multimon-ng", "-t", "raw", "-a", f"POCSAG{baud}", "-"], root, pcm)
        if not re.search(r"Address:\s*" + str(address) + r"\b", out):
            raise AssertionError(f"POCSAG{baud}: upstream expected address absent")
        report.update(baud=baud, expected_address=address)
        reports.append(report)
        print("POCSAG", baud, "known address matched", flush=True)
    return reports


def main():
    output = Path(sys.argv[1]).resolve()
    report = {}
    for name, test in (("js8", js8), ("acars", acars), ("pocsag", pocsag)):
        try:
            with tempfile.TemporaryDirectory(prefix="owrx-replay-") as tmp:
                fixtures = test(Path(tmp))
                failed = isinstance(fixtures, list) and any(x.get("status") == "failed" for x in fixtures)
                report[name] = {"status": "failed" if failed else "passed", "fixtures": fixtures}
        except Exception as exc:
            report[name] = {"status": "failed", "error": str(exc)}
            print(name, "FAILED:", exc, flush=True)
        output.write_text(json.dumps(report, indent=2) + "\n")
    if any(x["status"] != "passed" for x in report.values()):
        sys.exit(1)


if __name__ == "__main__":
    main()
