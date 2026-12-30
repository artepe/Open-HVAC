"use strict";
const $ = id => document.getElementById(id);
const paths = {
  overview: "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
  settings: "M4 6h4m4 0h8M4 12h10m4 0h2M4 18h3m4 0h9M8 4h4v4H8zM14 10h4v4h-4zM7 16h4v4H7z",
  registers: "M3 4h18v16H3zM3 9h18M3 14h18M9 4v16",
  journal: "M3 5v5h5 M3 10a9 9 0 1 1 1 7 M12 7v5l3 2",
  connect: "M2 8q10-9 20 0M5 12q7-6.5 14 0M8.5 16q3.5-3.5 7 0M12 19h.01",
  pump: "M5 3h14v18H5zM5 8h14M8 5.5h2M9 15a3 3 0 1 1 6 0 3 3 0 1 1-6 0",
  alarm: "M4 17h16l-2-3V9a6 6 0 0 0-12 0v5zM10 20q2 2 4 0",
  cold: "M12 2v20M3.3 7l17.4 10M3.3 17 20.7 7M9 4l3 3 3-3M9 20l3-3 3 3M4 10l4-1-1-4M20 14l-4 1 1 4M7 19l1-4-4-1M17 5l-1 4 4 1",
  heat: "M9 14V5a3 3 0 0 1 6 0v9a5 5 0 1 1-6 0ZM12 9v8m0 0h.01",
  water: "M12 2C10 6 5 10 5 14a7 7 0 0 0 14 0c0-4-5-8-7-12ZM8.5 14a4 4 0 0 0 2 3.5",
  freq: "M2 12h5l3.5-9 4 18 3-9H22",
  motor: "M9 12a3 3 0 1 1 6 0 3 3 0 1 1-6 0M10 10Q4 2 12 2q6 0 2 8M15 12q11-1 6 6-4 5-8-3M11 15q-3 10-8 3-3-6 6-6",
  edit: "m15 5 4 4M4 20l1-5L17 3q1-1 2 0l2 2q1 1 0 2L9 19z",
  search: "M3 10a7 7 0 1 1 14 0 7 7 0 1 1-14 0M15 15l6 6",
  download: "M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5",
  refresh: "M20 4v6h-6M4 20v-6h6M20 10A8.3 8.3 0 0 0 5 7M4 14a8.3 8.3 0 0 0 15 3",
  arrow: "M4 12h16m-6-6 6 6-6 6"
};
const icon = key => `<svg class="ic" aria-hidden="true" viewBox="0 0 24 24"><path d="${paths[key]}"/></svg>`;
const pages = {overview:"Yleiskuva",settings:"Säädöt",registers:"Rekisterit",journal:"Muutosloki",connect:"Yhteys"};
const names = {
  34:"Menoveden alaraja",38:"Menoveden yläraja",40:"Virtaus BF1",96:"Keruupumpun tila",853:"Lämmönjakopumpun tila",2014:"Käyttöveden käynnistys BT5",2196:"Vaihtoventtiili QN10",
  1:"Ulkolämpötila",5:"Menovesi",7:"Paluuvesi",8:"Käyttövesi",9:"Käyttövesi, lataus",
  10:"Keruun tulo",11:"Keruun paluu",12:"Lauhduttimen lähtö",13:"Kuumakaasu",14:"Nestejohto",
  16:"Imukaasu",18:"Asteminuutit",26:"Lämpökäyrä",30:"Käyrän siirto",39:"Ulkoinen menovesi",
  56:"Käyttöveden tarve",86:"Kompressorin lämpötila",1046:"Taajuus",1100:"Kompressori",
  1102:"Lämmönjakopumppu GP1",1104:"Keruupumppu GP2",
  40004:"Ulkolämpötila",40008:"Menovesi S1",40011:"Paluuvesi EP15",40012:"Paluuvesi EP14",
  40013:"Käyttövesi",40014:"Käyttövesi, lataus",40015:"Keruun tulo EP14",40016:"Keruun paluu EP14",
  40017:"Lauhduttimen lähtö EP14",40018:"Kuumakaasu EP14",40071:"Menovesi",40085:"Keruun paluu EP15",
  40086:"Lauhduttimen lähtö EP15",40087:"Kuumakaasu EP15",40100:"Keruun tulo EP15",
  40131:"Paineanturi EP15",40132:"Paineanturi EP14",40152:"Paluuvesi",
  40615:"Käyttöveden energia EP15",40617:"Lämmitysenergia EP15",40857:"Paine BM1",
  40995:"Ulkoinen energiamittari 2",40997:"Ulkoinen energiamittari 1",
  43005:"Asteminuutit",43009:"Menoveden tavoite",43091:"Sähkövastuksen aktiiviset portaat",
  43136:"Taajuus",43414:"Käynnistyksiä EP15",43416:"Käynnistyksiä EP14",43418:"Käyntiaika EP15",
  43420:"Käyntiaika EP14",43426:"Kompressori EP15",43427:"Kompressori EP14",43434:"Kompressorin tila EP15",
  43435:"Kompressorin tila EP14",43436:"Lämmönjakopumpun nopeus EP15",43437:"Lämmönjakopumpun nopeus EP14",
  43438:"Keruupumppu EP15",43439:"Keruupumppu EP14",45001:"Hälytyskoodi",47007:"Lämpökäyrä",
  47010:"Käyrän siirto S2",47011:"Käyrän siirto",47015:"Menoveden alaraja S1",47019:"Menoveden yläraja S1",
  47041:"Käyttöveden tila",47043:"Käyttöveden käynnistys, luksus",47044:"Käyttöveden käynnistys, normaali",
  47045:"Käyttöveden käynnistys, säästö",47046:"Jaksottaisen korotuksen lopetus",47047:"Käyttöveden lopetus, luksus",
  47048:"Käyttöveden lopetus, normaali",47049:"Käyttöveden lopetus, säästö",47050:"Jaksottainen korotus",
  47051:"Korotuksen aikaväli",47137:"Käyttötila",47394:"Huoneanturi S1",47398:"Huonelämpötila",
  48043:"Lomatila",48132:"Tilapäinen luksus"
};
for(let i=0;i<7;i++) names[47020+i] = "Oma lämpökäyrä P" + (7-i);
const descriptions = {
  26:["Lämmitysjärjestelmä 1","Lämpökäyrän jyrkkyys. Muuta enintään yksi askel kerrallaan."],
  30:["Lämmitysjärjestelmä 1","Siirtää lämpökäyrää kaikissa ulkolämpötiloissa. Suurin kertamuutos on yksi askel."],
  56:["Mukavuustaso","Valitse käyttöveden tarve. Korkeampi asetus voi lisätä energiankulutusta."],
  47007:["Lämmitysjärjestelmä 1","Käyrän jyrkkyys. Arvo 0 valitsee oman käyrän. Muuta enintään yksi askel kerrallaan."],
  47011:["Lämmitysjärjestelmä 1","Siirtää lämpökäyrää kaikissa ulkolämpötiloissa. Suurin kertamuutos on kaksi askelta."],
  47398:["Tavoite · järjestelmä 1","Huoneanturin tavoite. Vaikutus riippuu huoneanturin käytöstä. Suurin kertamuutos on 2 °C."],
  47041:["Mukavuustaso","Valitse käyttöveden mukavuustaso. Korkeampi asetus voi lisätä energiankulutusta."]
};
const compressor = {20:"Pysähtynyt",40:"Käynnistyy",60:"Käynnissä",100:"Pysähtyy"};
const choices = {96:{10:"Jaksottainen",20:"Jatkuva",30:"10 vrk jatkuva"},853:{0:"Automaatti",1:"Käsiohjaus"},2196:{0:"Lämmitys",1:"Käyttövesi"},47041:{0:"Säästö",1:"Normaali",2:"Luksus",4:"Smart Control"},43426:compressor,43427:compressor,
  56:{0:"Pieni",1:"Keskitaso",2:"Suuri",4:"Smart Control"},1100:{0:"Pysähtynyt",1:"Käynnissä"},
  47394:{0:"Pois",1:"Käytössä"},47050:{0:"Pois",1:"Käytössä"},48043:{0:"Pois",10:"Käytössä"},
  47137:{0:"Automaatti",1:"Käsin",2:"Vain lisälämpö"},48132:{0:"Pois",1:"3 h",2:"6 h",3:"12 h",4:"Kertakorotus"}};
