// 开发控制台的执行端（主线程）：源码 -> recompiler（进程内）-> 字节码 -> 一小段"调 gfmod._console.remote_exec"的包装 -> 送码通道 -> 逻辑层执行；
// 结果由运行时写到 exec/out/<名字>.txt，这里每帧看一眼自己等着的那几个文件（CallPyFunc 是同步的话，同一帧就取到）。
// 另外每 0.5 秒看一眼 exec/ 里开发机 gfmod run 投递来的 .py（跨机器投递的唯一通道是文件；本机的 F8 面板不经文件）。
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using GFMod.Loader;

namespace GFMod.DevConsole;

static class DevHost
{
    const float PendingTimeout = 60f;
    const float ScanSeconds = 0.5f;

    sealed class Waiting
    {
        public string Name;
        public float Since;
        public Action<string, bool> Done;
    }

    static string execDir, pluginDir;
    static Recompiler recompiler;
    static string recompilerError;
    static readonly List<Waiting> Pending = new();
    static float nextScan;
    static int seq;

    public static bool Enabled { get; private set; }
    public static string ExecDir => execDir;

    /// <summary>读开关、写 / 删 exec/enabled（运行时据此才执行）。返回是否启用。</summary>
    public static bool Init(string stateDir, string pluginDirectory, bool configOn)
    {
        execDir = Path.Combine(stateDir, "exec");
        pluginDir = pluginDirectory;
        var flag = Path.Combine(execDir, "enabled");
        try
        {
            Enabled = DevConsolePolicy.IsEnabled(configOn, File.Exists(Path.Combine(stateDir, "dev_console")));
            if (!Enabled)
            {
                if (File.Exists(flag)) File.Delete(flag);
                return false;
            }

            Directory.CreateDirectory(execDir);
            File.WriteAllText(flag, "1");
            DevApi.LogInfo($"开发用脚本执行口已开启：F8 控制台 / 开发机 gfmod run（投递到 {execDir}）；仅限本机离线单机与全员同 mod 的自建联机使用");
            return true;
        }
        catch (Exception e)
        {
            Enabled = false;
            DevApi.LogWarning($"开发用脚本执行口初始化失败: {e.Message}");
            return false;
        }
    }

    static Recompiler GetRecompiler()
    {
        if (recompiler != null) return recompiler;
        if (recompilerError != null) return null;
        recompiler = Recompiler.Init(Path.Combine(pluginDir, "python36.dll"), Path.Combine(pluginDir, "pylib"));
        if (recompiler == null)
        {
            recompilerError = Recompiler.InitError;
            DevApi.LogError("开发控制台：" + recompilerError);
        }
        else DevApi.LogInfo("开发控制台：recompiler 已初始化");
        return recompiler;
    }

    static string ResultPath(string name) => Path.Combine(execDir, "out", name + ".txt");

    /// <summary>编译并送去执行；done(输出, 是否成功) 在主线程回调（编译失败 / 未就绪时立即回调）。</summary>
    public static string Submit(string source, CompileMode mode, Action<string, bool> done, string name = null)
    {
        name ??= DevConsolePolicy.NewName(DateTime.Now, ++seq);
        try
        {
            if (!Enabled) { done("开发口未开启（Dev.Console / dev_console 标记文件）", false); return name; }
            if (!DevApi.LogicReady) { done("逻辑层的 mod 运行时还没加载完（要先进到大厅；至少装一个 mod）", false); return name; }
            var rc = GetRecompiler();
            if (rc == null) { done(recompilerError, false); return name; }
            byte[] code;
            try { code = rc.Compile(source, "<console>", mode); }
            catch (CompileException e) when (mode == CompileMode.Single)
            {
                try { code = rc.Compile(source, "<console>", CompileMode.File); mode = CompileMode.File; }       // 单条语句编不过时按整段脚本再试（如 a = 1; b = 2 之类之外的写法）
                catch (CompileException) { done(e.Message, false); return name; }
            }
            catch (CompileException e) { done(e.Message, false); return name; }

            var wrapper = DevConsolePolicy.WrapperSource(Convert.ToBase64String(code), mode, name);
            byte[] wrapped;
            try { wrapped = rc.Compile(wrapper, "<gfmod-console>", CompileMode.File); }
            catch (CompileException e) { done("内部错误：包装代码编译失败: " + e.Message, false); return name; }
            Directory.CreateDirectory(Path.Combine(execDir, "out"));
            DevApi.SendLogicCode(Convert.ToBase64String(wrapped));
            var w = new Waiting { Name = name, Since = UnityEngine.Time.unscaledTime, Done = done };
            if (!TryCollect(w)) Pending.Add(w);
        }
        catch (Exception e)
        {
            DevApi.LogError($"开发控制台执行出错: {e}");
            done("插件内部错误: " + e.Message, false);
        }

        return name;
    }

