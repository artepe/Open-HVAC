'use strict';
// Ouflex: Modbus map, live monitor, device info and snapshots. Device data rendered with textContent only.
(()=>{
    const $=id=>document.getElementById(id);
    const host=()=>$('oxsHost').value.trim();
    const mb=()=>({mb_port:Number($('oxmPort').value)||502,mb_unit:Number($('oxmUnit').value)||9});
    const call=(action,body={})=>api('/api/ouflex/'+action,Object.assign({host:host()},mb(),body));
    const el=(tag,cls,text)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=String(text);return n;};
    const msg=(text,cls='')=>{const m=$('oxsMsg');m.textContent=text;m.className='ox-hint '+cls;};
    let busy=false;
    async function run(fn){if(busy)return;busy=true;try{await fn();}catch(e){msg(e.message,'ox-err');}finally{busy=false;}}
    const fmtv=v=>v===undefined||v===null?'—':typeof v==='number'?v.toLocaleString('fi-FI',{maximumFractionDigits:3}):String(v);
    function download(name,text,type='text/plain'){
        const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([text],{type}));a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000);
    }
    const loaded={};

    // ---- Modbus map ---------------------------------------------------------------------------
    let map=null;
    async function loadMap(schedules=false){
        msg(schedules?'Luetaan kartta ja aikaohjelmat (noin 20 s)…':'Luetaan Modbus-kartta…');
        map=await call('modbus-map',{schedules});
        const g=$('oxmGroup'),cur=g.value;g.replaceChildren(el('option','','Kaikki ryhmät'));g.firstChild.value='';
        for(const [name,n] of Object.entries(map.groups)){const o=el('option','',`${name} (${n})`);o.value=name;g.append(o);}
        g.value=cur;
        $('oxmInfo').textContent=`${map.count} riviä (säätimen otsake ${map.declared}) · portti ${map.port}, yksikkö ${map.unit} · lukuvirheitä ${map.failed} · ${new Date(map.read_at*1000).toLocaleTimeString('fi-FI')}`;
        drawMap();fillLiveList();
        msg(`Modbus-kartta luettu: ${map.count} riviä.`,'ox-ok');
    }
    function drawMap(){
        const body=$('oxmRows');body.replaceChildren();if(!map)return;
        const q=$('oxmSearch').value.trim().toLowerCase(),g=$('oxmGroup').value,rw=$('oxmOnlyRw').checked;
        let shown=0;
        for(const r of map.rows){
            if(g&&r.group_fi!==g)continue;
            if(rw&&!r.writable)continue;
            if(q&&!`${r.name} ${r.register} ${r.object} ${r.property}`.toLowerCase().includes(q))continue;
            if(++shown>600)break;
            const tr=document.createElement('tr');
            tr.append(el('td','',r.group_fi));
            const name=el('td','',r.name||`objekti ${r.object}`);name.title=`objekti ${r.object} · ominaisuus ${r.property} · ${r.count} rek. · skaalaus ${r.scaling}${r.signed?' · etumerkillinen':''}`;tr.append(name);
            tr.append(el('td','',r.register));
            const v=el('td','oxm-v',r.error?'virhe: '+r.error:(r.text??fmtv(r.value)));if(r.error)v.className='oxm-err';tr.append(v);
            const act=el('td');
            if(r.writable&&r.count<=2&&r.property!==56&&r.property!==57&&!r.error&&r.value!==undefined){
                const inp=el('input');inp.value=r.value;inp.inputMode='decimal';inp.setAttribute('aria-label','Uusi arvo: '+r.name);
                const save=el('button','','Tallenna');save.disabled=true;
                inp.oninput=()=>{save.disabled=inp.value.trim()===''||Number(inp.value.replace(',','.'))===r.value;};
                save.onclick=()=>run(async()=>{
                    if(!$('oxsAllow').checked)throw Error('Salli muutokset ensin');
                    if(!confirm(`${host()} · ${r.name} (rekisteri ${r.register})\n${fmtv(r.value)} → ${inp.value}`))return;
                    const e=await call('modbus-write',{register:r.register,value:inp.value,expected:r.value,label:r.name,authorized:true});
                    r.value=e.readback;r.text=String(e.readback);r.regs=e.readback_regs;drawMap();
                    msg(`✓ ${r.name}: ${fmtv(e.previous)} → ${fmtv(e.readback)} (Modbus)`+(e.rpc_readback!==undefined?` · RPC näkee ${fmtv(Math.round(e.rpc_readback*1000)/1000)}`:'')+'. Palautus Kirjoitukset-osiossa.','ox-ok');
                });
                act.append(inp,save);
            }else if(r.count>4&&r.value&&r.value.records){
                const b=el('button','','Näytä');b.onclick=()=>{alert(r.value.records.map((x,i)=>`${String(i).padStart(2)}: ${x.join(', ')}`).join('\n'));};act.append(b);
            }
            tr.append(act);body.append(tr);
        }
        if(shown>600){const tr=el('tr'),td=el('td','ox-hint','Näytetään 600 ensimmäistä. Tarkenna hakua.');td.colSpan=5;tr.append(td);body.append(tr);}
    }
    async function exportMap(format){
        const r=await call('modbus-export',{format});
        download(r.filename,r.text,format==='csv'?'text/csv':'text/yaml');
        msg(`Viety ${r.filename}.`,'ox-ok');
    }

    // ---- live monitor --------------------------------------------------------------------------
    const COLORS=['#3fb6e8','#e8833f','#7bd389','#d36be0','#e8d23f','#f0626f','#9aa7ff','#5ee0c8'];
    let picks=[],series=[],timer=null;
    function candidates(){
        const out=[];
        if(map)for(const r of map.rows){if(r.property===85&&r.count<=2)out.push({label:`${r.name} · rek. ${r.register}`,name:r.name,object:r.object,property:85,scale:1});}
        return out;
    }
    function fillLiveList(){
        const dl=$('oxmLiveList');dl.replaceChildren();
        for(const c of candidates()){const o=el('option');o.value=c.label;dl.append(o);}
    }
    function drawChips(){
        const box=$('oxmLiveChips');box.replaceChildren();
        picks.forEach((p,i)=>{
            const chip=el('span','oxm-chip');const sw=el('span','oxm-sw');sw.style.background=COLORS[i%COLORS.length];
            const last=series.length?series[series.length-1].v[i]:undefined;
            const x=el('button','','✕');x.setAttribute('aria-label','Poista '+p.name);x.onclick=()=>{picks.splice(i,1);series=[];drawChips();drawChart();};
            chip.append(sw,el('span','',`${p.name}: ${fmtv(last)}`),x);box.append(chip);
        });
    }
    async function addPick(){
        if(!map)await loadMap();
        const q=$('oxmLiveSearch').value.trim().toLowerCase();if(!q)return;
        const c=candidates().find(c=>c.label.toLowerCase()===q)||candidates().find(c=>c.label.toLowerCase().includes(q));
        if(!c)throw Error('Pistettä ei löytynyt Modbus-kartasta');
        if(picks.some(p=>p.object===c.object))return;
        if(picks.length>=8)throw Error('Enintään 8 pistettä');
        picks.push(c);series=[];$('oxmLiveSearch').value='';drawChips();drawChart();
    }
    async function tick(){
        if(!picks.length)return;
        const r=await api('/api/ouflex/monitor',{host:host(),points:picks.map(p=>({object:p.object,property:p.property}))});
        series.push({t:r.time,v:r.values.map(v=>typeof v.value==='number'?v.value:null)});
        if(series.length>2000)series.shift();
        $('oxmLiveInfo').textContent=`${series.length} näytettä · viimeisin ${new Date(r.time*1000).toLocaleTimeString('fi-FI')}`;
        drawChips();drawChart();
    }
    function start(){
        stop();if(!picks.length)throw Error('Lisää ensin piste');
        const every=Number($('oxmLiveEvery').value)*1000;
        const loop=async()=>{try{await tick();}catch(e){$('oxmLiveInfo').textContent='Lukuvirhe: '+e.message;}};
        loop();timer=setInterval(()=>{if(!$('oxsLiveCard').hidden)loop();},every);
        msg('Seuranta käynnissä. Pysähtyy, kun painat Pysäytä.','ox-ok');
    }
    function stop(){if(timer){clearInterval(timer);timer=null;}}
    function drawChart(){
        const cv=$('oxmChart'),ctx=cv.getContext('2d'),W=cv.width,H=cv.height,pad=46;
        ctx.clearRect(0,0,W,H);
        const css=getComputedStyle(document.documentElement);ctx.font='12px system-ui';ctx.fillStyle=css.getPropertyValue('--muted')||'#888';ctx.strokeStyle=css.getPropertyValue('--line')||'#444';
        if(series.length<1){ctx.fillText('Ei vielä näytteitä.',pad,H/2);return;}
        let lo=Infinity,hi=-Infinity;for(const s of series)for(const v of s.v)if(v!==null){lo=Math.min(lo,v);hi=Math.max(hi,v);}
        if(!isFinite(lo)){ctx.fillText('Ei numeerisia arvoja.',pad,H/2);return;}
        if(hi-lo<1e-6){hi+=1;lo-=1;}const span=hi-lo;hi+=span*.05;lo-=span*.05;
        const t0=series[0].t,t1=Math.max(series[series.length-1].t,t0+1);
        const X=t=>pad+(t-t0)/(t1-t0)*(W-pad-10),Y=v=>H-24-(v-lo)/(hi-lo)*(H-34);
        ctx.lineWidth=1;for(let i=0;i<=4;i++){const v=lo+(hi-lo)*i/4,y=Y(v);ctx.beginPath();ctx.moveTo(pad,y);ctx.lineTo(W-10,y);ctx.stroke();ctx.fillText(v.toFixed(Math.abs(hi-lo)<10?2:1),4,y+4);}
        ctx.fillText(new Date(t0*1000).toLocaleTimeString('fi-FI'),pad,H-6);const e=new Date(t1*1000).toLocaleTimeString('fi-FI');ctx.fillText(e,W-10-ctx.measureText(e).width,H-6);
        picks.forEach((p,i)=>{ctx.strokeStyle=COLORS[i%COLORS.length];ctx.lineWidth=2;ctx.beginPath();let on=false;
            for(const s of series){const v=s.v[i];if(v===null||v===undefined){on=false;continue;}const x=X(s.t),y=Y(v);if(on)ctx.lineTo(x,y);else{ctx.moveTo(x,y);on=true;}}
            ctx.stroke();});
    }
    function liveCsv(){
        if(!series.length)throw Error('Ei tallennettavia näytteitä');
        const head=['aika',...picks.map(p=>p.name)].join(';');
        const lines=series.map(s=>[new Date(s.t*1000).toISOString(),...s.v.map(v=>v===null?'':String(v).replace('.',','))].join(';'));
        download(`ouflex-seuranta-${host()}-${new Date().toISOString().slice(0,19).replace(/:/g,'')}.csv`,[head,...lines].join('\n')+'\n','text/csv');
    }

    // ---- device ---------------------------------------------------------------------------------
    async function loadDevice(){
        msg('Luetaan laitetiedot…');
        const d=await call('device-info');
        const kv=$('oxmKv');kv.replaceChildren();
        const add=(k,v)=>{kv.append(el('dt','',k),el('dd','',v??'—'));};
        add('Nimi',d.name);add('Laiteversio',d.device_version);add('Alusta',d.sw_version);add('Sovellus',d.application);
        add('Alustan käännösaika',d.build_time);add('Sarjanumero',d.serial);
        add('RPC-portit',`device ${d.ports.device} · platform ${d.ports.platform}`);
        add('Modbus TCP',d.modbus.ok?`portti ${d.modbus.port}, yksikkö ${d.modbus.unit} · ${d.modbus_rows??'?'} riviä`:'ei yhteyttä: '+d.modbus.error);
        add('Säätimen kello',d.clock?`${d.clock}`+(Math.abs(d.clock_offset_min)>2?` · poikkeaa Macista ${d.clock_offset_min} min`:' · täsmää Maciin'):'—');
        const al=$('oxmAlarms');al.replaceChildren();
        if(d.alarms_active&&d.alarms_active.length){for(const a of d.alarms_active)al.append(el('div','ox-alarm',`${a.name} · tila 0x${a.value.toString(16).toUpperCase()}`));}
        else al.textContent=d.alarms_error?'Hälytystilaa ei saatu: '+d.alarms_error:`Ei aktiivisia (${d.alarms_total??0} hälytyspistettä).`;
        $('oxmWd').textContent=(d.watchdog_tail||[]).join('\n')||'—';
        await loadSnaps();
        msg('Laitetiedot luettu.','ox-ok');
    }
    async function setClock(){
        if(!$('oxsAllow').checked)throw Error('Salli muutokset ensin');
        if(!confirm(`Asetetaanko säätimen ${host()} kello Macin aikaan ${new Date().toLocaleString('fi-FI')}?`))return;
        $('oxmClockMsg').textContent='Asetetaan… (säädin voi olla hetken hidas)';
        const r=await call('set-clock',{authorized:true});
        $('oxmClockMsg').textContent=r.result==='ok'?`✓ Kello asetettu: ${r.readback[2]}.${r.readback[1]}.${r.readback[0]} ${String(r.readback[4]).padStart(2,'0')}:${String(r.readback[5]).padStart(2,'0')}`:'Takaisinluku poikkesi, tarkista laitetiedot.';
        await loadDevice();
    }
    let snaps=[];
    async function loadSnaps(){
        const r=await call('snapshots');snaps=r.snapshots.filter(s=>s.host===host());
        const body=$('oxmSnaps');body.replaceChildren();
        if(!snaps.length){const tr=el('tr');const td=el('td','ox-hint','Ei vielä tilannekuvia tästä laitteesta.');td.colSpan=4;tr.append(td);body.append(tr);return;}
        for(const s of snaps){
            const tr=el('tr');tr.append(el('td','',new Date(s.time*1000).toLocaleString('fi-FI')),el('td','',s.note||''),el('td','',s.count));
            const td=el('td');const live=el('button','','Nykytilaan');live.onclick=()=>run(()=>diff(s.name,'live'));td.append(live);
            const other=snaps.find(o=>o.time>s.time);
            if(other){const b=el('button','','Seuraavaan');b.onclick=()=>run(()=>diff(s.name,snaps.filter(o=>o.time>s.time).sort((a,b)=>a.time-b.time)[0].name));td.append(b);}
            tr.append(td);body.append(tr);
        }
    }
    async function snapshot(){
        msg('Otetaan tilannekuvaa (noin 20 s)…');
        const r=await call('snapshot',{note:$('oxmSnapNote').value});
        $('oxmSnapNote').value='';msg(`✓ Tilannekuva tallennettu: ${r.count} arvoa.`,'ox-ok');await loadSnaps();
    }
    async function diff(a,b){
        msg(b==='live'?'Verrataan nykytilaan (noin 15 s)…':'Verrataan…');
        const r=await call('snapshot-diff',{a,b});
        $('oxmDiffInfo').textContent=`${r.count} muuttunutta arvoa · ${a} → ${b==='live'?'nykytila':b}`;
        const body=$('oxmDiff');body.replaceChildren();
        for(const c of r.changed){const tr=el('tr');tr.append(el('td','',c.group||''),el('td','',c.name||c.key),el('td','oxm-v',fmtv(c.a)),el('td','oxm-v',fmtv(c.b)));body.append(tr);}
        msg('Vertailu valmis.','ox-ok');
    }

    // ---- wiring -----------------------------------------------------------------------------------
    $('oxmLoad').onclick=()=>run(()=>loadMap(false));
    $('oxmSched').onclick=()=>run(()=>loadMap(true));
    $('oxmHa').onclick=()=>run(()=>exportMap('ha'));
    $('oxmCsv').onclick=()=>run(()=>exportMap('csv'));
    $('oxmSearch').oninput=drawMap;$('oxmGroup').onchange=drawMap;$('oxmOnlyRw').onchange=drawMap;
    $('oxmLiveAdd').onclick=()=>run(addPick);
    $('oxmLiveSearch').onkeydown=e=>{if(e.key==='Enter')run(addPick);};
    $('oxmLiveStart').onclick=()=>run(async()=>start());
    $('oxmLiveStop').onclick=()=>{stop();msg('Seuranta pysäytetty.');};
    $('oxmLiveCsv').onclick=()=>run(async()=>liveCsv());
    $('oxmLiveClear').onclick=()=>{series=[];drawChips();drawChart();$('oxmLiveInfo').textContent='';};
    $('oxmInfoLoad').onclick=()=>run(loadDevice);
    $('oxmClock').onclick=()=>run(setClock);
    $('oxmSnap').onclick=()=>run(snapshot);
    $('oxsHost').addEventListener('input',()=>{stop();map=null;picks=[];series=[];for(const k in loaded)delete loaded[k];});
    window.OuflexMore={open(id,connected){
        if(loaded[id]===connected)return;loaded[id]=connected;
        if(id==='modbus')run(()=>loadMap(false));
        else if(id==='live'){drawChart();if(!map)run(()=>loadMap(false));}
        else if(id==='device')run(loadDevice);
    }};
})();

