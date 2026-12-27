"use strict";
const esc = s => String(s ?? "").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);

// 坐标、线宽、焊盘及过孔来自工程读数。轮廓框和注记只用于定位，不是封装或制造输出。
function drawBoard(b, focus, task, check, unknown) {
    const [x0,y0,x1,y1]=b.box, w=x1-x0, h=y1-y0, k=h/1500;
    const tag=task==="mcu", analog=task==="adc" || task==="stack";
    const font=Math.max(19,42*k), gold="#ffcc70", green="#4be1c2";
    const parts=[];
    function rect(x,y,width,height,fill,stroke="none",sw=1,r=0) {
        return `<rect x="${x}" y="${y}" width="${width}" height="${height}" rx="${r}" fill="${fill}" stroke="${stroke}" stroke-width="${sw}"/>`;
    }
    function line(a,v,width,color,dash="") {
        return `<path d="M${a[0]} ${-a[1]} L${v[0]} ${-v[1]}" fill="none" stroke="${color}" stroke-width="${width}" stroke-linecap="round" stroke-dasharray="${dash || 'none'}"/>`;
    }
    function circle(x,y,r,fill,stroke="none",sw=1) {
        return `<circle cx="${x}" cy="${y}" r="${r}" fill="${fill}" stroke="${stroke}" stroke-width="${sw}"/>`;
    }
    function label(x,y,t,s=font,c="#cee5e8",pos="middle"){
        return `<text x="${x}" y="${y}" fill="${c}" font-size="${s}" text-anchor="${pos}" font-weight="600" font-family="Consolas, Microsoft YaHei UI, monospace">${esc(t)}</text>`;
    }
    function group(net,title,draw){
        const dim=focus && net!==focus;
        parts.push(`<g data-net="${esc(net)}" opacity="${dim ? 0.23 : 1}"><title>${esc(title)}</title>${draw}</g>`);
    }
    function wire(n,l){
        if(focus===n) return "#ffd26b";
        if(l===2) return "#69a8ff";
        if(n==="SCL" || n==="BUS_B" || n==="LED_A") return gold;
        if(n==="VDD33" || n==="VCC" || n==="VPLUS") return "#ff8876";
        if(n==="GND") return green;
        return "#83b8ff";
    }
    function callout(x,y,text,c){
        let width=font*(1+text.length*.6), height=font*1.45;
        x=Math.min(x,x1-width-12); y=Math.min(y,-y0-height-12);
        parts.push(rect(x,y,width,height,c,"none",0,8*k),label(x+width/2,y+font*1.04,text,font*.92,"#112a39"));
    }
    const pad=h*.04;
    parts.push(`<svg role="img" aria-label="交互板图，单位 mil" xmlns="http://www.w3.org/2000/svg" viewBox="${x0-pad} ${-y1-pad} ${w+pad*2} ${h+pad*2}">`,
        rect(x0,-y1,w,h,"#122f39","#5e939b",4*k,2*k));
    if(!unknown) for(const [x,y,r,t] of b.areas) {
        parts.push(rect(x,-t,r-x,t-y,"#16474b","#226064",1.5*k));
    }
    for (const c of b.parts) {
        const [x,y,r,t]=c.box, d=k*11;
        parts.push(rect(x-d,-t-d,r-x+2*d,t-y+2*d,"#112838","#8ca9ac",k*2.6,4*k));
    }
    for(const s of b.lines) {
        group(s.net,`${s.net} · ${s.w} mil`,line(s.a,s.b,s.w+4*k,"#0a1d28")+line(s.a,s.b,s.w,wire(s.net,s.layer)));
    }
    for(const p of b.vias) {
        group(p.net,`过孔 · ${p.net}`,circle(p.x,-p.y,p.d/2,"#7dbdb6")+circle(p.x,-p.y,p.hole/2,"#091b2c"));
    }
    for(const p of b.pads) {
        const c=focus===p.net ? gold : p.drill ? "#efc786" : "#d0dfe0";
        group(p.net,`${p.ref}.${p.n} · ${p.net||"未分配"}`,
            rect(p.x-p.w/2,-p.y-p.h/2,p.w,p.h,c,"#102b38",1.5*k,p.round ? Math.min(p.w,p.h)/2 : 1.2*k)+
            (p.drill ? circle(p.x,-p.y,p.drill/2,"#091c2c") : ""));
    }
    for(const c of b.parts) {
        const [x,y,r,t]=c.box;
        if(tag && c.ref==="C1"){
            parts.push(rect(x-25,-t-25,r-x+50,t-y+50,"none",gold,7,14));
            callout(r+62,-c.y-31,c.locked ? "C1 LOCK":"C1",gold);
        }else if(c.ref==="U1" && tag){
            parts.push(label(c.x,-c.y-6,"U1",font*1.1,"#fff"),label(c.x,-c.y+45,"STM32",font*.88,"#a7c8ce"));
        }else if(c.ref==="U1"){
            parts.push(label(c.x,-y+62,"U1",font));
        }else if(task==="fault" || task==="led"){
            parts.push(label(r+Math.max(32,35*k),-c.y+font*.34,c.ref,font,"#c6e3e5","start"));
        }else if(c.ref==="J1" && tag){
            parts.push(label(r+42,-c.y+16,c.ref,font,"#c6e3e5","start"));
        }else if(["R1","J1","J2","J3","J4","J5","X1","C2","C3","C4"].includes(c.ref)){
            parts.push(label(c.x,-t-32*k,c.ref,font*.87));
        }
    }
    if(analog){
        if(!unknown && check){
            for(const [id,col] of [["gaps","#ff775e"],["tail","#e5abff"]]) {
                for(const [a,v] of check[id]||[]){
                    parts.push(line(a,v,18*k,col),circle(a[0],-a[1],18*k,"none",col,5*k),
                               circle(v[0],-v[1],18*k,"none",col,5*k));
                }
            }
        }
        callout(1130,-b.parts.find(c=>c.ref==="R1").y-193,"SCL",gold);
    }
    if(task==="fault"){
        const last=b.lines.filter(s=>s.net==="BUS_B").sort((a,v)=>a.b[1]-v.b[1])[0];
        const end=b.pads.find(p=>p.ref==="R3" && p.net==="BUS_B");
        const hit=last.b[0]===end.x && last.b[1]===end.y;
        const col=hit ? green : "#ff866f";
        parts.push(circle(end.x,-end.y-32,64,"none",col,4));
        callout(415,-end.y-62,hit?"BUS_B":"F3",col);
    }
    if(h>1100) {
        const end=x0+270;
        parts.push(line([x0+70,y0+76],[end,y0+76],4,"#85b1b7"),
            label(x0+170,-y0-101,"200 mil",font*.78,"#85b1b7"));
    }
    parts.push("</svg>");
    return parts.join("");
}

