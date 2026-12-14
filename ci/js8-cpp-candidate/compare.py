"""Compare all upstream legacy fixtures with the experimental C++ core."""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from js8py import Js8

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "station-acceptance"))
from replay import JS8, JS8_FIXTURES, fetch, run

EXTRA = [
    ("A_2_5.wav", "69363b1f7fc899d07de67b6ccd8b98697f1504a6"),
    ("A_3_3.wav", "c6a98609407ec8129838d356e4cf47b7c7e195b1"),
    ("E_2_1.wav", "411ccee88831598faefdede9693f8f39e92ef46c"),
]


def result(output):
    counts = re.findall(r"<DecodeFinished>\s+(\d+)", output)
    if not counts:
        raise AssertionError("Missing decoder completion")
    parsed = []
    for line in output.splitlines():
        if len(line) >= 46 and line[:6].isdigit():
            parsed.append(str(Js8().parse_message(line)))
    return {"decoded": int(counts[-1]), "parsed": len(parsed)}


def main():
    binary = str(Path(sys.argv[1]).resolve())
    out = Path(sys.argv[2]).resolve()
    reports = []
    with tempfile.TemporaryDirectory(prefix="js8-compare-") as tmp:
        root = Path(tmp)
        for name, blob in JS8_FIXTURES + EXTRA:
            mode, depth, expected = Path(name).stem.split("_")
            case = root / Path(name).stem
            case.mkdir()
            audio = case / "261214_000000.wav"
            report = fetch(JS8, "media/tests/" + name, blob, audio)
            report.update(fixture=name, mode=mode, depth=int(depth), expected=int(expected))
            for engine, command in (
                ("legacy", ["owrx-js8", "-8", "-b", mode, "-d", depth, str(audio)]),
                ("legacy_depth3", ["owrx-js8", "-8", "-b", mode, "-d", "3", str(audio)]),
                ("legacy_wide", ["owrx-js8", "-8", "-b", mode, "-d", "3", "-L", "0", "-H", "5000", str(audio)]),
                ("cpp", [binary, mode, str(audio)]),
            ):
                try:
                    directory = case / engine
                    directory.mkdir()
                    output = run(command, directory)
                    report[engine] = result(output)
                except Exception as exc:
                    report[engine] = {"error": str(exc)}
            print(json.dumps(report), flush=True)
            reports.append(report)
            out.write_text(json.dumps(reports, indent=2)+"\n")
    # Modern upstream has no configurable legacy depth. Compare the maximum
    # original expected count for each distinct recording, never a weaker value.
    for item in reports:
        expected = max(x["expected"] for x in reports if x["git_blob"] == item["git_blob"])
        cpp = item["cpp"]
        if cpp.get("decoded", -1) < expected or cpp.get("parsed") != cpp.get("decoded"):
            sys.exit(1)


if __name__ == "__main__":
    main()
