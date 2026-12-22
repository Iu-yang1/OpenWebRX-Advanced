const assert = require("node:assert/strict");

module.exports = async function testAirspyGain(page) {
    const airspy=await page.evaluate(()=>{
        const UI=window.UI;
        const sent=[];
        window.ws={readyState:WebSocket.OPEN,send:value=>sent.push(JSON.parse(value))};
        UI.configureHardwareGain({runtime_gain_supported:true,runtime_gain_family:"airspy",allow_hardware_gain_changes:true});
        const gains=Object.fromEntries(["LNA","MIX","VGA"].map(name=>[name,{value:5,min:0,max:15,step:1}]));
        UI.updateHardwareReadback({supported:true,hardware:"Airspy",gain_family:"airspy",agc:true,agc_supported:true,auto_level:14,hardware_agc:false,gains});
        document.getElementById("openwebrx-airspy-gain-LNA").value=8;
        const panel=document.getElementById("openwebrx-airspy-gain-controls");
        const rspHidden=document.getElementById("openwebrx-rsp-gain-controls").hidden;
        const click = label => Array.from(panel.querySelectorAll("button")).find(b => b.textContent === label).click();
        const details=panel.querySelector("details");
        if (details.open) throw Error("Airspy advanced controls must start collapsed");
        click("Balanced");
        click("Strong signals");
        click("Weak signals");
        details.open=true;
        click("Save manual preset");
        document.getElementById("openwebrx-airspy-gain-LNA").value=4;
        click("Use mine");
        click("Clear preset");
        click("Apply manual gain");
        click("Fully automatic");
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
        {name:"rf_gain",value:{mode:"linearity",level:14},key:"test-key"},
        {name:"rf_gain",value:{mode:"linearity",level:8},key:"test-key"},
        {name:"rf_gain",value:{mode:"sensitivity",level:17},key:"test-key"},
        {name:"rf_gain",value:{LNA:8,MIX:5,VGA:5},key:"test-key"},
        {name:"rf_gain",value:{LNA:8,MIX:5,VGA:5},key:"test-key"},
        {name:"rf_gain",value:"auto",key:"test-key"},
        {name:"rf_gain",value:"hardware",key:"test-key"},
        {name:"rf_gain",value:{mode:"linearity",level:15},key:"test-key"}]);
};
