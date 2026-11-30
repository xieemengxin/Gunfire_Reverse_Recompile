// mod 自带的 C# 插件（docs/csharp_plugins.md）——纯托管的核心：mod.json 的 csharp 段、与平台同名的程序集、
// 每个 mod 一个 AssemblyLoadContext、插件类的发现与注册规则、按依赖顺序加载、全有或全无的回滚、卸载 / 重载、自定义节点的登记表。
// 不碰 Unity / 游戏类型（Unity 那一半在 CSharpPluginsGame.cs，经 IPluginPlatform 接进来），loader.tests 直接编译并用测试插件程序集跑加载 -> 卸载。
// 诊断关键字 GFDIAG csharp …
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.Loader;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using BepInEx.Configuration;
using GFMod.Api;
using HarmonyLib;

namespace GFMod.Loader;

/// <summary>mod.json 的 "csharp": {"assemblies": [...], "nodes": [...], "min_loader": "x.y"}。</summary>
public sealed class CsharpSpec
{
    public List<string> Assemblies = new();      // csharp/ 下的文件名，按这个顺序加载
    public List<string> Nodes = new();           // 插件注册的自定义节点名（不带 mod 前缀）
    public string MinLoader = "";
    public Dictionary<string, string> AssemblyNames = new(StringComparer.Ordinal);   // 文件名 -> 程序集简单名
    public string Hash = "";                     // 全部程序集内容的哈希（日志 / 诊断用；指纹另按全部文件算）
}

public static class CsharpRules
{
    public const string DirName = "csharp";
    /// <summary>加载器版本：唯一来源 sdk/gfmod_sdk/data/loader_features.json，编译时生成（LoaderVersionInfo，loader/GFModVersion.props）；[BepInPlugin]、Workshop.LoaderVersion、ctx.LoaderVersion 同值。</summary>
    public const string LoaderVersion = LoaderVersionInfo.Loader;
    /// <summary>支持 C# 插件的第一个加载器版本：带 csharp 段的 mod 至少要求它（SDK csharp.MIN_LOADER 同值）。</summary>
    public const string MinCsharpLoader = "0.2.0";

    static readonly Regex AsmRe = new(@"^[A-Za-z0-9][A-Za-z0-9_.\-]*\.dll$");
    public static readonly Regex NodeRe = new(@"^[a-z][a-z0-9_]*$");
    public static readonly Regex PluginIdRe = new(@"^[A-Za-z0-9][A-Za-z0-9_.\-]*$");

    /// <summary>平台、BepInEx、interop 与运行时自带的程序集名：mod 不能带同名的（会顶替平台的那一份，或被平台那一份顶替）。</summary>
    static readonly string[] ReservedExact =
    {
        "GFMod.Loader", "GFMod.Api", "GFMod.DevConsole", "0Harmony", "Assembly-CSharp", "Assembly-CSharp-firstpass", "mscorlib", "netstandard", "System",
        "Newtonsoft.Json", "SemanticVersioning", "Iced", "Cpp2IL.Core", "LibCpp2IL", "Disarm", "StableNameDotNet", "WasmDisassembler", "Gee.External.Capstone",
    };

    static readonly string[] ReservedPrefix =
    {
        "GFMod.", "BepInEx", "Il2Cpp", "UnityEngine", "Unity.", "Mono.", "MonoMod", "System.", "Microsoft.", "AsmResolver", "AssetRipper", "Sirenix", "DOTween", "TMPro",
    };

    /// <summary>与平台同名返回原因，否则 null。extra：本机 BepInEx/core 与 interop 目录里实际有的程序集名（运行时补充；离线可为 null）。</summary>
    public static string Reserved(string simpleName, ISet<string> extra = null)
    {
        if (string.IsNullOrEmpty(simpleName)) return "程序集没有名字";
        foreach (var r in ReservedExact)
            if (string.Equals(simpleName, r, StringComparison.OrdinalIgnoreCase)) return $"'{simpleName}' 是平台 / 游戏 / 运行时自带的程序集名";
        foreach (var p in ReservedPrefix)
            if (simpleName.StartsWith(p, StringComparison.OrdinalIgnoreCase)) return $"'{simpleName}' 以 {p} 开头（这个前缀留给平台 / BepInEx / interop / 运行时）";
        if (extra != null && extra.Contains(simpleName)) return $"'{simpleName}' 与 BepInEx/core 或 interop 里的程序集同名";
        return null;
    }

