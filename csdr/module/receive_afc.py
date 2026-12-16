"""Sample-clocked AFC estimates and phase-continuous per-channel correction."""
import math
import numpy as np

FM_MODES = ("nfm", "wfm", "bcfm")


class ReceiveAfc:
    def __init__(self, rate, config):
        self.rate = rate
        self.mode = config["mode"]
        self.limit = min(config["range_hz"], rate/4)
        self.target = config["target_hz"]
        self.width = config["channel_hz"]
        self.size = max(256, round(rate*(.25 if self.mode in FM_MODES else .125)))
        self.window = np.hanning(self.size)
        self.frequencies = np.fft.fftshift(np.fft.fftfreq(self.size, 1/rate))
        self.buffer = np.empty(self.size, dtype=np.complex64)
        self.fill = 0
        self.offset = 0.
        self.phase = 0.
        self.candidate = None
        self.hits = 0
        self.misses = 0
        self.confidence = 0.
        self.locked = False

    def _carrier(self, power):
        candidates = np.flatnonzero(np.abs(self.frequencies-self.target) <= self.limit)
        if len(candidates) < 3:
            return None, 0.
        peak = int(candidates[np.argmax(power[candidates])])
        if not 0 < peak < len(power)-1:
            return None, 0.
        floor = max(float(np.median(power[candidates])), 1e-20)
        local = float(np.sum(power[peak-1:peak+2]))
        total = float(np.sum(power[candidates]))
        contrast = float(power[peak])/floor
        if contrast < 25 or local < .35*total or total < 1e-18:
            return None, 0.
        y = np.log(np.maximum(power[peak-1:peak+2], 1e-30))
        curvature = y[0]-2*y[1]+y[2]
        delta = float(np.clip(.5*(y[0]-y[2])/curvature,-.5,.5)) if curvature < 0 else 0.
        frequency = self.frequencies[peak]+delta*self.rate/self.size-self.target
        return float(frequency), min(1., contrast/100)

    def _fm(self, x, power):
        inside = np.abs(self.frequencies) <= self.width/2+self.limit
        if not np.any(inside):
            return None, 0.
        total = float(np.sum(power))
        energy = float(np.sum(power[inside]))
        outside = power[~inside]
        floor = float(np.median(outside)) if len(outside) else float(np.median(power))
        if total < 1e-18 or energy < .6*total or float(np.mean(power[inside])) < 5*max(floor,1e-20):
            return None, 0.
        # Isolate the selected FM channel before discriminator statistics.
        spectrum = np.fft.fftshift(np.fft.fft(x))
        spectrum[~inside] = 0
        channel = np.fft.ifft(np.fft.ifftshift(spectrum))
        correlation = channel[1:]*np.conj(channel[:-1])
        mag = np.abs(correlation)
        if np.mean(mag) < 1e-12:
            return None, 0.
        estimate = float(np.average(np.angle(correlation), weights=mag)*self.rate/(2*np.pi))
        centroid = float(np.sum(self.frequencies[inside]*power[inside])/energy)
        if abs(estimate-centroid) > max(80., self.width*.08):
            return None, 0.
        return estimate, min(1., energy/total)

    def observe(self):
        x = self.buffer
        power = np.abs(np.fft.fftshift(np.fft.fft(x*self.window)))**2
        estimate, confidence = self._fm(x,power) if self.mode in FM_MODES else self._carrier(power)
        if estimate is None or abs(estimate) > self.limit:
            self.misses += 1
            self.hits = 0
            self.confidence = 0.
            if self.misses >= 2:
                self.locked = False
            if self.misses*self.size/self.rate > 3:
                self.offset *= .75
            return
        self.misses = 0
        self.confidence = confidence
        tolerance = max(2*self.rate/self.size, 80 if self.mode in FM_MODES else 15)
        self.hits = self.hits+1 if self.candidate is not None and abs(estimate-self.candidate) <= tolerance else 1
        self.candidate = estimate
        if self.hits >= 2:
            self.offset += (.35 if self.mode in FM_MODES else .7)*(estimate-self.offset)
            self.locked = True

    def process(self, samples):
        samples = np.asarray(samples, dtype=np.complex64)
        output = np.empty_like(samples)
        start = 0
        while start < len(samples):
            count = min(self.size-self.fill,len(samples)-start)
            block = samples[start:start+count]
            self.buffer[self.fill:self.fill+count] = block
            omega = -2*np.pi*self.offset/self.rate
            output[start:start+count] = block*np.exp(1j*(self.phase+omega*np.arange(count)))
            self.phase = math.remainder(self.phase+omega*count,2*np.pi)
            self.fill += count
            start += count
            if self.fill == self.size:
                self.observe()
                self.fill = 0
        return output

    def stats(self):
        return {"active": True, "mode": self.mode, "locked": self.locked,
                "offset_hz": self.offset, "confidence": self.confidence,
                "state": "tracking" if self.locked else "hold" if self.offset else "acquiring"}
