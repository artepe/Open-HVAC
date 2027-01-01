"use strict";
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;").replaceAll('"',"&quot;");
const num = (n, dec=1) => n == null ? "—" : Number(n).toLocaleString("en-GB",{minimumFractionDigits:dec,maximumFractionDigits:Math.max(2,dec)});
const time = t => t ? new Date(t).toTimeString().slice(0,8) : "—";
const stamp = t => t ? new Date(t).toLocaleDateString("en-GB")+" at "+time(t) : "—";
const row = (a,b) => `<div class="row"><span>${a}</span><b>${b}</b></div>`;
const tr = cells => "<tr>"+cells.map(v=>"<td>"+v+"</td>").join("")+"</tr>";
const table = (heads,body) => `<div class="scroll"><table><thead><tr>${heads.map(h=>"<th>"+h+"</th>").join("")}</tr></thead><tbody>${body}</tbody></table></div>`;
const card = (name,body) => `<article class="card"><h2>${name}</h2>${body}</article>`;
const names = ["Controller display","Readings","Settings","Schedules","Connection"];
const channels = {outdoor:"Outdoor temperature",l1_supply:"L1 supply",l1_room:"L1 room",l1_return:"L1 return",
  l2_supply:"L2 supply",t6:"Input 6",dhw_supply:"DHW supply",dhw_return:"DHW return / feedforward",
  t9:"Input 9",t10:"Input 10",t11:"Input 11"};
const quality = {sensor_fault_marker:"Sensor fault code",zero_ambiguous:"Zero reading, use unknown",
  out_of_range:"Out of range",no_voltage_mode:"Percentage unavailable",trend_map:"Read",external_map:"Estimated"};
const groups = ["L1","L2","DHW"];
const labels = {
  supply_min:"Minimum supply temperature",supply_max:"Maximum supply temperature",night_reduction:"Night setback",room_gain:"Room compensation gain",
  mv_min_0:"Minimum supply at 0 °C",mv_min_minus20:"Minimum supply at −20 °C",
  return_min_0:"Minimum return at 0 °C",return_min_minus20:"Minimum return at −20 °C",return_max:"Maximum return temperature",
  autumn_drying:"Autumn drying",signal_min:"Minimum signal",signal_max:"Maximum signal",outdoor_delay:"Outdoor temperature delay",
  room_delay:"Room temperature delay",motor_type:"Actuator type",summer_valve_close:"Summer valve closure",
  deviation_alarm:"Deviation alarm threshold",parallel_shift:"Parallel curve shift",room_setpoint:"Room setpoint",
  p_band:"P band",i_time:"I time",d_time:"D time",actuator_time:"Actuator travel time",
  r1_burner_threshold:"R1 · Burner threshold",r1_burner_hysteresis:"R1 · Burner hysteresis",
  r2_heater_threshold:"R2 · Electric heater threshold",r2_heater_hysteresis:"R2 · Electric heater hysteresis",
  setpoint:"Hot water setpoint",boost:"Temperature boost",high_alarm:"High alarm",feedforward:"Feedforward",
  fast_drive:"Fast drive",alarm_delay:"Alarm delay",energy_pulse_factor:"Energy per pulse",district_water_pulse:"District water per pulse",
  power_limit:"Power limit",pump_summer_threshold:"Summer shutoff temperature",r1_config:"Relay 1 function",r2_config:"Relay 2 function",
  r1_outdoor_threshold:"R1 · Outdoor temperature threshold",consumption_water_pulse:"Hot water per pulse",r1_temperature_threshold:"R1 · Temperature threshold",
  deviation_alarm_delay:"Deviation alarm delay",pressure_range:"Pressure range",pressure_upper_alarm:"High pressure alarm",
  pressure_filling_alarm:"Filling pressure alarm",pressure_lower_alarm:"Low pressure alarm",consumption_alarm_interval:"Consumption alarm interval",
  r2_pump_type:"R2 · Pump type",pump_indication:"Pump indication",curve_type:"Curve type"
};
let live={}, recording=null, mode="live", tab=0, trendKey="l1_supply", failed=false;
let v, historyRows=[], fresh=false, previous="";
let expectedRaw, generation;
let reveal=false, editing=null, draft="", confirming=false, busy=false, notice=null, revision=null;
const writes = () => live.writes || {enabled:false, fields:{}, journal:[]};
const writable = key => writes().enabled && writes().fields[key]?.supported && !live.needs_poll && !failed && (live.demo || (fresh && !recordingActive()));
const value = key => v?.points[key]?.value;
const temp = key => value(key)==null ? "—" : num(value(key))+" °C";
const field = key => v?.fields.find(f=>f.key===key)?.value;
const valve = key => value(key)==null ? "—" : value(key)+" %";
const bit = key => value(key)==null ? "—" : value(key) ? "1" : "0";
const modeName = i => v?.modes == null ? "—" : v.modes[i]===0 ? "Auto *" : "Mode "+v.modes[i];
const recordingActive = () => mode==="archive";
const badge = () => live.demo ? "Demo" : recordingActive() ? "Recording" : fresh ? "USB" : live.paused ? "Pause" : "Waiting";
const decimals = key => writes().fields[key].step<1?1:0;

