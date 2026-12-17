"""Short-frame voiced harmonic lattice observations, modulo pitch, not RF references.

The estimator uses the same physical observation as SkyRoof AFC's voiced
lattice fit. Each short frame estimates pitch and intercept independently;
only mutually supported intercepts can drive an operator-anchored correction.
"""
import numpy as np


def fit_voiced(frame, rate, side):
    nfft = 1 << (2*len(frame)-1).bit_length()
    power = np.abs(np.fft.fft(frame*np.hanning(len(frame)),nfft))**2
    freqs = np.fft.fftfreq(nfft,1/rate)*side
    lane = (freqs>=300)&(freqs<=2700)
    noise = power[(freqs>=-3000)&(freqs<=-300)]
    if not np.any(lane) or not len(noise):
        return None
    floor = max(float(np.median(noise)),1e-20)
    threshold = max(12*floor,1e-4*float(np.max(power[lane])))
    bins = np.flatnonzero(lane & (power>threshold))
    bins = bins[(bins>0)&(bins<len(power)-1)]
    bins = bins[(power[bins]>power[bins-1])&(power[bins]>=power[bins+1])]
    # Hann sidelobes must not compete as independent harmonics, especially
    # when the opposite-side noise estimate approaches zero. Three inverse
    # window durations separate peaks without merging a 70 Hz pitch lattice.
    selected = []
    separation_hz = 3*rate/len(frame)
    for candidate in bins[np.argsort(power[bins])[::-1]]:
        if all(abs(freqs[candidate]-freqs[other])>=separation_hz for other in selected):
            selected.append(candidate)
            if len(selected)==18:
                break
    bins = np.asarray(selected,dtype=int)
    if len(bins)<5:
        return None
    logp = np.log(np.maximum(power[bins[:,None]+np.arange(-1,2)],1e-30))
    curve = logp[:,0]-2*logp[:,1]+logp[:,2]
    delta = np.clip(.5*(logp[:,0]-logp[:,2])/np.minimum(curve,-1e-12),-.5,.5)
    hz = freqs[bins]+side*delta*rate/nfft
    weights = np.log(power[bins]/floor)
    pitches = np.arange(70.,351.,.5)
    phases = np.sum(np.exp(2j*np.pi*hz[None,:]/pitches[:,None])*weights,axis=1)
    scores = np.abs(phases)/weights.sum()
    for i in np.argsort(scores)[::-1][:15]:
        if scores[i]<.78:
            break
        result = refine_lattice(hz,weights,pitches[i],np.angle(phases[i])*pitches[i]/(2*np.pi))
        if result is not None:
            offset,pitch,sigma = result
            return side*offset,pitch,sigma
    return None


def refine_lattice(hz,weights,pitch,offset):
    orders = np.rint((hz-offset)/pitch)
    good = np.abs(hz-offset-orders*pitch)<=10
    if np.count_nonzero(good)<5 or weights[good].sum()<.65*weights.sum():
        return None
    indices = np.flatnonzero(good)
    indices = indices[np.argsort(weights[indices])[::-1]]
    _, unique = np.unique(orders[indices],return_index=True)
    indices = indices[unique]
    if len(indices)<5 or np.count_nonzero(np.diff(np.sort(orders[indices]))==1)<2:
        return None
    w,a,b = weights[indices],orders[indices],hz[indices]
    if w.sum()<.65*weights.sum():
        return None
    mean_a,mean_b = np.average(a,weights=w),np.average(b,weights=w)
    spread = np.sum(w*(a-mean_a)**2)
    if spread<=0:
        return None
    slope = np.sum(w*(a-mean_a)*(b-mean_b))/spread
    if not 70<=slope<=350 or abs(slope-pitch)>3:
        return None
    intercept = mean_b-slope*mean_a
    variance = np.average((b-intercept-slope*a)**2,weights=w)
    sigma = max(2.,np.sqrt(variance*(1+mean_a**2*w.sum()/spread)/len(w)))
    if variance>36 or sigma>10:
        return None
    return float((intercept+slope/2)%slope-slope/2),float(slope),float(sigma)


class VoicedReference:
    def __init__(self,rate,side):
        self.rate = rate
        self.side = side
        self.anchor = None

    def estimate(self,samples,correction):
        n = max(64,round(.064*self.rate))
        fits = []
        for start in range(0,len(samples)-n+1,n//2):
            fit = fit_voiced(samples[start:start+n],self.rate,self.side)
            if fit is not None:
                fits.append(fit)
        if len(fits)<2:
            return None,0.
        target = None if self.anchor is None else self.anchor+correction
        candidates = []
        for offset,pitch,sigma in fits:
            value = offset if target is None else target+(offset-target+pitch/2)%pitch-pitch/2
            if target is None or abs(value-target)<=30:
                candidates.append((value,sigma))
        if len(candidates)<2:
            return None,0.
        clusters = [[v for v in candidates if abs(v[0]-a[0])<=8] for a in candidates]
        cluster = max(clusters,key=len)
        if len(cluster)<2 or len(cluster)<.6*len(candidates):
            return None,0.
        value = float(np.average([v[0] for v in cluster],weights=[1/v[1]**2 for v in cluster]))
        if self.anchor is None:
            # Establish the reference at the existing receiver correction,
            # rather than treating the principal pitch branch as absolute CFO.
            self.anchor = value-correction
            return None,0.
        return value-self.anchor,min(.95,.6+.05*len(cluster))
