/* global UI, LS, Shortcuts, tuneBySteps, Observation */
var ReceiverControls = {
    actions: {
        tune_up:{label:"Tune up",repeat:true,run:()=>tuneBySteps(1)},
        tune_down:{label:"Tune down",repeat:true,run:()=>tuneBySteps(-1)},
        volume_up:{label:"Volume up",repeat:true,run:()=>Shortcuts.moveSlider("#openwebrx-panel-volume",1)},
        volume_down:{label:"Volume down",repeat:true,run:()=>Shortcuts.moveSlider("#openwebrx-panel-volume",-1)},
        squelch_up:{label:"Squelch up",repeat:true,run:()=>Shortcuts.moveSlider("#openwebrx-panel-receiver .openwebrx-squelch-slider",1)},
        squelch_down:{label:"Squelch down",repeat:true,run:()=>Shortcuts.moveSlider("#openwebrx-panel-receiver .openwebrx-squelch-slider",-1)},
        mute:{label:"Toggle mute",run:()=>UI.toggleMute()},
        legacy_nr:{label:"Toggle legacy NR",run:()=>UI.toggleNR()},
        spectrum:{label:"Toggle spectrum",run:()=>UI.toggleSpectrum()},
        audio_record:{label:"Toggle listening audio recording",run:()=>UI.toggleRecording()},
        observation:{label:"Start / stop local observation",run:()=>(Observation.socket||Observation.listening)?Observation.stopLocal():Observation.startLocal()},
        eq_next:{label:"Next EQ preset",run:()=>ReceiverControls.nextPreset("eq")},
        nr_next:{label:"Next advanced NR preset",run:()=>ReceiverControls.nextPreset("nr")},
        sync_next:{label:"Next synchronous detection preset",run:()=>ReceiverControls.nextPreset("sam")},
        afc_toggle:{label:"Toggle receiver AFC",run:()=>{const field=UI.enhancementField("afc","enabled");field.checked=!field.checked;UI.applyEnhancement("afc");}},
        exact_tap:{label:"Start / stop exact current receiver tap",run:()=>(Observation.socket||Observation.listening)?Observation.stopLocal():Observation.startLocal(false,true)}
    },
    mappings: {},
    learning: false,
    remoteSocket: null,
    hidDevices: new Map(),
    serialPort: null,
    serialReader: null,
    serialPending: "",
    listActions() { return Object.entries(this.actions).map(([id,a])=>({id,label:a.label,repeat:!!a.repeat})); },
    invoke(id) {
        if (!Object.hasOwn(this.actions,id)) return false;
        this.actions[id].run();
        return true;
    },
    nextPreset(id) {
        const select=UI.dspFunctionElement(id);
        if (!select) return;
        const available=Array.from(select.options).filter(option=>!option.disabled && option.value!=="current");
        if (!available.length) return;
        const index=available.findIndex(option=>option.value===select.value);
        const next=available[(index+1)%available.length];
        select.value=next.value;
        UI.selectDspFunction(id,next.value);
    },
    key(event) {
        if (!event.code || /^(Control|Shift|Alt|Meta)(Left|Right)$/.test(event.code)) return null;
        return (event.ctrlKey?"Ctrl+":"")+(event.altKey?"Alt+":"")+(event.shiftKey?"Shift+":"")+(event.metaKey?"Meta+":"")+event.code;
    },
    dispatch(event) {
        const key=this.key(event);
        if (!key) return false;
        const handled=this.dispatchInput(key,event.repeat,event.code==="Escape");
        if (handled) event.preventDefault();
        return handled;
    },
    dispatchInput(key,repeat=false,cancel=false) {
        if (this.learning) {
            this.learning=false;
            if (!cancel) {
                const action=document.getElementById("receiver-control-action").value;
                if (Object.hasOwn(this.actions,action)) {
                    this.mappings[key]=action;
                    this.save();
                }
            }
            this.render();
            return true;
        }
        const action=this.mappings[key];
        if (!Object.hasOwn(this.actions,action)) return false;
        if (!repeat || this.actions[action].repeat) this.invoke(action);
        return true;
    },
    remoteStatus(message) {
        document.getElementById("receiver-control-remote-status").textContent=message;
    },
    connectRemote() {
        if (this.remoteSocket) return;
        const token=document.getElementById("receiver-control-token").value;
        const url=new URL("ws/control/",window.location.href);
        url.protocol=url.protocol==="https:"?"wss:":"ws:";
        const socket=new WebSocket(url);
        this.remoteSocket=socket;
        socket.onopen=()=>socket.send(JSON.stringify({type:"register",token,actions:this.listActions().map(a=>a.id)}));
        socket.onmessage=event=>{
            if(this.remoteSocket!==socket) return;
            const value=JSON.parse(event.data);
            if(value.type==="registered") this.remoteStatus("Session "+value.session);
            else if(value.type==="invoke") {
                let invoked=false,error=null;
                try { invoked=this.invoke(value.action); if(!invoked) error="Unknown action"; }
                catch(e) { error=e.message; }
                socket.send(JSON.stringify({type:"result",command:value.command,invoked,error}));
            } else if(value.type==="error") this.remoteStatus(value.error);
        };
        socket.onerror=()=>this.remoteStatus("Remote control connection failed");
        socket.onclose=()=>{if(this.remoteSocket===socket){this.remoteSocket=null;this.remoteStatus("Remote control disconnected");}};
        this.remoteStatus("Connecting remote control…");
    },
    disconnectRemote() {
        if(this.remoteSocket) this.remoteSocket.close();
    },
    deviceStatus(message) {
        document.getElementById("receiver-control-device-status").textContent=message;
    },
    hidKey(device,reportId,data) {
        const hex=Array.from(new Uint8Array(data.buffer,data.byteOffset,data.byteLength),
            value=>value.toString(16).padStart(2,"0")).join("");
        return "hid:"+device.vendorId+":"+device.productId+":"+reportId+":"+hex;
    },
    async connectHid() {
        if (!navigator.hid) { this.deviceStatus("WebHID unavailable; use HTTPS and a supported browser."); return; }
        try {
            const devices=await navigator.hid.requestDevice({filters:[]});
            for (const device of devices) {
                if (this.hidDevices.has(device)) continue;
                if (!device.opened) await device.open();
                const previous=new Map();
                const listener=event=>{
                    const key=this.hidKey(device,event.reportId,event.data);
                    const repeat=previous.get(event.reportId)===key;
                    previous.set(event.reportId,key);
                    this.dispatchInput(key,repeat);
                };
                device.addEventListener("inputreport",listener);
                this.hidDevices.set(device,listener);
            }
            this.deviceStatus(this.hidDevices.size+" WebHID device(s) connected");
        } catch (error) { this.deviceStatus(error.message); }
    },
    async disconnectHid() {
        for (const [device,listener] of this.hidDevices) {
            device.removeEventListener("inputreport",listener);
            try { if (device.opened) await device.close(); }
            catch (error) { console.warn("HID close",error.message); }
        }
        this.hidDevices.clear();
        this.deviceStatus("WebHID disconnected");
    },
    serialInput(text) {
        this.serialPending+=text;
        const lines=this.serialPending.split("\n");
        this.serialPending=lines.pop();
        if (this.serialPending.length>256) this.serialPending="";
        for (const line of lines) {
            const token=line.trim();
            if (/^[A-Za-z0-9_.:+-]{1,128}$/.test(token)) this.dispatchInput("serial:"+token);
        }
    },
    async connectSerial() {
        if (!navigator.serial) { this.deviceStatus("Web Serial unavailable; use HTTPS and a supported browser."); return; }
        if (this.serialPort) return;
        try {
            const port=await navigator.serial.requestPort();
            const baudRate=Number(document.getElementById("receiver-control-baud").value);
            await port.open({baudRate});
            this.serialPort=port;
            this.serialPending="";
            this.deviceStatus("Serial connected at "+baudRate+" baud");
            const decoder=new TextDecoder();
            const reader=port.readable.getReader();
            this.serialReader=reader;
            try {
                while (true) {
                    const {value,done}=await reader.read();
                    if (done) break;
                    this.serialInput(decoder.decode(value,{stream:true}));
                }
            } finally {
                reader.releaseLock();
                this.serialReader=null;
                this.serialPending="";
                try { await port.close(); } finally { this.serialPort=null; }
            }
            this.deviceStatus("Serial disconnected");
        } catch (error) { this.deviceStatus(error.message); }
    },
    async disconnectSerial() {
        try { if (this.serialReader) await this.serialReader.cancel(); }
        catch (error) { this.deviceStatus(error.message); }
    },
    init() {
        const select=document.getElementById("receiver-control-action");
        if (!select) return;
        if (LS.has("receiver_control_mappings")) {
            try {
                const saved=JSON.parse(LS.loadStr("receiver_control_mappings"));
                this.mappings=Object.fromEntries(Object.entries(saved).filter(([,action])=>Object.hasOwn(this.actions,action)));
            } catch (error) { console.warn("Invalid receiver control mappings",error.message); }
        }
        select.replaceChildren();
        for (const [id,action] of Object.entries(this.actions)) {
            const option=document.createElement("option");
            option.value=id;option.textContent=action.label;select.append(option);
        }
        this.render();
    },
    learn() {
        this.learning=true;
        document.getElementById("receiver-control-status").textContent="Turn the encoder or press a key (Escape cancels)";
    },
    save() { LS.save("receiver_control_mappings",JSON.stringify(this.mappings)); },
    remove() {
        const key=document.getElementById("receiver-control-mapping").value;
        delete this.mappings[key];
        this.save();this.render();
    },
    render() {
        const select=document.getElementById("receiver-control-mapping");
        select.replaceChildren();
        for (const [key,action] of Object.entries(this.mappings)) {
            const option=document.createElement("option");
            option.value=key;option.textContent=key+" → "+this.actions[action].label;select.append(option);
        }
        document.getElementById("receiver-control-status").textContent=Object.keys(this.mappings).length+" mappings · keyboard / WebHID / serial";
    }
};
