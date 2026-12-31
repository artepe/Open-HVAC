"use strict";
// This page rebuilds the menu from confirmed readings. No keypress ever goes to the serial port.
const studio = window.EH203Studio;
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;").replaceAll('"',"&quot;");
const n = (v, d=0) => v == null ? "—" : Number(v).toLocaleString("fi-FI",{minimumFractionDigits:d,maximumFractionDigits:Math.max(2,d)});
const tm = iso => iso ? new Date(iso).toLocaleTimeString("fi-FI",{hour12:false}).replaceAll(".",":") : "—";
const day = ["su","ma","ti","ke","to","pe","la"];
const tabs = [studio?"Etupaneeli":"Varanäyttö","Mittaukset","Asetukset","Säätökäyrät","Ohjaukset","Kello ja ohjelmat","Muutosloki","Yhteys"];
const sensors = {outdoor:"Ulkolämpötila",l1_supply:"L1 · Menovesi",l1_room:"L1 · Huone",l1_return:"L1 · Paluuvesi",
  l2_supply:"L2 · Menovesi",l2_room_bus:"L2 · Väylän huonearvo",dhw_supply:"LV · Käyttövesi",dhw_return:"LV · Kierto / ennakointi",
  t6:"Mittaus 6",t9:"Mittaus 9",t10:"Mittaus 10",t11:"Mittaus 11"};
const outputs = {l1_valve_command:"L1 · Moottorin ohjaus",l2_valve_command:"L2 · Moottorin ohjaus",dhw_valve_command:"LV · Moottorin ohjaus"};
const statusNames={pending:"Tarkista kellonaika seuraavan minuutinvaihdon jälkeen",verified:"Varmennettu",not_applied:"Ei muuttunut",mismatch:"Takaisinluku poikkesi",unknown:"Tulos epäselvä"};
const circuits=["l1","l2","dhw"], groups=["L1","L2","LV"];
const group = k => groups[circuits.indexOf(k.split("_")[0])] || "Yhteiset";
const stat = (title, value, note="") => `<div class="stat"><span>${title}${note?`<small>${note}</small>`:""}</span><b>${value}</b></div>`;
const box = (title, body, extra="") => `<article class="box ${extra}">${title?`<h2>${title}</h2>`:""}${body}</article>`;
const go = (i,label) => `<button class="sub" data-tab="${i}">${label} ›</button>`;
const pill = (text,color="") => `<span class="pill ${color}">${esc(text)}</span>`;
let live={}, v=null, cfg={}, data={}, rows=[], page=0, failed=false, busy=false, demo=null, draft=null, seq=0, previous="", trend="l1_supply";
const point=k=>v?.points[k]?.value;
const field=k=>data[k]?.value;
const raw=id=>v?.raw[id]?.split(" ").map(h=>parseInt(h,16))||[];
const healthy=()=>!!v&&!failed&&(live.demo||(!live.paused&&!live.error&&live.usb&&Date.now()-Date.parse(v.time)<65000));
const editable=k=>!!(healthy()&&live.writes?.enabled&&!busy&&!live.needs_poll&&data[k]&&cfg[k]?.supported&&
  !(live.water_lock&&k.startsWith("dhw_"))&&
  (!cfg[k].control||(!data[k].timer&&cfg[k].choices[field(k)]!=null)));
const face=EH203Display({fi:true,view:()=>v, live:()=>live, writes:()=>live.writes||{fields:{}}, writable:editable, terms,
  render:()=>render(true), badge:()=>live.demo?"Demo":healthy()?"RS-232":v?"Vanha":"Odotus",fresh:healthy,
  review:(k,value,expected,generation)=>openEditor(k,{value,expected,generation,review:true})});
