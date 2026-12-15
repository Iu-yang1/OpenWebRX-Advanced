"""Bounded offline diagnostic sweep for the unresolved original A_2_1 fixture."""
import json
from pathlib import Path
import re
import sys
import tempfile

import numpy as np
from scipy.io import wavfile
from scipy.signal import hilbert

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"station-acceptance"))
from replay import JS8, JS8_FIXTURES, fetch, run
from js8py import Js8


def main():
    report=Path(sys.argv[1]).resolve()
    results=[]
    with tempfile.TemporaryDirectory(prefix="js8-diagnose-") as tmp:
        root=Path(tmp)
        blob=dict(JS8_FIXTURES)["A_2_1.wav"]
        audio=root/"input.wav"
        fixture=fetch(JS8,"media/tests/A_2_1.wav",blob,audio)
        rate, samples=wavfile.read(audio)
        if rate!=12000 or samples.ndim!=1:
            raise ValueError("Expected original 12 kHz mono fixture")
        samples=samples.astype(np.float64)
        rms=float(np.sqrt(np.mean(samples*samples)))
        peak=float(np.max(np.abs(samples)))
        print({"sample_rate":rate,"samples":len(samples),"rms":rms,"peak":peak},flush=True)
        signal=hilbert(samples)
        time=np.arange(len(samples))/rate
        # Investigate timing, frequency and level separately from production.
        # No fabricated messages, no relaxed known-answer assertion.
        for dt,df,gain in [(0,0,1),(0,0,2),(0,0,4)]+[(dt,df,1) for dt in (-.75,-.5,-.25,0,.25,.5,.75) for df in (-50,0,50)]:
            trial=(signal*np.exp(2j*np.pi*df*time)).real*gain
            shift=round(dt*rate)
            if shift>0:
                trial=np.pad(trial,(shift,0))[:len(samples)]
            elif shift<0:
                trial=np.pad(trial[-shift:],(0,-shift))
            case=root/f"case-{len(results)}"
            case.mkdir()
            path=case/"261214_000000.wav"
            wavfile.write(path,rate,np.clip(trial,-32768,32767).astype(np.int16))
            output=run(["owrx-js8","-8","-b","A","-d","3","-L","0","-H","5000",str(path)],case)
            count=re.findall(r"<DecodeFinished>\s+(\d+)",output)
            messages=[str(Js8().parse_message(line)) for line in output.splitlines()
                      if len(line)>=46 and line[:6].isdigit()]
            row={"dt":dt,"df":df,"gain":gain,"decoded":int(count[-1]) if count else 0,"messages":messages}
            results.append(row)
            print(json.dumps(row),flush=True)
            report.write_text(json.dumps({"fixture":fixture,"results":results},indent=2)+"\n")
    if not any(row["decoded"]>=1 and len(row["messages"])==row["decoded"] for row in results):
        raise AssertionError("A_2_1 remains undecoded across bounded diagnostic sweep")


if __name__=="__main__":
    main()