// ---- EH-203 display emulation: 16 × 4 character LCD, menus as in the Ouman EH-203 user manual ----
const display = EH203Display({view:()=>v, live:()=>live, writes, writable,
  write:body=>api("write",true,body), refresh:()=>update(), render:force=>render(force), badge, fresh:()=>fresh});
const lcd = () => display.html();
const screenKey = cmd => display.key(cmd);

function plot(series, lo, hi, bottom, top, xticks, yticks, label, tick, guide=null) {
  const x = t=>36+(t-lo)*418/(hi-lo), y = t=>192-(t-bottom)*169/(top-bottom);
  let svg=`<svg class="plot" role="img" aria-label="${esc(label)}" viewBox="0 0 480 228">`;
  for (const n of yticks) svg+=`<path class="axis" d="M36 ${y(n)}H454"/><text text-anchor="end" x="30" y="${y(n)+4}">${num(n,0)}</text>`;
  for (const n of xticks) svg+=`<text text-anchor="middle" x="${x(n)}" y="214">${tick(n)}</text>`;
  if (guide!=null && guide>=lo && guide<=hi) svg+=`<path class="guide" d="M${x(guide)} 15V192"/>`;
  for(const [color,pairs] of series){
    let d="", dots="", prev=null;
    for(const [a,b] of pairs){
      if(b==null){prev=null;continue;}
      d+=(prev==null?"M":"L")+x(a)+" "+y(b);
      if (pairs.length<90) dots+=`<circle cx="${x(a)}" cy="${y(b)}" r="4" fill="white" stroke="${color}" stroke-width="2.5"><title>${tick(a)} · ${num(b)}</title></circle>`;
      prev=a;
    }
    svg+=`<path class="trace" stroke="${color}" d="${d}"/>${dots}`;
  }
  return svg+"</svg>";
}

function curves(){
  const curves=["l1","l2"].map(k=>(value(k+"_curve")||"").split(", ").filter(Boolean).map(pair=>pair.split("→").map(Number)));
  const top=Math.max(80,Math.ceil(Math.max(...curves.flat().map(p=>p[1]))/20)*20);
  const yt=Array.from({length:top/20+1},(_,i)=>i*20);
  const graph=curves.some(c=>c.length) ? plot([["#c2491d",curves[0]],["#087267",curves[1]]],-20,20,0,top,[-20,-10,0,10,20],yt,
    "Supply by outdoor temperature",x=>x+"°",value("outdoor")) : "<p>No valid curve data.</p>";
  return `<article class="card"><div class="between"><h2>Heating curves</h2><div class="legend"><b class="hot">L1</b><b class="cool">L2</b></div></div>
    <p class="small">Supply °C · outdoor temperature °C</p>${graph}
    <details><summary>Curve points</summary>${row("L1",esc(value("l1_curve"))||"—")}${row("L2",esc(value("l2_curve"))||"—")}<p class="small">Outdoor → supply temperature. The controller may apply additional corrections.</p></details></article>`;
}

