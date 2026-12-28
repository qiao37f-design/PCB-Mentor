"use strict";
const fs=require("node:fs"),p=require("node:path"),{pathToFileURL}=require("node:url"),{spawn}=require("node:child_process"),assert=require("node:assert/strict");
// 只在开发测试中新建隐藏浏览器。端口文件来自本轮唯一的新目录，不连接已有用户会话。
const [input,outdir]=process.argv.slice(2);
const home=p.resolve(outdir),file=fs.realpathSync(input);
assert(file.startsWith(p.resolve(process.cwd(),"runs")+p.sep)&&file.endsWith(".html"));
assert(home.startsWith(p.resolve(process.cwd(),"runs")+p.sep));
fs.mkdirSync(home);
const profile=p.join(home,"profile"),sleep=t=>new Promise(r=>setTimeout(r,t));
const chrome=spawn(process.env.CHROME_PATH||"C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",[
    "--headless","--user-data-dir="+profile,"--no-first-run","--no-default-browser-check",
    "--disable-background-networking","--disable-component-update","--disable-default-apps","--disable-extensions",
    "--disable-sync","--disable-gpu","--disable-crash-reporter","--disable-breakpad","--remote-debugging-address=127.0.0.1",
    "--remote-debugging-port=0","about:blank"],{windowsHide:true,stdio:"ignore"});