;(()=>{
// Integrated display start image: vendor "Update UI" path, see ouflex_display.py.
const get=id=>document.getElementById(id);
const out=get('ekLogoStatus'),dialog=get('ekSteps');
const host=()=>get('oxsHost').value.trim();
const call=(action,body={})=>api('/api/ouflex/'+action,{host:host(),...body});
let image=null,pkgSha=null,busy=false,edited=null;
let staged=null,needsRestart=false;
const log=(...l)=>{
 out.textContent=l.join('\n');
 if(dialog.open)get('ekStatus').textContent=out.textContent;
};
const b64=u8=>{let s='';for(let i=0;i<u8.length;i+=0x8000)s+=String.fromCharCode(...u8.subarray(i,i+0x8000));return btoa(s);};
const hex=buf=>Array.from(new Uint8Array(buf),b=>b.toString(16).padStart(2,'0')).join('');
async function run(fn){
 if(busy)return;
 busy=true;get('ekControls').disabled=true;document.body.style.cursor='progress';
 try{await fn();}
 catch(e){log('Virhe: '+e.message+(needsRestart?' Tarkista, että säädin käynnistyi.':''));}
 finally{busy=false;get('ekControls').disabled=false;document.body.style.cursor='';}
}
function show(r){
 get('ekOrig').src='data:image/bmp;base64,'+r.original_b64;get('ekOrig').hidden=false;
 if(r.changed_bytes){get('ekPreview').src='data:image/bmp;base64,'+r.image_b64;get('ekPreview').hidden=false;}
}
function report(r,title){
 const L=[title,`Valmistajan paketti: UI ${r.reference.version}, ${r.reference.size} tavua, SHA-256 ${r.reference.sha256.slice(0,16)}…`,
 `Käynnistyskuvan paikka: siirtymä ${r.slot}, 7 798 tavua`,
 `Muuttuneet tavut: ${r.changed_bytes}${r.changed_range?` (alue ${r.changed_range[0]}–${r.changed_range[1]})`:''}`,
 `Vain käynnistyskuva muuttuu: ${r.only_image_changed?'kyllä':'EI'} · versiomerkintä VER_2.3.2: ${r.version_marker?'kyllä':'EI'}`,
 `Paketin SHA-256: ${r.package_sha256}`];
 if('prepared_package_match' in r)L.push(`Valittu BIN = valmistajan UI 2.3.2 + tämä kuva: ${r.prepared_package_match?'kyllä, tavu tavulta':'EI'}`);
 if(r.backup)L.push(`Varmuuskopio: ${r.backup}`,`Laite: ${r.device['/ftp/deviceversion.txt']} · platform ${r.device['/root/Device/version/swversion.txt']} · ${r.device.application}`);
 return L;
}
get('ekEdit').onclick=()=>run(async()=>{
 log('Avataan kuvaeditoria…');
 const r=await call('display-image');
 OumanImage.open({title:'Ouflexin käynnistyskuva',width:r.width,height:r.height,levels:r.levels,src:edited||r.current,
  hint:get('rsProgHint').textContent,
  actions:[{label:'Käytä käynnistyskuvana',close:true,run:async grey=>{
   const e=await call('display-encode',{grey});image=e.image;edited=e.preview;get('ekBmp').value='';
   const c=await call('display-check',{image,package_sha256:pkgSha||undefined});show(c);
   const ok=c.only_image_changed&&c.version_marker&&c.prepared_package_match!==false;
   get('ekPrepare').disabled=!ok;
   log(...report(c,ok?'Yhteensopiva. Jatka painikkeella Varmuuskopioi ja valmistele.':'EI yhteensopiva.'));
   return 'Kuva valmis.';}},
   {label:'Tallenna näyttöön',primary:true,run:async(_,pixels)=>{
    await window.OuflexMore.saveDisplay(pixels,pkgSha);
    return '';
   }}]});
 log(r.current_is_vendor?'Editori avattiin valmistajan alkuperäisellä kuvalla.':'Editori avattiin viimeksi näytölle kirjoitetulla kuvalla.');
});
get('ekBmp').onchange=async e=>{edited=null;const f=e.target.files[0];image=f?b64(new Uint8Array(await f.arrayBuffer())):null;get('ekPrepare').disabled=true;get('ekPreview').hidden=true;log(f?'Kuva valittu. Tarkista yhteensopivuus.':'');};
get('ekBin').onchange=async e=>{const f=e.target.files[0];pkgSha=f?hex(await crypto.subtle.digest('SHA-256',await f.arrayBuffer())):null;get('ekPrepare').disabled=true;};
get('ekCheck').onclick=()=>run(async()=>{
 if(!image)throw Error('Valitse BMP-kuva.');
 const r=await call('display-check',{image,package_sha256:pkgSha||undefined});show(r);
 const ok=r.only_image_changed&&r.version_marker&&r.prepared_package_match!==false;
 get('ekPrepare').disabled=!ok;log(...report(r,ok?'Yhteensopiva.':'EI yhteensopiva.'));
});
function setStep(step){
 get('ekStop').hidden=step!=='prepared';
 get('ekMode').hidden=get('ekWrite').hidden=step!=='stopped';
 get('ekProg').checked=false;
 get('ekWrite').disabled=true;
 get('ekVerification').hidden=step!=='written';
 get('ekRestart').hidden=!needsRestart;
 get('ekClose').textContent=needsRestart?'Sulje silti':'Sulje';
}
function checkTarget(){
 if(!get('oxsAllow').checked)throw Error('Valitse ensin ”Salli muutokset”.');
 if(!staged||staged.host!==host())throw Error('Osoite vaihtui. Valmistele kuva uudelleen.');
}
async function prepare(body,title){
 const address=host();
 staged=null;needsRestart=false;setStep('preparing');
 get('ekTarget').textContent='Ouflex · UI 2.3.2 · '+address;
 get('ekPicture').hidden=true;
 dialog.showModal();
 if(!address)throw Error('Anna Ouflexin osoite.');
 if(!get('oxsAllow').checked)throw Error('Valitse ensin ”Salli muutokset”.');
 if(body.grey){
  log('Valmistellaan käynnistyskuvaa…');
  const encoded=await call('display-encode',{grey:body.grey});
  body={image:encoded.image,package_sha256:body.package_sha256};
 }
 if(!confirm(`Luetaanko säätimen ${address} versiot ja tallennetaanko palautuskuva Macille? Säätimeen ei vielä kirjoiteta.`)){
  dialog.close();return;
 }
 log('Tallennetaan palautuskuvaa Macille…');
 const r=await call('display-prepare',{...body,host:address});
 staged={host:address,package_sha256:r.package_sha256};
 get('ekPicture').src='data:image/bmp;base64,'+r.image_b64;
 get('ekPicture').hidden=false;
 if(!body.image||body.image===image)show(r);
 out.textContent=report(r,title).join('\n');
 get('ekStatus').textContent='Palautuskuva on tallessa. Pysäytä säädin, jotta voit asettaa näytön ohjelmointitilaan. Säätö keskeytyy siirron ajaksi (noin 2 min).';
 setStep('prepared');
}
window.OuflexMore.saveDisplay=(pixels,checksum)=>run(()=>prepare(
 {grey:b64(pixels),package_sha256:checksum||undefined},'Valmisteltu käynnistyskuva.'));
get('ekPrepare').onclick=()=>run(()=>prepare({image,package_sha256:pkgSha||undefined},'Valmisteltu: uusi käynnistyskuva.'));
get('ekRestorePrep').onclick=()=>run(()=>prepare({mode:'restore'},'Valmisteltu: valmistajan alkuperäinen UI 2.3.2 (palautus).'));
get('ekStop').onclick=()=>run(async()=>{
 checkTarget();
 if(!confirm(`Pysäytetäänkö säädin ${staged.host}? Säätö ja näyttö pysähtyvät, kunnes säädin käynnistetään uudelleen.`))return;
 needsRestart=true;setStep('stopping');log('Pysäytetään säädintä…');
 const r=await call('display-stop',{...staged,authorized:true});
 if(!r.ok)throw Error('Pysäytys ei vahvistunut.');
 setStep('stopped');log('Säädin on pysäytetty. Aseta näyttö ohjelmointitilaan ja vahvista valintaruudulla.');
});
get('ekProg').onchange=e=>{get('ekWrite').disabled=!e.target.checked;};
get('ekWrite').onclick=()=>run(async()=>{
 checkTarget();
 if(get('ekMode').hidden||!get('ekProg').checked)return;
 if(!confirm(`Tallennetaanko kuva säätimen ${staged.host} näyttöön? Älä katkaise virtaa siirron aikana (noin 2 minuuttia).`))return;
 setStep('writing');log('Tallennetaan näyttöön… Älä katkaise virtaa tai sulje ikkunaa.');
 const r=await call('display-write',{...staged,authorized:true,programming_mode:true});
 needsRestart=!r.platform_started;
 setStep('written');
 log(`Kuva tallennettu näyttöön (${r.seconds} s). `+(needsRestart?'Käynnistä säädin.':'Säädin käynnistettiin uudelleen.'));
});
get('ekVerify').onclick=()=>run(async()=>{const r=await call('display-verify',staged);log(`Säädin vastaa: ${r.deviceversion}, ${r.application}.`,'Tarkista näytön käynnistyskuva ja valitse Näen kuvan / En näe.');});
const seen=v=>run(async()=>{const r=await call('display-verify',{...staged,seen:v});log(`Kirjattu: käyttäjä ${v?'näki':'ei nähnyt'} kuvan. Säädin ${r.deviceversion}, ${r.application}.`);});
get('ekSeen').onclick=()=>seen(true);get('ekNotSeen').onclick=()=>seen(false);
get('ekStart').onclick=get('ekRestart').onclick=()=>run(async()=>{
 const address=dialog.open?staged.host:host();
 if(!confirm(`Käynnistetäänkö säädin ${address} uudelleen?`))return;
 log('Käynnistetään säädintä…');
 const r=await call('display-start',{host:address});
 if(r.ok){needsRestart=false;setStep(get('ekVerification').hidden?'cancelled':'written');}
 log(r.ok?'Säädin käynnistetty.':'Käynnistys ei vahvistunut.');
});
function closeTransfer(){
 if(busy)return;
 if(needsRestart&&!confirm('Säädin voi olla pysähtynyt. Suljetaanko ikkuna käynnistämättä säädintä?'))return;
 dialog.close();
}
get('ekClose').onclick=closeTransfer;
dialog.oncancel=e=>{e.preventDefault();closeTransfer();};
get('ekJournal').onclick=()=>run(async()=>{const r=await call('display-journal');log(...r.rows.map(x=>JSON.stringify(x)));});
})();