    /// <summary>读 mod.json 的 csharp 段并核对 csharp/ 目录；没有 csharp 段也没有 csharp/*.dll 返回 null。出错抛 InvalidDataException（整套 mod 不启用）。</summary>
    public static CsharpSpec Read(JsonElement root, string modId, string dir, ISet<string> extraReserved = null)
    {
        var csDir = Path.Combine(dir, DirName);
        var files = Directory.Exists(csDir)
            ? Directory.GetFiles(csDir, "*", SearchOption.AllDirectories).Select(f => Path.GetRelativePath(csDir, f).Replace('\\', '/')).OrderBy(f => f, StringComparer.Ordinal).ToList()
            : new List<string>();
        var has = root.ValueKind == JsonValueKind.Object && root.TryGetProperty("csharp", out var cs) && cs.ValueKind != JsonValueKind.Null;
        if (!has)
        {
            if (files.Any(f => f.EndsWith(".dll", StringComparison.OrdinalIgnoreCase)))
                throw new InvalidDataException($"mod '{modId}': csharp/ 下有程序集（{string.Join(", ", files.Take(5))}），但 mod.json 没有 csharp 段（\"csharp\": {{\"assemblies\": [...]}}）");
            return null;
        }

        cs = root.GetProperty("csharp");
        if (cs.ValueKind != JsonValueKind.Object) throw new InvalidDataException($"mod '{modId}': mod.json 的 csharp 必须是对象 {{\"assemblies\": [...], \"nodes\": [...], \"min_loader\": \"x.y\"}}");
        var spec = new CsharpSpec();
        foreach (var p in cs.EnumerateObject())
            if (p.Name != "assemblies" && p.Name != "nodes" && p.Name != "min_loader")
                throw new InvalidDataException($"mod '{modId}': mod.json 的 csharp 没有键 '{p.Name}'（可用 assemblies / nodes / min_loader）");
        spec.Assemblies = Strings(cs, "assemblies", modId);
        spec.Nodes = Strings(cs, "nodes", modId);
        spec.MinLoader = cs.TryGetProperty("min_loader", out var ml) && ml.ValueKind == JsonValueKind.String ? ml.GetString() : "";
        if (spec.Assemblies.Count == 0) throw new InvalidDataException($"mod '{modId}': csharp.assemblies 至少要有一个程序集");
        foreach (var a in spec.Assemblies)
        {
            if (!AsmRe.IsMatch(a)) throw new InvalidDataException($"mod '{modId}': csharp.assemblies 的 '{a}' 必须是 csharp/ 下的 .dll 文件名（不带目录）");
            var full = Path.Combine(csDir, a);
            if (!File.Exists(full)) throw new InvalidDataException($"mod '{modId}': csharp.assemblies 登记的 {DirName}/{a} 不存在");
            string simple;
            try { simple = AssemblyName.GetAssemblyName(full).Name; }
            catch (Exception e) { throw new InvalidDataException($"mod '{modId}': {DirName}/{a} 不是 .NET 程序集: {e.Message}"); }
            var stem = a.Substring(0, a.Length - 4);
            if (!string.Equals(simple, stem, StringComparison.Ordinal))
                throw new InvalidDataException($"mod '{modId}': {DirName}/{a} 的程序集名是 '{simple}'，文件名必须与它一致（{simple}.dll）");
            var why = Reserved(simple, extraReserved);
            if (why != null) throw new InvalidDataException($"mod '{modId}': {DirName}/{a}: 不能携带与平台同名的程序集——{why}");
            spec.AssemblyNames[a] = simple;
        }

        if (spec.Assemblies.Distinct(StringComparer.OrdinalIgnoreCase).Count() != spec.Assemblies.Count) throw new InvalidDataException($"mod '{modId}': csharp.assemblies 有重复");
        var listed = new HashSet<string>(spec.Assemblies, StringComparer.OrdinalIgnoreCase);
        var extra = files.Where(f => !listed.Contains(f)).ToList();
        if (extra.Count > 0)
            throw new InvalidDataException($"mod '{modId}': csharp/ 里只能放 csharp.assemblies 登记的程序集，多出 {string.Join(", ", extra.Take(5))}");
        foreach (var n in spec.Nodes)
            if (!NodeRe.IsMatch(n)) throw new InvalidDataException($"mod '{modId}': csharp.nodes 的 '{n}' 必须匹配 ^[a-z][a-z0-9_]*$");
        if (spec.Nodes.Distinct(StringComparer.Ordinal).Count() != spec.Nodes.Count) throw new InvalidDataException($"mod '{modId}': csharp.nodes 有重复");
        spec.Hash = Hash(csDir, spec.Assemblies);
        return spec;
    }

    static List<string> Strings(JsonElement e, string key, string modId)
    {
        if (!e.TryGetProperty(key, out var v) || v.ValueKind == JsonValueKind.Null) return new List<string>();
        if (v.ValueKind != JsonValueKind.Array || v.EnumerateArray().Any(x => x.ValueKind != JsonValueKind.String))
            throw new InvalidDataException($"mod '{modId}': csharp.{key} 必须是字符串列表");
        return v.EnumerateArray().Select(x => x.GetString()).ToList();
    }

    /// <summary>程序集内容的哈希：sha256("文件名:sha256\n"…，按文件名排)。</summary>
    public static string Hash(string csDir, IEnumerable<string> assemblies)
    {
        using var sha = SHA256.Create();
        var sb = new StringBuilder();
        foreach (var a in assemblies.OrderBy(x => x, StringComparer.Ordinal))
            sb.Append(a).Append(':').Append(Convert.ToHexString(sha.ComputeHash(File.ReadAllBytes(Path.Combine(csDir, a))))).Append('\n');
        return Convert.ToHexString(sha.ComputeHash(Encoding.UTF8.GetBytes(sb.ToString()))).ToLowerInvariant();
    }

    /// <summary>整套校验（ModScanner.Validate 调）：跨 mod 的程序集同名。加载器版本够不够在扫描阶段按 mod 查（LoaderCompat，不够只剔出这个 mod）。</summary>
    public static string Validate(List<ModInfo> mods)
    {
        var owner = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        foreach (var mod in mods)
        {
            var spec = mod.Csharp;
            if (spec == null) continue;
            foreach (var simple in spec.AssemblyNames.Values)
            {
                if (owner.TryGetValue(simple, out var other))
                    return $"C# 程序集 '{simple}' 冲突: '{other}' 与 '{mod.Id}' 都带了它（程序集名要全局唯一，建议加 mod id 前缀）";
                owner[simple] = mod.Id;
            }
        }

        return null;
    }
}

public enum PluginLogLevel { Debug, Info, Warning, Error }

/// <summary>Unity / 游戏那一半（CSharpPluginsGame.cs 的 GamePlatform；测试里是假的）。</summary>
public interface IPluginPlatform
{
    void Log(PluginLogLevel level, string text);
    /// <summary>插件的 Harmony 实例（new Harmony(id)）。</summary>
    Harmony CreateHarmony(string id);
    /// <summary>对一个补丁类打补丁（ctx.Harmony.CreateClassProcessor(t).Patch()）；失败返回原因。</summary>
    string PatchClass(PluginContext ctx, Type patchClass);
    /// <summary>撤销这个插件的全部补丁（ctx.Harmony.UnpatchSelf()）。</summary>
    void Unpatch(PluginContext ctx);
    void RegisterIl2CppType(Type type);
    /// <summary>type 是否已注入 il2cpp（插件直接调 ClassInjector 也能查到）。</summary>
    bool IsInjected(Type type);
    ConfigFile OpenConfig(string modId, string pluginId);
    /// <summary>托管对象、事件、资源、逻辑层通道（卸载时 Teardown）。</summary>
    IPluginServices CreateServices(PluginContext ctx);
}