function overview(){
  if(!v) return `<div class="grid">${lcd()}${card("Waiting for readings",`<p>${live.paused?"Select Start when the controller is ready.":live.usb?"Port detected. Readings will appear after identification and a complete polling cycle.":"Connect the serial adapter to this computer."}</p>
  ${row("Adapter",live.usb?"Port present":"Disconnected")}${row("Last attempt",time(live.last_try))}
  ${live.archive?'<div class="tip">You can inspect a saved recording offline.</div><br><button data-source="archive">Open recording →</button>':""}`)}</div>${connection() }`;
  const cards=["l1","l2","dhw"].map((k,i)=>{
    const main=k+"_supply", title=i===2?"Hot water":"Heating "+(i+1);
    const error=v.points[main]?.quality;
    const desc=value(main)!=null?"Supply":quality[error]||"No reading";
    const target=i===2?"dhw_setpoint":k+"_room_setpoint";
    const extra=(i===2 ? row("Setpoint",temp("dhw_target"))+row("Valve command",valve("dhw_valve_command"))
      : row("Room target",temp(k+"_room_target"))+row("Supply limits",field(k+"_supply_min")+"–"+field(k+"_supply_max")+" °C"))+
      (writable(target)?`<button class="change" data-cmd="edit" data-key="${target}">Change ${i===2?"setpoint":"room target"}</button>`:"");
    return `<article class="card"><div class="between"><h2>${title}</h2><span class="pill">${groups[i]}</span></div>
      <div class="big">${value(main)==null?"—":num(value(main))+" <em>°C</em>"}</div><div class="small">${desc}</div>${extra}</article>`;
  }).join("");
  return `<div class="grid">${lcd()}${curves()}</div><div class="grid thirds">${cards}</div>
    <div class="grid">${clockCard()}${card("Operating modes",groups.map((name,i)=>row(name,modeName(i))).join("")+'<p class="note">* Code 0 suggests automatic control. Check actual operation on site.</p>')}</div>`;
}

function clockCard(){
  const drift=v.drift;
  let diff=drift==null?"—":drift===0?"In sync":Math.abs(Math.trunc(drift/60))+" min "+Math.abs(drift%60)+" s "+(drift<0?"behind":"ahead");
  return card("Controller clock",row("Date and time",v.clock?stamp(v.clock):"—")+row("Offset from computer clock",diff)+row("Cycle finished",time(v.time))+'<p class="note">The time was sampled during the cycle. The panel leaves the clock unchanged.</p>');
}

function trend(){
  const options=Object.entries({...channels,dhw_valve_command:"DHW valve command"}).map(([k,name])=>`<option value="${k}" ${trendKey===k?"selected":""}>${name}</option>`).join("");
  const data=historyRows.map(r=>[Date.parse(r.time),r[trendKey]]);
  const vals=data.map(r=>r[1]).filter(x=>x!=null);
  let body="<p>Waiting for two valid samples.</p>";
  if(vals.length>=2 && data[0][0]<data[data.length-1][0]){
    const lo=data[0][0], hi=data[data.length-1][0], bottom=Math.floor(Math.min(...vals))-1, top=Math.ceil(Math.max(...vals))+1;
    const ticks=Array.from({length:5},(_,i)=>lo+i*(hi-lo)/4);
    body=plot([["#087267",data]],lo,hi,bottom,top,ticks,[bottom,(bottom+top)/2,top],channels[trendKey]||"Valve",time);
  }
  return `<article class="card"><div class="between"><h2>Trend · ${trendKey==="dhw_valve_command"?"%":"°C"}</h2>
    <select aria-label="Chart signal" id="trend">${options}</select></div>${body}
    <div class="between"><p class="small">${vals.length} readings · ${live.demo?"Demo":recordingActive()?"Recording":"This session"}</p><button data-cmd="export" ${historyRows.length?"":"disabled"}>Export CSV</button></div></article>`;
}

function measurements(){
  const rows=Object.entries(channels).map(([key,name],i)=>{
    const p=v.points[key];
    return tr([`<code>T${i+1}</code> ${name}`,temp(key),quality[p?.quality]||"Unavailable"]);
  }).join("");
  return card("Sensors",table(["Channel","Reading","Status"],rows)+
    '<p class="note">Input 6 may serve a different purpose on your installation. Zero can mean an unused input. The 865A marker does not identify the cause of a sensor fault.</p>')+
    `<div class="grid">${trend()}${card("Inputs and outputs",
      [1,2,3].map(i=>row("Digital input "+i,bit("digital_input_"+i))).join("")+
      [1,2].map(i=>row("Relay "+i,bit("relay_"+i))).join("")+
      ["l1","l2","dhw"].map((k,i)=>row(groups[i]+" valve command",valve(k+"_valve_command"))).join("")+
      '<p class="note">Input and relay bits show electrical states. Valve commands do not confirm physical position. Three-state actuators have no percentage reading.</p>')}</div>`;
}

