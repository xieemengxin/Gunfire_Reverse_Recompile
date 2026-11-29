// 开发用脚本执行口（加载器一侧）。开启后每 0.5 秒看一眼 BepInEx/gfmod/exec/：有待执行的 .pyc 就经游戏自带的送码通道送入一段固定的小引导
// （exec_poll.b64，构建时由 runtime/exec_poll.py 编出），引导调逻辑层的 gfmod._console.poll()：逐个执行文件、写 exec/out/<名字>.txt、把文件移到 exec/done/。
// 脚本本身不经通道，走磁盘，所以多大都一样。逻辑层运行时加载完（bootstrap 的 report.json 已经出现）之前不送。
// 开关：BepInEx 配置 Dev.Console = true，或 BepInEx/gfmod/dev_console 标记文件；缺省关闭。开启时写 exec/enabled，运行时据此才执行（关闭时删掉）。
using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using UnityEngine;

namespace GFMod.Loader;

public class DevConsoleTicker : MonoBehaviour
{
    public DevConsoleTicker(IntPtr ptr) : base(ptr) { }

    float next;

    void Update()
    {
        var now = Time.unscaledTime;
        if (now < next) return;
        next = now + DevConsolePolicy.TickSeconds;
        DevConsole.Tick(now);
    }
}

static class DevConsole
{
    const string Channel = "cl_interface.UpdateLogicScriptByteCode";
    static string execDir;
    static string payload;
    static readonly DevConsolePolicy.Tracker Track = new();
    static bool warnedNotReady;

    public static bool Enabled { get; private set; }

    /// <summary>读开关、建目录、写 / 删 exec/enabled。返回是否启用（调用方据此挂 DevConsoleTicker）。</summary>
    public static bool Init(string stateDir, bool configOn)
    {
        try
        {
            execDir = Path.Combine(stateDir, "exec");
            var flag = Path.Combine(execDir, "enabled");
            Enabled = DevConsolePolicy.IsEnabled(configOn, File.Exists(Path.Combine(stateDir, "dev_console")));
            if (!Enabled)
            {
                if (File.Exists(flag)) File.Delete(flag);
                return false;
            }

            Directory.CreateDirectory(execDir);
            File.WriteAllText(flag, "1");
            Plugin.L?.LogMessage($"开发用脚本执行口已开启：往 {execDir} 投递 .pyc（命令行 gfmod run），结果在 exec/out/；仅限本机离线单机与全员同 mod 的自建联机使用");
            return true;
        }
        catch (Exception e)
        {
            Enabled = false;
            Plugin.L?.LogWarning($"开发用脚本执行口初始化失败: {e.Message}");
            return false;
        }
    }

    // ---- .py 源码：游戏的解释器没有 compile，所以在本机调 install-devtools 装进来的 Windows 版编译器编成字节码，再走 .pyc 的老路 ----
    static readonly HashSet<string> Compiling = new();
    static readonly ConcurrentQueue<(string Name, bool Ok, string Output)> Compiled = new();

    static void StartCompile(string pyName)
    {
        if (!Compiling.Add(pyName)) return;
        var tools = DevConsolePolicy.ToolPaths(Path.Combine(Plugin.StateDir, "tools"), File.Exists);
        var src = Path.Combine(execDir, pyName);
        if (tools == null) { Compiled.Enqueue((pyName, false, DevConsolePolicy.MissingToolsHint)); return; }
        var t = tools.Value;
        var baseName = Path.GetFileNameWithoutExtension(pyName);
        var tmp = Path.Combine(execDir, baseName + ".pyc.tmp");
        Task.Run(() =>
        {
            try
            {
                var psi = new ProcessStartInfo(t.Exe)
                {
                    UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true,
                    StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8,
                    WorkingDirectory = execDir,
                };
                psi.ArgumentList.Add("-S"); psi.ArgumentList.Add(t.Script); psi.ArgumentList.Add(src); psi.ArgumentList.Add(tmp); psi.ArgumentList.Add(pyName);
                foreach (var kv in DevConsolePolicy.CompileEnv(t.Home)) psi.Environment[kv.Key] = kv.Value;
                using var proc = Process.Start(psi);
                var outTask = proc.StandardOutput.ReadToEndAsync();
                var errTask = proc.StandardError.ReadToEndAsync();
                if (!proc.WaitForExit(60000)) { try { proc.Kill(); } catch { } Compiled.Enqueue((pyName, false, "编译超时（60 秒）")); return; }
                var text = (outTask.Result + errTask.Result).Trim();
                if (proc.ExitCode == 0 && File.Exists(tmp)) Compiled.Enqueue((pyName, true, ""));
                else Compiled.Enqueue((pyName, false, text.Length > 0 ? text : $"编译失败，退出码 {proc.ExitCode}"));
            }
            catch (Exception e) { Compiled.Enqueue((pyName, false, "无法运行编译器: " + e.Message)); }
        });
    }

