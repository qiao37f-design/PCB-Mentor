"use strict";
const $=id=>document.getElementById(id);
const examples=[
    ["mcu","cpu","主控去耦","STM32 主控去耦","找出引线最长的去耦电容，比较移动前后的供电与地线。"],
    ["adc","wave","采集板参考地","四层采集板参考地","两块板的 DRC 都为零，沿 SCL 比较主干和接口尾段。"],
    ["fault","breakwire","断线与回退","断线修复与回退","复核植入的 F3 断点，比较完整补线与只修一半的差别。"],
    ["led","bulb","指示灯设计","从需求设计 LED 指示板","输入直流供电和限流条件，核算电阻，按需新建可编辑工程。"],
    ["stack","layers","多层板补铜","六层与八层参考地","对照实际启用的铜层和补铜范围，单独核对主干与尾段。"]
];
const tools=[["project","folder","我的工程"],["library","book","知识与规则"],["log","clock","任务记录"]];
const variants={
    adc:[["gap","存在缺口","主干跨过参考地缺口"],["continuous","连续铜面","比对同走线的完整铜面"],["unknown","缺少铜图","检查证据不足时如何判断"]],
    fault:[["repair","完整补线","恢复 BUS_B 的断点"],["rejected","仅修一半","检查剩余断口和回退"]],
    stack:[["six","六层板"],["eight","八层板"],["slot","八层开槽"],["patch","八层补铜"]]
};
const evidence={base:"base",modified:"modified",short:"short",locked:"locked",continuous:"continuous",gap:"gap",F3:"F3",repair:"repair",rejected:"rejected","2mA":"led2","4mA":"led4"};
const schematics={mcu:"stmSch",adc:"adcSch"};
let catalog, state={}, current="mcu", outcome=null, inspector, focus="", layer="vector", compare=false, draft, historyRows=[], pending, toastId;
const button=(act,body,cls="",data="",attr="")=>`<button data-action="${act}" class="${cls}" data-value="${esc(data)}" ${attr}>${body}</button>`;
const I=(key,title)=>icon(key)+`<span>${esc(title)}</span>`;
const navLink=([key,i,t])=>button("go",I(i,t),current===key ? "on":"",key,'title="'+t+'" '+(current===key?'aria-current="page"':""));
const actTitle=()=>examples.find(r=>r[0]===current);
const selected=(k,v)=>button("variant",`<span>${esc(v[1])}</span>${v[2]?`<small>${v[2]}</small>`:""}`,k===v[0]?"picked":"",v[0],`aria-pressed="${k===v[0]}"`);
const textLED=n=>catalog.tasks.M05.replace("2mA",n+"mA");
function notify(msg){
    $("toast").textContent=msg;
    $("toast").classList.add("show");
    clearTimeout(toastId);toastId=setTimeout(()=>$("toast").classList.remove("show"),3200);
}
function dialog(title,html){
    $("modal").innerHTML=`<div class="modal-title"><h2 id="diaTitle">${esc(title)}</h2>${button("close",icon("exit"),"square","","aria-label='关闭'")}</div><div class="modal-content">${html}</div>`;
    if(!$("modal").open)$("modal").showModal();
    $("modal").querySelector(".modal-content").scrollTop=0;
}
function send(op,payload={}){
    if(pending)return Promise.reject(Error("上一项操作尚未完成"));
    if(!window.chrome?.webview)return Promise.reject(Error("请从解压目录双击智绘PCB.exe 运行。"));
    return new Promise((resolve,reject)=>{
        pending=resolve;
        try{window.chrome.webview.postMessage({op,...payload})}
        catch(error){pending=null;reject(error)}
    });
}
function question(){
    return {mcu:draft.locked?"M02":"M01",adc:"M03",fault:"M04",led:draft.text===textLED(2)?"M05":""}[current];
}
function common(){
    $("nav").innerHTML=`<h4>教学案例</h4>${examples.map(navLink).join("")}<h4>本机工具</h4>${tools.map(navLink).join("")}`;
    $("section").textContent=actTitle()?"教学案例":tools.find(t=>t[0]===current)[2];
    $("model").innerHTML=I("spark",question()?"模型提案":"模型说明");
    $("verify").innerHTML=I("shield","一键验收");
    $("guide").innerHTML=I("help","使用指南");
}
function go(name){
    current=name;
    draft={cap:220,locked:false,variant:{adc:"gap",fault:"repair",stack:"slot"}[name],text:textLED(2)};
    outcome=null;compare=false;layer="vector";focus="";
    redraw();$("body").scrollTop=0;
}
function redraw(){
    common();
    if(actTitle())renderCase();
    else if(current==="project")projectPage();
    else if(current==="library")libraryPage();
    else logPage();
}
function inputs(){
    if(current==="mcu"){
        const lock=draft.locked;
        return `<label class="sub" for="cap">C1 移动上限 <span>1 mil = 0.0254 mm</span></label>
            <div class="segment caps">${[220,165,120].map(n=>button("cap",n+" mil",draft.cap===n?"picked":"",n,lock?"disabled":"")).join("")}</div>
            <label class="custom">自定义上限<div><input id="cap" type="number" min="1" max="220" step="1" value="${draft.cap}" ${lock?"disabled":""}> mil</div></label>
            <label class="lock">${icon("lock",17)} 锁定 C1<input id="lock" type="checkbox" role="switch" ${lock?"checked":""}></label>
            <p class="hint">${lock?"切换到已锁定样板，检查软件能否拒绝移动。":"保持 J1、J2、U1 不动，只允许缩短两端的末段走线。"}</p>`;
    }
    if(current==="led"){
        return `<label class="sub" for="request">设计需求<span>仅在本机解析</span></label>
            <textarea id="request" maxlength="320" rows="4" spellcheck="false">${esc(draft.text)}</textarea>
            <div class="segment">${[2,4,1].map(n=>button("current",n+" mA",draft.text===textLED(n)?"picked":"",n)).join("")}</div>
            <p class="hint">提供 1 kΩ、2 kΩ 两种候选。先核算，合格后再选择是否新建工程。</p>`;
    }
    const list=variants[current];
    return `<div class="sub">${{adc:"参考面条件",fault:"候选方案",stack:"叠层与铜面"}[current]}</div>
        <div class="choice ${current==="stack"?"grid2":""}">${list.map(v=>selected(draft.variant,v)).join("")}</div>
        <p class="hint">${{adc:"对照 U1.10 至 R1.2 的投影。另行报告接口尾段。",fault:"检查断点、DRC 明细和新增问题。拒绝的方案仅供对照。",stack:"只检查实际重开读数与已导出的铜面。物理层厚及阻抗待核实。"}[current]}</p>`;
}
function initial(){
    return {mcu:draft.locked?"locked":"base",adc:draft.variant,fault:"F3",
            led:draft.text===textLED(4)?"4mA":"2mA",stack:draft.variant}[current];
}
function boardKey(){
    if(compare)return current==="stack"?"slot":initial();
    return outcome?.result?.board || initial();
}
function renderCase(){
    const item=actTitle(),no=examples.indexOf(item)+1;
    $("content").innerHTML=`<div class="page-title"><div><h1>${item[3]}</h1><p>${item[4]}</p></div>
        <span class="case-tag">CASE 0${no}</span></div>
        <div class="work">
        <section class="canvas-card">
            <div class="canvas-top"><div id="tabs"></div><div id="boardState"></div></div>
            <div class="screen"><div id="stageBox"><div id="art"></div></div>
              <div class="toolbar">${button("minus",icon("zoomOut"),"","","title='缩小' aria-label='缩小'")}<span id="zoom">100%</span>${button("plus",icon("zoomIn"),"","","title='放大' aria-label='放大'")}${button("fit",icon("fit"),"","","title='适合窗口' aria-label='还原缩放'")}</div>
            </div>
            <div class="canvas-bottom"><div id="stats"></div><div id="nets"></div></div>
        </section>
        <section class="card conditions">
            <div class="card-title"><h2>分析条件</h2>${button("reset",I("reset","重置"),"link")}</div>
            <div id="inputs">${inputs()}</div>
            <div class="action-area">
             ${button("run",I("play",current==="led"?"核算选型":current==="mcu" && draft.locked?"检查锁定保护":"运行分析"),"primary full","","id='run'")}
             <div class="origin" id="origin"></div>
            </div>
        </section>
        </div><div id="result" aria-live="polite"></div>`;
    inspector=new Inspector($("stageBox"),$("art"),$("zoom"));
    paint();showResult();
}
function paint(){
    const key=boardKey(),unknown=key==="unknown",b=key==="preview"?outcome.result.drawing:catalog.boards[unknown?"continuous":key];
    let sch=schematics[current];
    if(current==="led" && key==="4mA")sch="ledSch";
    const available=[["vector","交互板图"]];
    if(evidence[key])available.push(["image","EDA 原图"]);
    if(sch)available.push(["schematic","原理图"]);
    if(!available.some(a=>a[0]===layer))layer="vector";
    $("tabs").innerHTML=available.map(([k,v])=>button("layer",v,layer===k?"active":"",k)).join("");
    const comparable=outcome?.result && (initial()!==outcome.result.board || outcome.result.board==="patch");
    const alt=current==="stack"?"开槽板":"原板";
    $("boardState").innerHTML=comparable ? button("compare",compare?"返回候选":"对照"+alt,"flip"):
        `<span class="local">${unknown?"无铜图":(current==="led"?"选型示例":b.layers+" 层 · 教学样板")}</span>`;
    if(!b.nets.includes(focus))focus="";
    const image=layer==="schematic"?sch:evidence[key];
    $("art").innerHTML=layer==="vector"?drawBoard(b,focus,current,compare?null:outcome?.result,unknown):
        `<img draggable="false" alt="原始编辑器导出图" src="images/${image}.png">`;
    $("stats").textContent=layer==="vector"?`${b.parts.length} 器件  ·  ${b.pads.length} 焊盘  ·  ${b.nets.length} 网络`:"嘉立创 EDA 专业版 "+b.editor+" · 实机导出";
    $("nets").innerHTML=layer!=="vector"?"":`<select id="net" title="高亮指定网络" aria-label="网络高亮"><option value="">全部网络</option>${b.nets.map(n=>`<option ${n===focus?"selected":""}>${esc(n)}</option>`).join("")}</select>`;
    $("origin").innerHTML=question()?button("model",I("spark","默认复核历史提案 · 切换"),"link"):"本机几何与规则复核";
}

