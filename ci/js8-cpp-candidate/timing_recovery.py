"""Validate the production JS8-A recovery implementation on pinned recordings."""
import json
from pathlib import Path
import sys
import tempfile
import time

import numpy as np
from scipy.io import wavfile
from js8py import Js8

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "station-acceptance"))
from replay import JS8, JS8_FIXTURES, fetch
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from owrx.js8decoder import decode_js8, split_timing_recovery


def recover(audio, mode, root):
    start = time.monotonic()
    lines = decode_js8(audio, mode, 3, root)
    frames = [(Js8().parse_message(raw.decode()), shift)
              for raw, shift in map(split_timing_recovery, lines)]
    return {"original": sum(not shift for _, shift in frames),
            "recovered": sum(bool(shift) for _, shift in frames),
            "seconds": round(time.monotonic() - start, 3),
            "messages": [str(frame) for frame, _ in frames],
            "corrected_dt": [float(frame.dt) - shift for frame, shift in frames if shift]}


def main():
    output = Path(sys.argv[1]).resolve()
    reports = []
    expected = {"A_1_4.wav": 5, "A_2_1.wav": 1, "A_2_3.wav": 3,
                "A_2_6.wav": 6, "A_2_9.wav": 9, "E_1_1.wav": 1}
    with tempfile.TemporaryDirectory(prefix="js8-recovery-") as temp:
        root = Path(temp)
        for name, blob in JS8_FIXTURES:
            case = root / name
            case.mkdir()
            audio = case / "261214_000000.wav"
            fixture = fetch(JS8, "media/tests/" + name, blob, audio)
            result = recover(audio, name[0], case)
            result.update(fixture=fixture, name=name, expected=expected[name])
            reports.append(result)
            output.write_text(json.dumps(reports, indent=2) + "\n")
            print(json.dumps(result), flush=True)
        for name, samples in (
            ("silence", np.zeros(180000, dtype=np.int16)),
            ("seeded-noise", np.random.default_rng(416).integers(-100, 101, 180000, dtype=np.int16)),
        ):
            case = root / name
            case.mkdir()
            audio = case / "261214_000000.wav"
            wavfile.write(audio, 12000, samples)
            result = recover(audio, "A", case)
            result.update(name=name, expected=0)
            reports.append(result)
            output.write_text(json.dumps(reports, indent=2) + "\n")
            print(json.dumps(result), flush=True)
    assert all(r["original"] + r["recovered"] == r["expected"] for r in reports)
    missing = next(r for r in reports if r["name"] == "A_2_1.wav")
    assert missing["original"] == 0 and missing["recovered"] == 1
    assert missing["messages"] == ["MSG ID 416"]


if __name__ == "__main__":
    main()
