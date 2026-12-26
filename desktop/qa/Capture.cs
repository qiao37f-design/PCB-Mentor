// 单独编译的本机验收窗口。正式程序不包含本文件或脚本调试入口。
#if QUALITY_TEST
using System;
using System.IO;
using System.Drawing;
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

    async Task Expect(string expr, string label)
    {
        await WaitFor("!pending && !$('waiting').open && (" + expr + ")", 120);
        Trace("通过 "+label);
        await Save(label);
    }

    async void TestPage(object source, CoreWebView2NavigationCompletedEventArgs ev)
    {
        if (!ev.IsSuccess) return;
        try {
            await WaitFor("document.documentElement.dataset.ready==='true'",20);
            await Save("00-start");
            await Act("run");
            await Expect("outcome?.result?.reduction===11.176","01-220");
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
            await Act("go","adc");
            await Act("run");
            await Expect("outcome?.result?.verdict==='warn'","06-gap");
            await Act("variant","continuous");
            await Act("run");
            await Expect("outcome?.result?.verdict==='ok'","06-continuous");
            await Act("variant","unknown");
            await Act("run");
            await Expect("outcome?.result?.verdict==='info'","07-unknown");
            await Act("go","fault");
            await Act("variant","rejected");
            await Act("run");
            await Expect("outcome?.result?.verdict==='stop'","08-rejected");
            await Act("variant","repair");
            await Act("run");
            await Expect("outcome?.result?.verdict==='ok'","09-repair");
            await Act("go","led");
            await Act("run");
            await Expect("outcome?.result?.ohms===2000","10-led");
            await Act("prepare");
            await Save("11-confirm");
            await Eval("document.querySelector('button[data-action=build]').scrollIntoView({block:'end'})");
            await Act("close");
            await Act("current","1");
            await Act("run");
            await Expect("outcome?.ok===false","12-limited");
            await Act("current","4");
            await Act("run");
            await Expect("outcome?.result?.ohms===1000","13-four");
            await Act("go","stack");
            await Act("run");
            await Expect("outcome?.result?.verdict==='warn'","13-slot");
            await Act("variant","patch");
            await Act("run");
            await Expect("outcome?.result?.verdict==='ok'","14-stack");
            await Act("go","project");
            await Save("15-project");
            await Act("go","library");
            await Eval("$('search').value='去耦'; $('search').dispatchEvent(new Event('input',{bubbles:true}));");
            await Expect("$('matches').querySelectorAll('details').length>0","16-search");
            await Act("go","log");
            await Save("17-history");
            await Act("go","mcu");
            await Act("model");
            await Save("18-model");
            await Eval("$('source').scrollIntoView({block:'center'})");
            await Eval("$('source').value='deepseek';sourceChanged()");
            await Expect("$('reply').hidden && $('agent').textContent.includes('授权')","18-contract");
            await Eval("$('source').value='paste';sourceChanged()");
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
            ClientSize=new Size(1920,930);
            await Act("verify");
            await WaitFor("$('waiting').open",4);
            await Save("23-wait");
            await WaitFor("$('stage').textContent.includes('5 / 7')",80);
            await Save("23-progress");
            await Expect("$('modal').open && historyRows[0]?.result?.verdict==='ok'","24-verify");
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
