// 保留各页的原始输入，空值和半截小数不能退回上一次有效数字。
const el=id=>document.getElementById(id);
const buttonList=Array.from(document.querySelectorAll("nav button"));
const decimal=n=>Number(n).toFixed(6).replace(/\.?0+$/,"");
const fmt=(n,digits=5)=>String(Number(n.toPrecision(digits)));
const hz=n=>n>=1e9?fmt(n/1e9)+" GHz":n>=1e6?fmt(n/1e6)+" MHz":fmt(n/1e3)+" kHz";
const ohm=n=>n<1?fmt(n*1e3)+" mΩ":fmt(n)+" Ω";
const gamma=n=>Math.abs(n)<1 && Math.abs(Number(fmt(n)))===1?(n<0?"≈ −1":"≈ +1"):fmt(n);
const percent=n=>n<1 && Number(fmt(n*100))===100?"≈ 100%":fmt(n*100)+"%";
function node(tag,content,cls){
    const result=document.createElement(tag);
    if(content!==undefined)result.textContent=content;
    if(cls)result.className=cls;
    return result;
}
function unpack(data){
    const values={};
    for(const [key,value] of Object.entries(data.line))values[key]=value;
    for(const [key,value] of Object.entries(data.supply)){
        if(typeof value==="object"&&!Array.isArray(value)){
            for(const [kind,n] of Object.entries(value))values[key+"_"+kind]=n;
        }else values[key]=value;
    }
    return values;
}
const flat=unpack(schema);
const defaults=unpack(initial);
const lineFields=Object.keys(schema.line);
const powerFields=Object.keys(flat).filter(k=>!lineFields.includes(k));
const linePreset=(rs,rl)=>({z0_ohm:50,step_v:1,source_ohm:rs,load_ohm:rl,delay_ns:1});
function powerPreset(c,r,l){
    return {feed_mohm:30,feed_nh:5,first_cap_nf:100,first_esr_mohm:10,first_esl_nh:.8,
            second_cap_nf:c,second_esr_mohm:r,second_esl_nh:l};
}
const views={
    line:{
        label:"01　传输线 · 阶跃响应",question:"为什么电压会来回跳变？",
        fields:lineFields,choices:[
            ["两端失配",linePreset(25,150)],["源端匹配",linePreset(50,150)],
            ["负载匹配",linePreset(25,50)],["零源阻开路",linePreset(0,"open")]],
        hint:"单程延时指信号从源端走到负载所需的时间。勾选开路表示断开，填 0 Ω 表示理想短路。与射频页共用负载和特性阻抗。",
        plot:"端口电压 · V",legend:["负载端","源端"],axis:"时间 · ns"
    },
    rf:{
        label:"02　射频 · 纯电阻负载",question:"同样是全反射，波峰在哪里？",
        fields:["z0_ohm","load_ohm"],choices:[
            ["匹配 50 Ω",{z0_ohm:50,load_ohm:50}],["失配 75 Ω",{z0_ohm:50,load_ohm:75}],
            ["末端开路",{z0_ohm:50,load_ohm:"open"}],["末端短路",{z0_ohm:50,load_ohm:0}]],
        hint:"入射波幅度取 1。横轴从负载向信号源延伸，λ 代表一个波长。开路和短路均全反射。这里修改的参数也会用于传输线页。",
        plot:"驻波电压幅度 · 相对入射波",legend:["合成幅度"],axis:"距负载 · λ"
    },
    pdn:{
        label:"03　电源去耦 · 交流小信号",question:"再并一只电容，阻抗一定更低吗？",
        fields:powerFields,choices:[
            ["低阻双支路",powerPreset(1,10,.5)],["加大电阻",powerPreset(1,250,.5)],
            ["相同电容",powerPreset(100,10,.8)],["强阻尼",powerPreset(1,10000,.5)]],
        hint:"两条曲线均包含供电支路。每只电容都带有串联电阻和电感。频率和阻抗均按对数刻度显示。找峰范围限两只电容自谐振之间。",
        plot:"阻抗幅值 · Ω",legend:["再并电容 B","仅电容 A"],axis:"频率 · Hz"
    }
};
let active="line",openLoad=false;
const rawInput={};
function assign(values){
    for(const [key,v] of Object.entries(values)){
        if(key==="load_ohm"){
            openLoad=v==="open";
            if(openLoad){rawInput[key]??="";continue}
        }
        rawInput[key]=decimal(v);
    }
}
function fields(keys,values){
    return Object.fromEntries(keys.map(k=>[k,values[k]]));
}
function pack(values){
    const result={case:initial.case,line:fields(lineFields,values),supply:{}};
    for(const [key,spec] of Object.entries(schema.supply)){
        if(Array.isArray(spec))result.supply[key]=values[key];
        else result.supply[key]=Object.fromEntries(Object.keys(spec).map(k=>[k,values[key+"_"+k]]));
    }
    return result;
}
function readAll(){
    const values={},errors={};
    for(const [key,[low,high,name,unit]] of Object.entries(flat)){
        if(key==="load_ohm"&&openLoad){values[key]="open";continue}
        const raw=rawInput[key].trim(),n=Number(raw);
        // 先审文本，再转数字，避免空字符串变成 0 或在上界把极小的超限量舍去。
        if(!/^(?:\d+|\d*\.\d{1,6})$/.test(raw)||!(n>=low&&n<=high)){
            const who=key.startsWith("first_")?"电容 A · ":key.startsWith("second_")?"电容 B · ":"";
            errors[key]=who+name+"需为 "+low+" 至 "+high+" "+unit+" 的数字，最多六位小数。";
        }else values[key]=n;
    }
    return {values,errors};
}
function setup(){
    const v=views[active];
    buttonList.forEach(b=>b.setAttribute("aria-pressed",b.dataset.view===active));
    for(const [id,s] of [["type",v.label],["question",v.question],["hint",v.hint],["plotName",v.plot]])el(id).textContent=s;
    el("legend").replaceChildren(...v.legend.map(s=>node("span",s)));
    el("choices").replaceChildren(...v.choices.map(([s,preset])=>{
        const btn=node("button",s);
        btn.onclick=()=>{assign(preset);setup()};
        return btn;
    }));
    const container=el("inputs");
    container.replaceChildren();
    const groups={feed_mohm:"供电支路",first_cap_nf:"电容 A",second_cap_nf:"电容 B"};
    for(const k of v.fields){
        if(groups[k])container.append(node("h3",groups[k],"group"));
        const [low,high,name,unit]=flat[k];
        const label=node("label",name,"field"),box=node("span"),inp=node("input");
        const who=k.startsWith("first_")?"电容 A ":k.startsWith("second_")?"电容 B ":"";
        inp.id=k;inp.inputMode="decimal";inp.autocomplete="off";
        inp.setAttribute("aria-label",who+name+"（"+unit+"）");
        inp.title=low+" – "+high+" "+unit+"，最多六位小数";
        inp.value=rawInput[k];
        inp.oninput=()=>{rawInput[k]=inp.value;update()};
        box.append(inp,node("i",unit));label.append(box);container.append(label);
        if(k==="load_ohm"){
            const option=node("label","","manual"),toggle=node("input");
            toggle.type="checkbox";toggle.id="open";toggle.checked=openLoad;
            toggle.onchange=()=>{openLoad=toggle.checked;update()};
            option.append(toggle,"负载开路");container.append(option);
        }
    }
    update();
}

