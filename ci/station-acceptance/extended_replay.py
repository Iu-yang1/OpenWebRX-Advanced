"""Exercise exact installed decoder binaries using public upstream fixtures."""
import hashlib
import json
import lzma
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
import wave

from replay import fetch, run

import numpy as np
from scipy.signal import resample_poly


def download(url, target, expected_sha256=None):
    with urllib.request.urlopen(url, timeout=90) as response:
        with target.open("wb") as out:
            while chunk := response.read(1024 * 1024):
                out.write(chunk)
    digest = hashlib.file_digest(target.open("rb"), "sha256").hexdigest()
    if expected_sha256 and digest != expected_sha256:
        raise ValueError(f"Fixture SHA256 mismatch: {url}")
    return {"source": url, "sha256": digest, "bytes": target.stat().st_size}


def wsjt(root, mode):
    filename = {"ft8": "210703_133430.wav", "ft4": "000000_000002.wav",
                "wspr": "150426_0918.wav"}[mode]
    wav = root / filename
    report = download(f"https://downloads.sourceforge.net/project/wsjt/samples/{mode.upper()}/{filename}", wav, {"ft8": "9feb99c275770a6618538026da7decc6b09eb6cf63121e5168fa86dcdf00c2f5",
                            "ft4": "d9e91fa04ba138a7b9f41b4103823c77ca1c3a9775101f6b14d60935bcd3813b",
                            "wspr": "0f1e41e6a94fefd3df9efd8234dd6342dfd7e6675700f70e79e69eec955537da"}[mode])
    with wave.open(str(wav), "rb") as audio:
        if (audio.getframerate(), audio.getsampwidth(), audio.getnchannels()) != (12000, 2, 1):
            raise ValueError("Unexpected WSJT WAV format")
    args = ["wsprd", "-d", str(wav)] if mode == "wspr" else ["jt9", "--" + mode, "-d", "3", str(wav)]
    output = run(args, root)
    if mode == "wspr":
        # WSPR records contain a timestamp, SNR, DT, frequency, drift, call, locator and power.
        matches = re.findall(r"(?m)^\s*\d{4}\s+[-+]?\d+(?:\.\d+)?\s+[-+]?\d+(?:\.\d+)?\s+[\d.]+\s+[-+]?\d+\s+([A-Z0-9/]+)\s+([A-R]{2}\d{2})\s+\d+", output)
    else:
        marker = "~" if mode == "ft8" else "+"
        matches = re.findall(r"(?m)^\s*\d{6}\s+[-+]?\d+\s+[-+]?\d+(?:\.\d+)?\s+\d+\s+" + re.escape(marker) + r"\s+\S.*$", output)
    print(output[-4000:], flush=True)
    if not matches:
        raise AssertionError(f"{mode}: no valid decoded message")
    report.update(decoded=len(matches), verification="structured CLI output")
    return report


def msk144(root):
    source = ("openwebrx/msk144decoder-debian", "6a1d3fca2c2ec7c81d70e2367750fd5c67793b29")
    wav = root / "000000_000001.wav"
    report = fetch(source, "demo/000000_000001.wav", "18cd0fe33d3624b8c26eb8c5563a6d20f8a2e512", wav)
    pcm = subprocess.check_output(["sox", str(wav), "-t", "s16", "-r", "12000", "-c", "1", "-L", "-"], timeout=60)
    # The stream CLI synchronizes with UTC slots; pad a whole interval and
    # allow a decoder result before closing the stream.
    output = run(["msk144decoder"], root, pcm + bytes(12000 * 2 * 15))
    messages = [line for line in output.splitlines() if line.startswith("*** ")]
    if not messages:
        raise AssertionError("MSK144: no decoded streaming messages")
    report.update(decoded=len(messages))
    return report


def rds(root):
    wav = root / "sample.flac"
    report = download("https://media.githubusercontent.com/media/windytan/redsea/b16943e17f6b954c87a70a35307691fc1bf5b735/test/resources/mpx-testfile-yksi.flac", wav,
                      "c92b9c72f132e37cbe253a19a6ae17c52f17f5318672c391ce7f3b9657320eb1")
    pcm = subprocess.check_output(["sox", str(wav), "-t", "s16", "-r", "171000", "-c", "1", "-L", "-"], timeout=60)
    output = run(["redsea", "--input", "mpx", "--samplerate", "171000"], root, pcm)
    groups = json_records(output, "pi")
    if not groups:
        raise AssertionError("RDS: no valid PI groups")
    report.update(decoded=len(groups), pi=sorted({str(x["pi"]) for x in groups}))
    return report


