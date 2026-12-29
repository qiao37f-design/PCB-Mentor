const $=id=>document.getElementById(id);
const nets=snapshot.nets;
const value=(id,text)=>$(id).textContent=text;
const label=p=>p.ref+" · "+p.pin;
const num=(x,places=6)=>Number(x.toFixed(places)).toString();
// 小于 0.0000001 的合法线宽也按普通小数回填，避免重置时变成不接受的科学计数法。
const widthText=x=>x.toFixed(8).replace(/0+$/,"").replace(/\.$/,"");
const pt=p=>"("+num(p.x*.0254)+", "+num(p.y*.0254)+")";
const option=(select,text,key)=>select.add(new Option(text,String(key)));
const names={length:"长度上限",width:"最小线宽",vias:"跨层过孔上限"};
const fields=Object.keys(names);
let net=null,reading=null,focused=-1;
const byQuery=nets.map(g=>[g.name,...g.pins.map(p=>p.ref)].join("\n").toLowerCase());

function inputLimits(){
    const limits={},errors=[];
    for(const k of fields){
        const s=$(k).value.trim();
        const mm=k==="width"?/^(?:[0-9]{1,6}(?:\.[0-9]{1,8})?|\.[0-9]{1,8})$/:/^(?:[0-9]{1,6}(?:\.[0-9]{1,6})?|\.[0-9]{1,6})$/;
        const valid=!s||(k==="vias"?/^[0-9]{1,6}$/.test(s):mm.test(s)&&Number(s)>0);
        $(k).setAttribute("aria-invalid",String(!valid));
        if(!valid)errors.push(names[k]);
        limits[k]=s?Number(s):null;
    }
    $("invalid").hidden=!errors.length;
    value("invalid",errors.length?errors.join("、")+"格式有误。毫米数填正数，长度最多六位小数，线宽最多八位。孔数填非负整数。":"");
    return errors.length?null:limits;
}
function chooseNet(preferred,a,b){
    const q=$("search").value.trim().toLowerCase();
    $("net").replaceChildren();
    for(let i=0;i<nets.length;i++){
        if(!byQuery[i].includes(q))continue;
        const g=nets[i];
        option($("net"),g.name+"　·　"+g.pins.length+" 个焊盘"+(g.issues.length?"　有违规":""),i);
    }
    const sel=$("net");
    if([...sel.options].some(o=>o.value===String(preferred)))sel.value=String(preferred);
    value("counter","显示 "+sel.length+" / "+nets.length+" 个网络");
    sel.disabled=!sel.length;
    if(a===undefined&&net&&sel.value!==""&&nets[Number(sel.value)]===net){
        a=$("from").selectedIndex;
        b=$("to").selectedIndex;
    }
    choosePair(a,b);
}
function choosePair(a,b){
    net=$("net").value===""?null:nets[Number($("net").value)];
    for(const k of ["from","to"]){
        const sel=$(k);
        sel.replaceChildren();
        if(net)net.pins.forEach((p,i)=>option(sel,label(p)+(p.state==="same"?"":"　待核对"),i));
        sel.disabled=sel.length<2;
    }
    $("swap").disabled=$("from").disabled;
    $("from").selectedIndex=a??0;
    $("to").selectedIndex=b??$("to").length-1;
    refresh();
}
function reset(){
    $("search").value="";
    for(const k of fields){
        const x=snapshot.limits[k];
        $(k).value=x===null?"":k==="width"?widthText(x):x;
    }
    chooseNet(...(snapshot.initial||[]));
}
function walk(adj,start){
    const queue=[start],prev=new Map([[start,null]]);
    for(let head=0;head<queue.length;head++){
        const u=queue[head];
        for(const [v,k] of adj[u])if(!prev.has(v)){
            prev.set(v,[u,k]);
            queue.push(v);
        }
    }
    return prev;
}
function nearest(nodes,adj,first,second){
    const right=walk(adj,second);
    if(first.size*right.size>1e5)return null;
    const ordered=m=>[...m.keys()].sort((a,b)=>a-b);
    const dest=ordered(right);
    let best=null;
    for(const a of ordered(first))for(const b of dest){
        const u=nodes[a],v=nodes[b];
        if(u.layer!==null&&v.layer!==null&&u.layer!==v.layer)continue;
        const distance=Math.round(Math.hypot(u.x-v.x,u.y-v.y)*25400);
        if(!distance)return null;
        if(!best||distance<best.distance)best={a,b,distance};
    }
    return best;
}
function solve(g,a,b,limits){
    const {nodes,pins,edges,issues,reasons}=g;
    const r={net:g.name,kind:"unknown",status:issues.length?"stop":"review",limits,over:[],steps:[],
        length_mm:null,minimum_mm:null,via_count:null,changes:null,branches:null,hint:null,reasons,issues};
    if(a<0||b<0||a===b||g.limited)return r;
    const endpoints=[pins[a],pins[b]];
    r.endpoints=endpoints;
    if(endpoints.some(p=>p.state!=="same")){
        if(endpoints.some(p=>p.state==="different"))r.status="stop";
        r.kind="pin";
        return r;
    }
    const u=pins[a].node,v=pins[b].node;
    if(u===v){r.kind="coincident";return r}
    const adj=nodes.map(()=>[]);
    edges.forEach((edge,k)=>{
        adj[edge.a].push([edge.b,k]);
        adj[edge.b].push([edge.a,k]);
    });
    const prev=walk(adj,u);
    if(!prev.has(v)){
        r.kind="missing";
        r.hint=nearest(nodes,adj,prev,v);
        return r;
    }
    const vertices=[v],steps=[];
    let here=v;
    while(here!==u){
        const [last,k]=prev.get(here);
        if(!edges[k].bridge){r.kind="ambiguous";return r}
        vertices.push(last);
        steps.push(k);
        here=last;
    }
    r.steps=steps.reverse();
    r.vertices=vertices.reverse();
    r.kind="unique";
    const path=steps.map(i=>edges[i]);
    r.length_mm=Number((path.reduce((x,e)=>x+BigInt(e.length_pm),0n)+500n)/1000n)/1e6;
    r.minimum_mm=path.every(e=>e.width!==null)?Math.min(...path.map(e=>e.width)):null;
    r.via_count=0;
    r.changes=0;
    r.branches=vertices.filter(i=>nodes[i].degree>2).length;
    for(let i=1;i<path.length;i++){
        if(path[i].layer!==path[i-1].layer){
            r.changes++;
            if(nodes[vertices[i]].kind==="via")r.via_count++;
        }
    }
    for(const [p,e] of [[pins[a],path[0]],[pins[b],path.at(-1)]]){
        if(p.layer!==null&&p.layer!==e.layer){
            r.changes++;
            if(nodes[p.node].kind==="via")r.via_count++;
        }
    }
    const knownWidth=Math.min(...path.filter(e=>e.width!==null).map(e=>e.width));
    for(const [k,v] of [["length",r.length_mm],["width",knownWidth],["vias",r.via_count]]){
        if(v!==null&&limits[k]!==null&&(k==="width"?v<limits[k]:v>limits[k]))r.over.push(k);
    }
    if(r.over.length)r.status="stop";
    else if(!issues.length&&!reasons.length)r.status="info";
    return r;
}

