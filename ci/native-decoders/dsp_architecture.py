"""Standalone native IQ and RNNoise tests: do not depend on a pycsdr install."""
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import platform
import sys
import time

import numpy as np
from scipy.io import wavfile
from scipy.signal import resample_poly

ROOT = Path(__file__).resolve().parents[2]


def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


native = load("csdr.module.native_dsp", "csdr/module/native_dsp.py")
neural = load("csdr.module.neural_nr", "csdr/module/neural_nr.py")


def iq_test():
    rng = np.random.default_rng(17)
    samples = (rng.standard_normal(1000003) + 1j*rng.standard_normal(1000003)).astype(np.complex64)
    backend = native.backend()
    assert backend != "numpy", "Native library did not load"
    if platform.machine() in ("aarch64", "arm64"):
        assert backend == "neon", backend
    if platform.machine() in ("x86_64", "AMD64") and "avx2" in Path("/proc/cpuinfo").read_text().split():
        assert backend == "avx2", backend
    for length in (1, 2, 3, 4, 5, 7, 16, 1000003):
        inp = samples[:length]
        for gain, phase in ((0, 0), (3, 11), (-6, -19)):
            actual = native.correct_iq(inp, gain, phase)
            expected = native.correct_iq(inp, gain, phase, reference=True)
            np.testing.assert_allclose(actual, expected, rtol=2e-6, atol=2e-6)
            p = math.radians(phase)
            independent = inp.real + 1j*(inp.imag*10**(-gain/20)-inp.real*math.sin(p))/math.cos(p)
            np.testing.assert_allclose(actual, independent, rtol=2e-6, atol=2e-6)
    started = time.perf_counter()
    for _ in range(12):
        native.correct_iq(samples, 3, 11)
    throughput = len(samples)*12/(time.perf_counter()-started)
    assert throughput > 2e6, throughput
    return {"backend": backend, "complex_samples_per_second": throughput}


def speech_test(path):
    assert neural.available(), "RNNoise library did not load"
    rate, raw = wavfile.read(path)
    if raw.ndim > 1:
        raw = raw.astype(np.float64).mean(axis=1)
    clean = raw.astype(np.float64)
    clean /= max(1., np.max(np.abs(clean)))
    g = math.gcd(rate, 12000)
    clean = resample_poly(clean, 12000//g, rate//g).astype(np.float32)
    clean *= 0.4/max(np.max(np.abs(clean)), 1e-6)
    assert len(clean) >= 12000
    rng = np.random.default_rng(17)
    noise = rng.standard_normal(len(clean)).astype(np.float32)
    noise *= np.sqrt(np.mean(clean**2)/max(np.mean(noise**2), 1e-12))
    noisy = clean + noise
    def run(block):
        nr = neural.NeuralNR(12000)
        assert nr.error is None
        padded = np.pad(noisy, (0, 12000*nr.delay_ms//1000))
        data = np.concatenate([nr.process(padded[i:i+block], 1.) for i in range(0, len(padded), block)])
        delay = 12000*nr.delay_ms//1000
        return data[delay:delay+len(clean)], delay
    out, delay = run(113)
    aligned, _ = run(480)
    assert np.isfinite(out).all()
    np.testing.assert_allclose(out, aligned, atol=1e-6, rtol=1e-5)
    assert np.sqrt(np.mean(out**2)) > 1e-5, "Output is silent"
    def snr(est):
        return float(10*np.log10(np.sum(clean**2)/max(np.sum((est-clean)**2), 1e-12)))
    def si_sdr(est):
        ref = clean - np.mean(clean)
        est = est - np.mean(est)
        target = ref*np.dot(est, ref)/max(np.dot(ref, ref), 1e-12)
        return float(10*np.log10(max(np.sum(target**2), 1e-12)/max(np.sum((est-target)**2), 1e-12)))
    # Report quality metrics, rather than assume improvement for every noise and recording.
    return {"source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "rate_hz": 12000, "samples": len(clean), "alignment_samples": delay,
            "input_snr_db": snr(noisy), "output_snr_db": snr(out),
            "input_si_sdr_db": si_sdr(noisy), "output_si_sdr_db": si_sdr(out),
            "chunk_invariant": True}


if __name__ == "__main__":
    report = {"architecture": platform.machine(), "iq": iq_test(),
              "speech": speech_test(Path(sys.argv[1]))}
    Path("dsp-architecture-report.json").write_text(json.dumps(report, indent=2)+"\n")
    print(json.dumps(report, indent=2))
