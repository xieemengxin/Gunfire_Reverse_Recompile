// 平台效果"击飞"的客户端一半：逻辑层（gfmod.fx.launch）把怪物定身，再广播 GS2CMonsterActionSM（类型 1 = 设 Trigger，名字 "gfmod:launch:<高度>:<时长>"）。
// 客户端处理这个包时调 OCAni.SetTrigger(名字)；这里拦下这个名字（不交给 Animator），由统一脚本把这只怪抛起再落下：
//   * 抬的是怪物根节点（gameTrans）下的各个子节点，不是根节点本身——根节点每帧由移动组件（NMCom 等）按服务器位置写回，直接改会被覆盖；
//     子节点（模型、骨骼、挂在骨骼上的命中碰撞体、血条挂点、特效挂点）跟着一起抬，所以浮空的怪仍能被子弹和后续技能打中。
//   * 名字含 "shadow" 的子节点不抬（脚下影子留在地面）。
//   * 每帧在 LateUpdate（动画求值之后）叠加偏移：子节点被动画写回过就以新值为基准，否则先减去上一帧的偏移，偏移不会累加。
//   * 死亡：改成从当前高度自由落体；根节点被销毁（死亡回收、场景切换）：直接丢弃；离开战斗：全部复位。
//   * 同一只怪连续被击飞：从当前高度重新起抛（规则见 LaunchArc.Start）。
// 逻辑位置始终不变。日志关键字 GFDIAG launch。
using System;
using System.Collections.Generic;
using HarmonyLib;
using Il2CppInterop.Runtime;
using UnityEngine;

namespace GFMod.Loader;

static class LaunchFx
{
    sealed class Lifted
    {
        public Transform T;
        public Vector3 LastOffset, LastWritten;
        public bool Has;
    }

    sealed class State
    {
        public int Id;
        public Transform Root;
        public OCAni Ani;
        public LaunchArc Arc;
        public readonly List<Lifted> Children = new();
    }

    static readonly Dictionary<int, State> states = new();

    public static void Start(OCAni ani, double height, double time, bool knock = false)
    {
        var root = ani.gameTrans;
        if (root == null)
        {
            SkillDiag.Log("launch-noroot", "launch skip reason=no-transform", 5);
            return;
        }

        var key = root.GetInstanceID();
        var now = Time.time;
        if (states.TryGetValue(key, out var st))
        {
            st.Arc = LaunchArc.Start(now, height, time, st.Arc);
            if (knock) SkillDiag.Log("launch-handoff-" + ani.ObjectID, $"launch -> knock handoff obj={ani.ObjectID} y0={st.Arc.Y0:0.00} peak={st.Arc.Peak:0.00} time={time:0.00}", 20);
            else SkillDiag.Log("launch-relaunch-" + ani.ObjectID, $"launch relaunch obj={ani.ObjectID} from={st.Arc.Y0:0.00} peak={st.Arc.Peak:0.00} time={time:0.00}", 10);
            return;
        }

        st = new State { Id = ani.ObjectID, Root = root, Ani = ani, Arc = LaunchArc.Start(now, height, time) };
        var skipped = new List<string>();
        for (var i = 0; i < root.childCount; i++)
        {
            var c = root.GetChild(i);
            if (c == null) continue;
            if (c.name.IndexOf("shadow", StringComparison.OrdinalIgnoreCase) >= 0)
            {
                skipped.Add(c.name);
                continue;
            }

            st.Children.Add(new Lifted { T = c });
        }

        states[key] = st;
        var colliders = 0;
        try { colliders = root.GetComponentsInChildren<Collider>(true).Length; }
        catch { }
        SkillDiag.Log("launch-start-" + root.name, $"launch start obj={st.Id} name={root.name} height={height:0.00} time={time:0.00} children={st.Children.Count} " +
                                                   $"colliders={colliders} skipped=[{string.Join(",", skipped)}]", 10);
    }

