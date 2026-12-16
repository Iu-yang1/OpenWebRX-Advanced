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

test('DSP controls send NR parameters and shared hardware key without storing it', () => {
    const fields = new Map();
    const sent = [];
    const saved = [];
    const c = load('htdocs/lib/UI.js', {
        $: selector => ({
            val(value) { if (arguments.length) { fields.set(selector, value); return this; } return fields.get(selector); },
            prop(name, value) { fields.set(selector + name, value); return this; },
            attr() { return this; },
            text(value) { fields.set(selector + 'text', value); return this; }
        }),
        LS: {save: (k, v) => saved.push([k, v])},
        ws: {readyState: 1, send: message => sent.push(JSON.parse(message))},
        WebSocket: {OPEN: 1}
    });
    // Legacy shortcuts can run before the new preset controls are mounted.
    c.UI.describeDspFunction = () => assert.fail('Preset UI is not initialized');
    c.UI.setNR(-5);
    c.UI.toggleNR(true);
    assert.equal(fields.get('#openwebrx-nr-enabledchecked'), true);
    assert.equal(fields.get('#openwebrx-nr-valuetext'), '-5 dB');
    assert.deepEqual(sent.at(-1).params, {nr_enabled: true, nr_threshold: -5});
    c.UI.hardwareGainSupported = c.UI.hardwareGainAllowed = true;
    c.UI.getDemodulatorPanel = () => ({getMagicKey: () => 'url-key'});
    fields.set('#openwebrx-gain-key', 'entered-key');
    c.UI.setHardwareGain('rf_gain', 'auto');
    assert.deepEqual(sent.at(-1), {type: 'sethardwaregain', params: {name: 'rf_gain', value: 'auto', key: 'entered-key'}});
    assert.ok(!saved.some(([, value]) => value === 'entered-key'));
    c.UI.updateInterferenceState({
        nr: {active: true, threshold_db: -5},
        nb: {active: true, samples: 1000, blanked: 12},
        notch: {active: true, samples: 12000, auto: true, auto_frequency: 1000}
    });
    assert.match(fields.get('#openwebrx-interference-statustext'), /12\/1000.*1000\.0 Hz/);
});

test('advanced DSP defaults, IF and audio commands stay per client', () => {
    const fields = new Map(), sent = [], saved = new Map();
    const c = load('htdocs/lib/UI.js', {
        document: {getElementById(id) {
            if (!fields.has(id)) fields.set(id, {value: '', checked: false, checkValidity: () => true});
            return fields.get(id);
        }},
        LS: {has: k => saved.has(k), loadStr: k => saved.get(k), save: (k,v) => saved.set(k,v)},
        ws: {readyState: 1, send: message => sent.push(JSON.parse(message))},
        WebSocket: {OPEN: 1}
    });
    c.UI.loadEnhancements();
    assert.equal(sent.length, 5);
    assert.equal(sent[0].params.audio_enhancement.nr, 'off');
    assert.equal(sent[1].params.if_enhancement.wide_nb, false);
    fields.get('dsp-audio-nr').value = 'spectral';
    c.UI.applyEnhancement('audio');
    assert.equal(sent.at(-1).params.audio_enhancement.nr, 'spectral');
    c.UI.resetEnhancement('audio');
    assert.equal(sent.at(-1).params.audio_enhancement.nr, 'off');
});

test('measurement traces keep linear power, reset on tuning and locate raw bins', () => {
    const c = load('htdocs/lib/Spectrum.js', {});
    const s = new c.Spectrum({style:{},parentElement:{classList:{remove(){}}}},16);
    s.setTraceMode('average');
    s.updateAnalysis([-20,-10,-30,-40],1000,400);
    s.updateAnalysis([-20,-20,-30,-40],1000,400);
    assert.ok(Math.abs(s.findPeak(800,1100).level - 10*Math.log10(0.055)) < 1e-9);
    assert.equal(s.findPeak(800,1100).frequency,900);
    s.setTraceMode('max');
    s.updateAnalysis([-20,-10,-30,-40],1000,400);
    s.updateAnalysis([-5,-20,-30,-40],1000,400);
    assert.equal(s.findPeak(800,1100).level,-5);
    s.setTraceMode('min');
    s.updateAnalysis([-20,-10,-30,-40],1000,400);
    s.updateAnalysis([-5,-20,-30,-40],1000,400);
    assert.equal(s.markerAt(800).level,-20);
    s.markerReference={frequency:900,level:-20};
    s.updateAnalysis([-40,-30,-40,-50],2000,400);
    assert.equal(s.markerReference,null);
    assert.equal(s.findPeak(1800,2100).frequency,1900);
});