public interface IPluginServices
{
    IManagedObjects Objects { get; }
    IGameEvents Events { get; }
    IModAssets Assets { get; }
    ILogicChannel Logic { get; }
    void Teardown();
}

/// <summary>每个 mod 最近的插件错误（创意工坊详情里显示）。</summary>
public static class PluginErrors
{
    const int Keep = 12;
    static readonly Dictionary<string, List<string>> recent = new(StringComparer.Ordinal);

    public static void Add(string modId, string text)
    {
        lock (recent)
        {
            if (!recent.TryGetValue(modId ?? "", out var l)) recent[modId ?? ""] = l = new List<string>();
            l.Add($"{DateTime.Now:HH:mm:ss} {text}");
            if (l.Count > Keep) l.RemoveRange(0, l.Count - Keep);
        }
    }

    public static List<string> Of(string modId)
    {
        lock (recent) return recent.TryGetValue(modId ?? "", out var l) ? new List<string>(l) : new List<string>();
    }

    public static void Clear() { lock (recent) recent.Clear(); }
}

/// <summary>带 [mod/插件] 前缀的日志；错误同时进 PluginErrors。</summary>
public sealed class PluginLog : IModLog
{
    readonly IPluginPlatform platform;
    public readonly string ModId;
    readonly string prefix;

    public PluginLog(IPluginPlatform platform, string modId, string pluginId)
    {
        this.platform = platform;
        ModId = modId;
        prefix = $"[{modId}/{pluginId}] ";
    }

    public void Info(string message) => platform.Log(PluginLogLevel.Info, prefix + message);
    public void Warning(string message) => platform.Log(PluginLogLevel.Warning, prefix + message);
    public void Debug(string message) => platform.Log(PluginLogLevel.Debug, prefix + message);

    public void Error(string message)
    {
        platform.Log(PluginLogLevel.Error, prefix + message);
        PluginErrors.Add(ModId, message);
    }

    public void Error(string message, Exception exception) => Error(message + ": " + exception);
}

/// <summary>一个插件类的上下文（IGFModContext）。</summary>
public sealed class PluginContext : IGFModContext
{
    readonly IPluginPlatform platform;
    readonly List<(string What, Action Undo)> cleanup = new();
    Harmony harmony;
    ConfigFile config;
    IPluginServices services;
    public readonly ModPlugins Owner;
    public readonly Type PluginType;
    public IGFModPlugin Instance;
    public bool Injected;
    public bool Loaded;
    public readonly PluginLog PLog;

    public PluginContext(IPluginPlatform platform, ModPlugins owner, Type type, GFModPluginAttribute attr)
    {
        this.platform = platform;
        Owner = owner;
        PluginType = type;
        PluginId = attr.PluginId;
        PluginVersion = attr.Version ?? "";
        PLog = new PluginLog(platform, owner.Mod.Id, attr.PluginId);
    }

    public string ModId => Owner.Mod.Id;
    public string ModVersion => Owner.Mod.Version;
    public string ModDir => Owner.Mod.Dir;
    public string PluginId { get; }
    public string PluginVersion { get; }
    public string LoaderVersion => CsharpRules.LoaderVersion;
    public IModLog Log => PLog;
    public string HarmonyId => $"gfmod.plugin.{ModId}.{PluginId}";
    bool patchedAny;
    /// <summary>用过 Harmony（取过实例或经 PatchAll / PatchClass 打过补丁）：卸载时要 UnpatchSelf。</summary>
    public bool HarmonyUsed => harmony != null || patchedAny;
    public Harmony HarmonyIfAny => harmony;
    public Harmony Harmony => harmony ??= platform.CreateHarmony(HarmonyId);
    public ConfigFile Config => config ??= platform.OpenConfig(ModId, PluginId);
    IPluginServices Services => services ??= platform.CreateServices(this);
    /// <summary>已建的服务（没用过 Objects / Events / Assets / Logic 的插件为 null）。</summary>
    public IPluginServices ServicesIfAny => services;
    public IManagedObjects Objects => Services.Objects;
    public IGameEvents Events => Services.Events;
    public IModAssets Assets => Services.Assets;
    public ILogicChannel Logic => Services.Logic;
    public INodeRegistry Nodes => nodes ??= new NodeRegistryView(this);
    NodeRegistryView nodes;
    public ICameraControl Camera => camera ??= Present(new PluginCamera(ModId, PluginId));
    public ICrosshairControl Crosshair => crosshair ??= Present(new PluginCrosshair(ModId, PluginId));
    ICameraControl camera;
    ICrosshairControl crosshair;
    bool presentCleanup;

    /// <summary>第一次用 Camera / Crosshair 时登记卸载清理：撤掉本插件经它们登记的全部持有者（PresentOwners.ReleasePlugin）。</summary>
    T Present<T>(T view)
    {
        if (presentCleanup) return view;
        presentCleanup = true;
        OnCleanup(() =>
        {
            var n = PresentOwners.ReleasePlugin(ModId, PluginId);
            if (n > 0) platform.Log(PluginLogLevel.Info, $"GFDIAG csharp present-release mod={ModId} plugin={PluginId} owners={n}");
        });
        return view;
    }
    public bool GameReady => PluginHost.GameReady;

    public int PatchAll()
    {
        var failed = 0;
        Type[] types;
        try { types = PluginType.Assembly.GetTypes(); }
        catch (ReflectionTypeLoadException e) { types = e.Types.Where(t => t != null).ToArray(); }
        foreach (var t in types.OrderBy(t => t.FullName, StringComparer.Ordinal))
            if (IsPatchClass(t) && !PatchClass(t)) failed++;
        return failed;
    }

