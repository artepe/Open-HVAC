'use strict';
(() => {
    const el = key => document.getElementById('c' + key);
    const call = (action, data={}) => api('/api/c203/'+action, data);
    let sample={rows:[]}, checking=false;
    const node=(tag,text='')=>{const n=document.createElement(tag); n.textContent=text; return n};
    const clock=s=>s ? new Date(s).toLocaleTimeString('fi-FI',{hour12:false}) : '—';
    const number=r=>r?.value==null?'—':r.value.toLocaleString('fi-FI',{minimumFractionDigits:r.decimals,maximumFractionDigits:r.decimals,useGrouping:false});
    const note=(text,warn=false)=>{el('Note').textContent=text; el('Note').classList.toggle('cwarn',warn)};
    function busy(b){
        for(const id of ['Quick','All','Port','Addr','Saved','Refresh']) el(id).disabled=b;
        el('Progress').hidden=el('Cancel').hidden=!b;
        el('Quick').disabled=el('All').disabled=b||!el('Port').value;
    }
    function renderTable(){
        const term=el('Query').value.toLowerCase().trim(), group=el('Group').value, filter=el('Filter').value;
        const rows=sample.rows.filter(r=>(!group||r.group===group)&&
            (!filter||(filter==='alarm'?r.mask&&r.text==='Aktiivinen':r.status!=='ok'))&&
            [r.name,r.technical,r.address,r.offset].join(' ').toLowerCase().includes(term));
        el('Count').textContent=rows.length+' / '+sample.rows.length;
        const fragment=document.createDocumentFragment();
        for(const r of rows){
            const tr=node('tr'), cell=t=>{const c=node('td',t);tr.append(c);return c};
            cell(r.address).append(node('small',r.offset));
            const name=cell(r.name);
            name.append(node('small',r.technical));
            const value=cell(''), bad=r.status!=='ok';
            const text=bad?r.status:r.text||(number(r)+(r.unit?' '+r.unit:''));
            const v=node('strong',text);
            if(bad||r.text==='Aktiivinen'||r.text==='Alarajalla') v.className='cwarn';
            if(r.text==='Ei käytössä') v.className='cminor';
            value.append(v,node('small',r.kind==='BLOCK'?'120 × U16':r.kind+(r.decimals?' / '+10**r.decimals:'')));
            if(r.writable&&!bad&&r.value!=null){
                const b=node('button','Muuta');b.className='cedit';
                b.onclick=guard(()=>change(r));value.append(b);
            }
            const raw=cell('');
            if(r.kind==='BLOCK'&&!bad){
                const d=node('details');d.append(node('summary','Näytä 120 sanaa'));
                for(let i=0;i<120;i+=4)d.append(node('small',(r.address+i)+' · '+r.words.slice(i,i+4).join(' ')));
                raw.append(d);
            } else raw.append(node('code',bad?'—':r.words.join(' ')));
            cell(clock(r.time)); fragment.append(tr);
        }
        el('Rows').replaceChildren(fragment);
    }
    async function change(r){
        const limits=r.enum?r.enum.replace(/;/g,', '):r.min+' … '+r.max+(r.unit?' '+r.unit:'');
        const input=prompt(r.name+'\nNykyinen arvo: '+number(r)+'\nSallittu: '+limits+'\n\nUusi arvo:',number(r));
        if(input===null)return;
        const value=Number(input.replace(',','.'));
        if(!Number.isFinite(value))throw Error('Anna luku.');
        busy(true);
        try{
            const w=await call('write',{port:el('Port').value,unit:Number(el('Addr').value),address:r.address,value,expected:r.value});
            r.value=w.value;r.text=w.text||'';r.time=w.time;
            note(r.name+': '+w.before+' → '+w.value+(r.unit?' '+r.unit:'')+' · kirjoitettu ja luettu takaisin');
            renderTable();
        }finally{busy(false)}
    }
    function display(d,saved){
        sample=d;
        const rows=d.rows, by=new Map(rows.map(r=>[r.address,r]));
        const current=k=>{const r=by.get(k);return r?.text||number(r)+(r?.unit?' '+r.unit:'')};
        el('Export').disabled=el('Json').disabled=!rows.length;
        el('Group').replaceChildren(new Option('Kaikki ryhmät',''),...[...new Set(rows.map(r=>r.group))].map(x=>new Option(x,x)));
        el('Query').value=el('Filter').value='';
        const metrics=el('Metrics');metrics.replaceChildren();
        const cards=[
            [201,'Ulkolämpötila','Rekisteri 201 · S32','#74c9f8'],
            [209,'L2 menovesi','Tavoite '+current(272),'#f3aa64'],
            [211,'L2 paluuvesi', 'Suuntaissiirto '+current(720),'#78d2be'],
            [215,'LV menovesi','Kierto '+current(217),'#f28799']
        ];
        for(const [id,title,sub,color] of cards){
            const r=by.get(id),item=node('div');item.className='cmetric';
            const head=node('b',title);
            const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
            svg.setAttribute('viewBox','0 0 18 18');
            const path=document.createElementNS(svg.namespaceURI,'path');
            path.setAttribute('d',id===201?'M9 1v16M2 5l14 8M2 13l14-8M6 3l3 2 3-2M6 15l3-2 3 2':
                id===215?'M9 1C6 6 3.5 8 3.5 11a5.5 5.5 0 1 0 11 0C14.5 8 12 6 9 1ZM6 11q0 2 2 3':
                id===209?'M2 14L14 2M5 2h9v9':'M15 3L3 15M3 6v9h9');
            for(const [k,v] of Object.entries({stroke:color,fill:'none','stroke-width':'1.8','stroke-linecap':'round','stroke-linejoin':'round'}))path.setAttribute(k,v);
            svg.append(path);head.prepend(svg);
            const val=node('strong',r?.text||number(r));
            if(r?.value!=null&&!r.text)val.append(node('span',' °C'));
            item.append(head,val,node('small',sub));metrics.append(item);
        }
        renderTable();
        if(!rows.length){note('Valitse USB-portti ja lue mittaukset.');el('Info').textContent='';return}
        const e=d.errors, label=saved?'Tallenne':'Lukutulos';
        if(!d.start){note(d.error||'Ei onnistuneita lukuja',true);el('Info').textContent='';return}
        note((d.error?d.error+' · ':'')+label+' '+new Date(d.start).toLocaleDateString('fi-FI')+' klo '+clock(d.start)+'–'+clock(d.end)+
            ' · osoite '+d.unit+' · '+d.ok+'/'+rows.length+' pistettä · '+d.words.toLocaleString('fi-FI')+' rekisteriä'+
            (by.get(262)?.value===0?' · L1 ei käytössä':''),!!d.error);
        el('Info').textContent=d.requests+' pyyntöä · '+e.timeout+' aikakatkaisua · '+e.crc+' CRC-virhettä · '+e.exception+' Modbus-poikkeusta · '+e.io+' yhteysvirhettä';
    }
    async function refresh(){
        const prev=el('Port').value, {ports}=await call('ports');
        el('Port').replaceChildren(...ports.map(p=>new Option(p.title,p.port)));
        if(ports.some(p=>p.port===prev))el('Port').value=prev;
        if(!ports.length)el('Port').add(new Option('Ei USB-sovitinta',''));
        el('NoPort').hidden=ports.length>0;
        el('Quick').disabled=el('All').disabled=checking||!ports.length;
    }
    async function monitor(){
        if(checking)return;
        checking=true;
        try{
            let s=await call('status');
            while(s.running){
                busy(true);el('Progress').max=s.total||1;el('Progress').value=s.done;
                note('Luetaan osoitetta '+el('Addr').value+' · '+s.done+' / '+(s.total||'…')+' lohkoa. Pidä USB-yhteys kytkettynä.');
                await new Promise(resolve=>setTimeout(resolve,650));s=await call('status');
            }
            const result=await call('result',{mode:'latest'});
            if(result.rows.length)display(result,false);
            if(s.error)note(s.error+' · Tarkista portti ja kytkentä. Edellinen kokonainen tallenne on säilytetty.',true);
        }finally{busy(false);checking=false}
    }
    async function read(mode){
        if(!el('Port').value)throw Error('Kytke USB-sovitin ja päivitä porttilista.');
        busy(true);
        try{
            await call('read',{mode,port:el('Port').value,unit:Number(el('Addr').value)});
            await monitor();
        }finally{busy(false)}
    }
    function exportData(json){
        const q=v=>'"'+String(v??'').replace(/"/g,'""')+'"';
        const csv=[['Rekisteri','PDU','Piste','Tunniste','Tyyppi','Arvo','Yksikkö','Tila','Raakasanat','Luettu'],
            ...sample.rows.map(r=>[r.address,r.offset,r.name,r.technical,r.kind,r.text==='Ei käytössä'&&r.unit==='°C'?'':String(r.value??'').replace('.',','),r.unit,
                r.status==='ok'?r.text||'OK':r.status,r.words.join(' '),r.time])];
        const blob=new Blob([json?JSON.stringify(sample,null,2):'\uFEFF'+csv.map(a=>a.map(q).join(';')).join('\r\n')],
            {type:json?'application/json':'text/csv;charset=utf-8'});
        const a=node('a');a.href=URL.createObjectURL(blob);a.download='C203-'+sample.unit+'-'+sample.mode+(json?'.json':'.csv');
        document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),10000);
    }
    const guard=fn=>async()=>{try{await fn()}catch(e){note(e.message,true)}};
    el('Quick').onclick=guard(()=>read('quick'));
    el('All').onclick=guard(()=>read('all'));
    el('Refresh').onclick=guard(refresh);
    el('Cancel').onclick=guard(()=>call('cancel'));
    el('Saved').onclick=guard(async()=>{
        const result=await call('result',{mode:'all'});
        if(result.rows.length)display(result,true);else note('Koko kartan lukua ei ole vielä tallennettu.');
    });
    el('Query').oninput=el('Group').onchange=el('Filter').onchange=renderTable;
    el('Export').onclick=()=>exportData(false);el('Json').onclick=()=>exportData(true);
    guard(async()=>{
        busy(true);
        try{
            await refresh();
            const saved=await call('result',{mode:'all'});
            display(saved.rows.length?saved:await call('result',{mode:'quick'}),true);
            if((await call('status')).running)await monitor();
        }finally{busy(false)}
    })();
})();
