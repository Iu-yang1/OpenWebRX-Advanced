/* global get_visible_freq_range, center_freq, bandwidth, fft_size, Waterfall */
function Spectrum(el, msec) {
    this.el    = el;
    this.msec  = msec;
    this.ctx   = null;
    this.min   = 0;
    this.max   = 0;
    this.timer = 0;
    this.data  = [];
    this.lastUpdate = null;
    this.lastDraw = null;
    this.traceMode = "live";
    this.analysis = null;
    this.markerReference = null;
    this.markerFrequency = null;
    this.lastPeak = null;

    // Make sure canvas fills the container
    el.style.width  = '100%';
    el.style.height = '100%';

    // Start with hidden spectrum display
    this.close();
};

Spectrum.prototype.update = function(data, center, span) {
    // Do not update if no redraw timer or no canvas
    if (!this.timer || (this.el.clientHeight == 0)) return;

    if (Number.isFinite(center) && Number.isFinite(span) && span > 0) {
        this.updateAnalysis(data, center, span);
    }
    var i = this.data.length < data.length? this.data.length : data.length;

    // Truncate stored data length, add and fill missing data
    if (this.data.length > i) {
        this.data.length = i;
    } else if(this.data.length < data.length) {
        this.data.length = data.length;
        for(var j=i; j<data.length; ++j) this.data[j] = data[j];
    }

    // Preserve the former 30 FPS decay rate at any incoming FFT cadence.
    var now = performance.now();
    var dt = this.lastUpdate === null ? 1000 / 30 : now - this.lastUpdate;
    this.lastUpdate = now;
    var decay = 1 - Math.pow(0.9, dt * 30 / 1000);
    for(var j=0; j<i; ++j) {
        this.data[j] = data[j]>this.data[j]?
            data[j] : this.data[j] + (data[j] - this.data[j]) * decay;
    }

//    this.min = Math.min(...data);
//    this.max = Math.max(...data);
    var wf_range = Waterfall.getRange();
    this.min = wf_range.min - 5;
    this.max = wf_range.max + 5;
};


/* These traces are relative legacy FFT values, not calibrated dBFS/dBm. */
Spectrum.prototype.setTraceMode = function(mode) {
    if (!["live","max","min","average"].includes(mode)) return;
    this.traceMode = mode;
    this.resetAnalysis();
};
Spectrum.prototype.resetAnalysis = function() {
    this.analysis = null;
    this.lastPeak = null;
    this.markerReference = null;
    this.markerFrequency = null;
};
Spectrum.prototype.updateAnalysis = function(data, center, span) {
    if (!data.length) return;
    let state = this.analysis;
    if (!state || state.center !== center || state.span !== span || state.values.length !== data.length) {
        state = {center,span,values:Float64Array.from(data),count:1};
        this.analysis = state;
        this.markerReference = null;
        this.markerFrequency = null;
        return;
    }
    state.count++;
    for (let i=0; i<data.length; i++) {
        const v = data[i];
        if (!Number.isFinite(v)) continue;
        const previous = state.values[i];
        if (!Number.isFinite(previous) || this.traceMode === "live") state.values[i] = v;
        else if (this.traceMode === "max") state.values[i] = Math.max(previous,v);
        else if (this.traceMode === "min") state.values[i] = Math.min(previous,v);
        else {
            // Average linear relative power, not logarithmic dB.
            const weight = 1 / state.count;
            const high = Math.max(v,previous);
            state.values[i] = high + 10*Math.log10((1-weight)*10**((previous-high)/10) + weight*10**((v-high)/10));
        }
    }
};
Spectrum.prototype.findPeak = function(low,high) {
    const state = this.analysis;
    if (!state) return null;
    const bin = state.span/state.values.length;
    const first = state.center - state.span/2;
    let peak = null;
    for (let i=0; i<state.values.length; i++) {
        const frequency = first+i*bin;
        const level = state.values[i];
        if (frequency >= low && frequency <= high && Number.isFinite(level) && (!peak || level > peak.level)) {
            peak = {frequency,level,bin};
        }
    }
    return peak;
};
Spectrum.prototype.searchPeak = function() {
    const range = get_visible_freq_range();
    const peak = this.findPeak(range.start,range.end);
    if (peak) this.markerFrequency = peak.frequency;
    this.updateMarkerReadout();
};
Spectrum.prototype.setReference = function() {
    this.markerReference = this.lastPeak ? {...this.lastPeak} : null;
    this.updateMarkerReadout();
};
Spectrum.prototype.markerAt = function(frequency) {
    const state = this.analysis;
    if (!state || frequency == null) return null;
    const bin = state.span/state.values.length;
    const index = Math.round((frequency-state.center+state.span/2)/bin);
    if (index < 0 || index >= state.values.length || !Number.isFinite(state.values[index])) return null;
    return {frequency:state.center-state.span/2+index*bin,level:state.values[index],bin};
};
Spectrum.prototype.updateMarkerReadout = function() {
    const node = document.getElementById("openwebrx-spectrum-measurement");
    if (!node) return;
    const marker = this.markerAt(this.markerFrequency);
    this.lastPeak = marker;
    if (!marker) {
        node.textContent = this.analysis ? "Bin spacing: " + (this.analysis.span/this.analysis.values.length).toFixed(2) + " Hz · relative FFT" : "Waiting for FFT";
        return;
    }
    const ref = this.markerReference;
    node.textContent = "M1 " + marker.frequency.toFixed(1) + " Hz · " + marker.level.toFixed(2) + " relative dB" +
        (ref ? " · Δ " + (marker.frequency-ref.frequency).toFixed(1) + " Hz / " + (marker.level-ref.level).toFixed(2) + " dB" : "") +
        " · bin " + marker.bin.toFixed(2) + " Hz";
};

