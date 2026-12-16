/* global UI, LS, Shortcuts, tuneBySteps, Observation */
const ReceiverControls = {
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
        observation:{label:"Start / stop local observation",run:()=>Observation.socket?Observation.stopLocal():Observation.startLocal()},
        eq_next:{label:"Next EQ preset",run:()=>ReceiverControls.nextPreset("eq")},
        nr_next:{label:"Next advanced NR preset",run:()=>ReceiverControls.nextPreset("nr")}
    },
    mappings: {},
    learning: false,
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
        if (this.learning) {
            this.learning=false;
            if (event.code!=="Escape") {
                const action=document.getElementById("receiver-control-action").value;
                if (Object.hasOwn(this.actions,action)) {
                    this.mappings[key]=action;
                    this.save();
                }
            }
            this.render();
            event.preventDefault();
            return true;
        }
        const action=this.mappings[key];
        if (!Object.hasOwn(this.actions,action)) return false;
        event.preventDefault();
        if (!event.repeat || this.actions[action].repeat) this.invoke(action);
        return true;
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
        document.getElementById("receiver-control-status").textContent=Object.keys(this.mappings).length+" mappings · keyboard/HID";
    }
};
