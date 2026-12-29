using System;
using System.Diagnostics;
using System.Security.Cryptography;
using System.IO;
using System.Text;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using Map = System.Collections.Generic.Dictionary<string, object>;

internal sealed class BoundPage
{
    internal readonly string Name, Digest;
    internal readonly long Length;
    internal BoundPage(string name, long length, string digest)
    {
        Name = name;
        Length = length;
        Digest = digest;
    }
}

internal sealed class Session
{
    internal readonly string Root;
    internal string Eda = "", Project = "", Candidate = "", Projects = "";
    private readonly Map records = new Map();
    private readonly Map designs = new Map();
    private readonly Map pathPages = new Map();

    // 只保留一次已批准的真实工程预览。网页和历史记录都不能构造这份绑定。
    private string wireId, wireFile, wireEda, wireHash, wireScope;
    internal void ClearWire()
    {
        wireId = wireFile = wireEda = wireHash = wireScope = null;
    }

    static string ReadWire(string folder, string digest)
    {
        if (!System.Text.RegularExpressions.Regex.IsMatch(digest, @"\A[a-f0-9]{64}\z") ||
            !RecentTasks.Plain(folder)) throw new InvalidDataException();
        string path = Path.Combine(folder, "proposal.json");
        var info = new FileInfo(path);
        if (!info.Exists || info.Length < 2 || info.Length > 1024 * 1024 ||
            (info.Attributes & FileAttributes.ReparsePoint) != 0) throw new InvalidDataException();
        // 解析与摘要共用一次读取。写入进程仍需用同一摘要独立复核。
        using (var stream = File.OpenRead(path))
        using (var reader = new BinaryReader(stream))
        using (var sha = SHA256.Create()) {
            byte[] bytes = reader.ReadBytes(1024 * 1024 + 1);
            if (bytes.Length != info.Length ||
                BitConverter.ToString(sha.ComputeHash(bytes)).Replace("-","").ToLowerInvariant() != digest)
                throw new InvalidDataException();
            return new UTF8Encoding(false,true).GetString(bytes);
        }
    }

    // 避免控制符、方向符或隐形换行改变原生窗口中的工程名和授权对象。
    static bool Displayable(string text)
    {
        return !String.IsNullOrWhiteSpace(text) && !System.Text.RegularExpressions.Regex.IsMatch(
            text, @"[\p{Cc}\p{Cf}\p{Zl}\p{Zp}]");
    }

    // 只以十进制数字核对。提案可能将 320 记作 320.0，但不能交换坐标、调换顺序或暗中舍入。
    internal static string Obstacles(Map source, string key)
    {
        // 未开启高级选项时，旧请求可省略该字段。提案和回执必须明确返回数组。
        if (!source.ContainsKey(key)) {
            if (key=="obstacles" && source.ContainsKey("assist")) return "";
            throw new InvalidDataException();
        }
        var rows = source[key] as System.Collections.IList;
        if (rows == null || rows.Count > 4) throw new InvalidDataException();
        var labels = new System.Collections.Generic.List<string>();
        foreach (object value in rows) {
            var row = value as System.Collections.IList;
            if (row == null || row.Count != 4) throw new InvalidDataException();
            var numbers = new decimal[4];
            for (int i=0;i<4;i++) {
                object item = row[i];
                // WebView 普通 JSON 数字由 JavaScriptSerializer 解析为 int 或 decimal。
                if (!(item is int || item is decimal)) throw new InvalidDataException();
                decimal n = Convert.ToDecimal(item);
                if (n < -1000000m || n > 1000000m || decimal.Round(n,4)!=n)
                    throw new InvalidDataException();
                numbers[i] = n;
            }
            if (numbers[0]>=numbers[2] || numbers[1]>=numbers[3]) throw new InvalidDataException();
            string label = String.Format(System.Globalization.CultureInfo.InvariantCulture,
                "({0:0.####}, {1:0.####}) → ({2:0.####}, {3:0.####})",numbers[0],numbers[1],numbers[2],numbers[3]);
            if (labels.Contains(label)) throw new InvalidDataException();
            labels.Add(label);
        }
        return labels.Count==0 ? "" : "\n\n附加禁行区（工程 mil，左下 → 右上）\n" +
            String.Join("\n",labels) + "\n仅约束本次新增走线，不写入 EDA 禁布规则。";
    }

