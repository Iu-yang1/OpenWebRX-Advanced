"""Streaming DSP engines. NumPy/SciPy kernels, bounded state and sample counts."""
import math
import numpy as np
from scipy.signal import butter, sosfilt, iirpeak, tf2sos, lfilter
from scipy.ndimage import median_filter
from numpy.lib.stride_tricks import sliding_window_view
from csdr.module.neural_nr import NeuralNR
from csdr.module.deepfilter_nr import DeepFilterNR
from csdr.module.native_dsp import correct_iq, backend as iq_backend


class SpectralNR:
    """50% weighted overlap-add Wiener-like suppression; fixed two-hop delay."""
    def __init__(self, rate):
        self.hop = max(64, int(rate * .01))
        self.window = np.sqrt(np.hanning(2*self.hop + 1)[:-1])
        self.previous = np.zeros(self.hop)
        self.overlap = np.zeros(self.hop)
        self.pending = np.empty(0)
        self.queue = np.zeros(self.hop)
        self.noise = None
        self.snr_db = None
        self.noise_dbfs = None

    def process(self, x, strength):
        self.pending = np.concatenate((self.pending, x))
        blocks = [self.queue]
        h = self.hop
        count = self.pending.size // h
        for block in self.pending[:count*h].reshape(-1, h):
            frame = np.concatenate((self.previous, block))
            spec = np.fft.rfft(frame*self.window)
            power = np.abs(spec)**2
            # Robust local PSD floor: avoid learning stationary narrow signals
            # as noise. The exponential periodogram median is ln(2) * mean.
            floor = median_filter(power, size=9, mode="reflect")/math.log(2)
            if self.noise is None:
                self.noise = floor.copy()
            self.noise += .04*(floor-self.noise)
            noise_power = max(float(np.sum(self.noise)), 1e-20)
            excess = float(np.sum(np.maximum(power-self.noise, 0)))
            self.snr_db = 10*math.log10(max(excess/noise_power, 1e-12))
            self.noise_dbfs = 10*math.log10(max(2*noise_power/(2*h*np.sum(self.window**2)), 1e-20))
            gain = np.maximum(1-strength, 1-strength*self.noise/np.maximum(power, 1e-20))
            y = np.fft.irfft(spec*gain, n=2*h)*self.window
            blocks.append(y[:h]+self.overlap)
            self.overlap = y[h:]
            self.previous = block.copy()
        self.pending = self.pending[count*h:].copy()
        ready = np.concatenate(blocks)
        self.queue = ready[len(x):].copy()
        return ready[:len(x)]


class AdaptiveNR:
    """Delayed block-NLMS predictor; blend correlated signal with original."""
    def __init__(self, rate):
        self.taps = 16
        self.delay = max(2, int(rate*.001))
        self.history = np.zeros(self.delay+self.taps-1)
        self.weights = np.zeros(self.taps)

    def process(self, x, strength, reject=False):
        data = np.concatenate((self.history, x))
        matrix = sliding_window_view(data, self.taps)[:len(x)]
        result = np.empty(len(x))
        for start in range(0, len(x), 64):
            rows = matrix[start:start+64]
            target = x[start:start+len(rows)]
            predicted = rows @ self.weights
            error = target-predicted
            energy = np.sum(rows*rows)+1e-9
            self.weights += .5*(rows.T @ error)/energy
            result[start:start+len(rows)] = target-strength*predicted if reject else (1-strength)*target+strength*predicted
        self.history = data[-len(self.history):].copy()
        return result


class Leveler:
    """Post-demod AF leveler, not a replacement for native RF/IF AGC."""
    def __init__(self, rate):
        self.rate = rate
        self.gain = 1.
        self.hang = 0

    def process(self, x, c):
        target = 10**(c["target_db"]/20)
        limit = 10**(c["max_gain_db"]/20)
        y = np.empty_like(x)
        block_size = max(1, int(self.rate*.005))
        for start in range(0, len(x), block_size):
            block = x[start:start+block_size]
            rms = math.sqrt(float(np.mean(np.abs(block)**2)))
            desired = min(limit, target/max(rms, 1e-6))
            duration = len(block)/self.rate
            old = self.gain
            if desired < old:
                self.hang = c["hang_ms"]/1000
                tau = c["attack_ms"]/1000
            elif self.hang > 0:
                self.hang -= duration
                desired = old
                tau = c["release_ms"]/1000
            else:
                tau = c["release_ms"]/1000
            self.gain = desired+(old-desired)*math.exp(-duration/tau)
            ramp = np.linspace(old, self.gain, len(block)+1)[1:]
            y[start:start+len(block)] = block*ramp
        return y


