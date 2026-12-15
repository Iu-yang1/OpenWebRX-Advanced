"""Carrier-aided synchronous AM demodulation, with envelope fallback in fades."""
import math
import numpy as np
from scipy.signal import lfilter


class CarrierTracker:
    def __init__(self, rate, bandwidth):
        self.rate = rate
        self.pole = math.exp(-2*math.pi*bandwidth/rate)
        self.zi = np.zeros(2, np.complex128)
        self.previous = 0j
        self.frequency = 0.
        self.confidence = 0.
        self.locked = False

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
        result = weight*coherent+(1-weight)*np.abs(x)
        return result.astype(np.complex64)

    def stats(self):
        return {"active": True, "frequency_hz": self.frequency,
                "carrier_ratio": self.confidence, "locked": self.locked}