const unit=k=>cfg[k]?.unit==="enum"?"":(cfg[k]?.unit||"");
function fmt(k,value=field(k)){
  if(specials[k])return String(value);
  if(value==null)return "—";
  const f=cfg[k];
  if(f?.choices)return f.choices[value]??"Koodi "+value;
  return n(value,f?.step<1?1:0)+(unit(k)?" "+unit(k):"");
}
function name(k){
  if(specials[k])return specials[k];
  const g=group(k);
  return (g==="Yhteiset"?"":g+" · ")+(cfg[k]?.name||k);
}
function range(k){
  const f=cfg[k];
  return f.choices?"Valinta":`${n(f.min)}…${n(f.max)} ${unit(k)} · väli ${n(f.step)}`;
}
function inactive(k){
  return /_curve_(x.|y[24])$/.test(k)&&field(k.slice(0,2)+"_curve_type")==="1";
}
function setting(k,label,mini=false){
  if(!data[k])return "";
  const f=cfg[k],v=field(k);
  const info=inactive(k)?"Lepopiste · käytössä vain 5 pisteen käyrällä":data[k].timer?"Ajastettu ohjaus on käynnissä":
    !f.supported?"Vain luku tällä laiteversiolla":mini?"":f.choices?`Koodi ${esc(v)} · ID ${f.id}`:range(k);
  return `<div class="detail"><span>${esc(label||name(k))}${info?`<small>${info}</small>`:""}</span>
    <button class="value" data-edit="${k}" aria-label="${esc(name(k)+" "+fmt(k))}" ${editable(k)?"":"disabled"}>${esc(fmt(k))}${editable(k)?" ›":""}</button></div>`;
}
function quality(k){
  if(k==="l2_room_bus"||v?.routes?.[k])return "Väyläarvo · tuoreus tuntematon";
  return ({sensor_fault_marker:"Anturivikakoodi 86 5A",zero_ambiguous:"Nolla tai ei käytössä",out_of_range:"Arvo alueen ulkopuolella",
    no_voltage_mode:"Ei jänniteohjausta"})[v?.points[k]?.quality]||"";
}
function measure(k,big=false){
  const value=point(k);
  if(value==null)return v?.points[k]?.quality==="sensor_fault_marker"?'<span class="warntext">Anturivika</span>':"—";
  return n(value,1)+(big?" <em>°C</em>":" °C");
}
function terms(p){
  if(v?.device?.firmware!=="2.16"||v.device.build_date!=="Sep 16 10")return [];
  const b=raw(15);
  if(b.length!==31)return [];
  const list=p==="l1"?[0,1,4,6,7,9,10,11,13,14]:[15,16,19,21,22,23,24,null,25,26];
  const labels=["Käyrä","Huone","Yöpudotus","Syyskuivaus","Ulko.hid.","Yläraja","Alaraja","Paluuvesi","Siirto","Tavoite"];
  return list.flatMap((j,i)=>j==null?[]:[[labels[i],b[j]>127&&i!==0&&i!==9?b[j]-256:b[j]]]);
}
function calculation(p){
  const list=terms(p);
  const gap=list.length?list.at(-1)[1]-list.slice(0,-1).reduce((a,r)=>a+r[1],0):0;
  return box(p.toUpperCase()+" · Menovesi-info",list.length?
    list.map(([label,value])=>stat(label,n(value)+" °C")).join("")+
      (gap?`<p class="warning">Tavoitteen ja tunnettujen osien ero on ${n(gap)} °C. Päivitysviive, pyöristys tai muu tekijä voi selittää eron.</p>`:""):
      stat("Säätimen laskema tavoite",measure(p+"_target"))+"<p>Erittely on saatavilla 2.16-versiolla (Sep 16 10).</p>");
}
function meter(k){
  const target=k.replace("_supply","_target");
  const sub=quality(k)||(k==="outdoor"?"Ulkoanturi":`Tavoite ${measure(target)}`);
  return `<article class="meter">${sensors[k]}<b>${measure(k,true)}</b><small>${sub}</small></article>`;
}
function front(){
  const sel=face.selection();
  const hint=sel?`<b>${esc(name(sel.key))} · ${esc(fmt(sel.key,sel.value))}</b><br>${inactive(sel.key)?"Lepopiste · ":""}${sel.editing?"Muuta näppäimillä − ja +. OK avaa tarkistuksen. ESC peruu.":editable(sel.key)?"Muokkaa painamalla OK.":"Vain luku."}`:
    "<b>OK</b> avaa valikon. <kbd>▲ ▼</kbd> selaa, <kbd>− +</kbd> muuttaa arvoa ja <b>ESC</b> palaa. Vaihda piiriä talopainikkeella tai G-näppäimellä.";
  return box("",`<div class="seg">${["L1 · Lämmitys","L2 · Lämmitys","LV · Käyttövesi"].map((x,i)=>`<button data-choose="${i}" aria-pressed="${face.circuit===i}" ${face.editing?"disabled":""}>${x}</button>`).join("")}</div>${face.html()}<div class="keyhint">${hint}</div>`,"face");
}
function overview(){
  if(studio)return studio.overview();
  const quick=`<div class="spread"><h2>Pikasäädöt</h2>${go(2,"Kaikki asetukset")}</div>`+
    ["l1_room_setpoint","l2_room_setpoint","dhw_setpoint","l1_night_reduction","l2_night_reduction"].map(k=>setting(k,null,true)).join("")+
    `<div class="spread" style="margin-top:19px"><h2>Ohjaustavat</h2>${go(4,"Ohjaukset")}</div><div class="chips">${circuits.map((p,i)=>
      `<button data-edit="${p}_mode" ${editable(p+"_mode")?"":"disabled"}>${groups[i]} · ${esc(fmt(p+"_mode"))}</button>`).join("")}</div>`;
  return `<div class="meters">${["outdoor","l1_supply","l2_supply","dhw_supply"].map(meter).join("")}</div>
    <div class="hero">${front()}${box("",quick)}</div>
    <div class="footnote">Näyttö muodostetaan sarjaliikenteen tiedoista. Anturivikakoodi voi tarkoittaa myös puuttuvaa anturia. Paneeli ei valvo eikä kuittaa säätimen hälytyksiä.</div>`;
}
function chart(points,curve=false){
  const good=points.filter(p=>Number.isFinite(p[1]));
  if(!good.length)return "<p>Ei kelvollisia arvoja kuvaajaan.</p>";
  const x0=curve?-20:points[0][0],x1=curve?20:points.at(-1)[0],ys=good.map(r=>r[1]);
  const min=curve?0:Math.min(...ys)-.5,max=curve?Math.max(100,...ys):Math.max(...ys)+.5;
  const x=a=>46+345*(a-x0)/(x1-x0||1), y=b=>176-145*(b-min)/(max-min||1);
  let grid="",path="",dots="",start=true;
  for(let i=0;i<5;i++){
    const t=min+i*(max-min)/4;
    grid+=`<line x1="46" y1="${y(t)}" x2="391" y2="${y(t)}"/><text x="38" y="${y(t)+4}" text-anchor="end">${n(Number(t.toFixed(1)))}</text>`;
  }
  for(const [a,b,k] of points){
    if(b==null){start=true;continue;}
    path+=(start?"M":"L")+x(a)+" "+y(b);start=false;
    if(curve||points.length<40)dots+=`<g ${k&&editable(k)?`data-edit="${k}"`:""}><title>${k?n(a)+" °C":tm(a)} · ${n(b)} °C</title><circle cx="${x(a)}" cy="${y(b)}" r="${curve?5:3}"/>
      ${curve?`<text class="tag" x="${x(a)}" y="${y(b)-12}" text-anchor="middle">${n(b)}°</text>`:""}</g>`;
  }
  const ticks=curve?points.map(p=>p[0]):[x0,(x0+x1)/2,x1];
  return `<svg class="chart" role="img" aria-label="${curve?"Menovesi ulkolämpötilan mukaan":"Lämpötila ajan mukaan"}" viewBox="0 0 430 214">${grid}<path d="${path}"/>${dots}
    ${ticks.map(t=>`<text text-anchor="middle" x="${x(t)}" y="201">${curve?n(t)+"°":tm(t)}</text>`).join("")}</svg>`;
}
function readings(){
  const links=Object.keys(sensors).filter(k=>rows.some(r=>r[k]!=null));
  if(!links.includes(trend))trend=links[0];
  const chartBox=box("Seuranta · °C",`<div class="chips">${links.map(k=>`<button data-trend="${k}" aria-pressed="${k===trend}">${sensors[k]}</button>`).join("")}</div>`+
    chart(rows.map(r=>[Date.parse(r.time),r[trend]]))+`<div class="spread"><small>${rows.length} näytettä · istunnon ajalta</small><button data-export="trend">Vie CSV</button></div>`);
  return `<div class="stack"><div class="grid2">${box("Lämpötilat",Object.keys(sensors).filter(k=>v.points[k]).map(k=>stat(sensors[k],measure(k),quality(k))).join(""))}
    <div class="stack">${chartBox}${box("Venttiilit",Object.keys(outputs).map(k=>stat(outputs[k],point(k)==null?"—":n(point(k))+" %",quality(k))).join(""))}</div></div>
    <div class="grid2">${calculation("l1")}${calculation("l2")}</div></div>`;
}
function settings(){
  const query=$("query").value.toLocaleLowerCase("fi").trim(),g=$("circuit").value,s=$("section").value;
  const keys=v.fields.map(f=>f.key).filter(k=>cfg[k]&&(!g||group(k)===g)&&(!s||cfg[k].group===s)&&
    query.split(/\s+/).every(word=>[name(k),k,cfg[k].group,cfg[k].short,"id "+cfg[k].id,fmt(k)].join(" ").toLocaleLowerCase("fi").includes(word)));
  const buckets=new Map();
  for(const k of keys){
    const title=group(k)+" · "+cfg[k].group;
    if(!buckets.has(title))buckets.set(title,[]);
    buckets.get(title).push(k);
  }
  return `<div class="stack"><div class="spread"><small>${keys.length} / ${v.fields.length} asetusta · ${keys.filter(editable).length} muokattavissa</small><button data-export="fields">Vie asetukset CSV</button></div>
    <div class="grid2">${[...buckets].map(([title,list])=>box(title,list.map(k=>setting(k,cfg[k].name)).join(""))).join("")}</div>${!keys.length?"<p>Haulla ei löytynyt asetuksia. Kokeile toista hakusanaa tai tyhjennä suodattimet.</p>":""}</div>`;
}
function curves(){
  return `<div class="stack"><div class="strip">Käyrän pisteet näyttävät menoveden lämpötilan eri ulkolämpötiloissa. Käyrätyypin vaihto koskee molempia piirejä. Säädin voi laskea välipisteet uudelleen viiveellä.</div><div class="grid2">`+
    ["l1","l2"].map(p=>{
      const c=p+"_curve_",kind=field(c+"type");
      if(!["0","1"].includes(kind))return box(p.toUpperCase(),"<p>Käyrätyyppiä ei tunnistettu.</p>");
      const pts=(kind==="1"?[1,3,5]:[1,2,3,4,5]).map(i=>[i===1?-20:i===5?20:kind==="1"?0:Number(field(c+"x"+i)),Number(field(c+"y"+i)),c+"y"+i]);
      return box(p.toUpperCase()+" · Säätökäyrä",setting(c+"type","Käyrätyyppi",true)+chart(pts,true)+
        pts.map(([x,_,key])=>setting(key,"Menovesi kun ulkona "+n(x)+" °C",true)).join("")+
        setting(p+"_parallel_shift","Suuntaissiirto",true)+
        (kind==="0"?[2,3,4].map(i=>setting(c+"x"+i,null,true)).join(""):"<p>Kolmen pisteen käyrän keskikohta on aina 0 °C. Lepopisteet löytyvät asetuksista.</p>"));
    }).join("")+"</div></div>";
}
function controlPage(){
  const bit=k=>point(k)==null?"—":point(k)?pill("1 · Päällä","green"):pill("0 · Pois");
  return `<div class="stack"><div class="strip warn">Muutos voi vaikuttaa heti lämmitykseen ja kytkettyihin laitteisiin. Tarkista kytkennät ja varmista vaikutus paikan päällä. Releen tilabitti ei todista laitteen käyntiä.</div>
    <div class="grid2">${box("Säätöpiirit",circuits.map((p,i)=>setting(p+"_mode",["L1 · Lämmitys","L2 · Lämmitys","LV · Käyttövesi"][i])).join("")+"<p>Käsiajo voi keskeyttää automaattisen säädön. Venttiilin suoraa ajoa ei ole käytössä.</p>")}
      ${box("Releiden ohitus",["r1_override","r2_override"].map(k=>setting(k)).join("")+stat("Rele 1 · tilabitti",bit("relay_1"))+stat("Rele 2 · tilabitti",bit("relay_2")))}
      ${box("Digitaalitulot",[1,2,3].map(i=>stat("Digitaalitulo "+i,bit("digital_input_"+i))).join(""))}
      ${box("Releet ja pumput",["r1_config","r2_config","r2_pump_type","pump_summer_threshold","pump_indication"].map(k=>setting(k)).join(""))}
    </div></div>`;
}
// An event pair stays together. Present complex or unrecognised tables in read-only form.
const specials={sync_clock:"Kellon ja viikonpäivän synkronointi",l1_week:"L1 · Yöpudotuksen ohjelma",l2_week:"L2 · Yöpudotuksen ohjelma"};
const specReady=k=>healthy()&&live.writes?.enabled&&!busy&&!live.needs_poll&&v.device.firmware==="2.16"&&
  (k==="sync_clock"?raw(2).length===7&&raw(40).length===1:[4,5,6,7].every(a=>raw(a).length===31));
