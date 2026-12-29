// 单独编译的本机验收窗口。正式程序不包含本文件或脚本调试入口。
#if QUALITY_TEST
using System;
using System.IO;
using System.Drawing;
using Map = System.Collections.Generic.Dictionary<string,object>;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;

internal sealed partial class Studio
{
    string traceRoot;
    void ConfigureTest()
    {
        ShowInTaskbar = false;
        StartPosition = FormStartPosition.Manual;
        Location = new Point(-3200,-2000);
        ClientSize = new Size(1920,930);
        traceRoot = Path.Combine(home,"run-" + Guid.NewGuid().ToString("N").Substring(0,6));
        Directory.CreateDirectory(traceRoot);
    }

    void Trace(string detail)
    {
        File.AppendAllText(Path.Combine(traceRoot,"readings.txt"),detail + Environment.NewLine);
    }

    async Task<string> Eval(string js)
    {
        return await web.CoreWebView2.ExecuteScriptAsync(js);
    }

    async Task WaitFor(string expr, int seconds)
    {
        var end = DateTime.UtcNow.AddSeconds(seconds);
        do {
            if (await Eval("!!(" + expr + ")") == "true") return;
            await Task.Delay(125);
        } while (DateTime.UtcNow < end);
        throw new TimeoutException(expr + " " + await Eval("document.body.innerText.slice(-400)"));
    }