function lineView(c){
    const m=waves(c),g=m.port.gamma,s=m.source_gamma;
    let title,explanation;
    if(!m.converges){
        title=g===1?"负载电压反复跳变":"负载电压为零，线路没有稳态";
        explanation=g===1?"开路时反射与入射同相。返回波在零源阻处反相，再次抵达负载时抵消前一次增量。"
            :"短路使负载电压保持零伏。源端也完全反射，行波每轮都会叠加，不能用直流分压求整条线的稳态。";
    }else if(g===0){
        title="负载吸收入射波";
        explanation="负载电阻与特性阻抗相等，第一次到达后就没有返波。即使源端失配，也没有波返回源端。";
    }else if(s===0){
        title="返波在源端被吸收";
        explanation="源电阻与特性阻抗相等。负载仍会反射，但返波到达源端后不再向负载传播。";
    }else{
        title=m.round_trip<0?"电压增量交替变号":"同方向的行波增量逐轮衰减";
        explanation="负载反射系数为 "+gamma(g)+"，源端为 "+gamma(s)+"。两者相乘，每次往返后，入射增量变成上一轮的 "+gamma(m.round_trip)+" 倍。"+
            (g===-1?"短路负载电压始终为零，观察源端曲线。":"");
    }
    return {metrics:[["首发电压",fmt(m.launch_v)+" V"],["负载反射系数 Γ",gamma(g)],
                     ["线路稳态电压",m.converges?fmt(m.limit_v)+" V":"不收敛"]],
        rows:m.arrivals.map(e=>[e.ns,e.far_v,e.near_v]),cursor:1,
        title,explanation,
        task:"试一试　选择「两端失配」，再选「源端匹配」。比较第 1 和第 3 个单程延时处的负载电压。图中只画前六次负载到达。",
        read:([x,y,z])=>[fmt(x,8)+" ns","负载端 "+fmt(y,7)+" V","源端 "+fmt(z,7)+" V"]};
}
function rfView(c){
    const p=waves({...linePreset(50,50),...c}).port,g=p.gamma;
    const title=g===0?"反射为零，幅度处处相等":g>0?"负载处是波峰":"负载处是波谷";
    const incident=g===0?"负载与线路匹配，回波损耗趋于无穷大。":g>0?
        "反射电压与入射电压在负载处同相，到四分之一波长处变为相消。":
        "反射电压与入射电压在负载处反相，到四分之一波长处变为相加。";
    return {metrics:[["电压驻波比",p.vswr_infinite?"∞":p.vswr>1&&fmt(p.vswr)==="1"?"≈ 1":fmt(p.vswr)],
            ["返回功率占比",percent(p.reflected)],["回波损耗",p.return_loss_infinite?"∞ dB":fmt(p.return_loss_db)+" dB"]],
        rows:standing(g),cursor:0,title,
        explanation:"电压反射系数 Γ = "+gamma(g)+"。"+incident+"负载吸收入射功率的 "+percent(p.delivered)+"。",
        task:"试一试　依次选「末端开路」和「末端短路」，比较 0 和 0.25 λ 处的幅度。两者的驻波比有什么不同？",
        read:([x,y])=>[fmt(x)+" λ","电压幅度比 "+fmt(y,7)]};
}
function powerView(c){
    const m=profile(c),p=m.peak;
    const rows=m.samples.map(([f,a,b])=>[f,b,a]);
    const cursor=p?rows.findIndex(v=>v[0]===p.hz):rows.findIndex(v=>v[0]>=1e7);
    const title=!p?"没有检出区间内的局部峰":p.ratio>1?"在这个峰值频点，并联后阻抗反而升高":
        "有局部峰，同频阻抗未超过只接 A 的情况";
    const explanation=p?"在 "+hz(p.hz)+"，只接 A 时为 "+ohm(p.single_ohm)+"，加上 B 后为 "+ohm(p.both_ohm)+
        "，是原来的 "+fmt(p.ratio)+" 倍。两支路一感一容时，电流可能部分抵消，形成反谐振峰。":
        (m.first_hz===m.second_hz?"两只电容自谐振频率相同，中间没有可搜索区间。":
            "仅在 10 kHz 至 1 GHz 内查找两只电容自谐振之间的峰。有限采样可能漏掉窄峰。")+
        "其他频率仍可能出现高阻抗。";
    return {metrics:[["区间峰值阻抗",p?ohm(p.both_ohm):"未检出"],["A 自谐振",hz(m.first_hz)],["B 自谐振",hz(m.second_hz)]],
        rows,cursor,title,explanation,
        task:"试一试　在「低阻双支路」与「加大电阻」之间切换，比较两者的峰值及同频阻抗，再看「相同电容」。",
        read:([x,y,z])=>[hz(x),"A 与 B "+ohm(y),"仅 A "+ohm(z),"比值 "+fmt(y/z)+" 倍"]};
}
let plot=null;
function clearResult(){
    plot=null;
    el("result").hidden=true;
    for(const id of ["chart","metrics","readout","take","answer","try"])el(id).replaceChildren();
}
function update(){
    el("loadStatus").hidden=true;
    clearResult();
    const v=views[active],{values,errors}=readAll();
    const invalid=v.fields.find(k=>errors[k]),anyError=Object.keys(errors).length>0;
    if(el("load_ohm")){
        el("load_ohm").disabled=openLoad;
        el("load_ohm").value=openLoad?"开路":rawInput.load_ohm;
    }
    for(const k of v.fields){
        const inp=el(k);
        inp.setAttribute("aria-invalid",!!errors[k]);
        if(errors[k])inp.setAttribute("aria-describedby","message");
        else inp.removeAttribute("aria-describedby");
    }
    el("save").disabled=anyError;el("print").disabled=!!invalid;
    el("invalid").hidden=el("message").hidden=!invalid;
    el("message").textContent=invalid?errors[invalid]:"";
    el("saveHint").hidden=!anyError||!!invalid;
    el("saveHint").textContent="保存全部参数前，请先修正"+(lineFields.some(k=>errors[k])?"传输线":"电源去耦")+"页的输入。";
    Array.from(el("choices").children).forEach((b,i)=>{
        const preset=v.choices[i][1];
        b.setAttribute("aria-pressed",v.fields.every(k=>values[k]===preset[k]));
    });
    if(invalid)return;
    const data=pack(values);
    plot=active==="line"?lineView(data.line):active==="rf"?rfView(fields(v.fields,values)):powerView(data.supply);
    el("metrics").replaceChildren(...plot.metrics.map(([label,value])=>{
        const box=node("div","","metric");box.append(node("label",label),node("strong",value));return box;
    }));
    for(const [id,value] of [["take",plot.title],["answer",plot.explanation],["try",plot.task]])el(id).textContent=value;
    el("result").hidden=false;
    draw();
}

