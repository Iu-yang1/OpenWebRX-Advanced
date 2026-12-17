"""Sample-clocked AFC estimates and phase-continuous per-channel correction."""
import math
import numpy as np
from csdr.module.ssb_voiced import VoicedReference

FM_MODES = ("nfm", "wfm", "bcfm")


def interpolated_peak(power, peak):
    y = np.log(np.maximum(power[peak-1:peak+2],1e-30))
    curvature = y[0]-2*y[1]+y[2]
    return float(np.clip(.5*(y[0]-y[2])/curvature,-.5,.5)) if curvature < 0 else 0.


class ReceiveAfc:
    def __init__(self, rate, config):
        self.rate = rate
        self.mode = config["mode"]
        self.limit = min(config["range_hz"], rate/4)
        self.target = config["target_hz"]
        self.width = config["channel_hz"]
        self.relative = self.mode in ("usb","lsb") and config.get("ssb_relative",False) and not config.get("ssb_pilot",False)
        self.size = max(256, round(rate*(.25 if self.mode in FM_MODES or self.relative else .125)))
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
        self.tracks = []
        self.track_id = 0
        self.selected_track = None
        self.ssb_reference = None
        self.ssb_reference_offset = 0.
        self.ssb_reference_age = 0
        self.voiced = VoicedReference(rate,1 if self.mode=="usb" else -1) if self.relative else None
        self.voiced_evidence = False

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
        delta = interpolated_peak(power,peak)
        frequency = self.frequencies[peak]+delta*self.rate/self.size-self.target
        return float(frequency), min(1., contrast/100)

    def _cw(self, power):
        bin_hz = self.rate/self.size
        bins = np.flatnonzero(np.abs(self.frequencies-self.target)<=self.limit)
        if len(bins)<3:
            return None,0.
        floor = max(float(np.median(power[bins])),1e-20)
        peaks = [i for i in bins if 0<i<len(power)-1 and power[i]>25*floor and power[i]>power[i-1] and power[i]>=power[i+1]]
        peaks = sorted(peaks,key=lambda i:power[i],reverse=True)[:12]
        candidates = [(float(self.frequencies[i]+interpolated_peak(power,i)*bin_hz-self.target),float(min(1,power[i]/(100*floor)))) for i in peaks]
        # Greedy global nearest-neighbour association in one observation aperture.
        # A competing track cannot replace a selected identity merely by being louder.
        for track in self.tracks:
            track["misses"] += 1
        pairs = sorted((abs(track["frequency"]-freq),i,j) for i,track in enumerate(self.tracks) for j,(freq,_) in enumerate(candidates))
        used_tracks,used_candidates = set(),set()
        for distance,i,j in pairs:
            if distance>max(20,2.5*bin_hz) or i in used_tracks or j in used_candidates:
                continue
            track = self.tracks[i]
            freq,quality = candidates[j]
            track["frequency"] += .75*(freq-track["frequency"])
            track["quality"] = quality
            track["hits"] += 1
            track["misses"] = 0
            used_tracks.add(i)
            used_candidates.add(j)
        for j,(freq,quality) in enumerate(candidates):
            if j not in used_candidates:
                self.track_id += 1
                self.tracks.append({"id":self.track_id,"frequency":freq,"quality":quality,"hits":1,"misses":0})
        self.tracks = [v for v in self.tracks if v["misses"]*self.size/self.rate<=3]
        selected = next((v for v in self.tracks if v["id"]==self.selected_track),None)
        if selected is None:
            valid = [v for v in self.tracks if v["hits"]>=2 and not v["misses"]]
            if valid:
                selected = min(valid,key=lambda v:abs(v["frequency"]-self.offset))
                self.selected_track = selected["id"]
        if selected is None or selected["misses"]:
            return None,0.
        competitors = [v for v in self.tracks if v is not selected and not v["misses"]]
        if any(abs(v["frequency"]-selected["frequency"])<2*bin_hz for v in competitors):
            return None,0.
        return selected["frequency"],selected["quality"]

    def _ssb(self, samples, power):
        self.voiced_evidence = False
        estimate,confidence = self.voiced.estimate(samples,self.offset)
        if estimate is not None:
            self.voiced_evidence = True
            return estimate,confidence
        # Use the old stationary spectral estimator until a voiced reference
        # exists; once anchored, never combine two unrelated references.
        if self.voiced.anchor is not None:
            return None,0.
        return self._ssb_spectral(power)

    def _ssb_spectral(self, power):
        # Relative drift only, explicitly anchored to the first qualifying speech spectrum.
        side = 1 if self.mode=="usb" else -1
        frequencies = side*self.frequencies
        indices = np.flatnonzero((frequencies>=250)&(frequencies<=3000))
        if len(indices)<16:
            return None,0.
        band = power[indices]
        floor = max(float(np.median(band)),1e-20)
        if np.max(band)<15*floor:
            self.ssb_reference = None
            return None,0.
        profile = np.log1p(np.maximum(0,power/floor-2))
        self.ssb_reference_age += 1
        if self.ssb_reference is None:
            self.ssb_reference = profile
            self.ssb_reference_offset = self.offset
            self.ssb_reference_age = 0
            return None,0.
        bin_hz = self.rate/self.size
        max_shift = min(round(100/bin_hz),round(self.limit/bin_hz),len(indices)//4)
        if max_shift<2:
            return None,0.
        core = indices[max_shift:-max_shift]
        x = self.ssb_reference[core]
        scores = []
        for shift in range(-max_shift,max_shift+1):
            y = profile[core+shift]
            scores.append(float(np.dot(x,y)/max(np.linalg.norm(x)*np.linalg.norm(y),1e-12)))
        best = int(np.argmax(scores))
        other = [v for i,v in enumerate(scores) if abs(i-best)>2]
        if best in (0,len(scores)-1) or scores[best]<.82 or not other or scores[best]-max(other)<.04:
            if self.ssb_reference_age>8:
                self.ssb_reference = None
            return None,0.
        delta = interpolated_peak(np.asarray(scores),best)
        result = self.ssb_reference_offset+(best-max_shift+delta)*bin_hz
        return float(result),scores[best]

    def _fm(self, x, power):
        center = self.offset if self.locked else 0.
        span = self.width/2+(min(self.limit,self.width*.1) if self.locked else self.limit)
        inside = np.abs(self.frequencies-center) <= span
        if not np.any(inside):
            return None, 0.
        total = float(np.sum(power))
        energy = float(np.sum(power[inside]))
        outside = power[~inside]
        floor = float(np.median(outside)) if len(outside) else float(np.median(power))
        if total < 1e-18 or float(np.mean(power[inside])) < 5*max(floor,1e-20):
            return None, 0.
        # Isolate the selected FM channel before discriminator statistics.
        spectrum = np.fft.fftshift(np.fft.fft(x))
        spectrum[~inside] = 0
        channel = np.fft.ifft(np.fft.ifftshift(spectrum))
        correlation = channel[1:]*np.conj(channel[:-1])
        mag = np.abs(correlation)
        if np.mean(mag) < 1e-12:
            return None, 0.
        phase = np.angle(correlation)*self.rate/(2*np.pi)
        # Median of five independent subwindow discriminator means limits
        # voice/transient bias without tracking individual deviation peaks.
        means = [float(np.average(v,weights=w)) for v,w in zip(np.array_split(phase,5),np.array_split(mag,5)) if w.sum()>1e-12]
        if not means:
            return None,0.
        estimate = float(np.median(means))
        centroid = float(np.sum(self.frequencies[inside]*power[inside])/energy)
        if abs(estimate-centroid) > max(80., self.width*.08):
            return None, 0.
        return estimate, min(1., energy/total)

    def observe(self):
        x = self.buffer
        power = np.abs(np.fft.fftshift(np.fft.fft(x*self.window)))**2
        if self.mode in FM_MODES:
            estimate,confidence = self._fm(x,power)
        elif self.mode=="cw":
            estimate,confidence = self._cw(power)
        elif self.relative:
            estimate,confidence = self._ssb(x,power)
        else:
            estimate,confidence = self._carrier(power)
        if estimate is None or abs(estimate) > self.limit:
            self.misses += 1
            self.hits = 0
            self.confidence = 0.
            if self.misses >= 2:
                self.locked = False
            if self.misses*self.size/self.rate > 3 and not self.relative:
                self.offset *= .75
            return
        self.misses = 0
        self.confidence = confidence
        tolerance = max(2*self.rate/self.size, 80 if self.mode in FM_MODES else 15)
        self.hits = self.hits+1 if self.candidate is not None and abs(estimate-self.candidate) <= tolerance else 1
        self.candidate = estimate
        if self.hits >= 2 or self.voiced_evidence:
            alpha = .5 if self.voiced_evidence else .35 if self.mode in FM_MODES or self.relative else .7
            self.offset += alpha*(estimate-self.offset)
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
                "relative":self.relative,"track_count":len(self.tracks),"selected_track":self.selected_track,
                "state": "tracking" if self.locked else "hold" if self.offset else "acquiring"}