    static void Apply(State st, float h)
    {
        var off = st.Root.InverseTransformVector(Vector3.up * h);
        foreach (var c in st.Children)
        {
            if (c.T == null) continue;
            var cur = c.T.localPosition;
            var basePos = c.Has && (cur - c.LastWritten).sqrMagnitude < 1e-8f ? cur - c.LastOffset : cur;
            var next = basePos + off;
            c.T.localPosition = next;
            c.LastOffset = off;
            c.LastWritten = next;
            c.Has = true;
        }
    }

    public static void LateTick()
    {
        if (states.Count == 0) return;
        var now = Time.time;
        List<int> done = null;
        foreach (var kv in states)
        {
            var st = kv.Value;
            try
            {
                if (st.Root == null)
                {
                    (done ??= new List<int>()).Add(kv.Key);
                    SkillDiag.Log("launch-destroyed", $"launch end obj={st.Id} reason=destroyed", 10);
                    continue;
                }

                if (!st.Arc.Dropping && Dead(st))
                {
                    st.Arc.Drop(now);
                    SkillDiag.Log("launch-dead-" + st.Id, $"launch drop obj={st.Id} reason=dead from={st.Arc.DropH0:0.00}", 10);
                }

                if (st.Arc.Done(now))
                {
                    Apply(st, 0f);
                    (done ??= new List<int>()).Add(kv.Key);
                    SkillDiag.Log("launch-land-" + st.Id, $"launch land obj={st.Id}", 10);
                    continue;
                }

                Apply(st, (float)st.Arc.Height(now));
            }
            catch (Exception e)
            {
                (done ??= new List<int>()).Add(kv.Key);
                SkillDiag.Error($"launch obj={st.Id}", e);
            }
        }

        if (done != null)
            foreach (var k in done) states.Remove(k);
    }

    static bool Dead(State st)
    {
        try { return st.Ani?.playerProp != null && st.Ani.playerProp.Dead != 0; }
        catch { return false; }
    }

    public static void Clear(string why)
    {
        foreach (var st in states.Values)
        {
            try { if (st.Root != null) Apply(st, 0f); }
            catch { }
        }

        if (states.Count > 0) SkillDiag.Log("launch-clear-" + why, $"launch clear n={states.Count} reason={why}", 5);
        states.Clear();
    }
}

[HarmonyPatch(typeof(OCAni), nameof(OCAni.SetTrigger))]
static class LaunchTriggerPatch
{
    static bool Prefix(OCAni __instance, string aniname)
    {
        if (aniname == null || !aniname.StartsWith("gfmod:", StringComparison.Ordinal)) return true;
        try
        {
            if (aniname.StartsWith(LaunchMsg.Prefix, StringComparison.Ordinal))
            {
                if (LaunchMsg.TryParse(aniname, out var h, out var t, out var knock)) LaunchFx.Start(__instance, h, t, knock);
                else SkillDiag.Log("launch-bad", $"launch bad-message text={aniname}", 5);
            }
            else if (aniname.StartsWith(StunMsg.Prefix, StringComparison.Ordinal))
            {
                if (StunMsg.TryParse(aniname, out var st)) DizzyFx.Start(__instance, st);
                else SkillDiag.Log("stun-bad", $"stun bad-message text={aniname}", 5);
            }
            else if (aniname.StartsWith(UiConst.Prefix, StringComparison.Ordinal)) ModUi.OnTrigger(__instance.ObjectID, aniname);     // mod 自定义界面（gfmod.ui）
            else if (aniname.StartsWith(CsharpChannel.Prefix, StringComparison.Ordinal)) CsharpChannel.OnTrigger(__instance.ObjectID, aniname);   // 发给 mod 的 C# 插件（gfmod.csharp）
            else if (ModeMsg.TryParse(aniname, out var id, out var on)) ModeState.OnSync(__instance.ObjectID, id, on);
            else if (ResourceMsg.TryParse(aniname, out var rid, out var val, out var max)) ResourceState.OnSync(__instance.ObjectID, rid, val, max);
            else SkillDiag.Log("gfmod-msg-bad", $"skill bad-message text={aniname}", 5);
        }
        catch (Exception e)
        {
            SkillDiag.Error("launch trigger", e);
        }

        return false;      // 不交给 Animator（它没有这个参数）
    }
}