const errors = {
  route:"Mac ei löytänyt reittiä. Tarkista osoite ja VPN.",
  tailscale:"Tarkista, että Macin Tailscale on käynnissä ja yhdistetty.",
  phone:"Puhelinta ei löydy. Tarkista Tailscale ja hae puhelimet uudelleen.",
  qr:"QR-koodin luonti epäonnistui. Käytä Mac-sovellusta.",
  offline:"Ei yhteyttä. Avaa Yhteys ja valitse laite.",expired:"Vahvistus vanheni. Tarkista arvo uudelleen.",
  denied:"Istunto ei kelpaa. Avaa sovellus uudelleen.",demo_missing:"Tälle rekisterille ei ole demoarvoa.",
  readonly:"Rekisteri on vain luettavissa.",identity:"Odotetaan NibeGW:n F1355-mallitunnistetta.",
  range:"Arvo ei ole sallitulla alueella.",invalid_current:"Nykyarvo poikkeaa rekisterin rajoista.",
  step:"Valitse eri arvo sallitun kertamuutoksen rajoissa.",changed:"Arvo muuttui. Lue se uudelleen ennen säätöä.",
  rate:"Odota vähintään kolme sekuntia edellisen muutoksen jälkeen.",configuration:"Tarkista yhteysasetukset.",
  uncertain:"Kirjoituksen tulos jäi epäselväksi. Tarkista asetus pumpun näytöltä.",
  mismatch:"Takaisin luettu arvo poikkeaa pyydetystä. Tarkista pumpun näyttö.",
  blocked:"Kirjoitukset lukittu. Tarkista pumpun näyttö ennen yhteyden avaamista uudelleen.",
  log:"Muutoslokia ei voi tallentaa. Kirjoitus estettiin.",log_after:"Lokin tallennus epäonnistui muutoksen jälkeen. Tarkista näyttö."
};
const phone = location.hostname!=="127.0.0.1";
const token = location.hash.slice(1);
if(phone){
  document.body.classList.add("phone");
  history.replaceState(null,"","/");
}
let until=0;
function resetShare(){
  until=0;
  $("qr").removeAttribute("src");
  $("sharing").hidden=true;
  $("setup").hidden=false;
  $("permit").checked=false;
}
$("find").onclick=()=>act(async()=>{
  const list=$("phones");
  list.replaceChildren(new Option("Valitse puhelin",""));
  $("share").disabled=true;
  const peers=await request("phones");
  for(const [ip,name] of Object.entries(peers))list.add(new Option(name+" · "+ip,ip));
  list.hidden=false;
  if(!Object.keys(peers).length)toast(errors.phone);
});
$("phones").onchange=()=>{$("share").disabled=!$("phones").value;};
$("share").onclick=()=>act(async()=>{
  const write=$("permit").checked;
  const result=await request("share",{phone:$("phones").value,write});
  until=result.until;
  $("qr").src=result.qr;
  $("expires").textContent=$("phones").selectedOptions[0].text+" · "+(write?"Säädöt":"Vain luku")+" · päättyy klo "+timeText(new Date(until*1000));
  $("setup").hidden=true;
  $("sharing").hidden=false;
});
$("stop").onclick=()=>act(async()=>{await request("stop");resetShare();});
let state, points, page="overview", minutes=15, busy=false, loading=false, toastTimer, lastError="";
const timeText = (date, seconds=false) => date.toLocaleTimeString("fi-FI",{hour:"2-digit",minute:"2-digit",...(seconds?{second:"2-digit"}:{})}).replaceAll(".",":");
const demo = () => state.mode==="demo"||state.mode==="sdemo";
const sSeries = () => state.mode==="s1255"||state.mode==="sdemo";
const editable = () => sSeries()?[26,30,56]:[47007,47011,47398,47041];
const canWrite = () => state.can_write===true&&!state.blocked&&!!state.identity;
const source = () => sSeries()?"Modbus TCP":"NibeGW";
const endpoint = () => state.ip+(sSeries()?" · Unit ID "+state.unit:"");
const fresh = r => state.samples[r] && state.samples[r][1]<state.stale;
const raw = r => fresh(r) ? state.samples[r][0] : null;
const unit = r => r==47051 ? "vrk" : points[r].unit;
function value(r,v=raw(r),units=true){
  if(v==null) return "—";
  if(choices[r]?.[v]) return choices[r][v];
  const p=points[r], prefix=(r==47011||r==30)&&v>0?"+":"";
  const digits=Math.log10(p.factor);
  return prefix+(v/p.factor).toLocaleString("fi-FI",{minimumFractionDigits:digits,maximumFractionDigits:digits})+(units&&unit(r)?" "+unit(r):"");
}
const disabled = cond => cond?"disabled":"";
function toast(message){
  clearTimeout(toastTimer);
  $("toast").hidden=false;
  $("toast").textContent=message;
  toastTimer=setTimeout(()=>$("toast").hidden=true,5500);
}
function warn(text){
  $("warning").hidden=!text;
  $("warning").textContent=text;
}
async function request(path,data={}){
  // Bound waiting for dashboard state only. Never cancel and replay a command.
  const controller=path==="state"?new AbortController():null;
  const timer=controller&&setTimeout(()=>controller.abort(),9000);
  try{
    const res=await fetch("/api/"+path,{method:"POST",headers:{"X-Session":token,"Content-Type":"application/json"},
      signal:controller?.signal,body:JSON.stringify({session:state?.session,...data})});
    const reply=await res.json();
    if(!res.ok) throw new Error(errors[reply.error]||reply.detail||"Pyyntö epäonnistui.");
    return reply;
  }catch(err){
    if(controller&&(err.name==="AbortError"||err instanceof TypeError||err instanceof SyntaxError))
      throw new Error("Yhteys palveluun katkesi. Tarkista yhteys ja yritä uudelleen.");
    throw err;
  }finally{if(timer)clearTimeout(timer);}
}
function unavailable(err){
  lastError=err.message;
  if(state){
    state={...state,samples:{},identity:null,online:false,can_write:false};
    render();
  }
  warn(lastError);
}
async function refresh(){
  if(loading||busy||$("modal").open) return;
  loading=true;
  const old=state;
  try{
    const next=await request("state");
    if(!busy&&!$("modal").open&&state===old&&!document.body.classList.contains("cl-busy")){
      state=next;
      lastError="";
      render();
    }
  }catch(err){
    if(state===old&&!busy&&!$("modal").open&&!document.body.classList.contains("cl-busy"))unavailable(err);
  }finally{loading=false;}
}
async function act(job){
  if(busy)return;
  busy=true;
  document.body.classList.add("waiting");
  const timer=setTimeout(()=>toast("Odotetaan vastausta…"),700);
  try{
    await job();
    lastError="";
    render();
  }catch(err){
    if($("modal").open)$("modal").close();
    try{state=await request("state");lastError="";render();}catch(e){unavailable(e);}
    toast(err.message);
  }finally{
    clearTimeout(timer);
    busy=false;
    document.body.classList.remove("waiting");
  }
}
function resetPermission(){
  $("allow-changes").checked=false;
  $("s-join").textContent="Yhdistä lukutilassa";
}
function selectModel(mode){
  const s=mode==="s1255";
  $("pair").hidden=$("wifi-help").hidden=s;
  $("s-pair").hidden=$("s-help").hidden=!s;
  document.querySelectorAll("[data-model]").forEach(b=>{
    b.classList.toggle("on",b.dataset.model===mode);
    b.setAttribute("aria-pressed",String(b.dataset.model===mode));
  });
  resetPermission();
}
function go(name){
  $("toast").hidden=true;
  page=name;
  for(const key of Object.keys(pages)) $(key).hidden=key!==name;
  document.querySelectorAll("nav button").forEach(b=>{
    b.classList.toggle("active",b.dataset.go===page);
    if(b.dataset.go===page)b.setAttribute("aria-current","page");else b.removeAttribute("aria-current");
  });
  $("page-title").textContent=pages[name];
  $("tools").innerHTML=page==="registers"?`<button id="export">${icon("download")}Vie CSV</button>`:"";
  if(page==="connect"){
    selectModel(sSeries()?"s1255":"wifi");
    $("route-result").hidden=true;
    if(state.mode==="wifi")$("ip").value=state.ip;
    if(state.mode==="s1255"){
      $("s-ip").value=state.ip;
      $("unit").value=state.unit||1;
    }
  }
  render();
  window.scrollTo(0,0);
}
let session;
function render(){
  points=state.profile;
  if(state.session!==session){
    session=state.session;
    resetShare();
    $("filter").value="";
    $("group").value="all";
    resetPermission();
  }
  const s=sSeries(),model=s?"S1255":state.identity||"F1355";
  if(until && Date.now()>=until*1000)resetShare();
  $("remote").hidden=!phone&&!until;
  $("remote").textContent=phone?(demo()?"Demo":endpoint())+" · "+(canWrite()?"Säädöt":"Vain luku")+" · "+timeText(new Date(state.until*1000))+" asti":"Puhelinyhteys auki · Sulje Yhteys-näkymästä";
  $("mobile").hidden=phone||!s||!state.identity;
  $("mobile-target").textContent=demo()?"S1255-demo · Ei yhteyttä pumppuun":"S1255 · "+endpoint();
  $("permit").disabled=!canWrite();
  if(!canWrite())$("permit").checked=false;
  const ready=!!state.identity;
  const live=Object.keys(state.samples).some(fresh);
  const badge=lastError?"Ei yhteyttä":demo()?"Demo":!state.online?"Ei yhteyttä":!ready?(s?"Ei yhteyttä":"Odottaa tunnistusta"):!live?"Ei tuoreita arvoja":s&&!canWrite()?"Vain luku":"Yhdistetty";
  const tag=`<span class="tag ${lastError?"idle":demo()?"demo":(!ready||!live?"idle":"")}">${badge}</span>`;
  const detail=demo()?"Simulaattori":s?"Modbus TCP · käsivalinta":ready?"Ohjelmisto "+state.firmware:"NibeGW · Wi-Fi";
  $("device").innerHTML=`${icon("pump")}<strong>NIBE ${model}</strong><small>${detail}</small>`;
  $("context").innerHTML=`<span>Lämpöpumppu</span><i>/</i> NIBE ${model} ${tag}`;
  $("network").innerHTML=icon("connect")+(demo()?"Yhdistä laite":"Yhteys");
  $("alarm").hidden=s;
  $("alarm").innerHTML=s?"":icon("alarm")+(raw(45001)==null?"Hälytystieto puuttuu":raw(45001)?"Hälytys "+raw(45001):"Ei hälytyksiä");
  $("alarm").classList.toggle("fault",!!raw(45001));
  $("subtitle").textContent={
    overview:demo()?"Simuloidut arvot · Muutokset eivät vaikuta pumppuun":source()+" · "+endpoint()+" · "+(s?"Päivitä mittaukset käsin":badge),
    settings:demo()?"Muutokset vaikuttavat vain simulaattoriin.":s&&!state.can_write?"Vain luku. Säädöt voi sallia Macin Yhteys-näkymässä.":"Lue arvo ennen säätöä. Muutos edellyttää erillisen vahvistuksen.",
    registers:(s?"S1255 · Modbus TCP":"F1355")+" · Open-HVACin rekisterikartta",journal:demo()?"Tämän demoistunnon muutokset":"Nykyinen istunto · Wi-Fi-muutokset tallentuvat myös paikalliseen lokiin.",
    connect:"Lähiverkko, VPN ja puhelinyhteys"
  }[page];
  warn(lastError||(state.blocked?errors.blocked:(!demo()&&!ready&&page!=="connect"?state.online&&!s?errors.identity:errors.offline:"")));
  if(page==="overview"){
    $("tools").innerHTML=`<button data-update>${icon("refresh")} Päivitä</button>`;
    overview();
  }else if(page==="settings")settings();
  else if(page==="journal")journal();
  else if(page==="registers")registers();
  else{
    $("connection-status").innerHTML=tag;
    $("connection-status").append("Nykyinen istunto · "+model+(s&&!demo()&&ready?(canWrite()?" · Säädöt sallittu":" · Vain luku"):""));
    $("demo").disabled=state.mode==="demo";
    $("sdemo").disabled=state.mode==="sdemo";
    $("join").textContent=state.mode==="wifi"?"Avaa yhteys uudelleen":"Kuuntele yhdyskäytävää";
  }
}
function chartData(seconds){
  const last=state.trend.at(-1)?.[0]||Math.floor(Date.now()/1000);
  return state.trend.filter(row=>row[0]>=last-seconds);
}
function series(rows,r,width,min,max,top,height,seconds){
  const idx=state.columns.indexOf(r)+1;
  let active=false, path="",end=null, previous=0;
  const start=rows.at(-1)[0]-seconds;
  for(const row of rows){
    if(row[idx]==null){active=false;continue;}
    const x=(row[0]-start)/seconds*width, y=top+height*(max-row[idx])/(max-min);
    path+=(active&&row[0]-previous<16?"L":"M")+x.toFixed(1)+" "+y.toFixed(1);
    previous=row[0];
    active=true;
    end=[x,y];
  }
  return {path,end};
}
function spark(r){
  const rows=chartData(900), idx=state.columns.indexOf(r)+1;
  const vals=rows.map(row=>row[idx]).filter(v=>v!=null);
  if(vals.length<2||!fresh(r))return '<div class="spark"></div>';
  const min=Math.min(...vals),max=Math.max(...vals);
  const {path}=series(rows,r,240,min-1,max+1,4,25,900);
  const fill=path.startsWith("M0.0 ")&&path.indexOf("M",1)===-1?`<path d="${path}L240 40H0Z" fill="url(#g${r})"/>`:"";
  return `<svg class="spark" viewBox="0 0 240 40" preserveAspectRatio="none" aria-hidden="true">
    <defs><linearGradient id="g${r}" x2="0" y2="1"><stop stop-color="currentColor" stop-opacity=".16"/><stop offset="1" stop-color="currentColor" stop-opacity=".015"/></linearGradient></defs>
    ${fill}<path d="${path}" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" vector-effect="non-scaling-stroke"/></svg>`;
}
function chart(){
  const box=$("chart"), w=box.clientWidth, h=box.clientHeight;
  const rows=chartData(minutes*60), cols=state.columns;
  const has=r=>rows.some(row=>row[cols.indexOf(r)+1]!=null);
  const regs=sSeries()?[5,7]:[has(40071)?40071:40008,has(40152)?40152:40012,43009];
  const labels=sSeries()?["Menovesi","Paluuvesi"]:[regs[0]===40071?"Menovesi":"Menovesi S1",regs[1]===40152?"Paluuvesi":"Paluu EP14","Tavoite"];
  const colors=["#009e89","#477be5","#9caabe"];
  $("legend").innerHTML=labels.map((n,i)=>`<span><i></i>${n} ${value(regs[i])}</span>`).join("");
  const vals=rows.flatMap(row=>regs.map(r=>row[cols.indexOf(r)+1])).filter(v=>v!=null);
  if(!vals.length||!w){box.innerHTML='<div class="empty">Odotetaan lämpötilamittauksia</div>';return;}
  const low=Math.min(...vals), high=Math.max(...vals);
  const step=Math.max(10,Math.ceil((high-low+12)/40)*10);
  const min=Math.round((low+high-4*step)/20)*10, max=min+4*step;
  const left=48, width=w-left-14,top=16,height=h-top-30;
  let paths="";
  for(let i=0;i<=4;i++){
    const y=top+i*height/4;
    paths+=`<text x="-9" y="${y+4}" text-anchor="end">${(max-i*step)/10} °C</text><path d="M0 ${y}h${width}" stroke="#e8edf3"/>`;
  }
  const endTime=rows.at(-1)[0];
  const ticks=width<390?3:5;
  for(let i=0;i<=ticks;i++){
    const text=timeText(new Date((endTime-(1-i/ticks)*minutes*60)*1000));
    paths+=`<text x="${width*i/ticks}" y="${h-4}" text-anchor="${i===ticks?"end":i===0?"start":"middle"}">${text}</text>`;
  }
  for(let i=regs.length-1;i>=0;i--){
    const {path,end}=series(rows,regs[i],width,min,max,top,height,minutes*60);
    paths+=`<path d="${path}" fill="none" stroke="${colors[i]}" stroke-width="${i===2?1.5:2.4}" stroke-linejoin="round" ${i===2?'stroke-dasharray="6 5"':""}/>`;
    if(end&&fresh(regs[i])&&i!==2)paths+=`<circle cx="${end[0]}" cy="${end[1]}" r="4.3" stroke="white" stroke-width="2" fill="${colors[i]}"/>`;
  }
  box.innerHTML=`<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="${labels.join(", ")}"><g transform="translate(${left},0)">${paths}<g class="tip"/></g></svg>`;
  const tip=box.querySelector(".tip");
  box.onpointermove=e=>{
    const x=Math.min(width,Math.max(0,e.clientX-box.getBoundingClientRect().left-left));
    const at=endTime-(1-x/width)*minutes*60;
    const row=rows.reduce((a,b)=>Math.abs(a[0]-at)<Math.abs(b[0]-at)?a:b);
    if(Math.abs(row[0]-at)>12){tip.innerHTML="";return;}
    const lines=[timeText(new Date(row[0]*1000),true),...regs.map((r,i)=>labels[i]+"  "+value(r,row[cols.indexOf(r)+1]))];
    tip.innerHTML=`<path d="M${x} ${top}v${height}" stroke="#8495ae" stroke-dasharray="4 4"/><g transform="translate(${x>width/2?x-161:x+9},16)"><rect width="152" height="96" fill="#132a42" rx="8"/>${lines.map((s,i)=>`<text x="12" y="${20+i*20}">${s}</text>`).join("")}</g>`;
  };
  box.onpointerleave=()=>tip.innerHTML="";
}
function editButton(reg,quick=false){
  const read=!fresh(reg)||!canWrite();
  return `<button data-${read?"read":"edit"}="${reg}" ${disabled(!state.identity)}
    aria-label="${read?"Lue":"Säädä"} ${names[reg]}">${quick&&fresh(reg)?value(reg):read?"Lue":"Säädä"} ${icon(read?"refresh":"edit")}</button>`;
}
function overview(){
  const supply=fresh(40071)||!fresh(40008)?40071:40008;
  const metrics=sSeries()?[1,5,8,1046]:[40004,supply,40013,43136];
  $("metrics").innerHTML=metrics.map((r,i)=>
    `<article class="metric t${i}"><div class="metric-title"><i>${icon(["cold","heat","water","freq"][i])}</i>${names[r]}</div>
    <strong>${value(r,raw(r),false)} <small>${unit(r)}</small></strong>${spark(r)}</article>`).join("");
  chart();
  $("controls").innerHTML=editable().map(r=>`<div class="control"><div><b>${names[r]}</b><small>${descriptions[r][0]}</small></div>${editButton(r,true)}</div>`).join("");
  $("machine-title").textContent=sSeries()?"Kompressori ja pumput":"Kompressorit";
  if(sSeries()){
    if(!state.can_write)$("controls").insertAdjacentHTML("beforeend",'<p class="readonly-note">Vain luku. Säädöt voi sallia Macin Yhteys-näkymässä.</p>');
    $("compressors").innerHTML=`<div class="machine-item"><div class="module-icon">${icon("motor")}</div>
      <div><b>Kompressori</b><small>Taajuus ${value(1046)}</small></div>
      <span class="tag ${raw(1100)===1?"":"idle"}">${value(1100)}</span></div>
      <div class="machine-item"><div class="module-icon">${icon("pump")}</div>
      <div><b>Lämmönjakopumppu GP1 · ${value(1102)}</b><small>Keruupumppu GP2 · ${value(1104)}</small></div></div>`;
    return;
  }
  $("compressors").innerHTML=[43427,43426].map((r,i)=>{
    const hours=value(i?43418:43420),pump=value(i?43436:43437);
    return `<div class="machine-item"><div class="module-icon">${icon("motor")}</div><div><b>${names[r]}</b>
      <small>${hours} · Jakopumppu ${pump}</small></div><span class="tag ${raw(r)===60?"":"idle"}">${value(r)}</span></div>`;
  }).join("");
}
function settings(){
  $("tools").innerHTML=`<button data-readall ${disabled(!state.identity)}>${icon("refresh")} Lue ${sSeries()?"kolme":"neljä"} säätöä</button>`;
  $("settings").innerHTML=editable().map(r=>`<article class="panel setting">
    <div class="row"><h2>${names[r]}</h2><code>${r}</code></div>
    <p>${descriptions[r][1]}</p><div class="row"><strong>${value(r)}</strong>
    <div class="actions">${fresh(r)&&canWrite()?`<button data-read="${r}" aria-label="Päivitä ${names[r]}">${icon("refresh")}</button>`:""}${editButton(r)}</div></div></article>`).join("");
}
function filtered(){
  const terms=$("filter").value.toLocaleLowerCase("fi").trim().split(/\s+/),group=$("group").value;
  return Object.keys(points).map(Number).filter(r=>
    (group==="all"||(group==="present"&&fresh(r))||(group==="edit"&&points[r].edit))&&
    terms.every(term=>[r,names[r],points[r].title,unit(r)].join(" ").toLocaleLowerCase("fi").includes(term)));
}
function registers(){
  const list=filtered();
  $("export").disabled=!list.length;
  $("count").textContent=list.length+" / "+Object.keys(points).length;
  $("results").innerHTML=list.map(r=>{
    const p=points[r], sample=state.samples[r];
    return `<tr><td>${r}</td><td title="${p.title}">${names[r]||p.title}</td><td><code>${p.fc?"FC0"+p.fc+" · ":""}${p.size}</code></td>
      <td><b>${value(r)}</b></td><td>${sample?fresh(r)?sample[1]+" s":"Vanhentunut":"—"}</td><td>
      ${p.edit&&fresh(r)&&canWrite()?editButton(r):""}<button data-read="${r}" ${disabled(!state.identity)}>Lue</button></td></tr>`;
  }).join("")||'<tr><td colspan="6"><div class="empty"><h2>Ei osumia</h2><p>Kokeile toista nimeä tai rekisterinumeroa.</p><button data-clear-search>Tyhjennä suodattimet</button></div></td></tr>';
}
function exportCSV(){
  const lines=[["Tila","Aika","Rekisteri","Nimi","Raaka-arvo","Arvo","Yksikkö","Ikä (s)"]];
  const stamp=new Date().toISOString();
  for(const reg of filtered())lines.push([sSeries()?demo()?"S1255 Demo":"S1255 Modbus TCP":demo()?"Demo":"NibeGW",stamp,reg,names[reg],raw(reg)??"",
    fresh(reg)?(raw(reg)/points[reg].factor).toLocaleString("fi-FI",{useGrouping:false}):"",unit(reg),state.samples[reg]?.[1]??""]);
  const csv="\ufeff"+lines.map(row=>row.map(cell=>'"'+String(cell).replaceAll('"','""')+'"').join(";")).join("\r\n");
  const save=window.webkit?.messageHandlers?.saveCSV;
  if(save){save.postMessage(csv);return;}
  const a=document.createElement("a");
  a.href=URL.createObjectURL(new Blob([csv],{type:"text/csv;charset=utf-8"}));
  a.download="nibe-"+(demo()?"demo-":"")+stamp.slice(0,10)+".csv";
  a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),2000);
}
function journal(){
  const labels={verified:"Varmennettu",uncertain:"Epäselvä",mismatch:"Eri arvo",pending:"Kesken",expired:"Vanhentunut"};
  $("journal").innerHTML=state.journal.map((e,i)=>{
    const r=e.reg,ok=e.status==="verified";
    return `<article class="entry"><div><b>${names[r]} · ${r}</b><small>${timeText(new Date(e.time),true)}</small></div>
      <div>${value(r,e.before)} → ${value(r,e.after)}
      ${!ok&&e.actual!=null?`<small>Luettu ${value(r,e.actual)}</small>`:""}</div>
      <span class="tag ${ok?"":"error"}">${labels[e.status]}</span>
      ${ok&&canWrite()?`<button data-undo="${i}">Palauta</button>`:""}</article>`;
  }).join("")||`<div class="empty">${icon("journal")}<h2>Ei vielä muutoksia</h2><p>Tämän istunnon säädöt ja niiden tulokset näkyvät täällä.</p></div>`;
}
const cancel='<button type="button" data-cancel>Peruuta</button>';
function modal(html){
  const dlg=$("modal");
  dlg.innerHTML=html;
  if(!dlg.open)dlg.showModal();
}
function edit(reg){
  const p=points[reg],before=raw(reg);
  if(before==null||!p.edit||!canWrite())return;
  const min=Math.max(p.low,before-p.step)/p.factor,max=Math.min(p.high,before+p.step)/p.factor;
  const control=p.choices?`<select id="target" aria-label="Uusi arvo">${p.choices.map(n=>
    `<option value="${n}" ${n===before?"selected":""}>${value(reg,n)}</option>`).join("")}</select>`:
    `<div class="value"><button type="button" data-delta="-1" aria-label="Pienennä">−</button>
      <input id="target" type="number" step="${1/p.factor}" min="${min}" max="${max}" value="${before/p.factor}" required aria-label="Uusi arvo">
      <button type="button" data-delta="1" aria-label="Suurenna">+</button></div>
      <p>Sallittu nyt ${value(reg,Math.round(min*p.factor))} … ${value(reg,Math.round(max*p.factor))}</p>`;
  modal(`<form id="adjust"><h2 id="modal-title">${names[reg]}</h2>
    <p>${reg} · Nykyarvo ${value(reg,before)}</p>${control}
    <p>${descriptions[reg][1]}</p><div class="actions">${cancel}<button class="primary" id="preview" disabled>Esikatsele ${icon("arrow")}</button></div></form>`);
  const input=$("target");
  input.oninput=()=>{
    $("preview").disabled=!input.checkValidity()||Math.round(Number(input.value)*p.factor)===before;
  };
  $("adjust").onsubmit=e=>{
    e.preventDefault();
    if(!$("preview").disabled)act(()=>preview(reg,before,Math.round(Number(input.value)*p.factor)));
  };
}
async function preview(reg,before,after){
  if(!canWrite())return;
  const ticket=await request("preview",{reg,before,after});
  const real=!demo();
  modal(`<h2 id="modal-title">Vahvista muutos</h2>
    <p>${names[reg]} · ${reg}</p>
    <div class="value">${value(reg,before)} ${icon("arrow")} ${value(reg,after)}</div>
    <div class="note" id="destination"></div>
    ${real?'<label class="check"><input type="checkbox" id="consent">Tarkistin laitteen ja nykyarvon. Hyväksyn muutoksen.</label>':""}
    <div class="actions">${cancel}<button class="primary" id="apply" ${disabled(real)}>${real?"Kirjoita laitteelle":"Vahvista demossa"}</button></div>`);
  $("destination").textContent=real?`NIBE ${state.identity} · ${endpoint()}. Muutos kirjoitetaan lämpöpumppuun. Tarkista tulos myös näytöltä.`:"Demotila. Muutos koskee vain simulaattoria.";
  if(real)$("consent").onchange=()=>{$("apply").disabled=!$("consent").checked;};
  $("apply").onclick=()=>act(async()=>{
    if(!canWrite()||(real&&!$("consent").checked))return;
    $("modal").close();
    try{
      state=await request("commit",{code:ticket.code,confirm:true});
    }catch(error){
      if(error instanceof TypeError||error instanceof SyntaxError)throw new Error(errors.uncertain);
      throw error;
    }
    toast(names[reg]+" · "+value(reg,before)+" → "+value(reg,after)+" · Varmennettu");
  });
}
document.addEventListener("click",event=>{
  const b=event.target.closest("button");
  if(!b||busy||b.disabled||!state)return;
  const data=b.dataset;
  if(data.go)go(data.go);
  if("clearSearch" in data){$("filter").value="";$("group").value="all";registers();$("filter").focus();}
  if(data.model)selectModel(data.model);
  if(data.minutes){
    minutes=Number(data.minutes);
    document.querySelectorAll("[data-minutes]").forEach(el=>el.classList.toggle("on",el===b));
    chart();
  }
  if("update" in data)act(async()=>{
    state=await request(sSeries()?"update":"state");
    toast(demo()?"Demoarvot päivitetty":sSeries()?"Mittaukset luettu pumpulta.":"Viimeisimmät vastaanotetut mittaukset näytetään.");
  });
  if("readall" in data)act(async()=>{
    for(const reg of editable())state=await request("read",{reg});
    toast(sSeries()?"Kolme säätöä luettu.":"Neljä säätöä luettu.");
  });
  if(data.edit)edit(Number(data.edit));
  if(data.read)act(async()=>{
    const reg=Number(data.read);
    state=await request("read",{reg});
    toast(names[reg]+" · "+value(reg));
  });
  if(data.undo&&canWrite()){
    const e=state.journal[Number(data.undo)];
    act(()=>preview(e.reg,e.after,e.before));
  }
  if(data.demo)act(async()=>{
    state=await request("connect",{mode:data.demo});
    go("overview");
  });
  if(data.delta){
    const input=$("target");
    input.stepUp(Number(data.delta));
    input.oninput();
  }
  if("cancel" in data)$("modal").close();
  if(b.id==="export")exportCSV();
});
$("pair").onsubmit=e=>{
  e.preventDefault();
  act(async()=>{
    state=await request("connect",{mode:"wifi",ip:$("ip").value.trim()});
    toast("UDP-kuuntelu käynnissä. Odotetaan F1355-tunnistetta.");
  });
};
$("s-ip").oninput=$("unit").oninput=resetPermission;
$("allow-changes").onchange=()=>{
  $("s-join").textContent=$("allow-changes").checked?"Yhdistä ja salli säädöt":"Yhdistä lukutilassa";
};
$("s-ip").oninput=$("unit").oninput=()=>{
  resetPermission();
  $("route-result").hidden=true;
};
$("route").onclick=()=>act(async()=>{
  const ip=$("s-ip").value.trim();
  const box=$("route-result");
  box.hidden=true;
  const r=await request("route",{ip});
  if(ip!==$("s-ip").value.trim())return;
  box.textContent=ip+" · "+r.interface+" · "+(r.tunnel?
    "Liikenne kulkee tunnelin kautta. Tarkista vielä oikea asiakaskohde. Reittitarkistus ei ota yhteyttä pumppuun.":
    "Mac ei käytä utun-tunnelia tähän osoitteeseen. Jos olet muualla, varmista VPN-reitti ennen yhdistämistä.");
  box.hidden=false;
});
$("s-pair").onsubmit=e=>{
  e.preventDefault();
  act(async()=>{
    const options={mode:"s1255",ip:$("s-ip").value.trim(),unit:$("unit").valueAsNumber,
      allow_changes:$("allow-changes").checked};
    resetPermission();
    state=await request("connect",options);
    go("overview");
    toast(state.can_write?"Yhteys avattu. Säädöt sallittu tässä istunnossa.":"Yhteys avattu lukutilassa.");
  });
};
$("filter").oninput=registers;
$("group").onchange=registers;
$("glass").innerHTML=icon("search");
$("quick-icon").innerHTML=icon("settings");
document.querySelector("nav").innerHTML=Object.entries(pages).map(([key,title])=>
  `<button data-go="${key}" aria-label="${title}" title="${title}">${icon(key)}<span>${title}</span></button>`).join("");
window.addEventListener("resize",()=>{if(state&&page==="overview")chart();});
// A failed first read keeps the recovery button usable. Start one poller on success.
async function startDashboard(){
  if(loading||state)return;
  loading=true;
  $("retry").hidden=true;
  $("startup-message").textContent="Avataan näkymää…";
  try{
    state=await request("state");
    document.querySelector(".workspace").hidden=false;
    go("overview");
    $("startup").hidden=true;
    document.querySelector("aside").removeAttribute("inert");
    if(!state.cloud_only)setInterval(refresh,3000);
  }catch(err){
    document.querySelector(".workspace").hidden=true;
    $("startup").hidden=false;
    state=undefined;
    $("startup-message").textContent=err.message;
    $("retry").hidden=false;
  }finally{loading=false;}
}
$("retry").onclick=startDashboard;
document.addEventListener("keydown",event=>{
  if(!state||state.cloud_only||busy||$("modal").open||document.body.classList.contains("cl-busy"))return;
  if(!(event.metaKey||event.ctrlKey)||event.altKey||event.shiftKey||event.key.toLowerCase()!=="f")return;
  if(page!=="registers")return;
  event.preventDefault();
  $("filter").focus();
  $("filter").select();
});
startDashboard();
