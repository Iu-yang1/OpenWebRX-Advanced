/* Color mapping is independent of display scheduling; retain every received row. */
function colorWaterfallRow(samples, palette, min, max) {
    const output = new Uint8ClampedArray(samples.length * 4);
    const last = palette.length - 1;
    const span = max - min;
    for (let i = 0; i < samples.length; i++) {
        const normalized = (samples[i] - min) / span;
        const v = (Number.isNaN(normalized) ? 0 : Math.max(0, Math.min(1, normalized))) * last;
        const lo = Math.floor(v), hi = Math.min(lo + 1, last), fraction = v - lo;
        for (let c = 0; c < 3; c++) output[4*i+c] = palette[lo][c] + fraction*(palette[hi][c]-palette[lo][c]);
        output[4*i+3] = 255;
    }
    return output;
}
if (typeof WorkerGlobalScope !== "undefined" && self instanceof WorkerGlobalScope) {
    let palette;
    self.onmessage = ({data}) => {
        if (data.palette) palette = data.palette;
        const rgba = colorWaterfallRow(new Float32Array(data.samples), palette, data.min, data.max);
        self.postMessage({id: data.id, rgba: rgba.buffer}, [rgba.buffer]);
    };
}