function settingName(key){
  const prefix=key.split("_")[0], group={l1:"L1",l2:"L2",dhw:"DHW"}[prefix]||"Other";
  const suffix=group==="Other"?key:key.slice(prefix.length+1);
  let label=labels[suffix]||suffix;
  if(/^curve_[xy]\d$/.test(suffix)) label=(suffix[6]==="x"?"Curve outdoor temperature":"Curve supply temperature")+", point "+suffix[7];
  return {group,suffix,label};
}

function settings(){
  const needle=$("find").value.toLowerCase().trim(), chosen=$("group").value;
  const result=[];
  for(const item of v.fields){
    const {group,suffix,label}=settingName(item.key);
    if(chosen && group!==chosen) continue;
    if(![group,label,item.key,item.id].join(" ").toLowerCase().includes(needle))continue;
    let val=num(item.value, item.value.includes(".")?1:0)+" "+esc(item.unit);
    if(item.unit==="enum"){
      val="Code "+esc(item.value);
      if(suffix==="curve_type") val=({"0":"5 points","1":"3 points"})[item.value]||val;
      if(suffix==="motor_type") val=({"0":"Three-state","1":"0–10 V","2":"2–10 V"})[item.value]||val;
    }
    const cells=[`<span class="pill">${group}</span>`,esc(label),val,`<code>${item.id}[${item.offset}]</code>`];
    if(writes().enabled) cells.push(editCell(item));
    result.push(`<tr${editing===item.key?' class="editing"':""}>`+cells.map(c=>"<td>"+c+"</td>").join("")+"</tr>");
  }
  const heads=["Circuit","Setting","Value","ID [byte]",...(writes().enabled?["Change"]:[])];
  return changes()+card(`Settings · ${result.length} / ${v.fields.length}`,`<p class="small">Read ${stamp(recordingActive()?v.time:live.config_time)}. The field map is experimental. Some settings may differ on your firmware.</p>`+
    (result.length?table(heads,result.join("")):"<p>No matching settings.</p>"));
}

function editCell(item){
  if(!writable(item.key)) return '<span class="small">Read only</span>';
  const f=writes().fields[item.key];
  if(editing!==item.key) return `<button class="change" data-cmd="edit" data-key="${item.key}">Edit</button>`;
  const unit=esc(f.unit);
  if(confirming) return `<div class="editor"><span>${esc(item.value)} → <b>${esc(draft)}</b> ${unit}</span>
    <button class="primary" data-cmd="confirm" ${busy?"disabled":""}>${busy?"Writing…":live.demo?"Write to simulator":"Write to controller"}</button>
    <button data-cmd="cancel" ${busy?"disabled":""}>Cancel</button></div>`;
  return `<div class="editor"><input id="draft" type="number" inputmode="decimal" min="${f.min}" max="${f.max}" step="${f.step}" value="${esc(draft)}" aria-label="New value">
    <span class="small">${f.choices?Object.entries(f.choices).map(([v,s])=>v+" · "+esc(s)).join(", "):f.min+"…"+f.max+" "+unit}</span><button class="primary" data-cmd="review">Review</button><button data-cmd="cancel">Cancel</button>
    ${f.verified?"":'<span class="unverified" title="This byte position has not been confirmed by a write on a real controller.">Not verified on hardware</span>'}</div>`;
}

function changes(){
  const w=writes(), list=w.journal||[];
  if(!w.enabled && !list.length) return "";
  const names={verified:"Verified",not_applied:"Not applied",mismatch:"Readback differs",unknown:"Unknown, check controller"};
  const undone=new Set(list.filter(e=>e.undo_of&&e.result==="verified").map(e=>e.undo_of));
  const rows=list.map(e=>tr([time(e.time),esc(nice(e.key))+(e.undo_of?` <span class="small">(undo of #${e.undo_of})</span>`:""),
    `${esc(e.old)} → ${esc(e.new)} ${esc(e.unit==="enum"?"":e.unit)}`,
    `<span class="result ${e.result}">${names[e.result]||esc(e.result)}</span>`,
    !e.action&&e.result==="verified"&&!e.undo_of&&!undone.has(e.n)&&writable(e.key)&&e.generation===live.generation?`<button data-cmd="undo" data-n="${e.n}" ${busy?"disabled":""}>Undo</button>`:""])).join("");
  const intro=w.simulated?"Writes go to the in-memory simulator. They use the same checks and frames as the real controller."
    :"Each write reads the block twice, checks that the value is still the one shown, sends the block once and reads it back twice. Writes are logged to the journal file.";
  return card("Changes",`${notice?`<div class="notice ${notice.ok?"ok":"bad"}" role="status">${esc(notice.text)}</div>`:""}<p class="small">${intro}</p>`+
    (rows?table(["Time","Setting","Change","Result",""],rows):'<p class="small">No changes in this session.</p>'));
}

