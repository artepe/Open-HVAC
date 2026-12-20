'use strict';
// Guided Ouman EH-800 USB view: measurements, settings (editable), screen
// texts and display backgrounds. Uses the global api()/token. textContent only.
(() => {
    const $ = id => document.getElementById(id);
    const call = (action, body = {}) => api('/api/eh800/' + action, body);
    const auth = () => $('ehAuth').checked;
    let busy = false;

    function el(tag, cls, text) {
        const n = document.createElement(tag);
        if (cls) n.className = cls;
        if (text !== undefined) n.textContent = text;
        return n;
    }
    function msg(t, ok) {
        const m = $('ehMsg');
        m.textContent = t || '';
        m.style.color = ok ? 'var(--cyan)' : 'var(--orange)';
    }
    async function run(fn) {
        if (busy) return;
        busy = true;
        try { await fn(); } catch (e) { msg(e.message); } finally { busy = false; }
    }
    const fiNum = (v, d) => Number(v).toLocaleString('fi-FI',
        { minimumFractionDigits: d, maximumFractionDigits: d });
    function shown(it, raw = it.value) {
        if (raw === null || raw === undefined) return '—';
        return fiNum(raw * it.scale, it.decimals) + (it.unit ? ' ' + it.unit : '');
    }

    // ---- connect -------------------------------------------------------------
    async function connect() {
        msg('Yhdistetään EH-800:aan…');
        const d = await call('discover');
        $('ehChip').textContent = 'Yhdistetty · ' + (d.model || 'EH-800') + ' ' + (d.version || '');
        $('ehChip').classList.add('ok');
        $('ehInfo').textContent = [
            `${d.model || 'EH-800'} · ohjelmistoversio ${d.version || '?'}`,
            d.serial && `sarjanumero ${d.serial}`,
            d.actuator && `toimilaite ${d.actuator}`,
            (d.os || '').replace(/\n/g, ' · '),
            d.time, d.files_summary,
        ].filter(Boolean).join('   ·   ');
        for (const id of ['ehInfoCard', 'ehMeasCard', 'ehSetCard', 'ehTextCard', 'ehBgCard', 'ehChCard'])
            $(id).hidden = false;
        msg('Yhdistetty. Luetaan mittaukset ja asetukset…', true);
        await measurements();
        await catalog();
        await changes();
        msg('Valmis. Voit muuttaa arvoja suoraan listasta.', true);
    }

    // ---- measurements --------------------------------------------------------
    async function measurements() {
        const d = await call('measurements');
        $('ehMeas').replaceChildren(...d.rows
            // show a reading if it carries data, or if the user has named it
            .filter(r => r.custom_label || !/^Mittaus \d+$/.test(r.label) || r.value !== 0)
            .map(r => metric(r)));
    }

    function metric(r) {
        const b = el('div', 'eh-metric');
        const head = el('div', 'eh-nameline');
        const name = el('div', 'eh-sub', r.label);
        if (r.custom_label) name.classList.add('eh-custom');
        const pencil = el('button', 'eh-pencil', '✎');
        pencil.title = 'Muuta nimeä';
        head.append(name, pencil);
        b.append(head);
        b.append(el('div', 'v', fiNum(r.value, 1) + ' ' + r.unit));
        const mbWrap = el('label', 'eh-field');
        mbWrap.append(el('span', 'eh-flabel', 'Modbus'));
        const mb = el('input', 'eh-mb'); mb.value = r.modbus || ''; mb.placeholder = '—';
        mbWrap.append(mb); b.append(mbWrap);
        mb.onchange = () => run(() => call('set-meta', { key: r.key, modbus: mb.value }));
        pencil.onclick = () => {
            if (head.querySelector('input')) return;
            const inp = el('input', 'eh-nameedit'); inp.value = r.label;
            const ok = el('button', 'eh-save', 'OK');
            const def = el('button', 'eh-mini', 'Oletus');
            name.replaceWith(inp); pencil.replaceWith(ok); head.append(def);
            inp.focus(); inp.select();
            ok.onclick = () => run(async () => { await call('set-meta', { key: r.key, label: inp.value }); measurements(); });
            def.onclick = () => run(async () => { await call('set-meta', { key: r.key, label: '' }); measurements(); });
            inp.onkeydown = (e) => { if (e.key === 'Enter') ok.click(); if (e.key === 'Escape') measurements(); };
        };
        return b;
    }

    // ---- settings catalog ----------------------------------------------------
    async function catalog() {
        const d = await call('catalog');
        $('ehSetCount').textContent = d.count + ' parametria · ' +
            d.groups.length + ' ryhmää';
        $('ehSet').replaceChildren(...d.groups.map((g, i) => {
            const det = el('details', 'eh-group');
            if (i === 0) det.open = true;
            det.append(el('summary', null, `${g.group} (${g.items.length})`));
            for (const it of g.items) det.append(row(it));
            return det;
        }));
    }

    // Editable name + Modbus register + note, saved locally (no device write).
    function metaBlock(it) {
        const left = el('div');

        // --- name line with inline rename ---
        const nameLine = el('div', 'eh-nameline');
        const name = el('div', 'eh-name', it.label);
        if (it.custom_label) name.classList.add('eh-custom');
        const pencil = el('button', 'eh-pencil', '✎');
        pencil.title = 'Muuta nimeä';
        nameLine.append(name, pencil);
        left.append(nameLine);

        pencil.onclick = () => {
            if (nameLine.querySelector('input')) return;
            const inp = el('input', 'eh-nameedit');
            inp.value = it.label;
            const ok = el('button', 'eh-save', 'OK');
            const def = el('button', 'eh-mini', 'Oletus');
            name.replaceWith(inp); pencil.replaceWith(ok); nameLine.append(def);
            inp.focus(); inp.select();
            const finish = () => catalog();   // reload to redraw cleanly
            ok.onclick = () => run(async () => {
                await call('set-meta', { id: it.id, label: inp.value });
                finish();
            });
            def.onclick = () => run(async () => {
                await call('set-meta', { id: it.id, label: '' });
                finish();
            });
            inp.onkeydown = (e) => { if (e.key === 'Enter') ok.click(); if (e.key === 'Escape') finish(); };
        };

        if (it.explain) left.append(el('div', 'eh-explain', it.explain));

        const range = it.min != null && it.scale
            ? `  (${fiNum(it.min * it.scale, it.decimals)}–${fiNum(it.max * it.scale, it.decimals)}${it.unit ? ' ' + it.unit : ''})`
            : '';
        left.append(el('div', 'eh-sub', `${it.raw_name} · USB #${it.id}${range}`));

        // --- editable Modbus register + note ---
        const meta = el('div', 'eh-meta');
        const mbWrap = el('label', 'eh-field');
        mbWrap.append(el('span', 'eh-flabel', 'Modbus'));
        const mb = el('input', 'eh-mb'); mb.value = it.modbus || '';
        mb.placeholder = '—'; mb.title = 'Modbus-rekisteri (täytä Oumanin listasta)';
        mbWrap.append(mb);
        const noteWrap = el('label', 'eh-field eh-field-note');
        noteWrap.append(el('span', 'eh-flabel', 'Muistiinpano'));
        const note = el('input', 'eh-note'); note.value = it.note || '';
        note.placeholder = '—'; noteWrap.append(note);
        meta.append(mbWrap, noteWrap);
        left.append(meta);

        const saveMeta = () => run(async () => {
            await call('set-meta', { id: it.id, modbus: mb.value, note: note.value });
            it.modbus = mb.value; it.note = note.value;
        });
        mb.onchange = saveMeta; note.onchange = saveMeta;

        return left;
    }

    function row(it) {
        const r = el('div', 'eh-row');
        const left = metaBlock(it);
        r.append(left);

        if (it.kind !== 'setting') {
            const right = el('div', 'eh-right');
            right.append(el('div', 'eh-val', shown(it)));
            r.append(right);
            return r;
        }

        const box = el('div');
        box.style.textAlign = 'right';
        const wrap = el('div', 'eh-right');
        const inp = el('input');
        inp.type = 'number';
        inp.step = it.decimals ? Math.pow(10, -it.decimals) : 1;
        inp.value = (it.value * it.scale).toFixed(it.decimals);
        const save = el('button', 'eh-save', 'Tallenna');
        save.disabled = true;
        const res = el('div', 'eh-res');
        const baseline = () => Number((it.value * it.scale).toFixed(it.decimals));
        inp.oninput = () => { save.disabled = Number(inp.value) === baseline(); };
        // refresh this row's authoritative value/range from the device on focus
        inp.onfocus = () => run(async () => {
            const live = await call('get', { id: it.id });
            it.value = live.value;
            if (live.min != null) { it.min = live.min; it.max = live.max; }
            if (document.activeElement !== inp) inp.value = (it.value * it.scale).toFixed(it.decimals);
        });
        save.onclick = () => run(async () => {
            if (!auth()) { msg('Rastita ensin “Salli muutokset”.'); return; }
            const raw = Math.round(Number(inp.value) / it.scale);
            const out = await call('set', { id: it.id, value: raw, authorized: true });
            it.value = out.readback;
            inp.value = (it.value * it.scale).toFixed(it.decimals);
            save.disabled = true;
            res.textContent = `Tallennettu: ${out.previous} → ${out.readback}` +
                (out.result === 'ok' ? '' : ' (' + out.result + ')');
            res.className = 'eh-res ' + (out.result === 'ok' ? 'ox-ok' : 'ox-err');
            await changes();
        });
        wrap.append(inp, save);
        box.append(wrap, res);
        r.append(box);
        return r;
    }

    // ---- display names (SET PROPERTY, one word) ---------------------------------
    async function texts() {
        msg('Luetaan näytön nimet…');
        const d = await call('names');
        $('ehText').replaceChildren(...d.rows.filter(t => t.text !== null).map(t => {
            const r = el('div', 'eh-row');
            const left = el('div');
            left.append(el('div', 'eh-name', t.text || '(tyhjä)'));
            left.append(el('div', 'eh-sub', `${t.label} · ${t.name} · USB #${t.id}` +
                (t.several_words ? ' · nykyisessä nimessä on välilyönti, uusi nimi on yksi sana' : '')));
            const box = el('div');
            box.style.textAlign = 'right';
            const wrap = el('div', 'eh-right');
            const inp = el('input');
            inp.type = 'text';
            inp.maxLength = 20;
            inp.value = t.text;
            inp.style.width = '200px';
            inp.style.fontSize = '14px';
            const save = el('button', 'eh-save', 'Tallenna');
            save.disabled = true;
            const resx = el('div', 'eh-res');
            inp.oninput = () => {
                inp.value = inp.value.replace(/\s+/g, '_');
                save.disabled = !inp.value || inp.value === t.text;
            };
            save.onclick = () => run(async () => {
                if (!auth()) { msg('Rastita ensin “Salli muutokset”.'); return; }
                const out = await call('rename', { id: t.id, text: inp.value, expected: t.text, authorized: true });
                t.text = out.readback;
                left.firstChild.textContent = t.text;
                inp.value = t.text;
                save.disabled = true;
                resx.textContent = `Luettu takaisin: “${out.readback}”` + (out.result === 'ok' ? '' : ' – ei vastaa kirjoitettua!');
                resx.className = 'eh-res ' + (out.result === 'ok' ? 'ox-ok' : 'ox-err');
                msg('Nimi tallennettu ja tarkistettu.', true);
                await changes();
            });
            inp.onkeydown = e => { if (e.key === 'Enter' && !save.disabled) save.click(); };
            wrap.append(inp, save);
            box.append(wrap, resx);
            r.append(left, box);
            return r;
        }));
        msg(d.rows.length + ' nimeä luettu.', true);
    }

    // ---- backgrounds ---------------------------------------------------------
    async function backgrounds() {
        msg('Luetaan kuvaluettelo…');
        const d = await call('files');
        const imgs = (d.files || []).filter(f => /\.bmp$/i.test(f.name));
        $('ehBg').replaceChildren(...imgs.map(f => {
            const fig = el('figure');
            const img = el('img');
            img.alt = f.name;
            fig.append(img);
            fig.append(el('figcaption', null, `${f.name} · ${f.size} t`));
            const load = el('button', null, 'Näytä');
            const repl = el('button', null, 'Muokkaa…');
            let got = null;
            load.onclick = () => run(async () => {
                got = await call('download', { name: f.name });
                if (got.image) img.src = got.image;
                else load.textContent = 'ei kuvaa';
            });
            repl.onclick = () => run(async () => {
                if (!got || !got.image) got = await call('download', { name: f.name });
                if (!got.image) throw new Error(got.note || 'Kuvaa ei voitu lukea.');
                img.src = got.image;
                editImage(f.name, got, img);
            });
            fig.append(load, repl);
            return fig;
        }));
        msg(imgs.length + ' kuvaa. “Näytä” lataa kuvan laitteelta, “Muokkaa…” avaa editorin.', true);
    }

    function editImage(name, got, img) {
        OumanImage.open({
            title: name, width: got.width, height: got.height, levels: got.levels, src: got.image,
            actions: [{
                label: 'Kirjoita säätimeen', primary: true,
                run: async grey => {
                    if (!auth()) throw new Error('Rastita ensin “Salli muutokset”.');
                    let confirmStart = false;
                    if (/^start\.bmp$/i.test(name)) {
                        confirmStart = confirm('Käynnistyskuva näkyy vain, kun säädin käynnistyy. Kirjoitetaanko uusi käynnistyskuva?');
                        if (!confirmStart) throw new Error('Peruttu.');
                    }
                    msg(`Kirjoitetaan ${name}… (varmuuskopio otetaan ensin)`);
                    const out = await call('image_write', { name, grey, authorized: true, confirm_start: confirmStart });
                    if (out.result === 'unchanged') return 'Kuva on jo laitteessa tällainen.';
                    const r = await call('download', { name });
                    if (r.image) img.src = r.image;
                    await changes();
                    const text = out.result === 'ok'
                        ? `Kirjoitettu ja luettu takaisin. Varmuuskopio: ${out.backup}. Kuva vaihtuu näytölle, kun säädin piirtää näkymän uudelleen.`
                        : 'Kirjoitettu, mutta takaisinluku ei vastaa kirjoitettua. Palauta varmuuskopio muutoslokista (Kumoa).';
                    msg(text, out.result === 'ok');
                    return text;
                },
            }],
        });
    }

    // ---- change log ----------------------------------------------------------
    async function changes() {
        const d = await call('changes');
        if (!d.changes.length) {
            $('ehCh').replaceChildren(el('p', 'muted', 'Ei muutoksia tällä istunnolla.'));
            return;
        }
        $('ehCh').replaceChildren(...d.changes.map(c => {
            const r = el('div', 'eh-row');
            const left = el('div');
            left.append(el('div', 'eh-name',
                `${c.label || c.name} · ${c.previous ?? '—'} → ${c.readback ?? c.written}`));
            left.append(el('div', 'eh-sub', `${c.at} · ${c.kind} · ${c.result}`));
            r.append(left);
            if (['property', 'name', 'image'].includes(c.kind) && !c.undo_of && c.result !== 'unchanged') {
                const btn = el('button', null, 'Kumoa');
                btn.style.width = 'auto';
                btn.onclick = () => run(async () => {
                    if (!auth()) { msg('Rastita ensin “Salli muutokset”.'); return; }
                    const out = await call('undo', { undo: c.id, authorized: true });
                    msg(out.note || 'Palautettu.', out.result === 'ok');
                    if (c.kind === 'property') await catalog();
                    await changes();
                });
                r.append(btn);
            }
            r.append(el('div', 'eh-sub', '#' + c.id_prop));
            return r;
        }));
    }

    // ---- wire up -------------------------------------------------------------
    window.addEventListener('DOMContentLoaded', () => {
        $('ehConnect').onclick = () => run(connect);
        $('ehMeasRefresh').onclick = () => run(measurements);
        $('ehTextLoad').onclick = () => run(texts);
        $('ehBgLoad').onclick = () => run(backgrounds);
        $('ehChRefresh').onclick = () => run(changes);
    });
})();
