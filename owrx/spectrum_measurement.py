"""Reference spectrum estimator for normalized complex IQ (not the legacy FFT).

A complex tone of magnitude 1 has 0 dBFS. The FFT is two-sided and shifted.
PSD integrates to the window-weighted mean squared magnitude (Parseval).
"""
import math
import numpy as np
from owrx.gain_metadata import GainSpan, slice_gain_spans, sample_aligned_reference_gain
from owrx.power_calibration import frequency_correction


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
        self.window_power = float(np.sum(self.window * self.window))
        self.tone_scale = 1.0 / float(self.window.sum()) ** 2
        self.psd_scale = 1.0 / (self.rate * self.window_power)
        self.enbw_hz = self.rate * self.window_power * self.tone_scale
        self.frequencies = np.fft.fftshift(np.fft.fftfreq(size, 1 / self.rate))

    def estimate(self, samples):
        samples = np.asarray(samples)
        if samples.shape != (self.size,) or not np.iscomplexobj(samples):
            raise ValueError("Expected one complex IQ FFT frame")
        if not np.all(np.isfinite(samples)):
            raise ValueError("Nonfinite IQ")
        spectrum = np.fft.fftshift(np.fft.fft(samples * self.window))
        power = np.abs(spectrum) ** 2
        return power * self.tone_scale, power * self.psd_scale

    def estimate_gain_corrected(self, samples, first_sample, spans, reference_gain_db):
        """Estimate at a common gain using verified, sample-associated gain spans.

        Each GainSpan must belong to the same contiguous stream epoch and cover
        exactly its intersection with this frame. Gain is actual gain in dB,
        not attenuation or RFGR index. A transition/overload span is unusable.
        The outputs are referenced to reference_gain_db, NOT absolute dBm;
        a separately established RF full-scale reference is still required.
        """
        samples = np.asarray(samples)
        if samples.shape != (self.size,) or not np.iscomplexobj(samples):
            raise ValueError("Expected one complex IQ FFT frame")
        if not np.all(np.isfinite(samples)) or not math.isfinite(reference_gain_db):
            raise ValueError("Nonfinite IQ or reference gain")
        if np.any(np.abs(samples.real) >= .999) or np.any(np.abs(samples.imag) >= .999):
            raise ValueError("ADC clipping invalidates gain compensation")
        if type(first_sample) is not int or first_sample < 0:
            raise ValueError("Invalid extended sample index")
        corrected = np.empty(self.size, dtype=np.complex128)
        cursor = first_sample
        end = first_sample + self.size
        for span in spans:
            if (type(span.first_sample) is not int or type(span.count) is not int
                    or span.first_sample != cursor or span.count <= 0
                    or cursor + span.count > end):
                raise ValueError("Gain spans must cover the frame without gaps or overlaps")
            if span.settled is not True or not math.isfinite(span.gain_db):
                raise ValueError("Unverified gain, transition, or overload")
            start = cursor - first_sample
            cursor += span.count
            # Voltage/amplitude scaling uses 20 log10, before window and FFT.
            scale = 10.0 ** ((reference_gain_db - span.gain_db) / 20.0)
            corrected[start:cursor-first_sample] = samples[start:cursor-first_sample] * scale
        if cursor != end:
            raise ValueError("Incomplete gain metadata")
        return self.estimate(corrected)

    def channel_power(self, psd, low, high):
        psd = np.asarray(psd)
        if psd.shape != (self.size,) or low >= high:
            raise ValueError("Invalid PSD or channel bounds")
        return float(np.sum(psd * self.channel_weights(low, high)))

    def channel_weights(self, low, high):
        if low >= high:
            raise ValueError("Invalid channel bounds")
        # Fractional overlap of FFT bins with the requested frequency interval.
        half = self.bin_hz / 2
        overlap = np.maximum(0, np.minimum(self.frequencies + half, high)
                             - np.maximum(self.frequencies - half, low))
        # The negative Nyquist bin of an even FFT wraps at the upper edge.
        if self.size % 2 == 0:
            edge = self.rate / 2
            overlap[0] += max(0, min(edge, high) - max(edge - half, low))
        return overlap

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