    async Task Save(string label)
    {
        await Task.Delay(310);
        Trace(label+" "+await Eval("JSON.stringify([innerWidth,innerHeight,document.documentElement.scrollWidth,$('body').clientWidth,$('body').scrollWidth,$('body').scrollHeight,$('body').clientHeight,document.querySelector('#run')?.getBoundingClientRect().bottom,$('result')?.innerText.slice(0,150)])"));
        using (var f = File.Open(Path.Combine(traceRoot,label+".png"), FileMode.CreateNew)) {
            await web.CoreWebView2.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png, f);
        }
    }

    async Task Act(string name,string value="")
    {
        string query="button[data-action='"+name+"']"+(value==""?"":"[data-value='"+value+"']");
        if (await Eval("(()=>{let x=document.querySelector(\""+query+"\"); if(!x||x.disabled)return false;x.click();return true})()") != "true")
            throw new InvalidOperationException(query);
        await Task.Delay(120);
    }

    // 仅存在于文档树并不能保证首次打开时能点到，需同时穿过滚动容器和遮挡检查。
    const string VisibleActions = @"(()=> {
        const panel = $('modal').querySelector('.modal-content');
        if (!panel || panel.scrollTop) return false;
        const box = panel.getBoundingClientRect();
        const buttons = Array.from(panel.querySelectorAll('button[data-action=open]'));
        return buttons.length > 0 && buttons.every(b=>{
            const r=b.getBoundingClientRect();
            return !b.disabled && r.width && r.height && r.left>=box.left && r.right<=box.right
                && r.top>=box.top && r.bottom<=box.bottom
                && b.contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2));
        });
    })()";

    async Task Expect(string expr, string label)
    {
        await WaitFor("!pending && !$('waiting').open && (" + expr + ")", 120);
        Trace("通过 "+label);
        await Save(label);
    }

    static void MustRejectWire(Action check)
    {
        try { check(); }
        catch (InvalidDataException) { return; }
        throw new InvalidDataException("错误的布线授权未被拦截");
    }

    // 本测试不绑定实际工程，不启动工作进程，仅核对原生会话和消息边界。
    internal static void CheckWire(string root)
    {
        var js = Session.Serializer();
        var test = new Session(Path.Combine(root,"only-wire-tests"));
        test.Project = Path.Combine(root,"教学.eprj3");
        test.Eda = Path.Combine(root,"模拟程序.exe");
        string id = "20000101-000000-0000000000";
        string path = Path.Combine(Directory.CreateDirectory(Path.Combine(test.Root,id)).FullName,"proposal.json");
        var empty = new Map();
        var training = new Map { {"op","train-local"},{"data",empty},{"id",""} };
        if (!WireFields(training,empty)) throw new InvalidDataException("训练空请求被拒绝");
        foreach (string key in new [] {"project","approved","model","output","key","challenge"}) {
            empty.Add(key,"伪造路径");
            if (WireFields(training,empty)) throw new InvalidDataException();
            empty.Remove(key);
            training.Add(key,"伪造路径");
            if (WireFields(training,empty)) throw new InvalidDataException();
            training.Remove(key);
        }
        training["id"]=id;
        if (WireFields(training,empty)) throw new InvalidDataException();
        var data = new Map { {"assist",true} };
        var req = new Map { {"op","wire-plan"},{"data",data},{"id",""} };
        if (!WireFields(req,data)) throw new InvalidDataException();
        foreach (string key in new [] {"detour","approved","project","proposal","proposal_sha256"}) {
            data.Add(key,true);
            if (WireFields(req,data)) throw new InvalidDataException();
            data.Remove(key);
            req.Add(key,"伪造");
            if (WireFields(req,data)) throw new InvalidDataException();
            req.Remove(key);
        }
        foreach (string invalid in new [] {"null","false","[[]]","[[1,2,3]]","[[1,2,3,4,5]]",
            "[[1,2,1,4]]","[[1,4,3,2]]","[[0,0,0.00001,1]]","[[0,0,1000001,1]]",
            "[[\"1\",2,3,4]]","[[true,2,3,4]]","[[\"C:/example\",2,3,4]]",
            "[[1,2,3,4],[1,2,3,4]]","[[1,2,3,4],[2,2,3,4],[3,2,4,4],[4,2,5,4],[5,2,6,4]]"}) {
            data["obstacles"] = js.DeserializeObject(invalid);
            if (WireFields(req,data)) throw new InvalidDataException("接受了错误的禁行区");
        }
        data["obstacles"] = new []{new []{0.0,0.0,Double.PositiveInfinity,Double.NaN}};
        if (WireFields(req,data)) throw new InvalidDataException();
        data["obstacles"] = js.DeserializeObject("[[-1000000,-0.0001,1000000,0],[320,-717,340,-699],[1,1,3,3],[1,2,3,4]]");
        if (!WireFields(req,data)) throw new InvalidDataException("未接受四块合法禁行区");
        data["obstacles"] = js.Deserialize<Map>(@"{""boxes"":[[320,-717,340,-699]]}")["boxes"];
        if (!WireFields(req,data)) throw new InvalidDataException("未接受 F3 禁行区");
        req["op"]="wire-example";
        if (WireFields(req,data)) throw new InvalidDataException();
        object boxes = data["obstacles"];
        data.Remove("obstacles");
        foreach (string challenge in new [] {"double","blocked"}) {
            data["challenge"]=challenge;
            if (!WireFields(req,data)) throw new InvalidDataException();
            data.Add("detour",false);
            if (WireFields(req,data)) throw new InvalidDataException();
            data.Remove("detour");
            req["op"]="wire-plan";
            if (WireFields(req,data)) throw new InvalidDataException();
            req["op"]="wire-example";
        }
        foreach (object invalid in new object[] {"","single","../other",true,1}) {
            data["challenge"]=invalid;
            if (WireFields(req,data)) throw new InvalidDataException();
        }
        data.Remove("challenge");
        data["obstacles"]=boxes;
        req["op"]="wire-plan";
        var packet = new Map { {"op","wire-plan"},{"data",data},{"approved",true},
            {"eda",test.Eda},{"project",test.Project} };
        var result = js.Deserialize<Map>(@"{""wire"":""plan"",""wire_tracks"":1,""wire_nets"":[""BUS_B""],""wire_ai"":true,""wire_mm"":5.08,""routing"":true,""verdict"":""info""}");
        result["wire_obstacles"] = data["obstacles"];
        var plan = new { stage="preview",verified=false,nets=new []{"BUS_B"},ops=new []{new {kind="line"}},
            obstacles=new [] { new [] {320.0m,-717.0m,340.0m,-699.0m} },
            summary=new {assist=true,tracks=1,added_mm=5.08m} };
        File.WriteAllText(path,js.Serialize(plan));
        using (var sha = System.Security.Cryptography.SHA256.Create())
            result["wire_digest"] = BitConverter.ToString(sha.ComputeHash(File.ReadAllBytes(path))).Replace("-","").ToLowerInvariant();
        result["wire_tracks"] = 2;
        MustRejectWire(()=>test.BindWire(id,packet,result));
        result["wire_tracks"] = 1;
        result["wire_obstacles"] = js.DeserializeObject("[[320,-717,341,-699]]");
        MustRejectWire(()=>test.BindWire(id,packet,result));
        result["wire_obstacles"] = data["obstacles"];
        data.Remove("obstacles");
        MustRejectWire(()=>test.BindWire(id,packet,result));
        data["obstacles"] = result["wire_obstacles"];
        test.BindWire(id,packet,result);
        test.ClearWire();
        MustRejectWire(()=>test.ApplyWire(id,s=>true));
        test.BindWire(id,packet,result);
        MustRejectWire(()=>test.ApplyWire("其他任务",s=>true));
        MustRejectWire(()=>new Session(Path.Combine(root,"only-wire-tests")).ApplyWire(id,s=>true));
        test.Project = "另一份工程";
        MustRejectWire(()=>test.ApplyWire(id,s=>true));
        test.Project = (string)packet["project"];
        if (test.ApplyWire(id,s=>false)!=null) throw new InvalidDataException();
        var approved = test.ApplyWire(id,s=>s.Contains("BUS_B") && s.Contains("5.08 mm") && s.Contains(test.Project) && s.Contains("(320, -717) → (340, -699)"));
        if (approved==null || Session.Field(approved,"proposal")!=path ||
            Session.Field(approved,"proposal_sha256")!=Session.Field(result,"wire_digest")) throw new InvalidDataException();
        MustRejectWire(()=>test.ApplyWire(id,s=>true));
        test.BindWire(id,packet,result);
        File.AppendAllText(path," ");
        MustRejectWire(()=>test.ApplyWire(id,s=>true));
        // 不设禁区时仍允许旧的仅含 assist 请求，提案与回执须同为空数组。
        data.Remove("obstacles");
        var noZones = js.Deserialize<Map>(js.Serialize(plan));
        noZones["obstacles"] = result["wire_obstacles"] = new object[0];
        File.WriteAllText(path,js.Serialize(noZones));
        using (var sha = System.Security.Cryptography.SHA256.Create())
            result["wire_digest"] = BitConverter.ToString(sha.ComputeHash(File.ReadAllBytes(path))).Replace("-","").ToLowerInvariant();
        test.BindWire(id,packet,result);
        if (test.ApplyWire(id,s=>!s.Contains("附加禁行区"))==null) throw new InvalidDataException();
    }

    // 这些格式负例只写入单独测试目录，永远不会进入可见的任务历史。
    void CheckArchive()
    {
        string path = Path.Combine(traceRoot, "only-format-tests");
        Directory.CreateDirectory(path);
        var js = Session.Serializer();
        for (int i=0;i<38;i++) {
            string id = "20000101-0000"+i.ToString("D2")+"-0000000000";
            string folder = Directory.CreateDirectory(Path.Combine(path,id)).FullName;
            var fixture = new {
                title = "中文标题", scope = "格式测试", note = "仅用于边界检查",
                heading = i==34 ? new string('x',512) : "文字"+i, verdict = i==35 ? "bad" : "ok",
                metrics = new[]{new[]{"测试","1"}}, privateField = "不得穿过投影" };
            var text = i==36 ? "[]" : i==37 ? new string('x',131073) : js.Serialize(fixture);
            File.WriteAllText(Path.Combine(folder,"result.json"),text);
        }
        var rows = RecentTasks.Read(path,new [] {"20000101-000033-0000000000"});
        if (rows.Length!=30 || js.Serialize(rows).Contains("不得穿过投影") ||
            !js.Serialize(rows[0]).Contains("文字32") || !js.Serialize(rows[29]).Contains("文字3"))
            throw new InvalidDataException("记录范围或排序错误");
        foreach (string bad in new [] {"..", @"..\runs", "20000101-000000-0000000000.", "20000231-123456-ffffffffff"}) {
            if (bad.Contains("20000231")) Directory.CreateDirectory(Path.Combine(path,bad));
            if (RecentTasks.Allowed(path,bad)) throw new InvalidDataException("历史路径检查失败");
        }
        Trace("通过 旧档案上限、排序、字段筛选、非法日期及目录越界检查");
    }

    // 使用本轮隔离环境的第二个隐藏视图，不打开用户浏览器或向页面发送工程信息。
    async Task CheckLabPage(string path)
    {
        var view = await web.CoreWebView2.Environment.CreateCoreWebView2ControllerAsync(Handle);
        try {
            view.IsVisible=false;
            view.Bounds=new Rectangle(0,0,1240,810);
            var page = view.CoreWebView2;
            var done = new TaskCompletionSource<bool>();
            page.NavigationCompleted += (sender,e) => done.TrySetResult(e.IsSuccess);
            page.Navigate(new Uri(path).AbsoluteUri);
            if (await Task.WhenAny(done.Task,Task.Delay(10000)) != done.Task || !done.Task.Result)
                throw new InvalidDataException("练习页未能打开");
            string check = @"(()=>{
                if(!plot||plot.rows[1][1]!==1)return false;
                document.querySelector('[data-view=rf]').click();
                const field=el('load_ohm');
                field.value='100';field.dispatchEvent(new Event('input'));
                if(plot.metrics[0][1]!=='2'||Math.abs(plot.rows[0][1]-4/3)>1e-10)return false;
                document.querySelector('[data-view=pdn]').click();
                return plot.rows[plot.cursor][1]>21&&plot.rows[plot.cursor][1]<22;
            })()";
            if(await page.ExecuteScriptAsync(check)!="true")throw new InvalidDataException("三页读数不符");
            Trace("通过 练习页实读与跨页输入");
        } finally { view.Close(); }
    }

    // 按原生白名单解出刚完成的两份页面，用独立隐藏视图实读，不启动系统浏览器。
    async Task CheckVersionPaths(bool width)
    {
        string id = Session.Serializer().Deserialize<string>(await Eval("historyRows[0].id"));
        // 即便目录下留下同名文件，也不能把未登记的引脚页或量测页当成成功结果打开。
        if (width) {
            string extra = Directory.CreateDirectory(Path.Combine(session.Root,id,"inspect")).FullName;
            foreach (var key in new [] {"paths","pinmap"}) {
                using (File.Open(Path.Combine(extra,key+".html"), FileMode.CreateNew)) {}
                try {
                    session.Destination(id,key);
                    throw new InvalidOperationException("错误信任未登记页面");
                } catch (InvalidDataException) {}
            }
            Trace("通过 拒绝未登记的同名量测与引脚文件");
        }
        foreach (var key in new [] {"before-paths", "after-paths"}) {
            bool before = key == "before-paths";
            var path = session.Destination(id, key);
            if (path != Path.Combine(session.Root,id,key,"paths.html"))
                throw new InvalidDataException("两版量测目录不符");
            var view = await web.CoreWebView2.Environment.CreateCoreWebView2ControllerAsync(Handle);
            try {
                view.IsVisible = false;
                view.Bounds = new Rectangle(0,0,1180,820);
                var page = view.CoreWebView2;
                // 独立控制器可能先发出空白页的导航事件。只等待本次指定文件的回执。
                var loaded = new TaskCompletionSource<bool>(TaskCreationOptions.RunContinuationsAsynchronously);
                string target = new Uri(path).AbsoluteUri;
                ulong? expected = null;
                var started = System.Diagnostics.Stopwatch.StartNew();
                page.NavigationStarting += (sender,e) => {
                    if (new Uri(e.Uri).Equals(new Uri(target))) expected = e.NavigationId;
                };
                page.NavigationCompleted += (sender,e) => {
                    if (expected != e.NavigationId) return;
                    Trace(key + " 导航 " + e.WebErrorStatus + "，耗时 " + started.ElapsedMilliseconds + " ms");
                    loaded.TrySetResult(e.IsSuccess);
                };
                page.Navigate(target);
                if (await Task.WhenAny(loaded.Task,Task.Delay(45000)) != loaded.Task)
                    throw new InvalidDataException(key + (expected.HasValue ? " 导航未完成" : " 导航未开始"));
                if (!loaded.Task.Result) throw new InvalidDataException(key + " 量测页打开失败");
                string side = before ? "改前" : "改后";
                string kind = before ? "unique" : "missing";
                string test = width ? @"(()=>{
                    const set=x=>{$('width').value=x;$('width').dispatchEvent(new Event('input'))};
                    if(reading.net!=='LED_A'||$('width').value!=='0.25400001'||!$('meta').innerText.includes('0.25400001 mm')||
                       reading.over.join()!=='width'||reading.minimum_mm!==0.254||
                       !document.querySelector('#stats .over strong').innerText.includes('0.254')||
                       ![...document.querySelectorAll('tbody tr')].every(r=>r.cells[5].innerText==='0.254'))return false;
                    set('0.254');if(reading.over.length)return false;
                    set('0.254000001');if(reading||$('invalid').hidden)return false;
                    $('restore').click();
                    return $('width').value==='0.25400001'&&reading.over.join()==='width'
                })()" : "reading.net==='BUS_B'&&reading.kind==='"+kind+"'&&reading.endpoints.map(p=>p.ref+'.'+p.pin).join()==='J1.2,R3.2'";
                if(await page.ExecuteScriptAsync("$('title').innerText.startsWith('"+side+" · 教学样板')&&("+test+")")!="true")
                    throw new InvalidDataException(side+"量测端点、线宽或恢复初值不符");
            } finally { view.Close(); }
        }
        Trace("通过 "+(width ? "两版八位线宽、超限和重置" : "两版断线方向、网名和两端"));
    }

    void CheckBinding()
    {
        string dir = Path.Combine(traceRoot,"binding");
        Directory.CreateDirectory(dir);
        var lab = Book.Find("lab");
        if (Book.Find("file") != null || lab.Name!="信号与电源练习.html")throw new InvalidDataException();
        try {
            Session.Document(dir,lab);
            throw new InvalidOperationException("未拒绝缺失文件");
        } catch (FileNotFoundException) {}
        byte[] data = File.ReadAllBytes(Session.Document(AppDomain.CurrentDomain.BaseDirectory,lab));
        data[data.Length-1]^=1;
        // 仅改动测试目录里的内存副本，验证同长度换页仍会拒绝。
        File.WriteAllBytes(Path.Combine(dir,lab.Name),data);
        try {
            Session.Document(dir,lab);
            throw new InvalidOperationException("未拒绝摘要不匹配");
        } catch (InvalidDataException) {}
        Trace("通过 缺失及同长度不同内容的练习页均被拒绝");
    }

    async void TestPage(object source, CoreWebView2NavigationCompletedEventArgs ev)
    {
        if (!ev.IsSuccess) return;
        try {
            await WaitFor("document.documentElement.dataset.ready==='true'",20);
            CheckArchive();
            CheckWire(traceRoot);
            Trace("通过 布线授权隔离与一次性校验");
            await Expect("$('origin').innerText.includes('默认复核 Astra 历史首答')&&$('result').innerText.includes('不改板')","00-start");
            if (Path.GetFileName(Session.Document(AppDomain.CurrentDomain.BaseDirectory,Book.Find("handbook"))) != "图文使用手册.html") throw new InvalidDataException();
            CheckBinding();
            await Act("lab");
            await Expect("!$('modal').open&&$('toast').textContent.includes('未读取工程')&&!historyRows.length","00-lab");
            await Act("help");
            await Expect("$('modal').open&&document.querySelector('[data-action=handbook]')?.innerText.includes('图文使用手册')","00-book");
            await Act("experience");
            await Expect("$('toast').textContent.includes('未连接编辑器')&&!historyRows.length","00-experience");
            await Act("close");
            await Act("practice");
            await Expect("progressForCase().finished===0&&$('modal').innerText.includes('还没运行')","00-guide");
            await Act("close");
            await Eval("$('cap').value=221;$('cap').dispatchEvent(new Event('input',{bubbles:true}))");
            await Expect("$('run').disabled&&!$('feedback').hidden&&!historyRows.length","00-range");
            await Act("cap","220");
            await Act("run");
            await Expect("outcome?.result?.reduction===11.176","01-220");
            await Expect("outcome.result.agent?.source==='astra'&&outcome.result.agent.label.includes('未联网')","01-astra-local");
            await Act("cap","165");
            await Save("01-selected165");
            await Act("run");
            await Expect("outcome?.result?.reduction===8.382","02-165");
            await Act("compare");
            await Expect("boardKey()==='base'","03-before");
            await Act("compare");
            await Act("layer","image");
            await Expect("$('art').firstChild.naturalWidth>0","04-editor");
            await Act("layer","vector");
            await Act("plus");
            await Eval("$('net').value='VDD33';$('net').dispatchEvent(new Event('change',{bubbles:true}));");
            await Expect("$('zoom').textContent==='130%' && focus==='VDD33'","04-focus");
            await Act("fit");
            await Eval("$('lock').click()");
            await Act("run");
            await Expect("outcome?.result?.verdict==='stop'","05-lock");
            await Act("practice");
            await Expect("progressForCase().finished===3&&$('modal').innerText.includes('8.893 mm')&&$('modal').innerText.includes('0 mil')","05-three");
            await Act("close");
            await Act("reset");
            await Act("cap","120");
            await Act("run");
            await Expect("outcome?.result?.measured===false&&$('result').innerText.includes('仅几何推演')&&boardKey()==='preview'","05-preview");
            await Act("go","adc");
            await Act("run");
            await Expect("outcome?.result?.verdict==='warn'","06-gap");
            await Act("try","continuous");
            await Expect("outcome?.result?.verdict==='ok'","06-continuous");
            await Act("try","unknown");
            await Expect("outcome?.result?.verdict==='info'","07-unknown");
            await Act("go","fault");
            await Act("wire-demo");
            await Expect("!$('sampleAssist').checked&&$('wireChallenge').value==='direct'&&$('modal').innerText.includes('不打开 EDA')","09-wire-setup");
            await Act("wire-example");
            await Expect("historyRows[0].result?.wire==='example'&&historyRows[0].result.wire_ai===false&&historyRows[0].result.wire_nets.includes('BUS_B')&&!$('modal').querySelector('[data-action=wire-apply]')&&"+VisibleActions,"09-wire-example");
            string wireTask = Session.Serializer().Deserialize<string>(await Eval("historyRows[0].id"));
            if (session.Destination(wireTask,"routing") != Path.Combine(session.Root,wireTask,"route-plan.html"))
                throw new InvalidDataException("自动布线样板对照图未登记");
            MustRejectWire(()=>session.Destination(wireTask,"editable"));
            MustRejectWire(()=>session.ApplyWire(wireTask,s=>true));
            await Act("close");
            await Act("variant","rejected");
            await Act("run");
            await Expect("outcome?.result?.verdict==='stop'","08-rejected");
            await Act("try","repair");
            await Expect("outcome?.result?.verdict==='ok'","09-repair");
            await Act("go","led");
            await Act("run");
            await Expect("outcome?.result?.ohms===2000","10-led");
            foreach (string profile in new [] {"avoid","learned"}) {
                await Act("try-route");
                await Eval("$('routeProfile').value='"+profile+"';$('routeProfile').dispatchEvent(new Event('change',{bubbles:true}))");
                await Expect("$('routeHint').innerText.includes('"+(profile=="avoid"?"固定矩形":"不加禁区")+"')&&$('modal').innerText.includes('不调用在线模型')&&!$('buildNotice')","10-choice-"+profile);
                await Act("route-example");
                await Expect("$('modal').open&&historyRows[0]?.result?.routing&&historyRows[0].result.route_profile==='"+profile+"'&&historyRows[0].result.verdict==='info'&&"+VisibleActions,"10-route-"+profile);
                string draftId = Session.Serializer().Deserialize<string>(await Eval("historyRows[0].id"));
                if (session.Destination(draftId,"routing") != Path.Combine(session.Root,draftId,"route-plan.html"))
                    throw new InvalidDataException("布线页路径不符");
                await Act("close");
            }
            await Act("try-route");
            await Eval("$('routeProfile').value='custom';$('routeProfile').dispatchEvent(new Event('change',{bubbles:true}))");
            await Expect("!$('routeZone').hidden&&$('zoneOverlay').children.length===3&&$('zone-x').value==='7'&&!document.querySelector('[data-action=route-example]').disabled&&$('modal').scrollWidth<=$('modal').clientWidth","10-zone");
            foreach (string invalid in new [] {"", "0", "1e-4", "8.23999", "8.24"}) {
                await Eval("$('zone-width').value='"+invalid+"';$('zone-width').dispatchEvent(new Event('input',{bubbles:true}))");
                await WaitFor("!$('zoneOverlay').childElementCount&&$('zone-width').getAttribute('aria-invalid')==='true'&&document.querySelector('[data-action=route-example]').disabled",3);
            }
            await Save("10-zone-invalid");
            await Eval("$('zone-width').value='1.2';$('zone-width').dispatchEvent(new Event('input',{bubbles:true}))");
            await Act("route-example");
            await Expect("historyRows[0].result?.route_profile==='custom'&&historyRows[0].result.rectangle.width==='1.2'&&$('zoneCommand')?.textContent.includes('indicator-plan --ma 2 --obstacle')&&"+VisibleActions,"10-zone-routed");
            await Act("zone-adjust");
            await Eval("['x','y','width','height'].forEach((k,i)=>$('zone-'+k).value=['0.254','7.112','14.732','0.254'][i]);$('zone-y').dispatchEvent(new Event('input',{bubbles:true}))");
            await Act("route-example");
            await Expect("historyRows[0]?.error?.includes('缩小或移动')&&!$('zoneCommand')&&!$('modal').querySelector('[data-value=routing]')","10-zone-blocked");
            await Act("zone-adjust");
            await WaitFor("$('zone-width').value==='14.732'&&$('zone-y').value==='7.112'",4);
            await Eval("$('routeProfile').value='learned';$('routeProfile').dispatchEvent(new Event('change',{bubbles:true}))");
            await Act("route-example");
            await Expect("historyRows[0].result?.route_profile==='learned'&&!historyRows[0].result.rectangle&&!$('zoneCommand')","10-zone-cleared");
            await Act("close");
            await Act("prepare");
            await Expect("$('routeProfile').value==='template'&&$('routeProfile').options.length===3","11-keep-template");
            await WaitFor("$('routeHint').innerText.includes('沿用')&&$('buildNotice').innerText.includes('确认后')&&!$('routeZone')",3);
            await Eval("$('routeProfile').value='avoid';$('routeProfile').dispatchEvent(new Event('change',{bubbles:true}))");
            await WaitFor("$('routeHint').innerText.includes('固定矩形')",3);
            await Save("11-confirm");
            await Eval("document.querySelector('button[data-action=build]').scrollIntoView({block:'end'})");
            await Act("close");
            await Act("current","1");
            await Act("run");
            await Expect("outcome?.kind==='NoSuitableResistor'&&progressForCase().finished===2&&!document.querySelector('[data-action=prepare]')","12-limited");
            await Act("try","4");
            await Expect("outcome?.result?.ohms===1000","13-four");
            await Act("practice");
            await Expect("progressForCase().finished===3&&$('modal').innerText.includes('1.75 mA')","13-led-summary");
            await Act("close");
            await Eval("$('request').value=textLED(3.5);$('request').dispatchEvent(new Event('input',{bubbles:true}))");
            await Act("run");
            await Expect("outcome?.result?.ohms===1000&&!document.querySelector('[data-action=compare]')&&!question()&&!document.querySelector('[data-action=try-route]')","13-custom");
            await Act("go","stack");
            await Act("run");
            await Expect("outcome?.result?.verdict==='warn'","13-slot");
            await Act("try","patch");
            await Expect("outcome?.result?.verdict==='ok'","14-stack");
            await Act("try","eight");
            await Expect("outcome?.result?.board==='eight'","14-eight");
            await Act("try","six");
            await Expect("outcome?.result?.board==='six'&&progressForCase().finished===4","14-six");
            await Act("go","project");
            await Expect("!$('wireAssist').checked&&document.querySelector('[data-action=inspect]')&&document.querySelector('[data-action=wire-plan]')","15-project");
            await WaitFor("!$('wireAdvanced').open&&validateWireBoxes().length===0",3);
            await Eval("$('wireAdvanced').open=true");
            await Act("wire-add");
            await Eval("$('wireRows').querySelectorAll('input').forEach((x,i)=>x.value=['320','-717','340','-699'][i]);validateWireBoxes()");
            await Expect("JSON.stringify(validateWireBoxes())==='[[320,-717,340,-699]]'&&!document.querySelector('[data-action=wire-plan]').disabled&&$('body').scrollWidth<=$('body').clientWidth","15-wire-box");
            foreach (string invalid in new [] {"","1e-4","-717.00001","1000001","-699","C:/test"}) {
                await Eval("var letField=$('wireRows').querySelectorAll('input')[1];letField.value='"+invalid+"';letField.dispatchEvent(new Event('input',{bubbles:true}))");
                await WaitFor("$('wireError').textContent.length&&document.querySelector('[data-action=wire-plan]').disabled",3);
            }
            await Eval("$('wireRows').querySelectorAll('input')[1].value='-717';validateWireBoxes()");
            for(int count=1;count<4;count++) await Act("wire-add");
            await WaitFor("$('wireRows').children.length===4&&$('wireAdd').disabled",3);
            for(int count=3;count>=0;count--) await Act("wire-remove",count.ToString());
            await WaitFor("!$('wireRows').children.length&&!$('wireError').textContent&&!document.querySelector('[data-action=wire-plan]').disabled",3);
            await Eval("$('wireAdvanced').open=false");
            await Act("wire-demo");
            await Eval("$('sampleAssist').checked=true;$('wireChallenge').value='single';$('wireChallenge').dispatchEvent(new Event('change',{bubbles:true}))");
            await Act("wire-example");
            await Expect("historyRows[0].result?.wire==='example'&&historyRows[0].result.wire_ai===true&&historyRows[0].result.routing&&!$('modal').querySelector('[data-action=wire-apply]')&&"+VisibleActions,"15-wire-detour");
            await Act("close");
            await Act("wire-demo");
            await Eval("document.getElementById('sampleAssist').checked=true;$('wireChallenge').value='double';$('wireChallenge').dispatchEvent(new Event('change',{bubbles:true}))");
            await Expect("$('wireLesson').innerText.includes('两道障碍')","15-wire-choice");
            await Act("wire-example");
            await Expect("historyRows[0].result?.wire==='example'&&historyRows[0].result.wire_channel_used===true&&historyRows[0].result.wire_ranked>0&&historyRows[0].result.wire_mm<3.939032&&historyRows[0].result.wire_trim_mm>=0&&historyRows[0].result.wire_shortcuts>=0&&historyRows[0].result.paths&&$('modal').innerText.includes('量测原板')&&$('modal').innerText.includes('推荐的通道')&&!$('modal').querySelector('[data-action=wire-apply]')&&"+VisibleActions,"15-wire-double");
            await Eval("$('modal').querySelector('[data-action=wire-demo]').click()");
            await WaitFor("$('wireChallenge').value==='double'&&$('sampleAssist').checked",3);
            await Eval("$('wireChallenge').value='blocked';$('wireChallenge').dispatchEvent(new Event('change',{bubbles:true}))");
            await Act("wire-example");
            await Expect("historyRows[0].ok===false&&historyRows[0].error.includes('禁行矩形')&&historyRows[0].error.includes('停止')&&!$('modal').querySelector('[data-action=wire-apply],[data-value=editable],[data-value=routing]')","15-wire-blocked");
            await Act("close");
            await Act("training");
            await Expect("$('modal').innerText.includes('不替换当前模型')&&$('modal').innerText.includes('不读个人工程')","15-training-setup");
            await Act("train-local");
            await Expect("historyRows[0].result?.training===true&&historyRows[0].result.train_count===480&&historyRows[0].result.validation_count===192&&Number.isInteger(historyRows[0].result.first_hits)&&historyRows[0].result.first_hits>=0&&historyRows[0].result.first_hits<=192&&$('modal').innerText.includes('打开训练报告')&&"+VisibleActions,"15-training");
            string trainTask = Session.Serializer().Deserialize<string>(await Eval("historyRows[0].id"));
            if (session.Destination(trainTask,"report") != Path.Combine(session.Root,trainTask,"report.html"))
                throw new InvalidDataException("本次训练报告未登记");
            MustRejectWire(()=>session.Destination(trainTask,"editable"));
            MustRejectWire(()=>session.ApplyWire(trainTask,s=>true));
            await Act("close");
            await Act("pin-example");
            await Expect("$('modal').open&&historyRows[0]?.result?.pins&&historyRows[0].result.verdict==='warn'&&$('modal').querySelector('[data-value=pinmap]')&&$('modal').querySelector('[data-value=paths]')&&" + VisibleActions,"15-pin-example");
            string pinTask = Session.Serializer().Deserialize<string>(await Eval("historyRows[0].id"));
            foreach (string key in new [] {"paths","pinmap"}) {
                if (session.Destination(pinTask,key) != Path.Combine(session.Root,pinTask,"inspect",key+".html"))
                    throw new InvalidDataException("只读量测或引脚页面未正确登记");
            }
            await Act("close");
            await Eval("$('pathSample').value='stack'");
            await Act("path-example");
            await Expect("$('modal').open&&historyRows[0].result?.paths&&$('modal').innerText.includes('八层电源')&&$('modal').innerText.includes('量测走线')&&" + VisibleActions,"15-path-example");
            await Act("close");
            await Act("go","versions");
            await Expect("$('widthLimit')&&$('revReason')&&$('revSample').value==='part'&&!$('modal').open","15-revision");
            await Eval("$('widthLimit').value='-0.3';$('widthLimit').dispatchEvent(new Event('input',{bubbles:true}));");
            await Expect("!$('revIssue').hidden&&document.querySelector('[data-action=revision-example]').disabled","15-revision-bad");
            await Eval("$('widthLimit').value='';$('widthLimit').dispatchEvent(new Event('input',{bubbles:true}));");
            await Act("revision-example");
            await Expect("$('modal').open&&historyRows[0].result?.revision&&$('modal').innerText.includes('C21190')&&$('modal').innerText.includes('查看差异图表')","15-revision-part");
            await Act("close");
            await Eval("$('widthLimit').value='.25400001';revisionInput();");
            await Act("revision-example");
            await Expect("$('modal').open&&historyRows[0].result?.verdict==='stop'&&$('modal').innerText.includes('0.25400001')&&" + VisibleActions,"15-revision-width");
            await CheckVersionPaths(true);
            await Act("close");
            await Eval("$('widthLimit').value='';revisionInput();");
            await Eval("$('onlyParts').value='R1,R1';revisionInput();");
            await Expect("!$('revIssue').hidden&&document.querySelector('[data-action=revision]').disabled","15-plan-bad");
            await Eval("$('onlyParts').value='D1';revisionInput();");
            await Act("revision-example");
            await Expect("$('modal').open&&historyRows[0].result?.verdict==='stop'&&$('modal').innerText.includes('超出只换料范围')&&$('modal').querySelector('.status').innerText==='先处理'","15-plan-stop");
            await Act("close");
            await Eval("$('onlyParts').value='';revisionInput();");
            await Eval("$('revSample').value='open';$('revSample').dispatchEvent(new Event('change',{bubbles:true}));");
            await Act("revision-example");
            await Expect("$('modal').open&&historyRows[0].result?.verdict==='stop'&&$('modal').innerText.includes('0 → 2')","15-revision-break");
            await Expect("['before-paths','after-paths'].every(k=>$('modal').querySelector('[data-value='+k+']')?.dataset.id===historyRows[0].id)&&" + VisibleActions,"15-revision-paths");
            await CheckVersionPaths(false);
            await Act("close");
            await Eval("$('revSample').value='copper';$('revSample').dispatchEvent(new Event('change',{bubbles:true}));");
            await Act("revision-example");
            await Expect("$('modal').open&&historyRows[0].result?.verdict==='warn'&&$('modal').innerText.includes('4.0257984')","15-revision-copper");
            await Act("close");
            await Act("go","library");
            await Eval("$('search').value='去耦'; $('search').dispatchEvent(new Event('input',{bubbles:true}));");
            await Expect("$('matches').querySelectorAll('details').length>0","16-search");
            await Act("go","log");
            await Expect("$('recentNow').querySelectorAll('h3').length===historyRows.length","17-history");
            await Eval("$('filter').value='主控';$('filter').dispatchEvent(new Event('input',{bubbles:true}))");
            await Expect("$('recentNow').querySelectorAll('h3').length===4","17-filter");
            object[] saved = new Session(home).Recent();
            Trace("新会话可见的真实本机摘要 "+saved.Length);
            if (saved.Length < 16) throw new InvalidDataException("旧任务摘要不足");
            await Act("go","mcu");
            await Expect("draft.cap===120&&outcome?.result?.measured===false","17-restore");
            await Act("reset");
            await Act("model");
            await Expect("$('modal').innerText.includes('本轮不会写入工程')&&$('source').selectedOptions[0].text.includes('主提案')","18-model");
            await Eval("$('source').scrollIntoView({block:'center'})");
            await Expect("$('source').value==='astra'&&$('privacy').innerText.includes('不联网')","18-default-archive");
            foreach (string mode in new [] {"openai","qwen","glm","gemini","deepseek"}) {
                string expected = LiveProvider(mode);
                if (String.IsNullOrEmpty(expected)) throw new InvalidDataException("未绑定授权目标");
                await Eval("$('source').value='"+mode+"';sourceChanged()");
                await Expect("$('source').value==='"+mode+"'&&$('reply').hidden&&$('agent').textContent.includes('授权')&&$('privacy').innerText.includes('收费')","18-"+mode);
            }
            if (LiveProvider("astra")!=null || LiveProvider("paste")!=null || LiveProvider("other")!=null)
                throw new InvalidDataException("非在线来源要求了密钥");
            await Expect("$('reply').hidden && $('agent').textContent.includes('授权')","18-contract");
            await Eval("$('source').value='paste';sourceChanged()");
            await Expect("!$('reply').hidden&&$('privacy').innerText.includes('对照 Astra')","18-paste");
            await Eval("$('source').value='paste';sourceChanged();$('reply').value='{}'");
            await Act("agent");
            await Expect("outcome?.ok===false","19-bad-proposal");
            await Act("cap","165");
            await Act("model");
            await Eval("$('source').value='paste';sourceChanged();$('reply').value=JSON.stringify({action:'去耦',target:'C1',limit_mil:220,nets:['VDD33','GND'],keep:['J1','J2','U1']})");
            await Eval("$('reply').focus(); $('agent').scrollIntoView({block:'end'})");
            await Save("19-input");
            await Act("agent");
            await Expect("outcome?.result?.agent?.source==='paste' && outcome.result.reduction===8.382","20-good-proposal");
            ClientSize=new Size(1360,850);
            await Save("21-small");
            ClientSize=new Size(1024,690);
            await Save("22-narrow");
            if (await Eval("[...document.querySelectorAll('nav button,header button')].every(b=>b.scrollWidth<=b.clientWidth+1)")!="true")
                throw new InvalidDataException("窄窗口入口内容被裁切");
            Trace("通过 窄窗口按钮文字完整");
            await Act("reset");
            await Expect("$('run').getBoundingClientRect().bottom<=innerHeight+1","22-first");
            await Act("run");
            await Expect("outcome?.result?.measured&&$('result').getBoundingClientRect().bottom<=innerHeight+1","22-result");
            await Act("practice");
            await Expect("$('modal').open&&$('modal').scrollWidth<=$('modal').clientWidth","22-practice");
            await Act("close");
            ClientSize=new Size(1920,930);
            await Eval("$('body').scrollTop=0");
            await Act("verify");
            await WaitFor("$('waiting').open",4);
            await Save("23-wait");
            await WaitFor("$('stage').textContent.includes('5 / 7')",80);
            await Save("23-progress");
            await Expect("$('modal').open && historyRows[0]?.result?.verdict==='ok' && $('modal').innerText.includes('内置样板')","24-verify");
            await Act("close");
            await Act("go","pairs");
            if (Book.Find("answers") != null) {
                await Act("answers");
                await Expect("!$('modal').open&&document.querySelector('[data-action=answers]').innerText.includes('新版同题记录')","25-answers");
            }
            await Act("pairs");
            await Expect("pairRow?.result?.experiment?.rows?.length===6&&document.querySelectorAll('.pair .warn').length===2","25-pairs");
            await Eval("document.querySelectorAll('.pair')[0].open=false;document.querySelectorAll('.pair')[2].open=true");
            await Save("25-access");
            await Act("carry","M03-1");
            await Expect("current==='adc'&&outcome?.result?.agent?.source==='pair-google'&&outcome?.result?.verdict==='warn'","26-carry-google");
            await Act("go","pairs");
            await Act("carry","M02-0");
            await Expect("current==='mcu'&&outcome?.result?.agent?.source==='pair-openai'&&outcome?.result?.verdict==='stop'","27-carry-openai");
            await Act("go","pairs");
            await Act("carry","M05-1");
            await Expect("$('modal').open&&$('modal').innerText.includes('自定义输入')","28-protect-draft");
            await Act("close");
            await Act("go","led");
            await Expect("draft.text===textLED(3.5)&&outcome.result.ohms===1000","28-preserved");
            await Act("go","mcu");
            await Act("reset");
            await Act("practice");
            await Act("try","220");
            await Expect("outcome?.result?.reduction===11.176","29-lesson");
            await Act("expand");
            await Expect("$('viewer').classList.contains('large-view')&&document.querySelector('aside').inert","30-expand");
            await Eval("(()=>{const x=$('art').querySelector('[data-net=VDD33]');for(const t of ['pointerdown','pointerup'])x.dispatchEvent(new PointerEvent(t,{bubbles:true,button:0}))})()");
            await Expect("focus==='VDD33'&&$('net').value==='VDD33'","31-picked");
            await Eval("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}))");
            await Expect("!$('viewer').classList.contains('large-view')&&!document.querySelector('aside').inert","32-escape");
            await Act("go","log");
            await WaitFor("!pending&&current==='log'",10);
            if (await Eval("previous.length>0") == "true") {
                await Act("previous","0");
                await Expect("$('modal').open&&!$('modal').querySelector('[data-action=editor]')&&$('modal').querySelector('[data-value=archived]')","33-previous");
                await Act("close");
            }
            Trace("全部通过");
        } catch (Exception ex) {
            Trace("失败 "+ex.ToString());
            ExitCode = 2;
        }
        if (ExitCode != 0) {
            try { await Save("failed"); } catch {}
        }
        while (running) await Task.Delay(300);
        Close();
    }
}
#endif
