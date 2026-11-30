// mod 的 C# 插件（docs/csharp_plugins.md）——Unity / 游戏那一半：日志接入、Harmony 与 ClassInjector、配置文件、托管对象与代理组件、
// 平台事件（游戏就绪 / 进局 / 换关 / 出局 / 回大厅 / 每帧）、mod 资源、与逻辑层的通道（gfmod:cs: 下发、C2GSClientEvent 类型 72 上行）、
// 自定义节点（node.Custom）的客户端运行（SkillRun 的 partial）、开发期重载（标记文件 BepInEx/gfmod/csharp_reload）。
// 纯逻辑（加载、注册规则、回滚、卸载）在 CSharpPlugins.cs。诊断关键字 GFDIAG csharp …
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using BepInEx;
using BepInEx.Configuration;
using GFMod.Api;
using HarmonyLib;
using Il2CppInterop.Runtime.Injection;
using Il2CppInterop.Runtime.InteropTypes;
using Il2CppInterop.Runtime.InteropTypes.Arrays;
using SkillBolt;
using UnityEngine;

namespace GFMod.Loader;

static class CsharpHost
{
    public static PluginHost Host;
    static readonly DiagLimiter limiter = new();

    public static void Diag(string key, string text, int max = 20)
    {
        if (limiter.Allow(key, max)) Plugin.L.LogMessage("GFDIAG csharp " + text);
    }

    /// <summary>本机 BepInEx/core、interop、加载器目录里的程序集名：mod 的 C# 程序集不能与它们同名（CsharpRules.Reserved 的运行时补充）。</summary>
    public static void CollectReserved()
    {
        var set = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var dir in new[] { Path.Combine(Paths.BepInExRootPath, "core"), Path.Combine(Paths.BepInExRootPath, "interop"), Plugin.PluginDir })
        {
            try
            {
                if (Directory.Exists(dir))
                    foreach (var f in Directory.GetFiles(dir, "*.dll")) set.Add(Path.GetFileNameWithoutExtension(f));
            }
            catch { }
        }

        ModScanner.ReservedAssemblies = set;
    }

    /// <summary>Plugin.Load 里调：没有带 C# 插件的 mod 时什么都不做（Host 保持 null）。</summary>
    public static string LoadAll(IReadOnlyList<ModInfo> mods)
    {
        if (!mods.Any(m => m.Csharp != null)) return null;
        Host = new PluginHost(new GamePlatform());
        PluginHost.Current = Host;
        PluginHost.BeforeTeardown = (ctx, why) => CustomNodeRun.AbortAll(ctx, why);
        var err = Host.LoadAll(mods);
        if (err != null) Host = PluginHost.Current = null;
        return err;
    }

    // ------------------------------------------------------------ 平台事件

    static bool inWar, wasLobby, readySent, overlapAfterReady;
    static int level;
    static float nextLobbyCheck, nextReloadCheck;

    static IEnumerable<GameServices> All()
    {
        if (Host == null) yield break;
        foreach (var mp in Host.Loaded.ToList())
        foreach (var c in mp.Contexts.ToList())
            if (c.Loaded && c.ServicesIfAny is GameServices s) yield return s;
    }

    public static void OnLevel(string where)
    {
        if (Host == null) return;
        var first = !inWar;
        if (!first) CustomNodeRun.AbortAll(null, "level");      // 换关：上一关还在跑的节点连同对象一起清掉
        inWar = true;
        level = first ? 1 : level + 1;
        Diag("level-" + level, $"event level={level} war-start={first} ({where})", 40);
        foreach (var s in All())
        {
            if (first) s.Ev.Fire("WarStarted", e => e.RaiseWarStarted());
            s.Ev.Fire("LevelStarted", e => e.RaiseLevel(level));
        }
    }

    public static void OnWarEnd(string where)
    {
        CustomNodeRun.AbortAll(null, "war-end");
        if (Host == null || !inWar) return;
        inWar = false;
        Diag("war-end", $"event war-end ({where})", 40);
        foreach (var s in All()) s.Ev.Fire("WarEnded", e => e.RaiseWarEnded(where));
    }

    public static void Tick()
    {
        if (Host == null) return;
        var now = Time.unscaledTime;
        if (!readySent && Workshop.GameReady)
        {
            readySent = true;
            PluginHost.GameReady = true;
            Diag("ready", "event game-ready", 1);
            foreach (var s in All()) s.Ev.Fire("GameReady", e => e.RaiseReady());
            overlapAfterReady = true;           // 插件可能在 GameReady 里才打补丁：下一帧再查一次重叠
        }
        else if (overlapAfterReady)
        {
            overlapAfterReady = false;
            PatchOverlapScan.Run("game-ready");
        }

        if (now >= nextLobbyCheck)
        {
            nextLobbyCheck = now + 0.5f;
            bool lobby;
            try { lobby = UnityEngine.Object.FindObjectOfType<UIScript.PC_Home_Panel_logic>() != null; }
            catch { lobby = false; }
            if (lobby && !wasLobby)
            {
                Diag("lobby", "event lobby", 20);
                CustomNodeRun.AbortAll(null, "lobby");      // 兜底：回大厅时还有节点没结束（正常已在 war-end 清掉）
                foreach (var s in All()) s.Ev.Fire("Lobby", e => e.RaiseLobby());
            }

            wasLobby = lobby;
        }

        var dt = Time.deltaTime;
        foreach (var s in All())
        {
            if (readySent) s.Ev.Fire("GameReady", e => e.FlushLateReady());
            s.Ev.Fire("Update", e => e.RaiseUpdate(dt));
        }
        CustomNodeRun.TickAll(dt);          // 自定义节点按全局列表推进（不依赖所属的 SkillRun 还在不在 ModSkills.runs 里）
        if (now >= nextReloadCheck)
        {
            nextReloadCheck = now + 1f;
            CheckReload();
        }
    }

    /// <summary>
    ///     开发期重载：标记文件 BepInEx/gfmod/csharp_reload（每行一个 mod id，"*" = 全部带插件的 mod）。读到后删掉标记，对每个 mod 停用 -> 重新读 mod.json 与 csharp/ -> 加载，
    ///     结果写 BepInEx/gfmod/csharp_reload.result（gfmod csharp-reload 读它）。注入过 il2cpp 类型的拒绝并提示重启游戏。
    /// </summary>
    static void CheckReload()
    {
        var marker = Path.Combine(Plugin.StateDir, "csharp_reload");
        if (!File.Exists(marker)) return;
        string[] ids;
        try { ids = File.ReadAllLines(marker).Select(l => l.Trim()).Where(l => l.Length > 0).ToArray(); File.Delete(marker); }
        catch (Exception e) { Plugin.L.LogError($"GFDIAG csharp reload marker-failed {e.Message}"); return; }
        if (ids.Contains("*")) ids = Host.Loaded.Select(m => m.Mod.Id).ToArray();
        var result = new StringBuilder();
        foreach (var id in ids)
        {
            var err = Host.Reload(id, old =>
            {
                var fresh = ModScanner.ReadMod(old.Dir);
                old.Csharp = fresh.Csharp;            // 其余内容（表行、技能…）要重启才生效：只换 C# 插件
                return old;
            });
            var line = err == null ? $"ok {id}" : $"fail {id}: {err}";
            result.AppendLine(line);
            if (err == null) Plugin.L.LogMessage($"GFDIAG csharp reload mod={id} ok（指纹仍是启动时的；联机前重启游戏）");
            else Plugin.L.LogWarning($"GFDIAG csharp reload mod={id} refused: {err}");
        }

        try { File.WriteAllText(Path.Combine(Plugin.StateDir, "csharp_reload.result"), result.ToString(), new UTF8Encoding(false)); }
        catch { }
        PatchOverlapScan.Run("reload");
    }
}

