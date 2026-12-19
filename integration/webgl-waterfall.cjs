const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');

(async () => {
    const server = http.createServer((req,res) => {
        if (req.url === '/') {
            res.setHeader('Content-Type','text/html');
            return res.end('<div id="target" style="height:4px;width:8px"></div><script src="/static/lib/WaterfallWorker.js"></script><script src="/static/lib/GpuWaterfall.js"></script>');
        }
        const allowed = ['/static/lib/WaterfallWorker.js','/static/lib/GpuWaterfall.js'];
        if (!allowed.includes(req.url)) {res.writeHead(404);return res.end();}
        res.setHeader('Content-Type','text/javascript');
        res.end(fs.readFileSync(path.join('htdocs',req.url.slice(8))));
    });
    await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
    let browser;
    try {
        browser = await chromium.launch({headless:true,args:['--use-angle=swiftshader','--enable-unsafe-swiftshader']});
        await require("./receiver-layout.cjs")(browser);
        await require('./receiver-locale.cjs')(browser, 'http://127.0.0.1:' + server.address().port);
        const page = await browser.newPage();
        await page.goto('http://127.0.0.1:'+server.address().port);
        const result = await page.evaluate(async()=>{
            const w = new GpuWaterfall(document.getElementById('target'),8,()=>{});
            const hasWorker = !!w.worker;
            const palette=[[0,0,0],[255,255,255]];
            for(const level of [0,25,50,75,100]) w.add(new Float32Array(8).fill(level),palette,0,100);
            const limit=performance.now()+5000;
            while(w.pending.size && performance.now()<limit) await new Promise(r=>setTimeout(r,20));
            w.present();
            const pixels=new Uint8Array(8*4*4);
            w.gl.readPixels(0,0,8,4,w.gl.RGBA,w.gl.UNSIGNED_BYTE,pixels);
            const rows=Array.from({length:4},(_,i)=>pixels[i*8*4]);
            const error=w.gl.getError(),pending=w.pending.size,count=w.count;
            w.close();
            return {hasWorker,rows,error,pending,count};
        });
        assert.equal(result.hasWorker,true);
        assert.equal(result.pending,0);
        assert.equal(result.error,0);
        assert.equal(result.count,4);
        assert.deepEqual(result.rows,[64,128,191,255]);
        console.log('WebGL2 shader, Worker transfer and texture ring wrap passed',result);
        const large = await page.evaluate(async()=>{
            const target = document.getElementById('target');
            target.style.width = '320px';
            const w = new GpuWaterfall(target,16384,()=>{});
            const palette = [[0,0,0],[255,255,255]];
            const data = new Float32Array(16384).fill(25);
            data.fill(100,8192);
            w.add(data,palette,0,100);
            const limit = performance.now()+5000;
            while(w.pending.size && performance.now()<limit) await new Promise(r=>setTimeout(r,20));
            w.present();
            const width=w.canvas.width;
            const pixels=new Uint8Array(width*4);
            w.gl.readPixels(0,3,width,1,w.gl.RGBA,w.gl.UNSIGNED_BYTE,pixels);
            const before={width,left:pixels[0],right:pixels[4*(width-1)],error:w.gl.getError(),pending:w.pending.size};
            target.style.width='640px';
            w.present();
            const resized=w.canvas.width;
            w.disableWorker();
            w.add(new Float32Array(16384).fill(50),palette,0,100);
            w.present();
            const after=new Uint8Array(4);
            w.gl.readPixels(0,3,1,1,w.gl.RGBA,w.gl.UNSIGNED_BYTE,after);
            const result={...before,resized,fallback:after[0],count:w.count,textureWidth:w.width,afterError:w.gl.getError()};
            w.close();
            return result;
        });
        assert.equal(large.textureWidth,16384);
        assert.equal(large.width,320);
        assert.equal(large.resized,640);
        assert.equal(large.left,64);
        assert.equal(large.right,255);
        assert.equal(large.pending,0);
        assert.equal(large.error,0);
        assert.equal(large.afterError,0);
        assert.equal(large.fallback,128);
        assert.equal(large.count,2);
        console.log('16384-bin texture, display-width resize, and synchronous fallback passed',large);
        // Exercise the real receiver controls and stylesheet rather than mocked DOM layout.
        const html = fs.readFileSync('htdocs/index.html','utf8');
        const start = html.indexOf('<div id="openwebrx-section-gain"');
        const end = html.indexOf('<div id="openwebrx-section-settings"',start);
        assert.ok(start >= 0 && end > start);
        const css=fs.readFileSync('htdocs/css/openwebrx.css','utf8');
        await page.setContent('<style>'+css+'</style><div style="width:259px">'+html.slice(start,end)+'</div>');
        await page.addScriptTag({content:fs.readFileSync('htdocs/lib/jquery-3.7.1.min.js','utf8')});
        await page.addScriptTag({content:fs.readFileSync('htdocs/lib/UI.js','utf8')});
        const controls = await page.evaluate(()=>{
            const store = new Map([['waterfall_renderer','canvas'],['agc_profile','slow']]);
            window.LS = {has:k=>store.has(k),loadStr:k=>store.get(k),loadBool:k=>store.get(k),loadInt:k=>store.get(k),save:(k,v)=>store.set(k,v)};
            const sent=[];
            window.ws={readyState:WebSocket.OPEN,send:value=>sent.push(JSON.parse(value))};
            window.setWaterfallRenderer=renderer=>{window.selectedRenderer=renderer;};
            UI.getDemodulatorPanel=()=>({getMagicKey:()=> 'test-key'});
            UI.setAgcProfiles(['fast','slow']);
            UI.configureHardwareGain({allow_center_freq_changes:false,allow_hardware_gain_changes:true,runtime_gain_supported:true,rf_gain:40,rfgain_sel:2});
            UI.setHardwareGain('rfgain_sel',3);
            UI.setHardwareGain('rf_gain',30);
            UI.setHardwareGain('rf_gain','auto');
            UI.configureHardwareGain({rf_gain:'auto'});
            const gain=document.getElementById('openwebrx-gain-controls');
            const visible=Array.from(gain.querySelectorAll('input,select,button')).filter(el=>!el.closest("[hidden]")).every(el=>{
                const r=el.getBoundingClientRect(), g=gain.getBoundingClientRect();
                return r.height>0 && r.bottom<=g.bottom+1 && !el.disabled;
            });
            const auto=document.getElementById('openwebrx-hardware-agc').value;
            UI.configureHardwareGain({runtime_gain_supported:false});
            const unsupportedDisabled=document.getElementById('openwebrx-rf-state').disabled;
            const unsupportedStatus=document.getElementById('openwebrx-gain-status').textContent;
            for(const key of ['setTheme','setOpacity','toggleOpacity','toggleCrossFreq','toggleFrame','toggleWheelSwap','toggleSpectrum','toggleBandplan','setWfTheme','setNR','toggleNR','loadInterference']) UI[key]=()=>{};
            UI.loadSettings();
            const defaultRenderer=window.selectedRenderer;
            UI.setWaterfallRenderer('canvas');
            UI.loadSettings();
            return {visible,auto,unsupportedDisabled,unsupportedStatus,sent,defaultRenderer,savedRenderer:window.selectedRenderer,agc:document.getElementById('openwebrx-agc-profile').value};
        });
        assert.equal(controls.visible,true);
        assert.equal(controls.auto,'auto');
        assert.equal(controls.unsupportedDisabled,true);
        assert.match(controls.unsupportedStatus,/does not advertise/);
        assert.equal(controls.defaultRenderer,'webgl');
        assert.equal(controls.savedRenderer,'canvas');
        assert.equal(controls.agc,'slow');
        assert.deepEqual(controls.sent.filter(x=>x.type==='sethardwaregain').map(x=>x.params),[
            {name:'rfgain_sel',value:3,key:'test-key'},
            {name:'rf_gain',value:30,key:'test-key'},
            {name:'rf_gain',value:'auto',key:'test-key'}
        ]);
        assert.ok(controls.sent.some(x=>x.type==='connectionproperties'&&x.params.agc_profile==='slow'));
        const airspy=await page.evaluate(()=>{
            const UI=window.UI;
            const sent=[];
            window.ws={readyState:WebSocket.OPEN,send:value=>sent.push(JSON.parse(value))};
            UI.configureHardwareGain({runtime_gain_supported:true,runtime_gain_family:"airspy",allow_hardware_gain_changes:true});
            const gains=Object.fromEntries(["LNA","MIX","VGA"].map(name=>[name,{value:5,min:0,max:15,step:1}]));
            UI.updateHardwareReadback({supported:true,hardware:"Airspy",gain_family:"airspy",agc:true,agc_supported:true,gains});
            document.getElementById("openwebrx-airspy-gain-LNA").value=8;
            const panel=document.getElementById("openwebrx-airspy-gain-controls");
            const rspHidden=document.getElementById("openwebrx-rsp-gain-controls").hidden;
            const click = label => Array.from(panel.querySelectorAll("button")).find(b => b.textContent === label).click();
            click("Apply manual gain");
            click("Hardware AGC");
            click("Apply preset");
            const text=document.getElementById("dsp-hardware-readback").textContent;
            UI.configureHardwareGain({runtime_gain_family:"sdrplay"});
            return {sent,rspHidden,text,hidden:panel.hidden};
        });
        assert.equal(airspy.rspHidden,true);
        assert.equal(airspy.hidden,true);
        assert.match(airspy.text,/not sample-aligned/);
        assert.deepEqual(airspy.sent.map(x=>x.params),[
            {name:"rf_gain",value:{LNA:8,MIX:5,VGA:5},key:"test-key"},
            {name:"rf_gain",value:"auto",key:"test-key"},
            {name:"rf_gain",value:{mode:"linearity",level:15},key:"test-key"}]);
        console.log('Receiver gain controls visible, independent authorization, AGC restore and renderer migration passed');

        // Per-function preset contract with actual markup and wire messages.
        await page.setContent('<style>'+css+'</style><div style="width:271px">'+html.slice(start,end)+'</div>');
        await page.addScriptTag({content:fs.readFileSync('htdocs/lib/jquery-3.7.1.min.js','utf8')});
        await page.addScriptTag({content:fs.readFileSync('htdocs/lib/UI.js','utf8')});
        const independent=await page.evaluate(()=>{
            const ui=window.UI;
            const store=new Map([["dsp_audio",JSON.stringify({...ui.enhancementDefaults.audio,nr:"adaptive",strength:0.4})],
                ["interference",JSON.stringify({nb:true,threshold_db:23,auto:false,frequencies:[1000],width:55})]]);
            const sent=[];
            window.LS={has:k=>store.has(k),loadStr:k=>store.get(k),save:(k,v)=>store.set(k,v)};
            window.ws={readyState:WebSocket.OPEN,send:s=>sent.push(JSON.parse(s))};
            ui.setNR(0); ui.toggleNR(false); ui.loadInterference(); ui.loadEnhancements(); ui.initDspFunctions();
            const select=(id,preset)=>{ui.dspFunctionElement(id).value=preset;ui.selectDspFunction(id,preset);};
            ui.setNR(-5);
            ui.toggleNR(true);
            const shortcut={values:ui.dspFunctionCurrent("legacy_nr"),message:sent.at(-1).params,
                status:ui.dspFunctionElement("legacy_nr","-status").textContent};
            const initial=ui.dspFunctionCurrent("nr");
            const count=Object.keys(ui.dspFunctions).length;
            const collapsed=Array.from(document.querySelectorAll(".dsp-function-parameters")).every(node=>!node.open);
            sent.length=0;
            ui.enhancementField("audio","strength").value="0.95";
            select("eq","dx");
            const eq=sent.at(-1).params.audio_enhancement;
            const draft=ui.enhancementField("audio","strength").value;
            ui.enhancementField("audio","eq_mid").value="5";
            ui.saveDspFunction("eq");
            select("nr","dfn");
            const nr=sent.at(-1).params.audio_enhancement;
            select("eq","warm"); select("eq","user");
            const saved=ui.dspFunctionCurrent("eq");
            ui.enhancementField("audio","eq_mid").value="9";
            ui.resetDspFunction("eq");
            const reset=ui.dspFunctionCurrent("eq");
            select("channel_nb","strong");
            const legacy=sent.at(-1).params.interference;
            select("notch","manual_narrow");
            const notch=sent.at(-1).params.interference;
            select("if_notch","narrow");
            const ifNotch=sent.at(-1).params.if_enhancement;
            select("wide_nb","strong");
            const wide=sent.at(-1).params.if_enhancement;
            ui.enhancementField("audio","highpass").value="4000";
            ui.enhancementField("audio","lowpass").value="3000";
            const n=sent.length;
            const invalid=ui.applyDspFunction("filter");
            const rejected=sent.length===n;
            ui.loadInterference();ui.loadEnhancements();ui.initDspFunctions();
            const reload=ui.dspFunctionCurrent("eq");
            const reloadId=ui.dspFunctionElement("eq").value;
            select("eq","flat");
            const flat=sent.at(-1).params.audio_enhancement;
            return {shortcut,initial,count,collapsed,eq,draft,nr,saved,reset,legacy,notch,ifNotch,wide,invalid,rejected,reload,reloadId,flat};
        });
        assert.deepEqual(independent.shortcut.values,[true,-5]);
        assert.deepEqual(independent.shortcut.message,{nr_enabled:true,nr_threshold:-5});
        assert.match(independent.shortcut.status,/modified from preset/);
        assert.equal(independent.count,14);
        assert.equal(independent.collapsed,true);
        assert.deepEqual(independent.initial,["adaptive",0.4]);
        assert.equal(independent.eq.nr,"adaptive");
        assert.equal(independent.eq.strength,0.4);
        assert.equal(independent.draft,"0.95");
        assert.equal(independent.eq.eq_low,-5);
        assert.equal(independent.nr.nr,"deepfilternet");
        assert.equal(independent.nr.eq_mid,5);
        assert.deepEqual(independent.saved,[-5,5,2]);
        assert.deepEqual(independent.reset,[-5,5,2]);
        assert.deepEqual(independent.legacy.frequencies,[1000]);
        assert.equal(independent.legacy.threshold_db,16);
        assert.equal(independent.notch.nb,true);
        assert.deepEqual(independent.notch.frequencies,[1000]);
        assert.equal(independent.notch.width,25);
        assert.equal(independent.ifNotch.notch_width,50);
        assert.equal(independent.wide.notch,true);
        assert.equal(independent.wide.notch_width,50);
        assert.equal(independent.invalid,false);
        assert.equal(independent.rejected,true);
        assert.deepEqual(independent.reload,[-5,5,2]);
        assert.equal(independent.reloadId,"user");
        assert.equal(independent.flat.eq_mid,0);
        assert.equal(independent.flat.nr,"deepfilternet");
        // Full floating receiver panel: use the production markup and CSS, not
        // just an isolated DSP section. Keep plugin buttons outside overflow.
        const panelStart = html.indexOf('<div class="openwebrx-panel" id="openwebrx-panel-receiver"');
        const panelEnd = html.indexOf('\n            </div>\n        </div>\n        <div id="openwebrx-error-overlay"',panelStart);
        assert.ok(panelStart >= 0 && panelEnd > panelStart);
        const globals = fs.readFileSync('htdocs/css/openwebrx-globals.css','utf8');
        await page.setContent('<style>'+globals+css+'</style><div id="webrx-page-container"><div style="height:72px;flex:none"></div><div class="openwebrx-waterfall-container"><div id="openwebrx-frequency-container" style="height:95px"></div><div id="webrx-canvas-background"></div><div id="openwebrx-panels-container"><div id="openwebrx-panels-container-right">'+html.slice(panelStart,panelEnd)+'</div></div></div></div>');
        await page.addScriptTag({content:fs.readFileSync('htdocs/lib/UI.js','utf8')});
        await page.addScriptTag({content:fs.readFileSync('htdocs/lib/Observation.js','utf8')});
        await page.addScriptTag({content:fs.readFileSync('htdocs/lib/ReceiverControls.js','utf8')});
        const observationUi=await page.evaluate(()=>{
            const obs=window.Observation, controls=window.ReceiverControls;
            const store=new Map(), steps=[];
            window.LS={has:key=>store.has(key),loadStr:key=>store.get(key),save:(key,value)=>store.set(key,value)};
            window.tuneBySteps=step=>steps.push(step);
            obs.initAnalysis();
            obs.selectAnalysisPreset("fine");
            const fine=obs.analysisParameters();
            obs.get("fft-size").value="8192";
            obs.saveAnalysisPreset();
            obs.selectAnalysisPreset("fast");
            obs.selectAnalysisPreset("user");
            const saved=obs.analysisParameters();
            controls.init();
            const sent=[];
            controls.configure({enabled:true,remote:true,channel:true,mappings:{F13:"tune_up"},hid:false,serial:false,baud:115200},v=>sent.push(v));
            const key=()=>new KeyboardEvent("keydown",{code:"F13",cancelable:true});
            controls.dispatch(key());
            if(sent.length!==1 || sent[0].type!=="station_control_register") throw Error("automatic remote registration missing");
            obs.configureAccess("fixture-ticket");
            if(obs.token()!=="fixture-ticket" || document.getElementById("obs-token")) throw Error("browser access configuration not server-owned");
            const socket={close(){obs.socket=null;obs.finishLocal();}};
            obs.socket=socket;
            obs.capture={chunks:[],bytes:0,samples:0,sequence:0,descriptor:null,complete:false,limit:1024,reason:"disconnected"};
            obs.receive(JSON.stringify({type:"started",id:"test",host_datetime:"2026-01-01T00:00:00Z",descriptor:{protocol:1,kind:"if",datatype:"cf32_le",frequency:14074000,sample_rate:12000}}),socket);
            const buffer=new ArrayBuffer(32), view=new DataView(buffer);
            view.setUint32(0,0x4f575331);view.setUint32(20,1);
            obs.receive(buffer,socket);
            obs.receive(JSON.stringify({type:"ended",state:"finished",samples:1,reason:"stopped"}),socket);
            obs.drawAnalysis({peak_hz:14074000,peak_dbfs:-20,rbw_enbw_hz:4.39,vbw_hz:0.5,channel_power_dbfs:-19,median_psd_dbfs_hz:-90,obw_99_hz:40,psd_dbfs_hz:[-90,-20,-90]});
            const readout=obs.get("analysis-status").textContent;
            const frame={peak_hz:14074000,peak_dbfs:-20,rbw_enbw_hz:4.39,vbw_hz:0.5,channel_power_dbfs:-19,median_psd_dbfs_hz:-90,obw_99_hz:40,psd_dbfs_hz:[-90,-20,-90],rf_reference:{uncertainty_db:1},rf_estimate_valid:true,peak_dbm_estimate:-50,channel_power_dbm_estimate:-49,median_psd_dbm_hz_estimate:-120};
            obs.drawAnalysis(frame);
            const calibrated=obs.get("analysis-status").textContent;
            obs.drawAnalysis({...frame,rf_estimate_valid:false});
            const fallback=obs.get("analysis-status").textContent;
            return {fine,saved,steps,mapping:controls.mappings.F13,complete:obs.capture.complete,bytes:obs.capture.bytes,metaEnabled:!obs.get("download-meta").disabled,readout,calibrated,fallback};
        });
        assert.equal(observationUi.fine.fft_size,16384);
        assert.equal(observationUi.saved.fft_size,8192);
        assert.deepEqual(observationUi.steps,[1]);
        assert.equal(observationUi.mapping,"tune_up");
        assert.equal(observationUi.complete,true);
        assert.equal(observationUi.bytes,8);
        assert.equal(observationUi.metaEnabled,true);
        assert.match(observationUi.readout,/RBW 4.39 Hz/);
        assert.match(observationUi.calibrated,/Power -19.0 dBFS/);
        assert.equal(observationUi.calibrated,observationUi.readout);
        assert.equal(observationUi.fallback,observationUi.readout);
        await page.evaluate(()=>{
            window.LS={save:()=>{}};
            const panel=document.getElementById('openwebrx-panel-receiver');
            panel.style.transform='none';
            document.getElementById('openwebrx-panel-plugins').innerHTML='<button id="test-plugin-button">Plugin</button>';
            document.getElementById('openwebrx-section-settings').insertAdjacentHTML('beforebegin','<div id="test-plugin-section" class="openwebrx-section-divider" onclick="UI.toggleSection(this)">▾ Plugin</div><div class="openwebrx-section"><button id="test-plugin-control">Control</button></div>');
            window.UI.initReceiverPanelLayout();
        });
        for (const viewport of [{width:1280,height:720},{width:900,height:430},{width:390,height:700}]) {
            await page.setViewportSize(viewport);
            await page.evaluate(()=>{
                document.querySelectorAll('#openwebrx-receiver-scroll > .openwebrx-section-divider').forEach(el=>window.UI.toggleSection(el,true));
                document.querySelector('#openwebrx-gain-controls details').open=true;
            });
            await page.waitForFunction(()=>{
                const p=document.getElementById('openwebrx-panel-receiver');
                return p.style.getPropertyValue('--receiver-available-height')===document.getElementById('webrx-canvas-background').clientHeight+'px';
            });
            const layout=await page.evaluate(()=>{
                const p=document.getElementById('openwebrx-panel-receiver').getBoundingClientRect();
                const w=document.getElementById('webrx-canvas-background').getBoundingClientRect();
                const scroll=document.getElementById('openwebrx-receiver-scroll');
                const plugin=document.getElementById('test-plugin-button').getBoundingClientRect();
                return {top:p.top,bottom:p.bottom,waterfallTop:w.top,waterfallBottom:w.bottom,
                        scrollable:scroll.scrollHeight>scroll.clientHeight,pluginOutside:plugin.right<=p.left+1};
            });
            assert.ok(layout.top>=layout.waterfallTop-1 && layout.bottom<=layout.waterfallBottom+1,JSON.stringify(layout));
            assert.equal(layout.scrollable,true);
            assert.equal(layout.pluginOutside,true);
            const scroll=page.locator('#openwebrx-receiver-scroll');
            await scroll.evaluate(el=>{el.scrollTop=0;});
            const box=await scroll.boundingBox();
            await page.mouse.move(box.x+box.width-3,box.y+box.height/2);
            await page.mouse.wheel(0,400);
            await page.waitForFunction(()=>document.getElementById('openwebrx-receiver-scroll').scrollTop>0);
            await page.locator('#test-plugin-control').scrollIntoViewIfNeeded();
            await page.locator('#test-plugin-control').click();
            await page.locator('#openwebrx-section-display').scrollIntoViewIfNeeded();
            await page.locator('#openwebrx-section-display').click();
            assert.equal(await page.locator('#openwebrx-section-display + .openwebrx-section').evaluate(el=>el.classList.contains('closed')),true);
            await page.getByRole('button',{name:'Collapse all'}).click();
            assert.equal(await page.locator('#openwebrx-receiver-scroll > .openwebrx-section:not(.closed)').count(),0);
            assert.equal(await page.locator('#openwebrx-receiver-scroll').evaluate(el=>el.scrollTop),0);
        }
        // Frequency/spectrum strip height changes without a viewport resize.
        await page.evaluate(()=>{document.getElementById('openwebrx-frequency-container').style.height='155px';});
        await page.waitForFunction(()=>document.getElementById('openwebrx-panel-receiver').style.getPropertyValue('--receiver-available-height')===document.getElementById('webrx-canvas-background').clientHeight+'px');
        assert.ok(await page.locator('#openwebrx-panel-receiver').evaluate(p=>p.getBoundingClientRect().top>=document.getElementById('webrx-canvas-background').getBoundingClientRect().top-1));
        console.log('Receiver scroll bounds, responsive resize, collapse-all and external plugin placement passed');
        // Exercise the real menu and Demodulator DSP wire messages.
        await page.setContent('<div id="receiver"><div class="openwebrx-modes"></div><input class="openwebrx-squelch-slider"><div class="openwebrx-squelch-auto"></div></div><div id="openwebrx-panel-digimodes"></div><div id="openwebrx-panel-metadata-drm" class="openwebrx-meta-panel"></div><div id="openwebrx-panel-metadata-dab" class="openwebrx-meta-panel"></div><div id="openwebrx-panel-metadata-hdr" class="openwebrx-meta-panel"></div>');
        for(const file of ['Modes.js','Demodulator.js','DemodulatorPanel.js']) {
            await page.addScriptTag({content:fs.readFileSync('htdocs/lib/'+file,'utf8')});
        }
        const broadcast = await page.evaluate(()=>{
            const messages=[], panels={};
            window.ws={send:s=>messages.push(JSON.parse(s))};
            window.audioEngine={getOutputRate:()=>12000};
            window.get_visible_freq_range=()=>({});
            window.mkenvelopes=()=>{};
            window.toggle_panel=(id,on)=>{panels[id]=!!on;};
            $.fn.metaPanel=function(){return {each:()=>{}};};
            UI.loadBandpass=()=>null;
            const primary=(modulation, name, bandpass, ifRate)=>new Mode({modulation,name,type:'analog',bandpass,ifRate,squelch:!['dtmb','drm','dab','hdr'].includes(modulation)});
            Modes.modes=[
                primary('nfm','FM',{low_cut:-4000,high_cut:4000}),
                primary('usb','USB',{low_cut:150,high_cut:2750}),
                primary('dtmb','DTMB',null),
                primary('drm','DRM',{low_cut:-5000,high_cut:5000}),
                new Mode({modulation:'ft8',name:'FT8',type:'digimode',underlying:['usb'],secondaryFft:true,squelch:true})
            ];
            const panel=Object.create(DemodulatorPanel.prototype);
            Object.assign(panel,{el:$('#receiver'),demodulator:null,mode:null,lastNonBroadcastMode:'nfm',center_freq:10000000,tuneableFrequencyDisplay:{setFrequency:()=>{}},collectParams:()=>({offset_frequency:100,squelch_level:-150})});
            panel.render();
            const missing=[...document.querySelectorAll('optgroup[label="Digital broadcast"] option')].map(e=>[e.value,e.disabled]);
            Modes.modes.push(primary('dab','DAB',null,2048000),primary('hdr','HDR',{low_cut:-200000,high_cut:200000}));
            panel.render();
            const grouped=[...document.querySelectorAll('optgroup[label="Digital broadcast"] option')].map(e=>[e.value,e.disabled]);
            const primaryButtons=[...document.querySelectorAll('.openwebrx-modes-grid [data-modulation]')].map(e=>e.dataset.modulation);
            const states=[];
            for(const mode of ['usb','drm','dab','hdr','ft8']) {
                panel.setMode(mode);
                const demod=panel.getDemodulator();
                const params=messages.filter(m=>m.type==='dspcontrol'&&m.params&&m.params.mod).at(-1).params;
                states.push({mode,mod:params.mod,secondary:params.secondary_mod,low:params.low_cut,high:params.high_cut,ifRate:demod.ifRate||null,menu:$('.openwebrx-secondary-demod-listbox').val(),dig:$('.openwebrx-button-dig').hasClass('highlighted'),meta:panels['openwebrx-panel-metadata-'+mode]||false,secondaryFft:panels['openwebrx-panel-digimodes']});
            }
            panel.setMode('usb');
            panel.setMode('drm');
            panel.disableDigiMode();
            return {missing,grouped,primaryButtons,states,restored:panel.getDemodulator().get_modulation()};
        });
        assert.deepEqual(broadcast.missing,[['dtmb',false],['drm',false],['dab',true],['hdr',true]]);
        assert.deepEqual(broadcast.grouped,[['dtmb',false],['drm',false],['dab',false],['hdr',false]]);
        assert.deepEqual(broadcast.primaryButtons,['nfm','usb']);
        for(const mode of ['drm','dab','hdr']) {
            const state=broadcast.states.find(s=>s.mode===mode);
            assert.equal(state.mod,mode);
            assert.equal(state.secondary,false);
            assert.equal(state.menu,mode);
            assert.equal(state.dig,true);
            assert.equal(state.meta,true);
            assert.equal(state.secondaryFft,false);
        }
        const drm=broadcast.states.find(s=>s.mode==='drm');
        assert.equal(drm.low,-5000);
        assert.equal(drm.high,5000);
        const dab=broadcast.states.find(s=>s.mode==='dab');
        assert.equal(dab.ifRate,2048000);
        assert.equal(dab.low,null);
        const hdr=broadcast.states.find(s=>s.mode==='hdr');
        assert.equal(hdr.low,-200000);
        assert.equal(hdr.high,200000);
        const ft8=broadcast.states.find(s=>s.mode==='ft8');
        assert.equal(ft8.mod,'usb');
        assert.equal(ft8.secondary,'ft8');
        assert.equal(ft8.secondaryFft,true);
        assert.equal(broadcast.restored,'usb');
        console.log('DIG broadcast grouping, real primary/secondary DSP messages, metadata and mode restore passed');


    } finally {
        if(browser) await browser.close();
        server.close();
    }
})().catch(error=>{console.error(error);process.exitCode=1;});
