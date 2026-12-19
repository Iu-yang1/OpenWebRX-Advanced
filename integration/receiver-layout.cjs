const assert = require("node:assert/strict");
const fs = require("node:fs");

module.exports = async function testLayout(browser) {
    const page = await browser.newPage({locale:"zh-CN"});
    try {
        const read = name => fs.readFileSync("htdocs/" + name, "utf8");
        const header = read("include/header.include.html").replace(/<script.*?<\/script>/gs, "");
        const html = read("index.html");
        const panel = html.slice(html.indexOf('<div class="openwebrx-panel" id="openwebrx-panel-receiver"'),
            html.indexOf('<div id="openwebrx-error-overlay"'));
        const css = ["openwebrx-globals","openwebrx-header","openwebrx","themes"].map(name =>
            read("css/" + name + ".css").replace(/@import[^;]+;/g, "")).join("\n");
        await page.setContent('<!doctype html><style>' + css + '</style><script>' +
            read("lib/ReceiverLocale.js") + '</script>' + header + panel);
        for (const file of ["jquery-3.7.1.min","UI"]) await page.addScriptTag({path:"htdocs/lib/" + file + ".js"});
        await page.evaluate(() => {
            window.LS = {save() {}};
            const panel = document.querySelector("#openwebrx-panel-receiver");
            panel.style.cssText += ";transform:none;position:absolute;right:5px;bottom:5px;max-height:80vh";
            document.querySelectorAll("[data-toggle-panel]").forEach(el => { el.style.display = "block"; });
            document.querySelector("#openwebrx-panel-plugins").innerHTML =
                '<div class="openwebrx-button openwebrx-plugin-button">地图</div><div class="openwebrx-button openwebrx-plugin-button">Precise Tuning</div>';
            window.UI.setTheme("");
            window.UI.setDefaultTheme("navy");
        });
        const surfaces = () => page.evaluate(() =>
            [".openwebrx-main-buttons .button", ".openwebrx-plugin-button", "#receiver-language",
             ".openwebrx-record-button", "#obs-tv-plan", "#openwebrx-panel-receiver"].map(selector => {
                const style = getComputedStyle(document.querySelector(selector));
                return style.backgroundImage + style.backgroundColor;
            }));
        const navy = await surfaces();
        for (const theme of ["green","red","black","default","night"]) {
            await page.evaluate(theme => window.UI.setTheme(theme), theme);
            (await surfaces()).forEach((value,i) => assert.notEqual(value,navy[i],theme + " control " + i));
        }
        await page.evaluate(() => window.UI.setTheme(""));
        assert.deepEqual(await surfaces(),navy);
        for (const locale of ["zh-CN","en"]) {
            await page.selectOption("#receiver-language",locale);
            for (const width of [1280, 764, 390, 320]) {
                await page.setViewportSize({width,height:800});
                for (const stacked of [false,true]) {
                    const issues = await page.evaluate(stacked => {
                        const row = document.querySelector(".receiver-display-tools");
                        const rec = row.querySelector(".openwebrx-record-button");
                        row.querySelector(".picture")?.remove();
                        rec.innerHTML = stacked ? '<div class="openwebrx-button">REC</div><div class="openwebrx-button picture">PIC</div>' : 'REC';
                        if (!stacked) row.insertAdjacentHTML("beforeend", '<div class="openwebrx-button picture">PIC</div>');
                        const issues = [];
                        const targets = ".openwebrx-main-buttons .button, .openwebrx-plugin-button, .receiver-display-tools, .receiver-display-tools > *";
                        for (const el of document.querySelectorAll(targets)) {
                            if (el.scrollWidth > el.clientWidth + 1 || el.scrollHeight > el.clientHeight + 1)
                                issues.push(el.className);
                        }
                        const map = document.querySelector(".openwebrx-plugin-button");
                        if (map.offsetHeight > 32 || map.getBoundingClientRect().left < 0) issues.push("map");
                        if (row.getBoundingClientRect().bottom > document.querySelector("#openwebrx-smeter").getBoundingClientRect().top)
                            issues.push("meter");
                        return issues;
                    },stacked);
                    assert.deepEqual(issues,[],locale + "/" + width + "/" + stacked + " " + issues);
                }
            }
        }
    } finally {
        await page.close();
    }
};
