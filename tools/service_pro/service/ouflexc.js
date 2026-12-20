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
        if (busy) { msg('Edellinen toiminto on vielä kesken.'); return; }
        busy = true;
        try { await fn(); } catch (e) { msg(e.message); } finally { busy = false; }
    }
    const port = () => $('ocPort').value || undefined;

    async function ports() {
        const d = await call('ports');
        const sel = $('ocPort');
        const own = d.ports.filter(p => p.kind === 'ouflexc');
        sel.replaceChildren(el('option', null, own.length ? 'Automaattinen' : 'Ei C203/S203-laitetta USB:ssä'));
        sel.firstChild.value = '';
        for (const p of own) { const o = el('option', null, p.device); o.value = p.device; sel.append(o); }
        if (d.ports.some(p => p.kind === 'eh800'))
            $('ocHint').textContent = 'USB:ssä on myös EH-800. Sitä käytetään EH-800-sivulta.';
    }

    async function connect() {
        msg('Tunnistetaan säädin…');
        const d = await call('discover', { port: port() });
        $('ocChip').textContent = `Yhdistetty · ${d.model} ${d.app}`;
        $('ocChip').classList.add('ok');
        $('ocInfo').textContent = [
            `${d.model} · sovellus ${d.app}`, `${d.platform} ${d.version}`,
            d.hardware && `laitteisto ${d.hardware}`, d.firmware, d.port,
        ].filter(Boolean).join('   ·   ');
        for (const id of ['ocInfoCard', 'ocValCard', 'ocNameCard', 'ocImgCard', 'ocChCard']) $(id).hidden = false;
        if (!d.mapped) {
            msg(`Tälle ohjelmistoversiolle ei ole pistekarttaa (saatavilla: ${d.maps.join(', ') || 'ei mitään'}). ` +
                'Tiedostot ja kuvat toimivat silti.');
            $('ocValCard').hidden = $('ocNameCard').hidden = true;
        } else {
            msg(`Tunnistettu. ${d.counts.names} nimettävää tuloa ja lähtöä, ${d.counts.settings} asetusta.`, true);
        }
        await changes();
    }

    // ---- values ---------------------------------------------------------------
    async function values(group) {
        msg('Luetaan arvoja USB:n kautta…');
        for (const b of document.querySelectorAll('[data-ocgroup]')) b.classList.toggle('on', b.dataset.ocgroup === group);
        const started = Date.now();
        let start = 0, all = [], d;
        do {
            d = await call('values', { group, start, port: port() });
            all = all.concat(d.rows);
            msg(`${d.title}: luettu ${all.length}/${d.total}…`, true);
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
                left.append(el('div', 'eh-sub', `${r.kind} · olio ${r.object}/${r.property}`));
                row.append(left, el('div', 'eh-val' + (r.error ? ' ox-err' : ''), r.text));
                det.append(row);
            }
            return det;
        }));
        msg(`${d.title}: ${d.rows.length} arvoa luettu ${String(d.seconds).replace('.', ',')} sekunnissa.`, true);
    }

    // ---- names ----------------------------------------------------------------
    async function loadNames() {
        msg('Luetaan näytön nimet…');
        const d = await call('names', { port: port() });
        names = d.rows;
        drawNames();
        const custom = names.filter(r => r.custom).length;
        msg(`${names.length} nimettävää kohdetta, ${custom} omaa nimeä käytössä.`, true);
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
        left.append(el('div', 'eh-sub', `${r.kind} · olio ${r.object}` +
            (r.custom ? ` · tehdasnimi: ${r.default}` : ' · tehdasnimi käytössä') +
            (r.readable ? '' : ' · nimeä ei voitu lukea')));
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
        const save = el('button', 'eh-save', 'Tallenna');
        save.disabled = true;
        const reset = el('button', 'eh-mini', 'Tehdasnimi');
        reset.hidden = !r.custom;
        const res = el('div', 'eh-res');
        inp.oninput = () => { save.disabled = inp.value === (r.custom || '') || !r.readable; };
        const write = text => run(async () => {
            if (!auth()) { msg('Rastita ensin “Salli nimien muutokset”.'); return; }
            msg(`Kirjoitetaan nimi olioon ${r.object}…`);
            const out = await call('rename', { object: r.object, text, expected: r.custom ?? '',
                label: r.default, authorized: true, port: port() });
            if (out.result === 'error') throw new Error('Säädin hylkäsi nimen: ' + (out.error || ''));
            r.custom = out.readback;
            title.textContent = r.custom || r.default;
            title.classList.toggle('eh-custom', !!r.custom);
            inp.value = r.custom || '';
            save.disabled = true;
            reset.hidden = !r.custom;
            res.textContent = out.result === 'unchanged' ? 'Nimi oli jo tämä.'
                : `Luettu takaisin: “${out.readback || r.default}”` + (out.result === 'ok' ? '' : ' – ei vastaa kirjoitettua!');
            res.className = 'eh-res ' + (out.result === 'mismatch' ? 'ox-err' : 'ox-ok');
            msg('Nimi tallennettu säätimeen ja tarkistettu takaisin lukemalla.', true);
            await changes();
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
        msg('Luetaan tiedostoluettelo…');
        const d = await call('files', { port: port() });
        $('ocFileSum').textContent = `${d.files.length} tiedostoa · ${(d.total / 1048576).toLocaleString('fi-FI', { maximumFractionDigits: 1 })} Mt`;
        $('ocImgs').replaceChildren(...d.images.map(f => {
            const fig = el('figure');
            const img = el('img');
            img.alt = f.name;
            fig.append(img, el('figcaption', null, `${f.name} · ${f.size} t`));
            const load = el('button', null, 'Lue kuva');
            const edit = el('button', null, 'Muokkaa…');
            edit.disabled = true;
            let got = null;
            load.onclick = () => run(async () => {
                msg(`Luetaan ${f.name} (XModem)…`);
                got = await call('image', { name: f.name, port: port() });
                if (got.preview) { img.src = got.preview; edit.disabled = false; }
                msg(got.preview ? `${f.name}: ${got.width} × ${got.height}, ${got.bpp} bittiä. Kopio tallessa: ${got.saved}`
                    : `${f.name}: ${got.note || 'ei kuvaa'}`, !!got.preview);
            });
            edit.onclick = () => OumanImage.open({
                title: f.name, width: got.width, height: got.height, levels: got.levels, src: got.preview,
                actions: [{
                    label: 'Tallenna Macille', primary: true,
                    run: async grey => {
                        const out = await call('image-export', { name: f.name, original: got.data, grey });
                        call('reveal', { path: out.saved }).catch(() => {});
                        return `Tallennettu ${out.saved} (${out.bytes} tavua, sama muoto kuin laitteessa). ` +
                            'Säätimeen ei kirjoitettu mitään.';
                    },
                }],
            });
            fig.append(load, edit);
            return fig;
        }));
        msg(d.images.length ? `${d.images.length} kuvaa. “Lue kuva” siirtää kuvan säätimestä Macille.`
            : 'Säätimessä ei ole kuvatiedostoja.', true);
    }

    // ---- change log -----------------------------------------------------------
    async function changes() {
        const d = await call('changes');
        if (!d.changes.length) { $('ocCh').replaceChildren(el('p', 'muted', 'Ei muutoksia.')); return; }
        $('ocCh').replaceChildren(...d.changes.map(c => {
            const r = el('div', 'eh-row');
            const left = el('div');
            left.append(el('div', 'eh-name', `${c.label} · “${c.previous}” → “${c.readback ?? c.written}”`));
            left.append(el('div', 'eh-sub', `${c.at} · ${c.model} ${c.app} · olio ${c.object} · ` +
                ({ ok: 'tarkistettu', mismatch: 'ei vastaa', error: 'hylätty', unchanged: 'ei muutosta' }[c.result] || c.result) +
                (c.undo_of ? ' · palautus' : '')));
            r.append(left);
            if (!c.undo_of && (c.result === 'ok' || c.result === 'mismatch')) {
                const b = el('button', null, 'Kumoa');
                b.style.width = 'auto';
                b.onclick = () => run(async () => {
                    if (!auth()) { msg('Rastita ensin “Salli nimien muutokset”.'); return; }
                    const out = await call('undo', { id: c.id, authorized: true, port: port() });
                    msg(`Palautettu: “${out.readback || 'tehdasnimi'}”.`, out.result === 'ok');
                    if (names.length) await loadNames();
                    await changes();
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