    public static bool IsPatchClass(Type t)
    {
        try { return t.GetCustomAttributes(typeof(HarmonyAttribute), false).Length > 0; }
        catch { return false; }
    }

    public bool PatchClass(Type patchClass)
    {
        string err;
        patchedAny = true;
        try { err = platform.PatchClass(this, patchClass); }
        catch (Exception e) { err = e.Message; }
        if (err == null)
        {
            platform.Log(PluginLogLevel.Info, $"GFDIAG csharp patch mod={ModId} plugin={PluginId} class={patchClass.FullName}");
            return true;
        }

        platform.Log(PluginLogLevel.Error, $"PATCHFAIL {patchClass.FullName}: {err}（mod {ModId} 插件 {PluginId}）");
        PluginErrors.Add(ModId, $"PATCHFAIL {patchClass.FullName}: {err}");
        return false;
    }

    public void RegisterType<T>() where T : class => RegisterType(typeof(T));

    public void RegisterType(Type type)
    {
        platform.RegisterIl2CppType(type);
        Injected = true;
        Owner.Injected = true;
        platform.Log(PluginLogLevel.Info, $"GFDIAG csharp inject mod={ModId} plugin={PluginId} type={type.FullName}（注入过 il2cpp 类型：卸载只能停用，开发期不能热重载）");
    }

    public T Track<T>(T disposable) where T : IDisposable
    {
        if (disposable != null) cleanup.Add(("track " + disposable.GetType().Name, disposable.Dispose));
        return disposable;
    }

    public void OnCleanup(Action undo)
    {
        if (undo != null) cleanup.Add(("cleanup", undo));
    }

    /// <summary>经平台分发的回调（事件、托管组件、节点）里的异常：按 mod 记录，不传给游戏。</summary>
    public void Fault(string where, Exception e)
    {
        platform.Log(PluginLogLevel.Error, $"GFDIAG csharp error mod={ModId} plugin={PluginId} where={where}: {e}");
        PluginErrors.Add(ModId, $"{where}: {e.GetType().Name}: {e.Message}");
    }

    /// <summary>撤销这个插件经上下文登记的一切。每一步单独 try，不因一步失败漏掉后面的。返回出错的步数。</summary>
    public int Teardown(string why)
    {
        var errors = 0;
        if (Instance != null && Loaded)
        {
            try { Instance.OnUnload(); }
            catch (Exception e) { errors++; Fault("OnUnload", e); }
        }

        Loaded = false;
        try { PluginHost.BeforeTeardown?.Invoke(this, why); }
        catch (Exception e) { errors++; Fault("teardown-nodes", e); }
        CustomNodes.Unregister(this);
        if (HarmonyUsed)
        {
            try { platform.Unpatch(this); }
            catch (Exception e) { errors++; Fault("unpatch", e); }
        }

        for (var i = cleanup.Count - 1; i >= 0; i--)
        {
            try { cleanup[i].Undo(); }
            catch (Exception e) { errors++; Fault(cleanup[i].What, e); }
        }

        cleanup.Clear();
        if (services != null)
        {
            try { services.Teardown(); }
            catch (Exception e) { errors++; Fault("services", e); }
        }

        services = null;
        try { config?.Save(); }
        catch { }
        return errors;
    }

    public int CleanupCount => cleanup.Count;
}

sealed class NodeRegistryView : INodeRegistry
{
    readonly PluginContext ctx;
    public NodeRegistryView(PluginContext ctx) => this.ctx = ctx;
    public void Register(string name, Func<ICustomNode> factory) => CustomNodes.Register(ctx, name, factory);
}

/// <summary>自定义节点的登记表：全名 "&lt;mod id&gt;:&lt;名字&gt;" -> (插件上下文, 工厂)。</summary>
public static class CustomNodes
{
    static readonly Dictionary<string, (PluginContext Ctx, Func<ICustomNode> Factory)> map = new(StringComparer.Ordinal);

    public static string FullName(string modId, string name) => modId + ":" + name;

    public static void Register(PluginContext ctx, string name, Func<ICustomNode> factory)
    {
        if (factory == null) throw new ArgumentNullException(nameof(factory));
        if (name == null || name.Contains(':')) throw new ArgumentException($"节点名 '{name}' 不带 mod 前缀（全名由平台拼成 {ctx.ModId}:<名字>）");
        var spec = ctx.Owner.Mod.Csharp;
        if (spec == null || !spec.Nodes.Contains(name))
            throw new ArgumentException($"节点 '{name}' 没有登记在 mod '{ctx.ModId}' 的 mod.json csharp.nodes 里（登记的：{string.Join(", ", spec?.Nodes ?? new List<string>())}）");
        var full = FullName(ctx.ModId, name);
        if (map.TryGetValue(full, out var old) && old.Ctx.Loaded && old.Ctx != ctx)
            throw new ArgumentException($"节点 {full} 已经由插件 {old.Ctx.PluginId} 注册");
        map[full] = (ctx, factory);
    }

    public static bool TryGet(string full, out PluginContext ctx, out Func<ICustomNode> factory)
    {
        ctx = null;
        factory = null;
        if (full == null || !map.TryGetValue(full, out var v)) return false;
        ctx = v.Ctx;
        factory = v.Factory;
        return true;
    }

    public static List<string> Of(string modId) => map.Keys.Where(k => k.StartsWith(modId + ":", StringComparison.Ordinal)).OrderBy(k => k, StringComparer.Ordinal).ToList();

    public static void Unregister(PluginContext ctx)
    {
        foreach (var k in map.Where(kv => kv.Value.Ctx == ctx).Select(kv => kv.Key).ToList()) map.Remove(k);
    }

    public static int Count => map.Count;
}

