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
let ui={circ:0, stack:[{type:"basic"}], edit:null, msg:null, msgUntil:0};
let reveal=false, editing=null, draft="", confirming=false, busy=false, notice=null, revision=null;
const writes = () => live.writes || {enabled:false, fields:{}, journal:[]};
const writable = key => writes().enabled && !!writes().fields[key] && (live.demo || !recordingActive());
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
const COLS=16, CIRC=["H1","H2","HW"], PREFIX=["l1","l2","dhw"];
const pad = (label,val="",w=COLS) => { val=String(val); return (label+" ".repeat(w)).slice(0,Math.max(0,w-val.length))+val; };
const deg = (n,dec=0,comma=false) => { if(n==null) return "-"; const s=Number(n).toFixed(dec); return comma?s.replace(".",","):s; };
const lcdTemp = key => value(key)==null ? "-" : deg(value(key),0)+"°C";
const actuator = i => value(PREFIX[i]+"_valve_command");
const modeLine = i => !v?.modes ? "" : v.modes[i]===0 ? "Automatic" : "Mode "+v.modes[i];
const MEAS = [["H1 Supply","l1_supply",0],["H1 Room","l1_room",1],["H1 Ret.water","l1_return",0],["Outdoor","outdoor",0],
  ["H2 Supply","l2_supply",0],["Cold water","t6",0],["HW Supply","dhw_supply",0],["HWcircul.wat","dhw_return",0],
  ["H2 Return","t9",0],["DH ReturnHE3","t10",0],["DH ReturnHE2","t11",0]];
const SELECT_H = ["Heating curve","Settings","Measurements","Info water temp","DH Energy meas.","Operat. modes",
  "Clock functions","Language/kieli","Type info","Start function","Mainten. mode"];
const SELECT_HW = ["Settings","Measurements","Operat. modes","Clock functions","Type info"];
const DAYS=["Sunday","Monday","Tuesday","Wednesday","Thursday","Friday","Saturday"];

