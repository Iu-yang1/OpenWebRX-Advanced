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
            throw new Error(detail.error || "Observation request failed");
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
                limit:request.max_bytes,reason:"disconnected",analysisOnly,gainAnnotations:[],pendingGain:null,gainEpoch:null};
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
                    capture.gainAnnotations=[];
                    capture.gainEpoch=null;
                    capture.pendingGain=null;
                    capture.timestamp=message.host_datetime;
                    capture.id=message.id;
                    this.status((capture.analysisOnly?"Analyzing ":"Recording ")+capture.descriptor.kind.toUpperCase());
                } else if (message.type==="gain_metadata" && !capture.analysisOnly) {
                    if (!capture.descriptor || capture.descriptor.kind!=="iq" || capture.pendingGain) throw new Error("Unexpected gain metadata");
                    capture.pendingGain=message;
                } else if (message.type==="ended") {
                    capture.reason=message.reason;
                    capture.complete=message.state==="finished" && !capture.pendingGain && (capture.analysisOnly || message.samples===capture.samples);
                    if (capture.analysisOnly) capture.samples=message.samples;
                    socket.close();
                } else if (message.type==="spectrum" && capture.analysisOnly) this.drawAnalysis(message);
                else if (message.type==="error") throw new Error(message.error);
                return;
            }
            if (!capture.descriptor) throw new Error("Missing descriptor");
            const frame=this.decodeFrame(data,capture.descriptor,capture.sequence,capture.samples);
            if (capture.bytes+frame.payload.byteLength>capture.limit) throw new Error("Local memory limit exceeded");
            this.acceptGainMetadata(capture,frame.count);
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
    acceptGainMetadata(capture,count) {
        const m=capture.pendingGain;
        if (!m) {
            if (capture.gainEpoch!==null) throw new Error("Missing gain metadata event");
            return;
        }
        if (m.sample_start!==capture.samples || m.sample_count!==count ||
            !Number.isSafeInteger(m.epoch) || m.epoch<0 || !Array.isArray(m.spans) ||
            (capture.gainEpoch!==null && m.epoch!==capture.gainEpoch) ||
            (capture.gainEpoch===null && capture.samples!==0))
            throw new Error("Invalid gain metadata interval or epoch");
        let cursor=capture.samples;
        for (const span of m.spans) {
            if (span.sample_start!==cursor || !Number.isSafeInteger(span.sample_count) || span.sample_count<=0 ||
                !Number.isFinite(span.gain_db) || typeof span.settled!=="boolean")
                throw new Error("Invalid gain span");
            cursor+=span.sample_count;
        }
        if (m.spans.length && cursor!==capture.samples+count) throw new Error("Incomplete gain coverage");
        const intervals=m.spans.length?m.spans:[{sample_start:m.sample_start,sample_count:count,settled:false}];
        for (const span of intervals) {
            const annotation={"core:sample_start":span.sample_start,"core:sample_count":span.sample_count,
                "owrx:gain_epoch":m.epoch,"owrx:gain_settled":span.settled};
            if (Number.isFinite(span.gain_db)) annotation["owrx:gain_db"]=span.gain_db;
            const last=capture.gainAnnotations.at(-1);
            if (last && last["core:sample_start"]+last["core:sample_count"]===span.sample_start &&
                last["owrx:gain_epoch"]===m.epoch && last["owrx:gain_settled"]===span.settled &&
                last["owrx:gain_db"]===annotation["owrx:gain_db"])
                last["core:sample_count"]+=span.sample_count;
            else capture.gainAnnotations.push(annotation);
        }
        capture.gainEpoch=m.epoch;
        capture.pendingGain=null;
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
        const absolute=frame.rf_estimate_valid===true && Number.isFinite(frame.peak_dbm_estimate) && Number.isFinite(frame.channel_power_dbm_estimate) && Number.isFinite(frame.median_psd_dbm_hz_estimate) && Number.isFinite(frame.rf_reference?.uncertainty_db);
        const unit=absolute?"dBm":"dBFS";
        const peak=absolute?frame.peak_dbm_estimate:frame.peak_dbfs;
        const power=absolute?frame.channel_power_dbm_estimate:frame.channel_power_dbfs;
        const psd=absolute?frame.median_psd_dbm_hz_estimate:frame.median_psd_dbfs_hz;
        this.get("analysis-status").textContent="Peak "+(absolute && Number.isFinite(frame.peak_rf_hz)?frame.peak_rf_hz:frame.peak_hz).toFixed(1)+" Hz · "+peak.toFixed(1)+" "+unit+" | RBW "+frame.rbw_enbw_hz.toFixed(2)+" Hz | VBW "+frame.vbw_hz+" Hz | Power "+power.toFixed(1)+" "+unit+" | Median PSD "+psd.toFixed(1)+" "+unit+"/Hz | OBW99 "+obw+(absolute?" | RF estimate ±"+frame.rf_reference.uncertainty_db.toFixed(1)+" dB (u)":frame.rf_estimate_reason?" | RF estimate unavailable: "+frame.rf_estimate_reason:"");
        const data=absolute && frame.psd_dbm_hz_estimate?.length ? frame.psd_dbm_hz_estimate : frame.psd_dbfs_hz;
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
                captures:[{"core:sample_start":0,"core:frequency":d.frequency,"core:datetime":c.timestamp}],annotations:c.gainAnnotations||[]};
            if (d.rf_reference) metadata.global["owrx:rf_reference"]=d.rf_reference;
            if (d.rf_reference||metadata.annotations.length) metadata.global["core:extensions"]=[{name:"owrx",version:"1.0.0",optional:true}];
            this.download(new Blob([JSON.stringify(metadata,null,2)],{type:"application/json"}),name+".sigmf-meta");
        } else if (d.kind==="af") {
            this.download(new Blob([this.wavHeader(d.sample_rate,c.bytes,d.channels||1),...c.chunks],{type:"audio/wav"}),name+".wav");
        } else {
            this.download(new Blob(c.chunks,{type:"application/octet-stream"}),name+".sigmf-data");
        }
    }
};