/// <summary>
///     一个自定义节点负责销毁的对象（纯逻辑，游戏里 T = UnityEngine.Object，测试里随便什么引用类型）：Root + 节点 Own 登记的对象。
///     Close 一次性销毁仍存活的全部对象并关上登记（之后再登记的立即销毁）；过几帧 Leaked 再数一遍还活着的（Unity 的 Destroy 在帧末才生效）。
/// </summary>
public sealed class NodeObjects<T> where T : class
{
    readonly List<T> owned = new();
    readonly Func<T, bool> alive;
    readonly Action<T> destroy;
    List<T> closed;

    public NodeObjects(Func<T, bool> alive, Action<T> destroy)
    {
        this.alive = alive;
        this.destroy = destroy;
    }

    public bool Closed => closed != null;
    /// <summary>登记过的个数（不含 Root；重复登记算一次）。</summary>
    public int Owned => owned.Count;
    /// <summary>节点结束后才登记、当场销毁的个数。</summary>
    public int LateOwned { get; private set; }

    public T Own(T obj)
    {
        if (obj == null || !alive(obj)) return obj;
        if (Closed)
        {
            LateOwned++;
            Safe(obj);
            closed.Add(obj);
            return obj;
        }

        if (!owned.Contains(obj)) owned.Add(obj);
        return obj;
    }

    /// <summary>销毁 root 与仍存活的登记对象；返回这次销毁的个数（root 算一个；登记对象若就是 root 不重复算）。</summary>
    public int Close(T root)
    {
        if (Closed) return 0;
        closed = new List<T>();
        var n = 0;
        foreach (var o in owned)
        {
            if (o == null || ReferenceEquals(o, root) || !alive(o)) continue;
            Safe(o);
            closed.Add(o);
            n++;
        }

        if (root != null && alive(root))
        {
            Safe(root);
            closed.Add(root);
            n++;
        }

        return n;
    }

    /// <summary>Close 时销毁过的对象里现在还活着的（Destroy 失败、或被别处复活 / 引用着的原生对象没走）。</summary>
    public List<T> Leaked() => closed == null ? new List<T>() : closed.Where(o => o != null && alive(o)).ToList();

    void Safe(T o)
    {
        try { destroy(o); }
        catch { }
    }
}

/// <summary>自定义节点的结束判定（纯逻辑）：每帧推进前看要不要直接结束、结束后过几帧核对有没有漏掉的对象、按 mod 过滤的批量结束。</summary>
public static class NodeReaper
{
    /// <summary>超过载体时长多久还没收到结束回调就算孤儿（秒）。</summary>
    public const float OrphanGrace = 0.5f;
    /// <summary>结束后隔几帧核对对象是否都已销毁（Unity 的 Destroy 在当帧末尾生效）。</summary>
    public const int SweepFrames = 2;

    /// <summary>null = 继续推进；否则是结束原因。所属施放已收尾 -> skill-gone；过了时长 + 宽限 -> orphan。</summary>
    public static string Decide(bool runFinished, float elapsed, float duration)
    {
        if (runFinished) return "skill-gone";
        if (elapsed > duration + OrphanGrace) return "orphan";
        return null;
    }

    /// <summary>批量结束时这个节点在不在范围里：modId 为 null = 全部（换关 / 回大厅），否则只结束那个 mod 的（插件停用 / 卸载 / 重载）。</summary>
    public static bool InScope(string nodeMod, string scopeMod) => scopeMod == null || string.Equals(nodeMod, scopeMod, StringComparison.Ordinal);

    public static bool SweepDue(int endFrame, int nowFrame) => nowFrame - endFrame >= SweepFrames;

    public enum FinishMode { Ignore, Carrier, LocalOnly }

    /// <summary>
    ///     插件 Finish 怎么结束：载体的提前结束标记 ShootEnd 挂在技能对象上、同一技能对象上的手动结束载体都看它。
    ///     武器连发时新旧两次施放共用同一个技能对象——旧节点置位会让新节点的载体提前结束。所以只有这个节点所属的施放仍是技能对象的当前施放、
    ///     且同一技能对象上没有别的还在跑的自定义节点时才置位（Carrier：载体报 Over，逻辑层同号节点跟着结束）；否则只结束自己的客户端节点
    ///     （LocalOnly：载体与逻辑层节点到时自然结束，客户端不再上报）。两种都当场结束客户端节点。
    /// </summary>
    public static FinishMode Finish(bool isLocal, bool ended, bool finishRequested, bool runIsCurrent, int otherLiveOnSkill)
    {
        if (!isLocal || ended || finishRequested) return FinishMode.Ignore;
        return runIsCurrent && otherLiveOnSkill == 0 ? FinishMode.Carrier : FinishMode.LocalOnly;
    }
}

/// <summary>
///     插件托管物体（ctx.Objects.Create）的规则。插件的 OnLoad 跑在 BepInEx 链式加载期——游戏的第一个场景还没载入；
///     这时新建的 GameObject 只做 DontDestroyOnLoad 不够，第一个场景载入时会被销毁（实机：HitMarkers 的宿主在 Chainloader startup complete 之后立刻 behaviour-died，
///     代理组件的 Update 一次都没跑，命中光点永远不消失）。BepInEx 自己的组件宿主（BasePlugin.AddComponent）同样设 HideAndDontSave + DontDestroyOnLoad。
/// </summary>
public static class ManagedObjectRules
{
    /// <summary>UnityEngine.HideFlags 的值（纯逻辑核心不引用 Unity）：DontSave = 52，HideAndDontSave = 61（HideInHierarchy 1 | HideInInspector 2 | DontSave 52 | NotEditable 8）。</summary>
    public const int DontSave = 52, HideAndDontSave = 61;

    public static int HostFlags(bool persistent) => persistent ? HideAndDontSave : 0;