/// <summary>
///     补丁重叠检测（Unity 一半）：遍历 Harmony.GetAllPatchedMethods()，按补丁 owner 归到来源，交给 PatchOverlap 分级；
///     只报至少有一个 mod 来源的方法（平台与外部插件之间的不归 mod 管）。插件加载完、开发期重载后、游戏就绪后（插件可能在 GameReady 里才打补丁）各跑一次。
/// </summary>
static class PatchOverlapScan
{
    public static void Run(string why)
    {
        try
        {
            var facts = new List<PatchedMethodFacts>();
            foreach (var mb in Harmony.GetAllPatchedMethods().ToList())
            {
                var info = Harmony.GetPatchInfo(mb);
                if (info == null) continue;
                var f = new PatchedMethodFacts { Method = Describe(mb) };
                void Add(IEnumerable<Patch> ps, PatchKind k)
                {
                    if (ps == null) return;
                    foreach (var p in ps)
                    {
                        var pm = p.PatchMethod;
                        f.Patches.Add(new PatchFact
                        {
                            Owner = p.owner, Kind = k, Method = pm == null ? "?" : $"{pm.DeclaringType?.FullName}.{pm.Name}",
                            CanSkipOriginal = k == PatchKind.Prefix && pm != null && pm.ReturnType == typeof(bool),
                            WritesResult = pm != null && pm.GetParameters().Any(x => x.Name == "__result" && x.ParameterType.IsByRef),
                        });
                    }
                }

                Add(info.Prefixes, PatchKind.Prefix);
                Add(info.Postfixes, PatchKind.Postfix);
                Add(info.Transpilers, PatchKind.Transpiler);
                Add(info.Finalizers, PatchKind.Finalizer);
                Add(info.ILManipulators, PatchKind.ILManipulator);
                facts.Add(f);
            }

            var ids = Plugin.Scan.Mods.Select(m => m.Id).ToList();
            var found = PatchOverlap.Find(facts, ids).Where(o => o.Sources.Any(s => ids.Contains(s))).ToList();
            PatchOverlap.Current = found;
            foreach (var o in found) (o.Level == OverlapLevel.High ? (Action<object>)Plugin.L.LogWarning : Plugin.L.LogMessage)(PatchOverlap.LogLine(o));
            Plugin.L.LogMessage($"GFDIAG csharp patch-overlap-scan why={why} patched-methods={facts.Count} overlaps={found.Count} high={found.Count(o => o.Level == OverlapLevel.High)}");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"GFDIAG csharp patch-overlap-scan-failed why={why}: {e}");
        }
    }

    static string Describe(System.Reflection.MethodBase m) =>
        $"{m.DeclaringType?.FullName}::{m.Name}({string.Join(",", m.GetParameters().Select(p => p.ParameterType.Name))})";
}

public class CsharpTicker : MonoBehaviour
{
    public CsharpTicker(IntPtr ptr) : base(ptr) { }

    void Update()
    {
        try { CsharpHost.Tick(); }
        catch (Exception e) { CsharpHost.Diag("tick-error", $"tick-error {e}", 5); }
    }
}

[HarmonyPatch(typeof(HeroCtrlMgr), nameof(HeroCtrlMgr.SetHeroCtrl))]
static class CsharpLevelPatch
{
    static void Postfix() => CsharpHost.OnLevel("SetHeroCtrl");
}

[HarmonyPatch(typeof(HeroCtrlMgr), nameof(HeroCtrlMgr.ClearHero))]
static class CsharpClearPatch
{
    static void Postfix() => CsharpHost.OnWarEnd("ClearHero");
}

[HarmonyPatch(typeof(HeroCtrlMgr), nameof(HeroCtrlMgr.OutWarClear))]
static class CsharpOutWarPatch
{
    static void Postfix() => CsharpHost.OnWarEnd("OutWarClear");
}

// ------------------------------------------------------------ 平台实现

sealed class GamePlatform : IPluginPlatform
{
    public void Log(PluginLogLevel level, string text)
    {
        switch (level)
        {
            case PluginLogLevel.Debug: Plugin.L.LogDebug(text); break;
            case PluginLogLevel.Info: Plugin.L.LogMessage(text); break;
            case PluginLogLevel.Warning: Plugin.L.LogWarning(text); break;
            default: Plugin.L.LogError(text); break;
        }
    }

    public Harmony CreateHarmony(string id) => new(id);

    public string PatchClass(PluginContext ctx, Type patchClass)
    {
        try
        {
            ctx.Harmony.CreateClassProcessor(patchClass).Patch();
            return null;
        }
        catch (Exception e)
        {
            return e.InnerException != null ? $"{e.Message} -> {e.InnerException.Message}" : e.Message;
        }
    }

