'use strict';
// Pixel editor for Ouman display images. The image keeps its exact size and the
// controller's grey levels; the result goes back as 8-bit grey, one byte a pixel.
// OumanImage.open({title, width, height, levels, src, actions:[{label, primary, run(greyB64)}]})
window.OumanImage = (() => {
    function el(tag, cls, text) {
        const n = document.createElement(tag);
        if (cls) n.className = cls;
        if (text !== undefined) n.textContent = text;
        return n;
    }
    const css = `
.oi-back{position:fixed;inset:0;background:rgba(0,0,0,.45);display:flex;align-items:center;justify-content:center;z-index:50}
.oi-box{background:var(--panel,#fff);color:var(--fg,#111);border:1px solid var(--line,#ccc);border-radius:12px;padding:18px;max-width:min(980px,96vw);max-height:94vh;overflow:auto;box-shadow:0 10px 40px rgba(0,0,0,.3)}
.oi-box h3{margin:0 0 4px}
.oi-sub{color:var(--muted,#666);font-size:12.5px;margin-bottom:10px}
.oi-canvas{image-rendering:pixelated;border:1px solid var(--line,#ccc);background:#fff;cursor:crosshair;touch-action:none;display:block;max-width:100%}
.oi-tools{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:10px 0}
.oi-tools button,.oi-tools input,.oi-tools select,.oi-actions button{width:auto;margin:0;padding:6px 11px;font-size:13px}
.oi-tools label{display:inline-flex;gap:6px;align-items:center;margin:0;font-size:13px;width:auto}
.oi-sw{width:26px;height:26px;border-radius:6px;border:2px solid var(--line,#ccc);cursor:pointer;padding:0}
.oi-sw.on{border-color:var(--accent,#06c);box-shadow:0 0 0 2px var(--accent,#06c)}
.oi-actions{display:flex;gap:8px;justify-content:flex-end;flex-wrap:wrap;margin-top:12px}
.oi-actions .oi-primary{background:var(--accent,#0a84ff);color:#fff;border:0;font-weight:700}
.oi-actions button:disabled{opacity:.6}
.oi-msg{font-size:12.5px;min-height:1.2em;white-space:pre-wrap}`;

    function open(opt) {
        if (!document.getElementById('oi-style')) {
            const s = el('style'); s.id = 'oi-style'; s.textContent = css; document.head.append(s);
        }
        const W = opt.width, H = opt.height;
        const levels = (opt.levels && opt.levels.length ? opt.levels : [255, 0]).slice().sort((a, b) => b - a);
        const nearest = g => levels.reduce((b, l) => Math.abs(l - g) < Math.abs(b - g) ? l : b, levels[0]);
        let px = new Uint8Array(W * H).fill(255);
        let undo = [];
        let pen = levels[levels.length - 1];
        const zoom = Math.max(2, Math.min(8, Math.floor(860 / W)));

        const back = el('div', 'oi-back');
        const box = el('div', 'oi-box');
        box.append(el('h3', null, opt.title || 'Kuva'));
        box.append(el('div', 'oi-sub', `${W} × ${H} pikseliä · ${levels.length} sävyä. ` +
            'Kuvan koko ja sävyt pysyvät samoina kuin laitteessa.'));
        const cv = el('canvas', 'oi-canvas');
        cv.width = W; cv.height = H;
        cv.style.width = W * zoom + 'px'; cv.style.height = H * zoom + 'px';
        const ctx = cv.getContext('2d');
        box.append(cv);

        const tools = el('div', 'oi-tools');
        const pick = el('button', null, 'Tuo kuva…');
        const dither = el('input'); dither.type = 'checkbox'; dither.checked = levels.length > 2;
        const dl = el('label'); dl.append(dither, document.createTextNode('Rasterointi'));
        const sw = levels.map(l => {
            const b = el('button', 'oi-sw'); b.style.background = `rgb(${l},${l},${l})`;
            b.title = l === 255 ? 'Valkoinen' : l === 0 ? 'Musta' : 'Harmaa';
            b.onclick = () => { pen = l; sw.forEach(x => x.classList.toggle('on', x === b)); };
            if (l === pen) b.classList.add('on');
            return b;
        });
        const txt = el('input'); txt.placeholder = 'Teksti'; txt.style.width = '150px';
        const size = el('select');
        for (const s of [8, 10, 12, 14, 16, 20, 24, 32]) { const o = el('option', null, s + ' px'); o.value = s; size.append(o); }
        size.value = String(Math.min(16, Math.max(8, Math.round(H / 4))));
        const addText = el('button', null, 'Lisää teksti');
        const invert = el('button', null, 'Käännä värit');
        const clear = el('button', null, 'Tyhjennä');
        const undoBtn = el('button', null, 'Kumoa');
        tools.append(pick, dl, el('span', 'oi-sub', 'Kynä:'), ...sw, txt, size, addText, invert, clear, undoBtn);
        box.append(tools);
        const msg = el('div', 'oi-msg');
        msg.setAttribute('role', 'status');
        box.append(msg);
        if (opt.hint) box.append(el('div', 'oi-sub', opt.hint));

        const actions = el('div', 'oi-actions');
        const cancel = el('button', null, 'Sulje');
        actions.append(cancel);
        for (const a of opt.actions || []) {
            const b = el('button', a.primary ? 'oi-primary' : null, a.label);
            b.onclick = async () => {
                b.disabled = true;
                try {
                    const r = await a.run(b64(), px);
                    msg.style.color = 'var(--cyan)';
                    msg.textContent = r ?? 'Valmis.';
                    if (a.close) close();
                } catch (e) {
                    msg.style.color = 'var(--orange)';
                    msg.textContent = e.message;
                } finally { b.disabled = false; }
            };
            actions.append(b);
        }
        box.append(actions);
        back.append(box);
        document.body.append(back);

        function close() { back.remove(); }
        cancel.onclick = close;
        back.onclick = e => { if (e.target === back) close(); };

        function draw() {
            const img = ctx.createImageData(W, H);
            for (let i = 0; i < W * H; i++) {
                img.data[4 * i] = img.data[4 * i + 1] = img.data[4 * i + 2] = px[i];
                img.data[4 * i + 3] = 255;
            }
            ctx.putImageData(img, 0, 0);
        }
        function remember() { undo.push(px.slice()); if (undo.length > 30) undo.shift(); }
        function b64() {
            let s = '';
            for (let i = 0; i < px.length; i += 8192) s += String.fromCharCode.apply(null, px.subarray(i, i + 8192));
            return btoa(s);
        }
        // grey -> device levels, optionally with Floyd-Steinberg error diffusion
        function quantize(grey) {
            const g = Float32Array.from(grey);
            const out = new Uint8Array(W * H);
            for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
                const i = y * W + x;
                const v = nearest(Math.max(0, Math.min(255, g[i])));
                out[i] = v;
                if (!dither.checked) continue;
                const e = g[i] - v;
                if (x + 1 < W) g[i + 1] += e * 7 / 16;
                if (y + 1 < H) {
                    if (x > 0) g[i + W - 1] += e * 3 / 16;
                    g[i + W] += e * 5 / 16;
                    if (x + 1 < W) g[i + W + 1] += e / 16;
                }
            }
            return out;
        }
        function greyOf(source) {
            const c = el('canvas'); c.width = W; c.height = H;
            const k = c.getContext('2d');
            k.fillStyle = '#fff'; k.fillRect(0, 0, W, H);
            k.imageSmoothingEnabled = true;
            const sw = source.naturalWidth || source.width, sh = source.naturalHeight || source.height;
            const s = Math.min(W / sw, H / sh);
            k.drawImage(source, (W - sw * s) / 2, (H - sh * s) / 2, sw * s, sh * s);
            const d = k.getImageData(0, 0, W, H).data;
            const g = new Uint8Array(W * H);
            for (let i = 0; i < W * H; i++) {
                const a = d[4 * i + 3] / 255;
                const l = 0.299 * d[4 * i] + 0.587 * d[4 * i + 1] + 0.114 * d[4 * i + 2];
                g[i] = Math.round(l * a + 255 * (1 - a));
            }
            return g;
        }

        // start from the device's own picture
        if (opt.src) {
            const im = new Image();
            im.onload = () => {
                const c = el('canvas'); c.width = W; c.height = H;
                const k = c.getContext('2d'); k.drawImage(im, 0, 0);
                const d = k.getImageData(0, 0, W, H).data;
                for (let i = 0; i < W * H; i++) px[i] = nearest(d[4 * i]);
                draw();
            };
            im.src = opt.src;
        } else draw();

        pick.onclick = () => {
            const f = el('input'); f.type = 'file'; f.accept = 'image/*,.bmp';
            f.onchange = () => {
                const file = f.files[0];
                if (!file) return;
                const url = URL.createObjectURL(file);
                const im = new Image();
                im.onload = () => {
                    remember(); px = quantize(greyOf(im)); draw(); URL.revokeObjectURL(url);
                    msg.style.color = ''; msg.textContent = `${file.name} sovitettu kokoon ${W} × ${H}.`;
                };
                im.onerror = () => { msg.style.color = 'var(--orange)'; msg.textContent = 'Kuvaa ei voitu avata.'; };
                im.src = url;
            };
            f.click();
        };
        addText.onclick = () => {
            if (!txt.value.trim()) return;
            const c = el('canvas'); c.width = W; c.height = H;
            const k = c.getContext('2d');
            k.fillStyle = '#fff'; k.fillRect(0, 0, W, H);
            k.fillStyle = '#000';
            k.font = `bold ${size.value}px -apple-system, Helvetica, Arial, sans-serif`;
            k.textAlign = 'center'; k.textBaseline = 'middle';
            k.fillText(txt.value, W / 2, H / 2, W - 2);
            const d = k.getImageData(0, 0, W, H).data;
            remember();
            for (let i = 0; i < W * H; i++) if (d[4 * i] < 128) px[i] = pen;
            draw();
        };
        invert.onclick = () => { remember(); px = px.map(v => nearest(255 - v)); draw(); };
        clear.onclick = () => { remember(); px.fill(levels[0]); draw(); };
        undoBtn.onclick = () => { if (undo.length) { px = undo.pop(); draw(); } };

        let drawing = false;
        const at = e => {
            const r = cv.getBoundingClientRect();
            return [Math.floor((e.clientX - r.left) * W / r.width), Math.floor((e.clientY - r.top) * H / r.height)];
        };
        const paint = e => {
            const [x, y] = at(e);
            if (x >= 0 && y >= 0 && x < W && y < H) { px[y * W + x] = pen; draw(); }
        };
        cv.onpointerdown = e => { drawing = true; remember(); cv.setPointerCapture(e.pointerId); paint(e); };
        cv.onpointermove = e => { if (drawing) paint(e); };
        cv.onpointerup = () => { drawing = false; };
        return { close };
    }
    return { open };
})();
