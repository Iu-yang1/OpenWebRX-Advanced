"""LibriSpeech dev-clean recorded speech relative-CFO evaluation; no audio exported."""
import argparse
import importlib.util
import json
import math
from pathlib import Path
import numpy as np
from scipy import signal
import soundfile as sf

spec = importlib.util.spec_from_file_location("receive_afc",Path(__file__).resolve().parents[1]/"csdr/module/receive_afc.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
ReceiveAfc = module.ReceiveAfc


def evaluate(root):
    rng = np.random.default_rng(20261216)
    rate = 12000
    trials = []
    for speaker in sorted(root.iterdir()):
        if not speaker.is_dir():
            continue
        for file in sorted(speaker.rglob("*.flac"))[:3]:
            audio,fs = sf.read(file,dtype="float64")
            if audio.ndim>1:
                audio = audio.mean(axis=1)
            divisor = math.gcd(fs,rate)
            audio = signal.resample_poly(audio,rate//divisor,fs//divisor)[:rate*8]
            if len(audio)<rate*3:
                continue
            filtered = signal.sosfilt(signal.butter(4,[300,2700],fs=rate,btype="bandpass",output="sos"),audio)
            z = signal.hilbert(filtered)
            z /= max(np.sqrt(np.mean(abs(z)**2)),1e-12)
            t = np.arange(len(z))/rate
            for snr in (0,10,20):
                for sign in (1,-1):
                    delta = float(rng.uniform(-8,8))
                    phase = 2*np.pi*.5*delta*t*t
                    clean = (z if sign==1 else z.conj())*np.exp(1j*phase)
                    noise = (rng.normal(size=len(z))+1j*rng.normal(size=len(z)))*np.sqrt(.5/10**(snr/10))
                    x = (clean+noise).astype(np.complex64)
                    tracker = ReceiveAfc(rate,{"mode":"usb" if sign==1 else "lsb","target_hz":sign*800,
                        "channel_hz":3000,"range_hz":200,"ssb_relative":True,"ssb_pilot":False})
                    errors,base,locks = [],[],0
                    for start in range(0,len(x)-tracker.size+1,tracker.size):
                        tracker.process(x[start:start+tracker.size])
                        # Offset applied to the following frame; measure causally.
                        truth = delta*(start+tracker.size)/rate
                        errors.append(truth-tracker.offset)
                        base.append(truth)
                        locks += int(tracker.locked)
                    trials.append({"speaker":speaker.name,"source":file.name,"snr":snr,"side":sign,"drift_hz_s":delta,
                        "windows":len(errors),"locked":locks,"baseline_sq":float(np.sum(np.square(base))),
                        "corrected_sq":float(np.sum(np.square(errors)))})
    if not trials:
        raise ValueError("No eligible speech recordings")
    count = sum(v["windows"] for v in trials)
    return {"corpus":"LibriSpeech dev-clean (CC BY 4.0, OpenSLR 12)","trials":trials,
            "windows":count,"locked":sum(v["locked"] for v in trials),
            "baseline_rmse_hz":math.sqrt(sum(v["baseline_sq"] for v in trials)/count),
            "corrected_rmse_hz":math.sqrt(sum(v["corrected_sq"] for v in trials)/count)}


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    result = evaluate(args.root)
    args.output.write_text(json.dumps(result,indent=2),encoding="utf-8")
    print({k:v for k,v in result.items() if k!="trials"})
