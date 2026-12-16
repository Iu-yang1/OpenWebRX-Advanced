/* global UI, Shortcuts, tuneBySteps, Observation */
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
    config: {enabled:false,remote:false,channel:false,mappings:{},hid:false,serial:false,baud:115200},
    transport: null,
    hidConnecting:false,
    serialConnecting:false,
    serialReconnect:false,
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
    dispatchInput(key,repeat=false) {
        if (!this.config.enabled || !Object.hasOwn(this.mappings,key)) return false;
        const action=this.mappings[key];
        if (!Object.hasOwn(this.actions,action)) return false;
        if (!repeat || this.actions[action].repeat) this.invoke(action);
        return true;
    },
    remoteStatus(message) {
        document.getElementById("receiver-control-remote-status").textContent=message;
    },
    configure(config, transport) {
        const old=this.config;
        this.config=config;
        this.transport=transport;
        this.mappings=Object.fromEntries(Object.entries(config.mappings||{}).filter(([,action])=>Object.hasOwn(this.actions,action)));
        this.render();
        if (config.enabled && config.channel && !old.channel) transport({type:"station_control_register"});
        if (!config.channel) this.remoteStatus("Remote control disabled");
        if (config.enabled && config.hid) this.connectHid(true);
        else this.disconnectHid();
        if (config.enabled && config.serial) {
            if (this.serialPort && old.baud!==config.baud) { this.serialReconnect=true; this.disconnectSerial(); }
            else this.connectSerial(true);
        } else this.disconnectSerial();
    },
    receiveRemote(value) {
        if (!this.config.channel || !this.transport) return;
        if (value.type==="registered") this.remoteStatus("Station control connected");
        else if (value.type==="invoke") {
            let invoked=false,error=null;
            try { invoked=this.invoke(value.action); if(!invoked) error="Unknown action"; }
            catch(e) { error=e.message; }
            this.transport({type:"station_control_result",command:value.command,invoked,error});
        } else if (value.type==="error") this.remoteStatus(value.error);
    },
    disconnectRemote() {
        this.config={...this.config,enabled:false,remote:false,channel:false};
        this.transport=null;
        this.serialReconnect=false;
        this.disconnectHid();
        this.disconnectSerial();
        this.render();
        this.remoteStatus("Remote control disconnected");
    },
    deviceStatus(message) {
        document.getElementById("receiver-control-device-status").textContent=message;
    },
    hidKey(device,reportId,data) {
        const hex=Array.from(new Uint8Array(data.buffer,data.byteOffset,data.byteLength),
            value=>value.toString(16).padStart(2,"0")).join("");
        return "hid:"+device.vendorId+":"+device.productId+":"+reportId+":"+hex;
    },
    async connectHid(automatic=false) {
        if (!this.config.enabled || !this.config.hid || this.hidConnecting) return;
        if (!navigator.hid) { this.deviceStatus("WebHID unavailable; use HTTPS and a supported browser."); return; }
        this.hidConnecting=true;
        try {
            const filters=[];
            for (const key of Object.keys(this.mappings)) {
                const match=/^hid:([0-9]+):([0-9]+):/.exec(key);
                if (match && !filters.some(f=>f.vendorId===Number(match[1]) && f.productId===Number(match[2]))) filters.push({vendorId:Number(match[1]),productId:Number(match[2])});
            }
            if (!filters.length) return;
            const devices=automatic?await navigator.hid.getDevices():await navigator.hid.requestDevice({filters});
            if (!this.config.enabled || !this.config.hid) return;
            for (const device of devices) {
                if (this.hidDevices.has(device) || !filters.some(f=>f.vendorId===device.vendorId && f.productId===device.productId)) continue;
                if (!device.opened) await device.open();
                if (!this.config.enabled || !this.config.hid) {
                    await device.close();
                    continue;
                }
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
        finally { this.hidConnecting=false; }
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
    async connectSerial(automatic=false) {
        if (!this.config.enabled || !this.config.serial || this.serialPort || this.serialConnecting) return;
        if (!navigator.serial) { this.deviceStatus("Web Serial unavailable; use HTTPS and a supported browser."); return; }
        this.serialConnecting=true;
        try {
            const ports=automatic?await navigator.serial.getPorts():[await navigator.serial.requestPort()];
            if (ports.length!==1) { this.deviceStatus("Authorize one serial port for automatic connection"); return; }
            if (!this.config.enabled || !this.config.serial) return;
            const port=ports[0];
            const baudRate=this.config.baud;
            await port.open({baudRate});
            if (!this.config.enabled || !this.config.serial || this.config.baud!==baudRate) {
                await port.close();
                this.serialReconnect=this.config.enabled && this.config.serial;
                return;
            }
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
        finally {
            this.serialConnecting=false;
            if (this.serialReconnect) {
                this.serialReconnect=false;
                this.connectSerial(true);
            }
        }
    },
    async disconnectSerial() {
        try { if (this.serialReader) await this.serialReader.cancel(); }
        catch (error) { this.deviceStatus(error.message); }
    },
    init() {
        this.render();
        if (navigator.hid) navigator.hid.addEventListener("connect",()=>this.connectHid(true));
        if (navigator.serial) navigator.serial.addEventListener("connect",()=>this.connectSerial(true));
    },
    render() {
        const panel=document.getElementById("receiver-control-status");
        if (!panel) return;
        panel.textContent=this.config.enabled?Object.keys(this.mappings).length+" server-configured mappings":"Station controls disabled";
        document.getElementById("receiver-control-hid-grant").hidden=!(this.config.enabled && this.config.hid);
        document.getElementById("receiver-control-serial-grant").hidden=!(this.config.enabled && this.config.serial);
    }
};
