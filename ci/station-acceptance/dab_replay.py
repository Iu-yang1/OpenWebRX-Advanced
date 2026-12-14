"""Replay the public SDRangel BBC DAB multiplex IQ through the native DAB chain."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from urllib.error import HTTPError

import numpy as np
from scipy.io import wavfile
from extended_replay import download
from voice_sonde_replay import collect, decode_metadata

SOURCE = "https://www.sdrangel.org/iq/dab.zip"
MIRROR = "https://github.com/williamyang98/DAB-Radio/releases/download/raw-iq-data/uk_baseband_dab_sdrangel.zip"
RATE = 2048000


def capture(root):
    archive = root / "dab.zip"
    try:
        report = download(MIRROR, archive)
    except HTTPError as exc:
        print(f"DAB mirror unavailable: {exc}", flush=True)
        report = download(SOURCE, archive)
    with zipfile.ZipFile(archive) as z:
        entries = [entry for entry in z.infolist() if entry.filename.lower().endswith((".wav", ".raw"))
                   and not entry.filename.startswith("__MACOSX")]
        if len(entries) != 1 or entries[0].file_size > 2_000_000_000:
            raise ValueError("Unexpected SDRangel capture archive")
        path = root / Path(entries[0].filename).name
        with z.open(entries[0]) as source, path.open("wb") as sink:
            import shutil
            shutil.copyfileobj(source, sink)
    if path.suffix.lower() == ".raw":
        # The mirror release documents unsigned 8-bit interleaved RTL-SDR IQ.
        rate = RATE
        raw = np.memmap(path, dtype=np.uint8, mode="r").reshape(-1, 2)
    else:
        rate, raw = wavfile.read(path, mmap=True)
    if rate != RATE or raw.ndim != 2 or raw.shape[1] != 2 or raw.dtype not in (np.int16, np.uint8):
        raise ValueError(f"Unexpected DAB input: {rate}, {raw.shape}, {raw.dtype}")
    report.update(source_rate=rate, complex_samples=len(raw), fixture_pin="First-run SHA256 recorded; subsequent pin required")
    return raw, report


def native_eti(raw):
    from csdr.chain import Chain
    from csdr.chain.dablin import MetaProcessor
    from csdreti.modules import EtiDecoder
    from pycsdr.modules import Buffer, Shift
    from pycsdr.types import Format

    shift = Shift(0)
    decoder = EtiDecoder()
    chain = Chain([shift, decoder])
    # Match the production DAB chain's larger internal IQ buffer.
    chain._connect(shift, decoder, Buffer(Format.COMPLEX_FLOAT, 2097152))
    source = Buffer(Format.COMPLEX_FLOAT, 2097152)
    sink = Buffer(Format.CHAR, 4*1024*1024)
    metadata = Buffer(Format.CHAR, 1024*1024)
    feedback = MetaProcessor(shift)
    decoder.setMetaWriter(metadata)
    feedback.setReader(metadata.getReader())
    forwarded = Buffer(Format.CHAR, 1024*1024)
    feedback.setWriter(forwarded)
    chain.setWriter(sink)
    chain.setReader(source.getReader())
    eti, raw_meta = bytearray(), bytearray()
    out, meta = sink.getReader(), forwarded.getReader()
    threads = [threading.Thread(target=collect, args=(out, eti), daemon=True),
               threading.Thread(target=collect, args=(meta, raw_meta), daemon=True)]
    for thread in threads:
        thread.start()
    try:
        start = time.monotonic()
        # Cap one run at 45 seconds of the actual recording.
        limit = min(len(raw), RATE*45)
        for pos in range(0, limit, RATE//16):
            end = min(pos+RATE//16, limit)
            samples = raw[pos:end].astype(np.float32)
            if raw.dtype == np.uint8:
                samples = (samples - 127.5) / 128
            else:
                samples /= 32768
            source.write(samples.astype("<f4").tobytes())
            time.sleep(max(0, start+end/RATE-time.monotonic()))
        time.sleep(2)
    finally:
        out.stop()
        meta.stop()
        feedback.stop()
        chain.stop()
        for thread in threads:
            thread.join(3)
    return bytes(eti), decode_metadata(raw_meta)


def verify_audio(root, eti, records):
    labels = [str(item["ensemble_label"]) for item in records if "ensemble_label" in item]
    programmes = {}
    for record in records:
        programmes.update(record.get("programmes", {}))
    if not any("BBC" in label.upper() for label in labels) or not programmes:
        raise AssertionError(f"DAB: expected BBC ensemble metadata absent: {labels}, {programmes}")
    if len(eti) < 6144*20:
        raise AssertionError(f"DAB: insufficient ETI output: {len(eti)} bytes")
    # DABlin selects actual decoded service IDs, never inventing metadata.
    for service, label in sorted(programmes.items()):
        result = subprocess.run(["dablin", "-p", "-s", hex(int(service))],
                                input=eti, capture_output=True, timeout=90, cwd=root)
        pcm = np.frombuffer(result.stdout[:len(result.stdout)//2*2], dtype="<i2")
        if result.returncode == 0 and len(pcm) >= 48000 and pcm.std() > 10:
            return {"ensemble_labels": labels, "programmes": programmes, "service": int(service),
                    "service_label": label, "pcm_samples": len(pcm), "eti_bytes": len(eti)}
    raise AssertionError("DAB: decoded ensemble but no service produced valid PCM")


def main():
    target = Path(sys.argv[1]).resolve()
    report = {"status": "failed"}
    try:
        with tempfile.TemporaryDirectory(prefix="dab-replay-") as tmp:
            root = Path(tmp)
            raw, fixture = capture(root)
            report.update(fixture)
            eti, records = native_eti(raw)
            report.update(eti_bytes=len(eti), metadata_records=len(records))
            report.update(verify_audio(root, eti, records))
        report["status"] = "passed"
    except Exception as exc:
        report["error"] = str(exc)
        raise
    finally:
        target.write_text(json.dumps(report, indent=2)+"\n")
        print(json.dumps(report), flush=True)


if __name__ == "__main__":
    main()
