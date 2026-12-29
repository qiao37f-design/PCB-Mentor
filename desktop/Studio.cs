using System;
using System.IO;
using System.Drawing;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;
using Map = System.Collections.Generic.Dictionary<string, object>;

internal sealed partial class Studio : Form
{
    const string Page = "https://mentor.invalid/index.html";
    readonly WebView2 web = new WebView2();
    readonly Session session;
    readonly string home;
    bool running;
    internal int ExitCode;

    internal Studio()
    {
        Text = "智绘 PCB   ·   PCB-Mentor";
        Font = new Font("Microsoft YaHei UI", 10);
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        AutoScaleMode = AutoScaleMode.None;
        Rectangle area = Screen.PrimaryScreen.WorkingArea;
        float dpi;
        using (Graphics g = CreateGraphics()) dpi = g.DpiX / 96f;
        Size = new Size(Math.Min(area.Width, (int)(1380 * dpi)), Math.Min(area.Height, (int)(900 * dpi)));
        MinimumSize = new Size(Math.Min(area.Width, 790), Math.Min(area.Height, 565));
        StartPosition = FormStartPosition.CenterScreen;
        BackColor = Color.FromArgb(240,245,249);
        home = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "PCB-Mentor");
#if QUALITY_TEST
        home = Path.Combine(Program.Assets, "qa");
        ConfigureTest();
#endif
        session = new Session(home);
        web.Dock = DockStyle.Fill;
        Controls.Add(web);
        Shown += Initialize;
        FormClosing += (s, ev) => {
            if (running && ev.CloseReason == CloseReason.UserClosing) {
                ev.Cancel = true;
                MessageBox.Show(this, "当前任务还在运行，请等待回执再退出。", Text);
            }
        };
    }

    private async void Initialize(object sender, EventArgs args)
    {
        try {
            CoreWebView2Environment.SetLoaderDllFolderPath(Program.View);
            var environment = await CoreWebView2Environment.CreateAsync(null, Path.Combine(home, "WebView"));
            await web.EnsureCoreWebView2Async(environment);
            var core = web.CoreWebView2;
            var settings = core.Settings;
            settings.AreDevToolsEnabled = false;
            settings.AreDefaultContextMenusEnabled = false;
            settings.AreBrowserAcceleratorKeysEnabled = false;
            settings.AreHostObjectsAllowed = false;
            settings.IsGeneralAutofillEnabled = false;
            settings.IsPasswordAutosaveEnabled = false;
            settings.IsStatusBarEnabled = false;
            settings.IsZoomControlEnabled = false;
            web.AllowExternalDrop = false;
            core.NewWindowRequested += (s,e) => e.Handled = true;
            core.DownloadStarting += (s,e) => e.Cancel = true;
            core.PermissionRequested += (s,e) => e.State = CoreWebView2PermissionState.Deny;
            core.FrameNavigationStarting += (s,e) => e.Cancel = true;
            core.NavigationStarting += (s,e) => e.Cancel = e.Uri != Page;
            core.SetVirtualHostNameToFolderMapping("mentor.invalid", Path.Combine(Program.Assets, "web"),
                                                   CoreWebView2HostResourceAccessKind.Deny);
            core.WebMessageReceived += (s,e) => {
                if (e.Source != Page || running) return;
                string raw = e.WebMessageAsJson;
                if (raw.Length > 32000) return;
                running = true;
                // 在消息回调结束后打开原生对话框，避免浏览器回调内产生嵌套消息循环。
                BeginInvoke(new Action(() => Receive(raw)));
            };
            core.NavigationCompleted += (s,e) => {
                if (!e.IsSuccess && !IsDisposed) {
                    ExitCode = 1;
                    Program.Failed(new InvalidDataException());
                    Close();
                }
            };
#if QUALITY_TEST
            core.NavigationCompleted += TestPage;
#endif
            core.Navigate(Page);
        } catch (Exception ex) {
            if (IsDisposed) return;
            ExitCode = 1;
            Program.Failed(ex);
            Close();
        }
    }

    private void Send(object reply)
    {
        if (!IsDisposed && web.CoreWebView2 != null)
            web.CoreWebView2.PostWebMessageAsJson(Session.Serializer().Serialize(reply));
    }

    private async void Receive(string raw)
    {
        object answer;
        try {
            var req = Session.Serializer().Deserialize<Map>(raw);
            answer = await Dispatch(req);
        } catch (Exception ex) {
#if QUALITY_TEST
            File.AppendAllText(Path.Combine(home, "error.txt"), ex.ToString());
#endif
            answer = new { ok=false, error="操作没有完成，请检查文件位置和解压目录。诊断类型 · " + ex.GetType().Name };
        }
        running = false;
        Send(answer);
    }

    // 只有程序登记过的型号才显示原生密钥框，网页不能更改目标主机或型号。
    static string LiveProvider(string mode)
    {
        switch (mode) {
            case "openai": return "OpenAI API · gpt-6.3-astra";
            case "gemini": return "Google · gemini-3.5-flash-lite";
            case "deepseek": return "DeepSeek · deepseek-flash";
            case "qwen": return "阿里云百炼（北京）· qwen-plus";
            case "glm": return "智谱开放平台 · glm-4.7";
            default: return null;
        }
    }

    private bool ConfirmWire(string notice)
    {
        return MessageBox.Show(this,notice,Text,MessageBoxButtons.OKCancel,MessageBoxIcon.Question,
            MessageBoxDefaultButton.Button2) == DialogResult.OK;
    }

    // 来自页面的参数只有教学选项和任务编号。工程、程序、提案位置及批准摘要一律由原生会话确定。
    internal static bool WireFields(Map req, Map data)
    {
        string op = Session.Field(req,"op");
        if (req.Count != 3 || !req.ContainsKey("data") || !req.ContainsKey("id") || !(req["id"] is string))
            return false;
        // 训练只能使用内置合成题，不接受工程、参数文件或输出位置。
        if (op == "train-local") return data.Count == 0 && Session.Field(req,"id") == "";
        if (op == "wire-apply") return data.Count == 0 && Session.Field(req,"id") != "";
        if (Session.Field(req,"id") != "" || !data.ContainsKey("assist") || !(data["assist"] is bool))
            return false;
        if (op == "wire-plan") {
            if (data.Count==1) return true;
            if (data.Count!=2 || !data.ContainsKey("obstacles")) return false;
            try { Session.Obstacles(data,"obstacles"); return true; }
            catch (InvalidDataException) { return false; }
        }
        if (op != "wire-example") return false;
        if (data.Count == 1) return true;
        if (data.Count != 2) return false;
        if (data.ContainsKey("detour")) return data["detour"] is bool;
        string challenge = Session.Field(data,"challenge");
        return challenge == "double" || challenge == "blocked";
    }

    private async Task<object> Dispatch(Map req)
    {
        string op = Session.Field(req, "op");
        if (op == "wire-clear" && req.Count==1) {
            session.ClearWire();
            return new { ok=true };
        }
        if (op == "state") return new { ok=true, state=session.State() };
        if (op == "recent") return new { ok=true, rows=await Task.Run(() => session.Recent()) };
        BoundPage page = Book.Find(op);
        if (page != null) {
            string name = page.Name;
            try {
                string path = Session.Document(AppDomain.CurrentDomain.BaseDirectory, page);
#if QUALITY_TEST
                if (op == "lab") await CheckLabPage(path);
                Trace("已检查随包文件 "+name);
#else
                System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(path) { UseShellExecute=true });
#endif
                return new { ok=true };
            } catch (IOException) {
                return new { ok=false, error="请完整解压同一版本。"+name+" 必须与程序在同一目录。" };
            } catch (InvalidDataException) {
                return new { ok=false, error=name+" 内容与程序不匹配，请从原压缩包完整解压到新目录。" };
            } catch (System.ComponentModel.Win32Exception) {
                return new { ok=false, error="请用浏览器打开程序同目录中的「"+name+"」。" };
            }
        }
        if (op == "open") {
            session.Open(Session.Field(req,"id"), Session.Field(req,"which"));
            return new { ok=true };
        }
        if (op == "copy") {
            string text = Session.Field(req,"text");
            if (text.Length < 1 || text.Length > 6000) throw new InvalidDataException();
            Clipboard.SetText(text);
            return new { ok=true, copied=true };
        }
        if (op == "choose") {
            string key = Session.Field(req,"kind");
            if (key != "eda" && key != "project" && key != "candidate" && key != "projects") throw new InvalidDataException();
            string file = Chooser.Pick(this, key, Session.Field(session.State(), key));
            if (file != null) {
                if (!Session.Local(file)) return new {ok=false,error="请选择本机固定磁盘上的文件或目录。"};
                if (key == "eda" || key == "project") session.ClearWire();
                if (key == "eda") {
                    if (Path.GetFileName(file).ToLowerInvariant() != "lceda-pro.exe")
                        return new {ok=false,error="请选择官方专业版 lceda-pro.exe。"};
                    session.Eda = file;
                } else if (key == "project") session.Project = file;
                else if (key == "candidate") session.Candidate = file;
                else session.Projects = file;
            }
            return new { ok=true, state=session.State() };
        }
        object value;
        Map data = req.TryGetValue("data",out value) ? value as Map : new Map();
        if (data == null || data.ContainsKey("key") || data.ContainsKey("consent")) throw new InvalidDataException();
        // 自定义几何永远不进入建板确认，包括在已知方式旁夹带的矩形。
        if (op == "build" && (!data.ContainsKey("text") || !(data["text"] is string)
            || data.Count != (data.ContainsKey("routing") ? 2 : 1)
            || (data.ContainsKey("routing") && Session.Field(data, "routing") == "custom")))
            throw new InvalidDataException("自定义禁行区仅供离线试布线。");
        var packet = new Map { {"op",op}, {"data",data} };
        if (op == "train-local") {
            if (!WireFields(req,data)) return new {ok=false,error="本机训练只接受内置练习，请重新打开训练窗口。"};
        } else if (op == "wire-example" || op == "wire-plan" || op == "wire-apply") {
            if (!WireFields(req,data)) return new {ok=false,error="布线选项不匹配，请从「我的工程」重新选择。"};
            if (op != "wire-example") {
                if (!File.Exists(session.Project) || !File.Exists(session.Eda))
                    return new {ok=false,error="请先选择已关闭的 .eprj3 工程副本和专业版程序。"};
                if (op == "wire-plan") {
                    if (!ConfirmWire("确认已获授权且工程已关闭？\n\n" + session.Project +
                        "\n\n只在新复制的工程中读取板图和规则检查结果。此步不会写入走线。\n" +
                        ((bool)data["assist"] ? "本机 AI 辅助排序，不联网。" : "使用智绘规则，不联网。") + Session.Obstacles(data,"obstacles")))
                        return new {ok=false,cancelled=true};
                    session.ClearWire();
                    packet["approved"] = true;
                    packet["project"] = session.Project;
                    packet["eda"] = session.Eda;
                } else {
                    try {
                        packet = session.ApplyWire(Session.Field(req,"id"),ConfirmWire);
                    } catch (Exception) {
                        session.ClearWire();
                        return new {ok=false,error="该预览已失效或工程选择已变更。请核对工程后重新预览。"};
                    }
                    if (packet == null) return new {ok=false,cancelled=true};
                }
            }
        } else if (op == "edit") {
            packet = session.EditRequest(Session.Field(req,"id"));
        } else if (op == "case") {
            string mode = Session.Field(data,"mode");
            string provider = LiveProvider(mode);
            if (provider != null) {
                string key = Chooser.AskKey(this, provider);
                if (key == null) return new { ok=false, cancelled=true };
                data["key"] = key;
                data["consent"] = true;
            }
        } else if (op != "route-example" && op != "verify" && op != "pairs" && op != "pin-example" && op != "path-example" && op != "revision-example") {
            if (op != "doctor" && op != "inspect" && op != "revision" && op != "build") throw new InvalidDataException();
            if (!File.Exists(session.Eda)) return new {ok=false,error="请先在「我的工程」里选择专业版程序。"};
            if (op == "inspect" && !File.Exists(session.Project))
                return new {ok=false,error="请先选择已关闭的 .eprj3 工程副本。"};
            if (op == "revision" && (!File.Exists(session.Project) || !File.Exists(session.Candidate) ||
                String.Equals(session.Project,session.Candidate,StringComparison.OrdinalIgnoreCase)))
                return new {ok=false,error="请先选择分别保存在两个目录的改前、改后 .eprj3 副本。"};
            if (op == "build" && !Directory.Exists(session.Projects))
                return new {ok=false,error="请选择专业版全离线模式下设置的默认工程目录。"};
            if (op != "doctor") {
                string strategy = "";
                if (op == "build") {
                    // 由本机窗口显示将要采用的条件，网页不能替换确认文字或传入任意几何对象。
                    string selected = data.ContainsKey("routing") ? Session.Field(data,"routing") : "template";
                    switch (selected) {
                        case "template": strategy = "沿用基准路线"; break;
                        case "learned": strategy = "自主搜索，无附加禁行区"; break;
                        case "avoid": strategy = "自主搜索，避开教学矩形 (278, -345) 至 (320, -305) mil"; break;
                        default: throw new InvalidDataException();
                    }
                }
                string notice = op == "revision"
                    ? "确认这两份工程均已授权、已关闭，且是同一块板的两个版本？\n\n改前　" + session.Project +
                      "\n\n改后　" + session.Candidate +
                      "\n\n仅打开另行复制的文件，分别核对摘要。两份临时工程和比较结果保存在本机。"
                    : op == "inspect"
                    ? "确认这是已授权且已关闭的工程副本？\n\n" + session.Project + "\n\n只打开新复制的文件，核对原件摘要，记录只保存在本机。"
                    : "确认使用以下需求新建指示板？\n\n" + Session.Field(data,"text") +
                      "\n\n布线方式　" + strategy +
                      "\n\n请确认这是全离线默认工程目录\n" + session.Projects +
                      "\n\n程序将创建单独的空白底稿，并在独立副本上绘图。不会改动已有工程。";
                if (MessageBox.Show(this, notice, Text, MessageBoxButtons.OKCancel, MessageBoxIcon.Question,
                                    MessageBoxDefaultButton.Button2) != DialogResult.OK) return new { ok=false, cancelled=true };
            }
            packet["approved"] = true;
            packet["eda"] = session.Eda;
            if (op == "inspect" || op == "revision") packet["project"] = session.Project;
            if (op == "revision") packet["candidate"] = session.Candidate;
            if (op == "build") packet["projects"] = session.Projects;
        }
        return await session.Run(packet, message => Send(new { progress=message }));
    }
}
