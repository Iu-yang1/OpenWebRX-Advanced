"""Streaming receiver interference suppression using native NumPy/SciPy kernels.

NB is complex IF (after decimation, before channel filtering).
Manual notch and ANF are real mono audio filters, before resampling/encoding.
"""
import math
import threading
import logging
import time

import numpy as np
from scipy.signal import iirnotch, lfilter

from csdr.module import Module
from pycsdr.types import Format

logger = logging.getLogger(__name__)


def blank_impulses(samples, threshold_db):
    """Median magnitude reference; blank isolated samples above the amplitude ratio."""
    magnitude = np.abs(samples)
    reference = float(np.median(magnitude))
    reference = max(reference, 1e-12)
    return np.where(magnitude > reference * 10 ** (threshold_db / 20), 0, samples).astype(np.complex64)


class AudioNotches:
    """Stateful IIR notch filters; ANF detects persistent narrow spectral peaks."""
    def __init__(self, rate):
        self.rate = rate
        self.manual = ()
        self.auto = False
        self.width = 50
        self.filters = {}
        self.history = np.empty(0, dtype=np.float32)
        self.candidate = None
        self.hits = 0
        self.auto_frequency = None
        self.fft_size = max(256, int(rate * 0.25))

    def configure(self, manual, auto, width):
        self.manual = tuple(manual)
        self.width = width
        if self.auto != auto:
            self.history = np.empty(0, dtype=np.float32)
            self.candidate = None
            self.hits = 0
            self.auto_frequency = None
        self.auto = auto

    def _detect(self, samples):
        self.history = np.concatenate((self.history, samples))
        while self.history.size >= self.fft_size:
            block = self.history[:self.fft_size]
            self.history = self.history[self.fft_size:]
            spectrum = np.abs(np.fft.rfft(block * np.hanning(self.fft_size))) ** 2
            resolution = self.rate / self.fft_size
            first = max(2, int(math.ceil(100 / resolution)))
            last = min(len(spectrum) - 2, int(0.45 * self.rate / resolution))
            if last <= first:
                continue
            band = spectrum[first:last]
            peak = first + int(np.argmax(band))
            floor = float(np.median(band))
            # 20 dB prominence and concentration within three bins.
            local = float(np.sum(spectrum[peak-1:peak+2]))
            total = float(np.sum(band))
            frequency = peak * resolution
            if total > 0 and spectrum[peak] > max(floor * 100, 1e-20) and local > total * 0.12:
                if self.candidate is not None and abs(frequency-self.candidate) <= 2*resolution:
                    self.hits += 1
                else:
                    self.candidate, self.hits = frequency, 1
                if self.hits >= 3:
                    if self.auto_frequency is None or abs(self.auto_frequency-frequency) > 2*resolution:
                        self.auto_frequency = frequency
            else:
                self.hits = 0
                self.candidate = None
                self.auto_frequency = None

    def process(self, samples):
        if self.auto:
            self._detect(samples)
        targets = list(self.manual)
        if self.auto and self.auto_frequency is not None and all(abs(f-self.auto_frequency)>self.width for f in targets):
            targets.append(self.auto_frequency)
        keys = [(float(f), float(self.width)) for f in targets if 0 < f < self.rate / 2]
        self.filters = {key: self.filters[key] for key in keys if key in self.filters}
        result = samples
        for key in dict.fromkeys(keys):
            if key not in self.filters:
                f, width = key
                b, a = iirnotch(f, max(0.1, f / width), fs=self.rate)
                self.filters[key] = (b, a, np.zeros(2))
            b, a, zi = self.filters[key]
            result, zi = lfilter(b, a, result, zi=zi)
            self.filters[key] = b, a, zi
        return result.astype(np.float32, copy=False)


class InterferenceModule(Module):
    """PyCSDR buffer adapter; one native sample block in, same sample count out."""
    def __init__(self, format, rate, config):
        super().__init__()
        self.format = format
        self.rate = rate
        self.config = config
        self.lock = threading.Lock()
        self.lifecycle = threading.RLock()
        self.worker = None
        self.halt = threading.Event()
        self.engine = AudioNotches(rate) if format == Format.FLOAT else None
        self.samples_processed = 0
        self.samples_blanked = 0
        self.detected_frequency = None

    def getStats(self):
        with self.lock:
            return {"samples": self.samples_processed, "blanked": self.samples_blanked,
                    "auto_frequency": self.detected_frequency}

    def getInputFormat(self):
        return self.format

    def getOutputFormat(self):
        return self.format

    def configure(self, config):
        with self.lock:
            self.config = config

    def _halt(self):
        if self.worker is not None:
            self.halt.set()
            if self.reader is not None:
                self.reader.stop()
            self.worker.join()
            self.worker = None

    def _start(self):
        if self.reader is not None and self.writer is not None:
            self.reader.resume()
            self.halt.clear()
            self.worker = threading.Thread(target=self.run, name="interference-dsp")
            self.worker.start()

    def setReader(self, reader):
        with self.lifecycle:
            if self.reader is reader:
                return
            self._halt()
            super().setReader(reader)
            self._start()

    def setWriter(self, writer):
        with self.lifecycle:
            if self.writer is writer:
                return
            self._halt()
            super().setWriter(writer)
            self._start()

    def stop(self):
        with self.lifecycle:
            self._halt()
            super().stop()

    def process(self, samples, config):
        if self.engine is None:
            output = blank_impulses(samples, config["threshold_db"]) if config["enabled"] else samples
            blanked = int(np.count_nonzero((samples != 0) & (output == 0))) if config["enabled"] else 0
            return output, {"blanked": blanked, "auto_frequency": None}
        self.engine.configure(config["frequencies"], config["auto"], config["width"])
        return self.engine.process(samples), {"blanked": 0, "auto_frequency": self.engine.auto_frequency}

    def run(self):
        dtype = np.float32 if self.format == Format.FLOAT else np.complex64
        while not self.halt.is_set():
            reader, writer = self.reader, self.writer
            if reader is None or writer is None:
                break
            try:
                data = reader.read()
                if data is None or not len(data):
                    break
                samples = np.frombuffer(data, dtype=dtype).copy()
                with self.lock:
                    config = self.config
                output, stats = self.process(samples, config)
                with self.lock:
                    self.samples_processed += len(samples)
                    self.samples_blanked += stats.get("blanked", 0)
                    self.detected_frequency = stats.get("auto_frequency")
                    self.extra_stats = stats
                for start in range(0, len(output), 4096):
                    payload = output[start:start+4096].tobytes()
                    while not self.halt.is_set():
                        try:
                            writer.write(payload)
                            break
                        except BufferError:
                            self.halt.wait(0.002)
            except (BrokenPipeError, ValueError):
                if not self.halt.is_set():
                    logger.exception("Interference DSP stream ended")
                break