class StreamingSpectrum:
    """Sample-clocked optional normalized analyzer, independent of legacy FFT."""

    def __init__(self, descriptor, config):
        self.estimator = SpectrumEstimator(descriptor.sample_rate, config["fft_size"], config["window"])
        self.center = descriptor.frequency
        self.rf_reference = descriptor.rf_reference
        self.reference_gain_db = sample_aligned_reference_gain(self.rf_reference)
        self.rf_bin_scale = None
        if self.rf_reference is not None:
            points = frequency_correction(self.rf_reference, self.center, descriptor.sample_rate)
            if points is not None:
                hz, corrections = np.asarray(points, dtype=np.float64).T
                self.rf_bin_scale = 10**(np.interp(self.center+self.estimator.frequencies, hz, corrections)/10)
        self.pending_gain_spans = []
        self.rf_psd = None
        self.rf_tone = None
        self.hop = max(self.estimator.size, round(descriptor.sample_rate / config["fps"]))
        self.frame_rate = descriptor.sample_rate / self.hop
        vbw = config["vbw_hz"]
        if vbw > self.frame_rate / 2:
            raise ValueError("VBW exceeds half the actual analyzer frame rate")
        if vbw:
            c = 2 - math.cos(2 * math.pi * vbw / self.frame_rate)
            self.alpha = 1 - (c - math.sqrt(max(0, c*c - 1)))
        else:
            self.alpha = 1
        self.vbw = vbw
        self.include_bins = config["include_bins"]
        self.channel_low = config.get("channel_low", -descriptor.sample_rate / 2)
        self.channel_high = config.get("channel_high", descriptor.sample_rate / 2)
        if not -descriptor.sample_rate/2 <= self.channel_low < self.channel_high <= descriptor.sample_rate/2:
            raise ValueError("Measurement channel outside analyzer bandwidth")
        self.channel_weights = self.estimator.channel_weights(self.channel_low, self.channel_high)
        self.window_name = config["window"]
        self.pending = np.empty(self.estimator.size, dtype=np.complex64)
        self.filled = 0
        self.skip = 0
        self.sample_index = 0
        self.tone = None
        self.psd = None
        self.reference_clipped = False

    def push(self, payload, gain_spans=()):
        samples = np.frombuffer(payload, dtype="<c8")
        frames = []
        index = 0
        while index < len(samples):
            if self.skip:
                count = min(self.skip, len(samples)-index)
                self.skip -= count
                index += count
                self.sample_index += count
                continue
            count = min(self.estimator.size-self.filled, len(samples)-index)
            self.pending[self.filled:self.filled+count] = samples[index:index+count]
            if self.reference_gain_db is not None and gain_spans:
                self.pending_gain_spans.extend(slice_gain_spans(gain_spans, self.sample_index, count))
            self.filled += count
            index += count
            self.sample_index += count
            if self.filled == self.estimator.size:
                frames.append(self._frame())
                self.filled = 0
                self.pending_gain_spans.clear()
                self.skip = self.hop-self.estimator.size
        return frames

    def _frame(self):
        tone, psd = self.estimator.estimate(self.pending)
        if self.psd is None:
            self.psd, self.tone = psd, tone
        else:
            self.psd += self.alpha*(psd-self.psd)
            self.tone += self.alpha*(tone-self.tone)
        i = int(np.argmax(self.tone))
        est = self.estimator
        occupied = est.occupied_bandwidth(self.psd)
        result = {"type": "spectrum", "sample_start": self.sample_index-est.size,
                  "sample_rate": est.rate, "fft_size": est.size, "window": self.window_name,
                  "bin_hz": est.bin_hz, "rbw_enbw_hz": est.enbw_hz, "vbw_hz": self.vbw,
                  "frame_hz": self.frame_rate, "first_bin_hz": self.center+float(est.frequencies[0]),
                  "peak_hz": self.center+float(est.frequencies[i]), "peak_dbfs": float(db(self.tone[i])),
                  "channel_power_dbfs": float(db(np.sum(self.psd * self.channel_weights))),
                  "median_psd_dbfs_hz": float(db(np.median(self.psd))),
                  "obw_99_hz": occupied[2] if occupied else None,
                  "reference": "normalized_complex_sample_power_not_rf_calibrated"}
        if self.include_bins:
            result["psd_dbfs_hz"] = db(self.psd).tolist()
        if self.rf_reference is not None:
            result["rf_reference"] = self.rf_reference
            if self.reference_gain_db is not None:
                # Independent absolute-domain VBW; never mix an unsettled
                # frame or uncorrected samples into the calibrated history.
                try:
                    rf_tone, rf_psd = est.estimate_gain_corrected(
                        self.pending, self.sample_index-est.size,
                        self.pending_gain_spans, self.reference_gain_db)
                except (ValueError, OverflowError) as exc:
                    self.rf_psd = self.rf_tone = None
                    result["rf_estimate_valid"] = False
                    result["rf_estimate_reason"] = str(exc)
                else:
                    if self.rf_psd is None:
                        self.rf_psd, self.rf_tone = rf_psd, rf_tone
                    else:
                        self.rf_psd += self.alpha*(rf_psd-self.rf_psd)
                        self.rf_tone += self.alpha*(rf_tone-self.rf_tone)
                    self._absolute_result(result, self.rf_tone, self.rf_psd)
            else:
                self.reference_clipped |= bool(np.any(np.abs(self.pending.real)>=.999) or np.any(np.abs(self.pending.imag)>=.999))
                result["rf_estimate_valid"] = not self.reference_clipped
                if not self.reference_clipped:
                    self._absolute_result(result, self.tone, self.psd)
                else:
                    result["rf_estimate_reason"] = "ADC clipping"
        return result

    def _absolute_result(self, result, tone, psd):
        offset = self.rf_reference["offset_db"]
        if self.rf_bin_scale is not None:
            tone = tone*self.rf_bin_scale
            psd = psd*self.rf_bin_scale
        i = int(np.argmax(tone))
        result["rf_estimate_valid"] = True
        result["peak_rf_hz"] = self.center + float(self.estimator.frequencies[i])
        result["peak_dbm_estimate"] = float(db(tone[i])) + offset
        result["channel_power_dbm_estimate"] = float(db(np.sum(psd*self.channel_weights))) + offset
        result["median_psd_dbm_hz_estimate"] = float(db(np.median(psd))) + offset
        if self.include_bins:
            result["psd_dbm_hz_estimate"] = (db(psd) + offset).tolist()
