"""RNNoise v0.1 (pinned model), continuous 10 ms frames with bounded state."""
import ctypes
import math
import os
import weakref
from functools import lru_cache
import numpy as np
from scipy.signal import firwin, resample_poly
from csdr.module.native_dsp import FLOAT_P, NATIVE_DIR


@lru_cache(maxsize=1)
def library():
    path = os.environ.get("OWRX_RNNOISE_LIB", NATIVE_DIR+"/librnnoise-owrx.so")
    try:
        lib = ctypes.CDLL(path)
    except OSError:
        return None
    lib.rnnoise_create.argtypes = []
    lib.rnnoise_create.restype = ctypes.c_void_p
    lib.rnnoise_destroy.argtypes = [ctypes.c_void_p]
    lib.rnnoise_destroy.restype = None
    lib.rnnoise_process_frame.argtypes = [ctypes.c_void_p, FLOAT_P, FLOAT_P]
    lib.rnnoise_process_frame.restype = ctypes.c_float
    return lib


def available():
    return library() is not None


@lru_cache(maxsize=32)
def resampling_taps(up, down):
    """Same Kaiser FIR as scipy.resample_poly's float32 default.

    Design once for each rational sample-rate pair rather than allocating a
    new filter on every 10 ms inference frame or client reconnect.
    """
    rate = max(up, down)
    taps = firwin(20*rate+1, 1./rate, window=("kaiser", 5.0)).astype(np.float32)
    taps.flags.writeable = False
    return taps


class FrameResampler:
    """Three adjacent segments; resample the middle with both boundaries."""
    def __init__(self, source, target, segments_per_second=100):
        self.source = source//segments_per_second
        self.target = target//segments_per_second
        divisor = math.gcd(source, target)
        self.up, self.down = target//divisor, source//divisor
        self.taps = resampling_taps(self.up, self.down) if self.up != self.down else None
        self.history = np.zeros(self.source*2, np.float32)

    def push(self, x):
        if self.source == self.target:
            return x
        context = np.concatenate((self.history, x))
        self.history = context[-2*self.source:].copy()
        y = resample_poly(context, self.up, self.down, window=self.taps)
        return y[self.target:2*self.target].astype(np.float32, copy=False)


class NeuralNR:
    def __init__(self, rate):
        self.rate = rate
        self.frame_size = rate//100
        self.lib = library()
        self.state = None
        self.vad = None
        self.error = None
        self.delay_ms = 20 if rate == 48000 else 40
        if self.lib is None:
            self.error = "RNNoise library unavailable"
        elif rate < 8000 or rate % 100:
            self.error = "RNNoise requires an integral 10 ms frame at this rate"
        else:
            self.state = self.lib.rnnoise_create()
            if not self.state:
                self.error = "RNNoise state allocation failed"
            else:
                self.finalizer = weakref.finalize(self, self.lib.rnnoise_destroy, self.state)
        self.pending = np.empty(0, np.float32)
        self.queue = np.zeros(self.frame_size, np.float32)
        self.dry = np.zeros(round(rate*self.delay_ms/1000), np.float32)
        self.up = FrameResampler(rate, 48000) if not self.error else None
        self.down = FrameResampler(48000, rate) if not self.error else None

    def close(self):
        if self.state:
            self.finalizer()
            self.state = None
        self.error = "RNNoise state released"

    def process(self, x, strength):
        if self.error:
            return x
        x = np.asarray(x, dtype=np.float32)
        self.pending = np.concatenate((self.pending, x))
        frames = self.pending.size//self.frame_size
        ready = [self.queue]
        for frame in self.pending[:frames*self.frame_size].reshape(-1, self.frame_size):
            native = np.ascontiguousarray(np.clip(self.up.push(frame), -1, 1)*32767, dtype=np.float32)
            out = np.empty(480, np.float32)
            self.vad = float(self.lib.rnnoise_process_frame(self.state, out.ctypes.data_as(FLOAT_P), native.ctypes.data_as(FLOAT_P)))
            ready.append(self.down.push(out/32767))
        self.pending = self.pending[frames*self.frame_size:].copy()
        joined = np.concatenate(ready)
        self.queue = joined[len(x):].copy()
        dry = np.concatenate((self.dry, x))
        self.dry = dry[len(x):].copy()
        return strength*joined[:len(x)]+(1-strength)*dry[:len(x)]