function expectedFor(k){
  return (k==="sync_clock"?[...raw(40),...raw(2).slice(0,6)]:[4,5,6,7].flatMap(raw)).map(b=>b.toString(16).padStart(2,"0")).join("");
}
function nightPair(k){
  const c=Number(k[1])-1;
  const items=(v.programs||[]).filter(e=>e.pair[0]<=6&&[16+c,32+c].includes(e.code));
  if(!items.length)return {};
  const a=items.find(e=>e.action==="on"),b=items.find(e=>e.action==="off");
  if(items.length!==2||!a||!b||a.pair[0]!==b.pair[0]||!a.weekday_mask||a.minute===b.minute)return null;
  const days=a.weekday_mask;
  if(b.weekday_mask!==(a.minute>b.minute?((days<<1)&127)|(days>>6):days))return null;
  return {a,b};
}
function actionButton(k){
  const complex=k!=="sync_clock"&&!nightPair(k);
  return `<button class="sub" data-action="${k}" ${specReady(k)&&!complex?"":"disabled"}>${k==="sync_clock"?"Aseta tietokoneen aika":k.slice(0,2).toUpperCase()+(complex?" · Vain luku":" · Yöpudotus")}</button>`;
}
const weekdayLabels=["ma","ti","ke","to","pe","la","su"];
function openAction(k){
  if(!specReady(k))return;
  draft={key:k,action:true,expected:expectedFor(k),generation:live.generation,review:false};
  const clock=k==="sync_clock",pair=clock?{}:nightPair(k);
  if(!pair)return;
  const days=pair.a?.weekday_mask||127;
  draft.old=clock?(v.clock?.replace("T"," ")||"Virheellinen aika")+" · "+(day[v.weekday]||"—"):pair.a?
    weekdayLabels.filter((_,i)=>days&(1<<i)).join(" ")+" "+pair.a.time+"–"+pair.b.time:"Ei ohjelmaa";
  $("editor").innerHTML=`<div class="cap">Kello ja ohjelmat</div><h2 id="editTitle">${specials[k]}</h2><p>Nykyinen · ${esc(draft.old)}</p>`+
    (clock?`<p>Tietokoneen aika · ${new Date().toLocaleString("fi-FI")}</p>`:
    `<div class="timeedit"><label>Alkaa<input id="start" type="time" value="${pair.a?.time||"22:00"}"></label>
    <label>Päättyy<input id="stop" type="time" value="${pair.b?.time||"06:00"}"></label></div>
    <p>Alkamispäivät</p><div class="week">${weekdayLabels.map((s,i)=>`<label>${s}<input type="checkbox" value="${1<<i}" ${days&(1<<i)?"checked":""}></label>`).join("")}</div>
    <p>Kun lopetusaika on alkua aiemmin, pudotus päättyy seuraavana päivänä. Muuta olemassa olevan ohjelman kellonajat ja viikonpäivät erikseen.</p>
    ${pair.a?'<label><input id="remove" type="checkbox"> Poista tämä yöpudotusohjelma</label>':""}`);
  $("save").textContent="Tarkista";$("save").disabled=false;problem("");$("edit").showModal();
}
function reviewAction(){
  const d=draft,k=d.key,clock=k==="sync_clock";
  let label="";
  if(clock){
    d.value={};label="Tietokoneen paikallisaika ja viikonpäivä tallennushetkellä";
  }else if($("remove")?.checked){
    d.value={remove:true};label="Poistetaan ohjelma";
  }else{
    const selected=[...document.querySelectorAll(".week input:checked")];
    const days=selected.reduce((sum,e)=>sum+Number(e.value),0);
    const start=$("start").valueAsNumber/60000,stop=$("stop").valueAsNumber/60000;
    if(!days||![start,stop].every(Number.isInteger)||start===stop)return problem("Valitse alkamispäivät ja kaksi eri kellonaikaa.");
    const pair=nightPair(k);
    if(pair?.a&&days!==pair.a.weekday_mask&&(start!==pair.a.minute||stop!==pair.b.minute))return problem("Muuta ensin kellonajat ja sen jälkeen viikonpäivät.");
    d.value={start,stop,days};
    label=weekdayLabels.filter((_,i)=>days&(1<<i)).join(" ")+" "+$("start").value+"–"+$("stop").value+(stop<start?" seuraavana päivänä":"");
  }
  d.review=true;problem("");
  $("editor").innerHTML=`<div class="cap">${live.demo?"Harjoitustila":"Oikea säädin · EH-203"}</div><h2 id="editTitle">${specials[k]}</h2>
    <p>${esc(d.old)}</p><div class="review">→ ${esc(label)}</div>
    <div class="warning">${clock?"Kellon muutos voi käynnistää aikaohjauksia heti. Viikonpäivä asetetaan tarvittaessa ensin. Tarkista aika ja viikonpäivä seuraavan minuutinvaihdon jälkeen.":"Viimeisin tapahtuma voi vaikuttaa heti. Uusi ohjelma tallennetaan ensin vapaisiin aikapaikkoihin. Viikonpäivät ja tapahtumat aktivoidaan vasta aikojen tarkistuksen jälkeen."} Jos yhteys katkeaa kesken, tarkista molemmat tiedot.</div>`;
  $("save").textContent=live.demo?"Vahvista harjoitus":"Kirjoita säätimeen";
  $("cancel").focus();
}

