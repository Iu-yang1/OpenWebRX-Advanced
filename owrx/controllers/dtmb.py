"""Shared DTMB demodulation for authenticated observation clients."""
from contextlib import contextmanager
import json
import math
import os
import queue
import shutil
import subprocess
import threading
from types import SimpleNamespace

from owrx.controllers.observation import ObservationController, MANAGER, MAX_BYTES, RESERVE_BYTES, root
from owrx.dtmb_guide import guide
from owrx.dtmb_recording import TransportRecording
from owrx.observation_native import NativeObservation
from owrx.sdr import SdrService


class Multiplex:
    def __init__(self, source, width, frequency):
        self.frequency = frequency
        request = SimpleNamespace(kind="iq", source_id=source, mode="dtmb")
        self.channel = NativeObservation(SdrService.getSource(source), request)
        self.width = width
        self.clients = set()
        self.stop = threading.Event()
        self.status = "Waiting for IQ"
        self.decoder = None
        self.plot = ""

    def pump(self):
        try:
            while not self.stop.is_set():
                block = self.channel.read()
                if not block:
                    break
                self.decoder.stdin.write(block)
        except (RuntimeError, OSError) as error:
            self.status = str(error)
        finally:
            self.decoder.stdin.close()

    def report(self):
        for line in self.decoder.stderr:
            message = line.decode(errors="replace").strip()
            if message.startswith("plot "):
                self.plot = message[5:]
            elif message.startswith("Lock "):
                self.status = message

    def publish(self, data):
        with lock:
            for subscriber in list(self.clients):
                try:
                    subscriber.put_nowait(data)
                except queue.Full:
                    self.clients.remove(subscriber)

    def run(self):
        try:
            self.channel.open(self.stop)
            rate, center, _ = self.channel.snapshot
            offset = self.frequency - center
            if abs(offset) * 2 + self.width * 1000000 > rate:
                raise ValueError("Channel outside current profile")
            self.status = f"{self.frequency} Hz · searching"
            with subprocess.Popen(["openwebrx-dtmb", str(rate), str(self.width),
                                   os.getenv("OWRX_DTMB_THREADS", "4"), str(offset)],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE) as self.decoder:
                producer = threading.Thread(target=self.pump, daemon=True)
                producer.start()
                threading.Thread(target=self.report, daemon=True).start()
                try:
                    pending = bytearray()
                    while data := self.decoder.stdout.read1(65536):
                        pending.extend(data)
                        size = len(pending) // 188 * 188
                        if size:
                            self.publish(bytes(pending[:size]))
                            del pending[:size]
                finally:
                    self.channel.cancel()
                    self.decoder.terminate()
                    producer.join()
        finally:
            self.stop.set()
            self.channel.close()


lock = threading.Lock()
active = {}


@contextmanager
def subscribe(key):
    subscriber = queue.Queue(128)
    with lock:
        mux = active.get(key)
        if mux is None or mux.stop.is_set():
            mux = active[key] = Multiplex(*key)
            threading.Thread(target=mux.run, daemon=True).start()
        mux.clients.add(subscriber)
    try:
        yield mux, subscriber
    finally:
        with lock:
            mux.clients.discard(subscriber)
            if not mux.clients and active.get(key) is mux:
                del active[key]
                mux.stop.set()
                mux.channel.cancel()