    /// <summary>托管组件的宿主在插件还加载着时被销毁：给出原因提示（加载期 = 游戏就绪之前，多半是场景载入把加载期建的物体清掉了）。</summary>
    public static string DeathHint(bool pluginLoaded, bool gameReady, bool disposed)
    {
        if (disposed || !pluginLoaded) return "插件撤销";
        return gameReady ? "宿主物体被销毁（插件或游戏销毁了它；之后不再有 Update）"
            : "宿主物体在加载期被销毁（游戏就绪之前：加载期建的物体要用 ctx.Objects.Create，平台设 HideAndDontSave + DontDestroyOnLoad）";
    }
}

public enum ModPluginState { NotLoaded, Loaded, Unloaded, Failed }

/// <summary>一个 mod 的全部插件：自己的加载上下文、程序集、插件类的上下文。</summary>
public sealed class ModPlugins
{
    public readonly ModInfo Mod;
    public ModLoadContext Alc;
    public readonly List<Assembly> Assemblies = new();
    public readonly List<PluginContext> Contexts = new();
    public bool Injected;
    public ModPluginState State;
    public string Error;
    public int Generation;      // 第几次加载（重载 +1）

    public ModPlugins(ModInfo mod) => Mod = mod;
}

/// <summary>
///     每个 mod 一个加载上下文（不可回收）：本 mod 登记的程序集从字节加载（不锁文件，开发期可以覆盖后重载）；
///     依赖的 mod（requires 的传递闭包）的程序集按名字解析到它们已加载的那一份；其余（GFMod.Api、BepInEx、Harmony、interop、运行时）交给默认上下文。
///     不用可回收的上下文：CoreCLR 不支持对可回收程序集里的委托做封送（Marshal.GetFunctionPointerForDelegate），而 ClassInjector 注入类型、
///     Il2CppInterop 的原生补丁都要这样做（docs/csharp_plugins.md「卸载」）。
/// </summary>
public sealed class ModLoadContext : AssemblyLoadContext
{
    readonly ModPlugins owner;
    readonly PluginHost host;
    readonly Dictionary<string, Assembly> own = new(StringComparer.OrdinalIgnoreCase);

    public ModLoadContext(ModPlugins owner, PluginHost host) : base($"gfmod:{owner.Mod.Id}#{owner.Generation}", isCollectible: false)
    {
        this.owner = owner;
        this.host = host;
    }

    public Assembly LoadOwn(string file)
    {
        var simple = owner.Mod.Csharp.AssemblyNames[file];
        if (own.TryGetValue(simple, out var a)) return a;
        var path = Path.Combine(owner.Mod.Dir, CsharpRules.DirName, file);
        var pdb = Path.ChangeExtension(path, ".pdb");
        using var dll = new MemoryStream(File.ReadAllBytes(path));
        using var sym = File.Exists(pdb) ? new MemoryStream(File.ReadAllBytes(pdb)) : null;
        a = sym != null ? LoadFromStream(dll, sym) : LoadFromStream(dll);
        own[simple] = a;
        return a;
    }

    protected override Assembly Load(AssemblyName name)
    {
        if (own.TryGetValue(name.Name ?? "", out var mine)) return mine;
        foreach (var kv in owner.Mod.Csharp.AssemblyNames)
            if (string.Equals(kv.Value, name.Name, StringComparison.OrdinalIgnoreCase)) return LoadOwn(kv.Key);
        var dep = host.ResolveFromDependencies(owner.Mod, name.Name);
        if (dep != null) return dep;
        return null;      // 默认上下文（平台、BepInEx、Harmony、interop）
    }
}

/// <summary>全部 mod 插件的宿主：按依赖顺序加载、全有或全无、卸载、开发期重载。</summary>
public sealed class PluginHost
{
    public static PluginHost Current;
    public static bool GameReady;
    /// <summary>插件上下文撤销之前（Unity 那一半用来结束这个插件正在跑的自定义节点）。</summary>
    public static Action<PluginContext, string> BeforeTeardown;

    readonly IPluginPlatform platform;
    public readonly List<ModPlugins> Loaded = new();       // 加载顺序
    readonly Dictionary<string, ModInfo> byId = new(StringComparer.Ordinal);
    readonly Dictionary<string, int> generations = new(StringComparer.Ordinal);    // 每个 mod 第几次加载（重载 +1；加载上下文名带它）

    public PluginHost(IPluginPlatform platform) => this.platform = platform;

    void Diag(string text) => platform.Log(PluginLogLevel.Info, "GFDIAG csharp " + text);

    public ModPlugins Find(string id) => Loaded.FirstOrDefault(m => m.Mod.Id == id);

    /// <summary>mods：已按依赖排序的整套 mod（ScanResult.Mods）。带 C# 插件的按顺序加载；任何一个出错 -> 已加载的全部撤销，返回错误（整套 mod 不启用）。</summary>
    public string LoadAll(IReadOnlyList<ModInfo> mods)
    {
        foreach (var m in mods) byId[m.Id] = m;
        var withCs = mods.Where(m => m.Csharp != null).ToList();
        if (withCs.Count == 0) return null;
        Diag($"load-all mods=[{string.Join(",", withCs.Select(m => m.Id))}]");
        foreach (var mod in withCs)
        {
            var err = LoadMod(mod);
            if (err == null) continue;
            UnloadAll("rollback");
            Diag($"load-failed mod={mod.Id} rollback=all: {err}");
            return err;
        }

        return null;
    }