    public void Unpatch(PluginContext ctx) => ctx.HarmonyIfAny?.UnpatchSelf();

    public void RegisterIl2CppType(Type type)
    {
        if (!ClassInjector.IsTypeRegisteredInIl2Cpp(type)) ClassInjector.RegisterTypeInIl2Cpp(type);
    }

    public bool IsInjected(Type type) => typeof(Il2CppObjectBase).IsAssignableFrom(type) && !type.IsAbstract && !type.ContainsGenericParameters && ClassInjector.IsTypeRegisteredInIl2Cpp(type);

    public ConfigFile OpenConfig(string modId, string pluginId) => new(Path.Combine(Paths.ConfigPath, $"gfmod.{modId}.{pluginId}.cfg"), true);

    public IPluginServices CreateServices(PluginContext ctx) => new GameServices(ctx);
}

sealed class GameServices : IPluginServices
{
    public readonly PluginContext Ctx;
    public readonly ManagedObjects Obj;
    public readonly GameEvents Ev;
    public readonly ModAssets Res;
    public readonly LogicChannel Chan;

    public GameServices(PluginContext ctx)
    {
        Ctx = ctx;
        Obj = new ManagedObjects(ctx);
        Ev = new GameEvents(ctx);
        Res = new ModAssets(ctx, Obj);
        Chan = new LogicChannel(ctx);
    }

    public IManagedObjects Objects => Obj;
    public IGameEvents Events => Ev;
    public IModAssets Assets => Res;
    public ILogicChannel Logic => Chan;

    public void Teardown()
    {
        Ev.Clear();
        CsharpChannel.Remove(Ctx);
        Res.Teardown();
        Obj.Teardown();
    }
}

sealed class GameEvents : IGameEvents
{
    readonly PluginContext ctx;
    public GameEvents(PluginContext ctx) => this.ctx = ctx;

    Action ready;
    readonly List<Action> lateReady = new();

    /// <summary>订阅时游戏已经就绪：下一帧补发一次（只给这个处理函数）。</summary>
    public event Action GameReady
    {
        add { ready += value; if (PluginHost.GameReady && value != null) lateReady.Add(value); }
        remove { ready -= value; lateReady.Remove(value); }
    }

    public event Action Lobby;
    public event Action WarStarted;
    public event Action<int> LevelStarted;
    public event Action<string> WarEnded;
    public event Action<float> Update;

    public void RaiseReady() { lateReady.Clear(); Each(ready, d => ((Action)d)(), "GameReady"); }

    /// <summary>每帧：补发给游戏就绪之后才订阅的处理函数。</summary>
    public void FlushLateReady()
    {
        if (lateReady.Count == 0) return;
        var list = lateReady.ToArray();
        lateReady.Clear();
        foreach (var d in list) Each(d, x => ((Action)x)(), "GameReady");
    }
    public void RaiseLobby() => Each(Lobby, d => ((Action)d)(), "Lobby");
    public void RaiseWarStarted() => Each(WarStarted, d => ((Action)d)(), "WarStarted");
    public void RaiseLevel(int n) => Each(LevelStarted, d => ((Action<int>)d)(n), "LevelStarted");
    public void RaiseWarEnded(string why) => Each(WarEnded, d => ((Action<string>)d)(why), "WarEnded");
    public void RaiseUpdate(float dt) => Each(Update, d => ((Action<float>)d)(dt), "Update");

    readonly Dictionary<Delegate, int> faults = new();

    void Each(Delegate multi, Action<Delegate> call, string what)
    {
        if (multi == null) return;
        foreach (var d in multi.GetInvocationList())
        {
            if (faults.TryGetValue(d, out var n) && n >= 10) continue;      // 连续出错 10 次的处理函数不再调
            try { call(d); faults.Remove(d); }
            catch (Exception e)
            {
                faults[d] = (n = faults.TryGetValue(d, out var k) ? k + 1 : 1);
                ctx.Fault("event " + what, e);
                if (n == 10) ctx.PLog.Warning($"事件 {what} 的处理函数 {d.Method.Name} 连续出错 10 次，已停用");
            }
        }
    }

    public void Fire(string what, Action<GameEvents> raise)
    {
        try { raise(this); }
        catch (Exception e) { ctx.Fault("event " + what, e); }
    }

    public void Clear()
    {
        ready = null; lateReady.Clear(); Lobby = null; WarStarted = null; LevelStarted = null; WarEnded = null; Update = null;
        faults.Clear();
    }
}

sealed class ManagedObjects : IManagedObjects
{
    readonly PluginContext ctx;
    readonly List<UnityEngine.Object> tracked = new();
    readonly List<BehaviourHandle> handles = new();

    public ManagedObjects(PluginContext ctx) => this.ctx = ctx;

    public GameObject Create(string name, bool persistent = true)
    {
        var go = new GameObject($"[{ctx.ModId}] {name}");
        if (persistent)
        {
            go.hideFlags = (HideFlags)ManagedObjectRules.HostFlags(true);     // 加载期建的物体只做 DontDestroyOnLoad 会在第一个场景载入时被销毁（ManagedObjectRules）
            UnityEngine.Object.DontDestroyOnLoad(go);
        }
        tracked.Add(go);
        return go;
    }

    public T AddComponent<T>(GameObject go) where T : Component
    {
        var c = go.AddComponent<T>();
        if (c != null) tracked.Add(c);
        return c;
    }

    public IBehaviourHandle Attach(GameObject go, IBehaviour behaviour)
    {
        if (go == null || behaviour == null) throw new ArgumentNullException(go == null ? nameof(go) : nameof(behaviour));
        BehaviourProxy.EnsureRegistered();
        var proxy = go.AddComponent<BehaviourProxy>();
        var h = new BehaviourHandle(ctx, go, proxy, behaviour, handles);
        BehaviourProxy.Bind(proxy, h);
        handles.Add(h);
        bool active;
        try { active = go.activeInHierarchy && proxy != null && proxy.enabled; }
        catch { active = false; }
        CsharpHost.Diag($"behaviour-attach-{ctx.ModId}-{behaviour.GetType().Name}",
            $"behaviour-attach mod={ctx.ModId} plugin={ctx.PluginId} type={behaviour.GetType().Name} go={go.name} active={active} proxy={(proxy != null)} flags={go.hideFlags} ready={PluginHost.GameReady}", 10);
        if (!PluginHost.GameReady && ((int)go.hideFlags & ManagedObjectRules.DontSave) != ManagedObjectRules.DontSave)
            ctx.PLog.Warning($"托管组件 {behaviour.GetType().Name} 挂在加载期新建、没设 HideAndDontSave 的物体 {go.name} 上：第一个场景载入时它会被销毁、Update 不再运行（用 ctx.Objects.Create 建宿主）");
        return h;
    }

