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
from scipy.signal import resample_poly, butter, sosfilt, correlate, correlation_lags

ROOT = Path(__file__).resolve().parents[2]


def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


native = load("csdr.module.native_dsp", "csdr/module/native_dsp.py")
neural = load("csdr.module.neural_nr", "csdr/module/neural_nr.py")
deepfilter = load("csdr.module.deepfilter_nr", "csdr/module/deepfilter_nr.py")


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


def compare_speech(path):
    """Known speech with controlled HF-like interference, not an RF recording."""
    assert deepfilter.available(), "DeepFilterNet library did not load"
    rate, raw = wavfile.read(path)
    clean = raw.astype(np.float64)
    if clean.ndim > 1:
        clean = clean.mean(axis=1)
    g = math.gcd(rate, 12000)
    clean = resample_poly(clean, 12000//g, rate//g)
    sos = butter(4, (300,2700), btype="bandpass", fs=12000, output="sos")
    clean = sosfilt(sos, clean)
    clean = (clean*.32/max(np.max(np.abs(clean)),1e-12)).astype(np.float32)
    rng = np.random.default_rng(73)
    t = np.arange(len(clean))/12000
    noise = sosfilt(sos, rng.standard_normal(len(clean))).astype(np.float32)
    impulse = np.zeros_like(clean)
    impulse[::997] = 1
    interference = noise + .4*np.sin(2*np.pi*1700*t) + 2*sosfilt(sos, impulse)
    def scores(reference, signal):
        snr = 10*np.log10(np.sum(reference**2)/max(np.sum((signal-reference)**2),1e-12))
        ref = reference-np.mean(reference)
        est = signal-np.mean(signal)
        projection = ref*np.dot(ref,est)/max(np.dot(ref,ref),1e-12)
        si = 10*np.log10(max(np.sum(projection**2),1e-12)/max(np.sum((est-projection)**2),1e-12))
        return {"snr_db":float(snr),"si_sdr_db":float(si)}
    def evaluate(factory, noisy, chunk, strength=1.):
        init = time.perf_counter()
        nr = factory(12000)
        nr.process(np.empty(0,np.float32),strength)
        init = time.perf_counter()-init
        assert nr.error is None, nr.error
        delay = round(nr.delay_ms*12)
        padded = np.pad(noisy,(0,delay))
        start = time.perf_counter()
        y = np.concatenate([nr.process(padded[i:i+chunk],strength)
                            for i in range(0,len(padded),chunk)])
        factor = (time.perf_counter()-start)*12000/len(padded)
        assert nr.error is None and np.isfinite(y).all()
        if isinstance(nr,deepfilter.DeepFilterNR):
            assert nr.active and nr.frames >= len(noisy)//120
            assert factor < 1., ("DeepFilterNet cannot keep up in mono",factor)
        return y[delay:delay+len(noisy)], {"delay_ms":nr.delay_ms,
                "initialization_seconds":init,"realtime_factor":factor}
    results = []
    for input_snr in (-5,0,5):
        noise = interference*np.sqrt(np.mean(clean**2)/np.mean(interference**2))*10**(-input_snr/20)
        noisy = (clean+noise).astype(np.float32)
        # Keep the input inside normalized PCM without changing the target SNR.
        peak = max(1.,float(np.max(np.abs(noisy))))
        noisy, reference = noisy/peak, clean/peak
        row = {"input": scores(reference,noisy), "target_snr_db": input_snr}
        for name,factory in (("rnnoise",neural.NeuralNR),("deepfilternet",deepfilter.DeepFilterNR)):
            y, perf = evaluate(factory,noisy,480)
            row[name] = {**scores(reference,y), **perf}
            assert np.sqrt(np.mean(y**2)) > 1e-6, (name,"silent output")
            if input_snr == 0 and name == "deepfilternet":
                other,_ = evaluate(factory,noisy,113)
                np.testing.assert_allclose(y,other,atol=2e-6,rtol=2e-5)
                dry,_ = evaluate(factory,noisy,173,0.)
                np.testing.assert_array_equal(dry,noisy)
                # Measure the residual lag on actual speech independently of
                # the theoretical STFT+lookahead+resampler latency.
                c = correlate(y,reference,mode="full",method="fft")
                lags = correlation_lags(len(y),len(reference),mode="full")
                mask = np.abs(lags) <= 240
                row[name]["residual_lag_samples"] = int(lags[mask][np.argmax(np.abs(c[mask]))])
                row[name]["chunk_invariant"] = True
        results.append(row)
    return {"source_sha256":hashlib.sha256(path.read_bytes()).hexdigest(),
            "rate_hz":12000,"passband_hz":[300,2700],
            "interference":"band-limited AWGN + tone + impulses","cases":results}


if __name__ == "__main__":
    report = {"architecture": platform.machine(), "iq": iq_test(),
              "speech": speech_test(Path(sys.argv[1]))}
    if os.environ.get("OWRX_REQUIRE_DEEPFILTER") == "1" or deepfilter.available():
        report["speech_comparison"] = compare_speech(Path(sys.argv[1]))
    Path("dsp-architecture-report.json").write_text(json.dumps(report, indent=2)+"\n")
    print(json.dumps(report, indent=2))