function scheduleView(){
  const labels={"L1 reduction":"L1 night setback","L2 reduction":"L2 night setback","DHW boost":"DHW boost","Relay 1":"Relay 1","Relay 2":"Relay 2"};
  const days=["Mon","Tue","Wed","Thu","Fri","Sat","Sun"];
  const events=[...(v.programs||[])].sort((a,b)=>a.minute-b.minute);
  const rows=events.map(ev=>tr([ev.time||"—",labels[ev.name]||"Unknown",ev.weekday_mask===127?"Every day":days.filter((d,i)=>ev.weekday_mask & (1<<i)).join(", ")||"No days",
    ev.action==="on"?"Start":ev.action==="off"?"End":"—"])).join("");
  const hint=v.programs==null?"Schedule unavailable.":"No events in the sampled schedule.";
  return card("Weekly schedule",(rows?table(["Time","Program","Days","Event"],rows):`<p>${hint}</p>`)+
    '<p class="note">Schedules use the controller clock. A scheduled event alone does not confirm a change in heating.</p>')+
    `<div class="grid">${clockCard()}${card("Schedule settings",["l1_night_reduction","l2_night_reduction","dhw_boost"].map((k,i)=>
    row(["L1 night setback","L2 night setback","DHW boost"][i],(field(k)??"—")+" °C")).join("")+'<p class="note">A setback of 0 °C leaves the target unchanged.</p>')}</div>`;
}

function connection(){
  const stats=live.diag?.stats;
  const details=row("Serial port",live.usb?"Connected":"Missing")+row("Link","4800 · 8N1")+row("Attempts",live.attempts??0)+
    row("Complete cycles",live.rounds??0)+row("Last attempt",time(live.last_try))+
    (live.error?row("Last error",esc(live.error)):"")+
    (stats?row("Last cycle replies",stats.accepted+" / "+stats.tx_frames)+row("Last response time",num(live.diag.last_response_ms)+" ms"):"");
  const help=`<p>The panel checks the serial adapter and the EH-203 separately.</p><ol class="tips">
    <li>Check the cable and verify that the adapter is set to RS-232.</li>
    <li>Close other applications using this port.</li>
    <li>Select Start. The first cycle takes about 20 seconds.</li>
    </ol><p class="note">${writes().enabled?"Supported settings are editable. Open the Finnish panel for schedules, relays and the clock.":"The panel only sends read requests. Restart it without --read-only to change setpoints. It cannot acknowledge alarms or change the clock."}</p>`;
  const raw=v?`<article class="card"><h2>${recordingActive()?"Recorded":"Controller"} details</h2>${row("Model",esc(v.device.model))}${row("Firmware",esc(v.device.firmware))}${row("Build date",esc(v.device.build_date))}
    <details><summary>Data blocks</summary>${table(["ID","Hex bytes"],Object.entries(v.raw).map(([id,hex])=>tr([id,`<code>${esc(hex)}</code>`])).join(""))}</details></article>`:"";
  if(live.demo)return card("Offline demo","<p>Start the panel with an explicit serial port to read a controller.</p>")+raw;
  return `<div class="grid">${card("Serial connection",details)}${card("Connection checks",help)}</div>${raw}`;
}

