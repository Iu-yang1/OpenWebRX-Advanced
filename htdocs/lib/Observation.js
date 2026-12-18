/* global UI, currentprofile, LS */
var Observation = {
    socket: null,
    capture: null,
    listening: false,
    tapId: null,
    browserToken: null,
    get(id) { return document.getElementById("obs-" + id); },
    status(message) { this.get("status").textContent = message; },
    url(path) { return new URL(path, window.location.href); },
    token() { return this.browserToken || ""; },
    configureAccess(ticket) {
        this.browserToken=ticket || null;
        DtmbPlayer.updateHint();
        if (DtmbPlayer.active && !this.browserToken) DtmbPlayer.stop();
        if (DtmbPlayer.waiting && this.browserToken) DtmbPlayer.enter();
        for (const button of document.querySelectorAll("[data-observation-server]")) button.disabled=!this.browserToken;
    },
    request() {
        const demod = UI.getDemodulator();
        const cuts = (demod && demod.getBandpass()) || {low_cut:-75000,high_cut:75000};
        const kind = this.get("kind").value;
        const mode = demod ? demod.get_modulation() : "usb";
        return {source_id:currentprofile.sdr_id,kind,frequency:Math.round(UI.getFrequency()),
            sample_rate:Number(this.get("rate").value),mode,
            low_cut:Math.round(cuts.low_cut),high_cut:Math.round(cuts.high_cut),
            duration:Number(this.get("duration").value),max_bytes:Number(this.get("limit").value)*1048576,
            container:kind==="af"?"wav":"sigmf",
            dsp:{if_enhancement:UI.dspFunctionGroup("if"),audio_enhancement:UI.dspFunctionGroup("audio"),
                interference:UI.dspFunctionGroup("interference"),sam_tracking:UI.dspFunctionGroup("sam"),receive_afc:UI.dspFunctionGroup("afc"),
                native_agc:UI.dspFunctionGroup("agc"),agc_profile:LS.has("agc_profile")?LS.loadStr("agc_profile"):"",
                ...UI.dspFunctionGroup("nr")}};
    },
    async api(path="", options={}) {
        const response = await fetch(this.url("api/v1/observation"+path), {
            ...options,headers:{"Authorization":"Bearer "+this.token(),"Content-Type":"application/json"}
        });
        if (!response.ok) {
            const detail = await response.json();
            const error = new Error(detail.error || "Observation request failed");
            error.status = response.status;
            throw error;
        }
        return response;
    },
    fillSelect(id, values) {
        const element = this.get(id);
        const previous = element.value;
        element.replaceChildren();
        for (const [value,label] of values) {
            const option = document.createElement("option");
            option.value = value;
            option.textContent = label;
            element.append(option);
        }
        if (values.some(([value])=>value===previous)) element.value=previous;
    },
    async refresh() {
        try {
            const info = await (await this.api()).json();
            this.fillSelect("jobs",info.jobs.map(j=>[j.id,j.id.slice(0,8)+" · "+j.state+" · "+j.samples+" samples"]));
            this.fillSelect("files",info.recordings.map(f=>[f.name,f.name+" · "+(f.bytes/1048576).toFixed(2)+" MiB"]));
            this.status("Server: "+info.jobs.filter(j=>j.state==="starting"||j.state==="running").length+" active tasks");
        } catch (error) { this.status(error.message); }
    },
    async startBackground() {
        try {
            const result = await (await this.api("",{method:"POST",body:JSON.stringify(this.request())})).json();
            await this.refresh();
            this.get("jobs").value=result.id;
            this.status("Background task "+result.id.slice(0,8)+" created");
        } catch (error) { this.status(error.message); }
    },
    async stopBackground() {
        const id = this.get("jobs").value;
        if (!id) return;
        try {
            await this.api("/jobs/"+id,{method:"DELETE"});
            await this.refresh();
        } catch (error) { this.status(error.message); }
    },
    async downloadServer() {
        const filename = this.get("files").value;
        if (!filename) return;
        try {
            const response = await this.api("/files/"+filename);
            this.download(await response.blob(),filename);
        } catch (error) { this.status(error.message); }
    },
    decodeFrame(buffer,descriptor,sequence,sampleStart) {
        if (buffer.byteLength<24) throw new Error("Truncated signal frame");
        const view = new DataView(buffer);
        if (view.getUint32(0)!==0x4f575331) throw new Error("Unknown signal protocol");
        const seq = view.getBigUint64(4), start = view.getBigUint64(12), count = view.getUint32(20);
        const bytes = descriptor.datatype==="cf32_le"?8:descriptor.datatype==="ri16_le"?2*(descriptor.channels||1):0;
        if (!bytes || !count || seq!==BigInt(sequence) || start!==BigInt(sampleStart) || buffer.byteLength!==24+count*bytes)
            throw new Error("Invalid or discontinuous signal frame");
        return {count,payload:buffer.slice(24)};
    },
    startLocal(analysisOnly=false, currentTap=false) {
        if (this.socket || this.listening) return;
        try {
            const request = this.request();
            if (currentTap) {
                if (!this.tapId || request.kind==="iq") throw new Error("Select IF/AF on an active receiver");
                request.receiver_tap=this.tapId;
                // Server tap owns the actual rate, mode and format; the request only selects the stage.
                request.sample_rate=48000;request.low_cut=-3000;request.high_cut=3000;
                if (request.kind==="af") request.mode="usb";
            }
            if (analysisOnly) {
                if (request.kind==="af") throw new Error("Select IF or IQ for the normalized analyzer");
                request.analysis=this.analysisParameters();
                request.stream_samples=false;
            }
            const url = this.url("ws/observation/");
            url.protocol = url.protocol==="https:"?"wss:":"ws:";
            const socket = new WebSocket(url);
            this.socket=socket;
            this.capture={chunks:[],bytes:0,samples:0,sequence:0,descriptor:null,complete:false,
                limit:request.max_bytes,reason:"disconnected",analysisOnly};
            this.get("download-data").disabled=true;
            this.get("download-meta").disabled=true;
            socket.binaryType="arraybuffer";
            socket.onopen=()=>socket.send(JSON.stringify({type:"start",token:this.token(),request}));
            socket.onmessage=event=>this.receive(event.data,socket);
            socket.onerror=()=>this.status("Observation connection failed");
            socket.onclose=()=>{
                if (this.socket===socket) this.socket=null;
                this.finishLocal();
            };
            this.status("Opening local capture…");
        } catch (error) { this.status(error.message); }
    },
    receive(data,socket) {
        if (socket!==this.socket) return;
        const capture=this.capture;
        try {
            if (typeof data==="string") {
                const message=JSON.parse(data);
                if (message.type==="started") {
                    if (message.descriptor.protocol!==1) throw new Error("Unsupported signal version");
                    capture.descriptor=message.descriptor;
                    capture.timestamp=message.host_datetime;
                    capture.id=message.id;
                    this.status((capture.analysisOnly?"Analyzing ":"Recording ")+capture.descriptor.kind.toUpperCase());
                } else if (message.type==="ended") {
                    capture.reason=message.reason;
                    capture.complete=message.state==="finished" && (capture.analysisOnly || message.samples===capture.samples);
                    if (capture.analysisOnly) capture.samples=message.samples;
                    socket.close();
                } else if (message.type==="spectrum" && capture.analysisOnly) this.drawAnalysis(message);
                else if (message.type==="error") throw new Error(message.error);
                return;
            }
            if (!capture.descriptor) throw new Error("Missing descriptor");
            const frame=this.decodeFrame(data,capture.descriptor,capture.sequence,capture.samples);
            if (capture.bytes+frame.payload.byteLength>capture.limit) throw new Error("Local memory limit exceeded");
            capture.chunks.push(frame.payload);
            capture.bytes+=frame.payload.byteLength;
            capture.samples+=frame.count;
            capture.sequence++;
            this.status("Recording "+(capture.bytes/1048576).toFixed(2)+" MiB");
        } catch (error) {
            capture.reason=error.message;
            socket.close();
        }
    },
    stopLocal() {
        if (this.listening) { this.stopListening("stopped"); return; }
        if (!this.socket) return;
        if (this.socket.readyState===WebSocket.OPEN) this.socket.send(JSON.stringify({type:"stop"}));
        else this.socket.close();
    },
    startListening() {
        if (this.socket || this.listening) return;
        const limit=Number(this.get("limit").value)*1048576;
        const duration=Number(this.get("duration").value);
        if (!Number.isSafeInteger(limit)||limit<4||limit>0xffffffff-36||!Number.isFinite(duration)||duration<0) {
            this.status("Invalid WAV recording limit or duration"); return;
        }
        this.capture={chunks:[],bytes:0,samples:0,descriptor:null,limit,duration,
            id:"listening-"+Date.now(),complete:false,reason:"waiting for audio"};
        this.listening=true;
        this.get("download-data").disabled=true;
        this.get("download-meta").disabled=true;
        this.status("Waiting for current receiver PCM…");
    },
    receiveListening(buffer,rate) {
        if (!this.listening || !buffer.length || !buffer[0].length) return;
        const c=this.capture, channels=buffer.length;
        if (!Number.isInteger(rate)||rate<=0||![1,2].includes(channels)||buffer.some(ch=>ch.length!==buffer[0].length)) {
            this.stopListening("invalid PCM format",false); return;
        }
        if (!c.descriptor) {
            c.descriptor={kind:"af",datatype:"ri16_le",sample_rate:rate,channels};
            c.timestamp=new Date().toISOString();
        } else if (c.descriptor.sample_rate!==rate||c.descriptor.channels!==channels) {
            this.stopListening("audio format changed"); return;
        }
        const available=Math.floor((c.limit-c.bytes)/(2*channels));
        const remaining=c.duration?Math.max(0,Math.floor(c.duration*rate)-c.samples):available;
        const count=Math.min(buffer[0].length,available,remaining);
        if (count) {
            const data=new ArrayBuffer(count*channels*2), view=new DataView(data);
            for(let i=0;i<count;i++) for(let ch=0;ch<channels;ch++)
                view.setInt16(2*(i*channels+ch),buffer[ch][i],true);
            c.chunks.push(data);c.bytes+=data.byteLength;c.samples+=count;
        }
        if (count>=available||count>=remaining) this.stopListening("capture_limit");
        else this.status("Recording current PCM · "+(c.bytes/1048576).toFixed(2)+" MiB");
    },
    stopListening(reason,complete=true) {
        if (!this.listening) return;
        this.listening=false;
        this.capture.reason=reason;
        this.capture.complete=complete;
        this.finishLocal();
    },
    finishLocal() {
        const capture=this.capture;
        if (capture?.analysisOnly) {
            this.status((capture.complete?"Analysis finished":"Analysis stopped")+" · "+capture.reason);
            return;
        }
        if (!capture || !capture.samples) {
            this.status(capture?capture.reason:"No captured data");
            return;
        }
        this.get("download-data").disabled=false;
        this.get("download-meta").disabled=capture.descriptor.kind==="af";
        this.status((capture.complete?"Finished":"Partial capture")+" · "+capture.samples+" samples · "+capture.reason);
    },
    analysisPresets:{
        fast:{fft_size:1024,window:"hann",fps:10,vbw_hz:0},
        balanced:{fft_size:4096,window:"hann",fps:5,vbw_hz:0.5},
        fine:{fft_size:16384,window:"blackman",fps:2,vbw_hz:0.2},
        amplitude:{fft_size:4096,window:"flattop",fps:3,vbw_hz:0}
    },
    initAnalysis() {
        const select=this.get("analysis-preset");
        if (!select) return;
        let user=null;
        if (LS.has("observation_analysis_user")) {
            try { user=JSON.parse(LS.loadStr("observation_analysis_user")); }
            catch (error) { console.warn("Invalid analyzer preset",error.message); }
        }
        this.analysisUser=user;
        this.fillSelect("analysis-preset",[["fast","Fast"],["balanced","Balanced"],["fine","Fine resolution"],["amplitude","Flat-top amplitude"],...(user?[["user","My preset"]]:[])]);
        const saved=LS.has("observation_analysis_active")?LS.loadStr("observation_analysis_active"):"balanced";
        this.selectAnalysisPreset(Object.hasOwn(this.analysisPresets,saved)||saved==="user"&&user?saved:"balanced");
    },
    analysisParameters() {
        const size=Number(this.get("fft-size").value);
        const fps=Number(this.get("fps").value), vbw=Number(this.get("vbw").value);
        if (!Number.isInteger(size)||size<256||size>65536||(size&(size-1))||fps<1||fps>30||vbw<0||vbw>fps/2)
            throw new Error("Check FFT size, frame rate and VBW");
        return {fft_size:size,window:this.get("window").value,fps,vbw_hz:vbw,include_bins:true};
    },
    selectAnalysisPreset(id) {
        const value=id==="user"?this.analysisUser:this.analysisPresets[id];
        if (!value) return;
        this.get("analysis-preset").value=id;
        this.get("fft-size").value=value.fft_size;
        this.get("window").value=value.window;
        this.get("fps").value=value.fps;
        this.get("vbw").value=value.vbw_hz;
        LS.save("observation_analysis_active",id);
    },
    saveAnalysisPreset() {
        try {
            this.analysisUser=this.analysisParameters();
            LS.save("observation_analysis_user",JSON.stringify(this.analysisUser));
            LS.save("observation_analysis_active","user");
            this.initAnalysis();
        } catch (error) { this.status(error.message); }
    },
    drawAnalysis(frame) {
        const obw=frame.obw_99_hz===null?"—":frame.obw_99_hz.toFixed(1)+" Hz";
        this.get("analysis-status").textContent="Peak "+frame.peak_hz.toFixed(1)+" Hz · "+frame.peak_dbfs.toFixed(1)+" dBFS | RBW "+frame.rbw_enbw_hz.toFixed(2)+" Hz | VBW "+frame.vbw_hz+" Hz | Power "+frame.channel_power_dbfs.toFixed(1)+" dBFS | Median PSD "+frame.median_psd_dbfs_hz.toFixed(1)+" dBFS/Hz | OBW99 "+obw;
        const data=frame.psd_dbfs_hz;
        if (!data?.length) return;
        const canvas=this.get("analysis-canvas"), ctx=canvas.getContext("2d");
        let top=-Infinity;
        for (const v of data) top=Math.max(top,v);
        const bottom=top-80;
        ctx.clearRect(0,0,canvas.width,canvas.height);
        ctx.strokeStyle="#21a58f";ctx.beginPath();
        for (let x=0;x<canvas.width;x++) {
            const lo=Math.floor(x*data.length/canvas.width), hi=Math.max(lo+1,Math.floor((x+1)*data.length/canvas.width));
            let value=-Infinity;
            for(let i=lo;i<hi;i++) value=Math.max(value,data[i]);
            const y=canvas.height*(1-Math.max(0,Math.min(1,(value-bottom)/80)));
            if(x===0) ctx.moveTo(x,y);else ctx.lineTo(x,y);
        }
        ctx.stroke();
    },
    wavHeader(rate,bytes,channels=1) {
        const buffer=new ArrayBuffer(44), view=new DataView(buffer);
        const ascii=(offset,text)=>{for(let i=0;i<text.length;i++) view.setUint8(offset+i,text.charCodeAt(i));};
        ascii(0,"RIFF");view.setUint32(4,36+bytes,true);ascii(8,"WAVE");ascii(12,"fmt ");
        view.setUint32(16,16,true);view.setUint16(20,1,true);view.setUint16(22,channels,true);
        view.setUint32(24,rate,true);view.setUint32(28,rate*2*channels,true);view.setUint16(32,2*channels,true);view.setUint16(34,16,true);
        ascii(36,"data");view.setUint32(40,bytes,true);
        return buffer;
    },
    download(blob,filename) {
        const url=URL.createObjectURL(blob);
        const anchor=document.createElement("a");
        anchor.href=url;anchor.download=filename;
        document.body.append(anchor);anchor.click();anchor.remove();
        setTimeout(()=>URL.revokeObjectURL(url),1000);
    },
    downloadLocal(meta=false) {
        const c=this.capture;
        if (!c || !c.samples || this.socket || this.listening) return;
        const d=c.descriptor, name="OBS-"+c.id;
        if (meta) {
            const metadata={global:{"core:datatype":d.datatype,"core:sample_rate":d.sample_rate,"core:version":"1.2.5",
                "core:description":"Independent "+d.kind+" capture; host time, end="+c.reason},
                captures:[{"core:sample_start":0,"core:frequency":d.frequency,"core:datetime":c.timestamp}],annotations:[]};
            this.download(new Blob([JSON.stringify(metadata,null,2)],{type:"application/json"}),name+".sigmf-meta");
        } else if (d.kind==="af") {
            this.download(new Blob([this.wavHeader(d.sample_rate,c.bytes,d.channels||1),...c.chunks],{type:"audio/wav"}),name+".wav");
        } else {
            this.download(new Blob(c.chunks,{type:"application/octet-stream"}),name+".sigmf-data");
        }
    }
};

