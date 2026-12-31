"use strict";
// The shared emergency console owns the LCD, editors, graphs, keyboard and polling.
// Studio adds the USB adapter chooser and binds every operation to the displayed session.
window.EH203Studio = (() => {
  const element = id => document.getElementById(id);
  const token = document.querySelector('meta[name="studio-token"]').content;
  const cable = element("cable"), port = element("e3Port"), allow = element("e3Writes");
  const connectButton = element("e3Connect"), info = element("cableInfo");
  let changing = false, discovering = false, current = {};

  async function call(action, body = {}) {
    const response = await fetch("/api/eh203/" + action, {
      method: "POST", headers: {"X-OpenHVAC-Token": token, "Content-Type": "application/json"},
      body: JSON.stringify(body)
    });
    const data = await response.json();
    if (!response.ok) throw Error(data.error || "Paikallinen palvelu ei vastaa.");
    return data;
  }

  function request(action, body, state) {
    if (action === "state") return call("open");
    if (changing) throw Error("Session changed");
    return call(action, {...body, session: state.session, generation: state.generation,
      revision: state.revision, confirm: action === "write" || action === "undo"});
  }

  function changed() {
    cable.close();
    allow.checked = false;
    port.replaceChildren();
    window.scrollTo(0, 0);
  }

  function updateToolbar(state, offline, editing) {
    current = state;
    const demo = state.demo, active = state.running && !demo;
    const disabled = changing || offline || editing;
    element("e3Reset").hidden = element("e3Cable").hidden = !demo;
    element("e3Disconnect").hidden = !active;
    for (const id of ["e3Reset", "e3Cable", "e3Disconnect"]) element(id).disabled = disabled;
    if (!active) element("pause").hidden = element("refresh").hidden = true;
    if (changing || offline) element("pause").disabled = element("refresh").disabled = true;
    element("mode").textContent = offline ? "Tarkista paikallinen palvelu" : demo ? "Ei laiteyhteyttä"
      : state.writes?.enabled ? "Muutokset sallittu" : "Vain luku";
    element("portName").textContent = state.serial || "";
    element("stamp").hidden = !active || !state.view;
    element("source").textContent = "Ouman EH-203" + (state.view ? "  /  " + state.view.device.firmware : "")
      + (active ? "  ·  RS-232" : "");
    connectButton.disabled = disabled || !demo || discovering || !port.value;
  }

  async function adapters() {
    if (discovering || changing) return;
    discovering = true;
    allow.checked = false;
    const previous = port.value, session = current.session;
    element("e3Ports").disabled = port.disabled = connectButton.disabled = true;
    port.replaceChildren(new Option("Haetaan…", ""));
    info.textContent = "";
    try {
      const result = await call("ports");
      if (session !== current.session || !cable.open) return;
      port.replaceChildren(new Option(result.ports.length ? "Valitse sarjaportti" : "Ei sarjaportteja", ""));
      for (const item of result.ports) {
        const label = item.device + (item.description ? " · " + item.description : "");
        port.add(new Option(label, item.device));
      }
      const match = result.ports.find(item => item.device === previous);
      const usb = result.ports.filter(item => /usbserial|FT232|FTDI/i.test(item.device + item.description));
      if (match || usb.length === 1) port.value = (match || usb[0]).device;
      if (!result.ports.length) info.textContent = "Kytke USB-sovitin ja hae portit uudelleen.";
    } catch {
      port.replaceChildren(new Option("Porttihaku epäonnistui", ""));
      info.textContent = "Tarkista USB-sovitin ja yritä uudelleen.";
    } finally {
      discovering = false;
      element("e3Ports").disabled = port.disabled = false;
      connectButton.disabled = !port.value;
    }
  }

  async function change(action, options = {}) {
    if (changing || busy || failed || !current.session || element("edit").open) return;
    changing = true;
    const session = current.session;
    // Invalidate any earlier poll before switching sources.
    ++seq;
    busy = true;
    port.disabled = allow.disabled = connectButton.disabled = element("e3Cancel").disabled = element("e3Ports").disabled = true;
    if (action === "start") info.textContent = "Avataan sarjaporttia…";
    document.querySelector("main").inert = true;
    updateToolbar(current, false, true);
    let error = "";
    try {
      await call(action, {session, ...options});
    } catch (e) {
      error = /changed|disconnect/i.test(e.message) ? "Istunto vaihtui. Tarkista yhteys uudelleen."
        : "Yhteyden vaihto epäonnistui. Tarkista portti ja paikallinen palvelu.";
    } finally {
      allow.checked = false;
      port.disabled = allow.disabled = element("e3Cancel").disabled = element("e3Ports").disabled = false;
      await refresh();
      changing = busy = false;
      document.querySelector("main").inert = false;
      // The panel renders once more after its controls are enabled.
      render(true);
    }
    if (error) {
      if (cable.open) info.textContent = error;
      else notify(error, true);
    }
  }

  element("e3Cable").onclick = () => {
    allow.checked = false;
    cable.showModal();
    adapters();
  };
  element("e3Ports").onclick = adapters;
  element("e3Cancel").onclick = () => cable.close();
  cable.oncancel = event => { if (changing) event.preventDefault(); };
  port.onchange = () => { allow.checked = false; connectButton.disabled = !port.value; };
  connectButton.onclick = () => {
    if (port.value && !discovering) change("start", {port: port.value, writes: allow.checked});
  };
  element("e3Disconnect").onclick = () => change("stop");
  element("e3Reset").onclick = () => {
    if (window.confirm("Nollataanko harjoituksen asetukset ja muutosloki?")) change("reset");
  };

  function adjust(key, direction) {
    if (!editable(key)) return;
    const value = Number((Number(field(key)) + direction * cfg[key].step).toFixed(3));
    openEditor(key, {value, review: true});
  }
  function heating(circuit) {
    const title = circuit.toUpperCase(), key = circuit + "_room_setpoint", limits = cfg[key];
    const room = circuit === "l1" ? "l1_room" : "l2_room_bus";
    if (!limits || field(key) == null) return "";
    function jump(k, label, cls = "") {
      return `<button class="${cls}" data-edit="${k}" ${editable(k) ? "" : "disabled"}>${esc(label)} <span aria-hidden="true">›</span></button>`;
    }
    function step(direction) {
      const next = Number(field(key)) + limits.step * direction;
      const enabled = editable(key) && next >= limits.min && next <= limits.max;
      const action = direction > 0 ? "Nosta" : "Laske";
      return `<button class="adjust" data-room="${key}" data-direction="${direction}" aria-label="${title} · ${action} huonetavoitetta"
        ${enabled ? "" : "disabled"}>${direction > 0 ? "+" : "−"}</button>`;
    }
    const night = circuit + "_night_reduction", shift = circuit + "_parallel_shift", mode = circuit + "_mode";
    return `<section class="zone ${circuit}">
      <div class="spread"><h3><span>${title}</span>Huonetavoite</h3>${jump(mode, fmt(mode), "mode")}</div>
      <div class="temperature">
        <div class="dial">${step(-1)}<button class="target" data-edit="${key}" aria-label="${title} · Huonetavoite ${esc(fmt(key))}"
          ${editable(key) ? "" : "disabled"}>${n(field(key), 1)}<sup>°C</sup></button>${step(1)}</div>
        <div class="values"><div>${v.routes?.[room] || room === "l2_room_bus" ? "Huone · väylä" : "Huone"} <b>${measure(room)}</b></div>
          <div>Menotavoite <b>${measure(circuit + "_target")}</b></div></div>
      </div>
      <div class="aux">${jump(night, "Yöpudotus " + fmt(night))}${jump(shift, "Suuntaissiirto " + fmt(shift))}</div>
    </section>`;
  }
  function overview() {
    const water = live.water_lock ? '<span class="locked">Säätö lukittu</span>' :
      `<button class="sub" data-edit="dhw_setpoint" ${editable("dhw_setpoint") ? "" : "disabled"}>${esc(fmt("dhw_setpoint"))} ›</button>`;
    const quick = box("", `<div class="spread"><h2>Pikasäädöt</h2>${go(2,"Kaikki asetukset")}</div>
      ${heating("l1")}${heating("l2")}<div class="spread water"><b>LV · Käyttövesi</b>${water}</div>`, "quick");
    const note = live.demo ? "Harjoitustilassa mittaukset ovat esimerkkitietoja. Muutokset koskevat vain tätä harjoitusta."
      : "Väylän huonelukema voi olla vanha. Näyttö muodostetaan luetuista arvoista. Paneeli ei valvo eikä kuittaa hälytyksiä.";
    return `<div class="hero">${front()}${quick}</div>
      <div class="meters">${["outdoor","l1_supply","l2_supply","dhw_supply"].map(meter).join("")}</div>
      <p class="footnote">${note}</p>`;
  }
  return {request, render: updateToolbar, changed, overview, adjust};
})();
