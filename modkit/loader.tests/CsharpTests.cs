// mod 的 C# 插件（CSharpPlugins.cs）的离线测试：mod.json 的 csharp 段、与平台同名的程序集、指纹含程序集、信任（首次启用确认）、
// 创意工坊的状态 / 依赖传播、市场白名单，以及用测试插件程序集（plugins/）在宿主进程里跑 加载 -> OnLoad -> 卸载（补丁已撤销、清理已执行、节点已注销）、
// 失败回滚（全有或全无）、按 mod 依赖解析程序集、注入过类型的不能重载。宿主进程里不能真的打 Harmony 补丁（arm64 / .NET 10 上 MonoMod 不可用），
// 补丁的安装 / 撤销经假平台记录（真实现就是 harmony.CreateClassProcessor(t).Patch() / UnpatchSelf()）。
using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Text.Json;
using BepInEx.Configuration;
using GFMod.Api;
using GFMod.Loader;
using HarmonyLib;

static class CsharpTests
{
    sealed class FakePlatform : IPluginPlatform
    {
        public readonly List<string> Lines = new();
        public readonly List<string> Patched = new();
        public readonly List<string> Unpatched = new();
        public readonly HashSet<Type> Injected = new();
        public int ServicesTorn;

        public void Log(PluginLogLevel level, string text) => Lines.Add($"{level}: {text}");

        public Harmony CreateHarmony(string id) => throw new NotSupportedException("宿主进程里建不了 Harmony（MonoMod 不支持 arm64 / .NET 10）");

        public string PatchClass(PluginContext ctx, Type patchClass)
        {
            if (patchClass.Name.Contains("Fail")) return "Ambiguous match (fake)";
            Patched.Add($"{ctx.HarmonyId}:{patchClass.Name}");
            return null;
        }

        public void Unpatch(PluginContext ctx) => Unpatched.Add(ctx.HarmonyId);
        public void RegisterIl2CppType(Type type) => Injected.Add(type);
        public bool IsInjected(Type type) => Injected.Contains(type);
        public ConfigFile OpenConfig(string modId, string pluginId) => null;
        public IPluginServices CreateServices(PluginContext ctx) => new FakeServices(this);

        public bool Has(string s) => Lines.Any(l => l.Contains(s));
    }

    sealed class FakeEvents : IGameEvents
    {
        public event Action GameReady;
        public event Action Lobby;
        public event Action WarStarted;
        public event Action<int> LevelStarted;
        public event Action<string> WarEnded;
        public event Action<float> Update;
        public int Subscribers => (GameReady?.GetInvocationList().Length ?? 0);
        public void Clear() { GameReady = null; Lobby = null; WarStarted = null; LevelStarted = null; WarEnded = null; Update = null; }
    }

    sealed class FakeLogic : ILogicChannel
    {
        public readonly Dictionary<string, Action<LogicMessage>> Handlers = new();
        public bool Send(string channel, string json) => false;
        public void On(string channel, Action<LogicMessage> handler) => Handlers[channel] = handler;
    }

    sealed class FakeServices : IPluginServices
    {
        readonly FakePlatform p;
        public FakeServices(FakePlatform p) => this.p = p;
        public readonly FakeEvents Ev = new();
        public readonly FakeLogic Lg = new();
        public IManagedObjects Objects => null;
        public IGameEvents Events => Ev;
        public IModAssets Assets => null;
        public ILogicChannel Logic => Lg;
        public void Teardown() { Ev.Clear(); Lg.Handlers.Clear(); p.ServicesTorn++; }
    }