/// <summary>
///     击晕的可见提示（逻辑层 fx.stun(style="dizzy")）：怪头顶一圈转动的黄色小星星，对任意怪通用。
///     头顶高度取模型渲染器包围盒的顶端（每 0.25 秒重算一次，怪被抬起 / 换动作时跟着走），持续到眩晕结束、怪死亡或被销毁；
///     再次击晕延长，收到 0 秒（击退打断了眩晕）立即收起。星星是自己做的五角星网格（Sprites/Default 着色器，面向镜头）。日志 GFDIAG stun fx。
/// </summary>
static class DizzyFx
{
    const int Count = 5;
    const float Radius = 0.38f, Lift = 0.28f, Size = 0.13f;

    sealed class Item
    {
        public int Id;
        public Transform Root;
        public OCAni Ani;
        public GameObject Go;
        public Transform[] Stars;
        public float Until, T0, NextBounds, Head;
    }

    static readonly Dictionary<int, Item> items = new();
    static Mesh starMesh;
    static Material starMat;

    static void EnsureAssets()
    {
        if (starMesh == null)
        {
            // 五角星：中心 + 10 个外 / 内交替的顶点，扇形三角
            var verts = new Il2CppInterop.Runtime.InteropTypes.Arrays.Il2CppStructArray<Vector3>(11);
            verts[0] = Vector3.zero;
            for (var k = 0; k < 10; k++)
            {
                var a = Mathf.PI / 2 + k * Mathf.PI / 5;
                var r = k % 2 == 0 ? 0.5f : 0.22f;
                verts[k + 1] = new Vector3(Mathf.Cos(a) * r, Mathf.Sin(a) * r, 0);
            }

            var tris = new Il2CppInterop.Runtime.InteropTypes.Arrays.Il2CppStructArray<int>(60);
            for (var k = 0; k < 10; k++)
            {
                // 正反两面都画（不依赖着色器的剔除设置）
                tris[k * 6] = 0; tris[k * 6 + 1] = k + 1; tris[k * 6 + 2] = (k + 1) % 10 + 1;
                tris[k * 6 + 3] = 0; tris[k * 6 + 4] = (k + 1) % 10 + 1; tris[k * 6 + 5] = k + 1;
            }

            starMesh = new Mesh();
            starMesh.vertices = verts;
            starMesh.triangles = tris;
            starMesh.RecalculateBounds();
            UnityEngine.Object.DontDestroyOnLoad(starMesh);
        }

        if (starMat == null)
        {
            var sh = Shader.Find("Sprites/Default") ?? Shader.Find("UI/Default");
            if (sh != null)
            {
                starMat = new Material(sh) { color = new Color(1f, 0.86f, 0.25f, 0.95f) };
                UnityEngine.Object.DontDestroyOnLoad(starMat);
            }
        }
    }