def json_records(output, key):
    records = []
    for line in output.splitlines():
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict) and key in value:
            records.append(value)
    return records


def hd_radio(root):
    archive, iq, audio = root / "sample.xz", root / "sample.iq", root / "audio.wav"
    report = fetch(("luarvique/nrsc5", "7a458e4fdc88022bc620d298152a30490d5376ee"),
                   "support/sample.xz", "815c143b7faca5262beb2865a169352704b80542", archive)
    with lzma.open(archive, "rb") as src, iq.open("wb") as dst:
        import shutil
        shutil.copyfileobj(src, dst)
    result = subprocess.run(["nrsc5", "-r", str(iq), "-o", str(audio), "0"], cwd=root,
                            capture_output=True, timeout=180)
    print(result.stderr.decode(errors="replace")[-4000:], flush=True)
    if result.returncode != 0:
        raise RuntimeError(f"nrsc5 exit {result.returncode}")
    with wave.open(str(audio), "rb") as data:
        samples = np.frombuffer(data.readframes(data.getnframes()), dtype="<i2")
        rate, channels = data.getframerate(), data.getnchannels()
    if len(samples) < rate * channels or not np.any(samples):
        raise AssertionError("HD Radio: insufficient nonzero PCM")
    report.update(samples=int(samples.size), rate=rate, channels=channels,
                  rms=float(np.sqrt(np.mean(samples.astype(float)**2))))
    return report


def adsb(root):
    iq = root / "modes1.bin"
    report = fetch(("antirez/dump1090", "efe64db3c6ba1520291331628a33c1e208e851a6"),
                   "testfiles/modes1.bin", "62f7f97e41c0ad19d03f7bfd16da920c9b6b096b", iq)
    # Upstream capture: interleaved 2 MS/s unsigned bytes. Production decoder:
    # 2.4 MS/s signed int16 IQ. Resample I and Q separately.
    data = np.frombuffer(iq.read_bytes(), dtype=np.uint8).reshape(-1, 2).astype(np.float32)
    data = resample_poly((data - 127.5) * 256, 6, 5, axis=0)
    pcm = np.clip(data, -32768, 32767).astype("<i2").tobytes()
    # This pinned upstream dump1090 treats input EOF as unexpected SDR exit.
    # Keep the stream open, collect actual output, then terminate as a receiver
    # would. Do not reinterpret an abnormal exit as success.
    output_file = root / "frames.txt"
    error_file = root / "dump1090.log"
    with output_file.open("wb") as out, error_file.open("wb") as err:
        proc = subprocess.Popen(["dump1090", "--ifile", "-", "--iformat", "SC16",
                                 "--lat", "0", "--lon", "0", "--modeac", "--metric", "--raw"],
                                cwd=root, stdin=subprocess.PIPE, stdout=out, stderr=err)
        try:
            proc.stdin.write(pcm + bytes(2400000 * 4))
            proc.stdin.flush()
            time.sleep(2)
            if proc.poll() is not None:
                raise RuntimeError(f"dump1090 exited before shutdown: {proc.returncode}")
            proc.terminate()
            # Release a blocking read only after SIGTERM is delivered.
            proc.stdin.close()
            code = proc.wait(timeout=15)
            if code:
                raise RuntimeError(f"dump1090 shutdown exit {code}")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            if not proc.stdin.closed:
                proc.stdin.close()
    output = output_file.read_text(errors="replace")
    print(error_file.read_text(errors="replace")[-2000:], flush=True)
    frames = re.findall(r"(?m)^\*([0-9a-fA-F]{28});$", output)

    def valid_df17(frame):
        value = int(frame, 16)
        if value >> 107 != 17:
            return False
        # Mode S generator polynomial x^24 + ... + 1 (0x1FFF409).
        for bit in range(111, 23, -1):
            if value & (1 << bit):
                value ^= 0x1FFF409 << (bit - 24)
        return value == 0

    valid = [frame for frame in frames if valid_df17(frame)]
    if not valid:
        raise AssertionError("ADS-B: no independently CRC-valid DF17 frames")
    report.update(decoded=len(valid), unique=len(set(valid)), source_rate=2000000,
                  input_rate=2400000, shutdown_exit=code, verification="DF17 CRC24")

    return report


