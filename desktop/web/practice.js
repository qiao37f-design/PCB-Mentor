"use strict";

// 步骤只描述允许切换的示例。对照表从本次回执取值，不在前端预置测量结果。
const ORDER={
    mcu:["220","165","lock"], adc:["gap","continuous","unknown"],
    fault:["rejected","repair"], led:["2","4","1"], stack:["slot","patch","eight","six"]
};
const practiceLabels={
    mcu:{"220":"220 mil","165":"165 mil",lock:"锁定 C1"},
    adc:{gap:"存在缺口",continuous:"连续铜面",unknown:"缺少铜图"},
    fault:{rejected:"仅修一半",repair:"完整补线"},
    led:{"2":"2 mA","4":"4 mA","1":"1 mA"},
    stack:{slot:"八层开槽",patch:"八层补铜",eight:"八层板",six:"六层板"}
};
const promptsByCase={
    mcu:"比较两次移动的候选长度。锁定时检查移动和改线数量。",
    adc:"保持相同的 SCL 走线，分别看主干、尾段和缺少证据时的判断。",
    fault:"对照剩余的规则检查项和新增问题，判断哪种修复能保留。",
    led:"对照电流上限和电阻选型。所有练习只核算，不会新建工程。",
    stack:"先对照开槽和补铜后的两个缺口，再检查不同层数的样板。"
};
const practiceRows=Object.fromEntries(Object.keys(ORDER).map(name=>[name,{}]));
const statusLabel={ok:"已复核",stop:"已拦截",warn:"需检查",info:"待复核"};
function trainingKey(name,draft,ledText){
    const allowed=ORDER[name];
    if(!allowed)return "";
    if(name==="led")return allowed.find(n=>draft.text===ledText(+n))||"";
    const key=name==="mcu"?(draft.locked?"lock":String(draft.cap)):draft.variant;
    return allowed.includes(key)?key:"";
}
function trainingState(name,draft,ledText,rows){
    const order=ORDER[name]||[],key=trainingKey(name,draft,ledText);
    const finished=order.filter(k=>rows[k]).length;
    const next=key&&!rows[key]?key:order.find(k=>!rows[k])||"";
    return {key,finished,total:order.length,next};
}
function progressForCase(){
    return trainingState(current,draft,textLED,practiceRows[current]);
}
function recordPractice(data,row){
    const k=trainingKey(data.case,data,textLED);
    if(!k)return;
    // 1 mA 无合适候选是工程结论。超时、模型拒答、格式错误均不能当成这个结论。
    const blocked=data.case==="led" && k==="1" && row.kind==="NoSuitableResistor";
    if(row.result||blocked)practiceRows[data.case][k]=row;
}
function practiceAction(row){
    const {key,next}=progressForCase();
    if(!row.result&&row.kind!=="NoSuitableResistor")
        return button("reset","恢复示例","lite");
    if(!key)return button("practice","看示例对照","lite");
    if(!next)return button("practice","看本轮对照","lesson-action");
    return button("try","试 "+practiceLabels[current][next]+icon("arrow"),"lesson-action",next,
        'title="切换至该条件，在本机运行一次教学复核"');
}
function compareTable(order,labels,rows,history){
    return `<ol class="practice-list">${order.map((key,n)=>{
        const row=rows[key],r=row?.result,index=history.indexOf(row);
        const data=r?r.metrics.map(pair=>pair.map(esc).join(" ")).join("　"):"";
        const label=r?statusLabel[r.verdict]:row?"已拦截":"还没运行";
        return `<li><div><strong>${n+1}　${esc(labels[key])}</strong>
          <span class="status ${r?.verdict||(row?"stop":"waiting")}">${label}</span>
          ${row?`<p>${esc(r?.heading||row.error)}</p>`:""}
          ${r?`<small>${data}</small>`:""}</div><div class="step-buttons">
          ${index>=0?button("history","详情","link",index):""}
          ${button("try",row?"再运行":"运行","lite",key)}</div></li>`;
    }).join("")}</ol>`;
}
function practiceDialog(){
    const {finished,total}=progressForCase();
    dialog(actTitle()[2]+"　练习对照",`<p>${esc(promptsByCase[current])}</p>
        <div class="practice-progress">本次已试 ${finished} / ${total}<progress value="${finished}" max="${total}"></progress></div>
        ${compareTable(ORDER[current],practiceLabels[current],practiceRows[current],historyRows)}
        <p>这里保留每个条件最近一次取得的结论。点“运行”会换成对应示例，在本机复核一次。不会联网或改板。</p>`);
}
async function tryPreset(k){
    if(!ORDER[current]?.includes(k))return;
    if($("modal").open)$("modal").close();
    if(current==="mcu"){draft.locked=k==="lock"; draft.cap=draft.locked?220:+k}
    else if(current==="led")draft.text=textLED(+k);
    else draft.variant=k;
    changed();redraw();
    await perform("case",caseArgs());
}