// Each row: {text} plain, or {label,key,fmt} a setting (editable when allowlisted).
function setRow(label,key,dec=0,suffix=""){
  const raw=field(key); return {label,key,dec,suffix,val:raw==null?null:Number(raw)};
}
function screenRows(s){
  const c=CIRC[ui.circ], p=PREFIX[ui.circ];
  switch(s.type){
    case "select": return {title:c+" Select",rows:(ui.circ===2?SELECT_HW:SELECT_H).map(text=>({text,open:text}))};
    case "Heating curve": {
      const five=field(p+"_curve_type")==="0";
      const pts=five?[1,2,3,4,5]:[1,3,5];
      const xs={1:-20,5:20,...(five?{2:Number(field(p+"_curve_x2")),3:Number(field(p+"_curve_x3")),4:Number(field(p+"_curve_x4"))}:{3:0})};
      return {title:c+" Curve:",curve:true,rows:pts.map(i=>{const x=xs[i];
        return {...setRow(((x>0?"+":"")+x).padStart(3)+" =",p+"_curve_y"+i,0,"°C"),compact:true};})};
    }
    case "Settings":
      if(ui.circ===2) return {title:pad("HW Settings","°C"),rows:[setRow("DomHot wat","dhw_setpoint",1)]};
      return {title:c+" Settings",rows:[setRow("Room temp.",p+"_room_setpoint",1),setRow("Temp drop(w)",p+"_night_reduction"),
        setRow("Min.limit",p+"_supply_min"),setRow("Max.limit",p+"_supply_max"),setRow("Parall.shift",p+"_parallel_shift"),
        ...(p==="l1"?[setRow("RoomCompens.","l1_room_gain",1)]:[]),setRow("Autumn dry",p+"_autumn_drying"),
        setRow("Valve close",p+"_summer_valve_close")].filter(r=>r.val!=null)};
    case "Measurements": {
      const rows=MEAS.filter(([,k])=>value(k)!=null).map(([l,k,d])=>({text:pad(l,deg(value(k),d,true),COLS-1)}));
      PREFIX.forEach((k,i)=>{const a=actuator(i); if(a!=null) rows.push({text:pad("Actuator"+CIRC[i],a+"%",COLS-1)});});
      return {title:pad("Measurements","°C"),rows:rows.length?rows:[{text:"No readings"}]};
    }
    case "Operat. modes": {
      const names=ui.circ===2?["Automatic oper.","No temp. incr.","Contin.incr.","Manual mech.","Manual electr."]
        :["Automatic oper.","Nominal oper.","Reduced oper.","Stand-by","Manual mech.","Manual electr."];
      const code=v?.modes?.[ui.circ];
      return {title:c+" Operat.modes",readonly:"Read only",rows:[...names.map((n,i)=>({text:(i===0&&code===0?"*":"")+n})),
        ...(code!=null&&code!==0?[{text:"Code "+code+" (?)"}]:[])]};
    }
    case "Clock functions": {
      const t=v?.clock?new Date(v.clock):null;
      return {title:"Time/ Date",readonly:"Read only",rows:t?[{text:String(t.getHours()).padStart(2,"0")+":"+String(t.getMinutes()).padStart(2,"0")+" hr:min"},
        {text:String(t.getDate()).padStart(2,"0")+"/"+String(t.getMonth()+1).padStart(2,"0")+" da/mo"},{text:t.getFullYear()+" "+DAYS[t.getDay()]}]:[{text:"Not read"}]};
    }
    case "Type info": return {title:"Type info",readonly:"Read only",rows:[{text:v?.device?.model||"EH-203"},{text:"Ver "+(v?.device?.firmware||"?")},{text:v?.device?.build_date||""}]};
    default: return {title:s.type,readonly:"Not available",rows:[{text:"Not available"},{text:"over RS-232."}]};
  }
}
function fmtRow(r,editingThis){
  if(r.text!=null) return r.text;
  const val=editingThis?ui.edit.value:r.val;
  if(r.compact) return r.label+" "+deg(val,r.dec)+r.suffix;
  return pad(r.label,deg(val,r.dec)+(r.suffix||""),COLS-1);
}
function lcdLines(){
  // Returns 4 strings of 16 chars plus a column index range to blink.
  const s=ui.stack[ui.stack.length-1], i=ui.circ, c=CIRC[i];
  if(s.type==="basic"){
    const main=i===2?"dhw_supply":PREFIX[i]+"_supply";
    return {lines:[pad(c+" "+modeLine(i)),pad(" Outdoor",lcdTemp("outdoor")),pad(" SupplyTemp",lcdTemp(main)),">Selection"]};
  }
  const sc=screenRows(s), n=sc.rows.length;
  s.sel=Math.min(s.sel||0,Math.max(0,n-1));
  s.top=Math.max(0,Math.min(s.top||0,s.sel,n-3));
  if(s.sel>s.top+2) s.top=s.sel-2;
  const lines=[pad(sc.title)], blink=[];
  for(let k=0;k<3;k++){
    const idx=s.top+k, r=sc.rows[idx];
    if(!r){lines.push(pad(""));continue;}
    const ed=ui.edit&&ui.edit.key===r.key&&idx===s.sel;
    const text=fmtRow(r,ed);
    lines.push(pad((idx===s.sel?">":" ")+text.slice(0,COLS-1)));
    if(ed){const len=(deg(ui.edit.value,r.dec)+(r.suffix||"")).length, at=r.compact?1+r.label.length+1:COLS-len; blink.push([k+1,at,at+len]);}
  }
  return {lines,blink,curve:sc.curve,more:[s.top>0,s.top+3<n]};
}
function curveSvg(){
  const p=PREFIX[ui.circ];
  const pts=(value(p+"_curve")||"").split(", ").filter(Boolean).map(s=>s.split("→").map(Number));
  if(pts.length<2) return "";
  const x=t=>4+(20-t)*52/40, y=t=>60-(Math.min(85,Math.max(15,t))-15)*56/70;
  return `<polyline points="${pts.map(([a,b])=>x(a)+","+y(b)).join(" ")}" fill="none" stroke="currentColor" stroke-width="2"/>`;
}
function lcd(){
  const l=lcdLines();
  if(ui.msg&&Date.now()<ui.msgUntil) l.lines[3]=pad(ui.msg);
  const rows=l.lines.map((line,k)=>{
    const b=(l.blink||[]).find(z=>z[0]===k&&!busy);
    const t=b?esc(line.slice(0,b[1]))+`<span class="blink">${esc(line.slice(b[1],b[2]))}</span>`:esc(line);
    return `<div class="ln">${t}</div>`;
  }).join("");
  // Right-hand scale: actuator pillar on the basic display, the heating curve on the curve screen.
  const a=ui.circ<3?actuator(ui.circ):null, motor=value(PREFIX[ui.circ]+"_motor");
  const pillar=a==null?"":`<rect x="58" y="${60-a*0.56}" width="6" height="${a*0.56}" fill="currentColor"/>`;
  const side=`<svg class="scale" viewBox="0 0 80 74" aria-hidden="true">
      <path d="M66 4V60M66 4h3M66 18h3M66 32h3M66 46h3M66 60h3M4 62v3M30 62v3M56 62v3" stroke="currentColor" fill="none" stroke-width="1.3"/>
      ${l.curve?curveSvg():pillar}
      <text x="72" y="7">80</text><text x="72" y="21">65</text><text x="72" y="35">50</text><text x="72" y="49">35</text><text x="72" y="63">20</text>
      <text x="1" y="73">20</text><text x="27" y="73">0</text><text x="49" y="73">-20</text><text x="70" y="73">°C</text></svg>`;
  const scroll=l.more?`<span class="more">${l.more[0]?"▲":"&nbsp;"}<br>${l.more[1]?"▼":"&nbsp;"}</span>`:"";
  const body=v?`<div class="chars">${rows}</div>${scroll}${side}`
    :`<div class="chars"><div class="ln">${esc(pad("EH-203 RS-232"))}</div><div class="ln">${esc(pad(" Port",live.usb?"OK":"missing"))}</div>
      <div class="ln">${esc(pad(" Status",live.paused?"paused":live.progress?.[0]?live.progress.join("/"):live.error?"no reply":"wait"))}</div>
      <div class="ln">${esc(pad(live.paused?" Select Start":" Reading..."))}</div></div>${side}`;
  return `<article class="ouman" aria-label="EH-203 front panel">
    <div class="brandline"><span>OUMAN</span><span class="state ${fresh?"ok":""}" title="Data source">${badge().toUpperCase()}</span><span>EH-203</span></div>
    <div class="lcd" role="img" aria-label="${esc(l.lines.join(" | "))}">${body}</div>
    <div class="pad">
      <button class="k group" data-cmd="group" title="Next circuit H1 / H2 / HW (G)" aria-label="Group select"><svg viewBox="0 0 24 24" width="22" height="22"><path d="M4 11l8-7 8 7v9H4z M9 20v-6h6v6" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/></svg></button>
      <div class="rocker"><button class="k" data-cmd="up" title="Browse up (↑)" aria-label="Browse up">▲</button><button class="k" data-cmd="down" title="Browse down (↓)" aria-label="Browse down">▼</button></div>
      <button class="k oval" data-cmd="minus" title="Decrease (←)" aria-label="Decrease">−</button>
      <button class="k ok" data-cmd="ok" title="OK (Enter)" aria-label="OK">OK</button>
      <button class="k oval" data-cmd="plus" title="Increase (→)" aria-label="Increase">+</button>
      <div class="side"><button class="k small" data-cmd="esc" title="Back (Esc)" aria-label="Escape">ESC</button><button class="k small" data-cmd="info" title="Info (I)" aria-label="Info">i</button></div>
    </div></article>`;
}
function flash(text,ms=2500){ui.msg=text;ui.msgUntil=Date.now()+ms;setTimeout(()=>render(true),ms+50);}
function current(){
  const s=ui.stack[ui.stack.length-1];
  if(s.type==="basic") return {s};
  const sc=screenRows(s); return {s,sc,row:sc.rows[s.sel||0]};
}
function screenKey(cmd){
  if(!v||busy) return;
  const {s,sc,row}=current();
  ui.msg=null;
  if(cmd==="group"){ if(ui.edit) return; ui.circ=(ui.circ+1)%3; ui.stack=[ui.stack[0]]; if(s.type!=="basic") ui.stack.push({type:"select"}); return render(true); }
  if(cmd==="esc"){ if(ui.edit){ui.edit=null;} else if(ui.stack.length>1) ui.stack.pop(); return render(true); }
  if(s.type==="basic"){
    if(cmd==="ok") ui.stack.push({type:"select",sel:0});
    else if(cmd==="plus") ui.stack.push({type:"Measurements",sel:0});
    else if(cmd==="info") flash(writes().enabled?"Writes enabled":"Read only");
    return render(true);
  }
  if(ui.edit){
    const f=writes().fields[ui.edit.key];
    if(cmd==="plus"||cmd==="minus"||cmd==="up"||cmd==="down"){
      const dir=(cmd==="plus"||cmd==="up")?1:-1;
      const next=Math.round((ui.edit.value+dir*f.step)/f.step)*f.step;
      ui.edit.value=Math.min(f.max,Math.max(f.min,Number(next.toFixed(3))));
    }else if(cmd==="ok"){
      if(ui.edit.value===ui.edit.start){ui.edit=null;}
      else return screenWrite(ui.edit.key,ui.edit.value);
    }else if(cmd==="info") flash(`${f.min}...${f.max} step ${f.step}`);
    return render(true);
  }
  const n=sc.rows.length;
  if(cmd==="up"||cmd==="down"){ s.sel=((s.sel||0)+(cmd==="down"?1:-1)+n)%n; return render(true); }
  if(cmd==="info"){
    if(row?.key) flash(writable(row.key)?`${writes().fields[row.key].min}...${writes().fields[row.key].max}`:"Read only");
    else flash(sc.readonly||"OK = open");
    return render(true);
  }
  if(cmd==="ok"||cmd==="plus"||cmd==="minus"){
    if(row?.open){ if(cmd==="ok") ui.stack.push({type:row.open,sel:0}); return render(true); }
    if(row?.key){
      if(!writable(row.key)){ flash(writes().enabled?"Read only":"Writes are off"); return render(true); }
      if(row.val==null){ flash("No value"); return render(true); }
      if(cmd==="ok") ui.edit={key:row.key,value:row.val,start:row.val};
      return render(true);
    }
    if(cmd==="ok") flash(sc.readonly||"Read only");
    return render(true);
  }
}
async function screenWrite(key,val){
  const item=v.fields.find(f=>f.key===key), value=Number(val).toFixed(decimals(key));
  busy=true; flash("Saving...",60000); render(true);
  try{
    const e=await api("write",true,{key,value,expected:item.raw});
    busy=false;
    flash(e.result==="verified"?"Saved, verified":e.result==="not_applied"?"Not applied":"Check controller",4000);
  }catch(err){
    busy=false; flash((err.refused?err.message:"Server offline").slice(0,COLS),5000);
  }
  ui.edit=null;
  await update();
  render(true);
}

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
    <div class="between"><p class="small">${vals.length} readings · ${live.demo?"Demo":recordingActive()?"Recording":"This session"}</p><button data-cmd="export">Export CSV</button></div></article>`;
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
    <span class="small">${f.min}…${f.max} ${unit}</span><button class="primary" data-cmd="review">Review</button><button data-cmd="cancel">Cancel</button>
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
    e.result==="verified"&&!e.undo_of&&!undone.has(e.n)&&w.enabled?`<button data-cmd="undo" data-n="${e.n}" ${busy?"disabled":""}>Undo</button>`:""])).join("");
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
    </ol><p class="note">${writes().enabled?"Setting writes are enabled for a limited list of setpoints. The panel cannot acknowledge alarms or change the clock.":"The panel only sends read requests. Start it with --allow-writes to change setpoints. It cannot acknowledge alarms or change the clock."}</p>`;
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
  const sig=JSON.stringify([v?.time,tab,fresh,mode,failed,live.paused,live.usb,live.error,!v&&live.progress,(!v||tab===4)&&live.attempts,trendKey,editing,confirming,busy,notice,ui,ui.msg&&Date.now()<ui.msgUntil,live.revision,(writes().journal||[]).length]);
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
  mode=s;tab=0;ui={circ:0,stack:[{type:"basic"}],edit:null,msg:null,msgUntil:0};render(true);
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
  if(cmd==="edit"){editing=btn.dataset.key;reveal=true;draft=field(editing)??"";confirming=false;notice=null;tab=2;$("find").value="";$("group").value="";render(true);return;}
  if(cmd==="cancel"){editing=null;confirming=false;render(true);return;}
  if(cmd==="review")return review();
  if(cmd==="confirm"){
    const item=v.fields.find(f=>f.key===editing);
    return change("write",{key:editing,value:draft,expected:item.raw});
  }
  if(cmd==="undo"){notice=null;return change("undo",{n:Number(btn.dataset.n)});}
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
    const k={ArrowUp:"up",ArrowDown:"down",ArrowLeft:"minus",ArrowRight:"plus","-":"minus","+":"plus",Enter:"ok",Escape:"esc",g:"group",G:"group",i:"info",I:"info"}[ev.key];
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
