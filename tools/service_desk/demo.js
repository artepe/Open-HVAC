/* Synthetic readings and an in-memory implementation of the three panel commands. */
(() => {
  const started=Date.now();
  function point(name,before,value,unit=null,control=null,flags={}) {
    const p={key:name,name,before,value,unit,control,beforeAlert:false,...flags};
    if(unit==="°C" && value!=null && !control) {
      p.samples=Array.from({length:60},(_,i)=>({
        t:started-(60-i)*5000, v:Math.round((before+(value-before)*i/60+Math.sin(i/3)*0.18+Math.sin(i/7)*0.35)*10)/10,
      }));
    }
    return p;
  }
  function device(profile,model,points) {
    return {id:profile,profile,model,title:model,points,history:[],state:"online",
            access:points.some(p=>p.control)?"enabled":"monitor",age:0};
  }
  const temp={control:"number",minimum:5,maximum:50,step:0.1};
  const fan={control:"select",choices:{"1":"1 - Extended absence","2":"2 - Away","3":"3 - Home","4":"4 - Boost","5":"5 - Maximum"}};
  const devices=[
    device("A203","Ouman A203 2.0.2 · Modbus TCP",[
      point("L1 supply water temperature",38.4,40.2,"°C"),point("L1 room temperature setpoint",20.5,21,"°C",temp),
      point("Outdoor temperature",-6.8,-7.2,"°C"),point("L2 room temperature setpoint",19,19,"°C",temp),
      point("L2 supply water temperature",34.5,35.1,"°C"),point("Domestic hot water supply",54.5,54.5,"°C"),
      point("L1 return water temperature",33.1,34.8,"°C"),point("Domestic hot water recirculation",52,52.1,"°C"),
    ]),
    device("airfi60","Airfi Model 60 · Modbus TCP",[
      point("Supply air T5",17.1,17.4,"°C"),point("Reported fan level",3,3,null,fan),
      point("Extract air T3",21.2,21.2,"°C"),point("Relative humidity",38,37,"%"),
      point("Freezing risk alarm",false,false),point("Unit fault",false,false),
    ]),
    device("f1345","NIBE F1345 · Service Pro (macOS)",[
      point("Supply BT25",38.5,39.7,"°C"),point("Return BT71",33,33.2,"°C"),
      point("Brine in BT10",2.5,null,"°C"),point("EP14 Charge pump speed",66,71,"%"),
      point("Degree minutes",-86,-67,"DM"),point("Alarm code",0,0),
    ]),
    device("ouflex_a","Ouman Ouflex A · Modbus TCP",[
      point("Supply temperature",42.1,42.4,"°C"),point("Filter switch",false,true,null,null,{alert:true,pending:true}),
      point("Return temperature",32.7,33.2,"°C"),point("Supply fan",true,true),
    ]),
  ];
  let preview;
  const panel=document.querySelector("open-hvac-desk");
  panel.hass={async callWS(msg) {
    if(msg.type==="open_hvac/desk") return structuredClone(devices);
    const d=devices.find(d=>d.id===msg.device);
    if(msg.type==="open_hvac/prepare") {
      const p=d.points.find(p=>p.key===msg.key);
      if(!p?.control||p.value!==msg.expected) throw Error();
      preview={...msg,token:String(performance.now()),until:Date.now()+45000};
      return {seconds:45,token:preview.token};
    }
    if(msg.type!=="open_hvac/confirm"||!preview||preview.device!==d.id||msg.token!==preview.token||Date.now()>=preview.until)
      throw {code:"expired"};
    const p=d.points.find(p=>p.key===preview.key);
    d.history.push({at:Date.now()/1000,key:p.key,before:p.value,requested:preview.target,confirmed:true,followup:"matched"});
    d.history=d.history.slice(-50);
    p.value=preview.target;
    preview=null;
    return {confirmed:true};
  }};
})();