globalThis.DtmbPlayer = {
    history: [],
    enter() {
        this.active = true;
        this.loadChannels();
        Observation.get("tv-window").hidden = false;
        this.waiting = !Observation.browserToken;
        if (this.waiting) this.display("Waiting for observation access");
        else if (typeof bandwidth === "number" && bandwidth < 6e6) this.display("Select a DTMB profile");
        else this.start("mp4");
    },
    leave() {
        this.active = this.waiting = false;
        this.stop();
        Observation.get("tv-window").hidden = true;
    },
    display(message) {
        const label = Observation.get("tv-message");
        label.textContent = message;
        label.hidden = !message;
        const hz = Number(Observation.get("tv-frequency").value) || Number(globalThis.center_freq);
        Observation.get("tv-tuned").textContent = hz ? (hz / 1e6).toFixed(3) + " MHz" : "";
    },
    light(name, on, failed = false) {
        const lamp = document.querySelector('[data-tv-light="' + name + '"]');
        lamp.className = "drm-indicator " + (failed ? "drm-error" : on ? "drm-on" : "drm-off");
        lamp.title = name + (failed ? " · error" : on ? " · active" : " · waiting");
    },
    setLock(label, state = "") {
        const badge = Observation.get("tv-lock");
        badge.textContent = label;
        badge.dataset.state = state;
    },
    report(info) {
        const lock = /^Lock ([012])/.exec(info.status);
        const state = lock ? Number(lock[1]) : -1;
        const m = info.metrics || [];
        if (state === 2 && m[14]) this.setLock("TS locked", "ts");
        else if (state >= 1) this.setLock(m[3] > 0 ? "FEC retry" : "PN sync", "sync");
        else this.setLock("Searching");
        this.light("IQ", !!lock);
        this.light("PN", state >= 1);
        this.light("FEC", state === 2 && m[2] > 0, state === 1 && m[3] > 0 && !m[14]);
        this.light("TS", state === 2 && !!m[14]);
        Observation.get("tv-quality").textContent = state > 0 && m.length ?
            "C/N " + m[0].toFixed(1) + " · MER " + m[1].toFixed(1) + " dB" : "";
        if (!this.videoReady && state === 1 && m[3] > 0 && !m[14]) {
            this.display("PN sync · FEC failing · waiting for TS");
        } else if (!this.videoReady) this.display(["Searching · no signal lock", "PN sync · acquiring TS",
            this.playing ? "Decoding · buffering" : "Transport stream"][state] || "Waiting for IQ");
    },
    toggleAnalysis(button) {
        const panel = Observation.get("tv-analysis");
        panel.hidden = !panel.hidden;
        button.setAttribute("aria-expanded", String(!panel.hidden));
    },
    switchTrack() {
        if (this.playing) this.start("mp4");
    },
    restart() {
        if (this.playing) this.start("mp4");
        else this.stop();
    },
    retune() {
        this.stop();
        this.clearPrograms();
        this.updateHint();
    },
    clearPrograms() {
        const program = Observation.get("tv-program");
        program.onchange = null;
        program.replaceChildren(new Option("Auto · after lock", 0));
        Observation.get("tv-audio").replaceChildren(new Option("Default", 0));
        Observation.get("tv-service").textContent = "";
        Observation.get("tv-guide").textContent = "";
    },
    loadPlan() {
        const plan = Observation.get("tv-plan");
        plan.replaceChildren(new Option("Manual · SDR center", ""));
        const profiles = document.getElementById("openwebrx-sdr-profiles-listbox");
        const ids = new Set(Array.from(profiles?.options || [], o => o.value));
        for (const [label, low, high, width] of [
            ["China UHF", 474, 858, 8], ["China VHF", 171, 219, 8], ["Cuba UHF", 473, 695, 6]
        ]) {
            const group = document.createElement("optgroup");
            group.label = label + " · " + width + " MHz";
            for (let mhz = low; mhz <= high; mhz += width) {
                const id = "dtmb-" + mhz;
                if (!ids.has(currentprofile.sdr_id + "|" + id)) continue;
                group.append(new Option(mhz + " MHz · " + label, id));
            }
            if (group.children.length) plan.append(group);
        }
        plan.value = currentprofile.profile_id || "";
        if (plan.selectedIndex < 0) plan.selectedIndex = 0;
    },
    tunePreset(id) {
        this.retune();
        Observation.get("tv-frequency").value = 0;
        if (!id) return;
        const profiles = document.getElementById("openwebrx-sdr-profiles-listbox");
        profiles.value = currentprofile.sdr_id + "|" + id;
        if (profiles.value && id !== currentprofile.profile_id) sdr_profile_changed();
    },
    updateHint() {
        const hint = Observation.get("tv-hint");
        if (!hint) return;
        hint.textContent = !Observation.browserToken ? "Enable Observation access in General Settings" :
            typeof bandwidth === "number" && bandwidth < (Number(Observation.get("tv-width").value) || 6) * 1e6 ?
            "Select a DTMB 10 MS/s SDR profile above" : "";
    },
    loadChannels() {
        this.updateHint();
        if (typeof currentprofile === "undefined" || !currentprofile) return;
        this.loadPlan();
        this.storageKey = "dtmb.channels." + currentprofile.sdr_id;
        try {
            this.channels = JSON.parse(localStorage.getItem(this.storageKey) || "{}");
        } catch {
            this.channels = {};
        }
        Observation.fillSelect("tv-channels", [["", Object.keys(this.channels).length ? "Select saved…" : "No saved services"], ...Object.entries(this.channels)]);
    },
    recall(key) {
        if (!key) return;
        const [hz, width] = key.split("/");
        const id = "dtmb-" + Number(hz) / 1e6;
        if (id !== currentprofile.profile_id && Array.from(Observation.get("tv-plan").options).some(o => o.value === id)) {
            this.tunePreset(id);
            return;
        }
        this.retune();
        Observation.get("tv-frequency").value = hz;
        Observation.get("tv-width").value = width;
        this.scan();
    },
    saveChannel(frequency, width, programs) {
        this.loadChannels();
        const key = frequency + "/" + width;
        const names = programs.map(p => p.name || p.id).join(", ");
        this.channels[key] = frequency / 1e6 + " MHz · " + names;
        try {
            localStorage.setItem(this.storageKey, JSON.stringify(this.channels));
        } catch {
            return;
        }
        this.loadChannels();
        Observation.get("tv-channels").value = key;
    },
    drawHistory(metrics) {
        const canvas = Observation.get("tv-history");
        const label = Observation.get("tv-info");
        canvas.hidden = !metrics?.length;
        if (canvas.hidden) {
            label.textContent = "";
            this.history = [];
            return;
        }
        const [cn, mer, good, bad, dropped, corrected, pn, carriers, mapping, rate, interleave] = metrics;
        const format = [[420,595,945][pn], ["4QAM-NR","4QAM","16QAM","32QAM","64QAM"][mapping],
            [0.4,0.6,0.8][rate]];
        label.textContent = (format.every(Boolean) ? "PN" + format.join(" · ") +
            " · C=" + carriers + " · IL " + interleave + " | " : "") +
            "BCH corrected " + corrected + " · FEC dropped " + dropped;
        if (metrics.length >= 16) {
            const [, skipped, packets, sync, gpu] = metrics.slice(11);
            label.textContent += " · skipped " + skipped + " · TS " + packets +
                (sync ? " synced" : " searching") + (gpu ? " · GPU available" : " · CPU only");
        }
        if (metrics.length >= 20 && mapping >= 0) {
            const [score, echo, loss, iterations] = metrics.slice(16);
            label.textContent += " · SI " + score.toFixed(2) + " · echo " + echo.toFixed(1) +
                " µs · frame loss " + loss.toFixed(1) + "% · LDPC " + iterations.toFixed(1) + " iter";
        }
        const last = this.history[this.history.length - 1];
        if (last && (good < last[2] || bad < last[3])) this.history = [];
        this.history.push([cn, mer, good, bad]);
        if (this.history.length > 120) this.history.shift();
        const ctx = canvas.getContext("2d");
        ctx.fillStyle = "#10191e";
        ctx.fillRect(0, 0, 480, 100);
        ["C/N", "MER"].forEach((name, series) => {
            ctx.strokeStyle = ctx.fillStyle = series ? "#ffbd66" : "#67e6ca";
            ctx.fillText(name + " · dB", 6 + series * 80, 12);
            ctx.beginPath();
            this.history.forEach((sample, index) => {
                const y = Math.max(17, Math.min(98, 98 - 2 * sample[series]));
                ctx.lineTo(480 - (this.history.length - index) * 4, y);
            });
            ctx.stroke();
        });
        const first = this.history[0];
        const errors = bad - first[3];
        const total = good - first[2] + errors;
        if (total > 0 && errors >= 0)
            ctx.fillText("Failed codewords " + (100 * errors / total).toFixed(2) + "%", 200, 12);
    },
    plot(data, width) {
        const canvas = Observation.get("tv-plot");
        canvas.hidden = !data;
        if (!data) return;
        const ctx = canvas.getContext("2d");
        const [symbols, response] = data.split("|");
        const [first, ...cells] = symbols.trim().split(" ");
        const taps = response.trim().split(" ").map(Number);
        ctx.fillStyle = "#10191e";
        ctx.fillRect(0, 0, 480, 180);
        ctx.fillStyle = "#38505e";
        ctx.fillRect(80, 0, 1, 160);
        ctx.fillRect(0, 80, 160, 1);
        ctx.fillStyle = "#67e6ca";
        for (const cell of cells) {
            const [i, q] = cell.split(",").map(Number);
            ctx.fillRect(80 + i * 45, 80 - q * 45, 2, 2);
        }
        if (response.trim()) {
            taps.forEach((db, i) => {
                const height = Math.max(0, 145 + db * 2);
                ctx.fillRect(175 + i * 300 / taps.length, 155 - height, 1, height);
            });
            const rate = width === "8" ? 7.56 : 5.67;
            const start = Number(first);
            ctx.fillText("CIR · " + (start / rate).toFixed(1) + " … " +
                ((start + taps.length - 1) / rate).toFixed(1) + " µs", 175, 172);
        }
        ctx.fillText("I / Q", 65, 172);
    },
    params() {
        return new URLSearchParams({
            source: currentprofile.sdr_id,
            width: Observation.get("tv-width").value,
            compute: Observation.get("tv-compute").value,
            threads: Observation.get("tv-threads").value,
            frequency: Observation.get("tv-frequency").value || "0"
        });
    },
    async record() {
        const params = this.params();
        params.set("duration", Observation.get("duration").value);
        params.set("limit", Number(Observation.get("limit").value) * 1048576);
        try {
            const response = await Observation.api("/dtmb?mode=record&" + params, {method:"POST"});
            const job = await response.json();
            await Observation.refresh();
            Observation.get("jobs").value = job.id;
            Observation.get("tv-status").textContent = "Server TS · " + job.id.slice(0, 8);
        } catch (error) {
            Observation.get("tv-status").textContent = error.message;
        }
    },
    async search() {
        this.retune();
        this.searchTask?.abort();
        const task = this.searchTask = new AbortController();
        const status = Observation.get("tv-status");
        try {
            const info = await (await Observation.api("", {signal: task.signal})).json();
            const radio = info.sources.find(item => item.id === currentprofile.sdr_id);
            if (!radio) throw new Error("SDR unavailable");
            const width = (Number(Observation.get("tv-width").value) || 8) * 1e6;
            const span = (radio.sample_rate - width) / 2;
            const center = Number(radio.center_freq);
            if (span < 0) throw new Error("Select a wider SDR profile");
            const candidates = new Set([center]);
            for (let hz = Math.ceil((center - span) / 1e6) * 1e6; hz <= center + span; hz += 1e6)
                candidates.add(hz);
            for (const hz of candidates) {
                if (task.signal.aborted) break;
                Observation.get("tv-frequency").value = hz;
                if (await this.scan(task.signal)) break;
            }
        } catch (error) {
            if (!task.signal.aborted) status.textContent = error.message;
        }
    },
    async scan(signal) {
        if (!signal) {
            this.retune();
            this.searchTask = new AbortController();
            signal = this.searchTask.signal;
        }
        const status = Observation.get("tv-status");
        const params = this.params();
        if (!this.playing) this.display("Scanning channel");
        status.textContent = "Scanning " + (Number(params.get("frequency")) || "SDR center") + "…";
        try {
            const response = await Observation.api("/dtmb?mode=scan&" + params, {signal});
            const {programs, frequency} = await response.json();
            if (signal?.aborted) return false;
            if (programs.length) this.saveChannel(frequency, params.get("width"), programs);
            const select = Observation.get("tv-program");
            select.length = 1;
            select.options[0].text = programs.length ? "Auto · first service" : "Auto · after lock";
            for (const program of programs) {
                const title = program.name || "Program " + program.id;
                const locked = program.tracks?.some(t => t.encrypted);
                select.add(new Option(title + " · " + program.codecs.join(", ") + (locked ? " · CA" : ""), program.id));
            }
            select.onchange = event => {
                const item = programs.find(p => p.id === Number(select.value)) || programs[0];
                const audio = Observation.get("tv-audio");
                audio.replaceChildren();
                if (!item?.audio.length) audio.add(new Option("Default", 0));
                const describe = () => {
                    const tracks = item?.tracks || [];
                    const v = tracks.find(t => t.kind === "video");
                    const a = tracks.filter(t => t.kind === "audio")[Number(audio.value)];
                    const label = (key, t) => t && key + "-PID " + t.pid + " " + t.codec + (t.encrypted ? " · scrambled" : "");
                    Observation.get("tv-service").textContent = item ?
                        ["SID " + item.id, label("V", v), label("A", a)].filter(Boolean).join(" · ") : "";
                };
                audio.onchange = () => { describe(); this.switchTrack(); };
                item?.audio.forEach((name, i) => audio.add(new Option(name, i)));
                describe();
                Observation.get("tv-guide").textContent = item?.events.join(" · ") || "";
                if (event) this.switchTrack();
            };
            select.onchange();
            status.textContent = programs.length + " programs";
            if (!this.playing) this.display(programs.length ? "Select a program · Watch" : "No programs found");
            return programs.length > 0;
        } catch (error) {
            if (!signal?.aborted && !this.playing) this.display("No lock · check frequency");
            if (!signal?.aborted) status.textContent = error.message.replace(/^Lock 0/, "No signal lock · check frequency and bandwidth");
            return false;
        }
    },
    stop() {
        clearTimeout(this.retry);
        this.videoReady = false;
        for (const name of ["IQ", "PN", "FEC", "TS", "Video", "Audio"]) this.light(name, false);
        Observation.get("tv-quality").textContent = "";
        Observation.get("tv-notice").textContent = "";
        this.setLock("Idle");
        this.display("Stopped");
        this.searchTask?.abort();
        if (this.abort) this.abort.abort();
        clearInterval(this.timer);
        this.plot("");
        this.drawHistory([]);
        const video = Observation.get("tv");
        this.playing = false;
        video.onplaying = video.onwaiting = video.onended = video.onerror = null;
        video.hidden = true;
        video.pause();
        video.removeAttribute("src");
        video.load();
        if (this.url) URL.revokeObjectURL(this.url);
        this.url = null;
        Observation.get("tv-status").textContent = "";
    },
    async start(mode, remux = true) {
        this.stop();
        const status = Observation.get("tv-status");
        const video = Observation.get("tv");
        const abort = this.abort = new AbortController();
        this.playing = mode === "mp4";
        this.setLock("Searching");
        const params = this.params();
        params.set("program", Observation.get("tv-program").value);
        params.set("audio", Observation.get("tv-audio").value);
        if (mode === "mp4" && remux) params.set("remux", "1");
        const request = type => Observation.api("/dtmb?" + params + "&mode=" + type, {signal: abort.signal});
        let file;
        try {
            if (mode === "ts") {
                if (!window.showSaveFilePicker) throw new Error("Use Server TS for this browser or HTTP connection");
                const handle = await window.showSaveFilePicker({suggestedName: "dtmb.ts"});
                file = await handle.createWritable();
            }
            if (abort.signal.aborted) return;
            this.display("Searching · waiting for DTMB lock");
            status.textContent = "Waiting for DTMB lock…";
            this.timer = setInterval(async () => {
                try {
                    const detailed = !Observation.get("tv-analysis").hidden;
                    params.set("details", detailed ? "1" : "0");
                    const info = await (await request("status")).json();
                    if (!abort.signal.aborted) {
                        this.report(info);
                        const detected = info.metrics?.[11];
                        status.textContent = info.status.replace(/^Lock 0/, "Searching · no lock")
                            .replace(/^Lock 1/, "Tracking").replace(/^Lock 2/, "Decoding") +
                            (detected ? " · " + detected + " MHz" : "");
                        if (detailed) this.plot(info.plot, String(detected || Number(params.get("width")) || 8));
                        this.drawHistory(info.metrics);
                    }
                } catch (error) {
                    if (!abort.signal.aborted) status.textContent = error.message;
                }
            }, 1500);
            const response = await request(mode);
            const stream = response.body.getReader();
            if (!file && Observation.get("tv-program").length === 1)
                this.scan(abort.signal);
            let buffer, media;
            if (!file) {
                const mime = response.headers.get("Content-Type") || "";
                if (remux && !MediaSource.isTypeSupported(mime)) return this.start("mp4", false);
                const radio = mime.startsWith("audio/");
                const withAudio = mime.includes("mp4a") || !mime.includes("codecs");
                Observation.get("tv-notice").textContent = response.headers.get("X-DTMB-Notice") || "";
                const reconnect = () => {
                    if (!this.active || this.abort !== abort || !this.playing) return;
                    clearTimeout(this.retry);
                    this.display("Live stream interrupted · reconnecting");
                    this.retry = setTimeout(() => this.start("mp4", remux && !video.error), 1500);
                };
                video.onplaying = () => {
                    this.videoReady = true;
                    this.light("Video", !radio);
                    this.light("Audio", withAudio);
                    this.display(radio ? "Radio · audio only" : "");
                };
                video.onended = video.onerror = () => {
                    this.light("Video", false);
                    this.light("Audio", false);
                    reconnect();
                };
                video.onwaiting = () => {
                    this.videoReady = false;
                    this.light("Video", false, !radio && !!video.error);
                    this.light("Audio", false, withAudio && !!video.error);
                    this.display("Buffering");
                };
                video.hidden = false;
                media = new MediaSource();
                const opened = new Promise(resolve => media.addEventListener("sourceopen", resolve, {once:true}));
                video.src = this.url = URL.createObjectURL(media);
                await opened;
                buffer = media.addSourceBuffer(mime.includes('codecs') ? mime : 'video/mp4; codecs="avc1.640028,mp4a.40.2"');
                // A shared encoder can already be minutes into its timeline.
                buffer.mode = "segments";
                if (!this.started) video.muted = true;
                this.started = true;
                video.play().catch(error => {
                    if (!abort.signal.aborted) status.textContent = error.message;
                });
            }
            const update = action => new Promise((resolve, reject) => {
                buffer.onupdateend = resolve;
                buffer.onerror = () => reject(new Error("Video decode failed"));
                action();
            });
            while (!abort.signal.aborted) {
                const {value, done} = await stream.read();
                if (done) {
                    if (media?.readyState === "open") media.endOfStream();
                    break;
                }
                if (file) await file.write(value);
                else {
                    if (buffer.buffered.length && video.currentTime - buffer.buffered.start(0) > 40)
                        await update(() => buffer.remove(0, video.currentTime - 15));
                    await update(() => buffer.appendBuffer(value));
                    if (video.currentTime === 0 && video.buffered.length && video.buffered.start(0) > 0)
                        video.currentTime = video.buffered.start(0);
                    // Resume at the next buffered range when a reception gap interrupts playback.
                    if (!video.paused && video.readyState < 3 && !video.seeking) {
                        for (let i = 1; i < buffer.buffered.length; i++) {
                            if (video.currentTime >= buffer.buffered.end(i - 1) - 0.05 &&
                                video.currentTime < buffer.buffered.start(i)) {
                                video.currentTime = buffer.buffered.start(i);
                                break;
                            }
                        }
                    }
                }
            }
        } catch (error) {
            if (!abort.signal.aborted) {
                status.textContent = error.message;
                if (mode === "mp4" && remux && error.message === "Video decode failed")
                    return this.start("mp4", false);
                const retry = mode === "mp4" && this.active && (error.status === 504 || error instanceof TypeError);
                if (error.status === 422 && Observation.get("tv-program").length === 1)
                    await this.scan(abort.signal);
                if (abort.signal.aborted) return;
                this.display(retry ? "Waiting for live stream · retrying" : error.message);
                if (retry) this.retry = setTimeout(() => this.start("mp4"), 3000);
            }
        } finally {
            if (this.abort === abort) clearInterval(this.timer);
            abort.abort();
            if (file) await file.close();
        }
    }
};
