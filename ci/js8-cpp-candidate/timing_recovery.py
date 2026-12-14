"""Validate a single bounded JS8-A recovery pass; not enabled in production."""
import json
from pathlib import Path
import re
import sys
import tempfile
import time

import numpy as np
from scipy.io import wavfile
from js8py import Js8

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "station-acceptance"))
from replay import JS8, JS8_FIXTURES, fetch, run


def decode(audio, mode, directory):
    start = time.monotonic()
    out = run(["owrx-js8", "-8", "-b", mode, "-d", "3", "-L", "0", "-H", "5000", str(audio)], directory)
    counts = re.findall(r"<DecodeFinished>\s+(\d+)", out)
    if not counts:
        raise RuntimeError("Decoder did not emit completion marker")
    frames = [Js8().parse_message(line) for line in out.splitlines()
              if len(line) >= 46 and line[:6].isdigit()]
    if len(frames) != int(counts[-1]):
        raise AssertionError("Decoder frame/count mismatch")
    return frames, round(time.monotonic() - start, 3)


def recover(audio, mode, root):
    original, elapsed = decode(audio, mode, root)
    if original or mode != "A":
        return {"original": len(original), "recovered": 0, "seconds": elapsed,
                "messages": [str(frame) for frame in original]}
    rate, samples = wavfile.read(audio)
    if rate != 12000 or samples.ndim != 1 or samples.dtype != np.int16:
        raise ValueError("Recovery expects 12 kHz signed 16-bit mono WAV")
    shift = int(rate * .75)
    shifted = np.zeros_like(samples)
    shifted[shift:] = samples[:-shift]
    directory = root / "timing-retry"
    directory.mkdir()
    candidate = directory / audio.name
    wavfile.write(candidate, rate, shifted)
    frames, retry_elapsed = decode(candidate, mode, directory)
    return {"original": 0, "recovered": len(frames), "seconds": elapsed + retry_elapsed,
            "shift_seconds": .75, "messages": [str(frame) for frame in frames],
            "corrected_dt": [float(frame.dt) - .75 for frame in frames]}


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
