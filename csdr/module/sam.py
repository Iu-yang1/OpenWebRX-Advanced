"""Carrier-aided synchronous AM demodulation, with envelope fallback in fades."""
import math
import numpy as np
from scipy.signal import lfilter


class CarrierTracker:
    def __init__(self, rate, bandwidth, sideband="both"):
        self.rate = rate
        self.pole = math.exp(-2*math.pi*bandwidth/rate)
        self.zi = np.zeros(2, np.complex128)
        self.previous = 0j
        self.frequency = 0.
        self.confidence = 0.
        self.locked = False
        self.sideband = sideband
        # 2 * analytic half-band projection. Real audio retains its original
        # amplitude for conventional AM with two equal sidebands.
        n = np.arange(-64, 65, dtype=float)
        h = np.zeros(129)
        nz = n != 0
        h[nz] = (1-np.cos(np.pi*n[nz]))/(np.pi*n[nz])
        h *= np.hamming(129)
        self.sideband_taps = (1j if sideband == "usb" else -1j)*h
        self.sideband_taps[64] = 1
        self.sideband_zi = np.zeros(128, np.complex128)
        self.fallback_zi = np.zeros(64)
        self.weight_zi = np.zeros(64)
        self.delay = np.r_[np.zeros(64), 1.]

    def process(self, x):
        p = self.pole
        carrier, self.zi = lfilter([(1-p)**2], [1, -2*p, p*p], x, zi=self.zi)
        previous = np.concatenate(([self.previous], carrier[:-1]))
        self.previous = carrier[-1]
        correlation = np.sum(carrier*np.conj(previous))
        if abs(correlation) > 1e-15:
            estimate = np.angle(correlation)*self.rate/(2*math.pi)
            alpha = 1-math.exp(-len(x)/(self.rate*.05))
            self.frequency += alpha*(estimate-self.frequency)
        omega = 2*math.pi*self.frequency/self.rate
        # Undo phase lag of the two cascaded carrier low-pass poles.
        phase = -2*np.angle(1-p*np.exp(-1j*omega))
        magnitude = np.abs(carrier)
        rms = math.sqrt(float(np.mean(np.abs(x)**2)))
        self.confidence = float(np.sqrt(np.mean(magnitude**2))/max(rms, 1e-12))
        self.locked = self.confidence >= .1 and rms > 1e-6
        weight = np.clip((magnitude/max(rms, 1e-12)-.05)/.15, 0, 1)
        coherent = x*np.conj(carrier)/np.maximum(magnitude, 1e-12)*np.exp(1j*phase)
        # Preserve audio through a short carrier fade; do not emit a false lock.
        envelope = np.abs(x)
        if self.sideband != "both":
            coherent, self.sideband_zi = lfilter(self.sideband_taps, [1], coherent, zi=self.sideband_zi)
            envelope, self.fallback_zi = lfilter(self.delay, [1], envelope, zi=self.fallback_zi)
            weight, self.weight_zi = lfilter(self.delay, [1], weight, zi=self.weight_zi)
        result = weight*coherent+(1-weight)*envelope
        return result.astype(np.complex64)

    def stats(self):
        return {"active": True, "frequency_hz": self.frequency,
                "carrier_ratio": self.confidence, "locked": self.locked, "sideband": self.sideband}