function explain(r){
    const k=r.kind;
    let main="",detail="";
    if(k==="missing"){
        main="两端之间没有找到完整的直线中心线";
        detail=r.hint?"橙色虚线标出两侧已读顶点的最近位置。顶点间直线距离 "+num(r.hint.distance/1e6)+" mm。线宽和焊盘外缘未计入，不能当作铜边间隙。":
            "请回到编辑器检查换层、弧线、焊盘边缘、铜面和原生报错。";
    }else if(k==="pin"){
        main="两端的原理图与焊盘对应关系需核实";
        detail="请先核对端子编号、同号焊盘和网名，再判断走线。";
    }else if(k==="ambiguous"){
        main="两端间存在多条路线";
        detail="环路或重叠线可产生多种读数。请缩小到不含歧义的两端，未取最短路径作结论。";
    }else if(k==="coincident"){
        main="两端落在同一读数点";
        detail="请查重叠焊盘、叠放器件和孔结构，不能据此报告零长度。";
    }else if(k==="unique"){
        main=r.over.length?"选中路径超出本次条件":r.status==="info"?"找到一条可复核的中心线路径":"找到一条中心线路径，仍需回图确认";
        detail=r.over.length?"不满足 "+r.over.map(k=>names[k]).join("、")+"。请核对本次输入、层序和实际工艺。":
            r.steps.length+" 段直线，路径经过 "+r.branches+" 个分支点。未把旁支加入长度，也未计入过孔纵深。";
    }else{
        main=net.limited?"当前网络规模超出量测范围":"请选择两个不同的焊盘";
        detail=net.pins.length<2?"本网络没有两个可选的器件焊盘，可换一个网络。":"没有足够依据时不提供数值。";
    }
    if(r.issues.length)main="原生违规 "+r.issues.length+" 条　·　"+main;
    $("summary").dataset.status=r.status;
    value("headline",main);
    value("detail",detail);
    const notes=[...r.issues,...r.reasons];
    if(r.kind==="unique"&&r.minimum_mm===null&&r.limits.width!==null)notes.push("部分宽度缺失，已知窄段仍计入超限。请逐段复核最小线宽。");
    if(snapshot.drc>r.issues.length)notes.push("整板共 "+snapshot.drc+" 条 PCB 违规，当前网络仅列可明确关联的明细。");
    if(r.kind==="missing")notes.push("中心线未接上不能单独证明物理断线。请查看编辑器中的原生违规和实际铜连接。");
    if(r.changes)notes.push("换层次数包括多层焊盘换层。跨层过孔数只统计在通孔处发生的换层。");
    if(!notes.length&&r.kind==="unique")notes.push("可见直线满足唯一性检查。请独立复核原理图、铜连接、约束来源与实际制造文件。");
    if(!notes.length)notes.push("当前条件无法得到唯一读数，请核实所选端点和网络。");
    $("notes").replaceChildren();
    for(const t of notes){
        const x=document.createElement("li");x.textContent=t;$("notes").append(x);
    }
}