test('observation protocol validates the exact binary sample sequence and builds mono WAV', () => {
    const c = load('htdocs/lib/Observation.js', {});
    const observation=vm.runInContext('Observation',c);
    const buf=new ArrayBuffer(32), view=new DataView(buf);
    view.setUint32(0,0x4f575331); view.setBigUint64(4,3n); view.setBigUint64(12,20n);
    view.setUint32(20,1);
    const frame=observation.decodeFrame(buf,{datatype:'cf32_le'},3,20);
    assert.equal(frame.count,1);
    assert.equal(frame.payload.byteLength,8);
    assert.throws(()=>observation.decodeFrame(buf,{datatype:'cf32_le'},4,20),/discontinuous/);
    assert.throws(()=>observation.decodeFrame(buf,{datatype:'ri16_le'},3,20),/Invalid/);
    const wav=new DataView(observation.wavHeader(12000,24000));
    assert.equal(wav.getUint32(24,true),12000);
    assert.equal(wav.getUint16(22,true),1);
    assert.equal(wav.getUint32(40,true),24000);
});
test('rotary keyboard mapping supports repeats and button actions without eval', () => {
    const actions=[];
    const c=load('htdocs/lib/ReceiverControls.js',{
        tuneBySteps:n=>actions.push(n),
        UI:{toggleMute:()=>actions.push('mute')},
        Shortcuts:{},Observation:{}
    });
    const controls=vm.runInContext('ReceiverControls',c);
    controls.mappings={F13:'tune_up',F14:'tune_down',F15:'mute'};
    assert.equal(controls.dispatchInput('F13'),false);
    controls.config.enabled=true;
    const event=(code,repeat=false)=>({code,repeat,preventDefault(){}});
    assert.equal(controls.dispatch(event('F13')),true);
    assert.equal(controls.dispatch(event('F13',true)),true);
    assert.equal(controls.dispatch(event('F14')),true);
    assert.equal(controls.dispatch(event('F15')),true);
    assert.equal(controls.dispatch(event('F15',true)),true);
    assert.deepEqual(actions,[1,1,-1,'mute']);
    assert.equal(controls.dispatch(event('F16')),false);
    assert.equal(controls.invoke('constructor'),false);
});

test('serial framing and HID exact report mapping reuse receiver action registry', () => {
    const actions=[];
    const c=load('htdocs/lib/ReceiverControls.js',{
        tuneBySteps:n=>actions.push(n),UI:{toggleMute:()=>actions.push('mute')},
        Shortcuts:{},Observation:{}
    });
    const controls=vm.runInContext('ReceiverControls',c);
    controls.config.enabled=true;
    controls.mappings={'serial:CW':'tune_up','serial:CCW':'tune_down','hid:1:2:3:00ff':'mute'};
    controls.serialInput('C');
    controls.serialInput('W\r\nCCW\nunknown\n');
    const key=vm.runInContext('ReceiverControls.hidKey({vendorId:1,productId:2},3,new DataView(new Uint8Array([0,255]).buffer))',c);
    assert.equal(key,'hid:1:2:3:00ff');
    assert.equal(controls.dispatchInput(key),true);
    assert.equal(controls.dispatchInput(key,true),true);
    assert.deepEqual(actions,[1,-1,'mute']);
});

test('current PCM capture interleaves stereo and writes correct WAV header', () => {
    const elements={limit:{value:1},duration:{value:0.000041666666666666665}};
    const c=load('htdocs/lib/Observation.js',{document:{getElementById:id=>elements[id.slice(4)]??(elements[id.slice(4)]={})}});
    const result=vm.runInContext(`Observation.startListening();
        Observation.receiveListening([new Int16Array([1,2,3]),new Int16Array([-1,-2,-3])],48000);
        ({samples:Observation.capture.samples, bytes:Observation.capture.bytes,
          listening:Observation.listening, data:Array.from(new Int16Array(Observation.capture.chunks[0])),
          channels:new DataView(Observation.wavHeader(48000,8,2)).getUint16(22,true),
          blockAlign:new DataView(Observation.wavHeader(48000,8,2)).getUint16(32,true)})`,c);
    assert.equal(result.samples,2);
    assert.equal(result.bytes,8);
    assert.equal(result.listening,false);
    assert.deepEqual(Array.from(result.data),[1,-1,2,-2]);
    assert.equal(result.channels,2);
    assert.equal(result.blockAlign,4);
});


test('measured IQ gain metadata validates intervals and merges only identical states', () => {
    const context=load('htdocs/lib/Observation.js',{});
    const observation=vm.runInContext('Observation',context);
    const capture={samples:0,gainEpoch:null,gainAnnotations:[],pendingGain:null};
    for (const start of [0,100]) {
        capture.pendingGain={epoch:2,sample_start:start,sample_count:100,
            spans:[{sample_start:start,sample_count:100,gain_db:30,settled:true}]};
        observation.acceptGainMetadata(capture,100);
        capture.samples+=100;
    }
    assert.equal(capture.gainAnnotations.length,1);
    assert.equal(capture.gainAnnotations[0]['core:sample_count'],200);
    capture.pendingGain={epoch:2,sample_start:200,sample_count:50,spans:[]};
    observation.acceptGainMetadata(capture,50);
    capture.samples+=50;
    assert.equal(capture.gainAnnotations[1]['owrx:gain_settled'],false);
    assert.equal(capture.gainAnnotations[1]['owrx:gain_db'],undefined);
    assert.throws(()=>observation.acceptGainMetadata(capture,50),/Missing gain metadata/);
    capture.pendingGain={epoch:3,sample_start:250,sample_count:50,spans:[]};
    assert.throws(()=>observation.acceptGainMetadata(capture,50),/epoch/);
});
