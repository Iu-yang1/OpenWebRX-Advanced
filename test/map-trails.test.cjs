const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");

for (const engine of ["Leaflet","GoogleMaps"]) {
    test(engine + " live trail, reconnect, dateline and visibility", () => {
        let path, visible;
        const line = {
            setLatLngs(p) { path = p; }, setPath(p) { path = p; },
            addTo(m) { visible = m; }, remove() { visible = null; },
            setMap(m) { visible = m; }
        };
        const context = vm.createContext({
            LS: {has:()=>false},
            Locator: function(){}, Call: function(){},
            L: {polyline:()=>line,marker:()=>({addTo(){},remove(){}})},
            google:{maps:{Marker:function(){}, OverlayView:class {setMap(){}},
                Polyline:function(){return line;}, LatLng:function(a,b){return [a,b];}}},
            $:{each(data,fn){for(const id in data) fn.call(data[id],id,data[id]);},extend(target,...sources) {
                for (const source of sources) for (const key in source) target[key]=source[key];
            }}
        });
        context.window=context;
        for (const file of ["MapMarkers",engine])
            vm.runInContext(fs.readFileSync("htdocs/lib/"+file+".js","utf8"),context);
        const marker = new context[engine[0]+"AprsMarker"]();
        marker.mode="AIS";
        const fix = (t,lon,start=1) => ({mode:"AIS",lastseen:t,trailStart:start,location:{lat:1,lon}});
        marker.updateTrail(fix(1,179));
        assert.equal(path,undefined);
        marker.updateTrail(fix(2,-179));
        marker.setMap("map");
        assert.equal(visible,"map");
        assert.equal(path[0][1],-181);
        marker.updateTrail(fix(3,-179));
        assert.equal(path.length,2);
        marker.setMap(null);
        assert.equal(visible,null);
        marker.updateTrail({...fix(4,10),trail:[[1,1,8],[3,1,9],[4,1,10]]});
        marker.setMap("map");
        assert.equal(path.length,3);
        const manager = new context.MarkerManager();
        marker.ttl = Date.now()-1;
        manager.add("expired",marker);
        manager.ageAll();
        assert.equal(manager.find("expired"),null);
        assert.equal(visible,null);
        marker.setMap("map");
        marker.updateTrail(fix(5,11,5));
        assert.equal(visible,null);
    });
}
