"""Shared DTMB demodulation for authenticated observation clients."""
from contextlib import contextmanager
import json
import logging
import math
import os
import queue
import shutil
import subprocess
import threading
from types import SimpleNamespace

from owrx.controllers.observation import ObservationController, MANAGER, MAX_BYTES, RESERVE_BYTES, root
from owrx.dtmb_guide import probe_programs
from owrx.dtmb_video import watch
from owrx.dtmb_recording import TransportRecording
from owrx.observation_native import NativeObservation
from owrx.sdr import SdrService


class Multiplex:
    def __init__(self, source, width, frequency, threads, compute):
        self.threads = threads
        self.compute = compute
        self.frequency = frequency
        request = SimpleNamespace(kind="iq", source_id=source, mode="dtmb")
        self.channel = NativeObservation(SdrService.getSource(source), request)
        self.width = width
        self.clients = set()
        self.retirement = None
        self.stop = threading.Event()
        self.status = "Waiting for IQ"
        self.decoder = None
        self.plot = ""
        self.metrics = []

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
            if self.channel.configuration_changed():
                self.channel.cancel()
                return
            message = line.decode(errors="replace").strip()
            if message.startswith("plot "):
                self.plot = message[5:]
            elif message.startswith("metrics "):
                self.metrics = json.loads(message[8:])
            elif message.startswith("Reacquiring"):
                logging.info("%s Hz: %s", self.frequency, message)
            elif message.startswith("Lock "):
                self.status = message

    def publish(self, data):
        with lock:
            for subscriber in list(self.clients):
                try:
                    subscriber.put_nowait(data)
                except queue.Full:
                    logging.warning("DTMB %s Hz subscriber exceeded TS buffer", self.frequency)
                    self.clients.remove(subscriber)

    def dispatch(self):
        # Budget the queue in TS packets, independent of LDPC callback size.
        # 128 x 348 packets holds 9.3 s at 7.22 Mbps during probing.
        while data := self.decoder.stdout.read(348 * 188):
            size = len(data) // 188 * 188
            if size:
                self.publish(data[:size])

    def run(self):
        try:
            self.channel.open(self.stop, direct_iq=True)
            rate, center, _ = self.channel.snapshot
            offset = self.frequency - center
            if abs(offset) * 2 + (self.width or 6) * 1000000 > rate:
                raise ValueError("Channel outside current profile")
            self.status = f"{self.frequency} Hz · searching"
            direct = self.channel.iq_socket
            if self.channel.cancelled.is_set():
                return
            with subprocess.Popen(["openwebrx-dtmb", str(rate), str(self.width),
                                   str(self.threads), str(offset), str(self.compute)],
                                  stdin=direct if direct is not None else subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE) as self.decoder:
                producer = None
                if direct is None:
                    producer = threading.Thread(target=self.pump, daemon=True)
                    producer.start()
                threading.Thread(target=self.report, daemon=True).start()
                try:
                    self.dispatch()
                finally:
                    self.channel.cancel()
                    self.decoder.terminate()
                    if producer is not None:
                        producer.join()
        finally:
            self.stop.set()
            self.channel.close()


lock = threading.Lock()
active = {}


def retire(key, mux):
    with lock:
        if active.get(key) is mux and not mux.clients:
            del active[key]
            mux.stop.set()
            mux.channel.cancel()


@contextmanager
def subscribe(key):
    subscriber = queue.Queue(128)
    with lock:
        mux = active.get(key)
        if mux is None or mux.stop.is_set():
            mux = active[key] = Multiplex(*key)
            threading.Thread(target=mux.run, daemon=True).start()
        if mux.retirement:
            mux.retirement.cancel()
            mux.retirement = None
        mux.clients.add(subscriber)
    try:
        yield mux, subscriber
    finally:
        with lock:
            mux.clients.discard(subscriber)
            if not mux.clients and active.get(key) is mux:
                # Keep the demodulator locked across browser retries and SID changes.
                mux.retirement = threading.Timer(6, retire, args=(key, mux))
                mux.retirement.daemon = True
                mux.retirement.start()


