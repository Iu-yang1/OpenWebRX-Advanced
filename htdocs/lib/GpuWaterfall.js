/* WebGL2 texture ring: one upload per real FFT row, one presentation per RAF. */
class GpuWaterfall {
    constructor(container, width, onFailure) {
        this.canvas = document.createElement("canvas");
        this.canvas.style.height = "100%";
        this.canvas.style.marginTop = "0";
        this.canvas.style.willChange = "auto";
        this.canvas.style.transform = "none";
        const gl = this.gl = this.canvas.getContext("webgl2", {alpha: false, antialias: false, depth: false});
        if (!gl) throw new Error("WebGL2 unavailable");
        this.width = width;
        this.container = container;
        this.height = Math.max(1, Math.ceil(container.clientHeight));
        const limit = gl.getParameter(gl.MAX_TEXTURE_SIZE);
        const viewport = gl.getParameter(gl.MAX_VIEWPORT_DIMS);
        this.textureWidth = Math.min(width, limit);
        this.tiles = Math.ceil(width / this.textureWidth);
        if (this.height * this.tiles > limit || this.height > viewport[1]) {
            gl.getExtension("WEBGL_lose_context")?.loseContext();
            throw new Error("FFT exceeds GPU texture/viewport limits");
        }
        this.maxViewportWidth = viewport[0];
        this.canvas.width = this.getDisplayWidth();
        this.canvas.height = this.height;
        this.next = 0;
        this.count = 0;
        this.raf = null;
        this.pending = new Map();
        this.sequence = 0;
        this.palette = null;
        this.closed = false;
        const shader = (type, source) => {
            const s = gl.createShader(type);
            gl.shaderSource(s, source);
            gl.compileShader(s);
            if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
            return s;
        };
        const vertex = shader(gl.VERTEX_SHADER, `#version 300 es
        void main() {
            vec2 p = vec2(float((gl_VertexID << 1) & 2), float(gl_VertexID & 2));
            gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
        }`);
        const fragment = shader(gl.FRAGMENT_SHADER, `#version 300 es
        precision highp float;
        precision highp int;
        uniform sampler2D rows;
        uniform int height;
        uniform int nextRow;
        uniform int count;
        uniform int fftWidth;
        uniform int textureWidth;
        uniform int tiles;
        uniform int displayWidth;
        out vec4 color;
        void main() {
            int age = height - 1 - int(gl_FragCoord.y);
            int row = (nextRow - 1 - age + height) % height;
            int bin = min(fftWidth - 1, int(gl_FragCoord.x * float(fftWidth) / float(displayWidth)));
            color = age < count ? texelFetch(rows, ivec2(bin % textureWidth, row * tiles + bin / textureWidth), 0) : vec4(0,0,0,1);
        }`);
        const program = this.program = gl.createProgram();
        gl.attachShader(program, vertex);
        gl.attachShader(program, fragment);
        gl.linkProgram(program);
        gl.deleteShader(vertex);
        gl.deleteShader(fragment);
        if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program));
        gl.useProgram(program);
        this.texture = gl.createTexture();
        gl.bindTexture(gl.TEXTURE_2D, this.texture);
        gl.texStorage2D(gl.TEXTURE_2D, 1, gl.RGBA8, this.textureWidth, this.height * this.tiles);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
        if (gl.getError() !== gl.NO_ERROR) throw new Error("WebGL texture allocation failed");
        this.locations = {};
        for (const name of ["height", "nextRow", "count", "rows", "fftWidth", "displayWidth", "textureWidth", "tiles"]) this.locations[name] = gl.getUniformLocation(program, name);
        gl.uniform1i(this.locations.height, this.height);
        gl.uniform1i(this.locations.rows, 0);
        gl.uniform1i(this.locations.fftWidth, width);
        gl.uniform1i(this.locations.textureWidth, this.textureWidth);
        gl.uniform1i(this.locations.tiles, this.tiles);
        gl.uniform1i(this.locations.displayWidth, this.canvas.width);
        gl.viewport(0, 0, this.canvas.width, this.height);
        this.canvas.addEventListener("webglcontextlost", (e) => {
            e.preventDefault();
            if (!this.closed) onFailure();
        });
        try {
            this.worker = new Worker("static/lib/WaterfallWorker.js");
            this.worker.onmessage = ({data}) => {
                if (this.closed || !this.pending.has(data.id)) return;
                this.pending.delete(data.id);
                this.upload(new Uint8Array(data.rgba));
            };
            this.worker.onerror = () => this.disableWorker();
        } catch (e) {
            this.worker = null;
        }
        container.appendChild(this.canvas);
        this.present();
    }
    getDisplayWidth() {
        return Math.max(1, Math.min(this.width, this.maxViewportWidth,
            Math.ceil(this.container.clientWidth * (window.devicePixelRatio || 1))));
    }
    disableWorker() {
        if (!this.worker) return;
        this.worker.terminate();
        this.worker = null;
        for (const row of this.pending.values()) this.upload(colorWaterfallRow(row.samples, row.palette, row.min, row.max));
        this.pending.clear();
    }
    add(samples, palette, min, max) {
        if (this.closed) return;
        // Bound latency by reverting to synchronous mapping, not discarding rows.
        if (this.pending.size >= 8) this.disableWorker();
        if (!this.worker) {
            this.upload(colorWaterfallRow(samples, palette, min, max));
            return;
        }
        const id = ++this.sequence;
        this.pending.set(id, {samples, palette, min, max});
        const copy = samples.slice();
        const message = {id, samples: copy.buffer, min, max};
        if (palette !== this.palette) {
            message.palette = palette;
            this.palette = palette;
        }
        try {
            this.worker.postMessage(message, [copy.buffer]);
        } catch (e) {
            this.disableWorker();
        }
    }
    upload(rgba) {
        if (this.closed) return;
        const gl = this.gl;
        gl.bindTexture(gl.TEXTURE_2D, this.texture);
        for (let tile = 0; tile < this.tiles; tile++) {
            const start = tile * this.textureWidth;
            const count = Math.min(this.textureWidth, this.width - start);
            gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, this.next * this.tiles + tile,
                count, 1, gl.RGBA, gl.UNSIGNED_BYTE, rgba.subarray(start * 4, (start + count) * 4));
        }
        this.next = (this.next + 1) % this.height;
        this.count = Math.min(this.count + 1, this.height);
        if (this.raf === null) this.raf = requestAnimationFrame(() => {
            this.raf = null;
            this.present();
        });
    }
    present() {
        const gl = this.gl;
        const displayWidth = this.getDisplayWidth();
        if (this.canvas.width !== displayWidth) {
            this.canvas.width = displayWidth;
            gl.viewport(0, 0, displayWidth, this.height);
        }
        gl.uniform1i(this.locations.displayWidth, displayWidth);
        gl.uniform1i(this.locations.nextRow, this.next);
        gl.uniform1i(this.locations.count, this.count);
        gl.drawArrays(gl.TRIANGLES, 0, 3);
    }
    close() {
        this.closed = true;
        if (this.worker) this.worker.terminate();
        this.pending.clear();
        if (this.raf !== null) cancelAnimationFrame(this.raf);
        this.gl.deleteTexture(this.texture);
        this.gl.deleteProgram(this.program);
        this.canvas.remove();
        this.gl.getExtension("WEBGL_lose_context")?.loseContext();
    }
}
