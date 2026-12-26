'use strict';
(() => {
    const root = document.getElementById('nibe');
    const el = key => document.getElementById('n' + key);
    const call = (action, data = {}) => api('/api/nibe/' + action, data);
    const node = (tag, text = '', cls = '') => {
        const n = document.createElement(tag);
        n.textContent = text;
        if (cls) n.className = cls;
        return n;
    };
    const decimals = f => String(f || 1).length - 1;
    const num = (v, d = 0) => v == null ? '—' : Number(v).toLocaleString('en-GB',
        {minimumFractionDigits: d, maximumFractionDigits: d, useGrouping: false});
    const show = r => r == null ? '—' : r.text != null ? String(r.text)
        : r.value == null ? '—' : num(r.value, r.decimals || 0) + (r.unit ? ' ' + r.unit : '');
    const clock = s => s ? new Date(s).toLocaleTimeString('en-GB', {hour12: false}) : '—';
    const when = s => s ? new Date(s).toLocaleString('en-GB', {hour12: false}) : '—';
    const mmss = s => Math.floor(s / 60) + ':' + String(Math.round(s % 60)).padStart(2, '0');
    const ago = s => s == null ? '—' : s < 3600 ? Math.round(s / 60) + ' min' : (s / 3600).toLocaleString('en-GB', {maximumFractionDigits: 1}) + ' h';
    const drift = s => (s < 0 ? '−' : '+') + ago(Math.abs(s)) + (s < 0 ? ' behind' : ' ahead');
    const q = v => '"' + String(v ?? '').replaceAll('"', '""') + '"';
    let dev = null, jobRunning = false, auto = null, reading = false;
    let settingsRows = [], settingsTime = null, hiddenRows = [], snapshots = [];

    function note(text, kind = '') {
        el('Note').textContent = text;
        el('Note').className = kind === 'bad' ? 'nbad' : kind === 'warn' ? 'nwarn' : '';
    }
    async function guard(fn) {
        try { return await fn(); } catch (e) { note(e.message || String(e), 'bad'); }
    }
    function download(name, lines) {
        const blob = new Blob(['\uFEFF' + lines.map(a => a.map(q).join(',')).join('\r\n')], {type: 'text/csv;charset=utf-8'});
        const a = node('a');
        a.href = URL.createObjectURL(blob);
        a.download = name;
        a.click();
        setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    }
    const ready = () => !!(dev && dev.session && !dev.session.error && !dev.session.failed);
    const writable = () => ready() && dev.writes_enabled > 0;

    // ------------------------------------------------------------ session
    function renderDevice() {
        const s = dev?.session, tag = el('Tag');
        let text = 'No device', cls = '';
        if (s) {
            text = s.error ? 'Session error' : s.failed ? 'Console out of sync' : 'Session open';
            cls = s.error ? 'bad' : s.failed ? 'warn' : 'ok';
        } else if (dev?.present) {
            text = dev.wait > 0 ? 'Wait ' + mmss(dev.wait) : 'Ready to open';
            cls = dev.wait > 0 ? 'warn' : '';
        }
        tag.textContent = text;
        tag.className = 'ntag ' + cls;
        el('Start').hidden = !!s;
        el('Start').disabled = !dev?.present || dev.wait > 0 || !dev.port;
        el('Resync').hidden = !(s && s.failed && !s.error);
        const id = s?.identity;
        el('Ident').textContent = id?.product ? `${id.product} · software ${id.version} · QR ${id.qr}` : '';
        const parts = [];
        if (dev?.present) parts.push((dev.port || 'no port') + ' · connected ' + ago(dev.age) + ' ago');
        else parts.push(dev?.error || 'Connect the USB cable of the NIBE display.');
        if (s?.clock?.drift != null && Math.abs(s.clock.drift) > 90) parts.push('pump clock ' + drift(s.clock.drift));
        if (s) parts.push('writes this session ' + s.writes);
        el('Dev').textContent = parts.join(' · ');
        if (s?.error) note(s.error + ' Unplug the USB cable and connect it again.', 'bad');
        for (const k of ['Read', 'SetRead', 'Snap', 'SnapWide', 'Discover', 'Allow', 'Auto']) el(k).disabled = !ready() || jobRunning;
        if (!ready() && auto) setAuto(false);
        el('Allow').checked = writable();
        el('AllowLeft').textContent = writable() ? mmss(dev.writes_enabled) + ' left' : '';
        for (const b of el('SetRows').querySelectorAll('button[data-edit]')) b.disabled = !writable();
    }
    async function refreshDevice() {
        dev = await call('device');
        renderDevice();
    }
    setInterval(() => {
        if (!dev) return;
        if (dev.wait > 0 && --dev.wait === 0) guard(refreshDevice);
        if (dev.writes_enabled > 0) dev.writes_enabled--;
        renderDevice();
    }, 1000);
    setInterval(() => { if (!root.hidden && !jobRunning) guard(refreshDevice); }, 15000);

    el('DevRefresh').onclick = () => guard(refreshDevice);
    el('Start').onclick = () => guard(async () => {
        el('Start').disabled = true;
        note('Opening the session… (identification, about 5 s)');
        dev = await call('start');
        renderDevice();
        const id = dev.session?.identity;
        note(id?.product ? `Connected: ${id.product}, software ${id.version}.` : 'Session open.');
        await readOverview();
    });
    el('Resync').onclick = () => guard(async () => {
        const r = await call('resync');
        await refreshDevice();
        note(r.ok ? 'Console resynced.' : 'Resync failed. Unplug the USB cable and connect it again.', r.ok ? '' : 'bad');
    });

    // ------------------------------------------------------------ overview
    function metric(title, value, sub) {
        const m = node('div', '', 'nmetric');
        const strong = node('strong');
        const parts = String(value).split(' ');
        strong.append(parts[0]);
        if (parts.length > 1) strong.append(node('span', ' ' + parts.slice(1).join(' ')));
        m.append(node('b', title), strong, node('small', sub));
        return m;
    }
    function renderOverview(d) {
        const by = new Map(d.groups.flatMap(g => g.rows).map(r => [r.reg, r]));
        const starts = d.thresholds.map(t => num(t.dm)).join(' / ');
        el('Metrics').replaceChildren(
            metric('Degree minutes', show(by.get(40940)), starts ? 'Start ' + starts : ''),
            metric('Supply BT25', show(by.get(40071)), 'Calculated ' + show(by.get(43009))),
            metric('Outdoor temperature', show(by.get(40004)), 'Average ' + show(by.get(40067))),
            metric('Hot water top', show(by.get(40013)), 'Charging ' + show(by.get(40014))));
        const frag = document.createDocumentFragment();
        for (const g of d.groups) {
            const box = node('div'), table = node('table'), body = node('tbody');
            box.append(node('h4', g.name));
            for (const r of g.rows) {
                const tr = node('tr');
                const name = node('td', r.label);
                name.title = r.reg + ' · ' + r.title;
                const v = node('td', show(r), 'nval nnum');
                if (r.reg === 45001 && r.raw) v.className = 'nbad nnum';
                tr.append(name, v);
                body.append(tr);
            }
            table.append(body);
            box.append(table);
            frag.append(box);
        }
        el('Groups').replaceChildren(frag);
        el('Time').textContent = 'Read at ' + clock(d.time);
    }
    function renderCompressors(d) {
        const chips = d.thresholds.map(t => node('span', `${t.label}: DM ≤ ${num(t.dm)}`, 'ntag'));
        if (d.dm != null) chips.push(node('span', 'Now DM ' + num(d.dm, 1), 'ntag ok'));
        el('Thresholds').replaceChildren(...chips);
        const frag = document.createDocumentFragment();
        for (const c of d.compressors) {
            const tr = node('tr'), name = node('td', c.label);
            name.title = `EP14 ${c.EP14.reg} · EP15 ${c.EP15.reg}`;
            tr.append(name, node('td', show(c.EP14), 'nval'), node('td', show(c.EP15), 'nval'));
            frag.append(tr);
        }
        el('Comp').replaceChildren(frag);
    }
    async function readOverview() {
        if (reading || jobRunning) return;
        reading = true;
        try {
            const d = await call('overview');
            renderOverview(d);
            renderCompressors(d);
        } finally { reading = false; }
    }
    function setAuto(on) {
        el('Auto').checked = on;
        clearInterval(auto);
        auto = on ? setInterval(() => guard(readOverview), 10000) : null;
    }
    el('Read').onclick = () => guard(readOverview);
    el('Auto').onchange = () => { setAuto(el('Auto').checked); if (auto) guard(readOverview); };
    el('Csv').onclick = () => guard(async () => {
        const h = await call('history');
        if (!h.rows.length) throw Error('The history is empty. Read values first.');
        download('NIBE-history.csv', [h.columns, ...h.rows.map(r => [when(r[0]), ...r.slice(1).map(v => v == null ? '' : num(v, 1))])]);
    });

    // ------------------------------------------------------------ settings
    const scaled = (r, raw) => raw == null ? '—' : typeof raw === 'string' ? raw : num(raw / r.factor, decimals(r.factor));
    function settingText(r, raw) {
        if (raw == null || typeof raw === 'string') return scaled(r, raw);
        const t = r.mappings[String(raw)];
        return t ? `${t} (${raw})` : scaled(r, raw) + (r.unit ? ' ' + r.unit : '');
    }
    function renderSettings() {
        const term = el('SetQuery').value.toLowerCase().trim(), changed = el('SetChanged').checked;
        const rows = settingsRows.filter(r => (!changed || (typeof r.raw === 'number' && r.default != null && r.raw !== r.default))
            && (r.reg + ' ' + r.title + ' ' + r.info).toLowerCase().includes(term));
        el('SetCount').textContent = `${rows.length} / ${settingsRows.length}` + (settingsTime ? ' · read at ' + clock(settingsTime) : ' · not read');
        const frag = document.createDocumentFragment();
        for (const r of rows) {
            const tr = node('tr');
            tr.append(node('td', r.reg));
            const name = node('td', r.title);
            if (r.info) name.append(node('small', r.info));
            const val = node('td', settingText(r, r.raw), 'nval');
            if (typeof r.raw === 'number' && r.default != null && r.raw !== r.default) val.append(node('small', 'default ' + settingText(r, r.default)));
            const act = node('td'), b = node('button', 'Change');
            b.dataset.edit = r.reg;
            b.disabled = !writable();
            b.onclick = () => edit(act, r);
            act.append(b);
            tr.append(name, val, node('td', `${scaled(r, r.min)} … ${scaled(r, r.max)} · ${scaled(r, r.default)}`), act);
            frag.append(tr);
        }
        el('SetRows').replaceChildren(frag);
    }
    function edit(cell, r) {
        let input;
        const keys = Object.keys(r.mappings);
        if (keys.length) {
            input = node('select');
            for (const k of keys) input.append(new Option(`${r.mappings[k]} (${k})`, String(Number(k) / r.factor)));
        } else {
            input = node('input');
            input.type = 'number';
            input.step = String(1 / r.factor);
            input.min = String(r.min / r.factor);
            input.max = String(r.max / r.factor);
        }
        if (typeof r.raw === 'number') input.value = String(r.raw / r.factor);
        input.setAttribute('aria-label', 'New value ' + r.reg);
        const ok = node('button', 'Write', 'ndanger'), cancel = node('button', 'Cancel'), box = node('div', '', 'nedit');
        cancel.onclick = renderSettings;
        ok.onclick = () => guard(async () => {
            const value = Number(input.value);
            if (input.value === '' || !Number.isFinite(value)) throw Error('Enter a new value');
            ok.disabled = true;
            try {
                const cur = await call('peek', {reg: r.reg});
                const target = Math.round(value * r.factor);
                if (target === cur.raw) throw Error('The value is already ' + settingText(r, cur.raw));
                if (!confirm(`Write NIBE register ${r.reg}?\n${r.title}\n\nCurrent: ${settingText(r, cur.raw)}\nNew: ${settingText(r, target)}\n\nThe value is read back and recorded in the write log.`)) return;
                const res = await call('write', {reg: r.reg, value, expect: cur.raw});
                r.raw = res.readback;
                note(res.ok ? `Wrote ${r.reg}: ${settingText(r, res.before)} → ${settingText(r, res.readback)}. EEPROM stores ${eeprom(res)}.`
                    : res.readback == null ? `The write to ${r.reg} could not be confirmed (${res.error}). Read the settings before trying again.`
                    : `Readback ${res.readback} differs from the written value ${res.value}. Check the write log.`, res.ok ? '' : 'bad');
                renderSettings();
                guard(loadLog);
            } finally { ok.disabled = false; }
        });
        box.append(input, ok, cancel);
        cell.replaceChildren(box);
        input.focus();
    }
    const eeprom = w => {
        const a = w.eeprom_before?.['40969'], b = w.eeprom_after?.['40969'];
        return a == null || b == null ? '—' : `${a} → ${b}`;
    };
    async function readSettings(fresh) {
        const d = await call('settings', {fresh});
        settingsRows = d.rows;
        settingsTime = d.time;
        renderSettings();
    }
    el('SetRead').onclick = () => guard(async () => { note('Reading settings…'); await readSettings(true); note(''); });
    el('SetQuery').oninput = el('SetChanged').onchange = renderSettings;
    el('Allow').onchange = () => guard(async () => {
        const on = el('Allow').checked;
        if (on && !confirm('Allow writes to the NIBE for 10 minutes?\n\nEach write is confirmed separately and recorded in the write log.')) {
            el('Allow').checked = false;
            return;
        }
        const r = await call('allow', {on});
        dev.writes_enabled = r.writes_enabled;
        renderDevice();
    });

    // ------------------------------------------------------------ snapshots and jobs
    async function loadSnapshots() {
        snapshots = (await call('snapshots')).rows;
        const opts = () => snapshots.map(s => new Option(`${when(s.time)} · ${s.kind}${s.label ? ' · ' + s.label : ''} (${s.count})`, s.id));
        el('SnapA').replaceChildren(...opts());
        el('SnapB').replaceChildren(...opts());
        if (snapshots.length > 1) el('SnapA').value = snapshots[1].id;
        el('Diff').disabled = snapshots.length < 2;
        el('SnapCsv').disabled = !snapshots.length;
    }
    async function pollJob() {
        const s = await call('job');
        el('Progress').max = s.total || 1;
        el('Progress').value = s.done;
        if (s.running) {
            note(`${s.kind === 'discover' ? 'Finding registers' : 'Reading snapshot'} ${s.done} / ${s.total || '…'}`);
            setTimeout(() => guard(pollJob), 700);
            return;
        }
        jobRunning = false;
        el('Progress').hidden = el('Cancel').hidden = true;
        renderDevice();
        if (s.error) return note(s.error, 'bad');
        if (s.kind === 'discover') { note('Search done: ' + s.result + '.'); await loadHidden(); }
        else { note('Snapshot saved.'); await loadSnapshots(); }
    }
    async function startJob(action, data) {
        await call(action, data);
        jobRunning = true;
        el('Progress').hidden = el('Cancel').hidden = false;
        renderDevice();
        await pollJob();
    }
    el('Snap').onclick = () => guard(() => startJob('snapshot', {wide: false, label: el('SnapLabel').value}));
    el('SnapWide').onclick = () => guard(() => startJob('snapshot', {wide: true, label: el('SnapLabel').value}));
    el('Discover').onclick = () => guard(() => startJob('discover'));
    el('Cancel').onclick = () => guard(() => call('cancel'));
    el('Diff').onclick = () => guard(async () => {
        const d = await call('diff', {a: el('SnapA').value, b: el('SnapB').value});
        el('DiffCount').textContent = d.rows.length + ' changed';
        const frag = document.createDocumentFragment();
        for (const r of d.rows) {
            const tr = node('tr'), name = node('td', r.title);
            if (r.hidden) name.append(node('small', 'hidden register'));
            tr.append(node('td', r.reg), name, node('td', show(r.a), 'nval'), node('td', show(r.b), 'nval'));
            frag.append(tr);
        }
        el('DiffRows').replaceChildren(frag);
    });
    el('SnapCsv').onclick = () => guard(async () => {
        const s = await call('snapshot-rows', {id: el('SnapA').value});
        download(`NIBE-${s.id}.csv`, [['Register', 'Name', 'Raw value', 'Value', 'Unit', 'Text', 'Hidden'],
            ...s.rows.map(r => [r.reg, r.title, r.raw, r.value == null ? '' : num(r.value, r.decimals || 0), r.unit, r.text ?? '', r.hidden ? 'yes' : ''])]);
    });

    // ------------------------------------------------------------ research
    function renderHidden() {
        const term = el('HidQuery').value.toLowerCase().trim(), named = el('HidNamed').checked, nonzero = el('HidNonzero').checked;
        const rows = hiddenRows.filter(r => (!named || r.known || r.candidates.length) && (!nonzero || (r.raw !== 0 && r.raw !== '0'))
            && (r.reg + ' ' + r.known + ' ' + r.candidates.join(' ')).toLowerCase().includes(term));
        el('HidCount').textContent = `${rows.length} / ${hiddenRows.length}`;
        const frag = document.createDocumentFragment();
        for (const r of rows.slice(0, 2000)) {
            const tr = node('tr'), names = node('td', r.known || '');
            for (const c of r.candidates) names.append(node('small', c));
            tr.append(node('td', r.reg), node('td', r.raw, 'nval'), names);
            frag.append(tr);
        }
        el('HidRows').replaceChildren(frag);
    }
    async function loadHidden() {
        const d = await call('hidden');
        hiddenRows = d.rows;
        el('HidCount').textContent = '';
        if (d.time) note(`Search ${when(d.time)}: ${d.total} registers, ${d.rows.length} of them not in the NIBE table.`);
        renderHidden();
    }
    el('HidQuery').oninput = el('HidNamed').onchange = el('HidNonzero').onchange = renderHidden;

    // ------------------------------------------------------------ write log
    async function loadLog() {
        const rows = (await call('writes')).rows;
        const frag = document.createDocumentFragment();
        for (const w of rows) {
            const tr = node('tr'), f = w.factor || 1, d = decimals(f);
            const reg = node('td', `${w.reg} · ${w.title}`);
            if (w.undo_of) reg.append(node('small', 'undo of ' + w.undo_of));
            const lost = w.readback == null;
            const back = node('td', lost ? 'not confirmed' : num(w.readback / f, d), w.ok ? 'nval' : 'nbad');
            const act = node('td');
            if (w.ok || lost) {
                const b = node('button', 'Undo');
                b.onclick = () => guard(async () => {
                    if (!writable()) throw Error('Allow writes first on the Settings tab.');
                    if (!confirm(`Restore register ${w.reg} to ${num(w.before / f, d)}?`)) return;
                    const res = await call('undo', {id: w.id});
                    note(res.ok ? `Restored ${w.reg} → ${num(res.readback / f, d)}.`
                        : 'Undo was sent, but the register was not confirmed. Check the write log.', res.ok ? '' : 'bad');
                    await loadLog();
                });
                act.append(b);
            }
            tr.append(node('td', when(w.time)), reg, node('td', `${num(w.before / f, d)} → ${num(w.value / f, d)} ${w.unit || ''}`),
                back, node('td', eeprom(w)), act);
            frag.append(tr);
        }
        el('LogRows').replaceChildren(frag);
    }
    el('LogRefresh').onclick = () => guard(loadLog);

    // ------------------------------------------------------------ tabs
    for (const b of root.querySelectorAll('[data-ntab]')) {
        b.onclick = () => {
            for (const x of root.querySelectorAll('[data-ntab]')) x.setAttribute('aria-selected', String(x === b));
            for (const p of root.querySelectorAll('[data-npane]')) p.hidden = p.dataset.npane !== b.dataset.ntab;
            const tab = b.dataset.ntab;
            if (tab === 'settings' && !settingsRows.length) guard(() => readSettings(false));
            if (tab === 'snapshots') guard(loadSnapshots);
            if (tab === 'research' && !hiddenRows.length) guard(loadHidden);
            if (tab === 'log') guard(loadLog);
        };
    }
    renderDevice();
    guard(refreshDevice);
})();