    public T Track<T>(T obj) where T : UnityEngine.Object
    {
        if (obj != null) tracked.Add(obj);
        return obj;
    }

    public void Destroy(UnityEngine.Object obj)
    {
        if (obj == null) return;
        tracked.Remove(obj);
        UnityEngine.Object.Destroy(obj);
    }

    public void Teardown()
    {
        foreach (var h in handles.ToList()) h.Dispose();
        handles.Clear();
        var n = 0;
        for (var i = tracked.Count - 1; i >= 0; i--)
        {
            try
            {
                if (tracked[i] != null) { UnityEngine.Object.Destroy(tracked[i]); n++; }
            }
            catch (Exception e) { ctx.Fault("destroy", e); }
        }

        tracked.Clear();
        if (n > 0) CsharpHost.Diag($"destroyed-{ctx.ModId}-{ctx.PluginId}", $"destroyed mod={ctx.ModId} plugin={ctx.PluginId} objects={n}", 20);
    }
}

sealed class BehaviourHandle : IBehaviourHandle
{
    readonly PluginContext ctx;
    readonly List<BehaviourHandle> owner;
    public readonly IBehaviour Behaviour;
    public BehaviourProxy Proxy;
    public int Faults;
    bool dead;

    public BehaviourHandle(PluginContext ctx, GameObject go, BehaviourProxy proxy, IBehaviour b, List<BehaviourHandle> owner)
    {
        this.ctx = ctx;
        GameObject = go;
        Proxy = proxy;
        Behaviour = b;
        this.owner = owner;
    }

    public GameObject GameObject { get; }
    public bool Alive => !dead && GameObject != null;

    bool firstUpdate;

    public void Call(string what, Action<IBehaviour> f)
    {
        if (dead || Faults >= 10) return;
        if (!firstUpdate && what == "Update")
        {
            firstUpdate = true;      // 证明代理组件的 Update 真的在跑（插件靠它做淡出 / 回收的，不跑就会留东西）
            CsharpHost.Diag($"behaviour-update-{ctx.ModId}-{Behaviour.GetType().Name}", $"behaviour-update mod={ctx.ModId} plugin={ctx.PluginId} type={Behaviour.GetType().Name} first=1", 10);
        }

        try { f(Behaviour); Faults = 0; }
        catch (Exception e)
        {
            Faults++;
            ctx.Fault($"behaviour {Behaviour.GetType().Name}.{what}", e);
            if (Faults >= 10) ctx.PLog.Warning($"托管组件 {Behaviour.GetType().Name} 连续出错 10 次，已停用");
        }
    }

    /// <summary>GameObject 被销毁（代理的 OnDestroy）。</summary>
    public void Died()
    {
        if (dead) return;
        dead = true;
        CsharpHost.Diag($"behaviour-died-{ctx.ModId}-{Behaviour.GetType().Name}",
            $"behaviour-died mod={ctx.ModId} plugin={ctx.PluginId} type={Behaviour.GetType().Name} loaded={ctx.Loaded} ready={PluginHost.GameReady} disposing={disposing} updated={firstUpdate}（{ManagedObjectRules.DeathHint(ctx.Loaded, PluginHost.GameReady, disposing)}）", 10);
        Call("OnDestroy", b => b.OnDestroy());
        owner.Remove(this);
    }

    bool disposing;

    public void Dispose()
    {
        if (dead) return;
        disposing = true;
        var p = Proxy;
        Died();
        BehaviourProxy.Unbind(p);
        try { if (p != null) UnityEngine.Object.Destroy(p); }
        catch { }
    }
}

/// <summary>
///     平台的代理组件（加载器注入一次）：把 Update / LateUpdate / OnDestroy 转发给插件的 IBehaviour。插件不需要注入自己的类型就能有"组件"，保持可重载。
/// </summary>
public class BehaviourProxy : MonoBehaviour
{
    public BehaviourProxy(IntPtr ptr) : base(ptr) { }

    static readonly Dictionary<IntPtr, BehaviourHandle> map = new();
    static bool registered;

    internal static void EnsureRegistered()
    {
        if (registered) return;
        if (!ClassInjector.IsTypeRegisteredInIl2Cpp<BehaviourProxy>()) ClassInjector.RegisterTypeInIl2Cpp<BehaviourProxy>();
        registered = true;
    }

    internal static void Bind(BehaviourProxy p, BehaviourHandle h) => map[p.Pointer] = h;
    internal static void Unbind(BehaviourProxy p) { if (p != null) map.Remove(p.Pointer); }

    BehaviourHandle H => map.TryGetValue(Pointer, out var h) ? h : null;

    void Update() { var h = H; h?.Call("Update", b => b.Update(Time.deltaTime)); }
    void LateUpdate() { var h = H; h?.Call("LateUpdate", b => b.LateUpdate(Time.deltaTime)); }

    void OnDestroy()
    {
        var h = H;
        map.Remove(Pointer);
        h?.Died();
    }
}

sealed class ModAssets : IModAssets
{
    readonly PluginContext ctx;
    readonly ManagedObjects objects;
    readonly Dictionary<string, AssetBundle> bundles = new(StringComparer.OrdinalIgnoreCase);

    public ModAssets(PluginContext ctx, ManagedObjects objects)
    {
        this.ctx = ctx;
        this.objects = objects;
    }

