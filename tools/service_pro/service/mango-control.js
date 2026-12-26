'use strict';
// Mango R290 control: the adaptive compressor controller (Home Assistant mango_adaptive)
// and guarded access to all pump parameters (mango_tuya_local) through the owner's HA.
(() => {
    const $ = id => document.getElementById(id);
    const call = (action, body = {}) => api('/api/mango-control/' + action, body);
    const esc = s => String(s ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;');
    let ents = {}, params = [], confirmWord = 'PROTECTION', timer = null, busy = false, editing = null;

    const st = id => ents[id]?.state;
    const at = (id, k) => ents[id]?.attributes?.[k];
    const num = (id, u = '') => { const v = Number(st(id)); return Number.isFinite(v) ? v.toLocaleString('en-GB', { maximumFractionDigits: 2 }) + (u ? ' ' + u : '') : '—'; };
    const msg = (t, bad) => { $('mcMsg').textContent = t; $('mcMsg').classList.toggle('mc-bad', !!bad); };

    async function run(fn) {
        if (busy) { msg('The previous action is still running.', true); return; }
        busy = true;
        try { await fn(); } catch (e) { msg(e.message, true); } finally { busy = false; }
    }

    // ---- connection ----------------------------------------------------------------------
    async function init() {
        const c = await call('config');
        $('mcUrl').value = c.url || '';
        chip(c.connected);
        if (c.connected) { await refresh(); await loadParams(); start(); }
    }
    function chip(on) { $('mcChip').textContent = on ? 'Home Assistant' : 'Not connected'; $('mcBody').hidden = !on; }
    function start() { clearInterval(timer); timer = setInterval(() => { if (!document.querySelector('[data-workspace=mango]')?.hidden) refresh(false).catch(() => {}); }, 15000); }

    // ---- controller ----------------------------------------------------------------------
    async function refresh(force = true) {
        ents = (await call('status')).entities;
        drawController(force);
    }
    function drawController(force) {
        // The timer must not replace a field or a list that is being used.
        const free = id => force || !$(id).contains(document.activeElement);
        const s = 'sensor.mango_adaptive_status';
        $('mcState').textContent = `${st(s) ?? '—'} · ${st('select.mango_adaptive_mode') ?? '—'}`;
        $('mcWrites').textContent = at(s, 'writes_approved') ? 'Writes approved' : 'Writes not approved (simulating)';
        $('mcGates').textContent = (at(s, 'gates') || []).join('; ') || 'none';
        $('mcReason').textContent = at('sensor.mango_adaptive_reason', 'full') || st('sensor.mango_adaptive_reason') || '';
        $('mcHeartbeat').textContent = at(s, 'heartbeat') || '—';
        const cards = [
            ['Return water', num('sensor.lampopumppu_paluuvesi', '°C')], ['Target', num('number.mango_adaptive_target_return', '°C')],
            ['Outdoor (module)', num('sensor.hp_module_ambient_temperature', '°C')], ['Requested RPS', num('sensor.hp_compressor_target_speed')],
            ['Ceiling now', num('sensor.mango_adaptive_ceiling_now')], ['Ceiling target', num('sensor.mango_adaptive_ceiling_target')],
            ['Inverter power', num('sensor.invt_pout_power', 'kW')], ['Heat output', num('sensor.hp_lampoteho_laskettu_3', 'kW')],
            ['COP', num('sensor.hp_cop_invt_power')], ['Hunting index', num('sensor.mango_adaptive_hunting_index')],
            ['Demand', num('sensor.mango_adaptive_demand', 'kW')], ['Cells modified', st('sensor.mango_adaptive_table') ?? '—'],
        ];
        $('mcCards').innerHTML = cards.map(([k, v]) => `<div class="mc-card"><span>${esc(k)}</span><b>${esc(v)}</b></div>`).join('');
        // controls
        const mode = 'select.mango_adaptive_mode';
        if (free('mcMode')) $('mcMode').innerHTML = (at(mode, 'options') || []).map(o => `<option ${o === st(mode) ? 'selected' : ''}>${esc(o)}</option>`).join('');
        const sw = Object.keys(ents).filter(k => k.startsWith('switch.mango_adaptive_')).sort();
        if (free('mcSwitches')) $('mcSwitches').innerHTML = sw.map(k => `<label class="mc-sw"><input type="checkbox" data-sw="${esc(k)}" ${st(k) === 'on' ? 'checked' : ''}>${esc((at(k, 'friendly_name') || k).replace('Mango Adaptive ', ''))}</label>`).join('');
        const nums = Object.keys(ents).filter(k => k.startsWith('number.mango_adaptive_')).sort();
        if (free('mcNumbers')) $('mcNumbers').innerHTML = nums.map(k => `<label class="mc-num">${esc((at(k, 'friendly_name') || k).replace('Mango Adaptive ', ''))}<span><input data-num="${esc(k)}" value="${esc(st(k))}" inputmode="decimal"> ${esc(at(k, 'unit_of_measurement') || '')}</span></label>`).join('');
        const log = at('sensor.mango_adaptive_write_history', 'entries') || [];
        $('mcLog').innerHTML = log.slice(0, 12).map(e => `<div class="mc-row"><span>${esc(e.time)} · ${esc(e.kind)}</span><span>${esc(e.cell || JSON.stringify(e.cells || ''))} ${e.old !== undefined ? esc(e.old) + ' → ' + esc(e.new) : ''}</span></div>`).join('') || '<p class="mc-help">No writes yet.</p>';
    }

    // ---- parameters ----------------------------------------------------------------------
    async function loadParams() {
        const r = await call('params');
        params = r.params; confirmWord = r.confirm_word;
        const secs = [...new Set(params.map(p => p.section))];
        const cur = $('mcSection').value;
        $('mcSection').innerHTML = '<option value="">All sections</option>' + secs.map(s => `<option ${s === cur ? 'selected' : ''}>${esc(s)}</option>`).join('');
        drawParams();
        await journal();
    }
    function drawParams() {
        const sec = $('mcSection').value, q = $('mcSearch').value.trim().toLowerCase();
        const rows = params.filter(p => (!sec || p.section === sec) && (!q || (p.name + ' ' + p.id + ' ' + p.description).toLowerCase().includes(q)));
        $('mcCount').textContent = `${rows.length} / ${params.length} parameters`;
        $('mcParams').innerHTML = rows.slice(0, 400).map(p => `<tr${p.protected ? ' class="mc-prot"' : ''}>
<td><b>${esc(p.name)}</b>${p.protected ? ' <span class="mc-tag">protection</span>' : ''}<div class="mc-help">${esc(p.id)} · ${esc(p.description)}</div></td>
<td class="mc-v">${esc(p.value)}</td><td class="mc-help">${esc(p.min)} … ${esc(p.max)}</td>
<td>${editing === p.entity ? `<input id="mcEditVal" value="${esc(p.value)}" style="width:80px;margin:0">${p.protected ? `<input id="mcEditConfirm" placeholder="type ${esc(confirmWord)}" style="width:130px;margin:0">` : ''}<button data-save="${esc(p.entity)}" class="primary" style="width:auto;margin:0">Write</button><button data-cancel style="width:auto;margin:0">Cancel</button>`
            : `<button data-edit="${esc(p.entity)}" style="width:auto;margin:0" ${p.min === p.max ? 'disabled' : ''}>Change</button>`}</td></tr>`).join('');
    }
    async function journal() {
        const r = await call('journal');
        const done = r.journal.filter(e => e.kind === 'write');
        const label = { pending: 'not confirmed', unconfirmed: 'not confirmed' };
        $('mcJournal').innerHTML = done.slice(0, 40).map(e => `<div class="mc-row"><span>${new Date(e.t * 1000).toLocaleString('en-GB')} · <b>${esc(e.name)}</b> ${esc(e.old)} → ${esc(e.new)} · ${esc(label[e.result] || e.result)}${e.undo_of ? ' (undo)' : ''}</span>${e.result !== 'failed' && !e.undo_of ? `<button data-undo="${esc(e.id)}" data-prot="${e.protected ? 1 : ''}" style="width:auto;margin:0">Undo</button>` : ''}</div>`).join('') || '<p class="mc-help">No parameter changes from Studio yet.</p>';
    }

    // ---- events --------------------------------------------------------------------------
    document.addEventListener('click', ev => {
        const t = ev.target;
        if (!t.closest('[data-workspace=mango]')) return;
        if (t.id === 'mcConnect') run(async () => {
            const r = await call('connect', { url: $('mcUrl').value, token: $('mcToken').value, remember: $('mcRemember').checked });
            $('mcToken').value = ''; msg(r.message); chip(true); await refresh(); await loadParams(); start();
        });
        else if (t.id === 'mcForget') run(async () => { const r = await call('forget'); msg(r.message); chip(false); });
        else if (t.id === 'mcRefresh') run(async () => { await refresh(); await loadParams(); msg('Updated'); });
        else if (t.id === 'mcBackup') run(async () => msg((await call('backup')).message));
        else if (t.dataset.btn) run(async () => {
            if (t.dataset.btn.endsWith('restore_originals') && !confirm('Put the original frequency table back and switch the controller to MONITOR ONLY?')) return;
            msg((await call('control', { entity: t.dataset.btn })).message); await refresh();
        });
        else if (t.dataset.edit) { editing = t.dataset.edit; drawParams(); $('mcEditVal')?.focus(); }
        else if (t.dataset.cancel !== undefined) { editing = null; drawParams(); }
        else if (t.dataset.save) run(async () => {
            msg('Writing… waiting for the pump to report the new value (up to 45 s)');
            const seen = params.find(p => p.entity === t.dataset.save)?.value;
            const r = await call('write', { entity: t.dataset.save, value: $('mcEditVal').value, expected: seen, confirm: $('mcEditConfirm')?.value });
            msg(r.message, r.result !== 'verified' && r.result !== 'unchanged'); editing = null; await loadParams();
        });
        else if (t.dataset.undo) run(async () => {
            let c;
            if (t.dataset.prot) { c = prompt(`Protection-related parameter: type ${confirmWord} to undo`); if (c === null) return; }
            msg('Undoing…');
            const r = await call('undo', { id: t.dataset.undo, confirm: c });
            msg(r.message, r.result !== 'verified' && r.result !== 'unchanged'); await loadParams();
        });
    });
    document.addEventListener('change', ev => {
        const t = ev.target;
        if (!t.closest('[data-workspace=mango]')) return;
        // The control already shows the new choice. Draw the real state again if it was not sent or failed.
        const control = async body => {
            const waiting = busy;
            await run(async () => {
                try { msg((await call('control', body)).message); } finally { await refresh().catch(() => drawController(true)); }
            });
            if (waiting) drawController(true);
        };
        if (t.id === 'mcMode') control({ entity: 'select.mango_adaptive_mode', option: t.value });
        else if (t.dataset.sw) control({ entity: t.dataset.sw, on: t.checked });
        else if (t.dataset.num) control({ entity: t.dataset.num, value: t.value });
        else if (t.id === 'mcSection') drawParams();
    });
    document.addEventListener('input', ev => { if (ev.target.id === 'mcSearch') drawParams(); });
    document.addEventListener('DOMContentLoaded', () => init().catch(e => msg(e.message, true)));
    if (document.readyState !== 'loading') init().catch(e => msg(e.message, true));
})();
