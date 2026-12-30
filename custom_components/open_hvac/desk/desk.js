/* The same web component runs inside Home Assistant and in the offline field report. */
(() => {
"use strict";
const css = `
:host {
  --ink:#152d39; --dim:#506575; --line:#dae3e7; --teal:#08685e; --pale:#e5f5ee;
  --warn:#964300; --warnbg:#fff1dc; --bg:#f3f6f7;
  display:block; height:100%; overflow:auto; background:var(--bg); color:var(--ink);
  font:14px/1.48 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;
  font-variant-numeric:tabular-nums; color-scheme:light; container-type:inline-size;
}
* { box-sizing:border-box }
[hidden] { display:none!important }
button,input,select { color:inherit; font:inherit; border:1px solid #c9d6db; border-radius:8px;
  padding:9px 13px; background:white; min-height:40px }
button { cursor:pointer; font-weight:580; display:inline-flex; gap:8px; align-items:center;
  justify-content:center; transition:background .12s }
button:disabled { opacity:.53; cursor:default }
button:hover:not(:disabled) { background:#e9f1f3 }
:focus-visible { outline:3px solid #24a79b; outline-offset:2px }
.primary { color:white; background:var(--teal); border-color:var(--teal) }
.primary:hover:not(:disabled) { background:#044f46 }
svg { flex-shrink:0; vertical-align:middle }
h1,h2,h3,p { margin:0 }
h1 { font-size:clamp(25px,3cqw,34px); letter-spacing:-.04em; font-weight:670; line-height:1.2 }
h2 { font-size:21px; line-height:1.25; letter-spacing:-.025em; overflow-wrap:anywhere }
h3 { font-size:16px }
small,.muted { color:var(--dim); font-size:13px }
.wrap { width:min(1320px,94%); margin:auto }
header { background:#102f3a; color:white }
header .wrap,.line,.actions,.brand,.head { display:flex; gap:10px; align-items:center; flex-wrap:wrap }
header .wrap { min-height:66px; padding:10px 0 }
.brand { font-size:18px; font-weight:650; letter-spacing:-.04em }
.brand svg { color:#74e4c4 }
.brand span { font-size:14px; letter-spacing:0; border-left:1px solid #57717a; padding-left:13px;
  font-weight:450; color:#d5e5e9 }
header .badge { background:#264953; color:#dcfff8 }
.menu { background:none; color:white; border:0; padding:5px }
.menu:hover:not(:disabled) { background:#254a57 }
.right { margin-left:auto }
.head { margin:30px 0 22px; justify-content:space-between; gap:16px }
.head p { margin-top:5px }
.head .actions { justify-content:flex-end }
.badge { display:inline-flex; align-items:center; width:fit-content; gap:7px; color:var(--teal);
  background:var(--pale); padding:4px 10px; border-radius:20px; font-weight:600; font-size:12px }
.dot::before { content:""; height:7px; width:7px; background:currentColor; border-radius:50% }
.warn { color:var(--warn); background:var(--warnbg) }
.note { border:1px solid #cadee3; background:#edf6fb; padding:12px 16px; border-radius:10px; margin:0 0 16px }
.note.warn { border-color:#f1d2a4; background:var(--warnbg) }
.board { display:grid; grid-template-columns:clamp(236px,25%,330px) minmax(0,1fr); gap:20px; align-items:start }
.box { border:1px solid var(--line); background:white; border-radius:14px; box-shadow:0 2px 3px #122d3505; min-width:0 }
.section { padding:18px 22px }
.label,th { color:var(--dim); font-size:11px; line-height:1.4; font-weight:650; letter-spacing:.075em; text-transform:uppercase }
aside { min-width:0 }
#devices { display:grid; gap:8px; padding:10px }
#devices button { justify-content:flex-start; text-align:left; white-space:normal; padding:14px 12px;
  border:1px solid transparent; gap:11px; width:100%; min-width:0 }
#devices button[aria-pressed=true] { border-color:#8ec4b8; color:#064e47; background:#edf8f5 }
#devices small { display:block; font-size:12px; font-weight:450; margin-top:3px }
#devices span { overflow-wrap:anywhere; min-width:0 }
#devices .issue { font-size:12px; padding:1px 6px; border-radius:6px; margin-left:auto }
.symbol { display:grid; place-items:center; background:#eef3f6; color:#376079;
  width:38px; height:38px; flex:none; border-radius:10px }
[aria-pressed=true] .symbol { background:#d3efe5; color:var(--teal) }
.summary { display:grid; grid-template-columns:repeat(4,1fr); margin:0 0 22px; padding:18px 0 }
.summary > * { padding:0 clamp(16px,2.4cqw,38px); border-right:1px solid var(--line) }
.summary > :last-child { border:0 }
.summary button { display:block; text-align:left; border-block:0; border-left:0; border-radius:0; font-weight:400 }
.summary button small { text-decoration:underline; text-underline-offset:3px; color:var(--teal) }
.summary button[aria-expanded=true] { background:var(--pale) }
.summary button b { font-weight:610 }
#overview { margin:0 0 20px; max-height:45vh; overflow:auto }
#overview button { margin-top:10px; text-align:left; justify-content:space-between; width:100%; flex-wrap:wrap }
#overview span { overflow-wrap:anywhere; min-width:0 }
#recording { margin:0 22px 18px; border:1px solid var(--line); border-radius:10px; overflow:hidden }
#recording summary { cursor:pointer; padding:13px 15px; background:#f6fafb }
#recording summary small { display:block; margin-top:4px }
#recording summary:focus-visible { outline-offset:-3px }
#recording .events { padding:0 15px; overflow:auto; max-height:260px }
#recording .event { margin:0; padding-block:10px }
#recording p { padding:10px 15px; font-size:13px; color:var(--dim); border-top:1px solid var(--line) }
.summary b { display:block; font-size:26px; font-weight:610; line-height:1.3; letter-spacing:-.035em }
.summary b span { font-size:16px; color:var(--dim); font-weight:450; letter-spacing:0 }
.summary small { font-size:13px }
.summary .hot { color:var(--warn) }
.sideinfo { padding:20px 10px; font-size:13px; color:var(--dim) }
.sideinfo p { margin-top:6px }
#identity p { margin-top:4px }
#identity .badge { align-self:flex-start }
#plot { display:flex; gap:15px; flex-wrap:wrap; justify-content:space-between; align-items:center;
  margin:0 22px 18px; padding:16px 20px; border-radius:11px; background:#f0f8f6; color:#124d47 }
#plot strong { font-size:27px; letter-spacing:-.03em; font-weight:620; overflow-wrap:anywhere }
#plot .trace { width:min(100%,340px); flex:1 1 190px; max-width:440px }
#plot .trace svg { display:block; width:100%; height:58px }
#plot .caption { display:flex; justify-content:space-between; font-size:11px; color:#476f6b }
#plot div { min-width:0; overflow-wrap:anywhere }
#plot .hint { margin:0; font-size:12px }
#plot .name { font-weight:580 }
.controls { display:flex; gap:12px; flex-wrap:wrap; align-items:center; padding:0 22px 14px }
.controls input { min-width:140px; width:180px; flex:1 1 145px }
.tabs { display:flex; gap:3px; flex-wrap:wrap }
.tabs button { font-size:13px; padding:7px 10px; color:var(--dim); border-color:transparent; min-height:36px }
.tabs button[aria-pressed=true] { background:#e5eef2; color:#193d4e }
.table { overflow:auto; max-height:540px; border-bottom-left-radius:14px; border-bottom-right-radius:14px }
table { border-collapse:separate; border-spacing:0; text-align:left; width:100%; table-layout:fixed }
td,th { padding:11px 8px; border-top:1px solid #e5ebee; overflow-wrap:anywhere; text-align:right }
td:first-child,th:first-child { width:38%; text-align:left; padding-left:22px }
td:last-child,th:last-child { padding-right:22px }
.editable :is(td,th):last-child { width:16% }
th { background:#f8fafb; position:sticky; top:0; z-index:1; padding-block:10px }
td { height:54px }
td button { font-weight:530; padding:5px 10px; min-height:32px; font-size:13px; color:var(--teal) }
.signal { background:transparent; border:none; font-size:14px; gap:7px; padding:2px;
  color:var(--ink); text-align:left; justify-content:start; max-width:100%; overflow-wrap:anywhere }
.signal svg { color:#76929f }
.signal[aria-pressed=true],.signal[aria-pressed=true] svg,.delta { color:var(--teal); font-weight:640 }
.flag { display:block; width:fit-content; color:var(--warn); font-size:12px }
#log { margin:18px 0 }
.event { display:flex; align-items:center; gap:10px; margin-top:13px; font-size:13px; flex-wrap:wrap;
  padding-top:12px; border-top:1px solid var(--line); overflow-wrap:anywhere }
.empty { padding:26px 22px; color:var(--dim) }
footer { margin:24px 0; font-size:12px; color:var(--dim) }
dialog { border:none; border-radius:18px; padding:26px; color:var(--ink); width:min(450px,94%);
  box-shadow:0 20px 110px #03253338 }
dialog::backdrop { background:#0b283c80 }
#review { width:min(770px,96%); padding:16px }
#review iframe { display:block; width:100%; height:min(62vh,700px); margin-top:12px;
  border:1px solid var(--line); border-radius:10px; background:white }
#review .actions { margin-top:12px; gap:7px }
#review .actions button { font-size:13px; padding:8px 10px }
#review h2 { margin:0 }
#choose { padding:24px }
dialog h2 { margin:10px 0 }
dialog input,dialog select { display:block; width:100%; margin:8px 0 }
dialog label { display:block; font-weight:600; margin-top:18px }
dialog .actions { justify-content:flex-end; margin-top:22px }
dialog .note { margin:15px 0 }
dialog strong { font-size:19px; display:block; margin-top:14px; overflow-wrap:anywhere }
#error { color:var(--warn); margin-top:12px }
@container (max-width:900px) {
  .board { grid-template-columns:1fr; gap:14px }
  #devices { display:flex; gap:4px; overflow:auto }
  #devices button { flex:1 0 205px; padding:10px }
  .sideinfo { display:none }
  .summary { margin-bottom:15px }
}
@container (max-width:620px) {
  .wrap { width:94% }
  header .wrap { min-height:54px; gap:4px }
  .head { margin:20px 0 15px; gap:12px }
  .head .actions { justify-content:start; gap:6px }
  .brand { font-size:16px; gap:6px }
  .brand span { display:none }
  .summary { grid-template-columns:1fr 1fr; gap:11px 0; padding:12px 0 }
  .summary b { font-size:22px }
  .summary > :nth-child(even) { border:0 }
  #recording { margin:0 12px 14px }
  .summary small { font-size:12px }
  button { padding:8px 10px; font-size:13px }
  .controls,.section { padding:14px }
  .controls { padding-top:0; gap:8px }
  #plot { margin:0 12px 14px; padding:12px; gap:8px }
  #plot .trace { flex:1 1 110px }
  #plot strong { font-size:22px }
  .tabs button { font-size:12px; padding:6px 7px }
  .table { max-height:66vh }
  td,th { font-size:12px; padding:8px 4px }
  td:first-child,th:first-child { padding-left:11px; width:34% }
  td:last-child,th:last-child { padding-right:9px }
  .editable :is(td,th):last-child { width:17% }
  th { font-size:9px; letter-spacing:0 }
  .signal { font-size:12px }
  .signal svg { display:none }
  td button { font-size:12px; min-height:38px; padding:5px 7px }
  .line { gap:6px }
  #identity .badge { margin-left:0 }
  #identity .line { justify-content:space-between }
}
`;

const paths = {
  brand:"M2 12h4l3-9 5 18 3-9h5",
  fan:"M12 12C-1 6 13-4 14 6c0 3-1 4-2 6 11-9 15 7 6 5-3 0-5-3-6-5 2 14-14 8-7 2 2-2 4-2 7-2Z",
  heat:"M5 4c-6 7 6 9 0 16M12 4c-6 7 6 9 0 16M19 4c-6 7 6 9 0 16",
  pump:"M3 6h18v13H3z M16 12.5a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z M6 19v2m12-2v2",
  chart:"M2 17l6-8 5 4 9-10",
  report:"M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4",
  baseline:"M3 5h18M3 12h4m3 0h4m3 0h4M3 19h18",
  menu:"M3 6h18M3 12h18M3 18h18",
  refresh:"M21 5v6h-6M3 19v-6h6M5 9a8 8 0 0 1 15-1l1 3M3 13l1 3a8 8 0 0 0 15-1",
};
const icon = (name, size=17) => `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[name]}"/></svg>`;
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const time = ts => new Date(ts).toLocaleTimeString([], {hour:"2-digit",minute:"2-digit",second:"2-digit"});
const num = n => Number(n.toFixed(6)).toString();
const lines = {online:"Online", offline:"Offline", failed:"Read failed", stale:"Stale", waiting:"Waiting", saved:"Saved record"};
const titles = {enabled:"Controls enabled",locked:"Controls locked",monitor:"Monitor only"};
const issue = p => p.alert || p.pending || p.value == null;
const counts = points => points.filter(issue).length;
function attentionSummary(device) {
  const {points,state,profile}=device;
  const totals=state==="saved" && profile==="fidelix";
  const active=totals?points.find(p=>p.key==="active")?.value:points.filter(p=>p.alert).length;
  const pending=totals?points.find(p=>p.key==="ack")?.value:points.filter(p=>p.pending).length;
  const missing=points.filter(p=>p.value==null).length;
  return [!["online","saved"].includes(state)&&lines[state],active&&`${active} active`,
    pending&&`${pending} awaiting acknowledgement`,missing&&`${missing} unavailable`].filter(Boolean).join(" · ");
}
const changed = (p,b) => b && b.value != null && p.value != null && b.value !== p.value;
function format(p,v) {
  if (v == null) return "—";
  if (typeof v === "boolean") return v ? "On" : "Off";
  if (p.control?.control==="switch") return v===1 ? "On" : "Off";
  if (p.control?.choices && Object.hasOwn(p.control.choices, v)) return p.control.choices[v];
  return (typeof v === "number" ? num(v) : v) + (p.unit ? " "+p.unit : "");
}
function delta(p,b) {
  if (!changed(p,b)) return "—";
  if (typeof p.value !== "number" || typeof b.value !== "number" || (p.control && p.control.control!=="number")) return "Changed";
  const diff = p.value-b.value;
  return (diff>0?"+":"") + num(diff);
}
function plot(samples) {
  const values = samples.map(s=>s.v).filter(Number.isFinite);
  if (!values.length) return "";
  const min = Math.min(...values), max = Math.max(...values);
  const x = t => Math.round((t-samples[0].t)*348/Math.max(1,samples.at(-1).t-samples[0].t))+2;
  const y = v => max===min ? 29 : 53-(v-min)/(max-min)*48;
  let points = "", move = true;
  for (const {v,t} of samples) {
    if (Number.isFinite(v)) points += `${move?"M":"L"}${x(t)},${y(v).toFixed(2)} `;
    move = !Number.isFinite(v);
  }
  const last = samples.at(-1);
  return `<div class="trace">
    <svg viewBox="0 0 352 58" preserveAspectRatio="none" aria-hidden="true">
      <path d="M0 5H352 M0 29H352 M0 53H352" stroke="#c7e1d9" stroke-dasharray="3 4"/>
      <path d="${points}" fill="none" stroke="#088577" stroke-width="2.4" vector-effect="non-scaling-stroke" stroke-linejoin="round"/>
      ${Number.isFinite(last.v)?`<circle cx="${x(last.t)}" cy="${y(last.v)}" r="3" fill="#08786a"/>`:""}
    </svg>
    <div class="caption"><span>Low ${num(min)}</span><span>${values.length} samples</span><span>High ${num(max)}</span></div>
  </div>`;
}

function recordingPanel(recording) {
  const {scans,initial,final,distinct,intermediate,appeared,cleared,events}=recording;
  const total=initial+appeared+cleared;
  const labels={initial:"Active at start",appeared:"Appeared",cleared:"Cleared"};
  const rows=events.map(event=>`<div class="event">
    <small>Scan ${event.scan} · +${num(event.t/1000)} s</small>
    <b>${esc(event.label)}</b>
    <span class="badge right ${event.state==="cleared"?"":"warn"}">${labels[event.state]}</span>
  </div>`).join("");
  return `<summary><b>Alarm history</b> · ${scans} ${scans===1?"scan":"scans"}
      <small>${distinct} distinct · ${final} active at end${intermediate?` · ${intermediate} only between first and last scan`:""}</small></summary>
    ${rows?`<div class="events" tabindex="0" role="region" aria-label="Recorded alarm events">${rows}</div>`:""}
    <p>${total>events.length?`Showing the latest ${events.length} of ${total} events. `:""}${!total?"No alarm bits were observed. ":""}Times show when each scan finished relative to the first scan. An alarm may have started or cleared earlier.</p>`;
}

// Only the latest attempt on a setting can be compared with its current value.
function changedAgain(device) {
  const latest = new Map(device.history.map(e=>[e.key,e]));
  const drift = new Set();
  for(const p of device.points) {
    const e=latest.get(p.key);
    if(e?.followup==="matched" && p.value!=null && p.value!==e.requested) drift.add(e);
  }
  return drift;
}

// Build the text and print versions from one snapshot. Include catalog models and
// counts only. Controller titles, addresses, register keys and values stay out.
function reportFor(devices, baseline, mode) {
  const title = mode==="saved" && devices.every(d=>d.simulated) ? "SIMULATED RECORDS" :
    {live:"HOME ASSISTANT",demo:"OFFLINE DEMO",saved:"SAVED DATA"}[mode];
  const cards = devices.map((d,i)=>{
    const base=baseline.get(d.id);
    const compared=d.points.filter(p=>p.value!=null && base?.get(p.key)?.value!=null);
    const available=d.points.filter(p=>p.value!=null);
    const flags=available.filter(p=>p.alert).length;
    const pending=available.filter(p=>p.pending).length;
    const different=compared.filter(p=>changed(p,base.get(p.key))).length;
    const lost=d.points.filter(p=>p.value==null && base?.get(p.key)?.value!=null).length;
    const recovered=available.filter(p=>base?.has(p.key) && base.get(p.key).value==null).length;
    const appeared=compared.filter(p=>p.alert && base.get(p.key).alert===false).length;
    const cleared=compared.filter(p=>!p.alert && base.get(p.key).alert===true).length;
    const count=status=>d.history.filter(e=>e.followup===status).length;
    const unconfirmed=d.history.filter(e=>!e.confirmed).length;
    const drift=changedAgain(d).size;
    const rows=[
      ["Readings",`${available.length} of ${d.points.length} available`],
      ["Indicators",available.length ? `${flags} active · ${pending} awaiting acknowledgement` : "No usable sample"],
      ["Comparison",compared.length ? `${different} changed of ${compared.length} comparable` :
        base?.size ? "No comparable readings" : "No baseline"],
    ];
    if(mode==="saved" && d.profile==="fidelix") {
      // These points are list totals. A single flagged point may represent many alarms.
      const labels=new Map([
        ["alarms","Alarm rows"],["active","Active alarms"],["ack","Pending acknowledgements"],
        ["normal","Normal, awaiting acknowledgement"],["both","Active and acknowledged"],
        ["points","Compared measurements"],["values","Values changed"],["modes","Control modes changed"],
      ]);
      rows.length=0;
      for(const p of d.points) {
        if(labels.has(p.key) && Number.isSafeInteger(p.value) && p.value>=0) {
          rows.push([labels.get(p.key),String(p.value)]);
        }
      }
    }
    if(base?.size) rows.push(["Availability",`${lost} lost · ${recovered} recovered`]);
    if(mode==="saved" && d.recording) {
      const {scans,distinct,initial,final,intermediate,appeared,cleared}=d.recording;
      rows.push(["Alarm history",`${distinct} distinct across ${scans} ${scans===1?"scan":"scans"}`],
        ["Alarm endpoints",`${initial} active at start · ${final} active at end`]);
      if(scans>1) rows.push(["Transitions",`${appeared} appearances · ${cleared} clearances`],
        ["Transient alarms",`${intermediate} seen only between first and last scan`]);
    }
    if(compared.some(p=>typeof base.get(p.key).alert==="boolean")) {
      const label=d.recording?"Indicator changes (first vs last)":"Indicator changes";
      rows.push([label,`${appeared} newly active · ${cleared} cleared`]);
    }
    if(mode!=="saved") {
      rows.push(["Recent changes",`${d.history.length-unconfirmed} confirmed · ${unconfirmed} unconfirmed`]);
      if(d.history.some(e=>e.confirmed)) {
        rows.push(["Next reading",`${count("matched")} matched · ${count("different")} differed · ${count("waiting")} waiting · ${count("superseded")} superseded`]);
        if(drift) rows.push(["Now different",`${drift} changed after a matching reading`]);
      }
    }
    const checks=[];
    if(!available.length || available.length<d.points.length) checks.push("Check missing readings and connection status.");
    if(flags || pending) checks.push("Review indicators at the controller.");
    if(d.recording?.intermediate) checks.push("Review the alarm history for events missing from the endpoint comparison.");
    if(unconfirmed || count("different") || drift) checks.push("Inspect settings at the panel before further changes.");
    if(count("waiting") || d.writing) checks.push("Wait for the next controller reading.");
    return {heading:`${i+1}. ${d.model} — ${lines[d.state]}`,rows,checks};
  });
  const note="Counts cover displayed points and up to 50 recent attempts per connection. A readback cannot establish physical operation. Missing values are excluded from comparisons.";
  const text=["Open-HVAC  |  Service report",title,"Model names and counts only.",""];
  for(const card of cards) {
    text.push(card.heading,...card.rows.map(([label,val])=>`   ${label}  ${val}`),...card.checks,"");
  }
  text.push(note);
  const html=`<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
    <title>Open-HVAC service report</title>
    <style>
      *{box-sizing:border-box}body{color:#152d39;font:14px/1.45 system-ui,sans-serif;margin:0;padding:24px}
      header{color:#07655a;font-weight:650;letter-spacing:.04em;border-bottom:2px solid;padding-bottom:10px}
      h1{font-size:24px;letter-spacing:-.03em;margin:12px 0} h2{font-size:16px;margin:0 0 8px}
      article{border:1px solid #cbd9df;border-radius:12px;padding:15px;margin-bottom:12px;break-inside:avoid}
      div{display:grid;grid-template-columns:34% 1fr;gap:10px;padding:4px 0;border-top:1px solid #e6eaed}
      p{font-size:13px;font-weight:550;margin:8px 0 0;color:#91430d}
      footer,span{color:#506575}footer{font-size:12px;margin:16px 0}
      @media(max-width:480px){body{padding:10px;font-size:12px}article{padding:10px}div{grid-template-columns:40% 1fr}}
      @page{size:auto;margin:15mm}
      @media print{body{padding:0;font-size:10pt}article{padding:12px}h1{font-size:18pt}}
    </style></head><body>
    <header>OPEN-HVAC &nbsp; / &nbsp; ${title}</header><h1>Service report</h1>
    ${cards.map(card=>`<article><h2>${esc(card.heading)}</h2>
      ${card.rows.map(([label,val])=>`<div><span>${esc(label)}</span><b>${esc(val)}</b></div>`).join("")}
      ${card.checks.map(line=>`<p>${esc(line)}</p>`).join("")}</article>`).join("")}
    <footer>${esc(note)}</footer></body></html>`;
  return {text:text.join("\n")+"\n",html};
}

function followupLabel(e) {
  if(!e.confirmed) return "Unconfirmed";
  return {
    waiting:"Read back · Awaiting next reading",
    matched:"Read back · Next reading matched",
    different:"Read back · Next reading differed",
    superseded:"Read back · Superseded before next reading",
  }[e.followup] || "Read back";
}


class Desk extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({mode:"open"});
    this.$ = id => this.shadowRoot.getElementById(id);
    this.devices = [];
    this.base = new Map();
    this.traces = new Map();
    this.tab = "all";
    this.epoch = 0;
  }
  set hass(hass) {
    this.api = hass;
    if (this.isConnected && !this.timer) this.start();
  }
  connectedCallback() {
    if (this.api) this.start();
  }
  disconnectedCallback() {
    this.epoch++;
    clearInterval(this.timer);
    clearInterval(this.countdown);
    this.timer = null;
    this.$("dialog")?.close();
    this.$("review")?.close();
    this.loading = false;
  }
  start() {
    if (this.timer) return;
    this.mode = this.getAttribute("mode") || "live";
    this.demo = this.mode === "demo";
    this.saved = this.mode === "saved";
    this.shadowRoot.innerHTML = `<style>${css}</style>
    <header><div class="wrap">
      ${this.mode==="live"?`<button class="menu" id="menu" aria-label="Toggle sidebar">${icon("menu",21)}</button>`:""}
      <div class="brand">${icon("brand",29)} Open-HVAC <span>Service Desk</span></div>
      <span class="badge dot right" id="status" role="status">Connecting</span>
    </div></header>
    <main class="wrap">
      <div class="head"><div><h1>${this.saved?"Recorded data":"Service visit"}</h1><p id="subtitle" class="muted"></p></div>
        <div class="actions">
          <button id="refresh" aria-label="Update view" title="Update view" ${this.saved?"hidden":""}>${icon("refresh")}</button>
          <button id="baseline" ${this.saved?"hidden":""}>${icon("baseline")} Set baseline</button>
          <button class="primary" id="report">${icon("report")} Service report</button>
        </div>
      </div>
      <div id="notice" role="status" class="note" hidden></div>
      <div class="summary box" id="summary"></div>
      <section class="section box" id="overview" aria-labelledby="overviewTitle" hidden></section>
      <div class="board">
        <aside><nav class="box" id="devices" aria-label="Controllers"></nav>
          <div class="sideinfo"><span class="label">${this.saved?"Archive":"Session notes"}</span><p id="notes"></p></div>
        </aside>
        <div style="min-width:0">
          <div class="box" id="choose" role="status" hidden>The previous connection ended. Select a controller to continue.</div>
          <section class="box" id="device">
            <div class="section" id="identity"></div>
            <details id="recording" hidden></details>
            <div id="plot"></div>
            <div class="controls">
              <div class="tabs">${[["all","All"],["attention","Attention"],["control","Controls"],["changed","Changed"]].filter(([key])=>!(this.saved&&key==="control")).map(([key,title])=>`<button data-tab="${key}">${title}</button>`).join("")}</div>
              <input id="query" type="search" placeholder="Search points" aria-label="Search points">
            </div>
            <div class="table" id="table"></div>
          </section>
          <section class="box section" id="log" hidden></section>
        </div>
      </div>
      <footer>${this.demo?"Synthetic data. All changes stay in this tab.":this.saved?"Offline · No device connection.":"Live view · Reads Home Assistant’s cache every five seconds."}
        Reports contain model names and counts only. Check the controller panel before relying on any reading.</footer>
    </main>
    <dialog id="dialog" aria-labelledby="modalHeading"></dialog>
    <dialog id="review" aria-labelledby="reviewTitle">
      <h2 id="reviewTitle">Report preview</h2>
      <small>Model names and counts only</small>
      <iframe id="paper" title="Service report preview"></iframe>
      <div class="actions">
        <button id="closeReport">Close</button>
        <button id="download">Save text</button>
        <button class="primary" id="print" disabled>Print / PDF</button>
      </div>
    </dialog>`;
    this.$("menu")?.addEventListener("click",()=>this.dispatchEvent(new CustomEvent("hass-toggle-menu",{bubbles:true,composed:true})));
    this.$("dialog").onclose=()=>{clearInterval(this.countdown); this.editing=null;};
    this.$("refresh").onclick = () => this.update();
    this.$("report").onclick = () => this.reviewReport();
    this.$("closeReport").onclick=()=>this.$("review").close();
    this.$("print").onclick=()=>this.$("paper").contentWindow.print();
    this.$("review").onclose=()=>{
      this.$("download").onclick=null;
      this.$("paper").removeAttribute("srcdoc");
    };
    this.$("baseline").onclick = () => {
      if (!this.baselineAt) return this.capture();
      this.dialog("Replace baseline?", "<p>This will replace the previous readings for all controllers in this tab.</p>", "Replace baseline", ()=>this.capture());
    };
    this.$("query").oninput = () => this.rows();
    this.$("summary").onclick = event => {
      const btn=event.target.closest("[data-review]");
      if(!btn) return;
      this.overview=this.overview===btn.dataset.review?null:btn.dataset.review;
      this.draw();
    };
    this.shadowRoot.querySelector(".tabs").onclick = event => {
      const btn=event.target.closest("[data-tab]");
      if (btn) { this.tab=btn.dataset.tab; this.rows(); }
    };
    this.$("devices").onclick = event => {
      const btn=event.target.closest("[data-device]");
      if (btn) {
        this.selectDevice(this.devices[Number(btn.dataset.device)],"all");
        this.$("devices").querySelector('[aria-pressed="true"]')?.focus({preventScroll:true});
      }
    };
    this.$("table").onclick = event => {
      const btn=event.target.closest("[data-index]");
      if (!btn) return;
      const p=this.current.points[Number(btn.dataset.index)];
      if (btn.classList.contains("signal")) {
        this.signal=p.key;
        this.rows();
        this.$("table").querySelector(".signal[aria-pressed=true]")?.focus({preventScroll:true});
      } else this.edit(this.current,p);
    };
    this.timer=setInterval(()=>{ if(!this.saved && !document.hidden) this.update(); },5000);
    this.update();
  }
  notice(text,bad=false) {
    const node=this.$("notice");
    node.hidden=!text;
    node.classList.toggle("warn",bad);
    node.textContent=text;
  }
  async update() {
    if (this.loading) return;
    this.loading=true;
    const seq=this.epoch;
    let timeout;
    try {
      const result=await Promise.race([
        this.api.callWS({type:"open_hvac/desk"}),
        new Promise((_,reject)=>{timeout=setTimeout(reject,10000);}),
      ]);
      if(seq!==this.epoch) return;
      if(this.lost) this.notice("Connection restored. Review the current values.");
      this.lost=false;
      this.devices=result;
      this.checkEditor();
      this.collect();
      this.draw();
    } catch {
      if(seq!==this.epoch) return;
      this.lost=true;
      this.devices=[];
      this.$("dialog").close();
      this.$("review").close();
      this.traces.clear();
      this.notice("Connection lost. Readings and changes are unavailable. Check the panel if a change was in progress.",true);
      this.draw();
    } finally {
      clearTimeout(timeout);
      if(seq===this.epoch) this.loading=false;
    }
  }
  collect() {
    const now=Date.now();
    const available=new Set(this.devices.map(d=>d.id));
    for(const id of this.traces.keys()) if(!available.has(id)) this.traces.delete(id);
    for(const id of this.base.keys()) if(!available.has(id)) this.base.delete(id);
    if(!this.base.size) this.baselineAt=null;
    for(const d of this.devices) {
      if (!this.traces.has(d.id)) this.traces.set(d.id,new Map());
      const traces=this.traces.get(d.id);
      for(const p of d.points) {
        if (typeof p.value!=="number" && !traces.has(p.key)) continue;
        if(!traces.has(p.key)) traces.set(p.key,[]);
        const samples=traces.get(p.key);
        if (!samples.length && p.samples) samples.push(...p.samples);
        if (!this.saved) {
          if (samples.length && now-samples.at(-1).t>15000) samples.push({v:null,t:now-1});
          samples.push({v:p.value,t:now});
        }
        if(samples.length>180) samples.splice(0,samples.length-180);
      }
      if(this.saved || (this.demo && !this.baselineAt)) {
        this.base.set(d.id,new Map(d.points.filter(p=>"before" in p).map(p=>[p.key,{value:p.before,alert:p.beforeAlert}])));
      }
    }
    if(this.demo && !this.baselineAt) this.baselineAt=now-300000;
  }
  capture() {
    this.base=new Map(this.devices.filter(d=>d.state==="online").map(d=>[
      d.id,new Map(d.points.map(p=>[p.key,{value:p.value,alert:Boolean(p.alert)}])),
    ]));
    this.baselineAt=Date.now();
    this.draw();
    this.$("dialog").close();
    this.notice("Baseline saved in this tab. Open Changed to compare subsequent readings.");
  }
  before(d,p) { return this.base.get(d.id)?.get(p.key); }
  selectDevice(device,tab) {
    if(!this.devices.includes(device)) return;
    this.selected=device.id;
    this.signal=null;
    this.tab=tab;
    this.overview=null;
    this.$("query").value="";
    this.$("table").scrollTop=0;
    this.draw();
  }
  drawSummary(focus) {
    const ds=this.devices;
    let total=0, available=0, attention=0, comparable=0, differences=0;
    const review=[];
    for(const device of ds) {
      let changes=0, flagged=0;
      for(const point of device.points) {
        total++;
        if(point.value!=null) available++;
        if(issue(point)) flagged++;
        const base=this.before(device,point);
        if(base?.value!=null && point.value!=null) comparable++;
        if(changed(point,base)) changes++;
      }
      const disconnected=!["online","saved"].includes(device.state);
      attention+=flagged;
      differences+=changes;
      if(this.overview==="attention" && (flagged || disconnected)) {
        review.push([device,attentionSummary(device)]);
      }
      if(this.overview==="changed" && changes) review.push([device,`${changes} changed`]);
    }
    const online=ds.filter(d=>d.state==="online").length;
    const metrics=[
      [this.saved?"Saved sources":"Online controllers",this.saved?ds.length:online,this.saved?null:ds.length],
      ["Available readings",available,total],
      ["Points needing attention",attention,null,"attention"],
      ["Changed readings",comparable?differences:"—",null,"changed"],
    ];
    if(!ds.length) this.overview=null;
    this.$("summary").innerHTML=metrics.map(([label,n,of,tab])=>{
      const value=`<small>${label}</small><b class="${tab==="attention"&&n?"hot":""}">${n}${of==null?"":` <span>/ ${of}</span>`}</b>`;
      return tab && ds.length?
        `<button data-review="${tab}" aria-expanded="${this.overview===tab}" aria-controls="overview">${value}</button>`:
        `<div>${value}</div>`;
    }).join("");
    const list=this.$("overview");
    list.hidden=!this.overview;
    list.replaceChildren();
    const trigger=tab=>this.$("summary").querySelector(`[data-review="${tab}"]`);
    if(focus?.dataset.review) trigger(focus.dataset.review)?.focus({preventScroll:true});
    if(!this.overview) return;
    const problems=this.overview==="attention";
    list.innerHTML=`<h2 id="overviewTitle">${problems?"Attention across controllers":"Changes across controllers"}</h2>
      <small>${problems?"Each flagged point counts once. Active and pending can overlap. A list total can represent several alarms.":"Only available readings with a baseline are compared."}</small>`;
    if(!review.length) {
      const empty=document.createElement("p");
      empty.textContent=problems?"No flagged points or disconnected controllers.":comparable?"No differences among comparable readings.":"No comparable readings.";
      list.append(empty);
    }
    for(const [device,description] of review) {
      const btn=document.createElement("button");
      btn.dataset.connection=device.id;
      btn.innerHTML=`<span>${esc(device.title)}</span><small>${esc(description)}</small>`;
      btn.onclick=()=>{
        const tab=this.overview;
        this.selectDevice(device,tab);
        this.shadowRoot.querySelector(`[data-tab="${tab}"]`)?.focus();
      };
      list.append(btn);
      if(focus?.dataset.connection===device.id) btn.focus({preventScroll:true});
    }
    if(focus?.dataset.connection && !this.shadowRoot.activeElement) trigger(this.overview)?.focus({preventScroll:true});
  }
  draw() {
    const focus=this.shadowRoot.activeElement;
    const ds=this.devices, online=ds.some(d=>d.state==="online");
    this.drawSummary(focus);
    const sample=this.saved && ds.length && ds.every(d=>d.simulated);
    this.$("status").textContent=this.lost?"Disconnected":this.demo?"Offline demo":sample?"Simulated archive":this.saved?"Offline archive":"Home Assistant";
    this.$("subtitle").textContent=this.saved?"Review saved readings and list totals.":(this.demo?"Simulated equipment":"Updated "+time(Date.now()))+(this.baselineAt?"  ·  Baseline "+time(this.baselineAt):"  ·  No baseline yet");
    this.$("report").disabled=!ds.length;
    this.$("baseline").disabled=!online;
    this.$("baseline").innerHTML=icon("baseline")+(this.baselineAt?"New baseline":"Set baseline");
    this.$("notes").textContent=this.saved?"Only saved observations are shown. No controls are available.":"Choose a reading to plot it. The baseline and chart stay in this tab. Attention includes fault indicators, pending acknowledgements and unavailable readings.";
    this.current=this.selected ? ds.find(d=>d.id===this.selected) : ds[0];
    const d=this.current;
    this.$("device").hidden=!d;
    this.$("log").hidden=true;
    this.$("choose").hidden=!ds.length||Boolean(d);
    if(!ds.length) {
      this.$("devices").innerHTML=`<div class="empty">${this.lost?"Waiting for connection…":"Add a controller under Settings → Devices & services → Open HVAC."}</div>`;
      return;
    }
    if(d) this.selected=d.id;
    this.$("devices").innerHTML=ds.map((dev,i)=>{
      const name=dev.model.split(" · ")[0], label=dev.title!==dev.model?dev.title:lines[dev.state];
      const symbol=dev.profile==="airfi60"?"fan":name.startsWith("Ouman")?"heat":"pump";
      return `<button data-device="${i}" aria-pressed="${d===dev}">
        <span class="symbol">${icon(symbol,22)}</span><span>${esc(name)}<small>${esc(label)} · ${dev.points.length} points</small></span>
        ${counts(dev.points)?`<span class="issue warn">${counts(dev.points)}</span>`:""}</button>`;
    }).join("");
    if(!d) return;
    const recording=this.$("recording");
    recording.hidden=!d.recording;
    if(d.recording) recording.innerHTML=recordingPanel(d.recording);
    else recording.open=false;
    const [model,transport]=d.model.split(" · ");
    const subtitle=[transport,titles[d.access],d.age!=null?`Last poll ${d.age}s ago`:""].filter(Boolean);
    const hints={
      waiting:"Waiting for a valid telemetry packet. Check the configured sender and port.",
      offline:"Entry not loaded. Check Devices & services for setup or connection errors.",
      failed:"The last poll failed. Verify the connection and controller identity.",
      stale:"No recent readings. Check the connection before making changes.",
    };
    this.$("identity").innerHTML=`<div class="line"><h2>${esc(model)}</h2>
      <span class="badge dot right ${hints[d.state]?"warn":""}">${esc(lines[d.state])}</span></div>
      <p class="muted">${esc([d.title!==d.model?d.title:"",...subtitle].filter(Boolean).join(" · "))}</p>
      ${d.restriction?`<p class="flag">Changes paused · ${esc(d.restriction)}</p>`:""}
      ${hints[d.state]?`<p class="flag">${hints[d.state]}</p>`:""}`;
    this.rows();
    // Polls must not steal keyboard focus from an operator comparing readings.
    if(focus?.dataset.device) this.$("devices").querySelectorAll("button")[+focus.dataset.device]?.focus({preventScroll:true});
    if(focus?.dataset.index) {
      const cls=focus.classList.contains("signal")?"signal":"edit";
      this.$("table").querySelector(`.${cls}[data-index="${+focus.dataset.index}"]`)?.focus({preventScroll:true});
    }
    if(d.history.length) {
      const drift=changedAgain(d);
      this.$("log").hidden=false;
      this.$("log").innerHTML=`<h3>Recent changes</h3><small>Since this connection loaded · Up to 50 attempts</small>`+
        d.history.slice().reverse().map(e=>{
          const p=d.points.find(r=>r.key===e.key);
          if(!p) return "";
          const state=followupLabel(e)+(drift.has(e)?" · Now different":"");
          return `<div class="event"><small>${time(e.at*1000)}</small><b>${esc(p.name)}</b>
            <span>${esc(format(p,e.before))} → ${esc(format(p,e.requested))}</span>
            <span class="badge right ${!e.confirmed||e.followup==="different"||drift.has(e)?"warn":""}">${state}</span></div>`;
        }).join("");
    }
  }
  rows() {
    const d=this.current;
    if(!d) return;
    const p=d.points.find(p=>p.key===this.signal)||d.points.find(p=>typeof p.value==="number"&&p.unit==="°C")||d.points[0];
    this.$("plot").hidden=!p;
    if (p) {
      this.signal=p.key;
      const samples=p.value!=null?this.traces.get(d.id)?.get(p.key):null;
      this.$("plot").innerHTML=`<div><div class="name">${esc(p.name)}</div>
        <strong>${esc(format(p,p.value))}</strong><div class="hint">${this.saved?"Saved reading":p.value==null?"Unavailable":this.demo?"Simulated trend":"Session trend"}</div></div>
        ${samples?.length ? plot(samples):""}`;
    }
    this.shadowRoot.querySelectorAll("[data-tab]").forEach(b=>b.setAttribute("aria-pressed",b.dataset.tab===this.tab));
    const query=this.$("query").value.trim().toLowerCase();
    const editable=!this.saved && d.access==="enabled" && d.points.some(r=>r.control);
    const rows=d.points.map((r,i)=>{
      const b=this.before(d,r);
      if((this.tab==="attention"&&!issue(r))||(this.tab==="changed"&&!changed(r,b))||
         (this.tab==="control"&&!r.control)||!r.name.toLowerCase().includes(query)) return "";
      const flags=[r.alert?"Active indicator":"",r.pending?"Awaiting acknowledgement":"",r.value==null?"Unavailable":""].filter(Boolean);
      return `<tr><td><button class="signal" data-index="${i}" aria-pressed="${r===p}">${icon("chart",14)}${esc(r.name)}</button>
        ${flags.length?`<span class="flag">${flags.join(" · ")}</span>`:""}</td>
        <td class="muted">${esc(format(r,b?.value))}</td><td><b>${esc(format(r,r.value))}</b></td>
        <td class="delta">${esc(delta(r,b))}</td>
        ${editable?`<td>${r.control?`<button class="edit" aria-label="Edit ${esc(r.name)}" data-index="${i}" ${r.value==null||this.sending||d.restriction||d.state!=="online"?"disabled":""}>Edit</button>`:""}</td>`:""}</tr>`;
    }).join("");
    let empty="No matching points.";
    if(!query) {
      if(this.tab==="attention") empty=d.points.length?"No flagged points in this sample. Verify alarms on the controller.":"No sample available.";
      if(this.tab==="changed") {
        const comparable=d.points.some(p=>p.value!=null&&this.before(d,p)?.value!=null);
        empty=comparable?"No differences among comparable readings.":this.saved||this.base.has(d.id)?"No comparable readings.":"Set a baseline for this connection first.";
      }
      if(this.tab==="control") empty=d.access==="locked"?"Verify a setting against the controller panel in Open HVAC → Configure to enable controls.":"No controls available on this connection.";
    }
    this.$("table").innerHTML=rows?`<table class="${editable?"editable":""}"><thead><tr><th>Point</th><th>Before</th><th>${this.saved?"After":"Current"}</th><th>Change</th>${editable?"<th>Action</th>":""}</tr></thead><tbody>${rows}</tbody></table>`:`<div class="empty">${empty}</div>`;
  }
  dialog(title,content,action,submit) {
    clearInterval(this.countdown);
    const dlg=this.$("dialog");
    dlg.innerHTML=`<form>
      <h2 id="modalHeading">${esc(title)}</h2>${content}
      <p role="alert" id="error"></p>
      <div class="actions"><button type="button" id="cancel">Cancel</button><button type="submit" class="primary">${esc(action)}</button></div>
      </form>`;
    const form=dlg.querySelector("form");
    this.$("cancel").onclick=()=>dlg.close();
    form.onsubmit=async e=>{
      e.preventDefault();
      if(form.busy) return;
      form.busy=true;
      form.querySelector("[type=submit]").disabled=true;
      try { await submit(form); }
      finally { form.busy=false; form.querySelector("[type=submit]").disabled=false; }
    };
    if(!dlg.open) dlg.showModal();
    (this.$("value") || this.$("cancel")).focus();
  }
  checkEditor() {
    if(!this.editing || !this.$("dialog").open) return;
    const {id,key,value,title}=this.editing;
    const d=this.devices.find(dev=>dev.id===id);
    const p=d?.points.find(point=>point.key===key);
    if(d?.state==="online" && d.access==="enabled" && !d.restriction && d.title===title && p?.control && p.value===value) return;
    this.$("dialog").close();
    this.notice("The connection, permissions or reading changed. Review the current controller before editing.",true);
  }
  edit(d,p) {
    if(this.sending || this.saved || d.restriction || d.state!=="online" || p.value==null || !p.control) return;
    this.editing={id:d.id,key:p.key,value:p.value,title:d.title};
    const c=p.control;
    const choices=c.control==="switch"?{"0":"Off","1":"On"}:c.choices;
    const field=choices?`<select id="value" required>${Object.entries(choices).map(([v,n])=>
      `<option value="${esc(v)}" ${+v===p.value?"selected":""}>${esc(n)}</option>`).join("")}</select>`:
      `<input id="value" type="number" step="${esc(c.step)}" min="${esc(c.minimum)}" max="${esc(c.maximum)}" value="${esc(p.value)}" required>
      <small>${esc(c.minimum)} to ${esc(c.maximum)} ${esc(p.unit)} · Step ${esc(c.step)}</small>`;
    const info=`<p class="muted">${esc(d.title)} · ${this.demo?"Offline demo":"Live controller"}</p>`;
    this.dialog(p.name,info+`<p>Current reading <b>${esc(format(p,p.value))}</b></p><label for="value">New setting</label>${field}`,
      "Review change",async form=>{
        const target=Number(this.$("value").value);
        if(!Number.isFinite(target)||target===p.value) {
          this.$("error").textContent="Choose a different value.";
          return;
        }
        const started=performance.now();
        let preview;
        try {
          preview=await this.api.callWS({type:"open_hvac/prepare",device:d.id,key:p.key,expected:p.value,target});
        } catch {
          if(form.isConnected) this.$("error").textContent="Could not prepare this change. Check the latest reading and permissions.";
          return;
        }
        if(!form.isConnected||!this.$("dialog").open) return;
        const caution=d.profile==="eh800"?"Changes are saved to flash immediately. A manual valve command can move the valve. ":
          d.profile==="airfi60"?"The fan may move and another control may override this setting. ":"";
        const warning=this.demo?"This simulates a change in this tab only.":caution+"Check the model and current value on the controller. Send only once.";
        const details=`${info}<strong>${esc(p.name)}</strong><strong>${esc(format(p,p.value))} → ${esc(format(p,target))}</strong>
          <div class="note warn">${esc(warning)}</div><p>Preview expires in <span id="seconds">${esc(preview.seconds)}</span> seconds.</p>`;
        this.dialog("Confirm change",details,this.demo?"Simulate change":"Send once",async ()=>{
          this.$("dialog").close();
          this.sending=true;
          this.rows();
          this.notice("Checking the result. Do not retry.");
          try {
            const answer=await this.api.callWS({type:"open_hvac/confirm",device:d.id,token:preview.token});
            if(answer.confirmed!==true) throw new Error();
            if(!this.lost) this.notice(this.demo?"Simulated change confirmed. Open Changed to compare readings.":"Readback matched. See Recent changes for the next controller reading.");
          } catch(error) {
            this.notice(error?.code==="expired"?"Preview expired or changed. Review the current reading.":"Change unconfirmed. Inspect the controller before any further changes.",true);
          } finally {
            this.sending=false;
          }
          await this.update();
        });
        clearInterval(this.countdown);
        this.countdown=setInterval(()=>{
          const remaining=Math.ceil(preview.seconds-(performance.now()-started)/1000);
          const counter=this.$("seconds");
          if(!counter) return clearInterval(this.countdown);
          counter.textContent=Math.max(0,remaining);
          if(remaining<=0) {
            clearInterval(this.countdown);
            this.$("dialog").querySelector("[type=submit]").disabled=true;
            this.$("error").textContent="Preview expired. Close this window and review the current reading.";
          }
        },250);
      });
  }
  reviewReport() {
    if(!this.devices.length || this.lost) return;
    const report=reportFor(this.devices,this.base,this.mode);
    const dialog=this.$("review"), frame=this.$("paper");
    this.$("print").disabled=true;
    frame.onload=()=>{ this.$("print").disabled=false; };
    frame.srcdoc=report.html;
    this.$("download").onclick=()=>this.download(report.text);
    dialog.showModal();
  }
  download(text) {
    const url=URL.createObjectURL(new Blob([text],{type:"text/plain;charset=utf-8"}));
    const a=document.createElement("a");
    a.href=url;
    a.download="Open-HVAC-"+this.mode+"-report.txt";
    a.click();
    setTimeout(()=>URL.revokeObjectURL(url),2000);
  }
}
if(!customElements.get("open-hvac-desk")) customElements.define("open-hvac-desk",Desk);
})();
