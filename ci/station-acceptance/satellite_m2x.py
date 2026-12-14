"""Independent modern Meteor-M2-4 72 ksym/s OQPSK software loopback.

No transmitter or SDR device is opened; input is synthetic, not off-air RF.
"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np
from PIL import Image

from satellite_replay import iq_wav

ENCODER_REV = "3a0a2f5e0478ae4a1641cf944b9f07012777bd81"


def fixture(root):
    x = np.arange(1568)[None, :]
    y = np.arange(256)[:, None]
    # Distinct horizontal patterns permit checking channel identity after JPEG,
    # convolutional coding, NRZ-M, OQPSK, and Reed-Solomon correction.
    profiles = [128 + 80*np.sin(2*np.pi*x/period) + 12*np.cos(2*np.pi*y/64)
                for period in (392, 224, 112)]
    pixels = np.stack(profiles, axis=2).astype(np.uint8)
    path = root / "pattern.png"
    Image.fromarray(pixels).save(path)
    return path, pixels


def verify_channels(output, pixels):
    channels = {}
    for channel in range(1, 4):
        path = output / "MSU-MR" / f"MSU-MR-{channel}.png"
        with Image.open(path) as image:
            data = np.asarray(image, dtype=np.float64)
            if data.ndim != 2 or image.width != 1568 or image.height < 128:
                raise AssertionError(f"Invalid M2-x channel {channel}: {image.size}")
            rows = data[np.std(data, axis=1) > 1]
            if len(rows) < 128:
                raise AssertionError(f"Insufficient nonconstant rows in channel {channel}")
            recovered = rows.mean(axis=0)
            expected = pixels[:, :, channel - 1].mean(axis=0)
            corr = float(np.corrcoef(recovered, expected)[0, 1])
            if not np.isfinite(corr) or corr < 0.85:
                raise AssertionError(f"M2-x channel {channel} horizontal correlation {corr}")
            channels[str(channel)] = {"width": image.width, "height": image.height,
                                      "correlation": corr, "valid_rows": len(rows)}
    return channels


def replay(root, encoder, report):
    pattern, pixels = fixture(root)
    wav = root / "synthetic.wav"
    reference = root / "encoder.cadu"
    subprocess.run([str(encoder / "target/release/lrpt-encoder"), str(pattern), "--rgb",
                    "-r", "3", "-o", str(wav), "--dump-cadu-stream", str(reference)],
                   cwd=root, check=True, timeout=120)
    iq = root / "synthetic.cf32"
    # The exact receiver's 150 kS/s selector output for 72 ksym/s mode.
    report["iq"] = iq_wav(wav, iq, 150000)
    report["encoder_frames"] = reference.stat().st_size // 1024
    with iq.open("rb") as stream:
        report["iq_sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
    output = root / "output"
    output.mkdir()
    (root / "settings.json").write_text(json.dumps({
        "satdump_general": {"auto_process_products": {"value": False}}
    }))
    subprocess.run(["satdump", "meteor_m2-x_lrpt", "baseband", str(iq), str(output),
                    "--samplerate", "150000", "--baseband_format", "cf32",
                    "--satellite_number", "M2-4"], cwd=root, check=True, timeout=180)
    report["cadu_bytes"] = sum(p.stat().st_size for p in output.rglob("*.cadu"))
    if report["cadu_bytes"] < 32*1024 or report["cadu_bytes"] % 1024:
        raise AssertionError("M2-x did not recover sufficient whole CADUs")
    report["channels"] = verify_channels(output, pixels)


def main():
    encoder = Path(sys.argv[1]).resolve()
    target = Path(sys.argv[2]).resolve()
    revision = subprocess.check_output(["git", "-C", str(encoder), "rev-parse", "HEAD"], text=True).strip()
    if revision != ENCODER_REV:
        raise ValueError("Unexpected encoder source")
    report = {"status": "failed", "encoder_revision": revision,
              "cargo_lock_sha256": hashlib.sha256((encoder / "Cargo.lock").read_bytes()).hexdigest(),
              "boundary": "Independent synthetic 72 ksym/s OQPSK; not real satellite RF or 80k"}
    try:
        with tempfile.TemporaryDirectory(prefix="m2x-loopback-") as tmp:
            replay(Path(tmp), encoder, report)
        report["status"] = "passed"
    except Exception as exc:
        report["error"] = str(exc)
        raise
    finally:
        target.write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps(report), flush=True)


if __name__ == "__main__":
    main()