function links(row){
    const action=(label,key,style="lite")=>button("open",label,style,key,`data-id="${esc(row.id)}"`);
    if(!row.result)return row.id?action("查看记录","folder"):"";
    const d=row.result;
    return (d.design?button("editor","在 EDA 中编辑","primary",row.id)+action(I("folder","工程目录"),"design"):"")+
        (d.details?action("查看核心报告","checks","primary")+action("多层对照","stack"):"")+
        action(I("doc","打开报告"),"report")+action("记录目录","folder","link");
}
function trace(d){
    const a=d.agent;
    return `<ol>${d.steps.map(t=>`<li>${esc(t)}</li>`).join("")}</ol>${d.lesson ? `<div class="tip"><strong>想一想</strong>${esc(d.lesson[0])} ${esc(d.lesson[1])}</div>`:""}
        ${a?`<h3>${esc(a.label)} · ${esc(a.sample)}</h3><pre>${esc(JSON.stringify(a.proposal,null,2))}</pre>`:""}`;
}
function summary(row){
    const d=row.result;
    if(!d)return `<div class="status stop">已停止</div><h3>${esc(row.error)}</h3>`;
    return `<div class="label"><span class="status ${d.verdict}">${{ok:"已复核",stop:"已拦截",warn:"需检查",info:"待复核"}[d.verdict]}</span>${esc(d.scope)}</div>
      <h2>${esc(d.heading)}</h2><p>${esc(d.note)}</p>`;
}
function resultDialog(row){
    const d=row.result;
    dialog(d?.title||"任务未完成",summary(row)+(d?metrics(d)+trace(d):"")+`<div class="row">${links(row)}</div>`);
}
function metrics(d){
    return `<dl>${d.metrics.map(([k,v])=>`<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join("")}</dl>`;
}
function showResult(){
    const row=outcome;
    const tip={
        mcu:["从 220 mil 开始","先运行分析，再切换至 165 mil 对比缩短量。锁定 C1 可以验证移动保护。"],
        adc:["留意 SCL 的参考面","依次选取三种铜面条件，运行分析。主干与接口尾段分开判断。"],
        fault:["先定位 BUS_B 的断口","运行完整补线，再试仅修一半。图中圈出 F3 缺陷位置。"],
        led:["先算电阻，再建板","预览为内置样板。切换 2 mA、4 mA 比较电阻，试 1 mA 观察保护。"],
        stack:["先看开槽，再看补铜","分别选择八层开槽和八层补铜。关注主干、尾段两处分别发生了什么。"]
    }[current];
    if(!row){
        $("result").innerHTML=`<section class="starter card">${icon("play",22)}<div><h3>${tip[0]}</h3><p>${tip[1]}</p></div>${button("help","操作提示 "+icon("arrow"),"link")}</section>`;
        return;
    }
    const d=row.result;
    $("result").innerHTML=`<section class="card report"><div class="columns"><div class="verdict">${summary(row)}</div>
        ${d?metrics(d):""}</div><div class="foot"><small>${esc(d?.agent?.label||"本机规则检查")}</small>
        ${d?button("detail","复核依据","link"):""}${links(row)}
        ${current==="led" && d?.verdict==="ok"?button("prepare",I("bulb","新建 EDA 工程"),"primary"):""}</div></section>`;
}
function selection(key,title,fallback){
    return `<div class="field"><div><strong>${title}</strong><p>${esc(state[key]||fallback)}</p></div>${button("choose",state[key]?"更换":"选择","lite",key)}</div>`;
}
function projectPage(){
    $("content").innerHTML=`<div class="page-title"><div><h1>我的工程</h1><p>仅使用本机专业版，保留原件。此页不调用在线模型。</p></div></div>
        <div class="split">
        <section class="card block"><h2>${I("folder","已有工程 · 只读")}</h2><p>选择已关闭、已授权的全离线目录工程副本。程序复制后读取原理图、PCB 和规则检查项，并核对原件摘要。</p>
        ${selection("project","工程索引","请选择独立目录中的 .eprj3 文件")}
        ${button("inspect",I("shield","只读检查副本"),"primary")}
        </section>
        <section class="card block"><h2>${I("bulb","新建两层指示板")}</h2>
        <p>从低压红色 LED 需求出发。核算限流电阻后，独立生成可编辑原理图和板图，保存重开并复核连接。</p>
        ${selection("projects","全离线默认工程目录","请与专业版设置中的目录保持一致")}
        ${button("go",I("arrow","前往指示灯设计"),"lite","led")}</section></div>
        <section class="card block"><h2>本机 EDA 环境</h2>${selection("eda","专业版程序","请选择官方 lceda-pro.exe")}
        <div class="row">${button("doctor","检测环境","lite")}<small>程序仅执行只读诊断。实机功能需可用的全离线模式和本地元件库。</small></div></section>`;
}
function prepare(){
    dialog("生成可编辑的指示板",`<p>${esc(draft.text)}</p>${metrics(outcome.result)}
        ${selection("eda","专业版程序","选择官方 lceda-pro.exe")}${selection("projects","全离线默认工程目录","请与专业版设置中的目录一致")}
        <div class="tip">本机会创建独立空白底稿，然后在副本中绘制。请预留数分钟，期间不要编辑这份新板。完成后点“在 EDA 中编辑”打开独立编辑副本。</div>
        <div class="row">${button("build","确认需求并继续","primary","",state.eda&&state.projects?"":"disabled")}${button("close","取消","lite")}</div>`);
}
function libraryPage(){
    $("content").innerHTML=`<div class="page-title"><div><h1>知识与规则</h1><p>按器件、网络或问题检索，查看检查条件、建议和资料出处。</p></div></div>
        <label class="search">${icon("search")}<input type="search" id="search" placeholder="搜索去耦、GND、限流或规则编号"></label><div id="matches"></div>`;
    search("");
}
function search(value){
    const filtered=rows=>rows.filter(r=>JSON.stringify(r).toLowerCase().includes(value.trim().toLowerCase()));
    const {rules,topics}=catalog.library, rr=filtered(rules),tt=filtered(topics);
    const rule=r=>`<details><summary><b>${esc(r.id)}</b>${esc(r.name)}</summary>${["principle","scope","algorithm","fix","exceptions","test"].map((f,i)=>`<p><strong>${["依据","范围","检查","处理","例外","复核"][i]}</strong>${esc(r[f])}</p>`).join("")}<small>${esc(r.version)} · ${esc(r.section)}</small><p class="source">${esc(r.source)}</p></details>`;
    const topic=t=>`<details><summary>${esc(t.topic)}</summary><p>${esc(t.focus)}</p><p>${esc(t.guide)}</p>${t.sources.map(s=>`<p class="source">${esc(s.title)} · ${esc(s.url)}</p>`).join("")}</details>`;
    $("matches").innerHTML=`<div class="split"><section class="card block"><h2>工程规则 · ${rr.length}</h2>${rr.map(rule).join("")||"<p>无匹配规则</p>"}</section><section class="card block"><h2>知识主题 · ${tt.length}</h2>${tt.map(topic).join("")||"<p>无匹配主题</p>"}</section></div>`;
}
function logPage(){
    $("content").innerHTML=`<div class="page-title"><div><h1>任务记录</h1><p>本次打开软件后的任务。历史报告和工程副本保存在本机。</p></div>${button("open",I("folder","所有记录"),"lite","root")}</div>
    <section class="card block">${historyRows.map((r,i)=>`<div class="field"><div><small>${esc(r.id)} · ${esc(r.result?.scope||"未完成")}</small><h3>${esc(r.result?.heading||r.error)}</h3></div>${button("history","查看","lite",i)}</div>`).join("")||"<p>本次还没有任务。进入任意教学案例或运行右上角的一键验收。</p>"}
    <p class="source">${esc(state.root)}<br>记录中可能包含工程文件，分享报告前请核对内容。</p></section>`;
}

function modelDialog(){
    const q=question();
    if(!q){
        dialog("使用模型提案","<p>主控、四层参考地、断线和预设 2 mA 指示板都提供标准公开题。请先进入相应案例，再点右上角的模型提案。</p><div class='tip'>多层板和改写后的设计需求只在本机计算。私人文件不会交给模型。</div>");
        return;
    }
    dialog("模型提案 · "+q,`<p>常规分析会重新核验保存的历史提案。你也可以只为本轮选择其他来源，提案通过权限和几何复核后才显示结果。</p>
        <h3>本次公开题</h3>
        <pre id="prompt">${esc(catalog.prompts[q])}</pre>
        ${q==="M01"?`<p>公开题固定为 220 mil，本轮工具按本机上限 ${esc(draft.cap)} mil 收紧范围。</p>`:""}
        <div class="row">${button("copy",I("copy","复制公开题"),"lite")}<small id="copyState">可在自己的模型中提问，再粘贴回复</small></div>
        <label for="source" class="sub">本轮来源</label>
        <select id="source"><option value="recorded">历史提案 · Codex / GPT-6</option><option value="paste">手动粘贴模型 JSON</option><option value="deepseek">实时 · DeepSeek / deepseek-flash</option><option value="gemini">实时 · Gemini / gemini-3.5-flash-lite</option></select>
        <textarea hidden spellcheck="false" id="reply" rows="4" maxlength="2048" placeholder="只粘贴模型返回的单个 JSON 对象"></textarea>
        <p id="privacy"></p><div class="row">${button("agent","复核并分析","primary","","id='agent'")}${button("close","取消","lite")}</div>`);
    sourceChanged();
}
function sourceChanged(){
    const source=$("source").value;
    $("reply").hidden=source!=="paste";
    $("privacy").textContent=({recorded:"只读历史记录。无需密钥，不向外发送。",paste:"回复在本机校验。请勿粘贴密钥或工程。"})
        [source]||"仅发送上方公开题。下一步在本机窗口输入单次密钥并确认，服务商可能收费。失败将停止，不改用其他来源。";
    $("agent").textContent=["recorded","paste"].includes(source)?"复核并分析":"继续并授权";
}
function help(){
    dialog("使用指南",`<h3>第一次使用，先跑主控去耦</h3><ol>
        <li>用 220 mil 运行分析，记录 C1 两端走线的长度。mil 是千分之一英寸。</li>
        <li>把上限切换为 165 mil，再算一次。点“对照原板”，观察 C1 和两个末段。</li>
        <li>勾选锁定 C1，点“检查锁定保护”，验证软件拒绝移动。</li></ol>
        <h3>怎么看图和报告</h3><p>滚轮或双击放大，拖动平移，底部选择网络高亮。交互图按工程读数绘制，标注和边框用于定位。EDA 原图来自编辑器导出。DRC 是设计规则检查。</p>
        <p>右上角“一键验收”在本机重算真实重开记录。报告可以打印。无需联网、安装 Python 或配置模型。</p>
        <h3>使用实际工程</h3><p>在“我的工程”中检测专业版，选择已关闭的目录工程副本。新建指示灯板请使用全离线模式和本机元件库。完成后点“在 EDA 中编辑”，也可从“工程目录”中打开 .eprj3。记录和工程副本仅供本人保管。</p>
        <div class="tip">本工具用于工程教学。几何检查不能代替电气仿真和实物验证，请勿直接用于量产。</div>
        <small>智绘 PCB · Windows x64 · #嘉立创EDA AI生态热身赛</small>`);
}
function changed(){
    outcome=null;compare=false;layer="vector";focus="";
}
async function perform(op,data={},id=""){
    if(op==="case"&&current==="mcu"&&!draft.locked&&(!$("cap").checkValidity()||!Number.isInteger(draft.cap)||draft.cap<1)){
        notify("请输入 1 至 220 之间的整数");$("cap").focus();return;
    }
    const real=["doctor","inspect","build","edit"].includes(op), started=Date.now();
    $("stage").textContent=real?"准备本机 EDA 任务":"正在复核输入和工程记录";
    $("patience").textContent=real?"实机任务可能需要几分钟。请勿重复操作。":op==="verify"?"只核对内置记录。不同组用时不同，完成后自动打开结果。":"请稍候，完成后自动显示结果。";
    $("elapsed").textContent="0 秒";
    const clock=setInterval(()=>$("elapsed").textContent=Math.floor((Date.now()-started)/1000)+" 秒",1000);
    $("waiting").showModal();
    let row;
    try{row=await send(op,{data,id})}finally{clearInterval(clock);$("waiting").close()}
    if(row.cancelled){notify("已取消本次操作");return}
    historyRows.unshift(row);
    if(op==="case"){
        outcome=row;compare=false;layer="vector";focus="";
        paint();showResult();
        const body=$("body"),work=document.querySelector(".work");
        const top=work.getBoundingClientRect().top-body.getBoundingClientRect().top+body.scrollTop;
        const bottom=$("result").getBoundingClientRect().bottom-body.getBoundingClientRect().bottom+body.scrollTop;
        body.scrollTop=innerWidth<=750 ? bottom+8 : Math.max(0,Math.min(top-5,bottom+7));
    }else{
        if(current==="log")logPage();
        resultDialog(row);
    }
}
function caseArgs(mode="recorded",reply=""){
    const args={case:current,mode};
    if(current==="led")args.text=draft.text;
    if(current==="mcu")Object.assign(args,{cap:draft.locked?220:draft.cap,locked:draft.locked});
    if(draft.variant)args.variant=draft.variant;
    if(mode==="paste")args.reply=reply;
    return args;
}
async function click(el){
    const {action:a,value:v,id}=el.dataset;
    switch(a){
    case "go":go(v);break;
    case "reset":go(current);break;
    case "cap":changed();draft.cap=+v;renderCase();break;
    case "current":changed();draft.text=textLED(+v);redraw();break;
    case "variant":changed();draft.variant=v;renderCase();break;
    case "layer":layer=v;inspector.reset();paint();break;
    case "compare":compare=!compare;paint();break;
    case "plus":inspector.zoom(1.3);break;
    case "minus":inspector.zoom(1/1.3);break;
    case "fit":inspector.reset();break;
    case "run":await perform("case",caseArgs());break;
    case "model":modelDialog();break;
    case "copy":{
        const r=await send("copy",{text:catalog.prompts[question()]});
        $("copyState").textContent=r.copied?"已复制，粘贴到模型对话框即可":"请选中上方文字并复制";break;
    }
    case "agent":{
        const args=caseArgs($("source").value,$("reply").value.trim());
        if(args.mode==="paste"&&!args.reply){$("reply").focus();return}
        $("modal").close();await perform("case",args);break;
    }
    case "close":$("modal").close();break;
    case "help":help();break;
    case "detail":resultDialog(outcome);break;
    case "history":resultDialog(historyRows[+v]);break;
    case "verify":case "doctor":case "inspect":await perform(a);break;
    case "prepare":prepare();break;
    case "editor":$("modal").close();await perform("edit",{},v);break;
    case "build":$("modal").close();await perform(a,{text:draft.text});break;
    case "choose":{
        const response=await send("choose",{kind:v});
        if(response.ok){state=response.state;if(current==="led")prepare();else projectPage()}
        else dialog("选择文件",`<p>${esc(response.error)}</p>`);
        break;
    }
    case "open":{
        const r=await send("open",{which:v,id});
        if(!r.ok)dialog("无法打开",`<p>${esc(r.error)}</p>`);
        break;
    }
    }
}
async function start(){
    if(window.chrome?.webview)window.chrome.webview.addEventListener("message",e=>{
        const msg=e.data;
        if(msg.progress){$("stage").textContent=msg.progress;return}
        if(pending){const done=pending;pending=null;done(msg)}
    });
    const response=await fetch("catalog.json",{cache:"no-store"});
    if(!response.ok)throw Error("找不到板图资源，请完整解压程序包。");
    catalog=await response.json();
    const info=await send("state");state=info.state;
    $("waiting").oncancel=e=>e.preventDefault();
    document.addEventListener("click",e=>{
        const el=e.target.closest("button[data-action]");
        if(el&&!pending&&!el.disabled)click(el).catch(ex=>dialog("操作未完成",`<p>${esc(ex.message)}</p>`));
    });
    document.addEventListener("change",e=>{
        switch(e.target.id){
        case "lock":changed();draft.locked=e.target.checked;redraw();break;
        case "net":focus=e.target.value;paint();break;
        case "source":sourceChanged();break;
        }
    });
    document.addEventListener("input",e=>{
        const {id,value}=e.target;
        if(id==="search"){search(value);return}
        if(id!=="request"&&id!=="cap")return;
        changed();
        if(id==="request")draft.text=value;
        else draft.cap=Number(value);
        document.querySelectorAll("#inputs .segment button").forEach(b=>b.classList.toggle("picked",
            id==="request"?value===textLED(+b.dataset.value):draft.cap===+b.dataset.value));
        common();paint();showResult();
    });
    go("mcu");document.documentElement.dataset.ready="true";
}
start().catch(e=>{$("content").textContent="启动未完成。"+e.message;document.documentElement.dataset.ready="failed"});