    public string Path(string rel)
    {
        if (string.IsNullOrEmpty(rel)) throw new ArgumentException("路径为空");
        var root = System.IO.Path.GetFullPath(ctx.ModDir);
        var full = System.IO.Path.GetFullPath(System.IO.Path.Combine(root, rel));
        if (!full.StartsWith(root.TrimEnd(System.IO.Path.DirectorySeparatorChar) + System.IO.Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
            throw new ArgumentException($"路径 '{rel}' 跳出了 mod 目录");
        return full;
    }

    public bool Exists(string rel) => File.Exists(Path(rel));
    public byte[] ReadBytes(string rel) => File.ReadAllBytes(Path(rel));
    public string ReadText(string rel) => File.ReadAllText(Path(rel), Encoding.UTF8);

    public AssetBundle LoadBundle(string rel)
    {
        var full = Path(rel);
        if (bundles.TryGetValue(full, out var b) && b != null) return b;
        b = AssetBundle.LoadFromFile(full);
        if (b == null) throw new InvalidOperationException($"资源包 {rel} 载入失败（文件坏了，或这个包已经被别处载入过）");
        bundles[full] = b;
        CsharpHost.Diag("bundle-" + full, $"bundle mod={ctx.ModId} plugin={ctx.PluginId} path={rel}", 5);
        return b;
    }

    public Texture2D LoadTexture(string rel)
    {
        var tex = new Texture2D(2, 2, TextureFormat.RGBA32, false, false);
        if (!ImageConversion.LoadImage(tex, (Il2CppStructArray<byte>)ReadBytes(rel)))
        {
            UnityEngine.Object.Destroy(tex);
            throw new InvalidDataException($"图片 {rel} 无法解码");
        }

        tex.name = $"[{ctx.ModId}] {rel}";
        tex.hideFlags = HideFlags.DontUnloadUnusedAsset;
        return objects.Track(tex);
    }

    public Sprite LoadSprite(string rel)
    {
        var tex = LoadTexture(rel);
        var sp = Sprite.Create(tex, new Rect(0, 0, tex.width, tex.height), new Vector2(0.5f, 0.5f), 100f, 0);
        sp.hideFlags = HideFlags.DontUnloadUnusedAsset;
        return objects.Track(sp);
    }

    public void Teardown()
    {
        foreach (var b in bundles.Values)
            try { if (b != null) b.Unload(true); }
            catch (Exception e) { ctx.Fault("bundle-unload", e); }
        bundles.Clear();
    }
}

sealed class LogicChannel : ILogicChannel
{
    readonly PluginContext ctx;
    public LogicChannel(PluginContext ctx) => this.ctx = ctx;

    public bool Send(string channel, string json)
    {
        if (string.IsNullOrEmpty(channel)) throw new ArgumentException("频道不能为空");
        JsonNode data;
        try { data = string.IsNullOrEmpty(json) ? null : JsonNode.Parse(json); }
        catch (Exception e) { throw new ArgumentException("json 不是合法的 JSON: " + e.Message); }
        return CsharpChannel.SendEvent(ctx, new JsonObject { ["k"] = "msg", ["m"] = ctx.ModId, ["c"] = channel, ["d"] = data }, "msg " + channel);
    }

    public void On(string channel, Action<LogicMessage> handler) => CsharpChannel.Add(ctx, channel, handler);
}

/// <summary>插件 <-> 逻辑层：下发 "gfmod:cs:<序号>:<片号>:<片数>:<base64>"（runtime/gfmod/_csharp.encode），上行 C2GSClientEvent(72, lstKey)（编码同界面事件）。</summary>
static class CsharpChannel
{
    public const string Prefix = "gfmod:cs:";
    public const int EventType = Spec.Channels.CsharpEvent;
    static readonly UiAssembler assembler = new();
    static readonly List<(PluginContext Ctx, string Mod, string Channel, Action<LogicMessage> Fn)> handlers = new();

    public static void Add(PluginContext ctx, string channel, Action<LogicMessage> fn)
    {
        if (string.IsNullOrEmpty(channel) || fn == null) throw new ArgumentException("频道与处理函数都不能为空");
        handlers.Add((ctx, ctx.ModId, channel, fn));
    }

    public static void Remove(PluginContext ctx) => handlers.RemoveAll(h => h.Ctx == ctx);

    public static bool SendEvent(PluginContext ctx, JsonObject payload, string what)
    {
        int hero = 0;
        try { hero = HeroCtrlMgr.HeroID; } catch { }
        if (hero == 0)
        {
            CsharpHost.Diag("send-nohero-" + ctx.ModId, $"send-skip mod={ctx.ModId} {what}: 不在局内（没有本机英雄）", 5);
            return false;
        }

        var bytes = Encoding.UTF8.GetBytes(payload.ToJsonString());
        if (bytes.Length > UiConst.MaxEventBytes) throw new ArgumentException($"发给逻辑层的消息 {bytes.Length} 字节，超过上限 {UiConst.MaxEventBytes}");
        var words = UiEventCodec.Pack(bytes);
        var list = new Il2CppSystem.Collections.Generic.List<int>();
        foreach (var w in words) list.Add(w);
        s2cnetwar.C2GSClientEvent(EventType, list);
        CsharpHost.Diag($"send-{ctx.ModId}-{what}", $"send mod={ctx.ModId} {what} bytes={bytes.Length} words={words.Count}", 30);
        return true;
    }

    public static bool TryParse(string text, out int seq, out int index, out int count, out string data)
    {
        seq = index = count = 0;
        data = null;
        if (text == null || !text.StartsWith(Prefix, StringComparison.Ordinal)) return false;
        var parts = text.Substring(Prefix.Length).Split(new[] { ':' }, 4);
        if (parts.Length != 4 || !int.TryParse(parts[0], out seq) || !int.TryParse(parts[1], out index) || !int.TryParse(parts[2], out count)) return false;
        if (count < 1 || index < 0 || index >= count) return false;
        data = parts[3];
        return true;
    }

    /// <summary>OCAni.SetTrigger 收到 "gfmod:cs:…"（LaunchTriggerPatch 转来）。to="self" 只处理挂在本机英雄上的。</summary>
    public static void OnTrigger(int obj, string text)
    {
        if (!TryParse(text, out var seq, out var idx, out var cnt, out var data))
        {
            CsharpHost.Diag("msg-bad", $"msg-bad text={(text.Length > 60 ? text.Substring(0, 60) : text)}", 5);
            return;
        }

        string json;
        try { json = assembler.Add(seq, idx, cnt, data, Time.unscaledTime); }
        catch (Exception e) { CsharpHost.Diag("msg-decode", $"msg-decode-failed {e.Message}", 5); return; }
        if (json == null) return;
        JsonObject p;
        try { p = JsonNode.Parse(json) as JsonObject; }
        catch { return; }
        if (p == null) return;
        int hero = 0;
        try { hero = HeroCtrlMgr.HeroID; } catch { }
        var to = (string)p["to"] ?? "self";
        var local = hero != 0 && obj == hero;
        if (to == "self" && !local) return;
        var msg = new LogicMessage { ModId = (string)p["m"], Channel = (string)p["c"], Json = p["d"]?.ToJsonString() ?? "null", HeroObjectId = obj, ForLocalHero = local };
        var n = 0;
        foreach (var h in handlers.ToList())
        {
            if (h.Mod != msg.ModId || h.Channel != msg.Channel || !h.Ctx.Loaded) continue;
            n++;
            try { h.Fn(msg); }
            catch (Exception e) { h.Ctx.Fault("logic " + msg.Channel, e); }
        }

        CsharpHost.Diag($"recv-{msg.ModId}-{msg.Channel}", $"recv mod={msg.ModId} channel={msg.Channel} obj={obj} local={local} handlers={n} bytes={json.Length}", 30);
    }
}

// ------------------------------------------------------------ 自定义节点（node.Custom）

/// <summary>一个自定义节点实例在客户端的运行：载体 TimerCartoon 存活期间由插件的 ICustomNode 驱动。</summary>
sealed class CustomNodeRun : INodeContext
{
    static readonly List<CustomNodeRun> live = new();
    const int CreatureMask = (1 << 4) | (1 << 11) | (1 << 12) | (1 << 16) | (1 << 20);   // 游戏射线掩码 0xC0111811 去掉场景层（0/24/30/31，SkillMath.IsSceneLayer）

    readonly SkillRun run;
    readonly SkillNodeRow row;
    readonly int key;
    readonly PluginContext ctx;
    ICustomNode impl;
    JsonElement args;
    int faults, reported;
    float t0;
    public bool FinishRequested, Ended;

    // 节点负责销毁的对象：Root + Own 登记的（不靠父子关系）；结束后隔 NodeReaper.SweepFrames 帧核对一次，再写 node-end
    readonly NodeObjects<UnityEngine.Object> objects = new(o => o != null, o => UnityEngine.Object.Destroy(o));
    static readonly List<(CustomNodeRun Run, int Frame, string Line)> sweeps = new();

    CustomNodeRun(SkillRun run, SkillNodeRow row, int key, int chain, string full, PluginContext ctx, float duration)
    {
        this.run = run;
        this.row = row;
        this.key = key;
        this.ctx = ctx;
        Chain = chain;
        Name = full;
        Duration = duration;
        ArgsJson = string.IsNullOrEmpty(row.ArgsJson) ? "{}" : row.ArgsJson;
        try { args = JsonDocument.Parse(ArgsJson).RootElement.Clone(); }
        catch { args = JsonDocument.Parse("{}").RootElement.Clone(); }
    }

    public static CustomNodeRun Begin(SkillRun run, SkillNodeRow row, int key, int chain, float duration, CCartoonBase carrier)
    {
        row.Str.TryGetValue("custom", out var full);
        if (!CustomNodes.TryGet(full, out var ctx, out var factory) || !ctx.Loaded)
        {
            CsharpHost.Diag("node-missing-" + full, $"node-missing name={full} sid={run.Row.Sid} node={row.Index}（没有插件注册这个节点，或插件已卸载 / 未加载：只剩载体 Timer）", 5);
            return null;
        }

        var r = new CustomNodeRun(run, row, key, chain, full, ctx, duration) { t0 = Time.time };
        try
        {
            r.impl = factory();
            if (r.impl == null) throw new InvalidOperationException("节点工厂返回了 null");
        }
        catch (Exception e)
        {
            ctx.Fault("node-factory " + full, e);
            return null;
        }

        try
        {
            r.AimOrigin = r.CasterPosition;
            var fwd = run.Skill.AttTran != null ? run.Skill.AttTran.forward : Vector3.forward;
            r.AimDirection = fwd;
            r.AimPoint = r.AimOrigin + fwd * 30f;
            if (run.Ctrl)
            {
                var start = CArgBase.GetCameraCenterPosition(run.Skill, carrier);
                var end = CArgBase.GetSceneCenterPosition(run.Skill, carrier, false);
                if ((end - start).sqrMagnitude > 1e-6f)
                {
                    r.AimOrigin = start;
                    r.AimDirection = (end - start).normalized;
                    r.AimPoint = end;
                }
            }
        }
        catch (Exception e) { CsharpHost.Diag("node-aim", $"node-aim-failed name={full}: {e.Message}", 3); }

        r.Root = new GameObject($"[{ctx.ModId}] node {full}");
        r.Root.transform.position = r.CasterPosition;
        live.Add(r);
        CsharpHost.Diag($"node-start-{full}", $"node-start name={full} sid={run.Row.Sid} node={row.Index} chain={chain} local={run.Ctrl} time={duration:0.00} max_hits={r.MaxHits}", 20);
        r.Call("Start", () => r.impl.Start(r));
        return r;
    }

    void Call(string what, Action f)
    {
        if (faults >= 3 && what == "Update") return;
        try { f(); }
        catch (Exception e)
        {
            faults++;
            ctx.Fault($"node {Name}.{what}", e);
        }
    }

    public void Tick(float dt)
    {
        if (Ended) return;
        Call("Update", () => impl.Update(this, dt));
        if (FinishRequested) End("finish");
    }

    /// <summary>
    ///     结束节点（任何原因都走这里）：先调插件的 End，再销毁 Root 与 Own 登记的全部对象；node-end 日志隔两帧核对过后再写（leaked = 销毁后仍存活的对象数，应为 0）。
    ///     tree = 结束那一刻 Root 下的物体数（含 Root；当帧被插件 Destroy 的还算在里面，之前帧销毁的不算——它只说明 Root 下还剩什么，不代表漏没漏）。
    /// </summary>
    public void End(string why)
    {
        if (Ended) return;
        Ended = true;
        live.Remove(this);
        Call("End", () => impl.End(this, why));
        var tree = 0;
        var destroyed = 0;
        try
        {
            if (Root != null) tree = Root.GetComponentsInChildren<Transform>(true).Length;
            destroyed = objects.Close(Root);
        }
        catch (Exception e) { CsharpHost.Diag("node-destroy", $"node-destroy-failed name={Name}: {e.Message}", 5); }

        Root = null;
        sweeps.Add((this, Time.frameCount,
            $"node-end name={Name} mod={ModId} sid={run.Row.Sid} node={row.Index} why={why} reported={reported} elapsed={Elapsed:0.00} tree={tree} owned={objects.Owned} destroyed={destroyed}"));
    }

    /// <summary>结束后隔几帧核对：Root 与登记对象都应已销毁；还活着的逐个再销毁一次并写出名字。</summary>
    static void Sweep()
    {
        if (sweeps.Count == 0) return;
        var now = Time.frameCount;
        for (var i = sweeps.Count - 1; i >= 0; i--)
        {
            var (r, frame, line) = sweeps[i];
            if (!NodeReaper.SweepDue(frame, now)) continue;
            sweeps.RemoveAt(i);
            List<UnityEngine.Object> leaked;
            try { leaked = r.objects.Leaked(); }
            catch { leaked = new List<UnityEngine.Object>(); }
            var names = new List<string>();
            foreach (var o in leaked)
            {
                try
                {
                    names.Add(o.name);
                    UnityEngine.Object.DestroyImmediate(o);
                }
                catch { }
            }

            var late = r.objects.LateOwned > 0 ? $" late-owned={r.objects.LateOwned}" : "";
            var text = line + $" leaked={leaked.Count}{late}" + (names.Count > 0 ? $" leaked-names=[{string.Join(",", names)}]" : "");
            CsharpHost.Diag(leaked.Count > 0 ? $"node-leak-{r.Name}" : $"node-end-{r.Name}", text, leaked.Count > 0 ? 50 : 60);
        }
    }

    /// <summary>
    ///     批量结束：插件停用 / 卸载 / 重载（ctx = 那个插件，结束这个 mod 的全部节点）、换关与回大厅（ctx = null，全部）。
    ///     结束即销毁 Root 与登记对象；之后的核对照常进行。
    /// </summary>
    public static void AbortAll(PluginContext ctx, string why)
    {
        var n = 0;
        foreach (var r in live.ToList())
            if (NodeReaper.InScope(r.ModId, ctx?.ModId))
            {
                r.End(why);
                n++;
            }

        if (n > 0) CsharpHost.Diag("node-abort-" + why, $"node-abort why={why} mod={ctx?.ModId ?? "*"} nodes={n}", 20);
    }

    /// <summary>
    ///     每帧推进全部节点；兜底：所属的施放已经收尾（Finished）、或过了载体时长 + 0.5 秒还没收到结束回调的节点直接结束。
    ///     实机：武器连发时新的一次施放复用同一个技能对象（ModSkills.runs 按技能对象记，旧施放被顶掉、不再推进、收不到结束），节点的光球留在地图上。
    /// </summary>
    public static void TickAll(float dt)
    {
        foreach (var r in live.ToList())
        {
            if (r.FinishRequested) { r.End("finish"); continue; }      // 在 Update 之外调的 Finish
            var why = NodeReaper.Decide(r.run.Finished, r.Elapsed, r.Duration);
            if (why != null) { r.End(why); continue; }
            r.Tick(dt);
        }

        Sweep();
    }

    public string Name { get; }
    public string ModId => ctx.ModId;
    public int SkillSid => run.Row.Sid;
    public int NodeIndex => row.Index;
    public int Chain { get; }
    public bool IsLocal => run.Ctrl;

    public int CasterObjectId
    {
        get { try { return run.Skill.AttID; } catch { return 0; } }
    }

    public Vector3 CasterPosition
    {
        get { try { return CArgBase.CrtArgSelfPos(run.Skill); } catch { return Root != null ? Root.transform.position : Vector3.zero; } }
    }

    public Vector3 AimOrigin { get; private set; }
    public Vector3 AimDirection { get; private set; }
    public Vector3 AimPoint { get; private set; }
    public float Duration { get; }
    public float Elapsed => Time.time - t0;
    public double Charge => run.Charge;
    public string ArgsJson { get; }
    public GameObject Root { get; private set; }

    public T Own<T>(T obj) where T : UnityEngine.Object
    {
        if (obj == null) return obj;
        objects.Own(obj);
        if (objects.Closed) CsharpHost.Diag("node-late-own-" + Name, $"node-late-own name={Name} object={obj.name}（节点已结束，登记的对象当场销毁）", 5);
        return obj;
    }

    public IModLog Log => ctx.Log;
    public int MaxHits => row.Num.TryGetValue("max_hits", out var v) ? (int)v : 8;
    public int HitsLeft => Math.Max(0, MaxHits - reported);

    public T Arg<T>(string name, T fallback)
    {
        if (args.ValueKind != JsonValueKind.Object || !args.TryGetProperty(name, out var v) || v.ValueKind == JsonValueKind.Null) return fallback;
        try
        {
            object o = typeof(T) == typeof(float) ? (float)v.GetDouble() : typeof(T) == typeof(double) ? v.GetDouble() : typeof(T) == typeof(int) ? (int)Math.Round(v.GetDouble())
                : typeof(T) == typeof(bool) ? v.GetBoolean() : typeof(T) == typeof(string) ? (v.ValueKind == JsonValueKind.String ? v.GetString() : v.GetRawText())
                : JsonSerializer.Deserialize<T>(v.GetRawText());
            return (T)o;
        }
        catch { return fallback; }
    }

    static JsonArray V3(Vector3 p) => new() { Math.Round(p.x, 2), Math.Round(p.y, 2), Math.Round(p.z, 2) };

    bool SendNode(JsonObject o, string what)
    {
        if (!IsLocal || Ended) return false;
        o["m"] = ModId;
        o["s"] = SkillSid;
        o["n"] = NodeIndex;
        try { return CsharpChannel.SendEvent(ctx, o, what); }
        catch (Exception e) { ctx.Fault($"node {Name}.{what}", e); return false; }
    }

    public bool ReportHit(Vector3 point, float radius, string tag = null)
    {
        if (HitsLeft <= 0) return false;
        CsharpHost.Diag($"node-hit-{Name}", $"node-hit name={Name} sid={SkillSid} point={point} radius={radius:0.00} caster={CasterPosition} tag={tag}", 40);
        var o = new JsonObject { ["k"] = "hit", ["p"] = V3(point), ["r"] = Math.Round(radius, 2) };
        if (!string.IsNullOrEmpty(tag)) o["g"] = tag;
        if (!SendNode(o, "hit")) return false;
        reported++;
        return true;
    }

    public bool ReportHitObject(int objectId, Vector3 point, string tag = null)
    {
        if (HitsLeft <= 0) return false;
        CsharpHost.Diag($"node-hit-{Name}", $"node-hit name={Name} sid={SkillSid} object={objectId} point={point} caster={CasterObjectId}@{CasterPosition} tag={tag}", 40);
        var o = new JsonObject { ["k"] = "hit", ["p"] = V3(point), ["o"] = objectId };
        if (!string.IsNullOrEmpty(tag)) o["g"] = tag;
        if (!SendNode(o, "hit")) return false;
        reported++;
        return true;
    }

    public bool SendToLogic(string json)
    {
        JsonNode d;
        try { d = string.IsNullOrEmpty(json) ? null : JsonNode.Parse(json); }
        catch (Exception e) { throw new ArgumentException("json 不是合法的 JSON: " + e.Message); }
        return SendNode(new JsonObject { ["k"] = "node", ["d"] = d }, "node-event");
    }

    public void Finish()
    {
        var current = ModSkills.IsCurrent(run);
        var others = 0;
        try
        {
            var ptr = run.Skill.Pointer;
            foreach (var r in live)
                if (!ReferenceEquals(r, this) && !r.Ended && r.run.Skill != null && r.run.Skill.Pointer == ptr) others++;
        }
        catch { }

        var mode = NodeReaper.Finish(IsLocal, Ended, FinishRequested, current, others);
        if (mode == NodeReaper.FinishMode.Ignore) return;
        FinishRequested = true;
        if (mode == NodeReaper.FinishMode.Carrier)
        {
            // 载体 Timer 设了 SetEnableManualEnd：IsOverCtrl 看到技能对象的 ShootEnd 就报 Over，逻辑层同号节点跟着结束
            try { run.Skill.ShootEnd = true; }
            catch (Exception e) { ctx.Fault($"node {Name}.Finish", e); }
        }
        else
            CsharpHost.Diag("node-finish-local-" + Name, $"node-finish-local name={Name} sid={SkillSid} current={current} others={others}（技能对象已被新的施放占用：不置 ShootEnd，免得结束别人的载体；只结束本节点，载体到时结束）", 20);

        // 客户端节点在这次 Update 返回后结束（不在插件自己的 Update 里回调 End）；载体之后的结束回调对已结束的节点不再起作用
    }

    public int ObjectIdOf(Collider collider)
    {
        if (collider == null) return 0;
        try
        {
            // 游戏的射线命中认人的同一条路（IDA：RayCastCartoon.UpdateCheckRay -> SkillFunction.GetRaycastID；GetGameObjectByCollider 处理弱点 / 屏障 / 控制器层）
            var t = SkillFunction.GetGameObjectByCollider(collider);
            return t == null ? 0 : SkillFunction.GetRaycastID(t, null);
        }
        catch (Exception e)
        {
            CsharpHost.Diag("objectid-failed", $"node-objectid-failed name={Name}: {e.Message}", 3);
            return 0;
        }
    }

    public IReadOnlyList<ObjectContact> OverlapObjects(Vector3 center, float radius)
    {
        var outp = new List<ObjectContact>();
        var seen = new HashSet<int>();
        var self = CasterObjectId;
        foreach (var c in OverlapCreatures(center, radius))
        {
            var id = ObjectIdOf(c);
            if (id == 0 || id == self || !seen.Add(id)) continue;
            Vector3 p;
            try { p = c.ClosestPoint(center); }
            catch { p = c.transform.position; }
            outp.Add(new ObjectContact { ObjectId = id, Collider = c, Point = p });
        }

        return outp;
    }

    public Collider[] OverlapCreatures(Vector3 center, float radius)
    {
        var arr = Physics.OverlapSphere(center, radius, CreatureMask, QueryTriggerInteraction.Collide);
        if (arr == null) return Array.Empty<Collider>();
        var outp = new Collider[arr.Length];
        for (var i = 0; i < arr.Length; i++) outp[i] = arr[i];
        return outp;
    }
}

sealed partial class SkillRun
{
    readonly Dictionary<int, CustomNodeRun> customs = new();

    /// <summary>node.Custom 的载体：TimerCartoon（time × 100，一次）；本机施放 SetEnableManualEnd + ShootEnd=false（插件 Finish 时置真提前结束），别人的 EnableShow。</summary>
    void EnableCustom(int key, int chain, SkillNodeRow n, TimerCartoon t)
    {
        var wait = (int)Math.Round(V(n, "time", 1) * 100);
        if (Ctrl)
        {
            MarkCharge(t);
            t.EnableCtrl(Skill, wait, 1);
            t.SetEnableManualEnd();
            Skill.ShootEnd = false;
        }
        else t.EnableShow(Skill, wait, 1);

        SkillDiag.Log($"skill-init-{Row.Sid}-{key}", $"skill node InitSuccess sid={Row.Sid} node={key} kind=Custom ctrl={Ctrl} wait={wait} custom={(n.Str.TryGetValue("custom", out var cn) ? cn : "?")}", 10);
        Steps(n.Show, "start", $"node{key}");
        var r = CustomNodeRun.Begin(this, n, key, chain, wait / 100f, t);
        if (r != null) customs[key] = r;
    }

    void CustomNodeEnded(int key)
    {
        if (!customs.TryGetValue(key, out var r)) return;
        customs.Remove(key);
        r.End(r.FinishRequested ? "finish" : "timeout");
    }

    void CustomFinishAll(string why)
    {
        foreach (var r in customs.Values.ToList()) r.End(why == "end" ? "skill-end" : why);
        customs.Clear();
    }
}