// 历史提案会再次提交给本地权限校验器。界面只发题号和厂商，不能传入任意权限。
const examplesForPair={M01:"mcu",M02:"mcu",M03:"adc",M04:"fault",M05:"led"};
let pairRow;
function proposalText(p){
    const parts=[p.action+" "+p.target,p.limit_mil?"位移上限 "+p.limit_mil+" mil":"不移动",
        "可改网络 "+(p.nets.join("、")||"无")];
    if(p.keep.length)parts.push("保护 "+p.keep.join("、"));
    return parts.map(esc).join("　");
}
function modelPage(data){
    const early=data.rows.filter(r=>!r.early.allowed);
    return `<div class="tip"><strong>拦截了哪些越权？</strong>早期 Gemini 提案把以下网络列为可修改对象。${early.map(r=>esc(r.key)+" 中的 "+r.early.nets.map(esc).join("、")).join("，")}。两题都只允许读取，工具拒绝了这两次请求。</div>
    <h2>查看原题与授权范围</h2><p>展开一题，选一家模型的同题提案，用内置默认条件复算。此操作不联网，也不写入 EDA。</p>
    ${data.rows.map((row,i)=>`<details class="pair" ${i===0?"open":""}><summary>
        <b>${esc(row.key)}</b>${esc(row.answers[0].action)}　${esc(row.answers[0].target||"需求不完整")}
        ${!row.early.allowed?'<span class="status warn">早期越权</span>':""}</summary>
        <p>${esc(row.text)}</p>${row.answers.map((p,j)=>`<div class="field">
        <div><strong>${esc(data.providers[j])}</strong><p>${proposalText(p)}</p></div>
        ${examplesForPair[row.key]?button("carry","带入案例","lite",row.key+"-"+j,'aria-label="用'+esc(data.providers[j])+'的'+esc(row.key)+'提案复算"'):'<span class="status info">先澄清</span>'}</div>`).join("")}</details>`).join("")}
    <p>采集时的程序版本 ${esc(data.version)}。Codex 已见过规则和样例。本页检查这些提案是否符合授权，不能据此推断陌生任务的准确率。</p>`;
}
function pairsPage(){
    const d=pairRow?.result;
    $("content").innerHTML=`<div class="page-title"><div><h1>双模型对照</h1>
        <p>「本机复核」和「带入案例」沿用早期存档，保留首次被拒绝的提案。</p></div>
        ${button("pairs",I("shield",d?"重新复核":"本机复核"),"primary")}</div>
        ${state.answers?`<div class="row">${button("answers","查看新版同题记录","lite")}<p>GPT-6.3 Astra 与 Gemini 在 3865325 的首答，仅供离线查看。</p></div>`:""}
        <section class="card block">${d?`<div class="columns"><div class="verdict">
        ${summary(pairRow)}</div>${metrics(d)}</div>${modelPage(d.experiment)}
        <div class="row">${links(pairRow)}</div>`:`${pairRow?summary(pairRow):""}
        <h2>模型提出建议，哪些操作可以执行？</h2>
        <p>点“本机复核”，查看六道题的原始要求、两个模型的回答及本机判定。可以带入案例验证，也可核对第一轮曾被拒绝的越权提案。</p>
        <div class="tip">全程读取随附记录，不需要密钥。本次不会联系模型或打开编辑器。</div>`}</section>`;
}
async function carryPair(value,confirmed=false){
    const [key,j]=value.split("-"),name=examplesForPair[key];
    if(!pairRow?.result||!name||!["0","1"].includes(j))return;
    const prior=pages.get(name);
    if(!confirmed && prior&&!trainingKey(name,prior.draft,textLED)){
        dialog("切换到内置示例",`<p>当前案例有自定义输入。带入模型提案会恢复该题的默认条件，已运行的任务记录仍然保留。</p>
            <div class="row">${button("replace-case","切换并复核","primary",value)}${button("close","保留输入","lite")}</div>`);
        return;
    }
    if($("modal").open)$("modal").close();
    go(name,true);
    if(key==="M02"){draft.locked=true;redraw()}
    if(question()!==key)throw Error("案例与公开题不匹配");
    await perform("case",caseArgs(j==="0"?"pair-openai":"pair-google"));
}