    public static void Start(OCAni ani, double time)
    {
        var root = ani.gameTrans;
        if (root == null) return;
        var key = root.GetInstanceID();
        var now = Time.time;
        if (items.TryGetValue(key, out var it))
        {
            if (time <= 0) { Stop(key, it, "knocked"); return; }
            it.Until = Math.Max(it.Until, now + (float)time);
            SkillDiag.Log("stun-fx-extend-" + it.Id, $"stun fx extend obj={it.Id} until=+{it.Until - now:0.00}", 10);
            return;
        }

        if (time <= 0) return;
        try
        {
            EnsureAssets();
            var go = new GameObject("gfmod_dizzy");
            var stars = new Transform[Count];
            for (var k = 0; k < Count; k++)
            {
                var s = new GameObject("star" + k);
                s.transform.SetParent(go.transform, false);
                s.transform.localScale = Vector3.one * Size;
                s.AddComponent<MeshFilter>().sharedMesh = starMesh;
                var mr = s.AddComponent<MeshRenderer>();
                if (starMat != null) mr.sharedMaterial = starMat;
                stars[k] = s.transform;
            }

            it = new Item { Id = ani.ObjectID, Root = root, Ani = ani, Go = go, Stars = stars, Until = now + (float)time, T0 = now };
            it.Head = HeadHeight(it);
            items[key] = it;
            SkillDiag.Log("stun-fx-start-" + it.Id, $"stun fx start obj={it.Id} name={root.name} time={time:0.00} head={it.Head:0.00}", 20);
        }
        catch (Exception e)
        {
            SkillDiag.Error("stun fx start", e);
        }
    }

    /// <summary>模型顶端相对根节点的高度：子节点里所有渲染器包围盒的最高点（没有渲染器时 1.8 米）。</summary>
    static float HeadHeight(Item it)
    {
        try
        {
            var rs = it.Root.GetComponentsInChildren<Renderer>(false);
            var top = float.NegativeInfinity;
            for (var k = 0; k < rs.Length; k++)
            {
                var r = rs[k];
                if (r == null || r.gameObject.name.StartsWith("gfmod_", StringComparison.Ordinal)) continue;
                if (r.gameObject.name.IndexOf("shadow", StringComparison.OrdinalIgnoreCase) >= 0) continue;
                top = Math.Max(top, r.bounds.max.y);
            }

            return float.IsInfinity(top) ? 1.8f : top - it.Root.position.y;
        }
        catch
        {
            return 1.8f;
        }
    }

    static bool Dead(Item it)
    {
        try { return it.Ani?.playerProp != null && it.Ani.playerProp.Dead != 0; }
        catch { return false; }
    }

    static void Stop(int key, Item it, string why)
    {
        try { if (it.Go != null) UnityEngine.Object.Destroy(it.Go); }
        catch { }

        items.Remove(key);
        SkillDiag.Log("stun-fx-stop-" + it.Id + "-" + why, $"stun fx stop obj={it.Id} why={why} after={Time.time - it.T0:0.00}", 20);
    }

    public static void LateTick()
    {
        if (items.Count == 0) return;
        var now = Time.time;
        List<int> keys = null;
        foreach (var kv in items) (keys ??= new List<int>()).Add(kv.Key);
        var cam = Camera.main;
        foreach (var key in keys)
        {
            var it = items[key];
            try
            {
                if (it.Root == null) { Stop(key, it, "destroyed"); continue; }
                if (Dead(it)) { Stop(key, it, "dead"); continue; }
                if (now >= it.Until) { Stop(key, it, "end"); continue; }
                if (now >= it.NextBounds)
                {
                    it.Head = HeadHeight(it);
                    it.NextBounds = now + 0.25f;
                }

                var center = it.Root.position + Vector3.up * (it.Head + Lift);
                it.Go.transform.position = center;
                for (var k = 0; k < it.Stars.Length; k++)
                {
                    var (x, y, z) = DizzyRing.Star(k, it.Stars.Length, now - it.T0, Radius);
                    var s = it.Stars[k];
                    s.position = center + new Vector3((float)x, (float)y, (float)z);
                    if (cam != null) s.rotation = cam.transform.rotation;      // 面向镜头
                }
            }
            catch (Exception e)
            {
                Stop(key, it, "error");
                SkillDiag.Error($"stun fx obj={it.Id}", e);
            }
        }
    }

    public static void Clear(string why)
    {
        foreach (var it in items.Values)
        {
            try { if (it.Go != null) UnityEngine.Object.Destroy(it.Go); }
            catch { }
        }

        if (items.Count > 0) SkillDiag.Log("stun-fx-clear-" + why, $"stun fx clear n={items.Count} reason={why}", 5);
        items.Clear();
    }
}