Spectrum.prototype.draw = function() {
    // Do not draw if no redraw timer or no canvas
    if (!this.timer || (this.el.clientHeight == 0)) return;

    var vis_freq    = get_visible_freq_range();
    var vis_center  = vis_freq.center;
    var vis_start   = 0.5 - (center_freq - vis_freq.start) / bandwidth;
    var vis_end     = 0.5 - (center_freq - vis_freq.end) / bandwidth;

    var data_start  = Math.round(fft_size * vis_start);
    var data_end    = Math.round(fft_size * vis_end);
    var data_width  = data_end - data_start;
    var data_height = Math.abs(this.max - this.min);
    var spec_width  = this.el.offsetWidth;
    var spec_height = this.el.offsetHeight;

    // If canvas got resized, or no context yet...
    if (!this.ctx || spec_width!=this.el.width || spec_height!=this.el.height) {
        this.el.width  = spec_width;
        this.el.height = spec_height;
        this.ctx = this.el.getContext("2d");
        this.ctx.fillStyle = "rgba(255, 255, 255, 0.4)";
        this.ctx.strokeStyle = "rgba(255, 255, 0, 1.0)";
        this.ctx.lineWidth = 1;
    }

    // Clear canvas to transparency
    this.ctx.clearRect(0, 0, spec_width, spec_height);

    // Mark currently tuned frequences
//    var demodulators = getDemodulators();
//    for (var i=0; i<demodulators.length; i++) {
//        var f = demodulators[i].get_offset_frequency() + center_freq;
//        var x = scale_px_from_freq(f, range);
//        this.ctx.beginPath();
//        this.ctx.moveTo(x, 0);
//        this.ctx.lineTo(x, spec_height);
//        this.ctx.stroke();
//    }

    // Draw a selected measurement trace without changing waterfall/scanner data.
    var trace = this.traceMode !== "live" && this.analysis ? this.analysis.values : this.data;
    if (this.analysis) this.updateMarkerReadout();
    // Draw spectrum
    if (data_width <= 0 || data_height <= 0 || !trace.length) return;
    if(spec_width <= data_width) {
        var x_ratio = data_width / spec_width;
        var y_ratio = spec_height / data_height;
        for(var x=0; x<spec_width; x++) {
            var lo = Math.max(0, data_start + Math.floor(x * x_ratio));
            var hi = Math.min(trace.length, data_start + Math.floor((x + 1) * x_ratio));
            var peak = -Infinity;
            for (var i = lo; i < hi; i++) peak = Math.max(peak, trace[i]);
            var y = (peak - this.min) * y_ratio;
            if (!Number.isFinite(y)) continue;
            this.ctx.fillRect(x, spec_height, 1, -y);
        }
    } else {
        var x_ratio = spec_width / data_width;
        var y_ratio = spec_height / data_height;
        var x_pos   = 0;
        for(var x=0; x<data_width; x++) {
            var y = (trace[data_start + x] - this.min) * y_ratio;
            var k = ((x + 1) * x_ratio) | 0;
            this.ctx.fillRect(x_pos, spec_height, k - x_pos, -y);
            x_pos = k;
        }
    }
    const marker = this.markerAt(this.markerFrequency);
    if (marker && marker.frequency >= vis_freq.start && marker.frequency <= vis_freq.end) {
        const x = (marker.frequency-vis_freq.start)/(vis_freq.end-vis_freq.start)*spec_width;
        this.ctx.beginPath();
        this.ctx.moveTo(x,0);
        this.ctx.lineTo(x,spec_height);
        this.ctx.stroke();
    }
};

Spectrum.prototype.close = function() {
    // Hide container
    this.el.parentElement.classList.remove('expanded');

    // Stop redraw timer
    if (this.timer) {
        cancelAnimationFrame(this.timer);
        this.timer = 0;
    }

    // Clear spectrum data
    this.resetAnalysis();
    this.data = [];
    this.lastUpdate = null;
    this.lastDraw = null;
};

Spectrum.prototype.open = function() {
    // Show container
    this.el.parentElement.classList.add('expanded');

    // Start redraw timer
    if (!this.timer) {
        var me = this;
        function tick(now) {
            if (!me.timer) return;
            if (me.lastDraw === null || now - me.lastDraw >= me.msec - 1) {
                me.lastDraw = now;
                me.draw();
            }
            if (me.timer) me.timer = requestAnimationFrame(tick);
        }
        this.timer = requestAnimationFrame(tick);
    }
};

Spectrum.prototype.toggle = function(on) {
    // If no argument given, toggle spectrum
    if (typeof(on) === 'undefined') on = !this.timer;

    // Toggle based on the current redraw timer state
    if (this.timer && !on) {
        this.close();
    } else if (!this.timer && on) {
        this.open();
    }
};
