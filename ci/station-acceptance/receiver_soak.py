"""Exercise the complete receiver service with a paced local RTL-TCP IQ source."""
import asyncio
import json
import os
from pathlib import Path
import signal
import socket
import struct
from statistics import median
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

import numpy as np
import websockets

RATE = 250000
CENTER = 145500000
CLIENTS = 4


def rtl_source(listener, stop):
    t = np.arange(RATE, dtype=np.float64) / RATE
    phase = 2.0 * np.pi * 1000 * t + 2.0 * np.sin(2.0 * np.pi * 1000 * t)
    data = np.column_stack((127 + 80*np.cos(phase), 127 + 80*np.sin(phase))).astype(np.uint8).tobytes()
    listener.settimeout(0.5)
    while not stop.is_set():
        try:
            conn, _ = listener.accept()
        except socket.timeout:
            continue
        except OSError:
            return
        with conn:
            conn.settimeout(2)
            try:
                conn.sendall(b"RTL0" + struct.pack(">II", 5, 0))
                started = time.monotonic()
                sent = 0
                while not stop.is_set():
                    offset = sent % len(data)
                    block = data[offset:offset+RATE//5]
                    conn.sendall(block)
                    sent += len(block)
                    if stop.wait(max(0, started + sent/(2*RATE) - time.monotonic())):
                        break
            except OSError as exc:
                print("RTL-TCP client disconnected:", exc, flush=True)
                continue


def proc_stats(pid):
    status = Path(f"/proc/{pid}/status").read_text()
    metrics = {line.split(":")[0]: int(line.split()[1])
               for line in status.splitlines() if line.startswith(("VmRSS:", "Threads:"))}
    metrics["fds"] = len(list(Path(f"/proc/{pid}/fd").iterdir()))
    # PSS avoids double-counting aliased shared ring-buffer mappings in RSS.
    memory = Path(f"/proc/{pid}/smaps_rollup").read_text()
    metrics.update({line.split(":")[0]: int(line.split()[1])
                    for line in memory.splitlines()
                    if line.startswith(("Pss:", "Private_Dirty:", "Anonymous:"))})
    shared_maps = [line.split() for line in Path(f"/proc/{pid}/maps").read_text().splitlines()
                   if "rw-s" in line and "/dev/zero" in line]
    metrics["ring_mappings"] = len(shared_maps)
    metrics["ring_virtual_kib"] = sum(
        (int(row[0].split("-")[1], 16) - int(row[0].split("-")[0], 16)) // 1024
        for row in shared_maps)
    return metrics


async def session(uri, duration, number):
    from owrx.advanced_dsp import DEFAULT_AUDIO, DEFAULT_IF, DEFAULT_AGC, DEFAULT_SAM
    counts = {"fft": 0, "audio": 0, "nonzero_audio": 0, "switches": 0, "active_dsp_status": 0, "neural_active_status": 0, "deepfilter_frames": 0}
    advanced = number != 0
    settings = {"output_rate": 12000, "hd_output_rate": 48000}
    if advanced:
        algorithm = {2: "adaptive", "reconnect": "deepfilternet", 1: "rnnoise"}.get(number, "spectral")
        settings.update(audio_enhancement={**DEFAULT_AUDIO, "nr": algorithm, "highpass": 200,
                                           "lowpass": 4500, "eq_mid": 3, "leveler": True},
                        if_enhancement={**DEFAULT_IF, "dc": True, "wide_nb": number == 2,
                                        "notch": True, "notch_hz": -3200},
                        native_agc={**DEFAULT_AGC, "attack_ms": 5, "release_ms": 200},
                        agc_profile="Custom", sam_tracking={**DEFAULT_SAM, "enabled": True})
    async with websockets.connect(uri, open_timeout=20, close_timeout=5, max_size=2**22) as ws:
        await ws.send("SERVER DE CLIENT type=receiver")
        deadline = time.monotonic()+60
        configured = False
        while time.monotonic() < deadline:
            message = await asyncio.wait_for(ws.recv(), timeout=20)
            if isinstance(message, str) and message.startswith("{"):
                payload = json.loads(message)
                if payload.get("type") == "config":
                    config = payload.get("value", {})
                    if config.get("sdr_id") == "replay" or config.get("samp_rate") == RATE:
                        configured = True
                        break
        if not configured:
            raise AssertionError("Receiver did not advertise replay SDR")
        await ws.send(json.dumps({"type":"connectionproperties","params":settings}))
        modes = [("nfm",-4500,4500), ("am",-4500,4500), ("usb",300,2700), ("sam",-4500,4500)]
        async def select_mode(index, start=False):
            mode, low, high = modes[index % len(modes)]
            msg = {"type":"dspcontrol","params":{"mod":mode,"offset_freq":0,
                   "squelch_level":-150,"low_cut":low,"high_cut":high}}
            if start:
                msg["action"] = "start"
            await ws.send(json.dumps(msg))
        await select_mode(0, True)
        start = time.monotonic()
        last_audio = last_fft = start
        next_switch = start+30
        next_status = start+5
        while time.monotonic()-start < duration:
            now = time.monotonic()
            if now >= next_switch:
                counts["switches"] += 1
                await select_mode(counts["switches"])
                next_switch += 30
            if advanced and now >= next_status:
                await ws.send(json.dumps({"type": "dspstatus"}))
                next_status += 5
            try:
                message = await asyncio.wait_for(ws.recv(), timeout=5)
            except asyncio.TimeoutError:
                message = None
            if isinstance(message, str) and message.startswith("{"):
                payload = json.loads(message)
                if payload.get("type") == "dspstatus":
                    stages = payload["value"]["advanced"]
                    if all(stages[name]["active"] and stages[name].get("samples", 0) > 0 for name in ("audio", "front", "if")):
                        counts["active_dsp_status"] += 1
                    audio = stages["audio"]
                    if advanced and algorithm in ("deepfilternet", "rnnoise"):
                        if audio.get("nr_error"):
                            raise AssertionError(f"Client {number}: neural backend failed: {audio}")
                        if audio.get("nr") == algorithm and audio.get("nr_active"):
                            counts["neural_active_status"] += 1
                            if algorithm == "deepfilternet":
                                counts["deepfilter_frames"] = max(counts["deepfilter_frames"], audio.get("inference_frames", 0))
            if isinstance(message, bytes) and message:
                if message[0] == 1:
                    counts["fft"] += 1
                    last_fft = time.monotonic()
                elif message[0] == 2:
                    counts["audio"] += 1
                    last_audio = time.monotonic()
                    raw = message[1:]
                    if len(raw)%2 == 0 and np.any(np.frombuffer(raw, dtype="<i2")):
                        counts["nonzero_audio"] += 1
            if time.monotonic()-min(last_audio,last_fft) > 25:
                raise AssertionError(f"Client {number}: audio or FFT stalled: {counts}")
        if advanced and not counts["active_dsp_status"]:
            raise AssertionError(f"Client {number}: no active DSP sample telemetry")
        if advanced and algorithm in ("deepfilternet", "rnnoise") and not counts["neural_active_status"]:
            raise AssertionError(f"Client {number}: neural backend was never active: {counts}")
        if advanced and algorithm == "deepfilternet" and not counts["deepfilter_frames"]:
            raise AssertionError(f"Client {number}: DeepFilterNet never inferred a frame")
        if min(counts["fft"], counts["audio"], counts["nonzero_audio"]) == 0:
            raise AssertionError(f"Client {number}: missing data: {counts}")
    print(f"client {number}: {counts}", flush=True)
    return counts


async def run_clients(uri, duration, pid):
    metrics = []
    async def sample_resources():
        for _ in range(duration//15+2):
            metrics.append(proc_stats(pid))
            await asyncio.sleep(15)
    monitor = asyncio.create_task(sample_resources())
    try:
        async def reconnect():
            results = []
            remaining = duration
            while remaining:
                interval = min(60, remaining)
                results.append(await session(uri, interval, "reconnect"))
                remaining -= interval
            return results
        results = await asyncio.gather(*(session(uri,duration,i) for i in range(CLIENTS-1)),reconnect())
        return {"sessions": results, "resource_samples": metrics}
    finally:
        monitor.cancel()
        try:
            await monitor
        except asyncio.CancelledError:
            monitor.cancel()


def verify_resources(result, before, after, duration):
    rss = [sample["VmRSS"] for sample in result["client_results"]["resource_samples"]]
    result["memory_kib"] = {"peak": max(rss + [after["VmRSS"]]),
                            "retained_delta": after["VmRSS"] - before["VmRSS"],
                            "second_half_delta": rss[-1] - rss[len(rss)//2]}
    pss = [sample["Pss"] for sample in result["client_results"]["resource_samples"]]
    result["memory_kib"]["pss_retained_delta"] = after["Pss"] - before["Pss"]
    if duration >= 600 and len(pss) >= 12:
        window = max(3, len(pss)//8)
        midpoint = len(pss)//2
        growth = median(pss[-window:]) - median(pss[midpoint:midpoint+window])
        result["memory_kib"]["steady_pss_growth"] = growth
        # Catch the observed sustained growth without counting initial
        # receiver startup allocations against the steady-state budget.
        if growth > 32 * 1024:
            raise AssertionError(f"Persistent PSS growth: {growth} KiB")
    result["memory_kib"]["ring_retained_kib"] = after["ring_virtual_kib"] - before["ring_virtual_kib"]
    if result["memory_kib"]["ring_retained_kib"] > 64 * 1024:
        raise AssertionError("Retired DSP graphs retained more than 64 MiB of virtual ring mappings")
    if after["fds"] > before["fds"]+8 or after["Threads"] > before["Threads"]+8:
        raise AssertionError("Unexpected persistent FD/thread growth")


def main():
    duration = int(sys.argv[1])
    if duration < 60:
        raise ValueError("Soak must run for at least 60 seconds")
    report = Path(sys.argv[2]).resolve()
    log_path = report.with_name("receiver.log")
    with tempfile.TemporaryDirectory(prefix="receiver-soak-") as tmp, socket.socket() as listener:
        root = Path(tmp)
        data, scratch = root/"data", root/"tmp"
        data.mkdir()
        scratch.mkdir()
        listener.bind(("127.0.0.1", 0))
        listener.listen(5)
        rtl_port = listener.getsockname()[1]
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            web_port = probe.getsockname()[1]
        (root/"core.conf").write_text(f"[core]\ndata_directory={data}\ntemporary_directory={scratch}\nlog_level=INFO\n[web]\nport={web_port}\nipv6=false\nbind_address=127.0.0.1\n")
        settings = {"version":8, "sdrs":{"replay":{"name":"Local IQ replay","type":"rtl_tcp",
                    "remote":f"127.0.0.1:{rtl_port}","always-on":True,"rf_gain":0,
                    "profiles":{"test":{"name":"Soak","center_freq":CENTER,"samp_rate":RATE,
                    "start_freq":CENTER,"start_mod":"nfm","tuning_step":"5000"}}}},
                    "audio_compression":"none","fft_compression":"none","max_clients":12,
                    "max_clients_per_ip":12,"bot_ban_enabled":False,"report_clients":False,
                    "report_radio":False,"services_enabled":False,"gps_updates":False,
                    "wifi_enable_ap":False,"aprs_igate_enabled":False,"pskreporter_enabled":False,
                    "wsprnet_enabled":False,"sondehub_enabled":False,"mqtt_enabled":False,
                    "aisreporter_enabled":False,"rig_enabled":False,"eibi_bookmarks_range":0,"repeater_range":0}
        (data/"settings.json").write_text(json.dumps(settings))
        stop = threading.Event()
        feeder = threading.Thread(target=rtl_source,args=(listener,stop),daemon=True)
        feeder.start()
        # No Wi-Fi hardware or external marker databases in the CI container.
        # The HTTP server, native connector, SDR source, DSP and WebSocket code are real.
        entry = "from owrx.__main__ import main; from owrx.markers import Markers; Markers.start=staticmethod(lambda:None); Markers.stop=staticmethod(lambda:None); from owrx.wifi import WiFi; WiFi.startConnectionCheck=lambda *a,**k:None; raise SystemExit(main())"
        url=f"http://127.0.0.1:{web_port}/"
        result={"status":"failed","seconds":duration,"clients":CLIENTS}
        with log_path.open("w+b") as log:
            proc = subprocess.Popen([sys.executable,"-c",entry,"-c",str(root/"core.conf")],
                                    stdout=log,stderr=log,start_new_session=True)
            try:
                last_http_error = None
                for _ in range(120):
                    if proc.poll() is not None:
                        raise RuntimeError(f"Receiver exited {proc.returncode}")
                    try:
                        with urllib.request.urlopen(url,timeout=2) as response:
                            if response.status == 200:
                                break
                    except OSError as exc:
                        last_http_error = exc
                        time.sleep(.5)
                else:
                    raise RuntimeError("HTTP receiver did not start") from last_http_error
                before=proc_stats(proc.pid)
                result["before"]=before
                result["client_results"]=asyncio.run(run_clients(f"ws://127.0.0.1:{web_port}/ws/",duration,proc.pid))
                time.sleep(10)
                after=proc_stats(proc.pid)
                result["after"]=after
                verify_resources(result, before, after, duration)
                proc.send_signal(signal.SIGTERM)
                if proc.wait(45) != 0:
                    raise AssertionError("Receiver did not stop normally")
                result["status"]="passed"
            except Exception as exc:
                result["error"]=str(exc)
                raise
            finally:
                if proc.poll() is None:
                    os.killpg(proc.pid,signal.SIGTERM)
                    try:
                        proc.wait(10)
                    except subprocess.TimeoutExpired:
                        os.killpg(proc.pid,signal.SIGKILL)
                        proc.wait()
                stop.set()
                feeder.join(3)
                report.write_text(json.dumps(result,indent=2)+"\n")
                print(json.dumps(result),flush=True)
                log.seek(0)
                print(log.read().decode(errors="replace")[-16000:],flush=True)


if __name__ == "__main__":
    main()
