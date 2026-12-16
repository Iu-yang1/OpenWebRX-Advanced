"""Observation jobs outlive the UI when started as server recordings.

The producer owns the native reader and copies blocks; an independent consumer
writes disk or websocket data. Overload ends only the observation, not RX.
"""
from dataclasses import dataclass
from queue import Queue, Empty, Full
from pathlib import Path
from threading import Event, Lock, Thread
from uuid import uuid4
import math
import shutil
import logging
from owrx.signal_stream import AF_MODES, DIGITAL_VOICE_IF_RATES, RecordingWriter, pack_frame, utc_now
from owrx.gain_metadata import MeasuredIQBlock

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CaptureRequest:
    source_id: str
    kind: str
    frequency: int
    sample_rate: int
    mode: str
    low_cut: int
    high_cut: int
    duration: float
    max_bytes: int
    container: str
    dsp: dict
    analysis: dict | None = None
    stream_samples: bool = True

    @classmethod
    def parse(cls, value, limit):
        kind = value.get("kind", "if")
        mode = value.get("mode", "usb")
        source_id = value.get("source_id")
        frequency = value.get("frequency", 0)
        rate = value.get("sample_rate", 12000)
        low, high = value.get("low_cut", -3000), value.get("high_cut", 3000)
        duration = value.get("duration", 60)
        max_bytes = value.get("max_bytes", limit)
        container = value.get("container", "wav" if kind == "af" else "sigmf")
        if not isinstance(source_id, str) or not source_id or kind not in ("iq", "if", "af"):
            raise ValueError("Invalid source or capture kind")
        if any(type(v) is not int for v in (frequency, rate, low, high, max_bytes)):
            raise ValueError("Frequency, rate, cuts and byte limit must be integers")
        if frequency < 0 or rate < 1000 or max_bytes < 8 or max_bytes > limit:
            raise ValueError("Invalid frequency/rate or station byte limit exceeded")
        if type(duration) not in (int, float) or not math.isfinite(duration) or duration < 0:
            raise ValueError("Invalid duration")
        if kind == "af" and mode in ("wfm", "bcfm") and not 32000 <= rate <= 48000:
            raise ValueError("Broadcast FM audio rate must be 32000–48000 Hz")
        if_rate = (192000 if mode in ("wfm", "bcfm") else DIGITAL_VOICE_IF_RATES.get(mode, rate)) if kind == "af" else rate
        if kind == "af" and mode in DIGITAL_VOICE_IF_RATES and not 8000 <= rate <= 48000:
            raise ValueError("Digital voice audio rate must be 8000–48000 Hz")
        if kind != "iq" and not -if_rate/2 <= low < high <= if_rate/2:
            raise ValueError("Passband outside requested channel sample rate")
        if kind == "af" and mode not in AF_MODES:
            raise ValueError("Unsupported independent AF mode: " + str(mode))
        if container not in ("wav", "sigmf") or container == "wav" and kind != "af":
            raise ValueError("Invalid recording container")
        if container == "wav" and max_bytes > 0xffffffff - 36:
            raise ValueError("WAV RIFF size limit exceeded; use SigMF for larger recordings")
        dsp = value.get("dsp", {})
        if not isinstance(dsp, dict):
            raise ValueError("Invalid DSP snapshot")
        analysis = value.get("analysis")
        stream_samples = value.get("stream_samples", True)
        if type(stream_samples) is not bool or not stream_samples and analysis is None:
            raise ValueError("Analysis-only stream requires analyzer parameters")
        if analysis is not None:
            if kind == "af" or not isinstance(analysis, dict):
                raise ValueError("Normalized analyzer requires complex IQ/IF")
            analysis = parse_analysis(analysis)
        return cls(source_id, kind, frequency, rate, mode, low, high, duration, max_bytes, container, dsp, analysis, stream_samples)


def parse_analysis(value):
    size = value.get("fft_size", 4096)
    fps = value.get("fps", 5)
    vbw = value.get("vbw_hz", 0)
    window = value.get("window", "hann")
    bins = value.get("include_bins", False)
    if type(size) is not int or size < 256 or size > 65536 or size & (size - 1):
        raise ValueError("FFT size must be a power of two from 256 to 65536")
    if type(fps) not in (int,float) or not math.isfinite(fps) or not 1 <= fps <= 30:
        raise ValueError("Analyzer frame rate must be 1–30 Hz")
    if type(vbw) not in (int,float) or not math.isfinite(vbw) or not 0 <= vbw <= fps/2:
        raise ValueError("Invalid video bandwidth")
    if window not in ("rectangular","hann","blackman","flattop") or type(bins) is not bool:
        raise ValueError("Invalid FFT window or bin export flag")
    result = {"fft_size":size,"fps":fps,"vbw_hz":vbw,"window":window,"include_bins":bins}
    for key in ("channel_low","channel_high"):
        if key in value:
            if type(value[key]) not in (int,float) or not math.isfinite(value[key]):
                raise ValueError("Invalid channel measurement bound")
            result[key] = value[key]
    return result