function render(force=false){
  const archive=recordingActive(), active=archive?recording:live;
  v=active?.view;
  historyRows=active?.history||[];
  const valid=live.usb && live.view && !failed && !live.error && !live.paused && Date.now()-Date.parse(live.view.time)<55000;
  fresh=!archive && !!valid;
  $("sources").hidden=!live.archive || live.demo;
  $("refresh").hidden=!!live.demo;
  $("refresh").disabled=!!(!live.paused && live.progress) || failed;
  $("pause").hidden=live.paused;
  $("buttonText").textContent=live.paused?"Start":"Read now";
  $("title").textContent=names[tab];
  $("status").className=valid?"status live":"status";
  $("status").textContent=failed?"Server offline":live.demo?"Demo":live.paused?"Paused":!live.usb?"No port":valid?"Connected":live.progress?"Reading":"No response";
  $("source").textContent="EH-203 · "+(live.demo?"Offline demo":archive?"Recording":fresh?"USB · Updated":v?"Last sample":"RS-232")+(v?" · "+stamp(v.time):"");
  let alert="";
  if(live.demo) alert="Demo only. All readings are simulated. No serial port is open.";
  else if(archive) alert="Recording "+stamp(v.time)+". These readings may come from a different EH-203.";
  else if(failed)alert="The local server is unavailable. Restart the panel.";
  else if(live.paused && !v && live.error)alert="Last attempt at "+time(live.last_try)+". "+live.error;
  else if(live.paused && v)alert="Paused. Showing the last complete cycle.";
  else if(!live.paused && !valid){
    alert=(!live.usb?"Serial port unavailable.":live.error||"Waiting for a complete cycle.")+
      (v?" Displayed values are stale.":"");
  }
  $("alert").hidden=!alert;
  $("alert").textContent=alert;
  $("filters").hidden=tab!==2||!v;
  $("mode").textContent=(live.demo?"Simulated writes":writes().enabled?"Guarded writes":"Read only")+" · No alarm monitoring";
  document.querySelectorAll("#sources button").forEach(el=>el.classList.toggle("selected",el.dataset.source===mode));
  document.querySelectorAll("nav button").forEach(el=>el.dataset.tab===String(tab)?el.setAttribute("aria-current","page"):el.removeAttribute("aria-current"));
  const sig=JSON.stringify([v?.time,tab,fresh,mode,failed,live.paused,live.usb,live.error,!v&&live.progress,(!v||tab===4)&&live.attempts,trendKey,editing,confirming,busy,notice,display.sig(),live.revision,live.needs_poll,(writes().journal||[]).length]);
  if(!force && sig===previous)return;
  previous=sig;
  const opened=[...$("view").querySelectorAll("details")].map(e=>e.open);
  const oldFocus=document.activeElement;
  const cmd=oldFocus?.dataset?.cmd;
  $("view").innerHTML=tab===4?connection():!v&&tab!==0?
    card(names[tab],'<p>Data will appear after the first complete cycle.</p><br>'+(live.archive?'<button data-source="archive">Open recording →</button>':'<button data-tab="4">Check connection</button>')):
    [overview,measurements,settings,scheduleView][tab]();
  if(!force)$("view").querySelectorAll("details").forEach((el,i)=>el.open=!!opened[i]);
  if(cmd) $("view").querySelector('[data-cmd="'+cmd+'"]')?.focus({preventScroll:true});
  if(oldFocus?.id==="trend") $("trend")?.focus({preventScroll:true});
  const input=$("draft");
  if(input){input.focus({preventScroll:!reveal});if(reveal)input.scrollIntoView({block:"center"});}
  reveal=false;
}

