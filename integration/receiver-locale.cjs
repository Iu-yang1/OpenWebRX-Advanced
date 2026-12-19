const assert = require("node:assert/strict");
const fs = require("node:fs");

module.exports = async function testReceiverLocale(browser, origin) {
    const page = await browser.newPage({locale:"zh-CN", baseURL:origin});
    try {
        const html = fs.readFileSync("htdocs/index.html", "utf8");
        const start = html.indexOf('<div class="openwebrx-panel" id="openwebrx-panel-receiver"');
        const header = fs.readFileSync("htdocs/include/header.include.html", "utf8").match(/<section class="openwebrx-main-buttons">.*?<\/section>/s)[0].replace(/<script>.*?<\/script>/s, "");
        const panel = html.slice(start, html.indexOf('<div id="openwebrx-error-overlay"', start));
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
        assert.equal(await language.inputValue(), "en");
        assert.equal(await page.locator("html").getAttribute("lang"), "en");
    } finally {
        await page.close();
    }
};