// 指针缩放时保持所选焊盘在鼠标下，切换测量条件和原板时保留同一视野。
class Inspector {
    constructor(host,image,meter,chooseNet){
        this.host=host;this.image=image;this.meter=meter;
        this.reset();
        let grab=null,pick=null,timer;
        host.onwheel=e=>{
            // 窄窗先让滚轮滚动页面，否则图下方的结论难以到达。
            if(innerWidth<=750&&!host.closest(".large-view")&&!e.ctrlKey)return;
            e.preventDefault();this.zoom(e.deltaY<0?1.25:0.8,e);
        };
        host.ondblclick=e=>{
            clearTimeout(timer);
            this.scale>1 ? this.reset() : this.zoom(2.3,e);
        };
        host.onpointerdown=e=>{
            if(e.button!==0)return;
            clearTimeout(timer);
            const target=e.target.closest("[data-net]");
            pick=target?.dataset.net?{target,x:e.clientX,y:e.clientY}:null;
            if(e.isTrusted)host.setPointerCapture(e.pointerId);
            grab=[e.clientX-this.x,e.clientY-this.y];
        };
        host.onpointermove=e=>{
            if(!grab)return;
            if(pick&&Math.hypot(e.clientX-pick.x,e.clientY-pick.y)>4)pick=null;
            this.x=e.clientX-grab[0];this.y=e.clientY-grab[1];this.paint();
        };
        host.onpointerup=e=>{
            const item=pick;
            grab=pick=null;
            if(!item||Math.hypot(e.clientX-item.x,e.clientY-item.y)>4)return;
            // 双击应只缩放。若期间切换条件或图层，旧焊盘不再影响新图。
            timer=setTimeout(()=>{
                if(item.target.isConnected&&host.contains(item.target))chooseNet(item.target.dataset.net);
            },270);
        };
        host.onlostpointercapture=host.onpointercancel=()=>{grab=pick=null};
        host.ondragstart=e=>e.preventDefault();
    }
    paint(){
        const clip=(n,t)=>Math.min(t,Math.max(-t,n));
        this.x=clip(this.x,this.host.clientWidth*(this.scale-1)/2);
        this.y=clip(this.y,this.host.clientHeight*(this.scale-1)/2);
        this.image.style.transform=`translate(${this.x}px,${this.y}px) scale(${this.scale})`;
        this.meter.textContent=Math.round(this.scale*100)+"%";
        this.host.classList.toggle("zoomed",this.scale>1);
    }
    reset(){this.scale=1;this.x=0;this.y=0;this.paint()}
    zoom(by,e){
        const old=this.scale;
        this.scale=Math.max(1,Math.min(old*by,9));
        const box=this.host.getBoundingClientRect();
        const a=e ? e.clientX-box.left-box.width/2 : 0;
        const b=e ? e.clientY-box.top-box.height/2 : 0;
        this.x=a-(a-this.x)*this.scale/old;
        this.y=b-(b-this.y)*this.scale/old;
        this.paint();
    }
}
