"""Recorded digital voice discriminator audio and radiosonde input validation."""
import contextlib
import io
import json
from pathlib import Path
import pickle
import subprocess
import sys
import tempfile
import threading
import time

import numpy as np
from scipy.signal import resample_poly
from scipy.io import wavfile
from replay import fetch, run

DSD = ("f4exb/dsdcc", "f27b32d2df131ae3a376fe72d3fb880ae1f9ede1")
RS = ("rs1729/RS", "a69621005be4ffc174ca7ae172c9183661097f2a")
VOICE = {
    "dmr": ("dmr_it_8.dis", "50fa80868304d2f4a25a6b0bdf8b9e0905c30367"),
    "dstar": ("dstar_f1zil_1.dis", "e03879e7ddcffb3d31269d4832cddc1d84e4ed65"),
    "ysf": ("ysf_f5zoo.dis", "d19503f606cfc098996ca3f59fbb214ef78bd1b9"),
}


@contextlib.contextmanager
def codecserver(root):
    path = root / "codec.sock"
    config = root / "codecserver.conf"
    config.write_text(f"[server:unixdomainsockets]\nsocket={path}\n\n[device:softmbe]\ndriver=softmbe\n")
    with (root / "codec.log").open("w+b") as log:
        proc = subprocess.Popen(["codecserver", "-c", str(config)], stdout=log, stderr=log)
        try:
            end = time.monotonic() + 10
            while not path.is_socket() and proc.poll() is None and time.monotonic() < end:
                time.sleep(.1)
            if not path.is_socket():
                raise RuntimeError("CodecServer socket unavailable")
            yield str(path)
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            log.seek(0)
            print(log.read().decode(errors="replace")[-3000:], flush=True)


def collect(reader, destination):
    while True:
        block = reader.read()
        if block is None:
            return
        destination.extend(block)


class MetadataUnpickler(pickle.Unpickler):
    # Native metadata consists solely of built-in primitive values. Reject globals.
    def find_class(self, module, name):
        raise pickle.UnpicklingError(f"Unexpected global {module}.{name}")

    def persistent_load(self, pid):
        raise pickle.UnpicklingError("Unexpected persistent ID")


def decode_metadata(data):
    stream = io.BytesIO(data)
    records = []
    while stream.tell() < len(data):
        try:
            value = MetadataUnpickler(stream).load()
        except (EOFError, pickle.UnpicklingError):
            break
        if isinstance(value, dict):
            records.append(value)
    return records


def voice(root, mode):
    from csdr.chain import Chain
    from pycsdr.modules import Buffer, DcBlock, Agc
    from pycsdr.types import Format
    from digiham.modules import (DmrDecoder, DstarDecoder, YsfDecoder, GfskDemodulator,
                                FskDemodulator, WideRrcFilter, MbeSynthesizer,
                                DigitalVoiceFilter)
    from digiham.ambe import Modes

    name, blob = VOICE[mode]
    audio = root / name
    report = fetch(DSD, "samples/" + name, blob, audio)
    values = np.frombuffer(audio.read_bytes(), dtype="<i2").astype(np.float32) / 32768
    # DSDcc records the discriminator output: don't FM-demodulate it again.
    # Use the exact downstream production modules and 48 kHz symbol timing.
    with codecserver(root) as address:
        if mode == "dstar":
            decoder, demod, mbe = DstarDecoder(), FskDemodulator(samplesPerSymbol=10), Modes.DStarMode
        elif mode == "dmr":
            decoder, demod, mbe = DmrDecoder(), GfskDemodulator(samplesPerSymbol=10), Modes.DmrMode
            decoder.setSlotFilter(3)
        else:
            decoder, demod, mbe = YsfDecoder(), GfskDemodulator(samplesPerSymbol=10), Modes.YsfMode
        synth = MbeSynthesizer(mbe, address)
        agc = Agc(Format.SHORT)
        agc.setMaxGain(30)
        agc.setInitialGain(3)
        chain = Chain([DcBlock(), WideRrcFilter(), demod, decoder, synth, DigitalVoiceFilter(), agc])
        source = Buffer(Format.FLOAT, 48000 * 4)
        sink = Buffer(Format.SHORT, 80000)
        meta = Buffer(Format.CHAR, 1024 * 1024)
        output, metadata = sink.getReader(), meta.getReader()
        decoder.setMetaWriter(meta)
        chain.setWriter(sink)
        chain.setReader(source.getReader())
        pcm, raw_meta = bytearray(), bytearray()
        threads = [threading.Thread(target=collect, args=(output, pcm), daemon=True),
                   threading.Thread(target=collect, args=(metadata, raw_meta), daemon=True)]
        for thread in threads:
            thread.start()
        try:
            # Pace at recording rate to avoid ring buffer overwrite and AMBE backlog.
            start = time.monotonic()
            for i in range(0, len(values), 4800):
                source.write(values[i:i+4800].astype("<f4").tobytes())
                time.sleep(max(0, start + min(i+4800,len(values))/48000 - time.monotonic()))
            time.sleep(2)
        finally:
            output.stop()
            metadata.stop()
            chain.stop()
            for thread in threads:
                thread.join(3)
        samples = np.frombuffer(pcm, dtype="<i2")
        records = decode_metadata(raw_meta)
        print("Native metadata examples:", records[:3], flush=True)
        if len(samples) < 8000 or samples.std() < 10 or not records:
            raise AssertionError(f"{mode}: PCM={len(samples)}, metadata={len(records)}")
        report.update(pcm_samples=len(samples), pcm_rms=float(np.sqrt(np.mean(samples.astype(float)**2))),
                      metadata_records=len(records), boundary="recorded 48k discriminator through native symbol/voice/AMBE pipeline")
    return report


