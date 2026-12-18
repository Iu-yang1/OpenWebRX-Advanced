const { chromium } = require("playwright");
const fs = require("node:fs");
const assert = require("node:assert/strict");

(async () => {
    const browser = await chromium.launch({channel:"chrome", headless:true});
    try {
        for (const fixture of ["recovered.mp4", "shared.mp4", "audio.mp4", "video.mp4", "broadcast.mp4"]) {
            const page = await browser.newPage();
            const html = fs.readFileSync("htdocs/index.html", "utf8");
            const start = html.indexOf('<section id="openwebrx-panel-dtmb"');
            assert.ok(start >= 0 && start < html.indexOf('id="openwebrx-section-controls"'));
            const tv = html.indexOf('<aside class="openwebrx-panel" id="obs-tv-window"');
            assert.ok(tv >= 0);
            const panel = html.slice(tv, html.indexOf("</aside>", tv) + 8) +
                html.slice(start, html.indexOf("</section>", start) + 10);
            let signal = false;
            await page.route("http://station.test/**", async route => {
                const url = new URL(route.request().url());
                if (url.pathname === "/") return route.fulfill({contentType:"text/html; charset=utf-8", body:panel});
                if (["/openwebrx-header.css", "/openwebrx-globals.css"].includes(url.pathname))
                    return route.fulfill({contentType:"text/css", path:"htdocs/css" + url.pathname});
                if (!url.pathname.endsWith("/dtmb")) return route.abort();
                assert.equal(route.request().headers().authorization, "Bearer test-ticket");
                if (url.searchParams.get("mode") === "scan")
                    return route.fulfill({contentType:"application/json", path:"services.json"});
                if (!signal) return route.fulfill({status:504, json:{error:"No decodable video for this service"}});
                if (url.searchParams.get("mode") === "status")
                    return route.fulfill({json:{status:"Lock 2",plot:""}});
                const type = fixture === "audio.mp4" ? 'audio/mp4; codecs="mp4a.40.2"' :
                    fixture === "video.mp4" ? 'video/mp4; codecs="avc1.640028"' : "video/mp4";
                return route.fulfill({contentType:type, path:fixture});
            });
            await page.goto("http://station.test/");
            await page.addStyleTag({path:"htdocs/css/openwebrx.css"});
            for (const file of ["jquery-3.7.1.min", "Modes", "Demodulator", "DemodulatorPanel", "Observation"])
                await page.addScriptTag({path:"htdocs/lib/" + file + ".js"});
            await page.evaluate(() => {
                window.currentprofile = {sdr_id:"mock", profile_id:"dtmb-554"};
                window.center_freq = 554000000;
                $("body").append('<select id="openwebrx-sdr-profiles-listbox"><option value="mock|dtmb-554">TV</option></select>');
                Observation.configureAccess("test-ticket");
                const sent = [];
                window.ws = {send: raw => sent.push(JSON.parse(raw))};
                window.audioEngine = {getOutputRate: () => 12000};
                window.bandwidth = 10000000;
                window.UI = {loadBandpass: () => null};
                window.getLogSmeterValue = v => v;
                window.mkenvelopes = window.get_visible_freq_range = window.toggle_panel = () => {};
                $.fn.metaPanel = $.fn.frequencyDisplay = function() { return this; };
                $.fn.tuneableFrequencyDisplay = () => ({setFrequency() {}});
                Modes.modes = ["drm", "dtmb", "nfm"].map(modulation => ({modulation, type:"analog"}));
                $("body").prepend('<div class="openwebrx-modes"></div>');
                const receiver = new DemodulatorPanel($("body"));
                receiver.center_freq = 554000000;
                receiver.render();
                receiver.setMode("drm");
                const select = $(".openwebrx-secondary-demod-listbox");
                select.val("dtmb").trigger("change");
                if (select.val() !== "dtmb" || document.querySelector("section").hidden ||
                    !sent.some(m => m.params?.mod === "dtmb") || !location.hash.includes("mod=dtmb"))
                    throw new Error("DTMB selection did not persist");
                window.receiver = receiver;
                DtmbPlayer.report({status:"Lock 0 | CPU",metrics:[]});
                if (document.getElementById("obs-tv-lock").textContent !== "Searching") throw new Error("Stale lock");
                const panel = document.querySelector("section");
                for (const width of [200, 260, 320]) {
                    panel.style.width = width + "px";
                    if (panel.scrollWidth > panel.clientWidth) throw new Error("TV overflow at " + width);
                }
                panel.style.width = "";
                if (Observation.get("tv-window").hidden || !Observation.get("tv-message").textContent.includes("no signal") ||
                    document.querySelector('[data-tv-light="PN"]').classList.contains("drm-on") ||
                    Observation.get("tv-plan").value !== "dtmb-554") throw new Error("Wrong no-signal state");
            });
            await page.waitForFunction(() => Observation.get("tv-message").textContent.includes("retrying"));
            assert.ok(await page.locator("#obs-tv-window").isVisible());
            await page.locator("#obs-tv-window").screenshot({path:"no-signal.png"});
            signal = true;
            await page.evaluate(async () => {
                if (!await DtmbPlayer.scan()) throw new Error("Scan failed");
                const programs = Observation.get("tv-program"), audio = Observation.get("tv-audio");
                if (!Observation.get("tv-service").textContent.includes("V-PID")) throw new Error("Missing PID");
                if (programs.length !== 3 || audio.length !== 2 || !audio.options[1].text.includes("eng"))
                    throw new Error("Missing dual audio");
                programs.value = "202";
                programs.dispatchEvent(new Event("change"));
                if (audio.length !== 1 || !audio.options[0].text.includes("spa")) throw new Error("Wrong service");
                programs.value = "101";
                programs.dispatchEvent(new Event("change"));
                DtmbPlayer.report({status:"Lock 2 | CPU", metrics:[30,29,50,0,0,0,2,3780,4,1,1,8,0,150,1,0]});
                if (document.querySelectorAll(".dtmb-lamps .drm-on").length !== 4) throw new Error("Lamp state");

                DtmbPlayer.loadChannels();
                if (Observation.get("tv-channels").value !== "554000000/8")
                    throw new Error("Channel recall failed");
                const toggle = document.querySelector(".dtmb-toggle");
                toggle.click();
                if (Observation.get("tv-analysis").hidden) throw new Error("Signal panel did not open");
                DtmbPlayer.drawHistory([30, 29, 100, 1, 0, 5, 2, 3780, 2, 2, 2]);
                if (!Observation.get("tv-info").textContent.includes("PN945"))
                    throw new Error("Missing DTMB modulation report");
                DtmbPlayer.start("mp4");
            });
            await page.waitForFunction(radio => {
                const video = document.getElementById("obs-tv");
                const status = document.getElementById("obs-tv-status").textContent;
                if (video.error || /failed|unsupported/i.test(status))
                    throw new Error(video.error?.message || status);
                return !video.hidden && (radio || video.videoWidth > 0) && video.currentTime > 0.1;
            }, fixture === "audio.mp4", {timeout:15000});
            if (fixture === "broadcast.mp4") {
                await page.waitForFunction(() => Observation.get("tv").currentTime > 2.5);
                const previous = await page.evaluate(() => DtmbPlayer.url);
                await page.waitForFunction(old => DtmbPlayer.url && DtmbPlayer.url !== old &&
                    Observation.get("tv").currentTime > 0.2, previous, {timeout:15000});
            }
            await page.evaluate(file => {
                const lit = name => document.querySelector('[data-tv-light="' + name + '"]').classList.contains("drm-on");
                if (lit("Video") !== (file !== "audio.mp4") || lit("Audio") !== (file !== "video.mp4"))
                    throw new Error("Wrong playback lamps for " + file);
                receiver.setMode("drm");
                if (!Observation.get("tv-window").hidden || !document.querySelector("section").hidden || !Observation.get("tv").hidden ||
                    $(".openwebrx-secondary-demod-listbox").val() !== "drm")
                    throw new Error("Leaving DTMB did not restore DRM");
            }, fixture);
            await page.close();
            console.log("Decoded and played", fixture);
        }
    } finally {
        await browser.close();
    }
})().catch(error => { console.error(error); process.exitCode = 1; });