function html(tag,s,parent){
    const el=document.createElement(tag);
    el.textContent=s;
    parent.append(el);
    return el;
}
function draw(){
    const svg=$("map");
    svg.replaceChildren();
    if(!net||!reading||net.limited)return;
    const {nodes,pins,edges}=net,r=reading;
    const a=$("from").selectedIndex,b=$("to").selectedIndex;
    const w=svg.clientWidth,h=svg.clientHeight;
    if(!w||!h||!nodes.length)return;
    const selected=new Set(r.steps);
    svg.setAttribute("viewBox","0 0 "+w+" "+h);
    function shape(name,attrs,parent=svg){
        const e=document.createElementNS("http://www.w3.org/2000/svg",name);
        for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);
        parent.append(e);
        return e;
    }
    // 用同一比例保留转角，所有图层从顶面观察。屏幕纵坐标朝下。
    let x1=Infinity,y1=Infinity,x2=-Infinity,y2=-Infinity;
    for(const p of nodes){
        x1=Math.min(x1,p.x);x2=Math.max(x2,p.x);
        y1=Math.min(y1,p.y);y2=Math.max(y2,p.y);
    }
    const scale=Math.min((w-54)/Math.max(x2-x1,1e-9),(h-68)/Math.max(y2-y1,1e-9));
    const xy=nodes.map(p=>({x:w/2+(p.x-(x1+x2)/2)*scale,y:h/2-(p.y-(y1+y2)/2)*scale}));
    function line(edge,color,size,dash="none"){
        const s=xy[edge.a],t=xy[edge.b];
        shape("line",{x1:s.x,y1:s.y,x2:t.x,y2:t.y,stroke:color,
            "stroke-width":size,"stroke-linecap":"round","stroke-dasharray":dash});
    }
    edges.forEach((e,i)=>{if(!selected.has(i))line(e,"#92aab9",3)});
    let alt=false;
    r.steps.forEach((k,i)=>{
        const e=edges[k];
        if(i&&e.layer!==edges[r.steps[i-1]].layer)alt=!alt;
        line(e,alt?"#bb6112":"#008474",5);
    });
    if(focused>=0)line(edges[r.steps[focused]],"#ea6720",8);
    if(r.hint){
        line(r.hint,"#b65400",3,"6 7");
        for(const i of [r.hint.a,r.hint.b]){
            shape("circle",{cx:xy[i].x,cy:xy[i].y,r:10,fill:"none",stroke:"#b65400","stroke-width":2});
        }
    }
    nodes.forEach((p,i)=>{
        if(p.kind==="via")shape("circle",{cx:xy[i].x,cy:xy[i].y,r:5,fill:"white",stroke:"#6149a2","stroke-width":3});
    });
    function pad(i){
        if(i<0)return;
        const p=pins[i],{x,y}=xy[p.node],main=i===a||i===b;
        const group=shape("g",{class:"pad"});
        shape("title",{},group).textContent=label(p)+" "+pt(nodes[p.node])+" mm";
        shape("circle",{cx:x,cy:y,r:main?7:5,fill:main?"#11374b":"white",
            stroke:main?"white":"#305a72","stroke-width":2},group);
        if(main){
            const caption=shape("text",{x,y:y+(i===a?-14:24),
                "text-anchor":x<w*.35?"start":x>w*.65?"end":"middle"},group);
            caption.textContent=(i===a?"起 ":"终 ")+label(p);
            if(caption.getComputedTextLength()>w*.32)caption.textContent=i===a?"起":"终";
        }
        group.onclick=()=>{
            if(i===a)return;
            $("to").selectedIndex=i;
            refresh();
        };
    }
    pins.forEach((p,i)=>{if(i!==a&&i!==b)pad(i)});
    pad(a);if(a!==b)pad(b);
}

