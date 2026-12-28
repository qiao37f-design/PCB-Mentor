using System;
using System.IO;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Windows.Forms;
using System.Resources;

[assembly: AssemblyTitle("智绘 PCB")]
[assembly: AssemblyProduct("PCB-Mentor")]
[assembly: AssemblyVersion("1.1.0.2")]
[assembly: AssemblyInformationalVersion("1.1.0-preview.2")]
[assembly: NeutralResourcesLanguage("zh-CN")]

internal static class Program
{
    internal static readonly string Assets = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "resources");
    internal static readonly string View = Path.Combine(Assets, "view");

    [STAThread]
    static int Main()
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        AppDomain.CurrentDomain.AssemblyResolve += ResolveLibrary;
        try {
            if (!File.Exists(Path.Combine(Assets, "web", "index.html")) ||
                !File.Exists(Path.Combine(Assets, "runtime", "python.exe")) ||
                !File.Exists(Path.Combine(View, "WebView2Loader.dll")))
                throw new FileNotFoundException();
            return Start();
        } catch (Exception e) {
            Failed(e);
            return 1;
        }
    }

    // 加载器只查找包内这两个固定文件，禁止根据用户输入加载任意程序集。
    private static Assembly ResolveLibrary(object sender, ResolveEventArgs ev)
    {
        string name = new AssemblyName(ev.Name).Name;
        if (name != "Microsoft.Web.WebView2.Core" && name != "Microsoft.Web.WebView2.WinForms") return null;
        string path = Path.Combine(View, name + ".dll");
        return File.Exists(path) ? Assembly.LoadFrom(path) : null;
    }

    [MethodImpl(MethodImplOptions.NoInlining)]
    private static int Start()
    {
        using (Studio studio = new Studio()) {
            Application.Run(studio);
            return studio.ExitCode;
        }
    }

    internal static void Failed(Exception e)
    {
        string message = "智绘 PCB 未能启动。请把整个压缩包解压到本机，再双击程序。请保留旁边的 resources 文件夹。\n\n"
            + "如缺少 Microsoft Edge WebView2 运行时，请从微软官网获取 x64 版本。\n"
            + "https://developer.microsoft.com/microsoft-edge/webview2/\n\n诊断类型 · " + e.GetType().Name;
#if QUALITY_TEST
        File.WriteAllText(Path.Combine(Assets, "failure.txt"), e.ToString());
#else
        MessageBox.Show(message, "智绘 PCB", MessageBoxButtons.OK, MessageBoxIcon.Warning);
#endif
    }
}