class EnhancementModule(InterferenceModule):
    """Same native-buffer lifetime adapter for optional audio/complex IF engines."""
    def __init__(self, format, rate, config, stage):
        from csdr.module.advanced_dsp import AudioEngine, IfEngine
        super().__init__(format, rate, config)
        self.stage = stage
        self.processor = (AudioEngine(rate, format == Format.COMPLEX_FLOAT, config)
                          if stage == "audio" else IfEngine(rate, config))
        self.extra_stats = {}

    def stop(self):
        with self.lifecycle:
            super().stop()
            # Release large recurrent model states after the worker is joined,
            # even when a retired graph is still referenced by another object.
            if hasattr(self.processor, "close"):
                self.processor.close()
            self.processor = None

    def process(self, samples, config):
        start = time.perf_counter()
        if self.processor is None:
            from csdr.module.advanced_dsp import AudioEngine, IfEngine
            self.processor = (AudioEngine(self.rate, self.format == Format.COMPLEX_FLOAT, config)
                              if self.stage == "audio" else IfEngine(self.rate, config))
        self.processor.configure(config)
        output = self.processor.process(samples)
        elapsed = time.perf_counter()-start
        power_in = max(float(np.mean(np.abs(samples)**2)), 1e-20)
        power_out = max(float(np.mean(np.abs(output)**2)), 1e-20)
        stats = self.processor.stats()
        stats.update(rms_in_dbfs=10*math.log10(power_in), rms_out_dbfs=10*math.log10(power_out),
                     processing_ms=1000*elapsed, realtime_factor=elapsed*self.rate/len(samples))
        return output, stats

    def getStats(self):
        with self.lock:
            return {"samples": self.samples_processed, **self.extra_stats}


class StereoNotchModule(InterferenceModule):
    """Independent persistent-tone detectors/notches for stereo audio, not IQ."""
    def __init__(self, rate, config):
        super().__init__(Format.COMPLEX_FLOAT, rate, config)
        self.channels = [AudioNotches(rate), AudioNotches(rate)]

    def process(self, samples, config):
        outputs = []
        for channel, data in zip(self.channels, (samples.real, samples.imag)):
            channel.configure(config["frequencies"], config["auto"], config["width"])
            outputs.append(channel.process(data))
        frequencies = [channel.auto_frequency for channel in self.channels]
        return (outputs[0]+1j*outputs[1]).astype(np.complex64), {
            "blanked": 0, "auto_frequency": next((f for f in frequencies if f is not None), None),
            "auto_frequencies": frequencies}

    def getStats(self):
        with self.lock:
            return {"samples": self.samples_processed, "blanked": 0,
                    "auto_frequency": self.detected_frequency, **getattr(self, "extra_stats", {})}


class SamCarrierModule(InterferenceModule):
    def __init__(self, rate, config):
        from csdr.module.sam import CarrierTracker, AdaptiveCarrierTracker
        super().__init__(Format.COMPLEX_FLOAT, rate, config)
        tracker = AdaptiveCarrierTracker if config.get("adaptive", False) else CarrierTracker
        self.tracker = tracker(rate, config["bandwidth_hz"], config.get("sideband", "both"))
        self.extra_stats = {"active": True, "locked": False}

    def process(self, samples, config):
        result = self.tracker.process(samples)
        return result, self.tracker.stats()

    def getStats(self):
        with self.lock:
            return {"samples": self.samples_processed, **self.extra_stats}


class ReceiveAfcModule(InterferenceModule):
    def __init__(self, rate, config):
        from csdr.module.receive_afc import ReceiveAfc
        super().__init__(Format.COMPLEX_FLOAT, rate, config)
        self.tracker = ReceiveAfc(rate, config)
        self.active_config = config
        self.extra_stats = self.tracker.stats()

    def process(self, samples, config):
        if config != self.active_config:
            from csdr.module.receive_afc import ReceiveAfc
            self.tracker = ReceiveAfc(self.rate, config)
            self.active_config = config
        return self.tracker.process(samples), self.tracker.stats()

    def getStats(self):
        with self.lock:
            return {"samples": self.samples_processed, **self.extra_stats}
