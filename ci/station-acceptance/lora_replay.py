"""Known-answer replay of a published LoRa laboratory RF capture."""
import base64
import json
import hashlib
import shutil
import zipfile
from urllib.error import HTTPError
from pathlib import Path
import sys
import tempfile

import numpy as np
from scipy.signal import resample_poly
from replay import run
from extended_replay import download, json_records

SOURCE = "https://media.githubusercontent.com/media/rpp0/gr-lora-samples/2f7fb9d1040174dc14fcf90002bdea031840523d/00000000_crcon_cr4_sf7.cfile"
SHA256 = "020958423471a9bc680d6a8fdf4d470fe6b09b0071faa84abb66aacedd5e21c0"
ARCHIVE = "https://research.edm.uhasselt.be/~probyns/lora/gr-lora-samples.zip"


def acquire(root, path):
    try:
        return download(SOURCE, path, SHA256)
    except HTTPError as exc:
        if exc.code not in (403, 404):
            raise
        return acquire_archive(root, path)


def acquire_archive(root, path):
    archive = root / "upstream.zip"
    report = download(ARCHIVE, archive)
    with zipfile.ZipFile(archive) as z:
        members = [m for m in z.infolist()
                   if Path(m.filename).name == "00000000_crcon_cr4_sf7.cfile"]
        if len(members) != 1 or members[0].file_size != 134201184:
            raise ValueError("Unexpected LoRa archive fixture")
        with z.open(members[0]) as source, path.open("wb") as target:
            shutil.copyfileobj(source, target)
    with path.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    if digest != SHA256:
        raise ValueError("LoRa archive member does not match pinned LFS SHA256")
    return {"source": ARCHIVE, "archive_sha256": report["sha256"],
            "sha256": digest, "bytes": path.stat().st_size}



def replay(root):
    path = root / "lora.cfile"
    report = acquire(root, path)
    source_rate = 10000000
    # Upstream documents 866 MHz capture LO, 868.1 MHz signal, 10 MS/s.
    # Complex float32 GNU Radio file; shift to the receiver's centre before decimation.
    samples = np.fromfile(path, dtype="<c8")
    if samples.size * 8 != 134201184 or not np.isfinite(samples).all():
        raise ValueError("Invalid published LoRa capture")
    phase = np.arange(samples.size, dtype=np.float64) * (-2*np.pi*2100000/source_rate)
    samples *= np.exp(1j*phase).astype(np.complex64)
    iq = resample_poly(samples, 1, 10).astype("<c8")
    output = run(["lorarx", "-i", "/dev/stdin", "-r", "1000000", "-f", "f32",
                  "-v", "-N", "-Q", "-H", "-b", "7", "-s", "7", "-s", "-7",
                  "-j", "/dev/stdout"], root, iq.tobytes())
    frames = json_records(output, "payload")
    matches = [frame for frame in frames if frame.get("crc") == 1 and frame.get("sf") == 7
               and base64.b64decode(frame["payload"]) == bytes(4)]
    if not matches:
        print(output[-3000:], flush=True)
        raise AssertionError("LoRa: expected CRC-valid four-zero-byte payload absent")
    report.update(decoded=len(frames), matched=len(matches), input_rate=1000000,
                  boundary="Published laboratory RF capture, LoRa PHY only; no Meshtastic/APRS application parsing")
    return report


def main():
    target = Path(sys.argv[1]).resolve()
    result = {"status": "failed"}
    try:
        with tempfile.TemporaryDirectory(prefix="lora-replay-") as tmp:
            result.update(replay(Path(tmp)))
        result["status"] = "passed"
    except Exception as exc:
        result["error"] = str(exc)
        raise
    finally:
        target.write_text(json.dumps(result, indent=2)+"\n")
        print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
