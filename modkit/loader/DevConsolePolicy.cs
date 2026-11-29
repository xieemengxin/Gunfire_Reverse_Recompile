// 开发用脚本执行口的纯逻辑（不碰 Unity，离线可测）：exec/ 里哪些文件算"待执行"、什么时候该（重）送引导、哪些文件放弃。
using System;
using System.Collections.Generic;
using System.Linq;

namespace GFMod.Loader;

static class DevConsolePolicy
{
    public const float TickSeconds = 0.5f;
    /// <summary>同一批待执行文件两次送引导之间至少隔多少秒（运行时是同步执行的，正常一次就清空；还剩着说明运行时没接住）。</summary>
    public const float RetrySeconds = 2f;
    public const int MaxAttempts = 3;

    /// <summary>待执行 = 以 .pyc 结尾（投递方先写 .pyc.tmp 再改名，所以写到一半的不会被看到）。按名字升序（名字以时间戳开头）。</summary>
    public static List<string> Pending(IEnumerable<string> fileNames)
        => fileNames.Where(n => n.EndsWith(".pyc", StringComparison.OrdinalIgnoreCase)).OrderBy(n => n, StringComparer.Ordinal).ToList();

    /// <summary>待编译 = 以 .py 结尾的源码文件（拖放进 exec/ 的，或 F8 面板写进去的）。</summary>
    public static List<string> PendingSources(IEnumerable<string> fileNames)
        => fileNames.Where(n => n.EndsWith(".py", StringComparison.OrdinalIgnoreCase) && !n.EndsWith(".src.py", StringComparison.OrdinalIgnoreCase)).OrderBy(n => n, StringComparer.Ordinal).ToList();

    public const string MissingToolsHint = "未安装开发工具（BepInEx/gfmod/tools/ 里没有编译器）：在开发机上运行 gfmod install-devtools <游戏目录>；命令行 gfmod run（在开发机编译）不受影响。";

    /// <summary>编译器可执行文件、辅助脚本、PYTHONHOME；缺任何一个返回 null。tools 目录布局见 modkit/sdk/gfmod_sdk/devtools.py。</summary>
    public static (string Exe, string Script, string Home)? ToolPaths(string toolsDir, Func<string, bool> fileExists)
    {
        var exe = System.IO.Path.Combine(toolsDir, "python.exe");
        var script = System.IO.Path.Combine(toolsDir, "compile_one.py");
        var home = System.IO.Path.Combine(toolsDir, "home");
        return fileExists(exe) && fileExists(script) && fileExists(System.IO.Path.Combine(home, "Lib", "os.py")) ? (exe, script, home) : null;
    }

    /// <summary>编译进程的环境变量（与 tools/m1logic_compile_custom_pyc.py 相同：自定义 marshal、PYTHONHOME、固定哈希种子）。</summary>
    public static Dictionary<string, string> CompileEnv(string home) => new()
    {
        ["M1LOGIC_CUSTOM_MARSHAL"] = "1",
        ["PYTHONHOME"] = home,
        ["PYTHONPATH"] = System.IO.Path.Combine(home, "Lib"),
        ["PYTHONHASHSEED"] = "0",
        ["PYTHONDONTWRITEBYTECODE"] = "1",
        ["PYTHONIOENCODING"] = "utf-8",
    };

    /// <summary>结果文件的内容（与运行时 _console 写的格式一致）：输出 + 结束标记行。</summary>
    public static string ResultText(string output, bool ok)
        => (string.IsNullOrEmpty(output) || output.EndsWith("\n") ? output ?? "" : output + "\n") + "=== gfmod exec done: " + (ok ? "ok" : "error") + " ===\n";

    /// <summary>开关：配置 Dev.Console 为真，或 gfmod 目录里有 dev_console 标记文件。</summary>
    public static bool IsEnabled(bool configOn, bool markerExists) => configOn || markerExists;

    /// <summary>每个待执行文件记着已送过几次引导；超过 MaxAttempts 的放弃（返回在 giveUp 里），其余的决定这一刻要不要送。</summary>
    public sealed class Tracker
    {
        readonly Dictionary<string, int> attempts = new();
        float lastSent = float.NegativeInfinity;

        /// <summary>返回是否现在送一次引导；giveUp 收集这次新放弃的文件。</summary>
        public bool Decide(IEnumerable<string> pending, float now, List<string> giveUp)
        {
            var list = pending.ToList();
            foreach (var gone in attempts.Keys.Where(k => !list.Contains(k)).ToList()) attempts.Remove(gone);
            foreach (var n in list)
                if (attempts.TryGetValue(n, out var c) && c >= MaxAttempts) { giveUp.Add(n); }
            var live = list.Where(n => !giveUp.Contains(n) && attempts.GetValueOrDefault(n) < MaxAttempts).ToList();
            if (live.Count == 0 || now - lastSent < RetrySeconds) return false;
            foreach (var n in live) attempts[n] = attempts.GetValueOrDefault(n) + 1;
            lastSent = now;
            return true;
        }
    }
}
