'use strict';

window.scada=(()=>{
    const names={
        eh800:'Ouman EH-800 · USB',ouflexc:'Ouman C203 / S203 · USB',eh203:'Ouman EH-203',mango:'Mango R290 · Control',ouflex:'Ouman Ouflex · network',
        overview:'Overview',process:'Process view',devices:'Devices',parameters:'Parameters',
        trend:'Trend',refrigeration:'Refrigeration calculations',electrical:'Electrical measurements',
        ai:'AI analysis',alarms:'Alarm rules',protocol:'Protocol analysis',recorder:'Recorder',
        reports:'Service report',buildings:'Sites',gateway:'Raksense Gateway',settings:'Settings'
    };
    let active='overview',workbench={prefs:{},rows:[],entities:[],derived:[],recordings:[]};
    let entityLimit=120, pendingRequest=false, lastTrend=0, playback=null, playbackTimer, latestAI='';
    let reportLogo='';
    let notified=null;
    const date=at=>Number.isFinite(at)?new Date(at*1000).toLocaleString('en-GB'):'—';
    const selection=()=>workbench.prefs.selection||[];
    const prefs=()=>workbench.prefs;
    const entries=()=>[...workbench.rows,...workbench.entities,...workbench.derived];
    const label=key=>entries().find(item=>item.key===key)?.label||key;
    function option(value,label_){const node=text('option',label_);node.value=value;return node;}
    function setOptions(id,items,blank){
        const select=$(id),previous=select.value;
        select.replaceChildren(...(blank==null?[]:[option('',blank)]),...items.map(([value,name])=>option(value,name)));
        if([...select.options].some(o=>o.value===previous))select.value=previous;
    }
    function saveFile(blob,name){
        if(!blob)return;
        const link=document.createElement('a');
        link.href=URL.createObjectURL(blob);link.download=name;
        document.body.append(link);link.click();link.remove();
        setTimeout(()=>URL.revokeObjectURL(link.href),1000);
    }
    function print(){
        if(window.webkit?.messageHandlers?.printService)window.webkit.messageHandlers.printService.postMessage(null);
        else window.print();
    }
    async function save(change){
        const previous=workbench.prefs;
        workbench.prefs={...previous,...change};
        try{workbench.prefs=await api('/api/workbench/save',change);}
        catch(error){workbench.prefs=previous;throw error;}
        return workbench.prefs;
    }
    function reportError(id,error){$(id).textContent=error.message||String(error);}
    function bind(id,fn,status){$(id).onclick=()=>Promise.resolve().then(fn).catch(error=>reportError(status,error));}
    async function navigate(page){
        if(!names[page])return;
        active=page;
        for(const node of document.querySelectorAll('[data-workspace]'))node.hidden=node.dataset.workspace!==page;
        for(const node of document.querySelectorAll('#scadaNav button'))node.setAttribute('aria-current',node.dataset.page===page?'page':'false');
        $('workspaceTitle').textContent=names[page];
        if(page==='eh203'){
            const frame=$('e3Console');
            if(!frame.hasAttribute('src')){
                frame.onload=()=>{if(active==='eh203')frame.contentWindow.focus();};
                frame.src='/eh203';
            }else frame.contentWindow.focus();
        }
        if(page==='parameters')$('engineeringDetails').open=true;
        if(page==='reports')$('serviceHistory').open=true;
        if(page==='alarms'){ensureAlarmCondition();refreshAlarms();}
        if(page==='ai')$('aiSelection').textContent=selection().map(label).join(' · ')||'Choose the measurements to analyze in Device Explorer.';
        if(page==='buildings')showBuildings();
        if(page==='settings')loadAISettings();
        await refresh(true);
        if(page==='trend'){trendDesk.sync();trendDesk.refresh();}
    }
    async function useSeries(keys){
        await save({selection:[...new Set(keys)].slice(0,12)});
        await navigate('trend');
    }
    function mount(){
        const groups={
            connectionMount:['aside'],parameterMount:['#engineering'],reportMount:['#serviceHistory'],
            legacyProcessMount:['#mangoPanel','#processContent'],protocolMount:['#wavePanel']
        };
        for(const [target,selectors] of Object.entries(groups)){
            for(const selector of selectors){
                const element=document.querySelector(selector);
                if(element)$(target).append(selector==='#serviceHistory'?element.closest('section'):element);
            }
        }
        document.body.classList.add('scada-ready');
        for(const button of document.querySelectorAll('[data-page],[data-jump]'))
            button.onclick=()=>navigate(button.dataset.page||button.dataset.jump);
    }
    function showRecordings(){
        const recordings=workbench.recordings;
        const items=recordings.map(record=>[record.session,(record.label||record.identity||record.mode||'Earlier recording')+
            ' · '+date(record.first)+' · '+record.count+' samples']);
        for(const id of ['recordSession','trendSession','reportSession','aiSession'])setOptions(id,items,'Current session');
        setOptions('trendCompare',items,'No comparison');
        const record=recordings.find(r=>r.session===(val('recordSession')||workbench.session));
        if(record){
            $('replayTime').min=record.first;$('replayTime').max=Math.max(record.first+.1,record.last);
            $('replayTime').step=.2;
            if($('replayTime').dataset.session!==record.session){
                $('replayTime').dataset.session=record.session;$('replayTime').value=record.first;
            }
        }
        if(active==='recorder'){
            $('recordHistory').replaceChildren(...recordings.slice(0,18).map(r=>text('p',
                [r.label||r.identity||r.mode||'Recording',r.site,date(r.first),r.count+' samples',r.status].filter(Boolean).join(' · '))));
        }
    }
    function view(){
        const context=state;
        if(active==='process'&&!playback)plant.draw(context);
        const metrics=entries().filter(r=>r.value!=null);
        const cards=keys=>keys.map(key=>metrics.find(m=>m.key===key)).filter(Boolean)
                   .map(r=>plant.metric(r.label,fmt(r.value,r.unit),r.quality||'Calculated'));
        if(active==='overview'){
            $('overviewStatus').textContent=[context.identity||context.error||'Not connected',context.time&&date(context.time),
                context.mode==='demo'?'Simulated':context.status==='snapshot'?'Measurement snapshot':context.status==='stale'?'Snapshot out of date':null].filter(Boolean).join(' · ');
            $('overviewMetrics').replaceChildren(...cards(['hp_running_speed','rpm','hp_menovesi','supply','hp_paluuvesi','return','water_power','mango_cop','mango_grid_input_kw']));
            $('overviewCards').replaceChildren(...cards(prefs().cards||[]));
        }
        if(active==='refrigeration'){
            const keys=['calculated_superheat','subcool_estimate','pressure_delta','hp_discharge_temperature','hp_evi_superheat_actual',
                'hp_evi_superheat_target','hp_eev_main_opening','condenser_water_approach','evaporator_ambient_approach','water_power','mango_cop','brine_in','brine_out','superheat','subcool','high_pressure','low_pressure','compressor_frequency'];
            $('refrigerationMetrics').replaceChildren(...keys.map(k=>entries().find(r=>r.key===k)).filter(Boolean)
                .map(r=>plant.metric(r.label,fmt(r.value,r.unit),r.reason||r.quality||'Calculated')));
        }
        if(active==='electrical'){
            $('electricalMetrics').replaceChildren(...metrics.filter(m=>['A','V','W','kW','kWh','Hz'].includes(m.unit))
                .slice(0,30).map(r=>plant.metric(r.label,fmt(r.value,r.unit),r.quality||'Measured')));
        }
        if(active==='protocol')$('protocolStatus').textContent=[context.identity,context.transport,context.status].filter(Boolean).join(' · ');
    }
    async function refresh(forced=false){
        if(pendingRequest)return;
        pendingRequest=true;
        try{
            const needed=forced||['devices','recorder','trend','refrigeration','electrical','overview','reports','ai'].includes(active);
            if(needed){
                const full=['recorder','trend','reports','ai','refrigeration'].includes(active);
                const result=await api('/api/workbench',{recordings:full});
                if(!full)result.recordings=workbench.recordings;
                workbench=result;
                showRecordings();
                if(active==='devices')showEntities();
                if(active==='recorder')$('recordAutomatic').checked=prefs().automatic!==false;
                if(active==='trend'&&$('trendLive').checked&&Date.now()-lastTrend>5200&&!val('trendSession')&&!val('trendTo')){
                    lastTrend=Date.now();trendDesk.refresh();
                }
            }
            view();
        }catch(error){if(active==='devices')reportError('entityStatus',error);}
        finally{pendingRequest=false;}
    }
    function showEntities(){
        const source=entries();
        const metadata=[
            ['entityManufacturer',r=>r.manufacturer],['entityIntegration',r=>r.integration||r.source],
            ['entityDevice',r=>r.device||r.model],['entityType',r=>r.classification||r.unit||r.data_type||r.datatype]
        ];
        for(const [id,field] of metadata){
            const values=[...new Set(source.map(field).filter(Boolean))].sort();
            setOptions(id,values.map(v=>[v,v]),'All');
        }
        const filter=val('entitySearch').toLowerCase().trim();
        const favorite=new Set(prefs().favorites||[]);
        const chosen=new Set(selection());
        const list=source.filter(row=>(!filter||[row.key,row.label,row.entity_id,row.address].join(' ').toLowerCase().includes(filter))
            &&(!$('entityFavorites').checked||favorite.has(row.key))
            &&metadata.every(([id,field])=>!val(id)||field(row)===val(id)));
        const shown=list.slice(0,entityLimit);
        $('entityBody').replaceChildren(...shown.map(row=>{
            const tr=document.createElement('tr');
            const check=document.createElement('input');check.type='checkbox';check.checked=chosen.has(row.key);
            check.setAttribute('aria-label','Select '+row.label);
            check.onchange=async()=>{
                const updated=new Set(selection());if(check.checked)updated.add(row.key);else updated.delete(row.key);
                try{await save({selection:[...updated]});showEntities();}catch(e){reportError('entityStatus',e);}
            };
            const star=text('button',favorite.has(row.key)?'★':'☆');star.setAttribute('aria-label','Favorite '+row.label);
            star.onclick=async()=>{const f=new Set(prefs().favorites||[]);if(f.has(row.key))f.delete(row.key);else f.add(row.key);await save({favorites:[...f]});showEntities();};
            const signal=text('td',row.label);signal.append(text('small',row.entity_id||row.address||row.key));
            const measure=text('td',fmt(row.value,row.unit));if(row.raw!=null)measure.append(text('small','Raw '+row.raw));
            const timing=text('td',row.quality||'Calculated');timing.append(text('small',date(row.reported_at||(row.updated?Date.parse(row.updated)/1000:state.time))));
            const controls=document.createElement('td');controls.append(check,star);
            tr.append(controls,signal,text('td',[row.manufacturer,row.device,row.integration].filter(Boolean).join(' · ')||'—'),
                measure,text('td',row.data_type||row.datatype||row.classification||'—'),timing,text('td',fmt(row.period,'s')));
            return tr;
        }));
        $('entityStatus').textContent=shown.length+' / '+list.length+' measurements · '+chosen.size+' selected'+
            (prefs().cop_source?' · COP '+label(prefs().cop_source):'');
        $('moreEntities').hidden=shown.length>=list.length;
        $('selectVisible').onclick=()=>save({selection:[...new Set([...selection(),...shown.map(r=>r.key)])].slice(0,150)}).then(showEntities);
        setOptions('entityGroup',Object.keys(prefs().groups||{}).map(name=>[name,name]),'Choose a group');
    }
    async function openReplay(auto=false){
        const record=val('recordSession')||workbench.session;
        if(!record)throw Error('No recording to open');
        playback=await api('/api/replay',{session:record,time:Number(val('replayTime'))});
        if(!playback.time)throw Error('No recording in this time range');
        await navigate('process');
        plant.draw(playback,true);
        clearInterval(playbackTimer);
        if(auto){
            const input=$('replayTime');
            playbackTimer=setInterval(async()=>{
                try{
                    const next=Number(input.value)+5;
                    if(next>Number(input.max)){clearInterval(playbackTimer);return;}
                    input.value=next;
                    playback=await api('/api/replay',{session:record,time:next});
                    if(active==='process')plant.draw(playback,true);
                }catch{clearInterval(playbackTimer);}
            },1000);
        }
        $('returnLive').hidden=false;
    }
    function addAlarmCondition(){
        if($('alarmConditions').children.length>=4)return;
        const strip=text('div','','scada-toolbar');
        const key=document.createElement('select'),operator=document.createElement('select');
        const signals=[...new Set([...selection(),...entries().map(r=>r.key)])].slice(0,300);
        key.append(...signals.map(item=>option(item,label(item))));
        operator.append(...[['above','Above'],['below','Below'],['missing','Measurement missing'],['rate','Rise rate / min']].map(([a,b])=>option(a,b)));
        const limit=document.createElement('input'),hysteresis=document.createElement('input');
        for(const [input,name] of [[limit,'Limit'],[hysteresis,'Hysteresis']]){
            input.type='number'; input.step='any';input.value='0';input.setAttribute('aria-label',name);
        }
        const fields=[['Measurement',key],['Comparison',operator],['Limit',limit],['Hysteresis',hysteresis]];
        fields.forEach(([name,control])=>{const box=text('label',name);box.append(control);strip.append(box);});
        const remove=text('button','Remove condition');remove.onclick=()=>strip.remove();strip.append(remove);
        strip.collect=()=>({key:key.value,operator:operator.value,limit:Number(limit.value),hysteresis:Number(hysteresis.value)});
        $('alarmConditions').append(strip);
    }
    function ensureAlarmCondition(){if(!$('alarmConditions').childElementCount)addAlarmCondition();}
    async function refreshAlarms(){
        try{
            const result=await api('/api/alarms',{});
            $('alarmNotifications').checked=Boolean(prefs().alarm_notifications);
            $('alarmRules').replaceChildren(...result.rules.map(rule=>{
                const item=text('li',rule.label+' · '+rule.tests.map(t=>label(t.key)+' '+t.operator+' '+t.limit).join(' AND '));
                const button=text('button','Remove rule');button.onclick=()=>api('/api/alarms',{action:'remove',id:rule.id}).then(refreshAlarms);
                item.append(button);return item;
            }));
            $('alarmEvents').replaceChildren(...result.events.map(event=>{
                const item=text('div','','metric');
                item.append(text('strong',event.label),text('p',[date(event.opened),event.closed?'Ended '+date(event.closed):'Active',
                    event.acknowledged?'Acknowledged '+date(event.acknowledged):'Not acknowledged'].join(' · ')));
                if(!event.acknowledged){
                    const button=text('button','Acknowledge');
                    button.onclick=()=>api('/api/alarms',{action:'ack',id:event.id}).then(refreshAlarms);item.append(button);
                }
                return item;
            }));
            $('alarmStatus').textContent=result.events.length?result.events.length+' local events':
                'No local events recorded. The device alarm state is shown in Live Process.';
        }catch(error){reportError('alarmStatus',error);}
    }
    function showBuildings(){
        $('buildingRows').replaceChildren(...(prefs().buildings||[]).map(record=>{
            const block=text('div','','scada-toolbar');
            block.append(text('strong',record.name),text('span',record.url));
            const use=text('button','Open in connection settings');
            use.onclick=()=>{
                $('mode').value='mango';$('mangoTransport').value='mirror';$('mirrorURL').value=record.url;
                $('mode').onchange();$('mirrorURL').onchange();navigate('settings');
            };
            const remove=text('button','Remove');
            remove.onclick=()=>save({buildings:prefs().buildings.filter(entry=>entry!==record)}).then(showBuildings);
            block.append(use,remove);return block;
        }));
    }
    async function findings(){
        const chosen=val('trendSession')||workbench.session;
        if(!chosen)throw Error('No recording to analyze');
        const result=await api('/api/trend',{session:chosen,keys:['hp_water_pump_flow','hp_cond_sat_temperature']});
        $('findingsEvidence').replaceChildren(...(result.findings.length?result.findings.map(item=>{
            const section=text('section','');
            section.append(text('h4',item.title),text('p',date(item.first)+' · '+fmt(item.duration,'s')+' · '+item.severity+' · '+item.confidence),
                ...[item.causes,item.consequences,item.alternative,item.checks].map(note=>text('p',note)));
            const evidence=text('button','Open measurement view');evidence.onclick=()=>useSeries(item.evidence);section.append(evidence);
            return section;
        }):[text('p','No time-ordered deviation of flow and condensing temperature was found, or the evidence is not enough.')]));
    }
    async function buildReport(){
        const session=val('reportSession')||workbench.session;
        const record=workbench.recordings.find(r=>r.session===session);
        if(!record)throw Error('Choose a recorded measurement period');
        const requested=selection().length?selection().slice(0,10):['hp_menovesi','hp_paluuvesi','water_power','mango_cop','hp_water_pump_flow','hp_cond_sat_temperature'];
        const [result,frame,parameters]=await Promise.all([
            api('/api/trend',{session,keys:requested}),
            api('/api/replay',{session,time:record.last}),
            api('/api/parameters',{profile:'nibe'})
        ]);
        const paper=$('reportOutput'),sections=[];
        if(reportLogo){const img=document.createElement('img');img.src=reportLogo;img.alt='Company logo';sections.push(img);}
        sections.push(text('h2',val('reportCompany')||'Service report'),
            text('p',[record.site,record.label,record.identity||frame.identity,date(record.first)+' – '+date(record.last)].filter(Boolean).join(' · ')),
            text('p',result.count+' samples · '+(frame.mode==='demo'?'Simulated':'Recorded measurement period')));
        const process=document.createElementNS('http://www.w3.org/2000/svg','svg');
        process.setAttribute('viewBox','0 0 1240 650');plant.draw(frame,true,process);sections.push(process);
        sections.push(text('h3','Measurements and coverage'));
        const table=document.createElement('table');
        const head=document.createElement('tr');head.append(...['Measurement','Coverage','Mean','Min','Max'].map(x=>text('th',x)));table.append(head);
        for(const line of result.series){
            const info=line.statistics,tr=document.createElement('tr');
            tr.append(...[line.label,info.count+' / '+result.count,fmt(info.average,line.unit),fmt(info.minimum,line.unit),fmt(info.maximum,line.unit)].map(x=>text('td',x)));
            table.append(tr);
        }
        sections.push(table);
        if(typeof echarts!=='undefined'&&result.series.length){
            const chart=text('div','');chart.style.minHeight='370px';sections.push(chart);
            paper.replaceChildren(...sections);
            const graph=echarts.init(chart,null,{renderer:'svg'});
            const lines=result.series.filter(line=>line.statistics.count);
            graph.setOption({animation:false,legend:{type:'scroll'},xAxis:{type:'time'},yAxis:lines.map((l,i)=>({name:l.unit,scale:true,offset:i*32})),
                series:lines.map((line,i)=>({name:line.label,type:'line',symbol:'none',yAxisIndex:i,connectNulls:false,data:line.points.map(p=>[p[0]*1000,p[1]])}))});
        }else paper.replaceChildren(...sections);
        paper.append(text('h3','Findings and checks'),...(result.findings.length?result.findings.flatMap(x=>[text('strong',x.title),
            text('p',[x.causes,x.consequences,x.alternative,x.checks].join(' '))]):[text('p','No confirmed deviation in the selected data.')]));
        const sessionChanges=parameters.changes.filter(x=>x.created>=record.first&&x.created<=record.last&&x.session===record.session);
        paper.append(text('h3','Parameter changes'),...sessionChanges.map(x=>text('p',x.parameter+' · '+x.original+' → '+x.target+' · '+x.status)));
        if(latestAI)paper.append(text('h3','AI analysis'),text('p',latestAI));
        paper.append(text('h3','Technician comments'),text('p',val('reportComment')));
    }
    async function loadAISettings(){
        try{
            const result=await api('/api/ai/settings',{});
            $('aiProvider').value=result.provider||'ollama';$('aiModel').value=result.model||'';
            $('aiEndpoint').value=result.endpoint||'';
        }catch(error){reportError('aiSettingsStatus',error);}
    }
    mount();
    for(const id of ['entitySearch','entityManufacturer','entityIntegration','entityDevice','entityType','entityFavorites'])
        $(id).oninput=()=>{entityLimit=120;showEntities();};
    $('moreEntities').onclick=()=>{entityLimit+=120;showEntities();};
    $('focusMode').onclick=()=>{
        const focus=document.body.classList.toggle('focus-scada');$('focusMode').setAttribute('aria-pressed',String(focus));
    };
    $('fullScreen').onclick=()=>{
        if(window.webkit?.messageHandlers?.fullScreen)window.webkit.messageHandlers.fullScreen.postMessage(null);
        else if(document.fullscreenElement)document.exitFullscreen?.();else document.documentElement.requestFullscreen?.();
    };
    $('detachTrend').onclick=()=>{
        if(window.webkit?.messageHandlers?.detachTrend)window.webkit.messageHandlers.detachTrend.postMessage(null);
        else window.open('/#trend','noopener');
    };
    $('plantType').onchange=()=>plant.draw(playback||state,Boolean(playback));
    $('returnLive').onclick=()=>{playback=null;clearInterval(playbackTimer);$('returnLive').hidden=true;plant.draw(state);};
    $('recordSession').onchange=showRecordings;
    for(const button of document.querySelectorAll('[data-record]'))button.onclick=async()=>{
        try{const response=await api('/api/recording',{action:button.dataset.record,label:val('recordLabel'),site:val('recordSite')});
            $('recordStatus').textContent=response.status;refresh(true);}
        catch(error){reportError('recordStatus',error);}
    };
    $('recordAutomatic').onchange=()=>save({automatic:$('recordAutomatic').checked});
    bind('replayOpen',()=>openReplay(),'recordStatus');bind('replayPlay',()=>openReplay(true),'recordStatus');
    bind('clearSelected',()=>save({selection:[]}).then(showEntities),'entityStatus');
    bind('useCards',()=>save({cards:selection()}).then(()=>navigate('overview')),'entityStatus');
    bind('useCop',async()=>{
        const candidates=workbench.entities.filter(r=>selection().includes(r.key)&&['W','kW'].includes(r.unit));
        if(candidates.length!==1)throw Error('Choose one HA entity with the unit W or kW.');
        if(!confirm('Confirm that the chosen meter covers the whole heat pump electrical input.'))return;
        await save({cop_source:candidates[0].key});showEntities();
    },'entityStatus');
    bind('clearCop',()=>save({cop_source:''}).then(showEntities),'entityStatus');
    bind('saveEntityGroup',()=>{
        const name=val('entityGroupName').trim();
        if(!name||!selection().length)throw Error('Name the group and choose measurements');
        return save({groups:{...prefs().groups,[name]:selection()}}).then(showEntities);
    },'entityStatus');
    bind('loadEntityGroup',()=>save({selection:prefs().groups?.[val('entityGroup')]||[]}).then(showEntities),'entityStatus');
    $('alarmNotifications').onchange=async()=>{
        const enabled=$('alarmNotifications').checked;
        if(enabled)window.webkit?.messageHandlers?.notifyAlarm?.postMessage({request:true});
        notified=null;
        await save({alarm_notifications:enabled});
    };
    async function checkNotifications(){
        if(!prefs().alarm_notifications||!window.webkit?.messageHandlers?.notifyAlarm)return;
        try{
            const data=await api('/api/alarms',{});
            const previous=notified;
            notified=new Set(data.events.map(e=>e.id));
            if(previous)for(const event of data.events.filter(e=>!previous.has(e.id)&&!e.closed&&!e.acknowledged)){
                window.webkit.messageHandlers.notifyAlarm.postMessage({id:String(event.id),title:event.label});
            }
        }catch(error){if(active==='alarms')reportError('alarmStatus',error);}
    }
    $('addAlarmCondition').onclick=addAlarmCondition;
    bind('saveAlarmRule',()=>api('/api/alarms',{action:'save',label:val('alarmName'),delay:Number(val('alarmDelay')),
        tests:[...$('alarmConditions').children].map(el=>el.collect())}).then(refreshAlarms),'alarmStatus');
    bind('inspectFindings',findings,'findingsEvidence');
    bind('calculatePressure',async()=>{
        const result=await api('/api/pressure',{reference:val('pressureReference'),ambient:val('pressureAmbient')?Number(val('pressureAmbient')):null});
        $('pressureResult').textContent=result.value==null?result.reason:'Pressure ratio '+fmt(result.value);
    },'pressureResult');
    bind('calculatePH',async()=>{
        const result=await api('/api/thermodynamics',{fluid:val('phFluid'),confirmed:$('phConfirmed').checked,
            suction_pressure:num('phSuctionP'),suction_temperature:num('phSuctionT'),
            discharge_pressure:num('phDischargeP'),discharge_temperature:num('phDischargeT'),
            liquid_pressure:num('phLiquidP'),liquid_temperature:num('phLiquidT')});
        $('phStatus').textContent=result.fluid+' · Calculated · superheat '+fmt(result.superheat_k,'K')+
            ' · subcooling '+fmt(result.subcooling_k,'K');
        const host=$('phGraph');
        const graph=echarts.getInstanceByDom(host)||echarts.init(host,null,{renderer:'svg'});
        graph.setOption({tooltip:{trigger:'item',renderMode:'richText'},xAxis:{type:'value',name:'h (kJ/kg)',scale:true},
            yAxis:{type:'log',name:'p (bar(a))'},series:[{type:'scatter',symbolSize:16,
                data:result.points.map(p=>({name:p.name,value:[p.enthalpy,p.pressure]})),
                label:{show:true,position:'top',formatter:'{b}'}}]});
    },'phStatus');
    bind('saveBuilding',async()=>{
        const name=val('buildingName').trim(),url=new URL(val('buildingUrl'));
        if(!name||!['https:','http:'].includes(url.protocol)||url.pathname!=='/snapshot'||url.username||url.password||url.search||url.hash)
            throw Error('Enter the site name and an accepted HTTP(S) /snapshot address');
        await save({buildings:[...(prefs().buildings||[]).filter(site=>site.name!==name),{name,url:url.href}]});showBuildings();
    },'buildingStatus');
    $('reportLogo').onchange=()=>{
        const logo=$('reportLogo').files[0];
        if(logo&&logo.size<2_000_000&&['image/png','image/jpeg','image/webp'].includes(logo.type)){
            const reader=new FileReader();reader.onload=()=>{reportLogo=reader.result;};reader.readAsDataURL(logo);
        }
    };
    bind('buildReport',buildReport,'reportOutput');$('printReport').onclick=print;
    bind('saveAI',async()=>{
        await api('/api/ai/settings',{provider:val('aiProvider'),model:val('aiModel'),endpoint:val('aiEndpoint'),secret:val('aiKey')});
        $('aiKey').value='';$('aiSettingsStatus').textContent='Saved locally';
    },'aiSettingsStatus');
    for(const button of document.querySelectorAll('[data-ai]'))button.onclick=async()=>{
        try{
            $('aiStatus').textContent='Analyzing…';
            const result=await api('/api/ai/analyze',{action:button.dataset.ai,session:val('aiSession')||workbench.session,
                keys:selection().slice(0,12),compare:val('trendCompare'),question:val('aiQuestion'),
                authorized:$('allowAI').checked});
            latestAI=result.answer;$('aiOutput').textContent=result.answer;$('aiStatus').textContent=result.provider+' · '+result.model;
        }catch(error){reportError('aiStatus',error);}
    };
    bind('aiHistory',async()=>{
        const result=await api('/api/ai/history',{});
        $('aiPast').replaceChildren(...result.answers.map(entry=>{
            const block=document.createElement('details');block.append(text('summary',date(entry.time)+' · '+entry.provider),text('p',entry.answer));return block;
        }));
    },'aiStatus');
    $('protocolTable').replaceChildren(...[
        ['Mango HA WebSocket','Read Verified · user\'s physical measurement link'],['Mango HTTP Mirror','Hardware Verified · physical HAOS HTTP'],
        ['NIBE EMMY 47007','Write Verified · earlier F1355-28 / 9445R7 field evidence'],['Thermia writes','Simulated · physical TCP read-only'],
        ['Tuya 3.5 / NIBE S / EH-800','Research · bench hardware verification open']
    ].map(fields=>{const tr=document.createElement('tr');tr.append(...fields.map(x=>text('td',x)));return tr;}));
    setInterval(()=>refresh(),2600);setInterval(()=>{if(active==='alarms')refreshAlarms();checkNotifications();},5500);
    queueMicrotask(()=>navigate(names[location.hash.slice(1)]?location.hash.slice(1):'eh203'));
    return {option,selection,prefs,label,save,saveFile,print,useSeries};
})();
