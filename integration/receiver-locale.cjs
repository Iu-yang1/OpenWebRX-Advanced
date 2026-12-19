const assert = require("node:assert/strict");
const fs = require("node:fs");

module.exports = async function testReceiverLocale(browser, origin) {
    const page = await browser.newPage({locale:"zh-CN", baseURL:origin});
    try {
        const html = fs.readFileSync("htdocs/index.html", "utf8");
        const start = html.indexOf('<div class="openwebrx-panel" id="openwebrx-panel-receiver"');
        const header = fs.readFileSync("htdocs/include/header.include.html", "utf8").match(/<section class="openwebrx-main-buttons">.*?<\/section>/s)[0].replace(/<script>.*?<\/script>/s, "");
        const panel = '<div id="openwebrx-messages"></div>' + html.slice(start, html.indexOf('<div id="openwebrx-error-overlay"', start));
        const script = fs.readFileSync("htdocs/lib/ReceiverLocale.js", "utf8");
        const css = ["openwebrx-globals", "openwebrx", "themes"].map(name =>
            fs.readFileSync("htdocs/css/" + name + ".css", "utf8")).join("\n");
        await page.route("**/*", route => route.request().isNavigationRequest() ?
            route.fulfill({contentType:"text/html; charset=utf-8", body:
                '<style>'+css+'</style><script>'+script+'</script>'+header+panel}) : route.abort());
        await page.goto("/");
        const language = page.locator("#receiver-language");
        assert.equal(await language.inputValue(), "zh-CN");
        assert.match(await page.locator(".openwebrx-main-buttons").textContent(), /接收机/);
        await page.addScriptTag({path:"htdocs/lib/UI.js"});
        await page.evaluate(() => {
            window.LS = {save() {}};
            document.querySelector("#openwebrx-panel-receiver").style.cssText += ";transform:none;background:#033745;max-height:820px";
            document.querySelector("#openwebrx-panel-dtmb").hidden = false;
            document.querySelector("#obs-tv-frequency").value = "538000000";
            document.querySelector("#obs-tv-lock").textContent = "TS locked";
            document.querySelector("#obs-tv-program").add(new Option("News", "202", true, true));
            document.querySelector("#obs-tv-channels").add(new Option("Saved", "538", true, true));
            window.UI.toggleSection(document.querySelector("#openwebrx-section-modes"), false);
        });
        assert.equal(await page.locator("#obs-tv-lock").textContent(), "TS 已锁定");
        assert.equal(await page.locator("#obs-tv-channels option:checked").textContent(), "Saved");
        for (const locale of ["en","zh-CN","en"]) {
            await language.selectOption(locale);
            assert.equal(await page.locator("#obs-tv-program").inputValue(), "202");
            assert.equal(await page.locator("#obs-tv-frequency").inputValue(), "538000000");
            assert.equal(await page.locator("#obs-tv-lock").textContent(), locale === "en" ? "TS locked" : "TS 已锁定");
            assert.equal(await page.locator("#openwebrx-section-modes").textContent(), "▴\u00a0" + (locale === "en" ? "Modes" : "解调模式"));
        }
        await page.reload();
        await page.locator("#openwebrx-panel-receiver").evaluate(el => { el.style.transform = "none"; });
        assert.equal(await language.inputValue(), "en");
        assert.equal(await page.locator("html").getAttribute("lang"), "en");
        await page.selectOption("#receiver-language", "zh-CN");
        const diagnostics = page.locator("#dsp-advanced-status");
        await page.addScriptTag({path:"htdocs/lib/Plugins.js"});
        await page.evaluate(() => {
            const host = document.getElementById("openwebrx-panel-plugins");
            host.innerHTML = '<div class="openwebrx-plugin-button">SUN</div><button data-zh-cn="信标列表">Beacon list</button>';
            window.Plugins.localize(host);
            const error = document.createElement("span");
            error.className = "webrx-error";
            error.textContent = "No SDR Devices available";
            document.querySelector("#openwebrx-messages").append(error);
        });
        assert.equal(await page.locator(".openwebrx-plugin-button").textContent(), "太阳");
        assert.equal(await page.locator("[data-zh-cn]").textContent(), "信标列表");
        assert.equal(await page.locator(".webrx-error").textContent(), "没有可用的 SDR 设备");
        assert.equal(await page.locator(".webrx-error").getAttribute("title"), "No SDR Devices available");
        await diagnostics.evaluate(el => { el.textContent = "front: 1024 samples · latency 2 ms | audio: bypassed"; });
        assert.equal(await diagnostics.textContent(), "前端: 1024 个采样点 · 延迟 2 ms | 音频: 已旁路");
        await page.selectOption("#receiver-language", "en");
        assert.equal(await diagnostics.textContent(), "front: 1024 samples · latency 2 ms | audio: bypassed");
        assert.equal(await page.locator(".webrx-error").textContent(), "No SDR Devices available");
        assert.equal(await page.locator("[data-zh-cn]").textContent(), "Beacon list");

        // Load the actual page templates on the same origin without external map tiles or APIs.
        await page.unroute("**/*");
        const admin = fs.readFileSync("htdocs/lib/SettingsLocale.js", "utf8");
        const stylesheet = fs.readFileSync("htdocs/css/openwebrx-header.css", "utf8");
        await page.route("**/*", route => {
            const path = new URL(route.request().url()).pathname;
            if (path === "/fonts/ReceiverSC.woff2")
                return route.fulfill({path:"htdocs/fonts/ReceiverSC.woff2", contentType:"font/woff2"});
            if (!route.request().isNavigationRequest()) return route.abort();
            const template = fs.readFileSync("htdocs" + path, "utf8").replace(/<script[^>]*>.*?<\/script>/gs, "");
            const settings = path.includes("map-") ? "" : admin;
            const form = '<form><label>Receiver name</label><input name="station" value="Map"><button>Apply and save</button></form><div class="form-group"><small>Packs two 12-bit samples into 3 bytes. Lowers USB bandwidth consumption, increases CPU load</small><div class="invalid-feedback">Value must be between 0 and 27</div></div>';
            const body = template.replace("${content}", form).replace("${header}", header)
                .replace("</head>", "<style>" + stylesheet + "</style><script>" + settings + script + "</script></head>");
            return route.fulfill({contentType:"text/html; charset=utf-8", body});
        });
        await page.goto("/settings.html");
        assert.equal(await language.inputValue(), "en");
        await language.selectOption("zh-CN");
        assert.equal(await page.locator(".settings-grid a").first().textContent(), "常规设置");
        assert.ok(await page.evaluate(async () => {
            const faces = await document.fonts.load('14px "OpenWebRX UI SC"', "常规设置");
            return faces.length === 1 && faces[0].status === "loaded";
        }));
        await page.goto("/settings/general.html");
        assert.equal(await page.locator("form label").textContent(), "接收机名称");
        assert.equal(await page.locator("form button").textContent(), "应用并保存");
        assert.match(await page.locator("small").textContent(), /两个 12 位采样值/);
        assert.equal(await page.locator(".invalid-feedback").textContent(), "数值须在 0 至 27 之间");
        assert.equal(await page.locator("form").evaluate(form => new FormData(form).get("station")), "Map");
        await page.goto("/login.html");
        assert.equal(await page.locator(".btn-login").textContent(), "登录");
        for (const engine of ["google","leaflet"]) {
            await page.goto("/map-" + engine + ".html");
            const colors = page.locator("#openwebrx-map-colormode");
            await colors.selectOption("mode");
            await page.locator(".features").evaluate(el => {
                const li = document.createElement("li");
                li.dataset.selector = li.textContent = "Repeaters";
                el.append(li);
            });
            const repeater = page.locator('li[data-selector="Repeaters"]');
            assert.equal(await repeater.textContent(), "中继台");
            assert.equal(await colors.locator("option:checked").textContent(), "按模式");
            await language.selectOption("en");
            assert.equal(await repeater.textContent(), "Repeaters");
            assert.equal(await colors.inputValue(), "mode");
            await language.selectOption("zh-CN");
        }
    } finally {
        await page.close();
    }
};