    internal void BindWire(string id, Map packet, Map result)
    {
        ClearWire();
        if (Field(packet,"op") != "wire-plan" || !Object.Equals(packet["approved"], true) ||
            Field(packet,"project") != Project || Field(packet,"eda") != Eda ||
            !Displayable(Project) || !Displayable(Eda) || !RecentTasks.Allowed(Root,id) ||
            Field(result,"wire") != "plan" || (Field(result,"verdict") != "info" && Field(result,"verdict") != "ok") ||
            !Object.Equals(result["routing"],true)) throw new InvalidDataException();
        string hash = Field(result,"wire_digest");
        string folder = Path.Combine(Root,id);
        var js = Serializer();
        Map plan = js.DeserializeObject(ReadWire(folder,hash)) as Map;
        string zones = Obstacles((Map)packet["data"],"obstacles");
        if (!plan.ContainsKey("obstacles") || zones!=Obstacles(plan,"obstacles") ||
            zones!=Obstacles(result,"wire_obstacles")) throw new InvalidDataException();
        var nets = plan["nets"] as object[];
        var summary = plan["summary"] as Map;
        var ops = plan["ops"] as object[];
        if (Field(plan,"stage") != "preview" || !Object.Equals(plan["verified"],false) ||
            nets == null || nets.Length < 1 || nets.Length > 12 || summary == null ||
            ops == null || ops.Length == 0 || !Object.Equals(ops.Length,summary["tracks"]) ||
            !Object.Equals(summary["tracks"],result["wire_tracks"]) ||
            !Object.Equals(summary["added_mm"],result["wire_mm"]) ||
            !(summary["assist"] is bool) || !Object.Equals(summary["assist"],result["wire_ai"]) ||
            !Object.Equals(summary["assist"],((Map)packet["data"])["assist"]) ||
            js.Serialize(nets) != js.Serialize(result["wire_nets"])) throw new InvalidDataException();
        var names = new System.Collections.Generic.List<string>();
        foreach (object item in nets) {
            string name = item as string;
            if (!Displayable(name) || name.Length > 64 || names.Contains(name)) throw new InvalidDataException();
            names.Add(name);
        }
        object mm = summary["added_mm"];
        if (!(mm is decimal || mm is int || mm is double) || !(Convert.ToDouble(mm) > 0) ||
            Double.IsInfinity(Convert.ToDouble(mm))) throw new InvalidDataException();
        wireScope = "目标网络 " + names.Count + " 个\n  • " + String.Join("\n  • ",names) +
            "\n新增 " + ops.Length + " 段，共 " + js.Serialize(mm) + " mm\n" +
            ((bool)summary["assist"] ? "智绘规则 + 本机 AI 辅助排序" : "智绘规则") + zones;
        wireHash = hash;
        wireFile = Project;
        wireEda = Eda;
        wireId = id;
    }

    internal Map ApplyWire(string id, Func<string,bool> confirm)
    {
        if (String.IsNullOrEmpty(id) || id != wireId || Project != wireFile || Eda != wireEda ||
            !RecentTasks.Allowed(Root,id)) throw new InvalidDataException();
        ReadWire(Path.Combine(Root,id),wireHash);
        string path = Path.Combine(Root,id,"proposal.json");
        if (!confirm("确认仅在新副本中布线？请核对已关闭的授权工程和新增走线。\n\n" +
            wireFile + "\n\n" + wireScope + "\n\n只增加走线，不移动元件，不删除原线。将保存、重开并复查。"))
            return null;
        var packet = new Map { {"op","wire-apply"}, {"approved",true}, {"project",wireFile}, {"eda",wireEda},
            {"proposal",path}, {"proposal_sha256",wireHash}, {"data",new Map()} };
        // 写入前消耗授权。超时、进程中止、缺少回执都不能重发同一提案。
        ClearWire();
        return packet;
    }