class TelevisionController(ObservationController):
    def indexAction(self):
        query = self.request.query
        source = query["source"][0]
        width = int(query.get("width", ["8"])[0])
        radio = SdrService.getSource(source)
        if not radio or width not in (6, 8):
            raise ValueError("Unknown radio or DTMB width")
        props = radio.getProps()
        center = int(props["center_freq"])
        frequency = int(query.get("frequency", ["0"])[0]) or center
        if abs(frequency - center) * 2 + width * 1000000 > props["samp_rate"]:
            raise ValueError("DTMB channel outside active SDR passband")
        key = source, width, frequency
        mode = query.get("mode", ["ts"])[0]
        if mode == "status":
            with lock:
                mux = active.get(key)
                status = mux.status if mux else "Idle"
            return self.reply({"status": status, "plot": mux.plot if mux else ""})
        if mode not in ("ts", "mp4", "scan", "record"):
            raise ValueError("Invalid DTMB source, width or output")
        if radio.getProps()["samp_rate"] < width * 1000000:
            raise ValueError("Select a wider SDR profile for DTMB")
        if not shutil.which("openwebrx-dtmb") or (mode == "mp4" and not shutil.which("ffmpeg")):
            raise ValueError("Missing openwebrx-dtmb or FFmpeg")
        if mode == "record":
            if self.request.method != "POST":
                raise ValueError("POST required")
            duration = float(query.get("duration", ["0"])[0])
            limit = int(query.get("limit", [MAX_BYTES])[0])
            if not math.isfinite(duration) or duration < 0 or not 188 <= limit <= MAX_BYTES:
                raise ValueError("Invalid duration or recording size")
            adapter = TransportRecording(subscribe(key), frequency, duration)
            request = SimpleNamespace(analysis=None, container="ts", max_bytes=limit, duration=0)
            job = MANAGER.start(request, adapter, root(), reserve_bytes=RESERVE_BYTES)
            return self.reply(job.status(), 201)
        program = int(query.get("program", ["0"])[0])
        audio = int(query.get("audio", ["0"])[0])
        if not 0 <= program <= 65535 or audio < 0:
            raise ValueError("Invalid program or audio index")
        with subscribe(key) as (mux, subscriber):
            try:
                first = subscriber.get(timeout=12)
            except queue.Empty:
                return self.reply({"error": mux.status}, 504)
            if mode == "scan":
                return self.scan(subscriber, first)
            self.handler.send_response(200)
            self.handler.send_header("Content-Type", "video/mp4" if mode == "mp4" else "video/mp2t")
            self.handler.send_header("Cache-Control", "no-store")
            self.handler.send_header("Connection", "close")
            self.handler.end_headers()
            self.handler.close_connection = True
            try:
                if mode == "ts":
                    self.forward(mux, subscriber, first, self.handler.wfile)
                else:
                    self.play(mux, subscriber, first, program, audio)
            except (OSError, queue.Empty):
                return

    def scan(self, subscriber, first):
        sample = bytearray(first)
        while len(sample) < 2 * 1024 * 1024:
            try:
                sample.extend(subscriber.get(timeout=1))
            except queue.Empty:
                break
        probe = subprocess.run(
            ["ffprobe", "-loglevel", "error", "-f", "mpegts", "-show_programs",
             "-of", "json", "pipe:0"], input=sample, stdout=subprocess.PIPE, timeout=10)
        if probe.returncode:
            raise ValueError("Failed to identify MPEG-TS programs")
        events = guide(sample)
        programs = []
        for item in json.loads(probe.stdout)["programs"]:
            programs.append({
                "id": item["program_id"],
                "name": item.get("tags", {}).get("service_name", ""),
                "events": events.get(item["program_id"], []),
                "audio": [stream.get("tags", {}).get("language", "Audio") + " · " +
                          stream.get("codec_name", "?") for stream in item["streams"]
                          if stream.get("codec_type") == "audio"],
                "codecs": [stream.get("codec_name", "?") for stream in item["streams"]]
            })
        self.reply({"programs": programs})

    @staticmethod
    def forward(mux, subscriber, data, output):
        while not mux.stop.is_set() and subscriber in mux.clients:
            output.write(data)
            data = subscriber.get(timeout=10)

    def play(self, mux, subscriber, first, program, audio):
        selector = f"0:p:{program}" if program else "0"
        args = ["ffmpeg", "-loglevel", "error", "-f", "mpegts", "-i", "pipe:0",
                "-map", selector + ":v:0", "-map", selector + f":a:{audio}?",
                "-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency",
                "-pix_fmt", "yuv420p", "-g", "25", "-c:a", "aac", "-f", "mp4",
                "-movflags", "frag_keyframe+empty_moov+default_base_moof", "pipe:1"]
        with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as video:
            def feed():
                try:
                    self.forward(mux, subscriber, first, video.stdin)
                except (OSError, queue.Empty):
                    pass
                finally:
                    video.stdin.close()

            writer = threading.Thread(target=feed, daemon=True)
            writer.start()
            try:
                while block := video.stdout.read1(65536):
                    self.handler.wfile.write(block)
            finally:
                video.terminate()
                writer.join()
