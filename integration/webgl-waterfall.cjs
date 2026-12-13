const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');

(async () => {
    const server = http.createServer((req,res) => {
        if (req.url === '/') {
            res.setHeader('Content-Type','text/html');
            return res.end('<div id="target" style="height:4px;width:8px"></div><script src="/static/lib/WaterfallWorker.js"></script><script src="/static/lib/GpuWaterfall.js"></script>');
        }
        const allowed = ['/static/lib/WaterfallWorker.js','/static/lib/GpuWaterfall.js'];
        if (!allowed.includes(req.url)) {res.writeHead(404);return res.end();}
        res.setHeader('Content-Type','text/javascript');
        res.end(fs.readFileSync(path.join('htdocs',req.url.slice(8))));
    });
    await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
    let browser;
    try {
        browser = await chromium.launch({headless:true,args:['--use-angle=swiftshader','--enable-unsafe-swiftshader']});
        const page = await browser.newPage();
        await page.goto('http://127.0.0.1:'+server.address().port);
        const result = await page.evaluate(async()=>{
            const w = new GpuWaterfall(document.getElementById('target'),8,()=>{});
            const hasWorker = !!w.worker;
            const palette=[[0,0,0],[255,255,255]];
            for(const level of [0,25,50,75,100]) w.add(new Float32Array(8).fill(level),palette,0,100);
            const limit=performance.now()+5000;
            while(w.pending.size && performance.now()<limit) await new Promise(r=>setTimeout(r,20));
            w.present();
            const pixels=new Uint8Array(8*4*4);
            w.gl.readPixels(0,0,8,4,w.gl.RGBA,w.gl.UNSIGNED_BYTE,pixels);
            const rows=Array.from({length:4},(_,i)=>pixels[i*8*4]);
            const error=w.gl.getError(),pending=w.pending.size,count=w.count;
            w.close();
            return {hasWorker,rows,error,pending,count};
        });
        assert.equal(result.hasWorker,true);
        assert.equal(result.pending,0);
        assert.equal(result.error,0);
        assert.equal(result.count,4);
        assert.deepEqual(result.rows,[64,128,191,255]);
        console.log('WebGL2 shader, Worker transfer and texture ring wrap passed',result);
        const large = await page.evaluate(async()=>{
            const target = document.getElementById('target');
            target.style.width = '320px';
            const w = new GpuWaterfall(target,16384,()=>{});
            const palette = [[0,0,0],[255,255,255]];
            const data = new Float32Array(16384).fill(25);
            data.fill(100,8192);
            w.add(data,palette,0,100);
            const limit = performance.now()+5000;
            while(w.pending.size && performance.now()<limit) await new Promise(r=>setTimeout(r,20));
            w.present();
            const width=w.canvas.width;
            const pixels=new Uint8Array(width*4);
            w.gl.readPixels(0,3,width,1,w.gl.RGBA,w.gl.UNSIGNED_BYTE,pixels);
            const before={width,left:pixels[0],right:pixels[4*(width-1)],error:w.gl.getError(),pending:w.pending.size};
            target.style.width='640px';
            w.present();
            const resized=w.canvas.width;
            w.disableWorker();
            w.add(new Float32Array(16384).fill(50),palette,0,100);
            w.present();
            const after=new Uint8Array(4);
            w.gl.readPixels(0,3,1,1,w.gl.RGBA,w.gl.UNSIGNED_BYTE,after);
            const result={...before,resized,fallback:after[0],count:w.count,textureWidth:w.width,afterError:w.gl.getError()};
            w.close();
            return result;
        });
        assert.equal(large.textureWidth,16384);
        assert.equal(large.width,320);
        assert.equal(large.resized,640);
        assert.equal(large.left,64);
        assert.equal(large.right,255);
        assert.equal(large.pending,0);
        assert.equal(large.error,0);
        assert.equal(large.afterError,0);
        assert.equal(large.fallback,128);
        assert.equal(large.count,2);
        console.log('16384-bin texture, display-width resize, and synchronous fallback passed',large);
    } finally {
        if(browser) await browser.close();
        server.close();
    }
})().catch(error=>{console.error(error);process.exitCode=1;});