    static bool TryCollect(Waiting w)
    {
        var f = ResultPath(w.Name);
        if (!File.Exists(f)) return false;
        string text;
        try { text = File.ReadAllText(f, Encoding.UTF8); } catch (IOException) { return false; }
        var r = DevConsolePolicy.ParseResult(text);
        if (!r.Done) return false;
        w.Done(r.Output, r.Ok);
        return true;
    }

    public static void Tick(float now)
    {
        if (!Enabled) return;
        try
        {
            for (var i = Pending.Count - 1; i >= 0; i--)
            {
                var w = Pending[i];
                if (TryCollect(w)) Pending.RemoveAt(i);
                else if (now - w.Since > PendingTimeout)
                {
                    Pending.RemoveAt(i);
                    w.Done("没有等到结果（逻辑层没有执行？可能是开关文件 exec/enabled 缺失，或 gfmod 运行时没加载；看 BepInEx/gfmod/runtime.log）", false);
                }
            }

            if (now >= nextScan) { nextScan = now + ScanSeconds; ScanDrops(); }
        }
        catch (Exception e)
        {
            DevApi.LogError($"开发控制台出错: {e.Message}");
        }
    }

    /// <summary>开发机投递的 .py：读入后移到 done/，按文件名当结果名执行；编译失败 / 未就绪时自己写结果文件，开发机一侧据此显示。</summary>
    static void ScanDrops()
    {
        if (!Directory.Exists(execDir)) return;
        var names = DevConsolePolicy.PendingSources(Directory.GetFiles(execDir).Select(Path.GetFileName));
        foreach (var file in names)
        {
            var stem = Path.GetFileNameWithoutExtension(file);
            string source;
            try
            {
                source = File.ReadAllText(Path.Combine(execDir, file), Encoding.UTF8);
                var doneDir = Path.Combine(execDir, "done");
                Directory.CreateDirectory(doneDir);
                File.Move(Path.Combine(execDir, file), Path.Combine(doneDir, file), true);
            }
            catch (IOException) { continue; }          // 还在写 / 被占用，下一轮再看
            var mode = DevConsolePolicy.ParseMode(source, out var body);
            if (!stem.All(c => (char.IsLetterOrDigit(c) && c < 128) || c == '_' || c == '-')) { WriteResult(stem, "文件名只许字母数字 _ -", false); continue; }
            Submit(body, mode, (output, ok) => { if (!File.Exists(ResultPath(stem))) WriteResult(stem, output, ok); }, stem);
        }
    }

    static void WriteResult(string name, string output, bool ok)
    {
        var dir = Path.Combine(execDir, "out");
        Directory.CreateDirectory(dir);
        var tmp = ResultPath(name) + ".tmp";
        File.WriteAllText(tmp, DevConsolePolicy.ResultText(output, ok), new UTF8Encoding(false));
        File.Move(tmp, ResultPath(name), true);
    }
}