let socket,seq=0,target,callbacks=new Map(),events=[];
function rpc(method,params={},sessionId=target){
    return new Promise((ok,bad)=>{
        const id=++seq;
        callbacks.set(id,{ok,bad});
        socket.send(JSON.stringify({id,method,params,sessionId}));
    });
}
async function js(expression){
    const v=await rpc("Runtime.evaluate",{expression,returnByValue:true,awaitPromise:true});
    if(v.exceptionDetails)throw Error(JSON.stringify(v.exceptionDetails).slice(0,300));
    return v.result.value;
}
async function ready(expr){
    for(let i=0;i<200;i++){if(await js(expr))return;await sleep(100)}
    throw Error("页面未就绪 "+expr);
}
async function resize(width,height){
    await rpc("Emulation.setDeviceMetricsOverride",{width,height,deviceScaleFactor:1,mobile:false});
    await sleep(220);
}
function save(name,b64){fs.writeFileSync(p.join(home,name),Buffer.from(b64,"base64"),{flag:"wx"})}
async function capture(name,full=false){
    save(name+".png",(await rpc("Page.captureScreenshot",{format:"png",captureBeyondViewport:full,fromSurface:true})).data);
}
async function pdf(name){
    await rpc("Emulation.setEmulatedMedia",{media:"print"});
    await sleep(300);
    save(name+".pdf",(await rpc("Page.printToPDF",{printBackground:true,displayHeaderFooter:false,preferCSSPageSize:true,
        generateTaggedPDF:true,generateDocumentOutline:true,marginTop:0,marginLeft:0,marginRight:0,marginBottom:0})).data);
}
async function run(){
    let address=p.join(profile,"DevToolsActivePort");
    for(let i=0;i<300&&!fs.existsSync(address);i++)await sleep(100);
    const [port,path]=fs.readFileSync(address,"utf8").split(/\r?\n/);
    assert(/^[0-9]+$/.test(port)&&path.startsWith("/devtools/browser/"));
    socket=new WebSocket("ws://127.0.0.1:"+port+path);
    await new Promise((r,b)=>{socket.onopen=r;socket.onerror=b});
    socket.onmessage=e=>{
        const item=JSON.parse(e.data),cb=callbacks.get(item.id);
        if(cb){callbacks.delete(item.id);if(item.error)cb.bad(Error(item.error.message));else cb.ok(item.result)}
        if(item.method==="Runtime.exceptionThrown"||item.method==="Log.entryAdded"&&["warning","error"].includes(item.params.entry.level))events.push(item);
    };
    let {targetId}=await rpc("Target.createTarget",{url:"about:blank"});
    target=(await rpc("Target.attachToTarget",{targetId,flatten:true})).sessionId;
    for(const domain of ["Page","Runtime","Log","Network"])await rpc(domain+".enable");
    await rpc("Network.setBlockedURLs",{urls:["http://*","https://*"]});
    await resize(1360,900);
    const url=pathToFileURL(file).href;
    await rpc("Page.navigate",{url});
    await ready("document.readyState==='complete' && location.protocol==='file:' && !!document.querySelector('main')");
    await js("document.fonts.ready.then(()=>true)");
    await ready("[...document.images].every(i=>!i.hasAttribute('src')||i.complete&&i.naturalWidth>0)");
    const result=await exercise();
    if(events.length)throw Error(JSON.stringify(events).slice(0,720));
    console.log(JSON.stringify({...result,warnings:events.length}));
}
async function exercise(){
    const yes=async expr=>assert(await js(expr),expr);
    const click=async selector=>js("document.querySelector("+JSON.stringify(selector)+").click()");
    const go=async view=>click('[data-view="'+view+'"]');
    const preset=async n=>click("#choices button:nth-child("+n+")");
    const fill=async (id,v)=>js("(()=>{const input=el('"+id+"');input.value="+JSON.stringify(v)+";input.dispatchEvent(new Event('input'))})()");
    await yes("typeof plot==='object'&&plot&&document.querySelectorAll('#chart path').length===2");
    await capture("line",true);
    await yes("plot.rows[1][1]===1&&el('readout').textContent.includes('负载端 1 V')");
    await preset(2);
    await yes("plot.rows[1][1]===.75&&plot.rows[3][1]===.75");
    await preset(3);
    await yes("Math.abs(plot.rows[1][1]-2/3)<1e-14&&Math.abs(plot.rows[3][1]-2/3)<1e-14");
    await preset(4);
    await yes("el('open').checked&&plot.rows[1][1]===2&&plot.rows[3][1]===0&&plot.rows[5][1]===2");
    await click("#open");await fill("load_ohm","0");
    await yes("plot.rows.every(v=>v[1]===0)&&el('metrics').textContent.includes('不收敛')");
    await click("#restore");
    const pos=await js("(()=>{const b=chart.getBoundingClientRect();return [b.left+plot.px(3),b.left+plot.px(9),b.top+100]})()");
    await rpc("Input.dispatchMouseEvent",{type:"mousePressed",x:pos[0],y:pos[2],button:"left",buttons:1,clickCount:1});
    await yes("plot.cursor===3");
    await rpc("Input.dispatchMouseEvent",{type:"mouseMoved",x:pos[1],y:pos[2],button:"left",buttons:1});
    await rpc("Input.dispatchMouseEvent",{type:"mouseReleased",x:pos[1],y:pos[2],button:"left",buttons:0,clickCount:1});
    await yes("plot.cursor===9&&!window.getSelection().toString()");
    await js("probe.focus()");
    await rpc("Input.dispatchKeyEvent",{type:"keyDown",key:"ArrowRight",code:"ArrowRight",windowsVirtualKeyCode:39});
    await yes("plot.cursor===10");
    await js("probe.value=5000000;probe.dispatchEvent(new Event('input'))");
    await yes("plot.cursor===6");
    for(const x of [""," ","01e0","-1","5.0000000000000001","1.0000001","0.000999","NaN","Infinity","0x2"]){
        await fill("step_v",x);
        await yes("!plot&&!el('invalid').hidden&&!el('metrics').textContent&&!chart.childElementCount&&el('save').disabled&&el('print').disabled");
    }
    await go("rf");
    await yes("!el('saveHint').hidden&&el('save').disabled&&!el('print').disabled&&plot.rows.length===401");
    await go("line");await yes("!plot&&el('message').textContent.includes('阶跃')");
    await fill("step_v",".001");await yes("plot&&!el('save').disabled");
    await fill("step_v","1.123456");await fill("delay_ns",".000001");await yes("!plot");
    await fill("delay_ns",".001001");await yes("plot&&el('readout').textContent.includes('0.001001 ns')");
    await fill("load_ohm","");await go("rf");await yes("!plot");
    await click("#open");await yes("plot&&el('load_ohm').disabled");
    await click("#open");await yes("!plot");
    await preset(1);await yes("plot.rows.every(v=>Math.abs(v[1]-1)<1e-13)&&el('metrics').textContent.includes('∞ dB')");
    await preset(2);await yes("el('metrics').textContent.includes('4%')&&el('metrics').textContent.includes('1.5')");
    await preset(3);await yes("plot.rows[0][1]===2&&plot.rows[100][1]===0");
    await preset(4);await yes("plot.rows[0][1]===0&&plot.rows[100][1]===2&&el('metrics').textContent.includes('∞')");
    await capture("rf",true);
    await go("pdn");
    await yes("plot.rows[plot.cursor][0]>146.44e6&&plot.rows[plot.cursor][0]<146.46e6");
    await capture("power",true);
    await preset(2);await yes("plot.metrics[0][1]!=='未检出'");
    await preset(3);await yes("plot.metrics[0][1]==='未检出'");
    await preset(4);await yes("plot.metrics[0][1]==='未检出'");
    await preset(1);
    await fill("first_esr_mohm","0");await yes("!plot");
    await go("rf");await yes("plot&&el('save').disabled");
    await go("pdn");await yes("!plot");await click("#restore");
    await fill("first_esr_mohm",".1");await fill("second_esr_mohm",".1");await fill("feed_mohm",".1");
    await yes("plot.rows[plot.cursor][1]>100");
    await rpc("Browser.setDownloadBehavior",{behavior:"allow",downloadPath:home});
    await click("#save");
    const json=p.join(home,"pcb-lab.json");
    for(let i=0;i<80&&!fs.existsSync(json);i++)await sleep(100);
    const values=JSON.parse(fs.readFileSync(json,"utf8"));
    assert.equal(values.line.load_ohm,0);assert.equal(values.line.step_v,1.123456);
    assert.equal(values.supply.second.esr_mohm,.1);
    await go("line");await click("#restore");await go("pdn");await click("#restore");
    await rpc("DOM.enable");
    const {root}=await rpc("DOM.getDocument");
    const {nodeId}=await rpc("DOM.querySelector",{nodeId:root.nodeId,selector:"#file"});
    const upload=async src=>{
        await js("el('loadStatus').hidden=true");
        await rpc("DOM.setFileInputFiles",{nodeId,files:[src]});
        await ready("!el('loadStatus').hidden");
    };
    await upload(json);
    await yes("!el('loadStatus').textContent.includes('失败')&&el('feed_mohm').value==='0.1'&&plot.rows[plot.cursor][1]>100");
    await go("line");await yes("el('step_v').value==='1.123456'&&el('load_ohm').value==='0'");
    const raw=JSON.stringify(values);
    let i=0;
    for(const content of [raw.replace("1.123456","1.123456000000000000000001"),'{"line":0,'+raw.slice(1),raw.replace('"case"','"__proto__"')," ".repeat(16385),raw+" x",raw.replace("1.123456","NaN")]){
        const invalid=p.join(home,"invalid"+(++i)+".json");
        fs.writeFileSync(invalid,content,{flag:"wx"});
        await upload(invalid);
        await yes("el('loadStatus').textContent.includes('失败')&&el('step_v').value==='1.123456'");
    }
    await yes("decodeParameters(JSON.stringify({...initial,line:{...initial.line,load_ohm:'open'}},null,2)).line.load_ohm==='open'");
    await yes("decodeParameters(JSON.stringify(initial).replace('25,','1e-06,')).line.source_ohm===.000001");
    await click("#restore");await go("pdn");await click("#restore");
    const sizes=[320,360,390,640,745,746,768,980,1024,1360,1920];
    for(const width of sizes){
        await resize(width,820);
        for(const id of ["line","rf","pdn"]){
            await go(id);
            await yes("document.documentElement.scrollWidth<=innerWidth&&chart.clientWidth>170");
            await yes("![...chart.children].some(n=>n.tagName==='text'&&(n.getBBox().x<0||n.getBBox().x+n.getBBox().width>chart.clientWidth+1))");
            if(width===390||width===746)await capture(id+width,true);
        }
    }
    await resize(1360,900);
    await click("#guide");await yes("el('info').open");await click("#close");await yes("!el('info').open");
    const pages=[];
    for(const id of ["line","rf","pdn"]){
        await go(id);
        await pdf(id);
        const data=fs.readFileSync(p.join(home,id+".pdf")).toString("latin1");
        pages.push((data.match(/\/Type\s*\/Page\b/g)||[]).length);
        await rpc("Emulation.setEmulatedMedia",{media:"screen"});
    }
    assert.deepEqual(pages,[1,1,1]);
    return {widths:sizes,views:3,pages,download:true,import:true,controls:true,empty:true,invalid_files:i,
            version:await js("navigator.userAgent")};
}

const abort=setTimeout(()=>{console.error("浏览器检查耗时过长");if(socket?.readyState===1)socket.send(JSON.stringify({id:++seq,method:"Browser.close"}));process.exit(2)},160000);
run().catch(e=>{console.error(e);process.exitCode=1}).finally(async()=>{
    if(socket?.readyState===1){try{target=undefined;await rpc("Browser.close",{})}catch{}socket.close()}
    clearTimeout(abort);
    chrome.unref();
});
