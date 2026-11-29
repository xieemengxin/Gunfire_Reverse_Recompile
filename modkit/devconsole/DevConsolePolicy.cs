// 开发控制台的纯逻辑（不碰 Unity，离线可测）：开关、投递文件的模式头、送进逻辑层的小包装代码、结果文本的格式。
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;

namespace GFMod.DevConsole;

static class DevConsolePolicy
{
    public const string SingleHeader = "#gfmod:single";
    public const string DoneMark = "=== gfmod exec done: ";

    /// <summary>开关：配置 Dev.Console 为真，或 gfmod 目录里有 dev_console 标记文件。</summary>
    public static bool IsEnabled(bool configOn, bool markerExists) => configOn || markerExists;

    /// <summary>开发机 gfmod run 投递的文件以 .py 结尾（先写 .py.tmp 再改名，写到一半的不会被看到）。</summary>
    public static List<string> PendingSources(IEnumerable<string> fileNames)
        => fileNames.Where(n => n.EndsWith(".py", StringComparison.OrdinalIgnoreCase)).OrderBy(n => n, StringComparer.Ordinal).ToList();

    /// <summary>第一行是 #gfmod:single 就按交互式单条语句编译（表达式的值会回显），否则整段脚本。返回去掉模式头后的源码（保留行号：头行换成空行）。</summary>
    public static CompileMode ParseMode(string source, out string body)
    {
        body = source ?? "";
        var nl = body.IndexOf('\n');
        var first = (nl < 0 ? body : body.Substring(0, nl)).TrimEnd('\r');
        if (first != SingleHeader) return CompileMode.File;
        body = nl < 0 ? "" : body.Substring(nl + 1);
        return CompileMode.Single;
    }

    public static string ModeName(CompileMode m) => m == CompileMode.Single ? "single" : m == CompileMode.Eval ? "eval" : "file";

    /// <summary>送进逻辑层的包装代码：调常驻的运行时入口（gfmod._console.remote_exec），载荷是 base64 的 marshal 字节。名字只许字母数字 _ -。</summary>
    public static string WrapperSource(string payloadBase64, CompileMode mode, string name)
    {
        if (name.Any(c => !(char.IsLetterOrDigit(c) && c < 128) && c != '_' && c != '-')) throw new ArgumentException("bad name: " + name);
        if (payloadBase64.Any(c => !(char.IsLetterOrDigit(c) && c < 128) && c != '+' && c != '/' && c != '=')) throw new ArgumentException("payload is not base64");
        return "import gfmod._console as _c\n_c.remote_exec('" + payloadBase64 + "', '" + ModeName(mode) + "', '" + name + "')\n";
    }

    /// <summary>结果文件的内容（与运行时 _console 写的格式一致）：输出 + 结束标记行。</summary>
    public static string ResultText(string output, bool ok)
        => (string.IsNullOrEmpty(output) || output.EndsWith("\n") ? output ?? "" : output + "\n") + DoneMark + (ok ? "ok" : "error") + " ===\n";

    /// <summary>结果文本 -> (给人看的输出, 是否成功, 是否已结束)。没有结束标记 = 还没写完 / 不是我们写的。</summary>
    public static (string Output, bool Ok, bool Done) ParseResult(string text)
    {
        var lines = (text ?? "").TrimEnd('\n').Split('\n');
        var last = lines[lines.Length - 1];
        if (!last.StartsWith(DoneMark)) return (text ?? "", false, false);
        return (string.Join("\n", lines.Take(lines.Length - 1)), last.Contains(": ok "), true);
    }

    public static string NewName(DateTime now, int seq)
        => now.ToString("yyyyMMdd-HHmmss-fff", System.Globalization.CultureInfo.InvariantCulture) + "-ui" + seq;
}