function clockPage(){
  const stamp=v.rollover?"Minuutin vaihde":v.clock?.replace("T"," "),counter=day[v.weekday],derived=v.clock&&day[new Date(v.clock).getDay()];
  const items=(v.programs||[]).slice().sort((a,b)=>a.minute-b.minute);
  const event=e=>{
    if(!e.time)return stat("Tuntematon tapahtuma","ID "+e.pair[0]+" · "+(e.slot+1));
    const subject=["L1 · Yöpudotus","L2 · Yöpudotus","LV · Korotus","Rele 1","Rele 2"][e.code&15];
    return `<div class="detail"><span>${subject} · ${e.action==="on"?"päälle":"pois"}<span class="days">${["ma","ti","ke","to","pe","la","su"].map((d,i)=>`<span class="${e.weekday_mask&(1<<i)?"yes":""}">${d}</span>`).join("")}</span></span><b>${esc(e.time)}</b></div>`;
  };
  return `<div class="grid2"><div class="stack">${box("Säätimen kellonaika",stat("Päivä ja aika",esc(stamp|| (v.rollover?"Minuutin vaihde":"Ei kelvollista aikaa")))+
      stat("Ohjelmien viikonpäivä",counter||"—")+stat("Ero tietokoneeseen",v.drift!=null?n(v.drift)+" s":"—")+
      (!v.rollover&&derived&&counter&&counter!==derived?'<div class="warning">Viikonpäivälaskuri ja päiväys eivät täsmää. Ohjelmat seuraavat laskuria.</div>':"")+
      "<p>Kellonaika vastaa lukuhetkeä. Minuutin vaihtuessa säädin voi näyttää sekunnin 60 tai hypätä muutaman sekunnin taaksepäin.</p><br>"+actionButton("sync_clock"))}
      ${box("Aikaohjaus",'<p>Sinivihreä päivä kuuluu ohjelmaan. Tarkista myös päättävä tapahtuma. Releohjelmat ja käyttöveden korotusohjelma ovat vain luettavissa.</p>'+go(4,"Ohjaustavat"))}</div>
    ${box("Viikko-ohjelma",'<div class="chips">'+actionButton("l1_week")+actionButton("l2_week")+'</div>'+
    (items.length?items.map(event).join(""):`<p>${v.programs?"Ei ohjelmoituja tapahtumia.":"Ohjelmia ei saatu luettua."}</p>`)+
    "<p>Voit lisätä, muuttaa tai poistaa yhden alku- ja lopputapahtuman parin kummallekin lämmityspiirille. Moniosaiset ohjelmat näkyvät vain lukutilassa.</p>")}</div>`;
}
function journal(){
  const entries=live.writes.journal, undone=entries.filter(e=>e.result==="verified").map(e=>e.undo_of);
  return box("Tämän istunnon muutokset",`<p>${live.demo?"Harjoitukset poistuvat, kun simulaattori suljetaan.":"Muutokset tallentuvat myös tämän tietokoneen lokiin."} Näytössä on enintään 20 uusinta tapahtumaa.</p>`+
    (entries.map(e=>`<div class="detail"><span><small>${tm(e.time)} · #${e.n} ${e.undo_of?"· palautus #"+e.undo_of:""}</small>${esc(name(e.key))}<br>
      <b>${esc(fmt(e.key,e.old))} → ${esc(fmt(e.key,e.new))}</b> ${pill(statusNames[e.result],e.result==="verified"?"green":"red")}
      ${e.log_error?'<small class="warntext">Kirjoituslokia ei voitu tallentaa levylle.</small>':""}</span>
      ${!e.action&&!e.undo_of&&!undone.includes(e.n)&&e.result==="verified"&&e.generation===live.generation&&data[e.key]?.raw===e.new_raw&&editable(e.key)?`<button data-undo="${e.n}">Palauta</button>`:""}</div>`).join("")||"<p>Ei muutoksia.</p>"));
}
function connect(){
  return `<div class="grid2">${box("Sarjaliikenne",stat("Lähde",live.demo?"Sisäinen simulaattori":"RS-232 · 4800 8N1")+
    stat("Laite",esc(v?.device?.model||live.device?.model||"—"))+stat("Ohjelmaversio",esc(v?.device?.firmware||"—"))+
    stat("Koonti",esc(v?.device?.build_date||"—"))+stat("Onnistuneet lukukierrokset",live.demo?"—":live.rounds+" / "+live.attempts)+
    stat("Viimeisin mittaus",tm(v?.time))+stat("Asetusten luku",tm(live.config_time))+
    (v?`<details><summary>Luetut lohkot · ${Object.keys(v.raw).length} kpl</summary><pre class="raw">${Object.entries(v.raw).map(([k,b])=>esc(k.padStart(2,"0")+"  "+b)).join("\n")}</pre></details>`:""))}
    ${box("Jos oma näyttö on pimeä",`<p>${studio?"Valitse Yhdistä säätimeen ja valitse RS-232-sovitin.":"Valitse säätimen RS-232-sovitin käynnistyksessä."} Sulje muut saman portin lukijat ja valitse Yhdistä. Ensimmäiseen lukuun kuluu noin 25 sekuntia.</p>
    <p>Jos yhteys ei avaudu, tarkista sovitin, säätimen virransyöttö ja PC-kaapeli valmistajan ohjeen mukaan. Näyttö tarvitsee toimivan säätimen ja sarjaliikenteen.</p>
    <p>Käytä Tauko-painiketta ennen kuin avaat toisen huolto-ohjelman. Odota, että käynnissä oleva pyyntö päättyy.</p>
    <p>Varmennus kertoo, mitä säädin palautti. Tarkista lämmityksen ja laitteiden toiminta erikseen.</p>
    <p><a href="https://ouman.fi/documentbank/EH-203__manual__fi.pdf" target="_blank" rel="noopener">Ouman EH-203 · käyttöohje ↗</a></p>`)}</div>`;
}
function render(force=false){
  const fresh=healthy(),demoMode=live.demo, paused=live.paused;
  const warn=live.error||failed||(!live.usb&&!demoMode);
  const state=failed?"Yhteys katkesi":demoMode?"Harjoitustila":!live.usb?"Ei sovitinta":paused?"Tauolla":live.error?"Luku epäonnistui":fresh?"Yhteydessä":"Luetaan";
  $("link").textContent=state;$("link").className=fresh&&!demoMode?"good":"";
  $("refresh").hidden=!!demoMode;$("pause").hidden=!!demoMode||!!paused;
  $("refresh").disabled=busy||(!paused&&!!live.progress);$("pause").disabled=busy;
  $("refresh").textContent=paused?"Yhdistä":live.progress?"Luetaan…":"Lue nyt";
  $("wifi").hidden=!live.sharing;
  $("page").textContent=tabs[page];
  $("access").textContent=demoMode?"Simulaatio · ei USB-yhteyttä":!live.writes?.enabled?"Vain luku":fresh&&!live.needs_poll?"Kirjoitus käytössä":"Kirjoitus odottaa lukua";
  $("source").textContent="Ouman EH-203"+(v?"  /  "+v.device.firmware:"")+"  ·  "+(demoMode?"Simulaatio":"RS-232");
  $("stamp").innerHTML=demoMode?"<b>Harjoitustila</b>Ei muuta säädintä":v?`<b>${fresh?"Luettu":"Vanha tieto"} ${tm(v.time)}</b>${live.progress?live.progress.join(" / ")+" lohkoa":esc($("access").textContent)}`:"";
  studio?.render(live,failed,busy);
  let banners=[];
  if(!fresh){
    const reason=failed?"Paikallinen palvelin ei vastaa. Avaa varanäyttö uudelleen.":!live.usb?"Sarjasovitinta ei löydy. Tarkista USB-liitäntä.":paused?"Luku on tauolla. Valitse Yhdistä, kun portti on vapaa.":
      live.error?"Luku epäonnistui. Tarkista kaapeli ja sulje muut porttia käyttävät ohjelmat.":
      live.progress?"Luetaan säädintä · "+live.progress.join(" / ")+" lohkoa.":"Odotetaan tuoretta lukua.";
    banners.push(`<div class="strip ${warn?"bad":"warn"}">${reason} ${v?"Näet edellisen lukukierroksen. Muokkaus on estetty.":""}</div>`);
  }else if(live.needs_poll)banners.push('<div class="strip">Tarkistetaan muutoksen jälkeen kaikki lohkot. Odota ennen seuraavaa muutosta.</div>');
  else if(!live.writes.enabled)banners.push('<div class="strip">Vain luku. Asetuksia ei voi muuttaa tässä istunnossa.</div>');
  else if(v.device.firmware!=="2.16")banners.push('<div class="strip warn">Laajennetut kirjoitukset on testattu versiolla 2.16. Tässä versiossa muokattavissa ovat vain tuetut perusasetukset.</div>');
  if(live.water_lock&&v)banners.push('<div class="strip warn">Käyttöveden mittaus tai tavoite puuttuu. Käyttöveden säädöt on lukittu.</div>');
  if(v&&!demoMode){
    const bad=Object.keys(sensors).filter(k=>v.points[k]?.quality==="sensor_fault_marker");
    if(bad.length)banners.push(`<div class="strip warn">Anturivikakoodi · ${bad.map(k=>sensors[k]).join(", ")}. Tarkista, ovatko anturit käytössä.</div>`);
    if(v.points.dhw_target?.quality==="out_of_range")banners.push('<div class="strip bad">Käyttöveden tavoite on normaalialueen ulkopuolella. Tarkista piiri ja sen käyttöönotto.</div>');
  }
  $("banner").innerHTML=banners.join("");
  $("filters").hidden=page!==2||!v;
  $("tabs").querySelectorAll("button").forEach((el,i)=>i===page?el.setAttribute("aria-current","page"):el.removeAttribute("aria-current"));
  if(draft&&!busy)$("save").disabled=!(draft.action?specReady(draft.key):editable(draft.key))||draft.generation!==live.generation;
  const sig=JSON.stringify([live.revision,live.rounds,live.generation,live.needs_poll,state,fresh,page,live.writes?.enabled,busy,v?.time,face.sig(),!v&&live.progress]);
  if(!force&&sig===previous)return;
  previous=sig;
  const selected=document.activeElement?.dataset?.cmd;
  $("main").innerHTML=page===7?connect():page===6&&live.writes?journal():!v?`<div class="hero">${front()}${box("Yhdistä säätimeen",'<p>Kytke RS-232-sovitin ja valitse Yhdistä. Näyttö avautuu ensimmäisen kokonaisen lukukierroksen jälkeen.</p><p>Käytä porttia vain yhdellä ohjelmalla kerrallaan.</p>'+go(7,"Yhteysohje"))}</div>`:
    [overview,readings,settings,curves,controlPage,clockPage,journal,connect][page]();
  const labels={group:"Vaihda piiriä (G)",up:"Ylös",down:"Alas",minus:"Pienennä",plus:"Suurenna",ok:"OK",esc:"Takaisin",info:"Tiedot"};
  for(const key of document.querySelectorAll(".pad [data-cmd]")){
    key.setAttribute("aria-label",labels[key.dataset.cmd]);key.title=labels[key.dataset.cmd];
  }
  if(selected)document.querySelector(`[data-cmd="${selected}"]`)?.focus({preventScroll:true});
}
async function request(path,body){
  if(studio)return studio.request(path,body,live);
  const r=await fetch("/api/"+path,body?{method:"POST",headers:{"X-Panel":"refresh","Content-Type":"application/json"},body:JSON.stringify(body)}:{cache:"no-store"});
  if(!r.ok){
    let text="";
    try{text=(await r.json()).error||"";}catch{}
    throw Error(text||"Paikallinen palvelin ei vastaa.");
  }
  return r.json();
}
async function refresh(){
  const id=++seq;
  try{
    const next=await request("state");
    if(id!==seq)return;
    if(next.demo&&!next.view&&(!demo||live.revision!==next.revision))demo=await request("archive");
    if(id!==seq)return;
    if(studio&&next.session!==live.session){
      draft=null;$("edit").close();face.reset();previous="";page=0;trend="l1_supply";
      $("notice").hidden=true;$("query").value=$("section").value=$("circuit").value="";
      studio.changed();
    }
    if(studio&&live.session===next.session&&
       (live.generation!==next.generation||live.revision!==next.revision)&&!busy&&(draft||face.editing)){
      draft=null;$("edit").close();face.reset();
      notify("Tiedot muuttuivat toisessa näkymässä. Tarkista arvo uudelleen.",true);
    }
    if(live.generation!==next.generation)face.reset();
    live=next;failed=false;
    const source=live.demo&&!live.view?demo:live;
    v=source.view;rows=source.history;
    cfg=live.writes.fields;
    data=Object.fromEntries([...(v?.fields||[]),...(v?.controls||[])].map(f=>[f.key,f]));
    if($("section").length===1)for(const group of new Set(Object.values(cfg).filter(f=>!f.control).map(f=>f.group)))$("section").add(new Option(group,group));
  }catch{if(id===seq)failed=true;}
  render();
}
function notify(text,bad=false){
  $("notice").className=bad?"bad":"";
  $("notice").innerHTML=`<span>${esc(text)}</span><button data-close="1" aria-label="Sulje viesti">×</button>`;
  $("notice").hidden=false;
}
function problem(text){
  $("problem").textContent=text;$("problem").hidden=!text;
}
function translate(text){
  const match=[
    [/complex schedule/i,"Moniosaista viikko-ohjelmaa ei voi muuttaa tässä näkymässä."],
    [/edit schedule times/i,"Muuta ensin kellonajat ja sen jälkeen viikonpäivät."],
    [/no free schedule/i,"Ohjelmalle ei löytynyt kahta vapaata paikkaa samasta lohkosta."],
    [/already has/i,"Arvo on jo käytössä."],
    [/curve modes/i,"Piirien käyrätyypit eroavat tai ovat vaihtumassa. Lue asetukset uudelleen."],
    [/curve points/i,"Menoveden lämpötila ei saa nousta ulkolämpötilan noustessa."],
    [/outdoor points/i,"Ulkolämpötilojen pitää kasvaa järjestyksessä −20:stä +20 asteeseen."],
    [/minimum supply/i,"Menoveden alarajan pitää olla ylärajaa pienempi."],
    [/minimum signal/i,"Signaalin alarajan pitää olla ylärajaa pienempi."],
    [/pressure limits/i,"Tarkista järjestys alarajasta täyttörajaan, ylärajaan ja mittausalueeseen."],
    [/timer|unknown current/i,"Ohjaus on ajastettu tai tuntematon. Tarkista ohjaustila."],
    [/change log/i,"Muutoslokia ei voitu avata. Mitään ei lähetetty."],
    [/Hot water locked/i,"Käyttöveden mittaus tai tavoite puuttuu. Säätö on lukittu."],
    [/not writable|writes are off/i,"Asetusta ei voi muuttaa tällä laiteversiolla tai tässä tilassa."],
    [/changed|different controller|read the controller/i,"Arvo, säädin tai yhteyden tila muuttui. Lue uudelleen ennen muutosta."],
    [/did not respond|serial|fetch|load failed/i,"Yhteyttä ei voitu varmistaa. Tarkista tulos lukemalla ennen uutta muutosta."]].find(([re])=>re.test(text));
  return match?match[1]:text;
}
function caution(k){
  if(k.startsWith("dhw_"))return "Tarkista käyttöveden lämpötila ja suojaus. Korotus tai käsiajo voi jäädä voimaan. Varmista vaikutus paikan päällä.";
  if(k.endsWith("_curve_type"))return "Molempien piirien käyrätyyppi muuttuu. Säädin voi korvata välipisteitä viiveellä. Pelkkä tyypin palautus ei palauta pisteitä.";
  if(/_curve_y/.test(k)&&!inactive(k))return "Menoveden pitää pysyä samana tai laskea ulkoilman lämmetessä. Jos käyrä on tasainen, muuta ensin tarvittavaa reunapistettä.";
  if(inactive(k))return "Piste ei vaikuta kolmen pisteen käyrään. Käyrätyypin vaihto voi korvata sen.";
  if(k.endsWith("_mode"))return "Käsiajo tai alasajo voi keskeyttää automaattisen lämmityksen. Tarkista kytkennät ja palauta tarvittaessa automaattiohjaus.";
  if(/^(r[12]_|pump_)|motor|actuator|valve/.test(k))return "Tarkista laitteet ja kytkennät ennen muutosta. Ohjaus voi heti käynnistää tai pysäyttää kytketyn laitteen.";
  if(/alarm|pressure|_mv_|return_|supply_/.test(k))return "Muutos voi vaikuttaa suoja- tai hälytysrajoihin. Tarkista kohteen mitoitusarvot.";
  return "Varmista, että arvo sopii tämän kohteen säätöön.";
}
function openEditor(k,opt={}){
  if(!editable(k))return notify("Asetusta ei voi nyt muuttaa. Tarkista yhteys ja lue tiedot uudelleen.",true);
  if((opt.expected!=null&&opt.expected!==data[k].raw)||(opt.generation!=null&&opt.generation!==live.generation))return notify("Arvo tai säädin vaihtui muokkauksen aikana. Avaa asetus uudelleen.",true);
  draft={key:k,old:field(k),value:opt.value??field(k),expected:data[k].raw,generation:live.generation,n:opt.undo,review:false};
  const f=cfg[k],choices=f.choices;
  const input=choices?`<select id="entry" aria-label="Uusi valinta">${Object.entries(choices).map(([v,s])=>`<option value="${v}" ${Number(v)===Number(draft.value)?"selected":""}>${esc(s)}</option>`).join("")}</select>`:
    `<button data-step="-1" aria-label="Pienennä">−</button><input id="entry" aria-label="Uusi arvo" inputmode="decimal" value="${n(draft.value)}"><button data-step="1" aria-label="Suurenna">+</button>`;
  $("editor").innerHTML=`<div class="cap">${group(k)} · ${esc(f.group)} · ID ${f.id}</div><h2 id="editTitle">${esc(name(k))}</h2>
    <p>Nykyinen arvo <b>${esc(fmt(k))}</b></p><div class="step">${input}</div><small>${esc(range(k))}</small>`;
  if(/_curve_y/.test(k)){
    const c=k.slice(0,2)+"_curve_y";
    const p=field(k.slice(0,2)+"_curve_type")==="1"?[1,3,5]:[1,2,3,4,5];
    if(p.every(i=>field(c+i)===field(c+1)))$("editor").insertAdjacentHTML("beforeend","<p>Käyrä on tasainen. Nosta tarvittaessa ensin kylmän pään arvoa tai laske lämpimän pään arvoa.</p>");
  }
  $("cancel").textContent="Peruuta";$("save").textContent="Tarkista";$("save").disabled=false;
  problem("");$("edit").showModal();
  if(opt.review||opt.undo)review();
  else $("entry").focus();
}
function inputNumber(){const s=$("entry").value.trim().replace(",",".").replace("−","-");return /^-?\d+(\.\d+)?$/.test(s)?Number(s):NaN;}
function review(){
  const d=draft,k=d.key,f=cfg[k],num=d.n?Number(d.value):inputNumber();
  if(!d.n){
    if(!Number.isFinite(num)||num<f.min||num>f.max||Math.abs((num-f.min)/f.step-Math.round((num-f.min)/f.step))>1e-7||
      (f.choices&&!Object.hasOwn(f.choices,num)))return problem("Tarkista sallittu arvo. "+range(k));
    if(num===Number(d.old))return problem("Arvo on jo käytössä.");
    d.value=String(num);
  }
  problem("");d.review=true;
  $("editor").innerHTML=`<div class="cap">${live.demo?"Harjoitustila · ei USB-yhteyttä":"Oikea säädin · EH-203 "+esc(v.device.firmware)}</div>
    <h2 id="editTitle">${esc(name(k))}</h2><div class="review">${esc(fmt(k,d.old))} → <span>${esc(fmt(k,d.value))}</span></div>
    <p>${d.n?"Palautetaan aiempi arvo. ":""}Lohko luetaan kahdesti, kirjoitetaan yhden kerran ja luetaan kahdesti takaisin.</p>
    <div class="warning">${esc(caution(k))}</div>`;
  $("save").textContent=live.demo?"Vahvista harjoitus":d.n?"Palauta säätimeen":"Kirjoita säätimeen";
  $("cancel").focus();
}
async function submit(){
  if(!draft||busy)return;
  if(!draft.review)return draft.action?reviewAction():review();
  const d=draft;
  if(d.generation!==live.generation||(d.action?(!specReady(d.key)||expectedFor(d.key)!==d.expected):(!editable(d.key)||data[d.key].raw!==d.expected)))return problem("Arvo, yhteys tai säädin muuttui. Peruuta ja tarkista tiedot.");
  busy=true;$("cancel").disabled=$("save").disabled=true;$("save").textContent="Varmennetaan…";
  try{
    const e=await request(d.n?"undo":"write",d.n?{n:d.n}:{key:d.key,value:d.value,expected:d.expected,generation:d.generation});
    const ok=["verified","pending"].includes(e.result);
    notify(`${live.demo?"Harjoitus · ":""}${name(e.key)} · ${fmt(e.key,e.old)} → ${fmt(e.key,e.new)}. ${statusNames[e.result]}.${ok?"":" Lue säädin uudelleen. Älä lähetä muutosta toistamiseen."}${e.log_error?" Lokitiedoston tallennus epäonnistui.":""}`,!ok||e.log_error);
  }catch(err){notify(translate(err.message),true);}
  finally{
    $("edit").close();draft=null;$("cancel").disabled=false;
    await refresh();busy=false;render(true);
  }
}
function download(what){
  const lines=what==="trend"?[Object.keys(rows[0]||{}),...rows.map(r=>Object.values(r))]:
    [["Piiri","Asetus","Arvo","Yksikkö","Avain","ID","Aika"],...Object.keys(data).map(k=>[group(k),cfg[k].name,field(k),unit(k),k,data[k].id,v.time])];
  const csv=lines.map(r=>r.map(t=>`"${String(t??"").replaceAll('"','""')}"`).join(";")).join("\r\n");
  const a=document.createElement("a");a.href=URL.createObjectURL(new Blob(["\ufeff"+csv],{type:"text/csv;charset=utf-8"}));
  a.download="EH203-"+(live.demo?"demo-":"")+what+".csv";a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1500);
}
$("tabs").innerHTML=tabs.map((title,i)=>`<button data-tab="${i}">${title}</button>`).join("");
$("filters").oninput=()=>render(true);
$("clear").onclick=()=>{for(const id of ["query","circuit","section"])$(id).value="";render(true);};
$("edit").oncancel=ev=>{if(busy)ev.preventDefault();else draft=null;};
$("save").onclick=submit;$("cancel").onclick=()=>{if(!busy){draft=null;$("edit").close();}};
for(const id of ["refresh","pause"])$(id).onclick=async()=>{try{await request(id,{});await refresh();}catch{notify("Paikallinen palvelin ei vastaa.",true);}};
document.addEventListener("click",ev=>{
  const b=ev.target.closest("[data-edit],button");if(!b||b.disabled||busy)return;
  const d=b.dataset;
  if(d.close){$("notice").hidden=true;return;}
  if(d.tab!=null){
    if(page===0&&face.editing)face.key("esc");
    page=Number(d.tab);render(true);window.scrollTo(0,0);
    if(page===0)$("page").focus({preventScroll:true});
    $("tabs").children[page].scrollIntoView({block:"nearest",inline:"nearest"});return;
  }
  if(d.choose!=null)return face.choose(Number(d.choose));
  if(d.cmd)return face.key(d.cmd);
  if(d.trend){trend=d.trend;return render(true);}
  if(d.action)return openAction(d.action);
  if(d.room&&studio)return studio.adjust(d.room,Number(d.direction));
  if(d.edit)return openEditor(d.edit);
  if(d.undo){
    const e=live.writes.journal.find(x=>x.n===Number(d.undo));
    return openEditor(e.key,{undo:e.n,value:e.old,expected:e.new_raw,generation:e.generation});
  }
  if(d.step){
    const f=cfg[draft.key],value=inputNumber();
    const next=f.min+(Math.round(((Number.isFinite(value)?value:Number(draft.old))-f.min)/f.step)+Number(d.step))*f.step;
    $("entry").value=n(Math.min(f.max,Math.max(f.min,next)));problem("");return;
  }
  if(d.export)return download(d.export);
});
document.addEventListener("keydown",ev=>{
  if($("edit").open){
    if(ev.key==="Enter"&&ev.target.id==="entry"&&!ev.repeat){ev.preventDefault();review();}
    return;
  }
  if(document.querySelector("dialog[open]")||ev.target.matches?.("input,select,textarea"))return;
  if(page!==0||busy||ev.metaKey||ev.altKey||ev.ctrlKey||!v)return;
  const cmd=EH203Display.keyFor(ev);
  if(!cmd||ev.key==="Enter"&&ev.target.tagName==="BUTTON"&&!ev.target.dataset.cmd)return;
  ev.preventDefault();if(!ev.repeat||cmd!=="ok")face.key(cmd);
});
refresh();setInterval(()=>{if(!busy)refresh();},2000);
