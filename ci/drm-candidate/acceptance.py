#!/usr/bin/env python3
"""Black-box Dream CLI/socket/PCM contract against public xHE-AAC capture."""
import argparse
import array
import hashlib
import json
import math
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import threading
import time

def status_reader(path, proc, output, errors, stop):
    try:
        while not stop.is_set() and not path.is_socket() and proc.poll() is None:
            time.sleep(.05)
        if stop.is_set() or not path.is_socket(): return
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
            s.settimeout(.5)
            s.connect(str(path))
            pending=b""
            while not stop.is_set():
                try: chunk=s.recv(65536)
                except TimeoutError: continue
                if not chunk: break
                pending+=chunk
                while b"\n" in pending:
                    line,pending=pending.split(b"\n",1)
                    obj=json.loads(line)
                    assert all(k in obj for k in ("timestamp","status","signal","frequency","media")),obj
                    output.append(obj)
    except Exception as exc:
        errors.append(repr(exc))

def stop_process(proc):
    if proc.poll() is None:
        proc.terminate()
        try: proc.wait(4)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(4)

def env_for(root):
    env={**os.environ,"HOME":str(root)}
    env.pop("DISPLAY",None)
    env.pop("LD_LIBRARY_PATH",None)
    return env

def pipe_test(binary,root):
    status=root/"pipe.sock"
    log=root/"pipe.log"
    messages,errors=[],[]
    done=threading.Event()
    with log.open("wb") as err:
        p=subprocess.Popen([binary,"-c","6","--sigsrate","48000","--audsrate","48000",
            "-I","-","-O","-","--status-socket",status],stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,stderr=err,cwd=root,env=env_for(root),start_new_session=True)
        thread=threading.Thread(target=status_reader,args=(status,p,messages,errors,done),daemon=True)
        thread.start()
        try:
            fd=p.stdin.fileno()
            inode=os.readlink(f"/proc/self/fd/{fd}")
            os.set_blocking(fd,False)
            sent=0
            deadline=time.monotonic()+10
            while time.monotonic()<deadline:
                assert p.poll() is None,f"Dream exited: {p.returncode}"
                assert os.readlink(f"/proc/{p.pid}/fd/0")==inode,"Lost IQ stdin"
                try: sent+=os.write(fd,bytes(4096))
                except BlockingIOError: pass
                time.sleep(.02)
            assert sent>=384000,sent
            assert len(messages)>=2 and not errors,(len(messages),errors)
        finally:
            done.set()
            p.stdin.close()
            stop_process(p)
            thread.join(2)
    print("Anonymous IQ pipe:",sent,"bytes; status messages:",len(messages))
    return {"bytes":sent,"status_messages":len(messages)}

def replay(binary,fixture,root,channel):
    status=root/f"replay-{channel}.sock"
    pcm=root/f"replay-{channel}.pcm"
    log=root/f"replay-{channel}.log"
    messages,errors=[],[]
    done=threading.Event()
    with pcm.open("wb") as out,log.open("wb") as err:
        p=subprocess.Popen([binary,"-c",str(channel),"-f",fixture,"--audsrate","48000",
            "-O","-","--status-socket",status],stdin=subprocess.DEVNULL,stdout=out,
            stderr=err,cwd=root,env=env_for(root),start_new_session=True)
        thread=threading.Thread(target=status_reader,args=(status,p,messages,errors,done),daemon=True)
        thread.start()
        try:
            deadline=time.monotonic()+35
            while p.poll() is None and time.monotonic()<deadline: time.sleep(.1)
            if p.poll() is not None: assert p.returncode==0,p.returncode
        finally:
            done.set()
            stop_process(p)
            thread.join(2)
    samples=array.array("h")
    with pcm.open("rb") as f:
        raw=f.read()
    assert len(raw)%4==0,"Not stereo s16 PCM"
    samples.frombytes(raw)
    if os.sys.byteorder!="little": samples.byteswap()
    # Nonzero alone is not enough: resolute2 emitted near-silent noise.
    block=96000
    rms=[math.sqrt(sum(float(x)*x for x in samples[i:i+block])/block)
         for i in range(0,len(samples)-block+1,block)]
    audible=sum(x>=100 for x in rms)
    services=[s for m in messages for s in m.get("service_list",[]) if s.get("audio_coding")==3 and s.get("is_audio")]
    msc_ok=sum(m.get("status",{}).get("msc")==0 for m in messages)
    result={"channel":channel,"samples":len(samples),"peak":max(map(abs,samples),default=0),
        "rms_per_second":rms,"audible_seconds":audible,"xhe_services":services,
        "status_messages":len(messages),"status_errors":errors,"msc_status_zero":msc_ok}
    (root/f"replay-{channel}.json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result,ensure_ascii=False))
    return result

def main():
    p=argparse.ArgumentParser()
    p.add_argument("binary",type=Path)
    p.add_argument("fixture",type=Path)
    p.add_argument("report",type=Path)
    args=p.parse_args()
    binary=args.binary.resolve()
    fixture=args.fixture.resolve()
    assert fixture.open("rb").read(4)==b"fLaC","SourceForge response is not FLAC"
    args.report.mkdir(parents=True,exist_ok=True)
    root=args.report.resolve()
    pipe=pipe_test(binary,root)
    # File may contain real IF or complex IQ: try native channel selections,
    # with the selected convention recorded in the report.
    for channel in (0,6,7):
        result=replay(binary,fixture,root,channel)
        if result["xhe_services"] and not result["status_errors"] and result["audible_seconds"]>=5:
            (root/"acceptance.json").write_text(json.dumps({"pipe":pipe,
                "fixture_sha256":hashlib.sha256(fixture.read_bytes()).hexdigest(),
                "binary_sha256":hashlib.sha256(binary.read_bytes()).hexdigest(),
                "real_xhe_replay":result,"station":"pending"},indent=2)+"\n")
            return
    raise SystemExit("No independently verified xHE-AAC audible PCM from the public fixture")
if __name__=="__main__":
    main()
