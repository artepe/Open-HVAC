"use strict";
// Ouman EH-203 front panel emulation, shared by the OpenHVAC EH-203 panel and Service Pro Studio.
// A 16 x 4 character LCD with the menus of the Ouman EH-203 user manual. The controller's own
// screen cannot be read over RS-232: every screen is rebuilt from the values read from it.
// ctx: view() current reading, live() server state, writes() write capabilities,
//      writable(key), write({key,value,expected}) -> journal entry, refresh(), render(force),
//      badge() source label, fresh() data is current.
function EH203Display(ctx){
  const esc = s => String(s ?? "").replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;").replaceAll('"',"&quot;");
  let ui={circ:0, stack:[{type:"basic"}], edit:null, msg:null, msgUntil:0}, busy=false, v=null, live={};
  const writes=()=>ctx.writes(), writable=key=>ctx.writable(key), render=force=>ctx.render(force);
  const value = key => v?.points?.[key]?.value;
  const fi=!!ctx.fi;
  const item = key => v?.fields?.find(f=>f.key===key) || v?.controls?.find(f=>f.key===key);
  const field = key => item(key)?.value;
  const decimals = key => writes().fields[key].step<1?1:0;
const COLS=16, CIRC=fi?["L1","L2","LV"]:["H1","H2","HW"], PREFIX=["l1","l2","dhw"];
const pad = (label,val="",w=COLS) => { val=String(val); return (label+" ".repeat(w)).slice(0,Math.max(0,w-val.length))+val; };
const deg = (n,dec=0,comma=false) => { if(n==null) return "-"; const s=Number(n).toFixed(dec); return comma?s.replace(".",","):s; };
// Like the controller: "err" for a sensor fault, "-" when there is no reading.
const lcdTemp = key => value(key)!=null ? deg(value(key),0)+"°C" : v?.points?.[key]?.quality==="sensor_fault_marker" ? "err" : "-";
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
// Group the native settings by function. The same catalogue drives the full-size editor.
function servicePage(s,p,c){
  const cfg=writes().fields;
  const keys=Object.keys(cfg).filter(k=>item(k) && (!/^(l1|l2|dhw)_/.test(k)||k.startsWith(p+"_")));
  const groups=[...new Set(keys.map(k=>cfg[k].group).filter(Boolean))];
  const rows=list=>list.map(text=>({text,open:text}));
  if(s.type==="select"){
    const primary=["Asetusarvot","Säätökäyrä","Ohjaukset"].filter(g=>groups.includes(g));
    return {title:c+" Valinta",rows:rows([...primary,"Mittaukset",...(p!=="dhw"?["Menovesi-info"]:[]),
      ...groups.filter(g=>!primary.includes(g)),"Kellotoiminnot","Viikko-ohjelma","Tyyppitiedot"])};
  }
  if(groups.includes(s.type)){
    const three=field(p+"_curve_type")==="1";
    const list=keys.filter(k=>cfg[k].group===s.type);
    if(s.type==="Asetusarvot") list.sort((a,b)=>Number(b.endsWith("_setpoint"))-Number(a.endsWith("_setpoint")));
    return {title:c+" "+s.type,curve:s.type==="Säätökäyrä",rows:list.map(k=>{
      const f=cfg[k], num=Number(field(k)), y=k.match(/_curve_y(\d)$/);
      const inactive=three&&(/_curve_x/.test(k)||/_curve_y[24]/.test(k));
      const x=y?({1:-20,5:20,...(three?{3:0}:{})}[y[1]]??field(p+"_curve_x"+y[1])):null;
      const label=inactive?"·"+f.short:y?(x>0?"+":"")+x+"° ulko":f.short;
      return {...setRow(label,k,decimals(k)),choice:f.choices,code:num};
    })};
  }
  if(s.type==="Mittaukset"){
    const labels=["L1 Meno","L1 Huone","L1 Paluu","Ulko","L2 Meno","Mittaus 6","LV Meno","LV Kierto","Mittaus 9","Mittaus 10","Mittaus 11"];
    const list=MEAS.map(([,k],i)=>({text:pad(labels[i],value(k)!=null?deg(value(k),1,true):lcdTemp(k),15)}));
    for(let i=0;i<3;i++) if(actuator(i)!=null)list.push({text:pad(CIRC[i]+" moottori",actuator(i)+"%",15)});
    if(value("l2_room_bus")!=null)list.push({text:pad("L2 väylä",deg(value("l2_room_bus"),1,true),15)});
    return {title:"Mittaukset    °C",rows:list};
  }
  if(s.type==="Menovesi-info"){
    const list=ctx.terms?.(p)||[];
    return {title:c+" Meno-info",rows:list.length?list.map(([name,t])=>({text:pad(name,t+"°",15)})):
      [{text:pad("Tavoite",lcdTemp(p+"_target"),15)}]};
  }
  if(s.type==="Kellotoiminnot")return {title:"Kello ja päivä",rows:[
    {text:v.clock?.slice(11,19)||"Ei kellonaikaa"},{text:v.clock?.slice(0,10)||"—"},
    {text:["Su","Ma","Ti","Ke","To","Pe","La"][v.weekday]||"—"}]};
  if(s.type==="Viikko-ohjelma"){
    const ev=(v.programs||[]).filter(e=>e.time);
    return {title:"Viikko-ohjelma",rows:ev.length?ev.flatMap(e=>[
      {text:e.time+" "+["L1","L2","LV","R1","R2"][e.code&15]+(e.action==="on"?" Alku":" Loppu")},
      {text:["Ma","Ti","Ke","To","Pe","La","Su"].map((d,i)=>e.weekday_mask&(1<<i)?d:"--").join("")}]):[{text:"Ei tapahtumia"}]};
  }
  if(s.type==="Tyyppitiedot")return {title:"Tyyppitiedot",rows:[{text:v.device.model},{text:"Versio "+v.device.firmware},{text:v.device.build_date}]};
  return {title:"EH-203",rows:[{text:"Ei tietoja"}]};
}
function screenRows(s){
  const c=CIRC[ui.circ], p=PREFIX[ui.circ];
  if(fi) return servicePage(s,p,c);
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
  if(r.choice){
    const show=r.key.endsWith("_curve_type")?(val===1?"3":"5"):String(val);
    return pad(r.label,show,15);
  }
  if(fi)return pad(r.label,deg(val,r.dec,true),15);
  if(r.compact) return r.label+" "+deg(val,r.dec)+r.suffix;
  return pad(r.label,deg(val,r.dec)+(r.suffix||""),COLS-1);
}
function cfgMode(p,i){
  const code=v?.modes?.[i];
  return writes().fields[p+"_mode"]?.choices?.[code]||("Tapa "+(code??"—"));
}
function lcdLines(){
  // Returns 4 strings of 16 chars plus a column index range to blink.
  const s=ui.stack[ui.stack.length-1], i=ui.circ, c=CIRC[i];
  if(s.type==="basic"){
    const main=i===2?"dhw_supply":PREFIX[i]+"_supply";
    if(fi) {
      const mode=cfgMode(PREFIX[i],i);
      return {lines:[pad(c+" "+mode),pad(" Ulkolämpö",lcdTemp("outdoor")),pad(" Menovesi",lcdTemp(main)),">Valinta"]};
    }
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
  const wait=fi&&!v?`<div class="chars"><div class="ln">EH-203 RS-232</div><div class="ln">${pad(" USB",live.usb?"OK":"Ei löydy")}</div>
    <div class="ln">${pad(live.paused?" Tauolla":live.progress?" Luen "+live.progress.join("/"):" Ei vastausta")}</div><div class="ln">${live.paused?" Valitse Yhdistä":" Odota…"}</div></div>${side}`:body;
  return `<article class="ouman" aria-label="EH-203 front panel">
    <div class="brandline"><span>OUMAN</span><span class="state ${ctx.fresh()?"ok":""}" title="Data source">${esc(ctx.badge().toUpperCase())}</span><span>EH-203</span></div>
    <div class="lcd" role="img" aria-label="${esc(l.lines.join(" | "))}">${wait}</div>
    <div class="pad">
      <button class="k group" data-cmd="group" title="Next circuit H1 / H2 / HW (G)" aria-label="Group select"><svg viewBox="0 0 24 24" width="22" height="22"><path d="M4 11l8-7 8 7v9H4z M9 20v-6h6v6" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/></svg></button>
      <div class="rocker"><button class="k" data-cmd="up" title="Browse up (↑)" aria-label="Browse up">▲</button><button class="k" data-cmd="down" title="Browse down (↓)" aria-label="Browse down">▼</button></div>
      <button class="k oval" data-cmd="minus" title="Decrease (←)" aria-label="Decrease">−</button>
      <button class="k ok" data-cmd="ok" title="OK (Enter)" aria-label="OK">OK</button>
      <button class="k oval" data-cmd="plus" title="Increase (→)" aria-label="Increase">+</button>
      <div class="side"><button class="k small" data-cmd="esc" title="Back (Esc)" aria-label="Escape">ESC</button><button class="k small" data-cmd="info" title="Info (I)" aria-label="Info">i</button></div>
    </div></article>`;
}
function flash(text,ms=2500){
  if(fi)text=({"Writes enabled":"Kirjoitus päällä","Read only":"Vain luku","OK = open":"OK = avaa","Writes are off":"Vain luku","No value":"Ei tietoa"})[text]||text;
  ui.msg=text;ui.msgUntil=Date.now()+ms;setTimeout(()=>render(true),ms+50);}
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
    else if(cmd==="plus") ui.stack.push({type:fi?"Mittaukset":"Measurements",sel:0});
    else if(cmd==="info") flash(fi&&live.demo?"Harjoitustila":writes().enabled?"Writes enabled":"Read only");
    return render(true);
  }
  if(ui.edit){
    const f=writes().fields[ui.edit.key];
    if(cmd==="plus"||cmd==="minus"||cmd==="up"||cmd==="down"){
      const dir=(cmd==="plus"||cmd==="up")?1:-1;
      if(f.choices){
        const choices=Object.keys(f.choices).map(Number);
        const j=choices.indexOf(ui.edit.value);
        ui.edit.value=choices[(j+dir+choices.length)%choices.length];
        return render(true);
      }
      const next=Math.round((ui.edit.value+dir*f.step)/f.step)*f.step;
      ui.edit.value=Math.min(f.max,Math.max(f.min,Number(next.toFixed(3))));
    }else if(cmd==="ok"){
      if(!writable(ui.edit.key)){ui.edit=null;flash(fi?"Lue uudelleen":"Read again");}
      else if(ui.edit.value===ui.edit.start){ui.edit=null;}
      else return screenWrite(ui.edit.key,ui.edit.value);
    }else if(cmd==="info") flash(fi?f.min+"…"+f.max+" / "+f.step:f.min+"..."+f.max+" step "+f.step);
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
      if(cmd==="ok") ui.edit={key:row.key,value:row.val,start:row.val,raw:item(row.key).raw,generation:live.generation};
      return render(true);
    }
    if(cmd==="ok") flash(sc.readonly||"Read only");
    return render(true);
  }
}
async function screenWrite(key,val){
  const expected=ui.edit.raw, value=Number(val).toFixed(decimals(key));
  if(ctx.review){
    const edit=ui.edit;
    ui.edit=null;render(true);
    return ctx.review(key,value,expected,edit.generation);
  }
  if(!window.confirm(key+" · "+ui.edit.start+" → "+value+"\nConfirm change?"))return;
  busy=true; flash("Saving...",60000); render(true);
  try{
    const e=await ctx.write({key,value,expected,generation:ui.edit.generation});
    flash(e.result==="verified"?"Saved, verified":e.result==="not_applied"?"Not applied":"Check controller",4000);
  }catch(err){
    flash(String(err.refused?err.message:"Server offline").slice(0,COLS),5000);
  }
  busy=false; ui.edit=null;
  try{ await ctx.refresh(); }catch{}
  render(true);
}
  const sync=()=>{v=ctx.view(); live=ctx.live()||{};};
  return {
    html(){sync(); return lcd();},
    key(cmd){sync(); return screenKey(cmd);},
    reset(){ui={circ:0, stack:[{type:"basic"}], edit:null, msg:null, msgUntil:0};},
    sig(){return JSON.stringify([ui, !!(ui.msg&&Date.now()<ui.msgUntil), busy]);},
    choose(i){if(!busy&&!ui.edit&&[0,1,2].includes(i)){ui.circ=i;ui.stack=[{type:"basic"}];ui.msg=null;render(true);}},
    get circuit(){return ui.circ;},
    selection(){
      sync();
      if(!v)return null;
      const {row}=current();
      if(!row?.key)return null;
      return {key:row.key,value:ui.edit?.value??row.val,editing:!!ui.edit};
    },
    get busy(){return busy;},
    get editing(){return !!ui.edit;},
  };
}
// Keyboard shortcuts for the front panel keys.
EH203Display.keyFor = ev => ({ArrowUp:"up",ArrowDown:"down",ArrowLeft:"minus",ArrowRight:"plus","-":"minus","+":"plus",
  Enter:"ok",Escape:"esc",g:"group",G:"group",i:"info",I:"info"})[ev.key];