class CaptureJob:
    def __init__(self, request, adapter, directory=None, send=None, reserve_bytes=0):
        self.id = uuid4().hex
        self.request = request
        self.adapter = adapter
        self.directory = Path(directory) if directory is not None else None
        self.send = send
        self.reserve_bytes = reserve_bytes
        self.halt = Event()
        self.done = Event()
        self.lock = Lock()
        self.queue = Queue(maxsize=16)
        self.state = "starting"
        self.reason = None
        self.samples = 0
        self.files = []
        self.descriptor = None
        self.thread = Thread(target=self.run, name="observation-" + self.id, daemon=True)

    def status(self):
        with self.lock:
            return {"id": self.id, "state": self.state, "reason": self.reason,
                    "samples": self.samples, "files": list(self.files),
                    "background": self.directory is not None,
                    "descriptor": self.descriptor.as_dict() if self.descriptor else None}

    def stop(self, reason="stopped", failed=False):
        with self.lock:
            if self.reason is None or failed:
                self.reason = reason
            self.halt.set()
        self.adapter.cancel()

    def _consumer(self, descriptor):
        writer = None
        analyzer = None
        try:
            if self.request.analysis is not None:
                from owrx.spectrum_measurement import StreamingSpectrum
                analyzer = StreamingSpectrum(descriptor, self.request.analysis)
            if self.directory is not None:
                writer = RecordingWriter(self.directory, self.id, descriptor, self.request.container)
            if self.send:
                self.send({"type": "started", "id": self.id, "descriptor": descriptor.as_dict(),
                           "host_datetime": utc_now()})
            seq, index = 0, 0
            while not self.done.is_set() or not self.queue.empty():
                try:
                    block = self.queue.get(timeout=0.1)
                except Empty:
                    continue
                measured = isinstance(block, MeasuredIQBlock)
                payload = block.payload if measured else block
                if writer is not None:
                    if shutil.disk_usage(self.directory).free < self.reserve_bytes + len(payload):
                        raise OSError("Recording disk reserve reached")
                    writer.write(payload, index)
                if analyzer is not None and self.send:
                    for frame in analyzer.push(payload, block.spans if measured else ()):
                        self.send(frame)
                if self.send and self.request.stream_samples:
                    if measured:
                        self.send(block.metadata())
                    self.send(pack_frame(descriptor, seq, index, payload))
                index += len(payload) // descriptor.frame_bytes
                seq += 1
                with self.lock:
                    self.samples = index
        except (OSError, ValueError, RuntimeError) as exc:
            self.stop("sink_error: " + str(exc), failed=True)
        finally:
            if writer:
                try:
                    files = writer.close(self.reason or "eof")
                    with self.lock:
                        self.files = files
                except (OSError, ValueError) as exc:
                    self.stop("finalize_error: " + str(exc), failed=True)

    def _produce(self, descriptor):
        limit = self.request.max_bytes // descriptor.frame_bytes
        if self.request.duration:
            limit = min(limit, max(1, int(self.request.duration * descriptor.sample_rate)))
        total = 0
        epoch = None
        measured_stream = None
        while not self.halt.is_set() and total < limit:
            data = self.adapter.read()
            if self.halt.is_set():
                break
            if not data:
                self.stop("source_eof")
                break
            measured = isinstance(data, MeasuredIQBlock)
            if measured_stream is not None and measured_stream != measured:
                raise ValueError("Observation sample metadata contract changed")
            measured_stream = measured
            if measured:
                if descriptor.kind != "iq" or data.sample_start != total:
                    raise ValueError("Discontinuous measured IQ capture")
                if epoch is not None and data.epoch != epoch:
                    raise ValueError("Measured IQ hardware epoch changed")
                epoch = data.epoch
                data = data.prefix(min(data.count, limit-total))
                count = data.count
            else:
                if len(data) % descriptor.frame_bytes:
                    raise ValueError("Native buffer returned partial sample")
                data = data[:(limit-total)*descriptor.frame_bytes]
                count = len(data) // descriptor.frame_bytes
            try:
                self.queue.put_nowait(data)
            except Full:
                self.stop("backpressure")
                break
            total += count
        if total == limit and not self.halt.is_set():
            self.stop("capture_limit")

    def run(self):
        consumer = None
        try:
            descriptor = self.adapter.open(self.halt)
            if self.halt.is_set():
                return
            with self.lock:
                self.descriptor = descriptor
                self.state = "running"
            consumer = Thread(target=self._consumer, args=(descriptor,), daemon=True)
            consumer.start()
            self._produce(descriptor)
        except (OSError, ValueError, RuntimeError, TimeoutError) as exc:
            self.stop("source_error: " + str(exc))
        finally:
            self.done.set()
            try:
                self.adapter.close()
            except Exception:
                logger.exception("Observation source cleanup failed")
                self.stop("cleanup_error", failed=True)
            if consumer:
                consumer.join()
            with self.lock:
                self.state = "finished" if self.reason in ("stopped", "capture_limit", "source_eof", "disconnect", "shutdown") else "failed"
            if self.send:
                try:
                    self.send({"type": "ended", **self.status()})
                except (OSError, RuntimeError):
                    logger.debug("Observation client already disconnected")


class ObservationManager:
    def __init__(self, maximum_jobs=2):
        self.maximum_jobs = maximum_jobs
        self.jobs = {}
        self.lock = Lock()

    def start(self, request, adapter, directory=None, send=None, reserve_bytes=0):
        with self.lock:
            active = sum(job.thread.is_alive() for job in self.jobs.values())
            if active >= self.maximum_jobs:
                raise ValueError("Configured observation concurrency limit reached")
            job = CaptureJob(request, adapter, directory, send, reserve_bytes)
            self.jobs[job.id] = job
            job.thread.start()
            return job

    def list(self):
        with self.lock:
            return [job.status() for job in self.jobs.values()]

    def stop(self, job_id):
        with self.lock:
            job = self.jobs.get(job_id)
        if job is None:
            raise ValueError("Unknown observation job")
        if job.thread.is_alive():
            job.stop()
        return job.status()

    def shutdown(self):
        with self.lock:
            jobs = list(self.jobs.values())
        for job in jobs:
            if job.thread.is_alive():
                job.stop("shutdown")
        for job in jobs:
            job.thread.join(timeout=15)
