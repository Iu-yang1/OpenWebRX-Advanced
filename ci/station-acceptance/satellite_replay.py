"""Replay public weather-satellite captures with the packaged SatDump CLI."""
import hashlib
import os
import platform
import scipy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from csdr.satdump import live_command
import urllib.request
import zipfile
from math import gcd

import numpy as np
from scipy.io import wavfile
from scipy.signal import resample_poly
from PIL import Image

SOURCES = {
    "apt-iq": "https://www.sigidwiki.com/images/0/0d/APT_IQ.zip",
    "apt-audio": "https://www.dropbox.com/scl/fi/oz9yubam3w66kyfjae5vz/07301824.wav?rlkey=vso5bofk86ntvgv4cnpmg1al1&dl=1",
    "meteor-legacy": "https://www.dropbox.com/scl/fi/ht6eyf5nwc3u03afb8dcx/02-Aug-2021-114441.122-137.100MHz-000.wav?rlkey=xryd24um17jrvyyga85d9ni8c&dl=1",
}


SHA256 = {
    "apt-iq": "fe3de7d3767a705997fd21d62060befe2c68bc8ef7373847d22e0ebe067db680",
    "apt-audio": "959d345850c3b573611ad9cfd4750a0cbdb3b0e26bf80fb924326ba412afc6bc",
    "meteor-legacy": "527682376b52f54cbb7fc120842a5c1e9d700863e0bd7eae610dc72f057bc211",
}


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def runtime_metadata():
    cpu = Path('/proc/cpuinfo').read_text(errors='replace').split('\n\n')[0]
    return {'platform':platform.platform(),'numpy':np.__version__,'scipy':scipy.__version__,
            'cpu':cpu,'volk_generic':os.environ.get('VOLK_GENERIC'),
            'packages':subprocess.check_output(['dpkg-query','-W','satdump','satdump-data','libvolk3.3'],text=True)}


def download(url, path):
    h = hashlib.sha256()
    request = urllib.request.Request(url, headers={"User-Agent":"OpenWebRX-replay/1.0"})
    with urllib.request.urlopen(request, timeout=120) as response, path.open("wb") as out:
        while block := response.read(1024*1024):
            h.update(block)
            out.write(block)
    return {"url":url, "sha256":h.hexdigest(), "bytes":path.stat().st_size}


