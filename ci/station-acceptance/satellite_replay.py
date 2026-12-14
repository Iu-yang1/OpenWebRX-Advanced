"""Replay public weather-satellite captures with the packaged SatDump CLI."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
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


def decode(root, mode, info):
    output = root/"output"
    output.mkdir()
    if mode == "apt-iq":
        capture=root/"capture.zip"
        info["fixture"]=download(SOURCES[mode],capture)
        with zipfile.ZipFile(capture) as z:
            candidates=[p for p in z.namelist() if p.lower().endswith(".wav") and not p.startswith("__MACOSX")]
            if len(candidates)!=1:
                raise ValueError(f"Unexpected archive members: {z.namelist()}")
            wav=root/"apt.wav"
            wav.write_bytes(z.read(candidates[0]))
        target=root/"apt.cf32"
        info["iq"]=iq_wav(wav,target,50000)
        args=["satdump","noaa_apt","baseband",str(target),str(output),"--samplerate","50000","--baseband_format","cf32",
              "--satellite_number","19","--start_timestamp","1453457820"]
    elif mode == "apt-audio":
        wav=root/"apt.wav"
        info["fixture"]=download(SOURCES[mode],wav)
        rate, audio=wavfile.read(wav)
        if audio.ndim!=1 or rate<8000:
            raise ValueError("Expected mono discriminator WAV")
        info["audio_rate"]=rate
        args=["satdump","noaa_apt","audio_wav",str(wav),str(output),"--satellite_number","19","--start_timestamp","1627669440"]
    else:
        # Historical 2021 Meteor recording is legacy QPSK, not current M2-x OQPSK.
        wav=root/"meteor.wav"
        info["fixture"]=download(SOURCES[mode],wav)
        target=root/"meteor.cf32"
        info["iq"]=iq_wav(wav,target,150000)
        args=["satdump","meteor_m2_lrpt","baseband",str(target),str(output),"--samplerate","150000",
              "--baseband_format","cf32","--dc_block"]
    if info["fixture"]["sha256"] != SHA256[mode]:
        raise ValueError("Public fixture SHA256 differs from first recorded run")
    # The receiver's boundary is raw demodulation/decoding. Historical
    # map projections need a valid TLE from the recording epoch.
    # SatDump 1.2.2 loads a settings.json from its working directory.
    (root/"settings.json").write_text(json.dumps({
        "satdump_general":{"auto_process_products":{"value":False}}
    }))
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
    info["cadu_bytes"]=sum(p.stat().st_size for p in output.rglob("*.cadu"))
    if timed_out:
        raise AssertionError("SatDump timed out; recovered product inventory retained in report")
    if info["exit_code"]:
        raise AssertionError(f"SatDump exited {info['exit_code']}; recovered products retained in report")
    verify_products(mode, info)
    info["boundary"]="Offline raw signal and image decoding; georeferencing and current Meteor M2-x/live pipe excluded"
    if mode == "apt-iq":
        info["boundary"] += "; short IQ fixture does not exercise radiometric calibration"


def verify_products(mode, info):
    dimensions = {p["file"]: (p["width"], p["height"]) for p in info["images"]}
    if mode.startswith("apt"):
        rows = 6 if mode == "apt-iq" else 1525
        expected = {"raw_sync.png": (2080, rows), "APT-A.png": (909, rows),
                    "APT-B.png": (909, rows)}
    else:
        expected = {f"MSU-MR/MSU-MR-{n}.png": (1568, 1328) for n in (1, 2, 3)}
        if info["cadu_bytes"] != 1667072:
            raise AssertionError(f"Unexpected CADU size: {info['cadu_bytes']}")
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