class TelevisionController(ObservationController):
    def indexAction(self):
        query = self.request.query
        source = query["source"][0]
        width = int(query.get("width", ["8"])[0])
        radio = SdrService.getSource(source)
        if not radio or width not in (0, 6, 8):
            raise ValueError("Unknown radio or DTMB width")
        props = radio.getProps()
        center = int(props["center_freq"])
        frequency = int(query.get("frequency", ["0"])[0]) or center
        if abs(frequency - center) * 2 + (width or 6) * 1000000 > props["samp_rate"]:
            raise ValueError("DTMB channel outside active SDR passband")
        threads = int(query.get("threads", [""])[0] or os.getenv("OWRX_DTMB_THREADS", "0"))
        compute = int(query.get("compute", ["2"])[0])
        if not 0 <= threads <= 16 or compute not in (0, 1, 2):
            raise ValueError("Invalid LDPC settings")
        key = source, width, frequency, threads, compute
        mode = query.get("mode", ["ts"])[0]
        if mode == "status":
            with lock:
                mux = active.get(key)
                status = mux.status if mux else "Idle"
            return self.reply({"status": status, "plot": mux.plot if mux and query.get("details") != ["0"] else "",
                               "metrics": mux.metrics if mux else []})
        if mode not in ("ts", "mp4", "scan", "record"):
            raise ValueError("Invalid DTMB source, width or output")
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
        if mode == "mp4":
            return self.play(key, program, audio)
        with subscribe(key) as (mux, subscriber):
            try:
                first = subscriber.get(timeout=24)
            except queue.Empty:
                return self.reply({"error": mux.status}, 504)
            if mode == "scan":
                return self.scan(subscriber, first, frequency)
            self.stream_headers("video/mp2t")
            try:
                self.forward(mux, subscriber, first, self.handler.wfile)
            except (OSError, queue.Empty):
                return

    def stream_headers(self, content_type, notice=""):
        self.handler.send_response(200)
        self.handler.send_header("Content-Type", content_type)
        if notice:
            self.handler.send_header("X-DTMB-Notice", notice)
        self.handler.send_header("Cache-Control", "no-store")
        self.handler.send_header("Connection", "close")
        self.handler.end_headers()
        self.handler.close_connection = True

    def scan(self, subscriber, first, frequency):
        sample = bytearray(first)
        while len(sample) < 2 * 1024 * 1024:
            try:
                sample.extend(subscriber.get(timeout=1))
            except queue.Empty:
                break
        programs = probe_programs(sample)
        self.reply({"programs": programs, "frequency": frequency})

    @staticmethod
    def forward(mux, subscriber, data, output):
        while data and subscriber in mux.clients:
            output.write(data)
            if mux.stop.is_set() and subscriber.empty():
                break
            data = subscriber.get(timeout=18)

    def play(self, key, program, audio):
        remux = self.request.query.get("remux") == ["1"]
        with watch(key, program, audio, subscribe(key), remux) as (stream, client):
            try:
                first = client.get(timeout=48)
            except queue.Empty:
                first = None
            if first is None:
                return self.reply({"error": stream.error or "No signal lock"}, 422 if stream.error else 504)
            codecs = []
            if stream.media != "audio":
                pos = stream.init.find(b"avcC")
                profile = stream.init[pos+5:pos+8].hex() if pos >= 0 else "640028"
                codecs.append("avc1." + profile)
            if stream.media != "video":
                codecs.append("mp4a.40.2")
            kind = "audio" if stream.media == "audio" else "video"
            self.stream_headers(f'{kind}/mp4; codecs="{",".join(codecs)}"', stream.notice)
            try:
                self.handler.wfile.write(stream.init)
                self.forward(stream, client, first, self.handler.wfile)
            except (OSError, queue.Empty):
                return
