"""Reproducible first-stage benchmark of the actual current DSP engines."""
import argparse
import json
import platform
import time
import numpy as np
from csdr.module.advanced_dsp import AudioEngine, IfEngine
from owrx.advanced_dsp import DEFAULT_AUDIO, DEFAULT_IF
from owrx.spectrum_measurement import SpectrumEstimator


def measure(process, samples, rate, repetitions):
    for _ in range(8):
        process(samples)
    times = []
    cpu_start = time.process_time()
    for _ in range(repetitions):
        start = time.perf_counter()
        process(samples)
        times.append(time.perf_counter() - start)
    cpu = time.process_time() - cpu_start
    duration = len(samples) * repetitions / rate
    return {"frames": repetitions, "samples_per_frame": len(samples), "sample_rate": rate,
            "wall_rtf": sum(times) / duration, "cpu_rtf": cpu / duration,
            "samples_per_second": len(samples) * repetitions / sum(times),
            "p50_ms": float(np.percentile(times, 50) * 1000),
            "p95_ms": float(np.percentile(times, 95) * 1000),
            "p99_ms": float(np.percentile(times, 99) * 1000)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--frames", type=int, default=200)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    if args.frames < 1:
        parser.error("--frames must be positive")
    rng = np.random.default_rng(20261216)
    results = {}
    rate = 12000
    t = np.arange(1200) / rate
    audio = (0.1 * np.sin(2*np.pi*1000*t) + 0.03 * rng.normal(size=t.size)).astype(np.float32)
    for label, changes in (("spectral", {"nr": "spectral"}), ("nlms", {"nr": "adaptive"}),
                           ("anf", {"adaptive_anf": True}), ("leveler", {"leveler": True}),
                           ("eq", {"eq_low": -3, "eq_mid": 2, "eq_high": 3})):
        engine = AudioEngine(rate, False, {**DEFAULT_AUDIO, **changes})
        try:
            results[label] = measure(engine.process, audio, rate, args.frames)
        finally:
            engine.close()
    rate = 2000000
    iq = (rng.normal(size=16384) + 1j*rng.normal(size=16384)).astype(np.complex64) * 0.03
    engine = IfEngine(rate, {**DEFAULT_IF, "wide_nb": True, "dc": True, "iq_gain_db": 1.0})
    results["wide_if"] = measure(engine.process, iq, rate, args.frames)
    estimator = SpectrumEstimator(rate, len(iq))
    results["reference_fft"] = measure(estimator.estimate, iq, rate, args.frames)
    with open(args.output, "w", encoding="utf-8") as stream:
        json.dump({"platform": platform.platform(), "machine": platform.machine(), "numpy": np.__version__,
                   "seed": 20261216, "results": results}, stream, indent=2)


if __name__ == "__main__":
    main()
