// example_csharp 的 C# 插件（docs/csharp_plugins.md）。演示：
//   * 向 GFMod 注册自己：[GFModPlugin("example_csharp", "orbit", "0.1.0")]；日志一律用 ctx.Log（带 [example_csharp/orbit] 前缀）；
//   * 自定义节点 "orbit_shot"（环绕弹，OrbitNode.cs）：@skill 里 node.Custom("orbit_shot", ...) 引用；
//   * 注入的自定义 MonoBehaviour（OrbSpin：每颗环绕弹自转 + 呼吸缩放）——注入过类型后这个 mod 的插件只能停用、不能热重载（平台会提示）；
//   * 平台托管组件（ctx.Objects.Attach，不注入类型）：命中标记的淡出（HitMarkers）；
//   * [HarmonyPatch] 特性类（HeroSetPatch，ctx.PatchAll 逐类安装）；配置项（ctx.Config -> BepInEx/config/gfmod.example_csharp.orbit.cfg）；
//   * 与逻辑层通信：每次施放结束把统计发给 Python（ctx.Logic.Send("stats")），Python 回一条 "stats_ack"；
//   * OnUnload：清掉静态引用（其余——补丁、对象、组件、节点、事件——平台自动撤销）。
using System;
using BepInEx.Configuration;
using GFMod.Api;
using UnityEngine;

namespace ExampleCsharp;

[GFModPlugin("example_csharp", "orbit", "0.1.0")]
public sealed class OrbitPlugin : IGFModPlugin
{
    internal static OrbitPlugin Instance;
    internal IGFModContext Ctx;
    internal ConfigEntry<string> OrbColor;
    internal ConfigEntry<bool> SpinOrbs;
    internal ConfigEntry<bool> ShowMarkers;
    internal HitMarkers Markers;
    internal int Casts, Hits;

    public void OnLoad(IGFModContext ctx)
    {
        // 这里是加载器初始化期：不读游戏表、不碰会读表的游戏类型（要读表等 ctx.Events.GameReady）
        Instance = this;
        Ctx = ctx;
        OrbColor = ctx.Config.Bind("Orbit", "Color", "#7fd4ff", "环绕弹的颜色（#RRGGBB）");
        SpinOrbs = ctx.Config.Bind("Orbit", "Spin", true, "环绕弹挂注入的 OrbSpin 组件（自转 + 呼吸缩放）");
        ShowMarkers = ctx.Config.Bind("Orbit", "HitMarkers", true, "命中点显示一个淡出的小光点");

        if (SpinOrbs.Value) ctx.RegisterType<OrbSpin>();       // 注入 il2cpp 类型（等价于 ClassInjector.RegisterTypeInIl2Cpp<OrbSpin>()）
        var failed = ctx.PatchAll();                            // HeroSetPatch 等 [HarmonyPatch] 类
        if (failed > 0) ctx.Log.Warning($"{failed} 个补丁类没装上（看 PATCHFAIL）");

        ctx.Nodes.Register("orbit_shot", () => new OrbitNode());

        var host = ctx.Objects.Create("hit-markers");            // 平台托管：卸载时销毁
        Markers = new HitMarkers();
        ctx.Objects.Attach(host, Markers);                       // 代理组件转发 Update（不需要注入类型）

        ctx.Events.GameReady += () => ctx.Log.Info("game ready");
        ctx.Events.LevelStarted += n => ctx.Log.Info($"level {n} started: casts so far {Casts}, hits {Hits}");
        ctx.Logic.On("stats_ack", m => ctx.Log.Info("logic acked stats: " + m.Json));
        ctx.Log.Info($"loaded v{ctx.PluginVersion} color={OrbColor.Value} spin={SpinOrbs.Value}");
    }

    public void OnUnload()
    {
        Ctx.Log.Info($"unloading after {Casts} casts / {Hits} hits");
        Markers = null;
        Instance = null;
    }

    internal Color ParseColor()
    {
        return ColorUtility.TryParseHtmlString(OrbColor.Value, out var c) ? c : new Color(0.5f, 0.83f, 1f, 1f);
    }
}

/// <summary>注入的自定义 MonoBehaviour：环绕弹自转 + 呼吸缩放。注入类型的构造函数必须是 (IntPtr)。</summary>
public class OrbSpin : MonoBehaviour
{
    public OrbSpin(IntPtr ptr) : base(ptr) { }

    float t;
    Vector3 baseScale;

    void Start() => baseScale = transform.localScale;

    void Update()
    {
        t += Time.deltaTime;
        transform.Rotate(0f, 360f * Time.deltaTime, 0f);
        transform.localScale = baseScale * (1f + 0.15f * Mathf.Sin(t * 12f));
    }
}

/// <summary>
///     平台托管组件（IBehaviour，经 ctx.Objects.Attach 挂在一个托管 GameObject 上）：命中点的小光点，0.6 秒内放大后销毁。
///     光点比节点活得久（节点结束后还在淡出），所以不登记给节点；寿命有两道保证：Update 到时销毁，另有 Unity 的延时销毁兜底（Update 不跑也会没）。
/// </summary>
sealed class HitMarkers : IBehaviour
{
    const float Life = 0.6f;
    readonly System.Collections.Generic.List<(GameObject Go, float Born)> live = new();
    bool staleWarned;

    public int Live => live.Count;

    public void Spawn(Vector3 at, Color color)
    {
        var plugin = OrbitPlugin.Instance;
        if (plugin == null || !plugin.ShowMarkers.Value) return;
        var stale = live.FindAll(m => m.Go != null && Time.time - m.Born > Life * 3f).Count;
        if (stale > 0 && !staleWarned)
        {
            staleWarned = true;       // 到时没销毁：说明 Update 没在跑（看 GFDIAG csharp behaviour-update / behaviour-died）
            plugin.Ctx.Log.Warning($"{stale} 个命中光点超时还在（托管组件的 Update 没在跑？），靠延时销毁兜底");
        }

        var go = OrbVisual.Make("hit-marker", color, 0.35f);
        go.transform.position = at;
        plugin.Ctx.Objects.Track(go);              // 卸载时没淡完的也一起销毁
        UnityEngine.Object.Destroy(go, Life + 0.2f);           // 兜底：不依赖 Update
        live.Add((go, Time.time));
    }

    public void Update(float dt)
    {
        for (var i = live.Count - 1; i >= 0; i--)
        {
            var (go, born) = live[i];
            var age = Time.time - born;
            if (go == null || age > Life)
            {
                if (go != null) OrbitPlugin.Instance?.Ctx.Objects.Destroy(go);
                live.RemoveAt(i);
                continue;
            }

            go.transform.localScale = Vector3.one * (0.35f + age * 1.2f);
        }
    }

    public void OnDestroy() => live.Clear();
}