    /// <summary>
    ///     加载一个 mod 的插件；失败时它自己已加载的部分撤销并返回原因（不动别的 mod）。
    ///     规则：每个程序集都能加载、类型都能取到；实现 IGFModPlugin 的类必须带 [GFModPlugin(mod id, 插件 id, 版本)] 且 mod id 与所在 mod 相同；
    ///     至少一个插件类；每个插件的 OnLoad 不抛异常；csharp.nodes 里登记的节点在 OnLoad 之后都已注册。
    /// </summary>
    public string LoadMod(ModInfo mod)
    {
        var prev = Find(mod.Id);
        generations.TryGetValue(mod.Id, out var gen);
        generations[mod.Id] = ++gen;
        var mp = new ModPlugins(mod) { Generation = gen };
        if (prev != null) Loaded.Remove(prev);
        Loaded.Add(mp);
        string Fail(string why)
        {
            mp.Error = why;
            foreach (var c in Enumerable.Reverse(mp.Contexts)) c.Teardown("load-failed");
            mp.State = ModPluginState.Failed;
            Loaded.Remove(mp);
            PluginErrors.Add(mod.Id, why);
            platform.Log(PluginLogLevel.Error, $"GFDIAG csharp mod-failed mod={mod.Id}: {why}");
            return why;
        }

        Diag($"load mod={mod.Id} assemblies=[{string.Join(",", mod.Csharp.Assemblies)}] gen={mp.Generation}（带 C# 插件的 mod 自动信任，不需要确认）");
        try
        {
            mp.Alc = new ModLoadContext(mp, this);
            foreach (var file in mod.Csharp.Assemblies)
            {
                try { mp.Assemblies.Add(mp.Alc.LoadOwn(file)); }
                catch (Exception e) { return Fail($"mod '{mod.Id}' 的 C# 程序集 {file} 加载失败: {e.GetType().Name}: {e.Message}"); }
            }

            var plugins = new List<(Type Type, GFModPluginAttribute Attr, string File)>();
            for (var i = 0; i < mp.Assemblies.Count; i++)
            {
                var asm = mp.Assemblies[i];
                var file = mod.Csharp.Assemblies[i];
                Type[] types;
                try { types = asm.GetTypes(); }
                catch (ReflectionTypeLoadException e)
                {
                    var first = string.Join("; ", e.LoaderExceptions.Where(x => x != null).Select(x => x.Message).Distinct().Take(3));
                    return Fail($"mod '{mod.Id}' 的 C# 程序集 {file} 有类型取不到（引用的程序集缺失或版本不对；插件只能引用 GFMod.Api、BepInEx、Harmony、interop 与依赖的 mod 的程序集）: {first}");
                }

                foreach (var t in types.OrderBy(t => t.FullName, StringComparer.Ordinal))
                {
                    var bep = t.GetCustomAttributesData().FirstOrDefault(a => a.AttributeType.FullName == "BepInEx.BepInPlugin");
                    if (bep != null)
                        platform.Log(PluginLogLevel.Warning, $"GFDIAG csharp bepinplugin mod={mod.Id} type={t.FullName}: mod 插件要用 [GFModPlugin(\"{mod.Id}\", \"<插件 id>\", \"<版本>\")] 向 GFMod 注册；[BepInPlugin] 不起作用（BepInEx 不扫 mods 目录）");
                    var foreign = t.GetCustomAttributesData().FirstOrDefault(a => a.AttributeType.FullName == typeof(GFModPluginAttribute).FullName && a.AttributeType != typeof(GFModPluginAttribute));
                    if (foreign != null) return Fail($"mod '{mod.Id}' 的 {file}: {t.FullName} 的 [GFModPlugin] 来自另一份 GFMod.Api（{foreign.AttributeType.Assembly.Location}），必须引用平台的 GFMod.Api 且不要随 mod 携带它");
                    var attr = t.GetCustomAttribute<GFModPluginAttribute>(false);
                    var isPlugin = typeof(IGFModPlugin).IsAssignableFrom(t) && !t.IsInterface;
                    if (attr == null)
                    {
                        if (isPlugin && !t.IsAbstract) return Fail($"mod '{mod.Id}' 的 {file}: 插件类 {t.FullName} 没有 [GFModPlugin(\"{mod.Id}\", \"<插件 id>\", \"<版本>\")]（插件必须向 GFMod 注册自己）");
                        continue;
                    }

                    if (attr.ModId != mod.Id) return Fail($"mod '{mod.Id}' 的 {file}: {t.FullName} 的 [GFModPlugin] 写的 mod id 是 '{attr.ModId}'，与所在 mod '{mod.Id}' 不符");
                    if (!isPlugin || t.IsAbstract) return Fail($"mod '{mod.Id}' 的 {file}: {t.FullName} 带了 [GFModPlugin] 但不是实现 IGFModPlugin 的具体类");
                    if (string.IsNullOrEmpty(attr.PluginId) || !CsharpRules.PluginIdRe.IsMatch(attr.PluginId)) return Fail($"mod '{mod.Id}' 的 {file}: {t.FullName} 的插件 id '{attr.PluginId}' 必须匹配 ^[A-Za-z0-9][A-Za-z0-9_.-]*$");
                    if (t.GetConstructor(Type.EmptyTypes) == null) return Fail($"mod '{mod.Id}' 的 {file}: 插件类 {t.FullName} 要有无参的公共构造函数");
                    if (plugins.Any(p => p.Attr.PluginId == attr.PluginId)) return Fail($"mod '{mod.Id}': 插件 id '{attr.PluginId}' 重复（{t.FullName}）");
                    plugins.Add((t, attr, file));
                }
            }

            if (plugins.Count == 0) return Fail($"mod '{mod.Id}' 的 C# 程序集里没有插件类（[GFModPlugin(\"{mod.Id}\", …)] 且实现 IGFModPlugin）");
            foreach (var (type, attr, file) in plugins)
            {
                var ctx = new PluginContext(platform, mp, type, attr);
                mp.Contexts.Add(ctx);
                try
                {
                    ctx.Instance = (IGFModPlugin)Activator.CreateInstance(type);
                    ctx.Loaded = true;      // OnLoad 期间注册的节点要能找到它；OnLoad 抛了由 Fail 统一 Teardown（会调 OnUnload）
                    ctx.Instance.OnLoad(ctx);
                }
                catch (Exception e)
                {
                    ctx.Loaded = false;     // OnLoad 自己抛了：不再调它的 OnUnload（经上下文登记的照样撤销）
                    var inner = e is TargetInvocationException tie && tie.InnerException != null ? tie.InnerException : e;
                    ctx.Fault("OnLoad", inner);
                    return Fail($"mod '{mod.Id}' 的 C# 插件 {attr.PluginId}（{file} {type.FullName}）OnLoad 出错: {inner.GetType().Name}: {inner.Message}");
                }

                Diag($"plugin-loaded mod={mod.Id} plugin={attr.PluginId}@{attr.Version} type={type.FullName} asm={file} gen={mp.Generation}");
            }

            var registered = CustomNodes.Of(mod.Id);
            var missing = mod.Csharp.Nodes.Where(n => !registered.Contains(CustomNodes.FullName(mod.Id, n))).ToList();
            if (missing.Count > 0) return Fail($"mod '{mod.Id}': mod.json 的 csharp.nodes 登记了 {string.Join(", ", missing)}，但插件的 OnLoad 没有注册（ctx.Nodes.Register）");

            foreach (var asm in mp.Assemblies)
            {
                Type[] types;
                try { types = asm.GetTypes(); }
                catch (ReflectionTypeLoadException e) { types = e.Types.Where(t => t != null).ToArray(); }
                foreach (var t in types)
                {
                    bool inj;
                    try { inj = platform.IsInjected(t); }
                    catch { inj = false; }
                    if (!inj) continue;
                    if (!mp.Injected) Diag($"inject-detected mod={mod.Id} type={t.FullName}（注入过 il2cpp 类型：卸载只能停用，开发期不能热重载）");
                    mp.Injected = true;
                }
            }

            mp.State = ModPluginState.Loaded;
            Diag($"mod-loaded mod={mod.Id} assemblies=[{string.Join(",", mod.Csharp.Assemblies)}] plugins=[{string.Join(",", plugins.Select(p => p.Attr.PluginId))}] nodes=[{string.Join(",", registered)}] injected={mp.Injected} hash={mod.Csharp.Hash.Substring(0, Math.Min(12, mod.Csharp.Hash.Length))}");
            return null;
        }
        catch (Exception e)
        {
            return Fail($"mod '{mod.Id}' 的 C# 插件加载出错: {e}");
        }
    }