def iq_wav(path, target, rate):
    source_rate, samples = wavfile.read(path)
    print(f"IQ WAV {source_rate} Hz {samples.shape} {samples.dtype}", flush=True)
    if samples.ndim != 2 or samples.shape[1] != 2:
        raise ValueError("Expected stereo I/Q WAV")
    if samples.dtype == np.uint8:
        iq = (samples.astype(np.float32)-128)/128
    elif np.issubdtype(samples.dtype, np.signedinteger):
        iq = samples.astype(np.float32)/float(-np.iinfo(samples.dtype).min)
    elif np.issubdtype(samples.dtype, np.floating):
        iq = samples.astype(np.float32)
    else:
        raise ValueError(f"Unsupported IQ format: {samples.dtype}")
    div = gcd(source_rate, rate)
    if source_rate != rate:
        iq = resample_poly(iq,rate//div,source_rate//div,axis=0)
    iq.astype("<f4").tofile(target)
    return {"source_rate":source_rate, "target_rate":rate, "complex_samples":len(iq)}


def prepare_apt_iq(root, info):
    capture = root / "capture.zip"
    info["fixture"] = download(SOURCES["apt-iq"], capture)
    if info["fixture"]["sha256"] != SHA256["apt-iq"]:
        raise ValueError("APT fixture checksum mismatch")
    with zipfile.ZipFile(capture) as z:
        candidates = [p for p in z.namelist() if p.lower().endswith(".wav")
                      and not p.startswith("__MACOSX")]
        if len(candidates) != 1:
            raise ValueError(f"Unexpected archive members: {z.namelist()}")
        wav = root / "apt.wav"
        wav.write_bytes(z.read(candidates[0]))
    target = root / "apt.cf32"
    info["iq"] = iq_wav(wav, target, 50000)
    return target


def configure_replay(root):
    # Raw signal/product acceptance deliberately excludes georeferencing.
    # Override the TLE registry with a local empty file so startup cannot
    # block on CelesTrak, regardless of CI runner egress or shared HOME.
    tle = root / "replay.tle"
    tle.write_text("")
    (root / "settings.json").write_text(json.dumps({
        "satdump_general": {"auto_process_products": {"value": False},
                            "tle_update_interval": {"value": "Never"}}
    }))
    return tle


def live_once(root, payload, idle_seconds):
    root.mkdir()
    output = root / "output"
    tle = configure_replay(root)
    args = live_command("noaa_apt", 50000, 137100000, output,
                        {"satellite_number": 19, "start_timestamp": 1453457820,
                         "tle_override": str(tle)})
    errors = []
    log = root / "satdump.log"
    with log.open("w") as f:
        with subprocess.Popen(args, cwd=root, stdin=subprocess.PIPE,
                              stdout=f, stderr=subprocess.STDOUT) as proc:
            def send():
                try:
                    with proc.stdin:
                        proc.stdin.write(payload)
                except OSError as exc:
                    errors.append(str(exc))
            feeder = threading.Thread(target=send)
            feeder.start()
            try:
                feeder.join(30)
                if feeder.is_alive() or errors:
                    raise RuntimeError(f"Live IQ input failed: feeder_alive={feeder.is_alive()}, process_exit={proc.poll()}, errors={errors}")
                time.sleep(idle_seconds)
                if proc.poll() is None:
                    proc.terminate()
                if proc.wait(30) != 0:
                    raise RuntimeError(f"Live SatDump exit: {proc.returncode}")
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
                feeder.join(3)
                print(log.read_text(errors="replace")[-6000:], flush=True)
    result = {}
    for name in ("raw_sync.png", "APT-A.png", "APT-B.png"):
        paths = list(output.rglob(name))
        if len(paths) != 1:
            raise AssertionError(f"Live APT expected {name}, found {paths}")
        with Image.open(paths[0]) as image:
            pixels = np.asarray(image)
            if image.height < 4 or np.ptp(pixels) == 0:
                raise AssertionError(f"Invalid live APT image {name}: {image.size}")
            result[name] = {"width": image.width, "height": image.height,
                            "pixel_sha256": hashlib.sha256(pixels.tobytes()).hexdigest()}
    return result


def live_apt(root, info):
    target = prepare_apt_iq(root, info)
    payload = target.read_bytes()
    short = live_once(root / "short-idle", payload, 2)
    long = live_once(root / "long-idle", payload, 7)
    info.update(short_idle=short, long_idle=long, input_bytes=len(payload))
    if short != long:
        raise AssertionError("Live APT output changed after input EOF")
    if short["raw_sync.png"]["width"] != 2080:
        raise AssertionError("Unexpected live APT row width")
    info["boundary"] = "Real recorded RF through production anonymous stdin command; identical output after two EOF idle durations"


def decode(root, mode, info):
    if mode == "apt-live":
        live_apt(root, info)
        return
    output = root/"output"
    output.mkdir()
    if mode == "apt-iq":
        target = prepare_apt_iq(root, info)
        info["max_apt_rows"] = (2*info["iq"]["complex_samples"] + info["iq"]["target_rate"]-1)//info["iq"]["target_rate"]
        args=["satdump","noaa_apt","baseband",str(target),str(output),"--samplerate","50000","--baseband_format","cf32",
              "--satellite_number","19","--start_timestamp","1453457820"]
    elif mode == "apt-audio":
        wav=root/"apt.wav"
        info["fixture"]=download(SOURCES[mode],wav)
        rate, audio=wavfile.read(wav)
        if audio.ndim!=1 or rate<8000:
            raise ValueError("Expected mono discriminator WAV")
        info["audio_rate"]=rate
        info["max_apt_rows"] = (2*len(audio)+rate-1)//rate
        args=["satdump","noaa_apt","audio_wav",str(wav),str(output),"--satellite_number","19","--start_timestamp","1627669440"]
    else:
        # Historical 2021 Meteor recording is legacy QPSK, not current M2-x OQPSK.
        wav=root/"meteor.wav"
        info["fixture"]=download(SOURCES[mode],wav)
        target=root/"meteor.cf32"
        info["iq"]=iq_wav(wav,target,150000)
        # Retain the earlier fixed zero post-roll for decoder acquisition and
        # comparison with prior fixtures. The owrx3 file graph now drains via
        # explicit EOF propagation; the post-roll is not its completion signal.
        # Decode the intermediate soft-symbol file rather than a second FIFO.
        guard_samples = 12*8193
        with target.open("ab") as stream:
            stream.write(bytes(guard_samples*8))
        info["iq"]["zero_postroll_samples"] = guard_samples
        info["iq"]["sha256"] = digest(target)
        info["runtime"] = runtime_metadata()
        args=["satdump","meteor_m2_lrpt","baseband",str(target),str(output),"--samplerate","150000",
              "--baseband_format","cf32","--dc_block","--disable_multi_modules"]
    if info["fixture"]["sha256"] != SHA256[mode]:
        raise ValueError("Public fixture SHA256 differs from first recorded run")
    # The receiver's boundary is raw demodulation/decoding. Historical
    # map projections need a valid TLE from the recording epoch.
    # SatDump 1.2.2 loads a settings.json from its working directory.
    args.extend(["--tle_override", str(configure_replay(root))])
    print("SatDump command:",args,flush=True)
    log=root/"satdump.log"
    timed_out = False
    try:
        with log.open("w") as f:
            proc=subprocess.run(args,cwd=root,stdout=f,stderr=subprocess.STDOUT,timeout=480,check=False)
        info["exit_code"]=proc.returncode
    except subprocess.TimeoutExpired:
        timed_out = True
        info["exit_code"] = None
        info["timeout_seconds"] = 480
    finally:
        print(log.read_text(errors="replace")[-16000:],flush=True)
    images=[]
    for path in output.rglob("*.png"):
        with Image.open(path) as image:
            pixels=np.asarray(image)
            if pixels.size and np.ptp(pixels)>0:
                images.append({"file":str(path.relative_to(output)),"width":image.width,"height":image.height})
    info["images"]=images
    cadus = sorted(output.rglob("*.cadu"))
    info["cadu_bytes"] = sum(p.stat().st_size for p in cadus)
    if mode == "meteor-legacy":
        if len(cadus) != 1:
            raise AssertionError(f"Expected one Meteor CADU file, got {cadus}")
        data = cadus[0].read_bytes()
        info["cadu_sha256"] = hashlib.sha256(data).hexdigest()
        soft = sorted(output.rglob("*.soft"))
        info["soft_symbols"] = [{"bytes":p.stat().st_size,"sha256":digest(p)} for p in soft]
        # Record VCID and 24-bit VCDU sequence counters for failure comparison.
        info["vcdu_sequence"] = [[data[i+5]&63,int.from_bytes(data[i+6:i+9],"big")] for i in range(0,len(data)-1023,1024)]
        info["cadu_frames"] = len(data)//1024
        info["cadu_asm_errors"] = sum(data[i:i+4] != bytes.fromhex("1acffc1d")
                                      for i in range(0,len(data),1024))
    if timed_out:
        raise AssertionError("SatDump timed out; recovered product inventory retained in report")
    if info["exit_code"]:
        raise AssertionError(f"SatDump exited {info['exit_code']}; recovered products retained in report")
    if mode == "meteor-legacy":
        # Repeat with the same prepared IQ and packaged executable. Both runs
        # must pass independently and agree; never select the better result.
        repeat_output = root/"repeat-output"
        repeat_output.mkdir()
        repeat_args = list(args)
        repeat_args[4] = str(repeat_output)
        repeat_log = root/"repeat-satdump.log"
        with repeat_log.open("w") as f:
            repeat = subprocess.run(repeat_args,cwd=root,stdout=f,stderr=subprocess.STDOUT,timeout=480,check=False)
        repeated = sorted(repeat_output.rglob("*.cadu"))
        repeated_soft = sorted(repeat_output.rglob("*.soft"))
        info["repeat"] = {"exit_code":repeat.returncode,"cadu":[{"bytes":p.stat().st_size,"sha256":digest(p)} for p in repeated],
                          "soft_symbols":[{"bytes":p.stat().st_size,"sha256":digest(p)} for p in repeated_soft]}
        if (repeat.returncode or len(repeated)!=1 or digest(repeated[0])!=info["cadu_sha256"] or
                info["repeat"]["soft_symbols"]!=info["soft_symbols"]):
            raise AssertionError("Meteor repeated replay differed; IQ, soft-symbol and CADU hashes retained")
    verify_products(mode, info)
    info["boundary"]="Offline raw signal and image decoding; georeferencing and current Meteor M2-x/live pipe excluded"
    if mode == "apt-iq":
        info["boundary"] += "; short IQ fixture does not exercise radiometric calibration"


def verify_products(mode, info):
    dimensions = {p["file"]: (p["width"], p["height"]) for p in info["images"]}
    if mode.startswith("apt"):
        minimum = 6 if mode == "apt-iq" else 1525
        # A complete drain may recover additional real rows. Preserve the
        # previous recovery floor, exact widths, and common row count, and
        # reject any output longer than the captured APT transmission.
        rows = dimensions.get("raw_sync.png", (0,0))[1]
        if not minimum <= rows <= info["max_apt_rows"]:
            raise AssertionError(f"APT recovered {rows} rows; expected {minimum}..{info['max_apt_rows']}")
        expected = {"raw_sync.png": (2080, rows), "APT-A.png": (909, rows),
                    "APT-B.png": (909, rows)}
    else:
        expected = {f"MSU-MR/MSU-MR-{n}.png": (1568, 1328) for n in (1, 2, 3)}
        # Do not lower the original recovery floor (1628 whole CADUs). An
        # EOF-safe run may recover additional complete RS-decoded frames.
        if (info["cadu_bytes"] < 1667072 or info["cadu_bytes"] % 1024
                or info.get("cadu_asm_errors", -1) != 0):
            raise AssertionError(f"Unexpected CADU recovery: {info['cadu_bytes']} bytes, "
                                 f"ASM errors: {info.get('cadu_asm_errors')}")
    for name, shape in expected.items():
        if dimensions.get(name) != shape:
            raise AssertionError(f"Expected nonconstant {name} {shape}, got {dimensions.get(name)}")


def main():
    mode=sys.argv[1]
    report=Path(sys.argv[2]).resolve()
    info={"mode":mode,"status":"failed"}
    try:
        with tempfile.TemporaryDirectory(prefix="sat-replay-") as directory:
            decode(Path(directory),mode,info)
        info["status"]="passed"
    except Exception as exc:
        info["error"]=str(exc)
        raise
    finally:
        report.write_text(json.dumps(info,indent=2)+"\n")
        print(json.dumps(info),flush=True)


if __name__=="__main__":
    main()
