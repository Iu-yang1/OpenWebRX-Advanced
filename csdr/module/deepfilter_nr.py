"""Native DeepFilterNet3, independent recurrent state per listening channel."""
import ctypes
import math
import os
import weakref
from functools import lru_cache

import numpy as np

from csdr.module.native_dsp import FLOAT_P, NATIVE_DIR
from csdr.module.neural_nr import FrameResampler


@lru_cache(maxsize=1)
def library():
    try:
        lib = ctypes.CDLL(os.environ.get("OWRX_DEEPFILTER_LIB", NATIVE_DIR+"/libowrx_deepfilter.so"))
        lib.owrx_df_abi.argtypes = []
        lib.owrx_df_abi.restype = ctypes.c_uint32
        if lib.owrx_df_abi() != 1:
            return None
        lib.owrx_df_create.argtypes = []
        lib.owrx_df_create.restype = ctypes.c_void_p
        for name in ("owrx_df_frame", "owrx_df_rate", "owrx_df_delay"):
            fn = getattr(lib, name)
            fn.argtypes = [ctypes.c_void_p]
            fn.restype = ctypes.c_size_t
        lib.owrx_df_process.argtypes = [ctypes.c_void_p, FLOAT_P, FLOAT_P, ctypes.c_size_t]
        lib.owrx_df_process.restype = ctypes.c_float
        lib.owrx_df_free.argtypes = [ctypes.c_void_p]
        lib.owrx_df_free.restype = None
        return lib
    except (OSError, AttributeError):
        return None


def available():
    return library() is not None


@lru_cache(maxsize=1)
def _allocator_trim():
    # Ubuntu uses glibc. Return unused native heap pages after a heavyweight
    # model is destroyed, not on the real-time inference path.
    try:
        trim = ctypes.CDLL(None).malloc_trim
        trim.argtypes = [ctypes.c_size_t]
        trim.restype = ctypes.c_int
        return trim
    except AttributeError:
        return None


def _destroy_state(free, state):
    free(state)
    trim = _allocator_trim()
    if trim is not None:
        trim(0)


class DeepFilterNR:
    """48 kHz inference; chunk invariant, latency-aligned dry/wet mix.

    Construct the model on the audio worker on first use, not the WebSocket
    control thread. No model state is shared between clients or stereo channels.
    """
    def __init__(self, rate):
        self.rate = int(rate)
        self.lib = library()
        self.state = None
        self.error = None if self.lib is not None else "DeepFilterNet native library unavailable"
        self.snr_db = None
        self.delay_samples = 0
        self.delay_ms = 0.
        self.frames = 0
        self.initialized = False

    @property
    def active(self):
        return self.state is not None and self.error is None

    def _initialize(self):
        self.initialized = True
        if self.error:
            return
        self.state = self.lib.owrx_df_create()
        if not self.state:
            self.error = "DeepFilterNet3 model initialization failed"
            return
        self.finalizer = weakref.finalize(self, _destroy_state, self.lib.owrx_df_free, self.state)
        native_rate = self.lib.owrx_df_rate(self.state)
        self.hop = self.lib.owrx_df_frame(self.state)
        delay = self.lib.owrx_df_delay(self.state)
        if native_rate != 48000 or self.hop != 480 or delay > native_rate:
            self.error = "Unexpected DeepFilterNet model sample rate, hop or latency"
            self.finalizer()
            self.state = None
            return
        # At e.g. 11025 Hz, use 40 ms segments, each containing four native
        # hops. Ordinary 12/24/44.1/48 kHz audio uses 10 ms segments.
        segments_per_second = math.gcd(self.rate, 100)
        self.frame_size = self.rate//segments_per_second
        self.native_size = native_rate//segments_per_second
        self.up = FrameResampler(self.rate, native_rate, segments_per_second)
        self.down = FrameResampler(native_rate, self.rate, segments_per_second)
        self.delay_samples = round(delay*self.rate/native_rate) + self.frame_size
        if self.rate != native_rate:
            self.delay_samples += 2*self.frame_size
        self.delay_ms = 1000*self.delay_samples/self.rate
        self.pending = np.empty(0, np.float32)
        self.queue = np.zeros(self.frame_size, np.float32)
        self.dry = np.zeros(self.delay_samples, np.float32)

    def close(self):
        if self.state:
            self.finalizer()
            self.state = None
        self.initialized = True
        self.error = "DeepFilterNet state released"

    def process(self, x, strength):
        x = np.asarray(x, dtype=np.float32)
        if not self.initialized:
            self._initialize()
        if not self.delay_samples:
            return x
        # Once audio has been delayed, keep timing even if inference fails.
        dry = np.concatenate((self.dry, x))
        self.dry = dry[len(x):].copy()
        dry = dry[:len(x)]
        if self.error:
            return dry
        self.pending = np.concatenate((self.pending, x))
        count = self.pending.size//self.frame_size
        ready = [self.queue]
        for frame in self.pending[:count*self.frame_size].reshape(-1, self.frame_size):
            native = np.ascontiguousarray(np.clip(self.up.push(frame), -1, 1), dtype=np.float32)
            out = np.empty(self.native_size, np.float32)
            for start in range(0, self.native_size, self.hop):
                block = native[start:start+self.hop]
                target = out[start:start+self.hop]
                snr = self.lib.owrx_df_process(self.state, block.ctypes.data_as(FLOAT_P),
                                              target.ctypes.data_as(FLOAT_P), self.hop)
                if not math.isfinite(snr) or not np.isfinite(target).all():
                    self.error = "DeepFilterNet inference failed; delayed dry audio"
                    self.finalizer()
                    self.state = None
                    self.pending = self.queue = np.empty(0, np.float32)
                    return dry
                self.snr_db = float(snr)
                self.frames += 1
            ready.append(self.down.push(out))
        self.pending = self.pending[count*self.frame_size:].copy()
        joined = np.concatenate(ready)
        self.queue = joined[len(x):].copy()
        return strength*joined[:len(x)]+(1-strength)*dry