    /// <summary>依赖的 mod（requires 的传递闭包）里已加载的、名字为 simple 的程序集。</summary>
    public Assembly ResolveFromDependencies(ModInfo mod, string simple)
    {
        foreach (var depId in DependencyClosure(mod))
        {
            var mp = Find(depId);
            if (mp == null) continue;
            var a = mp.Assemblies.FirstOrDefault(x => string.Equals(x.GetName().Name, simple, StringComparison.OrdinalIgnoreCase));
            if (a != null) return a;
        }

        return null;
    }

    public List<string> DependencyClosure(ModInfo mod)
    {
        var seen = new HashSet<string>(StringComparer.Ordinal);
        var order = new List<string>();
        var stack = new Stack<string>(mod.Requires.AsEnumerable().Reverse());
        while (stack.Count > 0)
        {
            var id = stack.Pop();
            if (!seen.Add(id)) continue;
            order.Add(id);
            if (byId.TryGetValue(id, out var m))
                foreach (var d in Enumerable.Reverse(m.Requires)) stack.Push(d);
        }

        return order;
    }

    /// <summary>依赖了 id（直接或间接）且已加载的 mod，按加载顺序。</summary>
    public List<ModPlugins> Dependents(string id) => Loaded.Where(m => m.Mod.Id != id && DependencyClosure(m.Mod).Contains(id)).ToList();

    /// <summary>停用一个 mod 的插件（先停依赖它的）。程序集留在进程里（不可回收的加载上下文）。</summary>
    public void UnloadMod(string id, string why)
    {
        var mp = Find(id);
        if (mp == null) return;
        foreach (var dep in Enumerable.Reverse(Dependents(id))) UnloadMod(dep.Mod.Id, why + "-dependency");
        var errors = 0;
        foreach (var c in Enumerable.Reverse(mp.Contexts)) errors += c.Teardown(why);
        mp.State = ModPluginState.Unloaded;
        Loaded.Remove(mp);
        Diag($"unloaded mod={id} why={why} errors={errors} injected={mp.Injected}{(mp.Injected ? "（注入的 il2cpp 类型留在进程里，只是停用）" : "")}");
    }

    public void UnloadAll(string why)
    {
        foreach (var mp in Enumerable.Reverse(Loaded.ToList()))
            if (Loaded.Contains(mp)) UnloadMod(mp.Mod.Id, why);
    }

    /// <summary>开发期重载：停用 id 与依赖它的 mod，按 reread 重新读 mod（mod.json / csharp/），再按原顺序加载。注入过 il2cpp 类型的拒绝（返回原因）。</summary>
    public string Reload(string id, Func<ModInfo, ModInfo> reread)
    {
        var mp = Find(id);
        if (mp == null) return $"mod '{id}' 没有已加载的 C# 插件";
        var chain = new List<ModPlugins> { mp };
        chain.AddRange(Dependents(id));
        var pinned = chain.FirstOrDefault(m => m.Injected);
        if (pinned != null)
            return $"mod '{pinned.Mod.Id}' 的插件注入过 il2cpp 类型（ClassInjector），注入的类型无法注销、同名类型不能再注入：不能热重载，请重启游戏";
        var order = Loaded.Where(chain.Contains).Select(m => m.Mod).ToList();
        UnloadMod(id, "reload");
        foreach (var old in order)
        {
            ModInfo fresh;
            try { fresh = reread(old) ?? old; }
            catch (Exception e) { return $"mod '{old.Id}' 重新读取失败: {e.Message}"; }
            byId[fresh.Id] = fresh;
            if (fresh.Csharp == null) continue;
            var err = LoadMod(fresh);
            if (err != null) return err;
        }

        Diag($"reloaded mod={id} chain=[{string.Join(",", order.Select(m => m.Id))}]");
        return null;
    }
}
