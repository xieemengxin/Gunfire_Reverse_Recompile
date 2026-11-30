// 自定义节点 "orbit_shot"（环绕弹，原创）：几颗光球先绕施放者转 turns 圈（途中碰到敌人就上报一次命中），
// 然后朝当前准星方向飞出，碰到敌人上报命中并消失；全部消失或飞出 range 米就提前结束节点（Finish）。
// 参数（node.Custom("orbit_shot", ...) 里写，两层同一份）：count 颗数、turns 圈数、radius 环绕半径、period 每圈秒数、speed 飞出速度、range 射程、hit_radius 碰撞半径。
// 只有本机施放的节点会上报命中；队友客户端上看到同样的表现（不上报）。命中由逻辑层核对（max_hits / max_range / per_victim）后结算伤害。
using System.Collections.Generic;
using GFMod.Api;
using HarmonyLib;
using UnityEngine;

namespace ExampleCsharp;

sealed class OrbitNode : ICustomNode
{
    sealed class Orb
    {
        public GameObject Go;
        public float Phase;
        public Vector3 Velocity;
        public bool OrbitHit, Gone;
    }

    readonly List<Orb> orbs = new();
    int count, turns;
    float radius, period, speed, range, hitR, orbitTime;
    bool launched;
    Vector3 launchFrom;
    Color color;
    int hits;

    public void Start(INodeContext node)
    {
        count = Mathf.Clamp(node.Arg("count", 3), 1, 8);
        turns = Mathf.Clamp(node.Arg("turns", 2), 0, 6);
        radius = node.Arg("radius", 1.6f);
        period = Mathf.Max(0.15f, node.Arg("period", 0.45f));
        speed = node.Arg("speed", 26f);
        range = node.Arg("range", 35f);
        hitR = node.Arg("hit_radius", 0.7f);
        orbitTime = turns * period;
        color = OrbitPlugin.Instance?.ParseColor() ?? Color.cyan;
        for (var i = 0; i < count; i++)
        {
            var go = OrbVisual.Make("orb", color, 0.32f);
            go.transform.SetParent(node.Root.transform, false);
            if (OrbitPlugin.Instance?.SpinOrbs.Value == true) go.AddComponent<OrbSpin>();     // 注入的类型：随 Root（节点结束时平台销毁）一起没
            orbs.Add(new Orb { Go = go, Phase = i * Mathf.PI * 2f / count });
        }

        if (OrbitPlugin.Instance != null) OrbitPlugin.Instance.Casts++;
        node.Log.Debug($"orbit start sid={node.SkillSid} local={node.IsLocal} count={count} turns={turns}");
    }

    public void Update(INodeContext node, float dt)
    {
        var center = node.CasterPosition + Vector3.up * 1.2f;
        var t = node.Elapsed;
        if (!launched && t >= orbitTime) Launch(node, center);
        foreach (var o in orbs)
        {
            if (o.Gone) continue;
            if (!launched)
            {
                var a = o.Phase + t / period * Mathf.PI * 2f;
                o.Go.transform.position = center + new Vector3(Mathf.Cos(a), 0f, Mathf.Sin(a)) * radius;
            }
            else
            {
                o.Go.transform.position += o.Velocity * dt;
                if ((o.Go.transform.position - launchFrom).magnitude > range) { Pop(o, false, node); continue; }
            }

            if (!node.IsLocal || node.HitsLeft <= 0) continue;
            var pos = o.Go.transform.position;
            if (!launched && o.OrbitHit) continue;                           // 环绕阶段每颗只报一次
            // 碰到的对象按对象号上报（OverlapObjects 已去掉施放者自己——实机：飞出时先碰到自己的碰撞体，按点上报的命中在逻辑层找不到敌人）；
            // 不一定是敌人（队友、可破坏物），逻辑层按号核对，不是怪物的不结算
            var contacts = node.OverlapObjects(pos, hitR);
            if (contacts.Count == 0) continue;
            var c = contacts[0];
            node.ReportHitObject(c.ObjectId, c.Point, launched ? "shot" : "orbit");
            hits++;
            if (launched) Pop(o, true, node);
            else o.OrbitHit = true;
        }

        if (launched && orbs.TrueForAll(o => o.Gone)) node.Finish();       // 全部消失：提前结束（逻辑层同号节点跟着结束）
    }

    void Launch(INodeContext node, Vector3 center)
    {
        launched = true;
        launchFrom = center;
        var cam = Camera.main;
        var dir = cam != null ? cam.transform.forward : node.AimDirection;
        foreach (var o in orbs) o.Velocity = dir.normalized * speed;
        if (node.IsLocal) node.SendToLogic("{\"phase\":\"launch\"}");     // -> 逻辑层节点类的 CustomEvent(cls, skill, data)
    }

    void Pop(Orb o, bool hit, INodeContext node)
    {
        o.Gone = true;
        if (hit) OrbitPlugin.Instance?.Markers?.Spawn(o.Go.transform.position, color);
        Object.Destroy(o.Go);
    }

    public void End(INodeContext node, string why)
    {
        foreach (var o in orbs)          // 光球都在 node.Root 下面、平台随 Root 一起销毁；这里再显式销毁一次（脱离过 Root 的也不留下）
            if (!o.Gone && o.Go != null) Object.Destroy(o.Go);
        var plugin = OrbitPlugin.Instance;
        if (plugin != null) plugin.Hits += hits;
        if (node.IsLocal && plugin != null) plugin.Ctx.Logic.Send("stats", $"{{\"sid\":{node.SkillSid},\"hits\":{hits},\"why\":\"{why}\"}}");
        orbs.Clear();       // 光球都在 node.Root 下面，平台随 Root 一起销毁
    }
}

static class OrbVisual
{
    static readonly Dictionary<Color, Material> mats = new();

    /// <summary>一颗没有碰撞体的发光小球（Sprites/Default 着色器，材质颜色即光；按颜色共用材质）。</summary>
    public static GameObject Make(string name, Color color, float size)
    {
        var go = GameObject.CreatePrimitive(PrimitiveType.Sphere);
        go.name = "[example_csharp] " + name;
        var col = go.GetComponent<Collider>();
        if (col != null) Object.Destroy(col);
        go.transform.localScale = Vector3.one * size;
        var r = go.GetComponent<Renderer>();
        if (r == null) return go;
        if (!mats.TryGetValue(color, out var m) || m == null)
        {
            var sh = Shader.Find("Sprites/Default") ?? Shader.Find("Unlit/Color");
            if (sh == null) return go;
            m = new Material(sh) { color = color, hideFlags = HideFlags.DontUnloadUnusedAsset };
            mats[color] = m;
            OrbitPlugin.Instance?.Ctx.Objects.Track(m);      // 卸载时销毁
        }

        r.sharedMaterial = m;
        return go;
    }
}

/// <summary>[HarmonyPatch] 特性类：每次建好本机英雄（进局 / 换关）记一行日志。ctx.PatchAll() 逐类安装；卸载时随插件的 Harmony 实例撤销。</summary>
[HarmonyPatch(typeof(HeroCtrlMgr), nameof(HeroCtrlMgr.SetHeroCtrl))]
static class HeroSetPatch
{
    static void Postfix(int pid) => OrbitPlugin.Instance?.Ctx.Log.Info($"hero ready pid={pid}（来自插件自己的 Harmony 补丁）");
}
