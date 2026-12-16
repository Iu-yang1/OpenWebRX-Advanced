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
        self.selected_sideband = "usb" if sideband == "auto" else sideband
        self.auto_power = np.zeros(3)
        self.auto_mix = 1.
        # 2 * analytic half-band projection. Real audio retains its original
        # amplitude for conventional AM with two equal sidebands.
        n = np.arange(-64, 65, dtype=float)
        h = np.zeros(129)
        nz = n != 0
        h[nz] = (1-np.cos(np.pi*n[nz]))/(np.pi*n[nz])
        h *= np.hamming(129)
        self.usb_taps = 1j*h
        self.usb_taps[64] = 1
        self.lsb_taps = np.conj(self.usb_taps)
        self.usb_zi = np.zeros(128, np.complex128)
        self.lsb_zi = np.zeros(128, np.complex128)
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
        return self.render(coherent, np.abs(x), weight)

    def render(self, coherent, envelope, weight):
        if self.sideband != "both":
            if self.sideband in ("usb","auto"):
                usb, self.usb_zi = lfilter(self.usb_taps,[1],coherent,zi=self.usb_zi)
            if self.sideband in ("lsb","auto"):
                lsb, self.lsb_zi = lfilter(self.lsb_taps,[1],coherent,zi=self.lsb_zi)
            if self.sideband == "auto":
                # Desired AM audio is common to both sidebands; estimate the
                # common power and uncorrelated excess power separately.
                a, b = usb.real-usb.real.mean(), lsb.real-lsb.real.mean()
                values = np.array([np.mean(a*a),np.mean(b*b),np.mean(a*b)])
                alpha = 1-math.exp(-len(a)/(self.rate*.35))
                self.auto_power += alpha*(values-self.auto_power)
                common = max(0.,self.auto_power[2])
                nu,nl = np.maximum(self.auto_power[:2]-common,1e-12)
                if self.locked and common > 1e-10:
                    if nu > 2*nl:
                        self.selected_sideband = "lsb"
                    elif nl > 2*nu:
                        self.selected_sideband = "usb"
                target = float(self.selected_sideband=="usb")
                ramp = target+(self.auto_mix-target)*np.exp(-np.arange(1,len(a)+1)/(self.rate*.025))
                self.auto_mix = float(ramp[-1])
                coherent = ramp*usb+(1-ramp)*lsb
            else:
                coherent = usb if self.sideband=="usb" else lsb
            envelope, self.fallback_zi = lfilter(self.delay, [1], envelope, zi=self.fallback_zi)
            weight, self.weight_zi = lfilter(self.delay, [1], weight, zi=self.weight_zi)
        return (weight*coherent+(1-weight)*envelope).astype(np.complex64)

    def stats(self):
        return {"active": True, "frequency_hz": self.frequency,
                "carrier_ratio": self.confidence, "locked": self.locked, "sideband": self.selected_sideband}


class AdaptiveCarrierTracker(CarrierTracker):
    """Two-bandwidth FLL/PLL with sample-clocked update and envelope fallback.

    Both filters retain their states in the NCO frame. Phase feedback rotates
    those states along with the oscillator, avoiding a discontinuous reset.
    """
    def __init__(self, rate, bandwidth, sideband="both"):
        super().__init__(rate,bandwidth,sideband)
        self.block = max(32,round(rate*.02))
        self.osc_phase = 0.
        self.osc_frequency = 0.
        self.capture_bw = min(rate*.15,max(200.,2*bandwidth))
        self.track_bw = bandwidth
        self.filters = []
        for bw in (self.capture_bw,self.track_bw):
            pole = math.exp(-2*math.pi*bw/rate)
            self.filters.append(([(1-pole)**2],[1,-2*pole,pole*pole],np.zeros(2,np.complex128)))
        self.position = 0
        self.correlations = np.zeros(2,np.complex128)
        self.carrier_power = np.zeros(2)
        self.last = np.zeros(2,np.complex128)
        self.input_power = 0.
        self.good = 0
        self.bad = 0
        self.mix = 0.

    def _update(self):
        index = int(self.locked)
        ratio = math.sqrt(self.carrier_power[index]/max(self.input_power,1e-20))
        residual = np.angle(self.correlations[index])*self.rate/(2*np.pi)
        usable = self.input_power/self.block > 1e-12 and ratio > .16 and abs(residual) < self.capture_bw
        self.confidence = float(ratio)
        if usable:
            self.good += 1
            self.bad = 0
            # Wide FLL acquisition, narrower residual and phase loop once locked.
            self.osc_frequency = float(np.clip(self.osc_frequency+(.65 if not self.locked else .2)*residual,-1500,1500))
            correction = float(np.angle(self.last[index]))*(.35 if self.locked else .7)
            self.osc_phase = math.remainder(self.osc_phase+correction,2*np.pi)
            rotation = np.exp(-1j*correction)
            self.filters = [(b,a,zi*rotation) for b,a,zi in self.filters]
            self.last *= rotation
            if self.good >= 4 and abs(residual) < max(10.,self.track_bw*.2):
                self.locked = True
        else:
            self.good = 0
            self.bad += 1
            if self.bad >= 3:
                self.locked = False
        self.frequency = self.osc_frequency
        self.correlations.fill(0)
        self.carrier_power.fill(0)
        self.input_power = 0.
        self.position = 0

    def process(self, x):
        out = np.empty(len(x),np.complex64)
        start = 0
        while start < len(x):
            count = min(len(x)-start,self.block-self.position)
            block = x[start:start+count]
            omega = 2*np.pi*self.osc_frequency/self.rate
            z = block*np.exp(-1j*(self.osc_phase+omega*np.arange(count)))
            self.osc_phase = math.remainder(self.osc_phase+omega*count,2*np.pi)
            estimates = []
            for i,(b,a,zi) in enumerate(self.filters):
                carrier, zi = lfilter(b,a,z,zi=zi)
                self.filters[i] = (b,a,zi)
                previous = np.concatenate(([self.last[i]],carrier[:-1]))
                self.correlations[i] += np.sum(carrier*np.conj(previous))
                self.last[i] = carrier[-1]
                self.carrier_power[i] += np.sum(np.abs(carrier)**2)
                estimates.append(carrier)
            self.input_power += float(np.sum(np.abs(z)**2))
            self.position += count
            # Blend into the coherent path only after stable lock; use the
            # instantaneous narrow reference to remove residual phase.
            target = float(self.locked)
            weights = target+(self.mix-target)*np.exp(-np.arange(1,count+1)/(self.rate*.025))
            self.mix = float(weights[-1])
            carrier = estimates[1]
            coherent = z*np.conj(carrier)/np.maximum(np.abs(carrier),1e-12)
            if self.position == self.block:
                self._update()
            out[start:start+count] = self.render(coherent,np.abs(block),weights)
            start += count
        return out

    def stats(self):
        return {**super().stats(),"loop":"adaptive_fll_pll","capture_bandwidth_hz":self.capture_bw,
                "tracking_bandwidth_hz":self.track_bw,"state":"tracking" if self.locked else "acquiring"}