function steps(r){
    const cols=[...document.querySelectorAll("th")].map(t=>t.textContent);
    const body=document.querySelector("tbody");
    body.replaceChildren();
    $("details").hidden=!r?.steps.length;
    if(!r)return;
    r.steps.forEach((k,i)=>{
        const edge=net.edges[k],p=net.nodes[r.vertices[i]],q=net.nodes[r.vertices[i+1]];
        const tags=[];
        if(!i){
            tags.push("起点");
            const l=r.endpoints[0].layer;
            if(l!==null&&l!==edge.layer)tags.push("起点换层");
        }
        const endLayer=r.endpoints[1].layer;
        if(i===r.steps.length-1&&endLayer!==null&&endLayer!==edge.layer)tags.push("终点换层");
        if(i&&net.edges[r.steps[i-1]].layer!==edge.layer)tags.push(p.kind==="via"?"过孔换层":"焊盘换层");
        if(p.degree>2)tags.push("分支");
        const tr=body.insertRow();
        const row=["",edge.layer,pt(p),pt(q),num(edge.length_pm/1e9),edge.width===null?"待确认":widthText(edge.width),tags.join(" · ")||"—"];
        row.forEach((t,j)=>{
            const td=tr.insertCell();td.dataset.col=cols[j];td.textContent=t;
            if(j)return;
            const button=html("button",i+1,td);
            button.onclick=()=>{
                if(focused>=0)body.rows[focused].classList.remove("active");
                focused=i;
                tr.classList.add("active");
                value("picked","第 "+(i+1)+" 段 · 图层 "+edge.layer+" · "+pt(p)+" → "+pt(q)+" mm");
                draw();
                $("map").scrollIntoView({block:"center"});
            };
        });
    });
}
function refresh(){
    const a=$("from").selectedIndex,b=$("to").selectedIndex,limits=inputLimits();
    focused=-1;
    reading=net&&limits?solve(net,a,b,limits):null;
    const r=reading;
    $("save").disabled=$("print").disabled=!r;
    const who=i=>i>=0?label(net.pins[i]):"未选";
    value("netTitle",net?net.name+"　"+who(a)+" → "+who(b):"没有匹配的网络");
    $("stats").replaceChildren();
    value("picked","");value("meta","");
    $("notes").replaceChildren();
    $("review").hidden=!r;
    $("map").hidden=!r||net.limited||!net.nodes.length;
    steps(r);draw();
    if(!r){
        $("summary").dataset.status="review";
        value("headline",!net?"没有匹配的网络":"请先修正量测条件");
        value("detail",!net?"试试其他网名、位号，或重置选择。":"检查标红的输入框。未保留上一次量测值。");
        return;
    }
    explain(r);
    for(const [title,x,unit,key] of [["平面长度",r.length_mm,"mm","length"],["最窄线宽",r.minimum_mm,"mm","width"],
        ["跨层过孔",r.via_count,"个","vias"],["换层次数",r.changes,"次",null]]){
        const card=html("div","",$("stats"));
        html("span",title,card);
        if(r.over.includes(key))card.className="over";
        const strong=html("strong",x===null?"—":key==="width"?widthText(x):num(x),card);
        if(x!==null)html("small",unit,strong);
    }
    if(r.hint)value("picked","定位 "+pt(net.nodes[r.hint.a])+" → "+pt(net.nodes[r.hint.b])+" mm");
    else if(r.endpoints)value("picked",r.endpoints.map(p=>pt(net.nodes[p.node])).join(" → ")+" mm");
    const checks=fields.filter(k=>limits[k]!==null).map(k=>names[k]+" "+(k==="width"?widthText(limits[k]):limits[k])+(k==="vias"?" 个":" mm"));
    value("meta","本次条件　"+(checks.join("　")||"未设限制")+"　·　全网 "+net.tracks+" 段原始直线");
}
function exportRecord(){
    if(!reading)return;
    // 只导出当前路径引用的读数，避免导出其它网络。
    const r=reading,ids=new Set([...r.vertices||[],...(r.endpoints||[]).map(p=>p.node)]);
    if(r.hint){ids.add(r.hint.a);ids.add(r.hint.b)}
    const record={schema:1,title:snapshot.title,scope:snapshot.scope,board_drc:snapshot.drc,reading:r,
        units:{x:"mil",y:"mil",length_pm:"pm",distance:"nm",width:"mm"},
        nodes:Object.fromEntries([...ids].map(i=>[i,net.nodes[i]])),
        edges:Object.fromEntries(r.steps.map(i=>[i,net.edges[i]]))};
    const a=document.createElement("a");
    a.href=URL.createObjectURL(new Blob([JSON.stringify(record,null,2)],{type:"application/json"}));
    a.download="走线量测.json";a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000);
}
value("title",snapshot.title+"　·　"+snapshot.layers.length+" 个可读铜层　·　整板违规 "+snapshot.drc+" 条");
$("search").oninput=()=>chooseNet($("net").value);
$("net").onchange=()=>choosePair();
$("from").onchange=$("to").onchange=refresh;
for(const k of fields)$(k).oninput=refresh;
$("restore").onclick=reset;
$("swap").onclick=()=>{
    const a=$("from").selectedIndex;
    $("from").selectedIndex=$("to").selectedIndex;
    $("to").selectedIndex=a;
    refresh();
};
$("save").onclick=exportRecord;
$("print").onclick=()=>window.print();
new ResizeObserver(draw).observe($("map"));
window.addEventListener("beforeprint",draw);
reset();
