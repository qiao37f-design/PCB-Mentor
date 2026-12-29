"use strict";
const $=id=>document.getElementById(id);
const examples=[
    ["mcu","cpu","主控去耦","STM32 主控去耦","找出引线最长的去耦电容，比较移动前后的供电与地线。"],
    ["adc","wave","采集板参考地","四层采集板参考地","两块板的 DRC 都为零，沿 SCL 比较主干和接口尾段。"],
    ["fault","breakwire","断线与回退","断线修复与回退","复核植入的 F3 断点，比较完整补线与只修一半的差别。"],
    ["led","bulb","指示灯设计","从需求设计 LED 指示板","输入直流供电和限流条件，核算电阻，按需新建可编辑工程。"],
    ["stack","layers","多层板补铜","六层与八层参考地","对照实际启用的铜层和补铜范围，单独核对主干与尾段。"]
];
const tools=[["project","folder","我的工程"],["versions","layers","版本对比"],["pairs","spark","双模型对照"],["library","book","知识与规则"],["log","clock","任务记录"]];
const variants={
    adc:[["gap","存在缺口","主干跨过参考地缺口"],["continuous","连续铜面","比对同走线的完整铜面"],["unknown","缺少铜图","检查证据不足时如何判断"]],
    fault:[["repair","完整补线","恢复 BUS_B 的断点"],["rejected","仅修一半","检查剩余断口和回退"]],
    stack:[["six","六层板"],["eight","八层板"],["slot","八层开槽"],["patch","八层补铜"]]
};
const evidence={base:"base",modified:"modified",short:"short",locked:"locked",continuous:"continuous",gap:"gap",F3:"F3",repair:"repair",rejected:"rejected","2mA":"led2","4mA":"led4"};
const schematics={mcu:"stmSch",adc:"adcSch"};
const pages=new Map();
let previous=[],catalog, state={}, current="mcu", outcome=null, inspector, focus="", layer="vector", compare=false, draft, historyRows=[], pending, toastId;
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
function go(name,reset=false){
    if(draft&&actTitle()&&!reset)pages.set(current,{draft,outcome,compare,layer,focus});
    current=name;
    draft={cap:220,locked:false,variant:{adc:"gap",fault:"repair",stack:"slot"}[name],text:textLED(2)};
    outcome=null;compare=false;layer="vector";focus="";
    if(!reset&&pages.has(name))({draft,outcome,compare,layer,focus}=pages.get(name));
    redraw();$("body").scrollTop=0;
    if(name==="log")loadPrevious().catch(()=>archiveUnavailable());
}
function redraw(){
    common();
    if(actTitle())renderCase();
    else if(current==="project")projectPage();
    else if(current==="versions")revisionPage();
    else if(current==="library")libraryPage();
    else if(current==="pairs")pairsPage();
    else logPage();
}
function inputs(){
    if(current==="mcu"){
        const lock=draft.locked;
        return `<label class="sub" for="cap">C1 位移上限 <span>1 mil = 0.0254 mm</span></label>
            <div class="segment caps">${[220,165,120].map(n=>button("cap",n+" mil",draft.cap===n?"picked":"",n,lock?"disabled":"")).join("")}</div>
            <label class="custom">自定义上限<div><input id="cap" type="number" aria-describedby="feedback" required min="1" max="220" step="1" value="${draft.cap}" ${lock?"disabled":""}> mil</div></label>
            <label class="lock">${icon("lock",17)} 锁定 C1<input id="lock" type="checkbox" role="switch" ${lock?"checked":""}></label>
            <p class="hint">${lock?"切换到已锁定样板，检查软件能否拒绝移动。":"保持 J1、J2、U1 不动，只允许缩短两端的末段走线。"}</p>`;
    }
    if(current==="led"){
        return `<label class="sub" for="request">设计需求<span>仅在本机解析</span></label>
            <textarea id="request" aria-describedby="feedback" required maxlength="320" rows="4" spellcheck="false">${esc(draft.text)}</textarea>
            <div class="segment">${[2,4,1].map(n=>button("current",n+" mA",draft.text===textLED(n)?"picked":"",n)).join("")}</div>
            <p class="hint">建议只改电流上限。保留 3.3 V 直流、±5% 和元件规格。候选为 1 kΩ、2 kΩ。</p>`;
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
    const item=actTitle();
    const practice=button("practice","","practice-entry","","id='practiceEntry'");
    $("content").innerHTML=`<div class="page-title"><div><h1>${item[3]}</h1><p>${item[4]}</p></div>
        ${current==="fault"?`<div class="row case-actions">${button("wire-demo",I("layers","自动布线"),"lite")}${practice}</div>`:practice}</div>
        <div class="work">
        <section class="canvas-card" aria-label="板图查看器" id="viewer">
            <div class="canvas-top"><div id="tabs"></div><div id="boardState"></div></div>
            <div class="screen"><div id="stageBox"><div id="art"></div></div>
              <div class="toolbar">${button("minus",icon("zoomOut"),"","","title='缩小' aria-label='缩小'")}<span id="zoom">100%</span>${button("plus",icon("zoomIn"),"","","title='放大' aria-label='放大'")}${button("fit",icon("fit"),"","","title='适合窗口' aria-label='还原缩放'")}${button("expand",icon("expand"),"","","id='expand' title='放大查看板图' aria-label='放大查看板图' aria-pressed='false'")}</div>
            </div>
            <div class="canvas-bottom"><div id="stats"></div><div id="nets"></div></div>
        </section>
        <section class="card conditions">
            <div class="card-title"><h2>分析条件</h2>${button("reset",I("reset","重置"),"link")}</div>
            <div id="inputs">${inputs()}<p id="feedback" role="status" hidden></p></div>
            <div class="action-area">
             ${button("run",I("play",current==="led"?"核算选型":current==="mcu" && draft.locked?"检查锁定保护":"运行分析"),"primary full","","id='run'")}
             <div class="origin" id="origin"></div>
            </div>
        </section>
        </div><div id="result" aria-live="polite"></div>`;
    inspector=new Inspector($("stageBox"),$("art"),$("zoom"),net=>{
        if(pending||$("modal").open||layer!=="vector")return;
        focus=focus===net?"":net;paint();
        notify(focus?"已高亮 "+focus+"，再点一次取消":"已显示全部网络");
    });
    paint();showResult();
}
function toggleViewer(){
    const card=$("viewer"),on=card.classList.toggle("large-view");
    document.querySelectorAll("aside,header,.page-title,.conditions,#result").forEach(n=>n.inert=on);
    $("expand").innerHTML=icon(on?"exit":"expand");
    $("expand").setAttribute("aria-pressed",String(on));
    $("expand").title=on?"退出大图 (Esc)":"放大查看板图";
    $("expand").setAttribute("aria-label",$("expand").title);
    inspector.reset();
    $("expand").focus({preventScroll:true});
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
    const comparable=outcome?.result && current!=="led" &&
        (initial()!==outcome.result.board || outcome.result.board==="patch");
    const alt=current==="stack"?"开槽板":"原板";
    $("boardState").innerHTML=comparable ? button("compare",compare?"返回候选":"对照"+alt,"flip"):
        `<span class="local">${unknown?"无铜图":(current==="led"?(outcome?.result?"同选型样板":"示例板图"):(key==="preview"?"几何推演":b.layers+" 层 · 教学样板"))}</span>`;
    if(!b.nets.includes(focus))focus="";
    const image=layer==="schematic"?sch:evidence[key];
    $("art").innerHTML=layer==="vector"?drawBoard(b,focus,current,compare?null:outcome?.result,unknown):
        `<img draggable="false" alt="原始编辑器导出图" src="images/${image}.png">`;
    $("stats").textContent=layer==="vector"?`${b.parts.length} 器件  ·  ${b.pads.length} 焊盘  ·  ${b.nets.length} 网络`:"嘉立创 EDA 专业版 "+b.editor+" · 实机导出";
    $("nets").innerHTML=layer!=="vector"?"":`<select id="net" title="高亮指定网络" aria-label="网络高亮"><option value="">全部网络</option>${b.nets.map(n=>`<option ${n===focus?"selected":""}>${esc(n)}</option>`).join("")}</select>`;
    $("origin").innerHTML=question()?button("model",I("spark","默认复核 Astra 历史首答 · 切换"),"link"):"只在本机复核 · 不联网";
    const {finished,total}=progressForCase();
    $("practiceEntry").innerHTML=I("book",finished?`练习对照  ${finished} / ${total}`:"跟着做");
    $("practiceEntry").title="点击查看本次启动后的练习结果";
    checkInput();
}

function checkInput(){
    const cap=$("cap"),request=$("request"),field=cap||request;
    const message=cap&&!draft.locked&&(!cap.validity.valid||!Number.isInteger(draft.cap)||draft.cap<1||draft.cap>220)
        ?"请输入 1 到 220 的整数，或直接点上方的位移。"
        :request&&!draft.text.trim()?"请填写指示板需求，或点下方的电流示例。":"";
    if(field)field.setAttribute("aria-invalid",String(!!message));
    $("feedback").textContent=message;$("feedback").hidden=!message;
    $("run").disabled=!!message;
    return !message;
}

// 页面只记录按钮是否仍可用，真实授权保留在本次原生会话中。
let wireReady="";
let wireBoxes=[], wireAssist=false;
function wireChanged(){
    // 草稿一经修改，哪怕改回原值也要重新请求真实工程预览。
    if(!wireReady)return;
    wireReady="";
    send("wire-clear").catch(()=>notify("请重新预览后再布线。"));
}
function wireBoxValues(rows){
    if(rows.length>4)throw Error("最多添加 4 个矩形。");
    const seen=new Set();
    return rows.map((row,index)=>{
        const fail=message=>{throw Error("第 "+(index+1)+" 个矩形"+message)};
        if(row.length!==4)fail("需要四个坐标。");
        const box=row.map(text=>{
            if(typeof text!=="string"||!/^-?(?:0|[1-9][0-9]{0,6})(?:\.[0-9]{1,4})?$/.test(text)
                ||Math.abs(Number(text))>1000000)fail("请填 ±1000000 以内的数字，最多四位小数。");
            return Number(text);
        });
        if(box[0]>=box[2]||box[1]>=box[3])fail("应满足 X1 < X2、Y1 < Y2。");
        if(seen.has(box.join()))fail("与前面的区域重复。");
        seen.add(box.join());
        return box;
    });
}
function validateWireBoxes(){
    const rows=Array.from($("wireRows").children,row=>Array.from(row.querySelectorAll("input"),field=>field.value));
    wireBoxes=rows;
    let message="",boxes;
    try{boxes=wireBoxValues(rows)}catch(ex){message=ex.message}
    $("wireError").textContent=message;
    $("wireCount").textContent=message?" · 请检查输入":rows.length?" · "+rows.length+" 个":"";
    $("wireAdd").disabled=rows.length>=4;
    document.querySelector('[data-action="wire-plan"]').disabled=!!message;
    return boxes;
}
function drawWireBoxes(){
    $("wireRows").innerHTML=wireBoxes.map((row,i)=>`<div class="wire-box">
        ${["X1","Y1","X2","Y2"].map((name,j)=>`<label>${name}<input type="text" autocomplete="off" spellcheck="false" aria-label="第 ${i+1} 区 ${name}（mil）" aria-describedby="wireError" value="${esc(row[j])}"></label>`).join("")}
        ${button("wire-remove","移除","link",i,`aria-label="移除第 ${i+1} 个矩形"`)}</div>`).join("");
    validateWireBoxes();
}
function wireOptions(example){
    const scope=example?"在 F3 断线样板上重新搜索走线，不打开 EDA，不写工程。":"仅处理简单两层板的未连网络。只添走线，不移动元件、不删原线。";
    return `<p>${scope}</p>
        <label class="wire-toggle"><input type="checkbox" id="${example?"sampleAssist":"wireAssist"}">本机 AI 辅助困难路径排序</label>
        <small>先按规则试走。受阻时，本机 AI 可推荐绕行通道。间距要求不变，耗时随题目变化。</small>`;
}
const wireSamples={
    direct:["直连","先看 BUS_B 的断口如何接通。"],
    single:["单个障碍","看看绕开矩形后增加了多少走线。"],
    double:["交错双障碍","试试本机 AI 辅助，比较两道障碍之间的绕行路线。"],
    blocked:["通道封死","观察没有合规路线时，程序会在哪里停止。"]
};
function wireDemo(previous){
    const sample=previous?.sample||"direct";
    dialog("自动布线 · F3 断线样板",`<label for="wireChallenge" class="sub">练习题型</label>
        <select id="wireChallenge">${Object.entries(wireSamples).map(([k,[title]])=>
            `<option value="${k}" ${k===sample?"selected":""}>${title}</option>`).join("")}</select>
        <p class="hint" id="wireLesson">${wireSamples[sample][1]}</p>`+wireOptions(true)+
        `<div class="row">${button("wire-example","搜索走线","primary")}${button("close","取消","lite")}</div>`);
    $("sampleAssist").checked=previous?.assist===true;
}
function wireExampleData(sample,assist){
    if(sample==="direct"||sample==="single")return {assist,detour:sample==="single"};
    if(sample==="double"||sample==="blocked")return {assist,challenge:sample};
    throw Error("请选择内置练习题型。");
}
function trainingDialog(){
    dialog("本机训练 · 绕行通道排序",`<p>从头训练一组候选参数，看看模型能否把可行路线排在前面。</p>
        <ol><li>用 480 道自建几何题训练。依据间距检查和走线长度比较候选。</li>
        <li>换 192 道题验证，比较模型首选和最短优先的通过次数。</li></ol>
        <div class="tip">全程离线，不付费，不读个人工程。新参数和报告保存在本次记录目录，不替换当前模型。</div>
        <div class="row">${button("train-local","开始训练","primary")}${button("close","取消","lite")}</div>`);
}
function wireResult(row){
    const d=row.result;
    if(!d?.wire)return "";
    const ready=row.wire_ready&&wireReady===row.id;
    const net=d.wire_nets?.map(n=>`<bdi>${esc(n)}</bdi>`).join("、");
    const method=!d.wire_ai?"智绘规则":d.wire_ranked===0?"智绘规则 · 本轮未用到 AI 评分":
        Number.isInteger(d.wire_ranked)?"本机 AI 评分 "+d.wire_ranked+" 次":"已启用本机 AI 排序";
    const extra=d.wire_obstacles?.length?" · "+d.wire_obstacles.length+" 个附加禁行区":"";
    const used=d.wire_channel_used===true?" · 采用学习模型推荐的通道":"";
    const trim=d.wire_trim_mm>0?` · 缩短 ${esc(d.wire_trim_mm)} mm`:"";
    const corners=d.wire_shortcuts>0?` · 减少 ${esc(d.wire_shortcuts)} 个折点`:"";
    const scope=net?`<p class="wire-summary">${method} · ${net} · 新增 ${esc(d.wire_tracks)} 段，共 ${esc(d.wire_mm)} mm${extra}${used}${trim}${corners}</p>`:"";
    if(d.wire==="plan"&&d.verdict!=="stop")return scope+(ready?
        `<p>请核对网名、长度和段数。确认后只在新副本中补线。</p>`:
        `<p>这份预览仅供查看。需要布线时，请核对工程并重新预览。</p>`);
    return scope;
}
function links(row){
    const action=(label,key,style="lite")=>button("open",label,style,key,`data-id="${esc(row.id)}"`);
    const retry=row.wireSample?button("wire-demo","再试一次","lite",row.id):"";
    if(!row.result)return retry+(row.id?action("查看记录","folder"):"");
    const d=row.result;
    const measure=d.wire==="example"||d.wire==="plan"?"量测原板":d.design||d.wire==="applied"?"量测验收板":"量测走线";
    return (d.wire==="applied"&&d.verdict==="ok"?action(I("folder","编辑副本目录"),"editable","primary"):"")+
        (d.wire==="plan"&&row.wire_ready&&wireReady===row.id?button("wire-apply","在新副本布线","primary",row.id):"")+
        retry+
        (d.design&&!d.wire?button("editor","在 EDA 中编辑","primary",row.id)+action(I("folder","工程目录"),"design"):"")+
        (d.routing?action(I("layers","查看布线对比"),"routing",d.design?"lite":"primary"):"")+
        (d.paths?action(measure,"paths",d.design||d.wire?"lite":"primary"):"")+
        (d.pins?action("引脚与焊盘","pinmap"):"")+
        (d.details?action("查看核心报告","checks","primary")+action("多层对照","stack"):"")+
        (d.training?action(I("doc","打开训练报告"),"report","primary"):
            d.revision?action(I("doc","查看差异图表"),"report","primary"):action(I("doc","打开报告"),"report"))+
        (d.path_pages?.before?action("量测改前","before-paths"):"")+
        (d.path_pages?.after?action("量测改后","after-paths"):"")+action("记录目录","folder","link");
}
function trace(d){
    const a=d.agent;
    return `<ol>${d.steps.map(t=>`<li>${esc(t)}</li>`).join("")}</ol>${d.lesson ? `<div class="tip"><strong>想一想</strong>${esc(d.lesson[0])} ${esc(d.lesson[1])}</div>`:""}
        ${a?`<h3>${esc(a.label)} · ${esc(a.sample)}</h3><pre>${esc(JSON.stringify(a.proposal,null,2))}</pre>`:""}`;
}
function resultStatus(d){
    return d.revision&&d.verdict==="stop"?"先处理":statusLabel[d.verdict];
}
function summary(row){
    const d=row.result;
    if(!d)return `<div class="status stop">${row.kind==="NoSuitableResistor"?"无合适候选":"已停止"}</div><h3>${esc(row.error)}</h3>`;
    return `<div class="label"><span class="status ${d.verdict}">${resultStatus(d)}</span>${esc(d.scope)}</div>
      <h2>${esc(d.heading)}</h2><p>${esc(d.note)}</p>`;
}
function resultDialog(row){
    const d=row.result;
    const adjust=current==="led"&&row.zoneRequest&&row.zoneRequest.text===draft.text&&outcome?.result?.verdict==="ok";
    const command=d?.preview_command?`<details><summary>用源码复算这次离线结果</summary><p>在源码根目录运行，仅做试算。</p>
        <pre id="zoneCommand">${esc(d.preview_command)}</pre>${button("zone-copy","复制命令","lite")}</details>`:"";
    const edit=adjust?button("zone-adjust","调整矩形","lite",row.id):"";
    dialog(d?.title||(row.wireSample?"F3 样板 · "+wireSamples[row.wireSample.sample][0]:"任务未完成"),summary(row)+(d?metrics(d):"")+wireResult(row)+`<div class="row">${links(row)}${edit}</div>`+command+(d?trace(d):""));
    $("modal").scrollTop=0;
}
function metrics(d){
    return `<dl>${d.metrics.map(([k,v])=>`<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join("")}</dl>`;
}
function showResult(){
    const row=outcome;
    const tip={
        mcu:draft.locked?["C1 已锁定","点“检查锁定保护”，查看工具是否保留了原来的位置和走线。"]:
            draft.cap===220?["从 220 mil 开始","点“运行分析”，看 C1 两端缩短了多少。再选 165 mil 重算。默认在本机复核，不改板。"]:
            draft.cap===165?["上限已改为 165 mil","点“运行分析”重新计算。已有保存重开记录可供核对。"]:
            ["自定义位移只做推演","点“运行分析”或按回车，在本机检验可行的移动范围。"],
        adc:["留意 SCL 的参考面","点“运行分析”，看 SCL 下方有没有地铜。切换铜面条件再算，分别看主干和接口尾段。"],
        fault:["先定位 BUS_B 的断口","点“运行分析”，检查断口是否接通。再换另一种补线方案，对比剩余违规。"],
        led:["先算电阻，再试走线","点“核算选型”。2 或 4 mA 可离线试布线，1 mA 可观察选型保护。新建工程需另行确认。"],
        stack:["先看开槽，再看补铜","选“八层开槽”运行分析，再选“八层补铜”重算。比较主干和尾段的地铜覆盖。"]
    }[current];
    if(!row){
        if(!$("feedback").hidden){tip[0]="还需要调整输入";tip[1]=$("feedback").textContent}
        $("result").innerHTML=`<section class="starter card">${icon("play",22)}<div><h3>${esc(tip[0])}</h3><p>${esc(tip[1])}</p></div>${button("practice","查看步骤 "+icon("arrow"),"link")}</section>`;
        return;
    }
    const d=row.result;
    $("result").innerHTML=`<section class="card report"><div class="columns"><div class="verdict">${summary(row)}</div>
        ${d?metrics(d):""}</div><div class="foot"><small>${esc(d?.agent?.label||(d?"本机规则检查":"本次未采用方案"))}</small>
        ${d?button("detail","复核依据","link"):""}${links(row)}${practiceAction(row)}
        ${current==="led" && d?.verdict==="ok" && [2,4].includes(d.current)?button("try-route",I("layers","试布线"),"primary"):""}
        ${current==="led" && d?.verdict==="ok"?button("prepare",I("bulb","新建 EDA 工程"),"lite"):""}</div></section>`;
}
function selection(key,title,fallback){
    return `<div class="field"><div><strong>${title}</strong><p>${esc(state[key]||fallback)}</p></div>${button("choose",state[key]?"更换":"选择","lite",key)}</div>`;
}
let revisionWidth="",revisionPlan="",revisionReason="",revisionSample="part";
function revisionPage(){
    const options=[["part","料号换了，走线变了吗"],["move","主控去耦移动了多远"],["open","新版本引入了断线"],["fault","断线修复后还剩什么"],["copper","八层板只补了一块地铜"]];
    $("content").innerHTML=`<div class="page-title"><div><h1>工程版本对比</h1><p>找出换料、改网、移动、改线与新增违规。只读检查，不向模型发送工程。</p></div></div>
    <section class="card block rev rev-top">
        <div class="row"><h2>${I("book","先试一组样板")}</h2><select id="revSample" aria-label="选择对比样板">${options.map(([k,t])=>`<option value="${k}" ${revisionSample===k?"selected":""}>${t}</option>`).join("")}</select>
        ${button("revision-example","对比样板","lite")}<span>离线复算，无需专业版。</span></div>
        <div class="rev-conditions">
        <div><label for="widthLimit">最小线宽（mm）</label><input id="widthLimit" type="text" maxlength="16" inputmode="decimal" placeholder="可选，填项目下限" value="${esc(revisionWidth)}"></div>
        <div><label for="onlyParts">计划只换料</label><input id="onlyParts" type="text" maxlength="300" placeholder="可选，位号如 R1,C2" value="${esc(revisionPlan)}"></div>
        </div>
        <p class="rev-explain">两个条件对样板和实际副本都有效，留空即跳过。填入位号后，额外检查是否改了封装、线路或其他器件。</p>
        <p id="revIssue" role="alert" hidden></p>
    </section>
    <section class="card block rev">
        <h2>${I("layers","选择同一块板的两个版本")}</h2>
        <div class="split rev-pair">
        ${selection("project","改前版本","选已关闭的 .eprj3 副本")}
        ${selection("candidate","改后版本","选择另一个目录中的 .eprj3 副本")}
        </div>
        <div class="row rev-note"><label for="revReason">修改原因</label><input id="revReason" type="text" maxlength="200" placeholder="可选，仅保存在本机报告中，例如调整指示灯亮度" value="${esc(revisionReason)}"></div>
        <div class="row rev-actions">${button("revision",I("shield","只读比较两版"),"primary")}
          <span>每份工程再复制后读取。改前版本也用于「我的工程」的单板检查。</span></div>
        <details><summary>专业版程序和适用范围</summary>
        ${selection("eda","全离线专业版","请先选择官方 lceda-pro.exe")}
        <p>仅适用于本人有权处理、已关闭的独立单板目录工程及单张关联原理图。两份副本和结果均保存在本机。请保留工程目录直到读取结束。</p></details>
    </section>`;
    $("revSample").onchange=e=>{revisionSample=e.target.value};
    $("widthLimit").oninput=revisionInput;
    $("onlyParts").oninput=revisionInput;
    $("revReason").oninput=e=>{revisionReason=e.target.value};
    revisionInput();
}
function revisionInput(){
    revisionWidth=$("widthLimit").value;
    const v=revisionWidth.trim(), widthOK=!v||(/^(?:[0-9]{1,6}(?:\.[0-9]{1,8})?|\.[0-9]{1,8})$/.test(v)&&Number(v)>0);
    revisionPlan=$("onlyParts").value;
    const plan=revisionPlan.trim(),refs=plan.split(/[,，、\s]+/);
    const planOK=!plan||(refs.every(r=>/^[A-Za-z][A-Za-z0-9_.+-]{0,31}$/.test(r))&&new Set(refs).size===refs.length);
    const valid=widthOK&&planOK;
    $("widthLimit").setAttribute("aria-invalid",String(!widthOK));
    $("onlyParts").setAttribute("aria-invalid",String(!planOK));
    $("revIssue").hidden=valid;
    $("revIssue").textContent=!widthOK?"线宽只填毫米正数，最多八位小数。留空可跳过。":
        !planOK?"请填写不重复的换料位号，用空格或逗号分隔，例如 R1,C2。普通对比请留空。":"";
    for(const key of ["revision","revision-example"])document.querySelector('button[data-action="'+key+'"]').disabled=!valid;
    return valid;
}
function projectPage(){
    $("content").innerHTML=`<div class="page-title"><div><h1>我的工程</h1><p>仅使用本机专业版，保留原件。此页不调用在线模型。</p></div>${button("go","比较改前与改后","lite","versions")}</div>
        <div class="split">
        <section class="card block"><h2>${I("folder","已有工程 · 选择副本")}</h2><p>选已关闭、已授权的全离线目录工程副本。程序复制后核对引脚与焊盘网名、线段及规则检查项，再核实原件未变。</p>
        ${selection("project","工程索引","请选择独立目录中的 .eprj3 文件")}
        <div class="row">${button("inspect",I("shield","只读检查副本"),"primary")}${button("pin-example","试读断线样板","lite")}</div>
        <small>无需安装 EDA。试读后点「量测走线」，查看断点或选择其他样板。</small>
        <div class="row"><select id="pathSample" aria-label="走线量测样板"><option value="fixed">补线板</option><option value="cap">去耦调整前</option><option value="moved">去耦调整后</option><option value="clock">主控晶振</option><option value="four">四层电源</option><option value="six">六层电源</option><option value="stack">八层电源</option><option value="led">指示灯</option></select>${button("path-example","试读量测样板","lite")}</div>
        </section>
        <section class="card block"><h2>${I("layers","自动布线")}</h2>
        ${wireOptions(false)}
        <details id="wireAdvanced"><summary>附加走线禁行区<span id="wireCount"></span></summary>
        <p>按工程坐标填写，单位 mil。左下角 (X1, Y1)，右上角 (X2, Y2)。最多 4 个矩形，只约束本次新增走线，不写入 EDA 禁布规则。</p>
        <small>F3 示例　320　-717　340　-699</small>
        <div id="wireRows"></div><div id="wireError" role="status"></div>
        ${button("wire-add","＋ 添加矩形","lite","","id='wireAdd'")}</details>
        <div class="row">${button("wire-plan","预览自动布线","primary")}${button("wire-demo","试用 F3 断线样板","lite")}</div>
        <p>先选择工程，再确认读取独立副本。预览不会写入走线。查看对照图后，另行确认在新副本布线。</p>
        <div class="row"><small>F3 样板和训练均无需安装 EDA。</small>${button("training",I("spark","本机训练"),"link")}</div></section></div>
        <div class="split project-more"><section class="card block"><h2>${I("bulb","新建两层指示板")}</h2>
        <p>从低压红色 LED 需求出发。核算限流电阻后，独立生成可编辑原理图和板图，保存重开并复核连接。</p>
        ${selection("projects","全离线默认工程目录","请与专业版设置中的目录保持一致")}
        ${button("go",I("arrow","前往指示灯设计"),"lite","led")}</section>
        <section class="card block"><h2>本机 EDA 环境</h2>${selection("eda","专业版程序","请选择官方 lceda-pro.exe")}
        <div class="row">${button("doctor","检测环境","lite")}<small>程序仅执行只读诊断。实机功能需可用的全离线模式和本地元件库。</small></div></section></div>`;
    $("wireAssist").checked=wireAssist;
    drawWireBoxes();
}
const routeHints={
    template:"沿用教学底板的原路线，不重新搜索，也不带入试算禁区。",
    learned:"本机按几何规则搜索走线，不加禁区。先检查间距，再比较路线长短。",
    avoid:"本机按几何规则绕开 LED_A 原路线上的固定矩形。矩形只限制走线，不画到板上。"
};
function routingOptions(active,includeTemplate){
    const profiles=includeTemplate?[["template","基准路线"]]:[];
    profiles.push(["learned","自主搜索 · 无附加禁区"],["avoid","自主搜索 · 避开教学禁区"]);
    if(!includeTemplate)profiles.push(["custom","自定义矩形禁行区 · 仅试算"]);
    return `<label class="sub" for="routeProfile">布线方式</label>
        <select id="routeProfile">${profiles.map(([v,l])=>`<option value="${v}" ${active===v?"selected":""}>${l}</option>`).join("")}</select>
        <p class="hint" id="routeHint">${routeHints[active]||""}</p>`;
}
const zoneFields=[["x","距左边","7"],["y","距上边","7.75"],["width","宽度","1.2"],["height","高度","1"]];
function zonePanel(values){
    const board=catalog.boards[outcome.result.current+"mA"];
    const tracks=board.lines.map(({a,b,w,net})=>`<line x1="${a[0]}" y1="${-a[1]}" x2="${b[0]}" y2="${-b[1]}" stroke-width="${w}" stroke="${net==="LED_A"?"#00d5bb":"#8dc7f7"}"/>`);
    const pads=board.pads.map(p=>`<rect x="${p.x-p.w/2}" y="${-p.y-p.h/2}" width="${p.w}" height="${p.h}" rx="${p.round?Math.min(p.w,p.h)/2:0}" fill="#ffc56b"/>`);
    const input=zoneFields.map(([key,name,initial])=>`<label>${name}<input type="text" inputmode="decimal" id="zone-${key}" value="${esc(values?.[key]??initial)}" autocomplete="off" aria-describedby="zoneStatus"></label>`);
    return `<div id="routeZone" hidden>
        <div class="zone-editor"><figure>
        <svg id="zoneMap" role="img" aria-label="教学板原路线与禁行区，从左上角向右和向下量" viewBox="0 0 600 560">
        ${tracks.join("")}${pads.join("")}
        <g fill="#fff" font-size="35" text-anchor="middle"><text x="300" y="82">J1</text><text x="200" y="415">R1</text><text x="400" y="415">D1</text></g>
        <g id="zoneOverlay"></g></svg><figcaption>原路线 · 红框内禁行</figcaption></figure>
        <div><strong>从板框左上角量起（mm）</strong>
        <div class="zone-fields">${input.join("")}</div>
        <small>板宽 15.24，高 14.224。矩形四边不能贴边。最多四位小数。</small></div></div>
        <div id="zoneStatus" role="status" aria-live="polite"></div></div>`;
}
function readZone(){
    $("routeHint").textContent=routeHints[$("routeProfile").value]||"";
    if(!$("routeZone"))return;
    const custom=$("routeProfile").value==="custom";
    const submit=$("modal").querySelector('[data-action="route-example"]');
    submit.disabled=false;
    $("routeHint").hidden=custom;
    $("routeIntro").hidden=custom;
    $("routeZone").hidden=!custom;
    $("zoneOverlay").replaceChildren();
    $("zoneStatus").textContent="";
    if(!custom)return;
    const box={}, ticks={}, bad=new Set();
    // 在万分之一毫米的整数上比较边界，输入无效时不留下上一块矩形或可执行请求。
    for(const [key] of zoneFields){
        const field=$("zone-"+key), text=field.value;
        field.removeAttribute("aria-invalid");
        const match=/^([0-9]{1,2})(?:\.([0-9]{1,4}))?$/.exec(text);
        if(!match){bad.add(key);continue}
        ticks[key]=Number(match[1])*10000+Number((match[2]||"").padEnd(4,"0"));
        if(ticks[key]<=0)bad.add(key);
        box[key]=text;
    }
    let message="四项都要填写大于零的毫米数，最多四位小数。";
    if(!bad.size){
        if(ticks.x+ticks.width>=152400)bad.add("x").add("width");
        if(ticks.y+ticks.height>=142240)bad.add("y").add("height");
        message="请将矩形移入板内。距左加宽要小于 15.24，距上加高要小于 14.224 mm。";
    }
    $("zoneStatus").classList.toggle("invalid",!!bad.size);
    if(bad.size){
        for(const key of bad)$("zone-"+key).setAttribute("aria-invalid","true");
        $("zoneStatus").textContent=message;
        submit.disabled=true;
        return;
    }
    const {margin_mil:gap}=catalog.boards[outcome.result.current+"mA"];
    const [x,y,w,h]=zoneFields.map(([k])=>ticks[k]/254);
    $("zoneOverlay").innerHTML=`<path d="M0 ${y}H${x}V0" stroke="#fff" stroke-dasharray="10 8" stroke-width="3" fill="none"/>
        <rect x="${x-gap}" y="${y-gap}" width="${w+2*gap}" height="${h+2*gap}" rx="${gap}" fill="none" stroke="#fff" stroke-width="3" stroke-dasharray="5 5"/>
        <rect x="${x}" y="${y}" width="${w}" height="${h}" stroke="#ff8792" stroke-width="5" fill="#ee4559" fill-opacity=".6"/>`;
    $("zoneStatus").textContent=`白色虚框标出中心线退让范围。所需间距约 ${(gap*.0254).toFixed(6)} mm（半线宽加线间距）。`;
    return box;
}
function tryRouting(previous){
    if(current!=="led"||![2,4].includes(outcome?.result?.current))return;
    dialog("试布线 · "+outcome.result.current+" mA 指示板",`<p id="routeIntro">比较教学底板的原路线和新路线，看看线长变了多少。</p>
        ${routingOptions(previous?"custom":"avoid",false)}${zonePanel(previous)}
        <div class="tip">本机试算，不调用在线模型，不创建工程。自定义禁区不会带入新工程。</div>
        <div class="row">${button("route-example","比较走线","primary")}${button("close","取消","lite")}</div>`);
    readZone();
    $("modal").scrollTop=0;
    if(previous)$("zone-x").focus();
}
function prepare(selected="template"){
    if(!["template","avoid","learned"].includes(selected))throw Error("自定义矩形只用于离线比较。");
    dialog("新建 EDA 工程",`<div class="tip" id="buildNotice">确认后将启动全离线专业版，创建独立底稿并在副本中绘制。不会修改已有工程。</div><p>${esc(draft.text)}</p>${metrics(outcome.result)}
        ${routingOptions(selected,true)}
        ${selection("eda","专业版程序","选择官方 lceda-pro.exe")}${selection("projects","全离线默认工程目录","请与专业版设置中的目录一致")}
        <div class="tip">请预留数分钟，期间不要编辑这份新板。完成后点“在 EDA 中编辑”打开独立编辑副本。</div>
        <div class="row">${button("build","确认新建并写入副本","primary","",state.eda&&state.projects?"":"disabled")}${button("close","取消","lite")}</div>`);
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
function whenTask(id){
    const k=/^(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d)(\d\d)-[0-9a-f]{10}$/.exec(id||"");
    return k?`${k[1]}-${k[2]}-${k[3]}  ${k[4]}:${k[5]}:${k[6]}`:"本次";
}
function taskFields(rows,saved,query){
    const term=query.trim().toLowerCase();
    return rows.map((r,i)=>{
        const d=saved?r:r.result,ctx=d?.title||r.context,when=whenTask(r.id),label=d?resultStatus(d):"已停止";
        const headline=d?.heading||r.error;
        if(![ctx,headline,when,label,r.id,d?.scope].join(" ").toLowerCase().includes(term))return "";
        return `<div class="field"><div><small>${esc(when)}　${esc(ctx)}</small>
          <h3><span class="status ${d?.verdict||"stop"}">${label}</span> ${esc(headline)}</h3></div>
          ${button(saved?"previous":"history",saved?"摘要":"查看","lite",i)}</div>`;
    }).join("")||`<p>${term?"没有匹配的任务，试试案例名称或日期。":saved?"还没有可读取的历史摘要。":"本次还没有任务。可以先运行任意教学案例。"}</p>`;
}
function refreshLog(value){
    $("recentNow").innerHTML=taskFields(historyRows,false,value);
    $("recentPast").innerHTML=taskFields(previous,true,value);
}
function logPage(){
    $("content").innerHTML=`<div class="page-title"><div><h1>任务记录</h1><p>按案例或日期找回结果。记录与工程副本只在这台电脑上。</p></div>${button("open",I("folder","所有记录"),"lite","root")}</div>
    <label class="search">${icon("search")}<input type="search" id="filter" aria-label="筛选任务" placeholder="搜索主控、指示灯、日期或结果"></label>
    <section class="card block"><h2>本次运行</h2><div class="records" id="recentNow"></div></section>
    <section class="card block"><h2>以前的任务</h2>
    <p>最多显示最近 30 份完整摘要。缺少回执的任务请到“所有记录”核查，避免重复新建工程。</p>
    <div class="records" id="recentPast"></div></section>
    <p class="source">${esc(state.root)}<br>记录可能包含个人工程，分享前请核对内容。</p>`;
    refreshLog("");
}
function archiveUnavailable(){
    if(current==="log")$("recentPast").textContent="无法读取历史摘要，可从“所有记录”核对原始文件。";
}
async function loadPrevious(){
    const r=await send("recent");
    if(!r.ok||!Array.isArray(r.rows)){archiveUnavailable();return}
    previous=r.rows;
    if(current==="log")refreshLog($("filter").value);
}
function previousDialog(row){
    dialog("历史摘要　"+row.title,`<p>${esc(whenTask(row.id))}　来自本机旧记录，本次未复算。</p>`+
        summary({result:row})+metrics(row)+`<p>完整报告位于记录目录的 report.html。新建工程的可编辑副本位于 editable 文件夹。</p>
        <div class="row">${button("open",I("folder","记录目录"),"lite","archived",`data-id="${esc(row.id)}"`)}</div>`);
}

function modelDialog(){
    const q=question();
    if(!q){
        dialog("使用模型提案","<p>主控、四层参考地、断线和预设 2 mA 指示板都提供标准公开题。请先进入相应案例，再点右上角的模型提案。</p><div class='tip'>多层板和改写后的设计需求只在本机计算。私人文件不会交给模型。</div>");
        return;
    }
    dialog("模型提案 · "+q,`<p>默认复核 GPT-6.3 Astra 的历史首答。模型只提方案，本机检查权限和工程条件。本轮不会写入工程。</p>
        <p>切换来源只影响这一次。要比较已保存的回答，点左侧“双模型对照”。</p>
        <h3>本次公开题</h3>
        <pre id="prompt">${esc(catalog.prompts[q])}</pre>
        ${q==="M01"?`<p>公开题固定为 220 mil，本轮工具按本机上限 ${esc(draft.cap)} mil 收紧范围。</p>`:""}
        <div class="row">${button("copy",I("copy","复制公开题"),"lite")}<small id="copyState">可在自己的模型中提问，再粘贴回复</small></div>
        <label for="source" class="sub">本轮来源</label>
        <select id="source">
            <optgroup label="离线复核 · 无需密钥">
                <option value="astra">主提案 · GPT-6.3 Astra 历史首答</option>
                <option value="recorded">辅助复核 · 早期 Codex / GPT-6</option>
                <option value="paste">辅助复核 · 手动粘贴模型 JSON</option>
            </optgroup>
            <optgroup label="在线单次调用 · 需授权，可能收费">
                <option value="openai">主提案 · OpenAI API · gpt-6.3-astra</option>
                </optgroup>
            <optgroup label="辅助复核 · 在线单次调用，可能收费">
                <option value="qwen">通义千问 · qwen-plus（百炼北京）</option>
                <option value="glm">智谱 · glm-4.7</option>
                <option value="deepseek">DeepSeek · deepseek-flash</option>
                <option value="gemini">Google · gemini-3.5-flash-lite</option>
            </optgroup>
        </select>
        <textarea hidden spellcheck="false" id="reply" rows="4" maxlength="2048" placeholder="只粘贴模型返回的单个 JSON 对象"></textarea>
        <p id="privacy"></p><div class="row">${button("agent","复核并分析","primary","","id='agent'")}${button("close","取消","lite")}</div>`);
    sourceChanged();
}
function sourceChanged(){
    const source=$("source").value;
    $("reply").hidden=source!=="paste";
    $("privacy").textContent=({astra:"本机读取这道题的历史首答。无需密钥，本次不联网。",recorded:"用早期提案对照 Astra 历史首答。无需密钥，本次不联网。",paste:"用粘贴的回复对照 Astra 历史首答。请勿粘贴密钥或工程。"})
        [source]||(source==="openai"?"向 Astra 请求本次主提案。":"用本次回复对照 Astra 历史首答。")+"仅发送上方公开题。下一步在本机窗口输入单次密钥并确认，服务商可能收费。失败将停止，不改用其他来源。";
    $("agent").textContent=["astra","recorded","paste"].includes(source)?"复核并分析":"继续并授权";
}
function help(){
    dialog("使用指南",`<p>${button("handbook",I("help","打开图文使用手册"),"lite")}　22 页 · 可打印　${button("experience","查看实机案例","lite")}</p><h3>已有工程怎么布线</h3><p>打开「我的工程 → 试用 F3 断线样板」练习。实际操作选择已关闭的副本，点「预览自动布线」。核对网络和新增线段后，另行确认「在新副本布线」。</p><h3>第一次使用，点“跟着做”</h3><p>五个案例都有练习步骤，也可以直接改条件再分析。切换案例会保留本次输入。点“重置”可恢复示例。</p><ol>
        <li>用 220 mil 运行分析，记录 C1 两端走线的长度。mil 是千分之一英寸。</li>
        <li>把上限切换为 165 mil，再算一次。点“对照原板”，观察 C1 和两个末段。</li>
        <li>勾选锁定 C1，点“检查锁定保护”，验证软件拒绝移动。</li></ol>
        <h3>怎么看图和报告</h3><p>点焊盘或走线高亮同一网络，再点取消，也可在图下选择。滚轮或双击放大，拖动平移。图中右下角最右按钮打开大图，按 Esc 返回。交互图按工程读数绘制，标注和边框用于定位。EDA 原图来自编辑器导出。DRC 是设计规则检查。</p>
        <p>“运行分析”用你当前的参数。“一键验收”单独复算内置样板，包含六组核心检查和四组多层对照。教学模式无需密钥。</p>
        <h3>做独立练习</h3><p>点顶栏「信号与电源练习」，切换传输线、射频反射和电源去耦。网页只演算教学参数，未读取当前工程。可将三页参数保存到本机，或打印当前页。</p><h3>为什么有些提案被拒绝</h3><p>到“双模型对照”点“本机复核”。早期提案曾给只读任务添加改线权限。点开 M03，看检查看的是哪个网络，允许改动的又有哪些。</p><h3>找回结果</h3><p>“练习对照”比较本次各预设的最近一条结论。“任务记录”可搜索旧摘要，点“记录目录”可找回报告。自定义主控位移仅 220、165 mil 有实机重开数据。</p><h3>核对改版</h3><p>「版本对比」可以选同一块板的改前、改后副本，或直接选「对比样板」。点「查看差异图表」可切换两版，在图内点网络或搜索位号。</p><h3>量测单板</h3><p>「我的工程」里试读断线样板或检查工程副本，再点「量测走线」。选择网名和两个焊盘，可填长度、线宽与跨层过孔限制，打印或保存当前记录。</p><h3>使用实际工程</h3><p>在“我的工程”中检测专业版，选择已关闭的目录工程副本。新建指示灯板请使用全离线模式和本机元件库。完成后点“在 EDA 中编辑”，也可从“工程目录”中打开 .eprj3。记录和工程副本仅供本人保管。</p>
        <div class="tip">本工具用于工程教学。几何检查不能代替电气仿真和实物验证，请勿直接用于量产。</div>
        <small>智绘 PCB · Windows x64 · #嘉立创EDA AI生态热身赛</small>`);
}
function changed(){
    outcome=null;compare=false;layer="vector";focus="";
}
async function perform(op,data={},id=""){
    if(op==="case"&&!checkInput()){
        ($("cap")||$("request")).focus();return;
    }
    const real=["doctor","inspect","build","edit","revision","wire-plan","wire-apply"].includes(op), started=Date.now();
    $("stage").textContent=op==="train-local"?"正在本机训练并验证候选参数":real?"准备本机 EDA 任务":"正在复核输入和工程记录";
    $("patience").textContent=real?"实机任务可能需要几分钟。请勿重复操作。":op==="verify"?"只复算内置样板，独立于当前参数及个人工程。完成后自动打开结果。":"请稍候，完成后自动显示结果。";
    $("elapsed").textContent="0 秒";
    const clock=setInterval(()=>$("elapsed").textContent=Math.floor((Date.now()-started)/1000)+" 秒",1000);
    $("waiting").showModal();
    let row;
    try{row=await send(op,{data,id})}finally{clearInterval(clock);$("waiting").close()}
    if(row.cancelled){
        if(op==="wire-apply"){
            const plan=historyRows.find(r=>r.id===id);
            if(plan)resultDialog(plan);
        }
        notify("已取消本次操作");return;
    }
    if(op==="wire-plan"||op==="wire-apply")wireReady=row.wire_ready?row.id:"";
    row.context=op==="case"?actTitle()[2]:({"train-local":"本机训练","wire-plan":"预览自动布线","wire-apply":"新副本布线","wire-example":"F3 自动布线","route-example":"试布线",revision:"版本对比","revision-example":"版本对比样板",verify:"一键验收",pairs:"双模型对照",doctor:"检测环境","pin-example":"断线板试读","path-example":"量测样板",inspect:"只读检查",build:"生成指示板",edit:"打开编辑副本"})[op];
    if(op==="wire-example"){
        const sample=data.challenge||(data.detour?"single":"direct");
        row.wireSample={sample,assist:data.assist};
        row.context+=" · "+wireSamples[sample][0];
    }
    if(op==="route-example"&&data.routing==="custom")row.zoneRequest=data;
    historyRows.unshift(row);
    if(op==="case"){
        outcome=row;compare=false;layer="vector";focus="";
        recordPractice(data,row);
        paint();showResult();
        const body=$("body"),work=document.querySelector(".work");
        const top=work.getBoundingClientRect().top-body.getBoundingClientRect().top+body.scrollTop;
        const bottom=$("result").getBoundingClientRect().bottom-body.getBoundingClientRect().bottom+body.scrollTop;
        body.scrollTop=innerWidth<=750 ? bottom+8 : Math.max(0,Math.min(top-5,bottom+7));
    }else{
        if(op==="pairs"){pairRow=row;pairsPage();return}
        if(current==="log")logPage();
        resultDialog(row);
    }
}
function caseArgs(mode=question()?"astra":"recorded",reply=""){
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
    case "reset":go(current,true);break;
    case "practice":practiceDialog();break;
    case "pairs":await perform("pairs");break;
    case "carry":case "replace-case":await carryPair(v,a==="replace-case");break;
    case "try":await tryPreset(v);break;
    case "previous":previousDialog(previous[+v]);break;
    case "cap":changed();draft.cap=+v;renderCase();break;
    case "current":changed();draft.text=textLED(+v);redraw();break;
    case "variant":changed();draft.variant=v;renderCase();break;
    case "layer":layer=v;inspector.reset();paint();break;
    case "compare":compare=!compare;paint();break;
    case "plus":inspector.zoom(1.3);break;
    case "minus":inspector.zoom(1/1.3);break;
    case "fit":inspector.reset();break;
    case "expand":toggleViewer();break;
    case "training":trainingDialog();break;
    case "train-local":$("modal").close();await perform(a);break;
    case "wire-demo":wireDemo(v?historyRows.find(row=>row.id===v)?.wireSample:null);break;
    case "wire-example":{
        const data=wireExampleData($("wireChallenge").value,$("sampleAssist").checked);
        $("modal").close();await perform(a,data);break;
    }
    case "wire-add":
        if(wireBoxes.length<4){
            wireChanged();wireBoxes.push(["","","",""]);drawWireBoxes();
            $("wireRows").lastElementChild.querySelector("input").focus();
        }
        break;
    case "wire-remove":
        wireChanged();wireBoxes.splice(+v,1);drawWireBoxes();$("wireAdd").focus();break;
    case "wire-plan":{
        const boxes=validateWireBoxes();
        if(!boxes){$("wireAdvanced").open=true;break}
        if(!state.project||!state.eda){
            dialog("准备自动布线",`<p>${!state.project?"请先在「已有工程」选择已关闭的 .eprj3 副本。":"请先在「本机 EDA 环境」选择专业版程序。"}</p>
                <div class="row">${button("wire-demo","试用 F3 断线样板","primary")}${button("close","返回选择","lite")}</div>`);
        }else await perform(a,{assist:$("wireAssist").checked,...(boxes.length?{obstacles:boxes}:{})});
        break;
    }
    case "wire-apply":
        if(!v||wireReady!==v)throw Error("请先重新预览所选工程。");
        $("modal").close();await perform(a,{},v);break;
    case "run":await perform("case",caseArgs());break;
    case "model":
        if(actTitle()&&!checkInput()){($("cap")||$("request")).focus();return}
        modelDialog();break;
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
    case "revision":
    case "revision-example":
        if(revisionInput()){
            const request={min_width:revisionWidth.trim(),only_parts:revisionPlan.trim()};
            if(a==="revision-example")request.example=revisionSample;
            else request.reason=revisionReason.trim();
            await perform(a,request);
        }
        break;
    case "path-example":await perform(a,{example:$("pathSample").value});break;
    case "verify":case "doctor":case "inspect":case "pin-example":await perform(a);break;
    case "try-route":tryRouting();break;
    case "route-example":{
        const routing=$("routeProfile").value;
        const payload={text:draft.text,routing};
        if(routing==="custom"){
            payload.rectangle=readZone();
            if(!payload.rectangle)return;
        }
        $("modal").close();await perform(a,payload);break;
    }
    case "zone-adjust":{
        const req=historyRows.find(r=>r.id===v)?.zoneRequest;
        if(req&&req.text===draft.text)tryRouting(req.rectangle);
        break;
    }
    case "zone-copy":{
        const copied=await send("copy",{text:$("zoneCommand").textContent});
        el.textContent=copied.copied?"已复制离线试算命令":"请选中命令手动复制";break;
    }
    case "prepare":prepare();break;
    case "editor":$("modal").close();await perform("edit",{},v);break;
    case "build":{
        const routing=$("routeProfile").value;
        if(!["template","avoid","learned"].includes(routing))throw Error("请返回新建窗口选择已登记的布线方式。");
        $("modal").close();await perform(a,{text:draft.text,routing});break;
    }
    case "choose":{
        const response=await send("choose",{kind:v});
        if(response.ok){
            if(state.project&&state.project!==response.state.project){wireBoxes=[];wireAssist=false}
            state=response.state;
            if(!state.wire_ready)wireReady="";
            if(current==="led")prepare($("routeProfile")?.value||"template");
            else if(current==="versions")revisionPage();
            else projectPage();
        }
        else dialog("选择文件",`<p>${esc(response.error)}</p>`);
        break;
    }
    case "answers":{
        const r=await send("answers");
        if(!r.ok)dialog("无法打开新版同题记录",`<p>${esc(r.error)}</p>`);
        break;
    }
    case "lab":{
        const r=await send("lab");
        if(!r.ok)dialog("无法打开信号与电源练习",`<p>${esc(r.error)}</p>`);
        else notify("已请求在浏览器打开独立练习，未读取工程。");
        break;
    }
    case "experience":{
        const r=await send("experience");
        if(!r.ok)dialog("无法打开实机案例",`<p>${esc(r.error)}</p>`);
        else notify("已请求打开离线实机案例，未连接编辑器。");
        break;
    }
    case "handbook":{
        const r=await send("handbook");
        if(!r.ok)dialog("无法打开手册",`<p>${esc(r.error)}</p>`);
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
        case "routeProfile":readZone();break;
        case "wireChallenge":$("wireLesson").textContent=wireSamples[e.target.value][1];break;
        case "wireAssist":wireChanged();wireAssist=e.target.checked;break;
        }
    });
    document.addEventListener("input",e=>{
        const {id,value}=e.target;
        if(e.target.closest("#wireRows")){wireChanged();validateWireBoxes();return}
        if(id.startsWith("zone-")){readZone();return}
        if(id==="search"){search(value);return}
        if(id==="filter"){refreshLog(value);return}
        if(id!=="request"&&id!=="cap")return;
        changed();
        if(id==="request")draft.text=value;
        else draft.cap=Number(value);
        document.querySelectorAll("#inputs .segment button").forEach(b=>b.classList.toggle("picked",
            id==="request"?value===textLED(+b.dataset.value):draft.cap===+b.dataset.value));
        common();paint();showResult();
    });
    document.addEventListener("keydown",e=>{
        if(e.key==="Escape"&&$("viewer")?.classList.contains("large-view")){toggleViewer();return}
        if(e.key==="Enter"&&!e.isComposing&&!pending&&!$("modal").open&&!$("waiting").open
            &&(e.target.id==="cap"||e.target.id==="request"&&e.ctrlKey)){
            e.preventDefault();$("run").click();
        }
    });
    go("mcu");document.documentElement.dataset.ready="true";
}
start().catch(e=>{$("content").textContent="启动未完成。"+e.message;document.documentElement.dataset.ready="failed"});