const chart=el("chart"),probe=el("probe");
function svg(tag,attrs,text){
    const s=document.createElementNS("http://www.w3.org/2000/svg",tag);
    for(const [key,v] of Object.entries(attrs))s.setAttribute(key,v);
    if(text!==undefined)s.textContent=text;
    return s;
}
function draw(){
    if(!plot||!chart.clientWidth)return;
    chart.replaceChildren();
    const v=views[active],w=chart.clientWidth,h=chart.clientHeight;
    chart.setAttribute("viewBox",[0,0,w,h].join(" "));
    chart.setAttribute("aria-label",v.plot+"。横轴为"+v.axis+"。可用下方滑块读数。");
    const {rows}=plot,log=active==="pdn";
    const left=w<340?49:66,right=w-(w<340?20:32),top=16,bottom=h-51;
    const last=rows.at(-1)[0],ys=rows.flatMap(row=>row.slice(1));
    const min=log?Math.floor(Math.log10(Math.min(...ys))):0;
    const max=log?Math.ceil(Math.log10(Math.max(...ys))):active==="rf"?2:Math.max(...ys);
    const xScale=x=>log?(Math.log10(x)-4)/5:x/last;
    const px=x=>left+(right-left)*xScale(x);
    const py=y=>bottom-(bottom-top)*((log?Math.log10(y):y)-min)/(max-min);
    Object.assign(plot,{px,py,xScale,left,right,top,bottom});
    const label=(x,y,s,align="middle")=>chart.append(svg("text",{x,y,"text-anchor":align,fill:"#466176","font-size":w<340?11:12},s));
    const line=(x1,y1,x2,y2)=>chart.append(svg("line",{x1,y1,x2,y2,stroke:"#dce6ec"}));
    const yTicks=log?Math.ceil((max-min)/5):1;
    for(let i=0;i<=(log?max-min:4);i+=yTicks){
        const n=log?10**(min+i):i*max/4,y=py(n);
        line(left,y,right,y);label(left-7,y+4,log?fmt(n,3):fmt(n,w<340?3:4),"end");
    }
    const parts=log?5:active==="line"?(w<540?3:6):(w<340?2:4);
    for(let i=0;i<=parts;i++){
        const x=left+(right-left)*i/parts,n=last*i/parts;
        line(x,bottom,x,top);
        const tick=log?["10k","100k","1M","10M","100M","1G"][i]:fmt(n,w<400?3:5);
        label(x,bottom+20,tick);
    }
    label((left+right)/2,h-6,v.axis);
    const colors=["#00765f","#2663af"];
    const count=rows[0].length-1;
    for(let j=1;j<=count;j++){
        const d=rows.map(([x,...ys],i)=>{
            const X=px(x).toFixed(3),Y=py(ys[j-1]).toFixed(3);
            if(!i)return "M"+X+" "+Y;
            return active==="line"?"H"+X+"V"+Y:"L"+X+" "+Y;
        }).join("");
        chart.append(svg("path",{d,fill:"none",stroke:colors[j-1],"stroke-width":j===1?2.8:2.2,
            "stroke-linejoin":"round","stroke-dasharray":j===2?"7 4":"none"}));
    }
    plot.marker=svg("g",{});
    chart.append(plot.marker);
    probe.max=1e7;
    probe.style.marginLeft=left-8+"px";probe.style.width=right-left+16+"px";
    choose(plot.cursor);
}
function choose(index){
    if(!plot||!plot.marker)return;
    const {rows,px,py,xScale,marker,top,bottom}=plot;
    plot.cursor=Math.min(Math.max(index,0),rows.length-1);
    const row=rows[plot.cursor],x=px(row[0]);
    marker.replaceChildren(svg("line",{x1:x,y1:top,x2:x,y2:bottom,stroke:"#aa5b1f","stroke-width":1.5}));
    for(let i=row.length-1;i>0;i--)marker.append(svg("circle",{cx:x,cy:py(row[i]),r:i===2?5.8:4,stroke:"#fff",
        "stroke-width":1.5,fill:i===2?"#2663af":"#00765f"}));
    const labels=plot.read(row);
    el("readout").replaceChildren(...labels.map((s,i)=>node(i===1?"strong":"span",s)));
    probe.value=Math.round(xScale(row[0])*1e7);
    probe.setAttribute("aria-valuetext",labels.join("，"));
}
// 对数扫频在峰值附近额外采样，滑块按横轴定位，方向键则逐个访问每个采样点。
function nearest(fraction){
    if(!plot)return;
    let best=Infinity,index=0;
    plot.rows.forEach(([x],i)=>{
        const delta=Math.abs(plot.xScale(x)-fraction);
        if(delta<best){best=delta;index=i}
    });
    choose(index);
}
function locate(e){
    if(plot)nearest((e.clientX-chart.getBoundingClientRect().left-plot.left)/(plot.right-plot.left));
}
chart.onpointerdown=e=>{if(e.button===0){e.preventDefault();chart.setPointerCapture(e.pointerId);locate(e)}};
chart.onpointermove=e=>{if(chart.hasPointerCapture(e.pointerId))locate(e)};
probe.oninput=()=>nearest(Number(probe.value)/1e7);
probe.onkeydown=e=>{
    if(!plot)return;
    const by={ArrowLeft:-1,ArrowRight:1,ArrowUp:1,ArrowDown:-1};
    if(Object.hasOwn(by,e.key)){e.preventDefault();choose(plot.cursor+by[e.key])}
};
// 只接受本练习固定的对象结构。逐字段保留原始数字和键名，拒绝重复键与被浮点舍入隐藏的超限值。
function decodeParameters(text){
    let i=0;
    const error=()=>{throw Error("需要本练习保存的完整 JSON，字段不可重复。")};
    const eat=c=>{
        while(/[ \t\r\n]/.test(text.charAt(i)))i++;
        if(text.charAt(i)!==c)return false;
        i++;return true;
    };
    const quoted=()=>{
        if(!eat('"'))error();
        const from=i-1;
        while(i<text.length){
            const c=text[i++];
            if(c==='"')return JSON.parse(text.slice(from,i));
            if(c==="\\")i++;
        }
        error();
    };
    function numeric(spec){
        // 接受 Python 对 0.000001 的 1e-06 写法，按十进制位置计算精度。
        const m=/^(0|[1-9]\d*)(?:\.(\d+))?(?:[eE]([+-]?\d+))?/.exec(text.slice(i));
        if(!m)error();
        const [source,integer,fraction="",exponent="0"]=m;
        const digits=integer+fraction;
        const zeros=digits.length-digits.replace(/0+$/,"").length;
        const value=Number(source),precision=fraction.length-Number(exponent)-zeros;
        if((zeros!==digits.length&&precision>6)||!(value>=spec[0]&&value<=spec[1]))
            throw Error(spec[2]+"超出允许范围，或精度超过六位小数。");
        i+=source.length;return value;
    }
    function group(shape){
        if(!eat("{"))error();
        const values={};
        do{
            const key=quoted();
            if(!Object.hasOwn(shape,key)||Object.hasOwn(values,key)||!eat(":"))error();
            while(/[ \t\r\n]/.test(text.charAt(i)))i++;
            if(key==="case"){
                if(quoted()!==initial.case)error();
                values.case=initial.case;
            }else if(!Array.isArray(shape[key]))values[key]=group(shape[key]);
            else if(key==="load_ohm"&&text[i]==='"'){
                if(quoted()!=="open")error();
                values[key]="open";
            }else values[key]=numeric(shape[key]);
        }while(eat(","));
        if(!eat("}")||Object.keys(values).length!==Object.keys(shape).length)error();
        return values;
    }
    const parsed=group({case:initial.case,...schema});
    if(text.slice(i).trim())error();
    return parsed;
}
el("load").onclick=()=>el("file").click();
el("file").onchange=async e=>{
    const file=e.target.files[0];
    e.target.value="";
    if(!file)return;
    const status=el("loadStatus");
    try{
        if(file.size>16384||!file.name.toLowerCase().endsWith(".json"))throw Error("请选择 16 KiB 以内的 JSON。");
        const data=decodeParameters(await file.text());
        assign(unpack(data));setup();
        status.textContent="三页参数已载入。恢复初始值会回到网页生成时的条件。";
    }catch(e){
        status.textContent="载入失败，仍显示原有输入。"+(e instanceof SyntaxError?"请核对 JSON 格式。":e.message);
    }
    status.hidden=false;
};
el("save").onclick=()=>{
    const {values,errors}=readAll();
    if(Object.keys(errors).length)return;
    const file=new Blob([JSON.stringify(pack(values),null,2)+"\n"],{type:"application/json"});
    const url=URL.createObjectURL(file),a=node("a");
    a.download="pcb-lab.json";a.href=url;a.click();setTimeout(()=>URL.revokeObjectURL(url),30000);
};
el("guide").onclick=()=>el("info").showModal();
el("close").onclick=()=>el("info").close();
el("restore").onclick=()=>{assign(fields(views[active].fields,defaults));setup()};
el("print").onclick=()=>window.print();
for(const b of buttonList)b.onclick=()=>{active=b.dataset.view;setup()};
new ResizeObserver(draw).observe(chart);
window.addEventListener("beforeprint",draw);
window.addEventListener("afterprint",draw);
assign(defaults);
setup();