class AudioChannel:
    def __init__(self, rate, config, previous=None):
        self.rate = rate
        self.config = config
        factory = {"spectral": SpectralNR, "adaptive": AdaptiveNR, "rnnoise": NeuralNR,
                   "deepfilternet": DeepFilterNR}.get(config["nr"])
        self.nr = (previous.nr if previous is not None and previous.config["nr"] == config["nr"]
                   else factory(rate) if factory else None)
        self.anf = AdaptiveNR(rate) if config["adaptive_anf"] else None
        self.leveler = Leveler(rate)
        self.filters = self._filters(config)

    def _filters(self, c):
        nyquist = self.rate/2
        filters = []
        for kind, key in (("highpass", "highpass"), ("lowpass", "lowpass")):
            f = c[key]
            if 0 < f < nyquist:
                filters.append((butter(4, f, btype=kind, fs=self.rate, output="sos"), 0.))
        if 0 < c["apf"] < nyquist:
            b, a = iirpeak(c["apf"], max(.1, c["apf"]/c["apf_width"]), fs=self.rate)
            filters.append((tf2sos(b, a), 0.))
        for center, key in ((250, "eq_low"), (1000, "eq_mid"), (3000, "eq_high")):
            if c[key] and center < nyquist:
                b, a = iirpeak(center, .8, fs=self.rate)
                filters.append((tf2sos(b, a), 10**(c[key]/20)-1))
        return [(sos, mix, np.zeros((len(sos), 2))) for sos, mix in filters]

    def process(self, x):
        x = np.asarray(x, dtype=np.float64)
        if self.anf is not None:
            x = self.anf.process(x, self.config["anf_strength"], reject=True)
        if self.nr is not None:
            x = self.nr.process(x, self.config["strength"])
        for i, (sos, mix, state) in enumerate(self.filters):
            filtered, state = sosfilt(sos, x, zi=state)
            x = filtered if mix == 0 else x+mix*filtered
            self.filters[i] = sos, mix, state
        if self.config["leveler"]:
            x = self.leveler.process(x, self.config)
        return x.astype(np.float32)


class AudioEngine:
    def __init__(self, rate, stereo, config):
        self.rate = rate
        self.stereo = stereo
        self.configure(config)

    def configure(self, config):
        if getattr(self, "config", None) != config:
            self.config = dict(config)
            channel_config = {**config, "leveler": False} if self.stereo else config
            previous = getattr(self, "channels", [])
            self.channels = [AudioChannel(self.rate, channel_config, previous[i] if i < len(previous) else None)
                             for i in range(2 if self.stereo else 1)]
            retained = {id(channel.nr) for channel in self.channels}
            for channel in previous:
                if id(channel.nr) not in retained and hasattr(channel.nr, "close"):
                    channel.nr.close()
            self.leveler = Leveler(self.rate)

    def close(self):
        for channel in self.channels:
            if hasattr(channel.nr, "close"):
                channel.nr.close()
        self.channels = []

    def process(self, x):
        if not self.stereo:
            return self.channels[0].process(x)
        # Independent NR/filter states; common leveler gain preserves stereo image.
        y = self.channels[0].process(x.real)+1j*self.channels[1].process(x.imag)
        if self.config["leveler"]:
            y = self.leveler.process(y, self.config)
        return y.astype(np.complex64)

    def stats(self):
        nr = self.channels[0].nr
        result = {"gain_db": 20*math.log10(max((self.leveler if self.stereo else self.channels[0].leveler).gain, 1e-12)),
                  "nr": self.config["nr"], "latency_ms": 2000*nr.hop/self.rate if isinstance(nr, SpectralNR) else 0}
        if isinstance(nr, SpectralNR):
            result.update(snr_estimate_db=nr.snr_db, noise_estimate_dbfs=nr.noise_dbfs)
        if isinstance(nr, NeuralNR):
            result.update(nr_error=nr.error, latency_ms=0 if nr.error else nr.delay_ms,
                          vad=nr.vad, nr_active=nr.error is None)
        if isinstance(nr, DeepFilterNR):
            channels = [channel.nr for channel in self.channels]
            result.update(nr_error=next((n.error for n in channels if n.error), None),
                          latency_ms=max(n.delay_ms for n in channels),
                          nr_active=all(n.active for n in channels),
                          nr_initializing=any(not n.initialized for n in channels),
                          model="DeepFilterNet3", snr_estimate_db=nr.snr_db,
                          inference_frames=sum(n.frames for n in channels))
        return result