    static void FinishCompiles()
    {
        while (Compiled.TryDequeue(out var r))
        {
            Compiling.Remove(r.Name);
            var baseName = Path.GetFileNameWithoutExtension(r.Name);
            try
            {
                var doneDir = Path.Combine(execDir, "done");
                Directory.CreateDirectory(doneDir);
                var src = Path.Combine(execDir, r.Name);
                if (File.Exists(src)) File.Move(src, Path.Combine(doneDir, r.Name), true);
                if (r.Ok)
                    File.Move(Path.Combine(execDir, baseName + ".pyc.tmp"), Path.Combine(execDir, baseName + ".pyc"), true);     // 先 .tmp 再改名：与命令行投递同一规矩
                else
                {
                    var outDir = Path.Combine(execDir, "out");
                    Directory.CreateDirectory(outDir);
                    File.WriteAllText(Path.Combine(outDir, baseName + ".txt"), DevConsolePolicy.ResultText(r.Output, false));
                    Plugin.L?.LogWarning($"开发口：{r.Name} 编译失败: {r.Output}");
                }
            }
            catch (Exception e) { Plugin.L?.LogError($"开发口：处理 {r.Name} 的编译结果出错: {e.Message}"); }
        }
    }

    /// <summary>面板 / 其它代码用：把源码写进 exec/<名字>.py（走与拖放 .py 同一条流水线），返回名字（不含扩展名）。</summary>
    public static string SubmitSource(string source, bool exprFirst)
    {
        Directory.CreateDirectory(execDir);
        var name = DateTime.Now.ToString("yyyyMMdd-HHmmss-fff", System.Globalization.CultureInfo.InvariantCulture) + "-ui";
        var tmp = Path.Combine(execDir, name + ".py.tmp");
        File.WriteAllText(tmp, (exprFirst ? "#gfmod:expr\n" : "") + source, new UTF8Encoding(false));
        File.Move(tmp, Path.Combine(execDir, name + ".py"), true);
        return name;
    }

    /// <summary>结果文件还没出现返回 null。</summary>
    public static string ReadResult(string name)
    {
        var f = Path.Combine(execDir, "out", name + ".txt");
        return File.Exists(f) ? File.ReadAllText(f) : null;
    }

    public static void Tick(float now)
    {
        if (!Enabled || !Plugin.Active) return;
        try
        {
            if (!Directory.Exists(execDir)) return;
            FinishCompiles();
            var all = Directory.GetFiles(execDir).Select(Path.GetFileName).ToList();
            foreach (var py in DevConsolePolicy.PendingSources(all)) StartCompile(py);
            var pending = DevConsolePolicy.Pending(all);
            if (pending.Count == 0) return;
            if (!File.Exists(Path.Combine(Plugin.StateDir, "report.json")))
            {
                if (!warnedNotReady) { warnedNotReady = true; Plugin.L?.LogMessage("开发口：逻辑层的 mod 运行时还没加载完，待执行的脚本先等着"); }
                return;
            }

            var giveUp = new System.Collections.Generic.List<string>();
            var send = Track.Decide(pending, now, giveUp);
            foreach (var n in giveUp.Where(g => !Reported.Contains(g)))
            {
                Reported.Add(n);
                Plugin.L?.LogError($"开发口：{n} 送了 {DevConsolePolicy.MaxAttempts} 次引导仍未被逻辑层取走，放弃（逻辑层运行时是否加载？看 runtime.log）");
            }

            if (send) Send();
        }
        catch (Exception e)
        {
            Plugin.L?.LogError($"开发口出错: {e.Message}");
        }
    }

    static readonly System.Collections.Generic.HashSet<string> Reported = new();

    static void Send()
    {
        payload ??= File.ReadAllText(Path.Combine(Plugin.PluginDir, "exec_poll.b64")).Trim();
        GameLogic.EngineLogicLink.CallPyFunc(Channel, "[\"" + payload + "\"]");
    }
}