    static string PluginDll(string name)
    {
        var dir = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "../../../plugins", name, "bin"));
        var hits = Directory.Exists(dir) ? Directory.GetFiles(dir, name + ".dll", SearchOption.AllDirectories) : Array.Empty<string>();
        return hits.OrderByDescending(File.GetLastWriteTimeUtc).FirstOrDefault();
    }

    public static int Run(Func<string> newRoot)
    {
        var failures = 0;
        void Check(string name, bool ok, string detail = "")
        {
            Console.WriteLine($"{(ok ? "ok  " : "FAIL")} C# 插件：{name} {(ok ? "" : detail)}");
            if (!ok) failures++;
        }

        var plug = PluginDll("GFModTestPlugin");
        var dep = PluginDll("GFModTestPluginDep");
        var bad = PluginDll("GFModTestPluginBad");
        if (plug == null || dep == null || bad == null)
        {
            Check("测试插件程序集已构建（plugins/*/bin）", false, $"{plug} {dep} {bad}");
            return failures;
        }

        string Mod(string root, string id, string dll, string requires = "", string nodes = "\"orbit\"", string behavior = null, string extraJson = "", string fileName = null)
        {
            var d = Path.Combine(root, id);
            Directory.CreateDirectory(Path.Combine(d, "csharp"));
            var file = fileName ?? Path.GetFileName(dll);
            if (dll != null) File.Copy(dll, Path.Combine(d, "csharp", file), true);
            File.WriteAllText(Path.Combine(d, "mod.json"),
                $"{{\"id\":\"{id}\",\"version\":\"1.0\",\"requires\":[{requires}],\"modules\":[],\"csharp\":{{\"assemblies\":[\"{file}\"],\"nodes\":[{nodes}]{extraJson}}}}}");
            File.WriteAllText(Path.Combine(d, "client.json"), "{\"weapons\":[]}");
            if (behavior != null) File.WriteAllText(Path.Combine(d, "behavior.txt"), behavior);
            return d;
        }

        ModInfo Read(string dir) => ModScanner.Scan(Path.GetDirectoryName(dir)).All.First(m => m.Dir == dir);

        // ---- mod.json 的 csharp 段 ----
        {
            var root = newRoot();
            var d = Mod(root, "csplug", plug);
            var m = Read(d);
            Check("读 csharp 段（程序集名 / 节点 / 哈希）", m.Csharp != null && m.Csharp.Assemblies.SequenceEqual(new[] { "GFModTestPlugin.dll" }) &&
                  m.Csharp.AssemblyNames["GFModTestPlugin.dll"] == "GFModTestPlugin" && m.Csharp.Nodes.SequenceEqual(new[] { "orbit" }) && m.Csharp.Hash.Length == 64);
        }
        {
            var root = newRoot();
            Mod(root, "csplug", plug, fileName: "GFMod.Api.dll");
            var r = ModScanner.Scan(root);
            Check("拒绝与平台同名的程序集（文件名与程序集名不一致先报）：这个 mod 解析失败", r.Mods.Count == 0 && r.Skipped.Count == 1 && r.Skipped[0].Error.Contains("GFMod.Api.dll"), r.Skipped.FirstOrDefault()?.Error);
            Check("平台保留名：GFMod.* / 0Harmony / BepInEx* / Il2Cpp* / UnityEngine* / Assembly-CSharp", CsharpRules.Reserved("GFMod.Api") != null && CsharpRules.Reserved("0Harmony") != null &&
                  CsharpRules.Reserved("BepInEx.Core") != null && CsharpRules.Reserved("Il2Cppmscorlib") != null && CsharpRules.Reserved("UnityEngine.CoreModule") != null &&
                  CsharpRules.Reserved("Assembly-CSharp") != null && CsharpRules.Reserved("System.Text.Json") != null && CsharpRules.Reserved("GFModTestPlugin") == null &&
                  CsharpRules.Reserved("Orbit", new HashSet<string>(new[] { "Orbit" })) != null);
        }
        {
            var root = newRoot();
            var d = Mod(root, "csplug", plug);
            File.WriteAllText(Path.Combine(d, "csharp", "Extra.dll"), "x");
            var r = ModScanner.Scan(root);
            Check("csharp/ 下没登记的文件 -> 这个 mod 解析失败", r.Mods.Count == 0 && r.Skipped.Count == 1 && r.Skipped[0].Error.Contains("Extra.dll"), r.Skipped.FirstOrDefault()?.Error);
        }
        {
            var root = newRoot();
            var d = Path.Combine(root, "plain");
            Directory.CreateDirectory(Path.Combine(d, "csharp"));
            File.Copy(plug, Path.Combine(d, "csharp", "GFModTestPlugin.dll"));
            File.WriteAllText(Path.Combine(d, "mod.json"), "{\"id\":\"plain\",\"version\":\"1.0\"}");
            var r = ModScanner.Scan(root);
            Check("带了 csharp/*.dll 却没有 csharp 段 -> 这个 mod 解析失败", r.Mods.Count == 0 && r.Skipped.Count == 1 && r.Skipped[0].Error.Contains("csharp 段"), r.Skipped.FirstOrDefault()?.Error);
        }
        {
            var root = newRoot();
            Mod(root, "csplug", plug, extraJson: ",\"min_loader\":\"9.0\"");
            var r = ModScanner.Scan(root);
            Check("csharp.min_loader 高于加载器 -> 这个 mod 需要更新加载器（只剔出它）", r.Ok && r.Mods.Count == 0 && r.Skipped.Count == 1 && r.Skipped[0].Status == ModStatus.LoaderTooOld &&
                  r.Skipped[0].NeedLoader == "9.0" && r.Skipped[0].Error.Contains("需要加载器 ≥ 9.0"), r.Skipped.FirstOrDefault()?.Error);
            var root2 = newRoot();
            Mod(root2, "csplug", plug);
            Mod(root2, "other", plug);
            var r2 = ModScanner.Scan(root2);
            Check("两个 mod 带同名程序集 -> 冲突", !r2.Ok && r2.Error.Contains("GFModTestPlugin") && r2.Error.Contains("冲突"), r2.Error);
        }

        // ---- 指纹、自动信任、创意工坊状态 ----
        {
            var r1 = newRoot(); Mod(r1, "csplug", plug);
            var r2 = newRoot(); var d2 = Mod(r2, "csplug", plug);
            var bytes = File.ReadAllBytes(Path.Combine(d2, "csharp", "GFModTestPlugin.dll"));
            bytes[bytes.Length - 1] ^= 0x5a;
            File.WriteAllBytes(Path.Combine(d2, "csharp", "GFModTestPlugin.dll"), bytes);
            var m1 = ModScanner.Scan(r1).All[0];
            var m2 = ModScanner.Scan(r2).All[0];
            Check("指纹含程序集内容（联机双方的 dll 必须一致）", ModScanner.Fingerprint(new[] { m1 }) != ModScanner.Fingerprint(new[] { m2 }));
            var scan = ModScanner.Scan(r1);
            Check("带 C# 插件的 mod 自动信任：缺省直接加载", scan.Ok && scan.Mods.Count == 1 && scan.Mods[0].Csharp != null, scan.Error);
            var e = WorkshopBuilder.Build(scan, new HashSet<string>(), new HashSet<string>(), null, "").Entries.First(x => x.Id == "csplug");
            Check("创意工坊：状态已启用、有加载顺序", e.Status == ModStatus.Enabled && e.Index == 1 && e.UserEnabled, $"{e.Status} {e.Index}");
        }
        {
            // 旧版本写过 csharp_trusted：读到时忽略、不报错；写回时去掉
            var root = newRoot();
            File.WriteAllText(Path.Combine(root, ModsEnabledConfig.FileName), "{\"disabled\":[\"x\"],\"csharp_trusted\":{\"a\":\"h1\"}}");
            var set = ModsEnabledConfig.Load(root, out var warn);
            Check("mods_enabled.json 里旧的 csharp_trusted 被忽略", warn == null && set.SetEquals(new[] { "x" }), warn);
            ModsEnabledConfig.Save(root, new[] { "y" });
            Check("写回时只剩 disabled", !File.ReadAllText(Path.Combine(root, ModsEnabledConfig.FileName)).Contains("csharp"));
        }
        {
            // 用 example_csharp 的真实构建产物（client.json 含 node.Custom 技能）走一遍扫描校验：SDK 与加载器的节点种类表不一致时这里失败（实机出过："种类 'Custom' 不认识"）
            var modkit = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "../../../.."));
            var ex = Path.Combine(modkit, "examples", "example_csharp");
            if (!File.Exists(Path.Combine(ex, "csharp", "ExampleCsharp.dll")))
                Console.WriteLine("skip example_csharp 构建产物扫描：先 dotnet build examples/example_csharp/plugin");
            else
            {
                var outDir = newRoot();
                var psi = new System.Diagnostics.ProcessStartInfo("python3", $"\"{Path.Combine(modkit, "sdk", "gfmod")}\" build \"{ex}\" -o \"{outDir}\"")
                    { RedirectStandardOutput = true, RedirectStandardError = true };
                using var proc = System.Diagnostics.Process.Start(psi);
                var err = proc.StandardError.ReadToEnd();
                proc.StandardOutput.ReadToEnd();
                proc.WaitForExit();
                var scan = ModScanner.Scan(outDir);
                var m = scan.Mods.FirstOrDefault(x => x.Id == "example_csharp");
                Check("example_csharp 的构建产物：扫描校验通过、Custom 节点读到名字与参数", proc.ExitCode == 0 && scan.Ok && m != null &&
                      m.Skills.Any(k => k.Nodes.Any(n => n.Kind == "Custom" && n.Str["custom"] == "example_csharp:orbit_shot" && n.ArgsJson.Contains("turns"))), err + " " + scan.Error);
            }

            // 节点种类：加载器 SkillMath.Kinds 与运行时 / SDK 的 _skillspec.PRIMITIVES 键同一组
            var spec = File.ReadAllText(Path.Combine(modkit, "runtime", "gfmod", "_skillspec.py"));
            var start = spec.IndexOf("\nPRIMITIVES = {", StringComparison.Ordinal);
            var end = spec.IndexOf("\n}\n", start, StringComparison.Ordinal);
            var pyKinds = System.Text.RegularExpressions.Regex.Matches(spec.Substring(start, end - start), @"\n    '(\w+)': \{").Select(x => x.Groups[1].Value).OrderBy(x => x).ToList();
            var csKinds = SkillMath.Kinds.OrderBy(x => x).ToList();
            Check("节点种类表两边一致（_skillspec.PRIMITIVES 与 SkillMath.Kinds）", pyKinds.Count > 5 && pyKinds.SequenceEqual(csKinds), $"py=[{string.Join(",", pyKinds)}] cs=[{string.Join(",", csKinds)}]");
        }

        // ---- 市场白名单 ----
        {
            string Zip(params string[] entries)
            {
                var path = Path.Combine(newRoot(), "p.zip");
                using (var z = ZipFile.Open(path, ZipArchiveMode.Create))
                    foreach (var en in entries) { using var s = z.CreateEntry(en).Open(); s.WriteByte(1); }
                return path;
            }

            string Chk(string zip)
            {
                using var z = ZipFile.OpenRead(zip);
                return ZipSafety.Check(z, "demo", out _);
            }

            Check("市场：demo/csharp/X.dll 允许", Chk(Zip("demo/mod.json", "demo/csharp/X.dll")) == null, Chk(Zip("demo/mod.json", "demo/csharp/X.dll")));
            Check("市场：别处的 dll 拒绝（根 / assets / csharp 子目录）", Chk(Zip("demo/mod.json", "demo/X.dll")) != null && Chk(Zip("demo/mod.json", "demo/assets/X.dll")) != null &&
                  Chk(Zip("demo/mod.json", "demo/csharp/sub/X.dll")) != null && Chk(Zip("demo/mod.json", "demo/csharp/X.exe")) != null);
            var v = MarketJson.Version(JsonDocument.Parse("{\"version\":\"1.0\",\"has_csharp\":true}").RootElement);
            Check("市场：ModVersion.has_csharp", v.HasCsharp && !MarketJson.Version(JsonDocument.Parse("{\"version\":\"1.0\"}").RootElement).HasCsharp);
            var rv = MarketJson.Version(JsonDocument.Parse("{\"version\":\"1.0\",\"has_csharp\":true,\"review\":{\"status\":\"passed\",\"scanned_at\":\"2026-11-29T12:00:00Z\"}}").RootElement);
            Check("市场：ModVersion.review 只读出状态用于显示", rv.ReviewStatus == "passed" && MarketRules.ReviewLabel("pending", true) == "审核中" && MarketRules.ReviewLabel("odd", false) == "odd" &&
                  MarketJson.Version(JsonDocument.Parse("{\"version\":\"1.0\"}").RootElement).ReviewStatus == "");
        }

        // ---- 加载 -> OnLoad -> 卸载（宿主进程） ----
        ModInfo Ready(string dir) { var m = Read(dir); return m; }
        {
            var root = newRoot();
            var m = Ready(Mod(root, "csplug", plug));
            var p = new FakePlatform();
            var host = new PluginHost(p);
            var err = host.LoadAll(new[] { m });
            var mp = host.Find("csplug");
            Check("加载：OnLoad 跑了、身份来自 [GFModPlugin]", err == null && mp != null && p.Has("onload behavior= id=csplug/main@1.2.3"), err + "\n" + string.Join("\n", p.Lines));
            Check("PatchAll：逐类安装，失败的一类记 PATCHFAIL、不影响别的", p.Patched.SequenceEqual(new[] { "gfmod.plugin.csplug.main:PatchOk" }) && p.Has("PATCHFAIL GFModTestPlugin.PatchFail") && p.Has("patch-failed=1"),
                  string.Join(",", p.Patched) + "\n" + string.Join("\n", p.Lines));
            Check("日志带 [mod/插件] 前缀", p.Has("[csplug/main] onload"));
            Check("节点已注册（全名 mod:名字）", CustomNodes.TryGet("csplug:orbit", out var nctx, out _) && nctx.ModId == "csplug");
            Check("PATCHFAIL 进创意工坊的最近错误", PluginErrors.Of("csplug").Any(x => x.Contains("PATCHFAIL")));
            host.UnloadMod("csplug", "test");
            var order = p.Lines.Select(l => l.Contains("onunload") ? "onunload" : l.Contains("disposed") ? "disposed" : l.Contains("cleanup-action") ? "cleanup" : null).Where(x => x != null).ToList();
            Check("卸载：先 OnUnload，再逆序执行 Track / OnCleanup", order.SequenceEqual(new[] { "onunload", "cleanup", "disposed" }), string.Join(",", order));
            Check("卸载：Harmony 实例 UnpatchSelf", p.Unpatched.SequenceEqual(new[] { "gfmod.plugin.csplug.main" }));
            Check("卸载：事件 / 逻辑层处理函数 / 托管对象经服务 Teardown", p.ServicesTorn == 1);
            Check("卸载：节点已注销", !CustomNodes.TryGet("csplug:orbit", out _, out _) && host.Find("csplug") == null);
            Check("卸载：没注入过类型 -> 可以重载", !mp.Injected && host.Reload("csplug", x => x) != null);   // 已卸载的 mod 没法重载（返回原因）
        }
        {
            // ctx.Camera / ctx.Crosshair：与平台同一组持有者（PresentOwners），卸载时只撤这个插件的
            var root = newRoot();
            var m = Ready(Mod(root, "csplug", plug));
            File.WriteAllText(Path.Combine(m.Dir, "behavior.txt"), "present");
            PresentOwners.Fov.Clear();
            PresentOwners.Sight.Clear();
            PresentOwners.Fov.Push("skill-owner", 6, 0.1);
            var p = new FakePlatform();
            var host = new PluginHost(p);
            var err = host.LoadAll(new[] { m });
            Check("插件压的 FOV 在栈顶、原版准星隐藏", err == null && PresentOwners.Fov.Target == -12 && PresentOwners.Sight.Hidden &&
                  PresentOwners.Fov.Stack.Contains(new PluginOwner("csplug", "main", "zoom")), err + " " + PresentOwners.Fov);
            host.UnloadMod("csplug", "test");
            Check("卸载：撤掉插件的 FOV 与准星隐藏，平台自己的那项不动", PresentOwners.Fov.Target == 6 && PresentOwners.Fov.Stack.Count == 1 && !PresentOwners.Sight.Hidden &&
                  p.Has("present-release mod=csplug plugin=main owners=2"), string.Join("\n", p.Lines));
            PresentOwners.Fov.Clear();
        }
        {
            var root = newRoot();
            var m = Ready(Mod(root, "csplug", plug));
            var p = new FakePlatform();
            var host = new PluginHost(p);
            host.LoadAll(new[] { m });
            var gen1 = host.Find("csplug").Generation;
            File.WriteAllText(Path.Combine(m.Dir, "behavior.txt"), "");
            var err = host.Reload("csplug", x => { x.Csharp = ModScanner.ReadMod(x.Dir).Csharp; return x; });
            Check("开发期重载：停用 -> 新的加载上下文 -> 再 OnLoad", err == null && host.Find("csplug")?.Generation == gen1 + 1 && p.Lines.Count(l => l.Contains("onload behavior")) == 2 && p.Has("onunload"), err + " gen=" + host.Find("csplug")?.Generation + "\n" + string.Join("\n", p.Lines));
            host.UnloadAll("test");
        }
        {
            var root = newRoot();
            var m = Ready(Mod(root, "csplug", plug, behavior: "inject"));
            var p = new FakePlatform();
            var host = new PluginHost(p);
            host.LoadAll(new[] { m });
            var err = host.Reload("csplug", x => x);
            Check("注入过 il2cpp 类型：只能停用，重载被拒绝并提示重启", host.Find("csplug").Injected && err != null && err.Contains("重启游戏"), err);
            host.UnloadAll("test");
            Check("注入过类型：停用照常撤销（OnUnload / 补丁 / 清理）", p.Has("onunload") && p.Unpatched.Count == 1 && p.Has("只是停用"));
        }
        {
            var root = newRoot();
            var p = new FakePlatform();
            var host = new PluginHost(p);
            var ok = Ready(Mod(root, "csplug", plug));
            var depMod = Ready(Mod(root, "csdep", dep, requires: "\"csplug\"", nodes: ""));
            var err = host.LoadAll(new[] { ok, depMod });
            Check("按 mod 依赖解析插件程序集（csdep 引用 csplug 的程序集）", err == null && p.Has("dep-sees hello-from-csplug"), err);
            host.UnloadMod("csplug", "test");
            var i1 = p.Lines.FindIndex(l => l.Contains("dep-onunload"));
            var i2 = p.Lines.FindIndex(l => l.Contains("[csplug/main] onunload"));
            Check("卸载被依赖的 mod：先停依赖它的", i1 >= 0 && i2 > i1 && host.Loaded.Count == 0, $"{i1} {i2}");
        }
        {
            var root = newRoot();
            var p = new FakePlatform();
            var host = new PluginHost(p);
            var depMod = Ready(Mod(root, "csdep", dep, nodes: ""));       // 没写 requires：看不到 csplug 的程序集
            var err = host.LoadAll(new[] { depMod });
            Check("没有 requires 的 mod 解析不到别的 mod 的程序集 -> 加载失败", err != null && err.Contains("csdep"), err);
        }
        {
            // 失败回滚：第二个 mod 的 OnLoad 抛异常 -> 第一个已加载的也撤销（全有或全无）
            var root = newRoot();
            var p = new FakePlatform();
            var host = new PluginHost(p);
            var first = Ready(Mod(root, "csplug", plug));
            var second = Ready(Mod(newRoot(), "csdep", dep, requires: "\"nope\"", nodes: ""));
            var err = host.LoadAll(new[] { first, second });
            Check("失败回滚：报出 mod 与程序集、已加载的全部撤销", err != null && err.Contains("csdep") && err.Contains("GFModTestPluginDep.dll") && host.Loaded.Count == 0 && p.Has("onunload") && p.Unpatched.Count == 1,
                  err);
        }
        {
            var root = newRoot();
            var p = new FakePlatform();
            var host = new PluginHost(p);
            var m = Ready(Mod(root, "csplug", plug, behavior: "throw"));
            var err = host.LoadAll(new[] { m });
            Check("OnLoad 抛异常：mod 不启用、报出插件与类型、不调它的 OnUnload", err != null && err.Contains("OnLoad") && err.Contains("boom") && err.Contains("GFModTestPlugin.Main") && !p.Has("onunload"), err);
        }
        {
            var root = newRoot();
            var p = new FakePlatform();
            var err = new PluginHost(p).LoadAll(new[] { Ready(Mod(root, "csplug", plug, behavior: "skip-node")) });
            Check("csharp.nodes 登记了但没注册 -> 加载失败", err != null && err.Contains("orbit") && err.Contains("Register"), err);
            var err2 = new PluginHost(new FakePlatform()).LoadAll(new[] { Ready(Mod(newRoot(), "csplug", plug, behavior: "bad-node")) });
            Check("注册没登记的节点 -> 加载失败", err2 != null && err2.Contains("unlisted"), err2);
        }
        {
            var err = new PluginHost(new FakePlatform()).LoadAll(new[] { Ready(Mod(newRoot(), "other", plug, nodes: "")) });
            Check("[GFModPlugin] 的 mod id 与所在 mod 不符 -> 拒绝", err != null && err.Contains("'csplug'") && err.Contains("'other'"), err);
            var err2 = new PluginHost(new FakePlatform()).LoadAll(new[] { Ready(Mod(newRoot(), "badone", bad, nodes: "")) });
            Check("没有 [GFModPlugin] 的插件类 -> 拒绝（必须向 GFMod 注册）", err2 != null && err2.Contains("GFModPlugin") && err2.Contains("NoAttribute"), err2);
        }

        return failures;
    }
}