def suppress_impulses(x, threshold_db):
    magnitude = np.abs(x)
    mask = magnitude > max(float(np.median(magnitude)), 1e-12)*10**(threshold_db/20)
    bad = np.flatnonzero(mask)
    if not len(bad) or len(bad) == len(x):
        return x, 0
    good = np.flatnonzero(~mask)
    if len(good):
        y = x.copy()
        y[bad] = np.interp(bad, good, x[good].real)+1j*np.interp(bad, good, x[good].imag)
        return y, len(bad)
    return x, 0


class IfEngine:
    """Complex DC block, calibrated IQ correction, complex-frequency notch, NB."""
    def __init__(self, rate, config):
        self.rate = rate
        self.configure(config)
        self.dc_state = np.zeros(1, dtype=np.complex128)
        self.notch_state = np.zeros(1, dtype=np.complex128)
        self.blanked = 0
        self.iq_covariance = None
        self.iq_estimate = (0., 0.)

    def configure(self, config):
        if getattr(self, "config", None) != config:
            self.config = dict(config)
            self.notch_state = np.zeros(1, dtype=np.complex128)

    def _correct_iq(self, x):
        c = self.config
        gain_db, phase_deg = c["iq_gain_db"], c["iq_phase_deg"]
        if c["iq_auto"] and len(x) >= 2:
            centered = x-np.mean(x)
            i, q = centered.real, centered.imag
            covariance = np.array([np.mean(i*i), np.mean(q*q), np.mean(i*q)], dtype=np.float64)
            if self.iq_covariance is None:
                self.iq_covariance = covariance
            else:
                alpha = 1-math.exp(-len(x)/self.rate)
                self.iq_covariance += alpha*(covariance-self.iq_covariance)
            vi, vq, cross = self.iq_covariance
            if vi > 1e-12 and vq > 1e-12:
                gain_db = float(np.clip(10*np.log10(vq/vi), -6, 6))
                phase_deg = float(np.clip(np.degrees(np.arcsin(np.clip(cross/np.sqrt(vi*vq), -1, 1))), -20, 20))
        self.iq_estimate = gain_db, phase_deg
        return correct_iq(x, gain_db, phase_deg)

    def process(self, x):
        c = self.config
        if c["wide_nb"]:
            x, count = suppress_impulses(x, c["nb_threshold"])
            self.blanked += count
        if c["dc"]:
            pole = math.exp(-2*math.pi*5/self.rate)
            x, self.dc_state = lfilter([1,-1], [1,-pole], x, zi=self.dc_state)
        if c["iq_auto"] or c["iq_gain_db"] or c["iq_phase_deg"]:
            x = self._correct_iq(x)
        if c["notch"] and abs(c["notch_hz"]) < self.rate/2:
            z = np.exp(2j*math.pi*c["notch_hz"]/self.rate)
            pole = math.exp(-math.pi*c["notch_width"]/self.rate)
            x, self.notch_state = lfilter([1,-z], [1,-pole*z], x, zi=self.notch_state)
        return x.astype(np.complex64)

    def stats(self):
        return {"blanked": self.blanked, "iq_gain_db": self.iq_estimate[0], "iq_phase_deg": self.iq_estimate[1],
                "iq_backend": iq_backend()}
