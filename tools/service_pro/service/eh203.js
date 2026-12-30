'use strict';
// Ouman EH-203 over RS-232: the controller's front panel (shared EH203Display from
// eh203-lcd.js), guarded setting changes and the change journal. Studio runs the
// OpenHVAC EH-203 panel as a child process; this page talks to it via /api/eh203/*.
(() => {
    const $ = id => document.getElementById(id);
    const call = (action, body = {}) => api('/api/eh203/' + action, body);
    const esc = s => String(s ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;');
    let live = { running: false }, failed = false, busy = false, polling = null, last = '', rows = '';

    const NAMES = {
        l1_room_setpoint: 'H1 room temperature', l2_room_setpoint: 'H2 room temperature', dhw_setpoint: 'Hot water temperature',
        l1_night_reduction: 'H1 temperature drop', l2_night_reduction: 'H2 temperature drop',
        l1_supply_min: 'H1 minimum supply', l2_supply_min: 'H2 minimum supply',
        l1_supply_max: 'H1 maximum supply', l2_supply_max: 'H2 maximum supply',
        l1_parallel_shift: 'H1 parallel shift', l2_parallel_shift: 'H2 parallel shift',
    };
    const curveName = key => {
        const m = key.match(/^l([12])_curve_y(\d)$/);
        if (!m) return null;
        const five = field(`l${m[1]}_curve_type`) === '0';
        const x = { 1: -20, 5: 20, 3: five ? Number(field(`l${m[1]}_curve_x3`)) : 0,
                    2: Number(field(`l${m[1]}_curve_x2`)), 4: Number(field(`l${m[1]}_curve_x4`)) }[m[2]];
        if (!five && (m[2] === '2' || m[2] === '4')) return null;  // not used by a 3-point curve
        return `H${m[1]} curve at ${x > 0 ? '+' : ''}${x} °C`;
    };
    const nice = key => NAMES[key] || curveName(key) || key;
    const view = () => live.view || null;
    const writes = () => live.writes || { enabled: false, fields: {}, journal: [] };
    const writable = key => writes().enabled && writes().fields[key]?.supported !== false && !!writes().fields[key] && fresh() && !failed && !live.needs_poll;
    const field = key => view()?.fields?.find(f => f.key === key)?.value;
    const fresh = () => !!(live.running && view() && !live.error && !live.paused && Date.now() - Date.parse(view().time) < 55000);
    const badge = () => !live.running ? 'Off' : fresh() ? 'RS-232' : live.paused ? 'Paused' : 'Waiting';

    async function writeValue(body) {
        busy = true;
        try {
            const e = await call('write', body);
            message(e.result === 'verified' ? `${nice(e.key)}: ${e.old} → ${e.new}, read back and verified.`
                : e.result === 'not_applied' ? `${nice(e.key)}: the controller kept ${e.old}.`
                : e.result === 'unknown' ? `${nice(e.key)}: the write was sent, but it could not be read back. Check the controller.`
                : `${nice(e.key)}: the readback did not match. Check the controller.`, e.result === 'verified');
            return e;
        } catch (err) {
            message(err.message);
            err.refused = true;
            throw err;
        } finally { busy = false; }
    }
    const display = EH203Display({
        view, live: () => live, writes, writable, write: writeValue,
        refresh: () => poll(true), render: () => render(true), badge, fresh,
    });

    function message(text, ok) {
        const m = $('e3Msg');
        m.textContent = text || '';
        m.style.color = ok ? 'var(--cyan)' : 'var(--orange)';
    }

    function render(force) {
        const sig = JSON.stringify([live, display.sig(), failed]);
        if (!force && sig === last) return;
        last = sig;
        const v = view();
        $('e3Chip').textContent = !live.running ? 'Not connected'
            : failed ? 'Studio service offline'
            : fresh() ? `Connected · ${v.device.model} ${v.device.firmware}`
            : live.error ? live.error : live.progress ? `Reading ${live.progress.join(' / ')}` : 'Waiting for the controller';
        $('e3Chip').classList.toggle('ok', fresh());
        $('e3Connect').hidden = live.running;
        $('e3Disconnect').hidden = !live.running;
        $('e3Read').hidden = !live.running;
        $('e3Port').disabled = $('e3Ports').disabled = $('e3Writes').disabled = live.running || busy;
        if (live.running) $('e3Writes').checked = !!writes().enabled;
        // Reuse Studio's reader and write journal. Never launch a second serial session here.
        const panel = $('e3Full');
        panel.hidden = !live.running || !Number.isInteger(live.panel_port) || failed;
        if (!panel.hidden) panel.href = `http://127.0.0.1:${live.panel_port}/`;
        else panel.removeAttribute('href');
        $('e3Panel').innerHTML = display.html();
        $('e3Side').hidden = !v;
        if (!v) return;
        // Measurements
        const P = v.points, sensors = [['Outdoor', 'outdoor'], ['H1 supply', 'l1_supply'], ['H1 room', 'l1_room'], ['H1 return', 'l1_return'],
            ['H2 supply', 'l2_supply'], ['Hot water supply', 'dhw_supply'], ['Hot water circulation', 'dhw_return'],
            ['Meas. 6', 't6'], ['Meas. 9', 't9'], ['Meas. 10', 't10'], ['Meas. 11', 't11']];
        $('e3Meas').innerHTML = sensors.filter(([, k]) => P[k]?.value != null)
            .map(([n, k]) => `<div class="e3-row"><span>${n}</span><b>${esc(P[k].value)} °C</b></div>`).join('')
            + ['l1', 'l2', 'dhw'].map((k, i) => P[k + '_valve_command']?.value == null ? ''
                : `<div class="e3-row"><span>Actuator ${['H1', 'H2', 'HW'][i]}</span><b>${P[k + '_valve_command'].value} %</b></div>`).join('')
            || '<p class="muted">No sensors connected.</p>';
        // Settings. The rows are rebuilt only when the list changes, so a value being typed stays.
        const rank = k => { const i = ['l1_room_setpoint', 'l1_night_reduction', 'l1_supply_min', 'l1_supply_max', 'l1_parallel_shift',
            'l2_room_setpoint', 'l2_night_reduction', 'l2_supply_min', 'l2_supply_max', 'l2_parallel_shift', 'dhw_setpoint'].indexOf(k);
            return i < 0 ? 100 + (k.startsWith('l2') ? 10 : 0) + Number(k.slice(-1)) : i; };
        const order = Object.keys(writes().fields).filter(k => field(k) != null && nice(k) !== k).sort((a, b) => rank(a) - rank(b));
        const list = $('e3Settings'), shape = JSON.stringify(order.map(k => [k, nice(k), writable(k), writes().fields[k]]));
        if (shape !== rows) {
            rows = shape;
            list.innerHTML = order.map(k => {
                const f = writes().fields[k];
                const control = writable(k)
                    ? `<input type="number" data-e3key="${k}" min="${f.min}" max="${f.max}" step="${f.step}">
                       <button class="e3-save" data-e3write="${k}">Write</button>`
                    : '<span class="muted">Read only</span>';
                return `<div class="e3-row"><span>${esc(nice(k))}<small>${f.min}…${f.max} ${esc(f.unit)}</small></span>
                    <span class="e3-edit"><b data-e3value="${k}"></b>${control}</span></div>`;
            }).join('');
        }
        for (const k of order) {
            const input = list.querySelector(`[data-e3key="${k}"]`);
            list.querySelector(`[data-e3value="${k}"]`).textContent = `${field(k)} ${writes().fields[k].unit}`;
            if (!input) continue;
            const typed = input.value !== input.defaultValue;
            input.defaultValue = field(k);
            if (!typed) input.value = field(k);
        }
        $('e3WriteNote').textContent = writes().enabled
            ? 'Each write reads the block twice, checks the value is still the one shown, sends the block once and reads it back twice.'
            : 'Setting changes are off. Disconnect, tick “Allow setting changes” and connect again.';
        // Journal, newest first
        const changes = writes().journal || [];
        const undone = new Set(changes.filter(e => e.undo_of && e.result === 'verified').map(e => e.undo_of));
        const names = { verified: 'Verified', not_applied: 'Not applied', mismatch: 'Readback differs', unknown: 'Unknown' };
        $('e3Journal').innerHTML = changes.length ? changes.map(e => `<div class="e3-row"><span>${esc(e.time.slice(11, 19))} · ${esc(nice(e.key))}${e.undo_of ? ` <small>(undo of #${e.undo_of})</small>` : ''}</span>
            <span class="e3-edit">${esc(e.old)} → ${esc(e.new)} ${esc(e.unit)} · <span class="${e.result === 'verified' ? 'e3-ok' : 'e3-bad'}">${names[e.result] || esc(e.result)}</span>
            ${!e.action && e.result === 'verified' && !e.undo_of && !undone.has(e.n) && writable(e.key) && e.generation === live.generation ? `<button data-e3undo="${e.n}">Undo</button>` : ''}</span></div>`).join('')
            : '<p class="muted">No changes yet.</p>';
    }

    async function poll(force) {
        try {
            live = await call('state');
            failed = false;
        } catch (err) { failed = true; }
        if (!live.running && polling) { clearInterval(polling); polling = null; $('e3Writes').checked = false; }
        render(force);
    }
    function startPolling() { if (!polling) polling = setInterval(poll, 2000); }

    async function ports() {
        const d = await call('ports');
        const sel = $('e3Port'), current = sel.value || d.serial;
        sel.innerHTML = d.ports.map(p => `<option value="${esc(p.device)}">${esc(p.device)}${p.description ? ' · ' + esc(p.description) : ''}</option>`).join('')
            || '<option value="">No serial ports found</option>';
        const guess = d.ports.find(p => p.device === current) || d.ports.find(p => /usbserial|FT232|FTDI/i.test(p.device + p.description));
        if (guess) sel.value = guess.device;
        if (sel.value !== current && !live.running) $('e3Writes').checked = false;
        if (d.running) { startPolling(); poll(true); }
    }

    function guard(fn) {
        return async (...a) => { if (busy) return; busy = true; render(true); try { await fn(...a); } catch (e) { message(e.message); } finally { busy = false; render(true); } };
    }
    $('e3Port').addEventListener('change', () => { $('e3Writes').checked = false; });
    $('e3Ports').onclick = guard(ports);
    $('e3Connect').onclick = guard(async () => {
        if (!$('e3Port').value) throw Error('Select the serial port of the EH-203 adapter');
        message('Starting… the first full read takes about 20 seconds.', true);
        live = await call('start', { port: $('e3Port').value, writes: $('e3Writes').checked });
        display.reset();
        startPolling();
    });
    $('e3Disconnect').onclick = guard(async () => { live = await call('stop'); $('e3Writes').checked = false; message('Disconnected. The serial port is free.', true); });
    $('e3Read').onclick = guard(async () => { await call('refresh'); message('Reading all values again…', true); });

    const root = document.querySelector('[data-workspace="eh203"]');
    root.addEventListener('click', ev => {
        const b = ev.target.closest('button');
        if (!b) return;
        if (b.dataset.cmd) return display.key(b.dataset.cmd);
        if (b.dataset.e3write) {
            const key = b.dataset.e3write, input = root.querySelector(`[data-e3key="${key}"]`);
            const item = view().fields.find(f => f.key === key);
            if (input.value === '' || Number(input.value) === Number(item.value)) return message('Enter a new value first.');
            if (!writable(key) || !window.confirm(`${nice(key)} · ${item.value} → ${input.value}\nWrite to controller?`)) return;
            return guard(async () => { await writeValue({ key, value: input.value, expected: item.raw, generation: live.generation }); await poll(true); })();
        }
        if (b.dataset.e3undo && window.confirm("Restore the previous controller value?")) return guard(async () => {
            const e = await call('undo', { n: Number(b.dataset.e3undo) });
            message(e.result === 'verified' ? `Undone: ${nice(e.key)} is ${e.new} again.` : 'Undo was not verified. Check the controller.', e.result === 'verified');
            await poll(true);
        })();
    });
    document.addEventListener('keydown', ev => {
        if (root.hidden || ev.altKey || ev.metaKey || ev.ctrlKey || ['INPUT', 'SELECT', 'TEXTAREA'].includes(ev.target.tagName)) return;
        const cmd = EH203Display.keyFor(ev);
        if (cmd && view() && !(ev.key === 'Enter' && ev.target.tagName === 'BUTTON')) { ev.preventDefault(); display.key(cmd); }
    });
    ports().catch(e => message(e.message));
    render(true);
})();
