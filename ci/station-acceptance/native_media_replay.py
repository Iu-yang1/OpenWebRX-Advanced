"""Native SSTV recorded-audio acceptance and offline digital voice loopbacks."""
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import threading

import numpy as np
from replay import fetch

CODEC2 = ("drowe67/codec2", "06d4c11e699b0351765f10398abb4f663a984f36")


def sstv(root):
    from pycsdr.modules import Buffer, SstvDecoder
    from pycsdr.types import Format

    wav = root / "sstv.wav"
    report = fetch(("ta2ldv/sstv-decoder", "28a44e4d0b7f70c193d712a2c23ccb629ab68f8f"),
                   "misc/sstv_sample.wav", "fd93f5ed7587bb9970b12f8936ae7bcef175c4ee", wav)
    pcm = subprocess.check_output(["sox", str(wav), "-t", "f32", "-r", "24000", "-c", "1", "-L", "-"], timeout=90)
    pcm += bytes(24000 * 4 * 2)
    source = Buffer(Format.FLOAT, len(pcm) // 4 + 4096)
    sink = Buffer(Format.CHAR, 4 * 1024 * 1024)
    reader = sink.getReader()
    decoder = SstvDecoder(24000, 300000, False)
    decoder.setWriter(sink)
    decoder.setReader(source.getReader())
    received = bytearray()
    complete = threading.Event()
    errors = []

    def collect():
        try:
            while True:
                block = reader.read()
                if block is None:
                    return
                received.extend(block)
                pos = received.find(b"BM")
                if pos >= 0 and len(received) >= pos + 54:
                    width, height = struct.unpack_from("<ii", received, pos + 18)
                    if (width, abs(height)) == (320, 256) and len(received) >= pos + 54 + width * abs(height) * 3:
                        complete.set()
                        return
        except Exception as exc:
            errors.append(str(exc))
            complete.set()

    thread = threading.Thread(target=collect, daemon=True)
    thread.start()
    try:
        source.write(pcm)
        if not complete.wait(60) or errors:
            raise AssertionError(f"SSTV frame incomplete: {len(received)} bytes; {errors}")
        pos = received.find(b"BM")
        mode = received[pos + 6]
        pixels = np.frombuffer(bytes(received[pos + 54:pos + 54 + 320 * 256 * 3]), dtype=np.uint8)
        if mode != 44 or pixels.std() < 5:
            raise AssertionError(f"SSTV expected Martin 1 with nonflat pixels; VIS={mode}")
        report.update(vis=mode, width=320, height=256, pixel_std=float(pixels.std()), boundary="native decoder BMP; no browser")
        return report
    finally:
        reader.stop()
        decoder.stop()
        thread.join(3)


def voice_source(root):
    raw = root / "speech.raw"
    return raw, fetch(CODEC2, "raw/hts1.raw", "3369387e09427b08af1be0b29a5077f4251c0788", raw)


def m17(root):
    raw, report = voice_source(root)
    tx = subprocess.run(["m17-mod", "-S", "N0CALL"], input=raw.read_bytes(), capture_output=True, timeout=60, check=True)
    rx = subprocess.run(["m17-demod", "-l"], input=tx.stdout, capture_output=True, timeout=60, check=True)
    log = rx.stderr.decode(errors="replace")
    print(log[-4000:], flush=True)
    samples = np.frombuffer(rx.stdout, dtype="<i2")
    if not re.search(r"SRC:\s*N0CALL\b", log) or len(samples) < 8000 or samples.std() < 10:
        raise AssertionError("M17 loopback missing expected source callsign or audio")
    report.update(samples=len(samples), rms=float(np.sqrt(np.mean(samples.astype(float)**2))),
                  boundary="offline modulator/decoder loopback, no RF transmission")
    return report


def freedv(root):
    raw, report = voice_source(root)
    tx_source = root / "freedv_tx.c"
    fetch(CODEC2, "src/freedv_tx.c", "4f1325b8d119f3440179983dc7da96808fdf7ea5", tx_source)
    tx = root / "freedv_tx"
    subprocess.run(["cc", "-O2", "-I/usr/include/codec2", str(tx_source), "-lcodec2", "-lm", "-o", str(tx)], check=True, timeout=60)
    modulated = root / "mod.raw"
    subprocess.run([str(tx), "1600", str(raw), str(modulated)], check=True, timeout=60)
    rx = subprocess.run(["freedv_rx", "--verbose", "--squelch", "-100", "1600", "-", "-"],
                        input=modulated.read_bytes(), capture_output=True, timeout=60, check=True)
    log = rx.stderr.decode(errors="replace")
    print(log[-3000:], flush=True)
    samples = np.frombuffer(rx.stdout, dtype="<i2")
    if not re.search(r"sync:\s*1\b", log) or len(samples) < 8000 or samples.std() < 10:
        raise AssertionError("FreeDV 1600 loopback missing modem sync or decoded speech")
    report.update(samples=len(samples), rms=float(np.sqrt(np.mean(samples.astype(float)**2))),
                  boundary="offline Codec2/FreeDV loopback, no RF transmission")
    return report


def rade(root):
    wav = root / "FDV_offair.wav"
    report = fetch(("peterbmarks/radae_decoder", "869759b72e7bb649b8846850ea87ac6b0b6085c0"),
                   "tests/FDV_offair.wav", "90dad4fd0b8e572e236ac287327b8d5f9b077066", wav)
    pcm = subprocess.check_output(["sox", str(wav), "-t", "s16", "-r", "8000",
                                   "-c", "1", "-L", "-"], timeout=60)
    rx = subprocess.run(["webrx_rade_decode"], input=pcm, capture_output=True,
                        timeout=120, check=True)
    log = rx.stderr.decode(errors="replace")
    print(log[-6000:], flush=True)
    samples = np.frombuffer(rx.stdout, dtype="<i2")
    if "Status=Sync" not in log or len(samples) < 8000 or samples.std() < 10:
        raise AssertionError("RADE: no synchronized nonconstant speech output")
    report.update(samples=len(samples), rate=8000, rms=float(np.sqrt(np.mean(samples.astype(float)**2))),
                  sync_acquisitions=log.count("Status=Sync"),
                  boundary="Pinned upstream off-air WAV; native decoder PCM output, no browser")
    return report


def main():
    out = Path(sys.argv[1]).resolve()
    tests = {"sstv": sstv, "m17": m17, "freedv": freedv, "rade": rade}
    report = {}
    for name in sys.argv[2:] or tests:
        try:
            with tempfile.TemporaryDirectory(prefix="media-") as directory:
                report[name] = {"status": "passed", **tests[name](Path(directory))}
        except Exception as exc:
            report[name] = {"status": "failed", "error": str(exc)}
        print(name, json.dumps(report[name]), flush=True)
        out.write_text(json.dumps(report, indent=2) + "\n")
    if any(item["status"] != "passed" for item in report.values()):
        sys.exit(1)


if __name__ == "__main__":
    main()