def ism(root):
    iq = root / "weather.cu8"
    report = fetch(("merbanan/rtl_433_tests", "38fe4dabbe6e7646941f0e0802bf886796e3fc74"),
                   "tests/acurite/Acurite_00275rm/ext.cu8",
                   "215e7844534e77f61f92e336841a4a3138d7e134", iq)
    data = (np.frombuffer(iq.read_bytes(), dtype=np.uint8).astype("<f4") - 127.5) / 127.5
    output = run(["rtl_433", "-r", "cf32:-", "-s", "250000", "-M", "time:unix",
                  "-F", "json", "-A", "-Y", "autolevel"], root, data.tobytes())
    records = json_records(output, "model")
    models = sorted({str(x["model"]) for x in records})
    if not any("Acurite" in model for model in models):
        raise AssertionError("rtl_433: expected Acurite model not decoded")
    report.update(decoded=len(records), models=models)
    return report


def ais(root):
    wav = root / "ais.wav"
    report = fetch(("tpainter/pyAIS", "a5f7d50324f0b9c90df2611590db863fda35ffcd"),
                   "recordings/long-beach-160-messages.wav", "b89b0a0a303f218e659b2694356bc500d0821413", wav)
    audio = root / "ais48.wav"
    subprocess.run(["sox", str(wav), "-r", "48000", "-c", "1", "-b", "16", str(audio)], check=True, timeout=60)
    output = run(["atest", "-B", "AIS", str(audio)], root)
    print(output[-4000:], flush=True)
    # Direwolf's AIS decoder emits NMEA AIVDM sentences.
    frames = re.findall(r"!AIVDM,[^\r\n]+", output)
    if not frames:
        raise AssertionError("AIS: no decoded NMEA sentences")
    report.update(decoded=len(frames), boundary="Direwolf file decoder; KISS/UI not covered")
    return report


def aprs(root):
    wav = root / "afsk.wav"
    report = fetch(("ktauchathuranga/aprs-rx", "a4c1963fa022d90e2aaf7690931c43889f1f0c83"),
                   "AFSK_1200_baud.wav", "b5dc5888959ebada9dc8100108c732cb22addc74", wav)
    audio = root / "packet.wav"
    subprocess.run(["sox", str(wav), "-r", "48000", "-c", "1", "-b", "16", str(audio)], check=True, timeout=60)
    output = run(["atest", "-B", "1200", str(audio)], root)
    print(output[-4000:], flush=True)
    counts = re.findall(r"(?im)(\d+)\s+packets?\s+decoded", output)
    if not counts or max(map(int, counts)) == 0:
        raise AssertionError("APRS: no valid packet decoded")
    report.update(decoded=max(map(int, counts)), boundary="Public AFSK audio, provenance of RF capture unverified; KISS/UI not covered")
    return report


# Public CC BY-SA recordings, attributed by xng in each tests/data/README.md.
# Pinned source and Git blob verify the exact off-air slices.
AIRFRAMES = ("airframesio/xng", "a4bc7a2e4a267e6ce1705f6a412a1f211b0d5dc1")


def aviation_capture(root, mode, name, blob, source_rate, seconds):
    iq = root / name
    report = fetch(AIRFRAMES, f"crates/xng-mode-{mode}/tests/data/{name}", blob, iq)
    raw = np.fromfile(iq, dtype="<i2").reshape(-1, 2)
    if len(raw) != source_rate * seconds:
        raise AssertionError(f"Unexpected {mode} recording duration")
    report.update(source_rate=source_rate, source_license="CC BY-SA (SigidWiki)",
                  attribution=f"https://github.com/{AIRFRAMES[0]}/blob/{AIRFRAMES[1]}/crates/xng-mode-{mode}/tests/data/README.md")
    return raw.astype(np.float32) / 32768, report


def hfdl(root):
    samples, report = aviation_capture(root, "hfdl", "hfdl_21931khz_8s.i16",
                                       "0bb928885cbc679ac4eeba53049ffc291fe14daf", 24000, 8)
    # Production DumpHfdlModule consumes 12 kHz complex float from stdin.
    iq = resample_poly(samples, 1, 2, axis=0).astype("<f4")
    output = run(["dumphfdl", "--iq-file", "-", "--sample-format", "CF32",
                  "--sample-rate", "12000", "--output", "decoded:json:file:path=-",
                  "--utc", "--centerfreq", "0", "0"], root, iq.tobytes())
    frames = [record["hfdl"]["spdu"] for record in json_records(output, "hfdl")
              if "spdu" in record["hfdl"]]
    matches = [frame for frame in frames if frame.get("err") is False
               and frame.get("src", {}).get("id") == 4
               and frame.get("frame_index") == 2397 and frame.get("frame_offset") == 1
               and frame.get("systable_version") == 52]
    if not matches:
        raise AssertionError("HFDL: CRC-valid Riverhead SPDU known answer absent")
    report.update(decoded=len(frames), matched=len(matches), input_rate=12000,
                  boundary="Production CLI stdin format; SPDU only, not aircraft LPDU parser/UI")
    return report


