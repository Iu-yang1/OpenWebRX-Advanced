const { chromium } = require("playwright");
const fs = require("node:fs");
const assert = require("node:assert/strict");

(async () => {
    const browser = await chromium.launch({channel:"chrome", headless:true});
    try {
        for (const fixture of ["recovered.mp4", "shared.mp4"]) {
            const page = await browser.newPage();
            const html = fs.readFileSync("htdocs/index.html", "utf8");
            const start = html.indexOf('<section id="openwebrx-panel-dtmb"');
            assert.ok(start >= 0 && start < html.indexOf('id="openwebrx-section-controls"'));
            const panel = html.slice(start, html.indexOf("</section>", start) + 10);
            await page.route("http://station.test/**", async route => {
                const url = new URL(route.request().url());
                if (url.pathname === "/") return route.fulfill({contentType:"text/html", body:panel});
                assert.equal(route.request().headers().authorization, "Bearer test-ticket");
                if (url.searchParams.get("mode") === "status")
                    return route.fulfill({json:{status:"Lock 2",plot:""}});
                return route.fulfill({contentType:"video/mp4", path:fixture});
            });
            await page.goto("http://station.test/");
            for (const file of ["jquery-3.7.1.min", "Modes", "Demodulator", "DemodulatorPanel", "Observation"])
                await page.addScriptTag({path:"htdocs/lib/" + file + ".js"});
            await page.evaluate(() => {
                window.currentprofile = {sdr_id:"mock"};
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
                DtmbPlayer.saveChannel(554000000, 8, [{name:"Test", id:1}]);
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
            await page.waitForFunction(() => {
                const video = document.getElementById("obs-tv");
                const status = document.getElementById("obs-tv-status").textContent;
                if (video.error || /failed|unsupported/i.test(status))
                    throw new Error(video.error?.message || status);
                return !video.hidden && video.videoWidth > 0 && video.currentTime > 0.1;
            }, null, {timeout:15000});
            await page.evaluate(() => {
                receiver.setMode("drm");
                if (!document.querySelector("section").hidden || !Observation.get("tv").hidden ||
                    $(".openwebrx-secondary-demod-listbox").val() !== "drm")
                    throw new Error("Leaving DTMB did not restore DRM");
            });
            await page.close();
            console.log("Decoded and played", fixture);
        }
    } finally {
        await browser.close();
    }
})().catch(error => { console.error(error); process.exitCode = 1; });