async function api(url,post=false,body=null){
  const headers={"X-Panel":"refresh"};
  if(body) headers["Content-Type"]="application/json";
  const response=await fetch("/api/"+url,post?{method:"POST",headers,body:body&&JSON.stringify(body)}:{});
  if(!response.ok){
    let message="Request failed ("+response.status+")";
    try{message=(await response.json()).error||message;}catch{}
    const err=Error(message);err.refused=true;throw err;
  }
  return response.json();
}
const nice=key=>{const n=settingName(key);return (n.group==="Other"?"":n.group+" · ")+n.label;};
async function change(url,body){
  busy=true;render();
  try{
    const e=await api(url,true,body);
    const ok=e.result==="verified";
    notice={ok,text:ok?`${nice(e.key)}: ${e.old} → ${e.new}, read back and verified.`
      :e.result==="not_applied"?`${nice(e.key)}: the controller kept ${e.old}. Nothing changed.`
      :e.result==="unknown"?`${nice(e.key)}: the write was sent, but it could not be read back. Check the controller display.`
      :`${nice(e.key)}: the readback did not match. Check the controller display.`};
    editing=null;confirming=false;
  }catch(err){
    notice={ok:false,text:err.refused?err.message:"The local server is unavailable."};
    confirming=false;
  }
  busy=false;
  await update();
  render(true);
}
let seq=0;
async function update(){
  const id=++seq;
  try {
    const data=await api("state");
    if(id!==seq)return;
    if(data.demo){
      const stale=!recording||data.revision!==revision;
      revision=data.revision;
      const preview=stale?await api("archive"):recording;
      if(id!==seq)return;
      recording=preview; mode="archive";
    }
    live=data; failed=false;
  }catch{failed=true;}
  render();
}
async function setSource(s){
  if(s==="archive" && !recording) recording=await api("archive");
  mode=s;tab=0;display.reset();render(true);
}
function download(){
  const keys=Object.keys(historyRows[0]);
  const rows=historyRows.map(r=>keys.map(k=>String(r[k]??"")).join(";"));
  const blob=new Blob(["\ufeff"+[keys.join(";"),...rows].join("\r\n")],{type:"text/csv;charset=utf-8"});
  const link=document.createElement("a");
  link.download="EH203-"+(live.demo?"demo":recordingActive()?"recording":"readings")+".csv";
  link.href=URL.createObjectURL(blob);link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1000);
}
function review(){
  const f=writes().fields[editing], n=Number(draft);
  let problem=null;
  if(draft===""||!Number.isFinite(n)) problem="Enter a number.";
  else if(n<f.min||n>f.max) problem=`Allowed range is ${f.min} to ${f.max} ${f.unit}.`;
  else if(Math.abs((n-f.min)/f.step-Math.round((n-f.min)/f.step))>1e-9) problem=`Use steps of ${f.step} ${f.unit}.`;
  else if(f.choices&&!Object.hasOwn(f.choices,n)) problem="Select a listed code.";
  else if(n===Number(field(editing))) problem="That is the current value.";
  notice=problem?{ok:false,text:problem}:null;
  confirming=!problem;
  render(true);
}
document.addEventListener("click",async ev=>{
  const btn=ev.target.closest("button");if(!btn)return;
  const {cmd,source,tab:next}=btn.dataset;
  if(next!=null){tab=Number(next);render(true);return;}
  if(cmd==="export")return download();
  if(["group","up","down","minus","plus","ok","esc","info"].includes(cmd))return screenKey(cmd);
  if(cmd==="edit"){editing=btn.dataset.key;expectedRaw=v.fields.find(f=>f.key===editing)?.raw;generation=live.generation;reveal=true;draft=field(editing)??"";confirming=false;notice=null;tab=2;$("find").value="";$("group").value="";render(true);return;}
  if(cmd==="cancel"){editing=null;confirming=false;render(true);return;}
  if(cmd==="review")return review();
  if(cmd==="confirm"){
    return change("write",{key:editing,value:draft,expected:expectedRaw,generation});
  }
  if(cmd==="undo"){if(!window.confirm("Restore the previous controller value?"))return;notice=null;return change("undo",{n:Number(btn.dataset.n)});}
  try{
    if(source)return await setSource(source);
    if(btn.id==="refresh"||btn.id==="pause"){
      await api(btn.id,true);
      if(btn.id==="refresh" && recordingActive()){mode="live";tab=0;}
      await update();
    }
  }catch{failed=true;render();}
});
document.addEventListener("keydown",ev=>{
  if(ev.target.id==="draft"&&ev.key==="Enter"){ev.preventDefault();review();return;}
  if(editing&&ev.key==="Escape"){editing=null;confirming=false;render(true);return;}
  if(ev.altKey||ev.metaKey||ev.ctrlKey||["INPUT","SELECT"].includes(ev.target.tagName))return;
  if(tab===0&&v){
    const k=EH203Display.keyFor(ev);
    if(k&&!(ev.key==="Enter"&&ev.target.tagName==="BUTTON")){ev.preventDefault();return screenKey(k);}
  }
  if(ev.key==="Escape"){tab=0;render();}
});
$("find").oninput=$("group").onchange=()=>render(true);
$("view").addEventListener("input",ev=>{if(ev.target.id==="draft")draft=ev.target.value;});
$("view").onchange=ev=>{if(ev.target.id==="trend"){trendKey=ev.target.value;render();}};
update();
setInterval(update,2000);
window.addEventListener("pageshow",()=>update());
document.addEventListener("visibilitychange",()=>{if(!document.hidden)update();});
