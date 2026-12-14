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


def js8_frames(lines):
    from js8py import Js8
    frames = []
    for line in lines:
        line = line.rstrip()
        if not line or line.lstrip().startswith(("<Decode", "EOF")):
            continue
        try:
            frame = Js8().parse_message(line)
            if frame is not None:
                frames.append(str(frame))
        except (ValueError, TypeError, IndexError, AttributeError):
            continue
    return frames


def js8(root):
    from js8py import Js8
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from owrx.js8decoder import decode_js8, split_timing_recovery

    reports = []
    # Production depth 3 also decodes a fifth message in A_1_4.
    # Keep the filename's depth-1 expected count as a separate baseline.
    production_expected = {"A_1_4.wav": 5, "A_2_1.wav": 1, "A_2_3.wav": 3,
                           "A_2_6.wav": 6, "A_2_9.wav": 9, "E_1_1.wav": 1}
    for name, blob in JS8_FIXTURES:
        mode, depth, expected = Path(name).stem.split("_")
        case = root / name.removesuffix(".wav")
        case.mkdir()
        audio = case / "261214_000000.wav"
        report = fetch(JS8, "media/tests/" + name, blob, audio)
        baseline = case / "baseline"
        baseline.mkdir()
        out = run(["owrx-js8", "--js8", "-b", mode, "-d", depth, str(audio)], baseline)
        matches = re.findall(r"<DecodeFinished>\s+(\d+)", out)
        decoded = int(matches[-1]) if matches else None
        raw_frames = js8_frames(out.splitlines())
        report["raw_baseline"] = {
            "depth": int(depth), "expected": int(expected), "decoded": decoded,
            "parsed": len(raw_frames), "messages": raw_frames,
            "status": "passed" if decoded == int(expected) == len(raw_frames) else "failed"
        }
        lines = decode_js8(audio, mode, 3, case)
        frames = [(Js8().parse_message(raw.decode()), shift)
                  for raw, shift in map(split_timing_recovery, lines)]
        messages = [str(frame) for frame, _ in frames if frame is not None]
        recovered = sum(bool(shift) for _, shift in frames)
        passed = len(lines) == len(messages) == production_expected[name]
        if name == "A_2_1.wav":
            passed = passed and recovered == 1 and messages == ["MSG ID 416"]
        report.update(mode=mode, depth=3, expected=production_expected[name],
                      decoded=len(lines), parsed=len(messages), recovered=recovered,
                      messages=messages, status="passed" if passed else "failed")
        reports.append(report)
        print("JS8", name, json.dumps(report), flush=True)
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