    internal Session(string home)
    {
        Root = Path.Combine(home, "Runs");
        Directory.CreateDirectory(Root);
        if (!RecentTasks.Plain(Root)) throw new InvalidDataException();
        foreach (string candidate in new [] {
            Environment.GetEnvironmentVariable("LCEDA_PRO"),
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "lceda-pro", "lceda-pro.exe"),
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "lceda-pro", "lceda-pro.exe"),
            @"D:\EDA-V4\lceda-pro\lceda-pro.exe" }) {
            if (Local(candidate) && File.Exists(candidate) && Path.GetFileName(candidate).ToLowerInvariant() == "lceda-pro.exe") {
                Eda = candidate;
                break;
            }
        }
        string root = Environment.GetEnvironmentVariable("PCB_MENTOR_PROJECTS");
        if (Local(root) && Directory.Exists(root)) Projects = root;
    }

    internal static bool Local(string path)
    {
        if (String.IsNullOrWhiteSpace(path) || !Path.IsPathRooted(path) || path.StartsWith(@"\\")) return false;
        try {
            return new DriveInfo(Path.GetPathRoot(path)).DriveType == DriveType.Fixed;
        } catch { return false; }
    }

    // 只允许随包文件。网页只能选操作，不能提交路径、网址或应当信任的摘要。
    internal static string Document(string dir, BoundPage page)
    {
        string path = Path.Combine(dir, page.Name);
        if (!RecentTasks.Plain(dir) || !File.Exists(path) ||
            (File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0)
            throw new FileNotFoundException();
        using (var stream = File.OpenRead(path))
        using (var algorithm = SHA256.Create()) {
            if (stream.Length != page.Length ||
                BitConverter.ToString(algorithm.ComputeHash(stream)).Replace("-","").ToLowerInvariant() !=
                    page.Digest)
                throw new InvalidDataException();
        }
        return path;
    }

    internal Map State()
    {
        return new Map { {"wire_ready",wireId != null}, {"answers", Book.Find("answers") != null}, {"eda",Eda}, {"project",Project}, {"candidate",Candidate}, {"projects",Projects}, {"root",Root} };
    }

    internal static string Field(Map obj, string key)
    {
        object value;
        return obj.TryGetValue(key, out value) ? value as string ?? "" : "";
    }

    internal static JavaScriptSerializer Serializer()
    {
        return new JavaScriptSerializer { MaxJsonLength=1024*1024, RecursionLimit=32 };
    }

    internal async Task<Map> Run(Map packet, Action<string> stage)
    {
        if (!RecentTasks.Plain(Root)) throw new InvalidDataException();
        string id = DateTime.Now.ToString("yyyyMMdd-HHmmss", System.Globalization.CultureInfo.InvariantCulture) + "-" + Guid.NewGuid().ToString("N").Substring(0,10);
        string output = Path.Combine(Root, id);
        var start = new ProcessStartInfo {
            FileName=Path.Combine(Program.Assets, "runtime", "python.exe"),
            WorkingDirectory=Path.Combine(Program.Assets, "engine"),
            Arguments="-I -B -u -X utf8 -m src.studio.worker \"" + output + "\"",
            RedirectStandardInput=true, RedirectStandardError=true, RedirectStandardOutput=true,
            CreateNoWindow=true, UseShellExecute=false,
            StandardOutputEncoding=Encoding.UTF8, StandardErrorEncoding=Encoding.UTF8
        };
        foreach (string name in new [] { "GEMINI_API_KEY", "DEEPSEEK_API_KEY", "BRIDGE_API_KEY", "OPENAI_API_KEY",
                "DASHSCOPE_API_KEY", "QWEN_API_KEY", "ZHIPUAI_API_KEY", "GLM_API_KEY", "ZAI_API_KEY", "GOOGLE_API_KEY",
                "PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP", "PCB_MENTOR_PROJECTS", "LCEDA_PRO" })
            start.EnvironmentVariables.Remove(name);
        var js = Serializer();
        byte[] body = Encoding.UTF8.GetBytes(js.Serialize(packet));
        // 数据序列化完成后就移除授权信息，避免由异步任务继续保留。
        var requestData = packet.ContainsKey("data") ? packet["data"] as Map : null;
        if (requestData != null) { requestData.Remove("key"); requestData.Remove("consent"); }
        if (body.Length > 32768) { Array.Clear(body, 0, body.Length); throw new InvalidDataException(); }
        Map last = null;
        using (Process job = Process.Start(start)) {
            // 同步引擎只有标准输入一条请求。不断读取两条输出流，避免长任务被系统缓冲区阻塞。
            var error = job.StandardError.ReadToEndAsync();
            try {
                await job.StandardInput.BaseStream.WriteAsync(body, 0, body.Length);
            } finally {
                Array.Clear(body, 0, body.Length);
                job.StandardInput.Close();
            }
            string line;
            while ((line = await job.StandardOutput.ReadLineAsync()) != null) {
                Map msg = js.Deserialize<Map>(line);
                if (msg.ContainsKey("progress")) stage(Field(msg, "progress"));
                else if (msg.ContainsKey("ok")) last = msg;
            }
            await error;
            await Task.Run(() => job.WaitForExit());
            if (last == null || (job.ExitCode != 0 && !Object.Equals(last["ok"], false))) {
                last = new Map { {"ok",false}, {"error","计算进程没有返回完整结果，请先核对本次记录。请勿重复写入。"} };
            }
        }
        records.Add(id, output);
        if (Object.Equals(last["ok"],true) && last.ContainsKey("result")) {
            var result = last["result"] as Map;
            if (result != null) {
                var sides = result.ContainsKey("path_pages") ? result["path_pages"] as Map : null;
                // 页面失败时可能已经留下部分文件，只有工作进程明确返回成功的页面才可打开。
                var pages = new Map();
                if (result.ContainsKey("paths")) pages["paths"] = result["paths"];
                if (result.ContainsKey("pins")) pages["pinmap"] = result["pins"];
                string op = Field(packet,"op");
                if (op == "wire-plan" && Field(result,"wire") == "plan" && Field(result,"verdict") != "stop") {
                    try {
                        BindWire(id,packet,result);
                        last["wire_ready"] = true;
                    } catch (Exception) {
                        ClearWire();
                        last["wire_ready"] = false;
                    }
                }
                if (op == "wire-apply" && Field(result,"wire") == "applied" && Field(result,"verdict") == "ok")
                    pages["editable"] = true;
                if (op == "route-example" || op == "build" || op == "wire-example" || op == "wire-plan" || op == "wire-apply")
                    pages["routing"] = result.ContainsKey("routing") && Object.Equals(result["routing"], true);
                if (sides != null) {
                    foreach (string side in new [] {"before","after"})
                        if (sides.ContainsKey(side)) pages[side+"-paths"] = sides[side];
                }
                pathPages.Add(id, pages);
            }
        }
        if (Field(packet,"op") == "build" && Object.Equals(last["ok"],true))
            designs.Add(id, Field(packet,"eda"));
        last["id"] = id;
        return last;
    }

    internal object[] Recent()
    {
        return RecentTasks.Read(Root, records.Keys);
    }

    internal string EditFile(string id)
    {
        if (!RecentTasks.Allowed(Root, id)) throw new InvalidDataException();
        if (!designs.ContainsKey(id) || !records.ContainsKey(id)) throw new InvalidDataException();
        var root = new DirectoryInfo(Path.Combine((string)records[id], "editable"));
        DirectoryInfo[] children = root.GetDirectories();
        if ((root.Attributes & FileAttributes.ReparsePoint) != 0 || children.Length != 1 ||
            (children[0].Attributes & FileAttributes.ReparsePoint) != 0 ||
            !System.Text.RegularExpressions.Regex.IsMatch(children[0].Name, "^PM-[a-f0-9]{12}$"))
            throw new InvalidDataException();
        FileInfo[] files = children[0].GetFiles("*.eprj3");
        if (files.Length != 1 || files[0].Name != children[0].Name + ".eprj3" ||
            (files[0].Attributes & FileAttributes.ReparsePoint) != 0) throw new InvalidDataException();
        return files[0].FullName;
    }

    internal Map EditRequest(string id)
    {
        string file = EditFile(id);
        return new Map { {"op","edit"}, {"approved",true}, {"eda",designs[id]}, {"project",file} };
    }

    // 旧记录只允许打开固定任务目录。本次产生的报告仍需登记后才能直接打开。
    internal string Destination(string id, string which)
    {
        if (!RecentTasks.Plain(Root)) throw new InvalidDataException();
        string destination = Root;
        if (which != "root" && !RecentTasks.Allowed(Root, id)) throw new InvalidDataException();
        if (which == "archived") {
            destination = Path.Combine(Root,id);
        } else if (which != "root") {
            if (!records.ContainsKey(id)) throw new InvalidDataException();
            string folder = (string)records[id];
            switch (which) {
                case "report": destination = Path.Combine(folder, "report.html"); break;
                case "paths":
                case "pinmap":
                case "routing":
                case "before-paths":
                case "after-paths":
                    // 只用本次成功登记的固定方向，拒绝失败页面、历史任务和任意文件名。
                    var pages = pathPages.ContainsKey(id) ? (Map)pathPages[id] : null;
                    if (pages == null || !pages.ContainsKey(which) || !Object.Equals(pages[which], true))
                        throw new InvalidDataException();
                    destination = which == "routing"
                        ? Path.Combine(designs.ContainsKey(id) ? Path.Combine(folder, "board") : folder, "route-plan.html")
                        : which == "pinmap" || which == "paths"
                        ? Path.Combine(folder, "inspect", which+".html")
                        : Path.Combine(folder, which, "paths.html");
                    break;
                case "checks": destination = Path.Combine(folder, "checks", "index.html"); break;
                case "stack": destination = Path.Combine(folder, "stack", "index.html"); break;
                case "folder": destination = folder; break;
                case "editable":
                    if (!pathPages.ContainsKey(id) || !((Map)pathPages[id]).ContainsKey("editable"))
                        throw new InvalidDataException();
                    destination = Path.Combine(folder, "editable");
                    break;
                case "design":
                    destination = Path.GetDirectoryName(EditFile(id));
                    break;
                default: throw new InvalidDataException();
            }
        }
        if (which == "report" || which == "checks" || which == "stack" || which == "pinmap" || which == "paths"
            || which == "routing" || which == "before-paths" || which == "after-paths") {
            if (!RecentTasks.Plain(Path.GetDirectoryName(destination)) || !File.Exists(destination) ||
                (File.GetAttributes(destination) & FileAttributes.ReparsePoint) != 0) throw new FileNotFoundException();
        } else if (!RecentTasks.Plain(destination)) throw new DirectoryNotFoundException();
        return destination;
    }

    internal void Open(string id, string which)
    {
        Process.Start(new ProcessStartInfo(Destination(id, which)) { UseShellExecute=true });
    }
}