def vdl2(root):
    samples, report = aviation_capture(root, "vdl2", "vdl2_offair_6s.i16",
                                       "1e03bf4fafce29dcc829f96c9cdd039c2028f2f6", 50000, 6)
    # xng fixture has already corrected the original recording's inverted Q.
    # Production DumpVdl2Module consumes 105 kHz signed int16 IQ.
    iq = np.clip(resample_poly(samples, 21, 10, axis=0) * 32768, -32768, 32767).astype("<i2")
    output = run(["dumpvdl2", "--iq-file", "-", "--sample-format", "S16_LE",
                  "--oversample", "1", "--output", "decoded:json:file:path=-",
                  "--decode-fragments", "--utc"], root, iq.tobytes())
    frames = [record["vdl2"]["avlc"] for record in json_records(output, "vdl2")
              if "avlc" in record["vdl2"]]
    messages = [frame["acars"] for frame in frames if "acars" in frame]
    matches = [msg for msg in messages if msg.get("label") == "B9"
               and msg.get("reg", "").strip(" .") == "HB-IJW"]
    if not matches or not any(frame.get("frame_type") == "S" for frame in frames):
        raise AssertionError("VDL2: expected known ACARS and supervisory AVLC frames absent")
    report.update(decoded=len(frames), matched=len(matches), input_rate=105000,
                  boundary="Production CLI stdin format; downstream aircraft parser/UI excluded")
    return report


def uat(root):
    from scipy.io import wavfile

    capture = root / "uat.wav"
    report = fetch(("lyusupov/UAT-test-signal", "dcbd84a4e1485df31ca535f9435d35251b92ed06"),
                   "notes/UAT_977MHz-8_333_MSps.wav", "684642e32ed671a02391342039bd299c6f60c9bb", capture)
    header_rate, raw = wavfile.read(capture)
    if raw.ndim != 2 or raw.shape[1] != 2 or raw.dtype != np.int16:
        raise ValueError("UAT fixture must contain signed 16-bit stereo IQ")
    # The scope WAV header uses 1 MHz; the capture author documents 8.333 MS/s.
    # Its acquisition LO is 977 MHz, one MHz below the nominal UAT channel.
    source_rate = 8333336
    iq = (raw[:, 0].astype(float) + 1j * raw[:, 1].astype(float)) / 32768
    timebase = np.arange(len(iq)) / source_rate
    iq = resample_poly(iq * np.exp(-2j*np.pi*1000000*timebase), 1, 4)
    # Pad a short isolated RF test burst to permit the native demodulator to
    # finish its input block. No signal is transmitted by this test.
    iq = np.pad(iq, (4096, 262144))
    interleaved = np.column_stack((iq.real, iq.imag)).astype("<f4")
    out = run(["dump978", "--stdin", "--format", "CF32H", "--raw-stdout"], root,
              interleaved.tobytes())
    frames = re.findall(r"(?m)^-([0-9a-fA-F]{36}|[0-9a-fA-F]{68});", out)
    expected = "0d1abba154d8ec198ba602f0800000000074c28d855bfd0b4aa5c2a0000000000000"
    if expected not in [frame.lower() for frame in frames]:
        raise AssertionError("UAT: published laboratory test frame absent")
    report.update(decoded=len(frames), header_rate=header_rate, source_rate=source_rate,
                  input_rate=2083334, boundary="Public laboratory RF capture, not live aircraft traffic")
    return report


TESTS = {"ft8": lambda root: wsjt(root, "ft8"), "ft4": lambda root: wsjt(root, "ft4"),
         "wspr": lambda root: wsjt(root, "wspr"), "msk144": msk144, "rds": rds,
         "hd-radio": hd_radio, "adsb": adsb, "ism": ism, "ais": ais, "aprs": aprs, "hfdl": hfdl, "vdl2": vdl2, "uat": uat}


def main():
    output = Path(sys.argv[1]).resolve()
    names = sys.argv[2:] or list(TESTS)
    report = {}
    for name in names:
        try:
            with tempfile.TemporaryDirectory(prefix="owrx-fixture-") as tmp:
                report[name] = {"status": "passed", **TESTS[name](Path(tmp))}
        except Exception as exc:
            report[name] = {"status": "failed", "error": str(exc)}
        print(name, json.dumps(report[name]), flush=True)
        output.write_text(json.dumps(report, indent=2) + "\n")
    if any(x["status"] != "passed" for x in report.values()):
        sys.exit(1)


if __name__ == "__main__":
    main()
