const { chromium } = require("playwright");
const fs = require("node:fs");
const assert = require("node:assert/strict");

(async () => {
    const browser = await chromium.launch({channel:"chrome", headless:true});
    try {
        for (const fixture of ["recovered.mp4", "shared.mp4"]) {
            const page = await browser.newPage();
            const html = fs.readFileSync("htdocs/index.html", "utf8");
            const start = html.indexOf("<details>", html.indexOf('id="openwebrx-section-observation"'));
            assert.ok(start >= 0);
            const panel = html.slice(start, html.indexOf("</details>",start) + 10);
            await page.route("http://station.test/**", async route => {
                const url = new URL(route.request().url());
                if (url.pathname === "/") return route.fulfill({contentType:"text/html", body:panel});
                assert.equal(route.request().headers().authorization, "Bearer test-ticket");
                if (url.searchParams.get("mode") === "status")
                    return route.fulfill({json:{status:"Lock 2",plot:""}});
                return route.fulfill({contentType:"video/mp4", path:fixture});
            });
            await page.goto("http://station.test/");
            await page.addScriptTag({path:"htdocs/lib/Observation.js"});
            await page.evaluate(() => {
                window.currentprofile = {sdr_id:"mock"};
                Observation.configureAccess("test-ticket");
                document.querySelector("details").open = true;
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
            await page.evaluate(() => DtmbPlayer.stop());
            await page.close();
            console.log("Decoded and played", fixture);
        }
    } finally {
        await browser.close();
    }
})().catch(error => { console.error(error); process.exitCode = 1; });
