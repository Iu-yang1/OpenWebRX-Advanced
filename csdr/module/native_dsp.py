"""Optional packaged native DSP library; the NumPy path remains compatible."""
import ctypes
import math
import os
from functools import lru_cache
import numpy as np

FLOAT_P = ctypes.POINTER(ctypes.c_float)
NATIVE_DIR = "/usr/lib/openwebrx-advanced"


@lru_cache(maxsize=1)
def kernels():
    path = os.environ.get("OWRX_DSP_KERNELS", NATIVE_DIR+"/libowrx_dsp.so")
    try:
        lib = ctypes.CDLL(path)
    except OSError:
        return None
    for fn in (lib.owrx_iq_correct, lib.owrx_iq_reference):
        fn.argtypes = [FLOAT_P, FLOAT_P, ctypes.c_size_t, ctypes.c_float, ctypes.c_float, ctypes.c_float]
        fn.restype = None
    lib.owrx_dsp_backend.restype = ctypes.c_char_p
    return lib


def backend():
    lib = kernels()
    return lib.owrx_dsp_backend().decode("ascii") if lib else "numpy"


def correct_iq(x, gain_db, phase_deg, reference=False):
    phase = math.radians(phase_deg)
    invgain = 10**(-gain_db/20)
    sine, invcos = math.sin(phase), 1/math.cos(phase)
    lib = kernels()
    if lib is None:
        return (x.real+1j*(x.imag*invgain-x.real*sine)*invcos).astype(np.complex64)
    source = np.ascontiguousarray(x, dtype=np.complex64)
    result = np.empty_like(source)
    fn = lib.owrx_iq_reference if reference else lib.owrx_iq_correct
    fn(source.ctypes.data_as(FLOAT_P), result.ctypes.data_as(FLOAT_P), source.size, invgain, sine, invcos)
    return result
