'use strict';
// Ouman C203 / S203 (Ouflex C family) on the USB service console.
// Reads values, display names, flash files and images; writes display names only.
(() => {
    const $ = id => document.getElementById(id);
    const call = (action, body = {}) => api('/api/ouflexc/' + action, body);
    const auth = () => $('ocAuth').checked;
    let busy = false;
    let names = [];

    function el(tag, cls, text) {
        const n = document.createElement(tag);
        if (cls) n.className = cls;
        if (text !== undefined) n.textContent = text;
        return n;
    }
    function msg(t, ok) {
        const m = $('ocMsg');
        m.textContent = t || '';
        m.style.color = ok ? 'var(--cyan)' : 'var(--orange)';
    }
    async function run(fn) {
        if (busy) { msg('The previous action is still running.'); return; }
        busy = true;
        try { await fn(); } catch (e) { msg(e.message); } finally { busy = false; }
    }
    const port = () => $('ocPort').value || undefined;

    $('ocPort').addEventListener('change', () => { $('ocAuth').checked = false; });

    async function ports() {
        const d = await call('ports');
        const sel = $('ocPort');
        $('ocAuth').checked = false;
        const own = d.ports.filter(p => p.kind === 'ouflexc');
        sel.replaceChildren(el('option', null, own.length ? 'Automatic' : 'No C203/S203 device on USB'));
        sel.firstChild.value = '';
        for (const p of own) { const o = el('option', null, p.device); o.value = p.device; sel.append(o); }
        if (d.ports.some(p => p.kind === 'eh800'))
            $('ocHint').textContent = 'There is also an EH-800 on USB. Use it from the EH-800 page.';
    }

    async function connect() {
        msg('Identifying the controller…');
        const d = await call('discover', { port: port() });
        $('ocChip').textContent = `Connected · ${d.model} ${d.app}`;
        $('ocChip').classList.add('ok');
        $('ocInfo').textContent = [
            `${d.model} · application ${d.app}`, `${d.platform} ${d.version}`,
            d.hardware && `hardware ${d.hardware}`, d.firmware, d.port,
        ].filter(Boolean).join('   ·   ');
        for (const id of ['ocInfoCard', 'ocValCard', 'ocNameCard', 'ocImgCard', 'ocChCard']) $(id).hidden = false;
        if (!d.mapped) {
            msg(`There is no point map for this software version (available: ${d.maps.join(', ') || 'none'}). ` +
                'Files and images still work.');
            $('ocValCard').hidden = $('ocNameCard').hidden = true;
        } else {
            msg(`Identified. ${d.counts.names} nameable inputs and outputs, ${d.counts.settings} settings.`, true);
        }
        await changes();
    }

    // ---- values ---------------------------------------------------------------
    async function values(group) {
        msg('Reading values over USB…');
        for (const b of document.querySelectorAll('[data-ocgroup]')) b.classList.toggle('on', b.dataset.ocgroup === group);
        const started = Date.now();
        let start = 0, all = [], d;
        do {
            d = await call('values', { group, start, port: port() });
            all = all.concat(d.rows);
            msg(`${d.title}: read ${all.length}/${d.total}…`, true);
            start = d.next;
        } while (start !== null && start !== undefined);
        d.rows = all;
        d.seconds = Math.round((Date.now() - started) / 100) / 10;
        const groups = new Map();
        for (const r of d.rows) {
            if (!groups.has(r.group)) groups.set(r.group, []);
            groups.get(r.group).push(r);
        }
        $('ocVal').replaceChildren(...[...groups].map(([g, rows], i) => {
            const det = el('details', 'eh-group');
            det.open = i < 3;
            det.append(el('summary', null, `${g || d.title} (${rows.length})`));
            for (const r of rows) {
                const row = el('div', 'eh-row');
                const left = el('div');
                left.append(el('div', 'eh-name', r.name));
                left.append(el('div', 'eh-sub', `${r.kind} · object ${r.object}/${r.property}`));
                row.append(left, el('div', 'eh-val' + (r.error ? ' ox-err' : ''), r.text));
                det.append(row);
            }
            return det;
        }));
        msg(`${d.title}: ${d.rows.length} values read in ${d.seconds} seconds.`, true);
    }

    // ---- names ----------------------------------------------------------------
    async function loadNames() {
        msg('Reading display names…');
        const d = await call('names', { port: port() });
        names = d.rows;
        drawNames();
        const custom = names.filter(r => r.custom).length;
        msg(`${names.length} nameable items, ${custom} custom names in use.`, true);
    }

    function drawNames() {
        const q = ($('ocNameFilter').value || '').toLowerCase();
        $('ocNames').replaceChildren(...names
            .filter(r => !q || (r.default + ' ' + (r.custom || '')).toLowerCase().includes(q))
            .map(nameRow));
    }

    function nameRow(r) {
        const row = el('div', 'eh-row');
        const left = el('div');
        const shownName = r.custom || r.default;
        const title = el('div', 'eh-name' + (r.custom ? ' eh-custom' : ''), shownName);
        left.append(title);
        left.append(el('div', 'eh-sub', `${r.kind} · object ${r.object}` +
            (r.custom ? ` · factory name: ${r.default}` : ' · factory name in use') +
            (r.readable ? '' : ' · the name could not be read')));
        const box = el('div');
        box.style.textAlign = 'right';
        const wrap = el('div', 'eh-right');
        const inp = el('input');
        inp.type = 'text';
        inp.maxLength = 20;
        inp.value = r.custom || '';
        inp.placeholder = r.default;
        inp.style.width = '210px';
        inp.style.fontSize = '14px';
        const save = el('button', 'eh-save', 'Save');
        save.disabled = true;
        const reset = el('button', 'eh-mini', 'Factory name');
        reset.hidden = !r.custom;
        const res = el('div', 'eh-res');
        inp.oninput = () => { save.disabled = inp.value === (r.custom || '') || !r.readable; };
        const write = text => run(async () => {
            if (!auth()) { msg('Tick “Allow name changes” first.'); return; }
            msg(`Writing the name to object ${r.object}…`);
            const out = await call('rename', { object: r.object, text, expected: r.custom ?? '',
                label: r.default, authorized: true, port: port() });
            await changes();
            if (out.result === 'error') throw new Error('The controller rejected the name: ' + (out.error || ''));
            if (out.result === 'unknown') throw new Error('The name was sent, but it could not be read back. Read the names again. ' + (out.error || ''));
            r.custom = out.readback;
            title.textContent = r.custom || r.default;
            title.classList.toggle('eh-custom', !!r.custom);
            inp.value = r.custom || '';
            save.disabled = true;
            reset.hidden = !r.custom;
            res.textContent = out.result === 'unchanged' ? 'The name was already this.'
                : `Read back: “${out.readback || r.default}”` + (out.result === 'ok' ? '' : ' – does not match what was written!');
            res.className = 'eh-res ' + (out.result === 'mismatch' ? 'ox-err' : 'ox-ok');
            if (out.result === 'mismatch') msg('The name read back from the controller does not match what was written.');
            else msg(out.result === 'unchanged' ? 'The name was already this. Nothing was written.'
                : 'Name saved to the controller and verified by reading it back.', true);
        });
        save.onclick = () => write(inp.value.trim());
        reset.onclick = () => write('');
        inp.onkeydown = e => { if (e.key === 'Enter' && !save.disabled) save.click(); };
        wrap.append(inp, save, reset);
        box.append(wrap, res);
        row.append(left, box);
        return row;
    }

    // ---- files and images -----------------------------------------------------
    async function files() {
        msg('Reading the file list…');
        const d = await call('files', { port: port() });
        $('ocFileSum').textContent = `${d.files.length} files · ${(d.total / 1048576).toLocaleString('en-GB', { maximumFractionDigits: 1 })} MB`;
        $('ocImgs').replaceChildren(...d.images.map(f => {
            const fig = el('figure');
            const img = el('img');
            img.alt = f.name;
            fig.append(img, el('figcaption', null, `${f.name} · ${f.size} bytes`));
            const load = el('button', null, 'Read image');
            const edit = el('button', null, 'Edit…');
            edit.disabled = true;
            let got = null;
            load.onclick = () => run(async () => {
                msg(`Reading ${f.name} (XModem)…`);
                got = await call('image', { name: f.name, port: port() });
                if (got.preview) { img.src = got.preview; edit.disabled = false; }
                msg(got.preview ? `${f.name}: ${got.width} × ${got.height}, ${got.bpp} bit. Copy saved: ${got.saved}`
                    : `${f.name}: ${got.note || 'no image'}`, !!got.preview);
            });
            edit.onclick = () => OumanImage.open({
                title: f.name, width: got.width, height: got.height, levels: got.levels, src: got.preview,
                actions: [{
                    label: 'Save to Mac', primary: true,
                    run: async grey => {
                        const out = await call('image-export', { name: f.name, original: got.data, grey });
                        call('reveal', { path: out.saved }).catch(() => {});
                        return `Saved ${out.saved} (${out.bytes} bytes, same format as on the device). ` +
                            'Nothing was written to the controller.';
                    },
                }],
            });
            fig.append(load, edit);
            return fig;
        }));
        msg(d.images.length ? `${d.images.length} images. “Read image” copies an image from the controller to the Mac.`
            : 'The controller has no image files.', true);
    }

    // ---- change log -----------------------------------------------------------
    async function changes() {
        const d = await call('changes');
        if (!d.changes.length) { $('ocCh').replaceChildren(el('p', 'muted', 'No changes.')); return; }
        $('ocCh').replaceChildren(...d.changes.map(c => {
            const r = el('div', 'eh-row');
            const left = el('div');
            left.append(el('div', 'eh-name', `${c.label} · “${c.previous}” → “${c.readback ?? c.written}”`));
            left.append(el('div', 'eh-sub', `${c.at} · ${c.model} ${c.app} · object ${c.object} · ` +
                ({ ok: 'verified', mismatch: 'does not match', error: 'rejected', unknown: 'not confirmed' }[c.result] || c.result) +
                (c.undo_of ? ' · undo' : '')));
            r.append(left);
            if (!c.undo_of && ['ok', 'mismatch', 'unknown'].includes(c.result)) {
                const b = el('button', null, 'Undo');
                b.style.width = 'auto';
                b.onclick = () => run(async () => {
                    if (!auth()) { msg('Tick “Allow name changes” first.'); return; }
                    const out = await call('undo', { id: c.id, authorized: true, port: port() });
                    if (names.length) await loadNames();
                    await changes();
                    const done = out.result === 'ok' || out.result === 'unchanged';
                    msg(done ? `Restored: “${out.readback || 'factory name'}”.`
                        : 'The old name was not confirmed. Check the change log.' + (out.error ? ' ' + out.error : ''), done);
                });
                r.append(b);
            }
            return r;
        }));
    }

    window.addEventListener('DOMContentLoaded', () => {
        $('ocConnect').onclick = () => run(connect);
        $('ocRescan').onclick = () => run(ports);
        for (const b of document.querySelectorAll('[data-ocgroup]')) b.onclick = () => run(() => values(b.dataset.ocgroup));
        $('ocNameLoad').onclick = () => run(loadNames);
        $('ocNameFilter').oninput = drawNames;
        $('ocFiles').onclick = () => run(files);
        $('ocChRefresh').onclick = () => run(changes);
        const nav = document.querySelector('[data-page="ouflexc"]');
        if (nav) nav.addEventListener('click', () => run(ports));
    });
})();
