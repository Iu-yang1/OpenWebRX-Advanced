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
        await page.selectOption("#receiver-language","zh-CN");
        await page.evaluate(() => {
            const ui=window.UI;
            ui.configureHardwareGain({runtime_gain_supported:true,allow_hardware_gain_changes:true,runtime_gain_family:"airspy"});
            const gains=Object.fromEntries(["LNA","MIX","VGA"].map(name=>[name,{min:0,max:15,value:8,step:1}]));
            ui.updateHardwareReadback({supported:true,hardware:"Airspy",gain_family:"airspy",agc_supported:true,auto_level:14,hardware_agc:false,agc:true,gains});
        });
        const quick = page.locator("#openwebrx-airspy-gain-controls .gain-presets button");
        assert.deepEqual(await quick.allTextContents(),["全自动","均衡","强信号","弱信号"]);
        assert.match(await page.locator("#dsp-hardware-readback").textContent(),/联动自动增益/);
        await page.selectOption("#receiver-language","en");
        assert.equal(await quick.first().textContent(),"Fully automatic");
        await page.evaluate(()=>window.UI.configureHardwareGain({runtime_gain_family:"sdrplay"}));
        await page.selectOption("#receiver-language","zh-CN");
        assert.equal(await page.locator("#openwebrx-rsp-gain-controls summary").textContent(),"高级增益设置");
        // 0xAF screenshot plugin wraps REC and sets inline sizes on both siblings.
        await page.evaluate(() => {
            const rec = window.$(".receiver-display-tools > .openwebrx-record-button").text("REC");
            rec.wrap('<div class="openwebrx-button openwebrx-square-button" style="background:none;width:2rem"></div>');
            rec.after('<div id="screenshot-btn" class="openwebrx-button openwebrx-square-button">PIC</div>');
            rec.add("#screenshot-btn").css({float:"none",marginTop:0,width:"2rem",textAlign:"center",padding:"2px 8px"});
        });
        for (const locale of ["zh-CN","en"]) {
            await page.selectOption("#receiver-language",locale);
            for (const width of [1280, 764, 390, 320]) {
                await page.setViewportSize({width,height:800});
                const [rec,pic,group,row] = await page.evaluate(() => {
                    const pic = document.querySelector("#screenshot-btn");
                    pic.scrollIntoView({block:"center"});
                    return [pic.previousElementSibling,pic,pic.parentElement,pic.parentElement.parentElement].map(el => {
                        const r = el.getBoundingClientRect();
                        return {...r.toJSON(),hit:document.elementFromPoint(r.x+r.width/2,r.y+r.height/2) === el,
                            fits:el.scrollWidth <= el.clientWidth && el.scrollHeight <= el.clientHeight};
                    });
                });
                assert.equal(rec.height,pic.height);
                assert.equal(rec.width,pic.width);
                assert.equal(rec.left,pic.left);
                assert.ok(rec.bottom < pic.top && rec.hit && pic.hit && rec.fits && pic.fits);
                assert.ok(rec.left >= group.left && pic.right <= group.right && group.right <= row.right + 0.1);
            }
        }
    } finally {
        await page.close();
    }
};
