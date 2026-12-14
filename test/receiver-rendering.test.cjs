const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function load(path, globals) {
    const context = vm.createContext(globals);
    vm.runInContext(fs.readFileSync(path, 'utf8'), context);
    return context;
}

test('spectrum retains a narrow peak during pixel reduction', () => {
    const fills = [];
    const canvas = {
        style: {}, clientHeight: 100, offsetWidth: 2, offsetHeight: 100,
        parentElement: {classList: {remove() {}, add() {}}},
        getContext: () => ({clearRect() {}, fillRect(...args) { fills.push(args); }})
    };
    const c = load('htdocs/lib/Spectrum.js', {
        performance: {now: () => 0},
        get_visible_freq_range: () => ({start: 0, end: 8, center: 4}),
        center_freq: 4, bandwidth: 8, fft_size: 8
    });
    const spectrum = new c.Spectrum(canvas, 1000/60);
    spectrum.timer = 1;
    spectrum.data = [0,0,10,0,0,0,0,1];
    spectrum.min = 0;
    spectrum.max = 10;
    spectrum.draw();
    assert.deepEqual(fills, [[0,100,1,-100],[1,100,1,-10]]);
});

test('spectrum decay matches across incoming frame rates', () => {
    let clock = 0;
    const c = load('htdocs/lib/Spectrum.js', {
        performance: {now: () => clock},
        Waterfall: {getRange: () => ({min: -100, max: 0})}
    });
    function decay(rate) {
        clock = 0;
        const s = new c.Spectrum({style: {}, clientHeight: 1, parentElement: {classList: {remove() {}}}}, 16.67);
        s.timer = 1;
        s.update([0]);
        for (let i=1; i<=rate; i++) {
            clock = i*1000/rate;
            s.update([-100]);
        }
        return s.data[0];
    }
    assert.ok(Math.abs(decay(30)-decay(120)) < 1e-9);
});

test('waterfall writes clamped RGBA and clears unused pixels', () => {
    const c = load('htdocs/lib/Waterfall.js', {chroma: {scale: () => ({colors: () => [[0,0,0],[255,255,255]]})}});
    c.Waterfall.colors = [[0,0,0],[255,255,255]];
    c.Waterfall.levels = {min: -100, max: 0};
    const out = new Uint8ClampedArray(24).fill(123);
    c.Waterfall.drawLine(out, [-200,-50,1,NaN,0]);
    assert.deepEqual(Array.from(out), [
        0,0,0,255,128,128,128,255,255,255,255,255,
        0,0,0,255,255,255,255,255,0,0,0,0
    ]);
});


test('DRM receiver status uses the Dream enum rather than boolean semantics', () => {
    const c = load('htdocs/lib/MetaPanel.js', {$: {fn: {}}});
    const values = [];
    const panel = {setIndicator: (name, value) => values.push([name, value])};
    const f = c.DrmMetaPanel.prototype.setRxIndicator;
    for (const status of [0, 1, 2, -1, undefined]) f.call(panel, 'msc', status);
    assert.deepEqual(values, [['msc',1],['msc',-1],['msc',-1],['msc',0],['msc',0]]);
});
