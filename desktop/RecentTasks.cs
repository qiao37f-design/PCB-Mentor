using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;
using Map = System.Collections.Generic.Dictionary<string, object>;

// 旧记录只能提供文字摘要。不能凭它找回执行权限、程序路径或可编辑工程。
internal static class RecentTasks
{
    const int Limit = 128 * 1024;
    static readonly Regex Name = new Regex(@"\A[0-9]{8}-[0-9]{6}-[a-f0-9]{10}\z");

    internal static bool Plain(string path)
    {
        try {
            if (!Session.Local(path)) return false;
            for (var dir = new DirectoryInfo(path); dir != null; dir = dir.Parent) {
                if (!dir.Exists || (dir.Attributes & FileAttributes.ReparsePoint) != 0) return false;
            }
            return true;
        } catch (IOException) { return false; }
          catch (UnauthorizedAccessException) { return false; }
    }

    internal static bool Allowed(string root, string id)
    {
        DateTime when;
        return id != null && Name.IsMatch(id) &&
            DateTime.TryParseExact(id.Substring(0,15), "yyyyMMdd-HHmmss", CultureInfo.InvariantCulture,
                                    DateTimeStyles.None, out when) &&
            Plain(root) && Plain(Path.Combine(root, id));
    }

    static string Short(object value, int max)
    {
        string s = value as string;
        if (String.IsNullOrWhiteSpace(s) || s.Length > max || s.IndexOf('\0') >= 0)
            throw new InvalidDataException();
        return s;
    }

    static object Summary(string root, string id)
    {
        if (!Allowed(root, id)) return null;
        var file = new FileInfo(Path.Combine(root, id, "result.json"));
        if (!file.Exists || (file.Attributes & FileAttributes.ReparsePoint) != 0 ||
            file.Length == 0 || file.Length > Limit) return null;
        string raw;
        using (var stream = new FileStream(file.FullName, FileMode.Open, FileAccess.Read, FileShare.Read)) {
            file.Refresh();
            if (stream.Length > Limit || !Allowed(root, id) ||
                (file.Attributes & FileAttributes.ReparsePoint) != 0) return null;
            using (var reader = new StreamReader(stream, new UTF8Encoding(false, true), false))
                raw = reader.ReadToEnd();
        }
        var js = Session.Serializer();
        js.MaxJsonLength = Limit;
        Map report = js.DeserializeObject(raw) as Map;
        if (report == null) return null;
        var values = report["metrics"] as object[];
        if (values == null || values.Length < 1 || values.Length > 6) return null;
        var metrics = new List<string[]>();
        foreach (object v in values) {
            var pair = v as object[];
            if (pair == null || pair.Length != 2) return null;
            metrics.Add(new [] { Short(pair[0], 48), Short(pair[1], 120) });
        }
        string verdict = Short(report["verdict"], 8);
        if (verdict != "ok" && verdict != "warn" && verdict != "info" && verdict != "stop") return null;
        return new { id, title=Short(report["title"], 80), heading=Short(report["heading"], 160),
                     scope=Short(report["scope"], 100), verdict, note=Short(report["note"], 480), metrics };
    }

    internal static object[] Read(string root, ICollection<string> exclude)
    {
        var rows = new List<object>();
        if (!Plain(root)) return rows.ToArray();
        var dirs = new DirectoryInfo(root).GetDirectories();
        Array.Sort(dirs, (x,y) => String.CompareOrdinal(y.Name, x.Name));
        foreach (var dir in dirs) {
            if (rows.Count == 30) break;
            if (exclude.Contains(dir.Name)) continue;
            try {
                object item = Summary(root, dir.Name);
                if (item != null) rows.Add(item);
            } catch (Exception) {
                // 外部改写、格式不兼容或仍未写完的单条记录不妨碍其他记录显示。
            }
        }
        return rows.ToArray();
    }
}