def sonde(root, mode):
    if mode == "rs41":
        path, blob = "rs41/wav/20140717_402MHz.wav", "fb1e1318d29e695395b1da57d114525320076523"
    else:
        path, blob = "iq/dfmIQ.wav", "6706adc3f5ae5fd0babe6c4d4275581437afd17b"
    audio = root / Path(path).name
    report = fetch(RS, path, blob, audio)
    if mode == "rs41":
        # Original RS recording is demodulated audio. Test native frame/CRC/GPS,
        # not the IQ front end; the DFM fixture below exercises the IQ interface.
        rate, values = wavfile.read(audio)
        print(f"RS41 WAV: {rate} Hz, shape={values.shape}, dtype={values.dtype}", flush=True)
        # Test both discriminator polarities; the original archive documents this.
        outputs = [run(["rs41mod", "--ecc", "--crc", "--json", *polarity, str(audio)], root)
                   for polarity in ([], ["-i"])]
        output = "\n".join(outputs)
        boundary = "recorded discriminator WAV into production rs41mod"
    else:
        rate, raw = wavfile.read(audio)
        print(f"DFM WAV: {rate} Hz, shape={raw.shape}, dtype={raw.dtype}", flush=True)
        if raw.ndim != 2 or raw.shape[1] != 2:
            raise ValueError("expected two-channel I/Q recording")
        if raw.dtype == np.uint8:
            values = (raw.astype(np.float32) - 128) / 128
        elif np.issubdtype(raw.dtype, np.signedinteger):
            values = raw.astype(np.float32) / float(-np.iinfo(raw.dtype).min)
        elif np.issubdtype(raw.dtype, np.floating):
            values = raw.astype(np.float32)
        else:
            raise ValueError(f"unsupported IQ sample dtype: {raw.dtype}")
        from math import gcd
        from scipy.signal import welch
        signal = values[:, 0] + 1j*values[:, 1]
        freqs, power = welch(signal, fs=rate, nperseg=2048, return_onesided=False)
        freqs, power = np.fft.fftshift(freqs), np.fft.fftshift(power)
        # The public file has no tuning metadata. Estimate occupied-band centre,
        # ignoring the narrow DC spur, before limiting the input to 48 kHz.
        power[np.abs(freqs)<200] = 0
        smooth = np.convolve(power, np.ones(101)/101, mode="same")
        centre = float(freqs[np.argmax(smooth)])
        print(f"Estimated DFM occupied-band centre: {centre:.1f} Hz", flush=True)
        divisor = gcd(48000, rate)
        outputs = []
        for offset in dict.fromkeys([0, round(centre/1000)*1000, round(centre/1000)*1000-2000, round(centre/1000)*1000+2000]):
            shifted = signal * np.exp(-2j*np.pi*offset*np.arange(len(signal))/rate)
            iq = resample_poly(shifted,48000//divisor,rate//divisor).astype("<c8")
            for invert in (False,True):
                data = np.conj(iq) if invert else iq
                result = run(["dfm09mod", "-", "48000", "32", "--IQ", "0", "--ecc", "--ptu", "--json"], root, data.tobytes())
                print(f"DFM centre={offset} inverted={invert}: {len(result)} stdout bytes", flush=True)
                outputs.append(result)
        output = "\n".join(outputs)
        boundary = "recorded IQ centred, resampled to 48 kHz float32 production interface; both IQ polarities"
    records = []
    for line in output.splitlines():
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict) and "id" in record and "lat" in record and "lon" in record:
            records.append(record)
    if not records:
        print("Decoder stdout tail:", output[-5000:], flush=True)
        raise AssertionError(f"{mode}: no decoded GPS telemetry")
    report.update(decoded=len(records), serials=sorted({str(x["id"]) for x in records}), boundary=boundary)
    return report


def main():
    name = sys.argv[1]
    output = Path(sys.argv[2]).resolve()
    try:
        with tempfile.TemporaryDirectory(prefix="voice-sonde-") as directory:
            root = Path(directory)
            data = voice(root, name) if name in VOICE else sonde(root, name)
        report = {"status": "passed", **data}
    except Exception as exc:
        report = {"status": "failed", "error": str(exc)}
    print(json.dumps(report), flush=True)
    output.write_text(json.dumps(report, indent=2)+"\n")
    if report["status"] != "passed":
        sys.exit(1)


if __name__ == "__main__":
    main()
