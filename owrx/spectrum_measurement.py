"""Reference spectrum estimator for normalized complex IQ (not the legacy FFT).

A complex tone of magnitude 1 has 0 dBFS. The FFT is two-sided and shifted.
PSD integrates to the window-weighted mean squared magnitude (Parseval).
"""
import math
import numpy as np


def fft_window(size, name):
    if size < 2:
        raise ValueError("FFT size must be at least two")
    n = np.arange(size, dtype=np.float64)
    phase = 2 * np.pi * n / size
    if name == "rectangular":
        return np.ones(size)
    if name == "hann":
        return 0.5 - 0.5 * np.cos(phase)
    if name == "blackman":
        return 0.42 - 0.5 * np.cos(phase) + 0.08 * np.cos(2 * phase)
    if name == "flattop":
        return (0.21557895 - 0.41663158 * np.cos(phase)
                + 0.277263158 * np.cos(2 * phase)
                - 0.083578947 * np.cos(3 * phase)
                + 0.006947368 * np.cos(4 * phase))
    raise ValueError("Unknown FFT window")


def db(power):
    return 10 * np.log10(np.maximum(power, np.finfo(np.float64).tiny))


class SpectrumEstimator:
    def __init__(self, sample_rate, size, window="hann"):
        if not math.isfinite(sample_rate) or sample_rate <= 0:
            raise ValueError("Invalid sample rate")
        self.rate = float(sample_rate)
        self.size = size
        self.window = fft_window(size, window)
        self.bin_hz = self.rate / size
        self.coherent_gain = float(self.window.mean())
        self.window_power = float(np.dot(self.window, self.window))
        self.enbw_hz = self.rate * self.window_power / self.window.sum() ** 2
        self.frequencies = np.fft.fftshift(np.fft.fftfreq(size, 1 / self.rate))

    def estimate(self, samples):
        samples = np.asarray(samples)
        if samples.shape != (self.size,) or not np.iscomplexobj(samples):
            raise ValueError("Expected one complex IQ FFT frame")
        if not np.all(np.isfinite(samples)):
            raise ValueError("Nonfinite IQ")
        spectrum = np.fft.fftshift(np.fft.fft(samples * self.window))
        power = np.abs(spectrum) ** 2
        return power / self.window.sum() ** 2, power / (self.rate * self.window_power)

    def channel_power(self, psd, low, high):
        psd = np.asarray(psd)
        if psd.shape != (self.size,) or low >= high:
            raise ValueError("Invalid PSD or channel bounds")
        # Fractional overlap of FFT bins with the requested frequency interval.
        half = self.bin_hz / 2
        overlap = np.maximum(0, np.minimum(self.frequencies + half, high)
                             - np.maximum(self.frequencies - half, low))
        # The negative Nyquist bin of an even FFT wraps at the upper edge.
        if self.size % 2 == 0:
            edge = self.rate / 2
            overlap[0] += max(0, min(edge, high) - max(edge - half, low))
        return float(np.dot(psd, overlap))

    def occupied_bandwidth(self, psd, fraction=0.99):
        psd = np.asarray(psd, dtype=np.float64)
        if psd.shape != (self.size,) or not 0 < fraction < 1 or np.any(psd < 0) or not np.all(np.isfinite(psd)):
            raise ValueError("Invalid PSD or fraction")
        total = psd.sum()
        if total == 0:
            return None
        cdf = np.concatenate(([0.0], np.cumsum(psd) / total))
        edges = self.frequencies[0] - self.bin_hz / 2 + np.arange(self.size + 1) * self.bin_hz
        low, high = np.interp([(1 - fraction) / 2, (1 + fraction) / 2], cdf, edges)
        return float(low), float(high), float(high - low)
