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
    print("SatDump command:",args,flush=True)
    log=root/"satdump.log"
    with log.open("w") as f:
        proc=subprocess.run(args,stdout=f,stderr=subprocess.STDOUT,timeout=480,check=False)
    info["exit_code"]=proc.returncode
    print(log.read_text(errors="replace")[-10000:],flush=True)
    if proc.returncode:
        raise AssertionError(f"SatDump exited {proc.returncode}")
    images=[]
    for path in output.rglob("*.png"):
        with Image.open(path) as image:
            pixels=np.asarray(image)
            if pixels.size and np.ptp(pixels)>0:
                images.append({"file":str(path.relative_to(output)),"width":image.width,"height":image.height})
    info["images"]=images
    info["cadu_bytes"]=sum(p.stat().st_size for p in output.rglob("*.cadu"))
    if mode.startswith("apt"):
        if not any("raw_sync" in p["file"] and p["width"]>=2000 and p["height"]>=2 for p in images):
            raise AssertionError("No valid synchronized APT image")
    elif not images or info["cadu_bytes"]<1024:
        raise AssertionError("No decoded Meteor images and CADU frames")
    info["boundary"]="Offline SatDump CLI; current Meteor M2-x and live pipe are not covered by the legacy fixture"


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
