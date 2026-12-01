// 怪物技能（@skill(host="monster")）在客户端的表现，接在 SkillRun 上（见 ModSkills.cs / ModFire.cs；纯规则在 MonsterSkill.cs）：
//   * 施放：逻辑层的怪物 AI 放、服务器校验；客户端收到 GS2C_SKILL_START -> FS2CSkillStart -> IgnoreS2CSkill -> InitSkill(isctrl=false) -> DoAction，
//     m_SkillAction[sid] 指到解释器，skill.IsCtrl = false、AttID = 怪物。节点全走 EnableShow（服务器节点数据：起点 / 终点 / 速度）：
//     Timer(wait, times)、DirectPos(形状参数)、RayCast（按声明速度飞的弹）、Projectile（ThrowByPower：不模拟物理，位置跟服务器）、MonsterDash（位移来自移动包）；
//   * 表现步骤在每个客户端执行：monster_anim（施放怪物的 Animator：Trigger 走 CActionBase.Animator_SetTrigger(TARGET_TYPE.Attack)，state 交叉淡入），
//     telegraph（地面预警圈：圆 / 扇形 / 矩形，中心在节点的服务器起点或怪物脚下，朝节点终点或怪物朝向；到时、技能结束 / 打断、怪物死亡时收掉），
//     effect / sound 的 at="self" / "node" / "muzzle" 用怪物的位置 / 节点位置 / 怪物模型的 muzzle 子节点（没有时是根节点），
//     camera_shake（for="near"）：本机英雄离施放的怪物 range 米内才震（CustomCameraShake 目标类型 3 = 本机英雄）；
//   * repeat_from：节点链走完时按技能缓存的连发次数（CacheData.BallisticType）从那个节点再建，节点号与逻辑层同号（MonsterChainEnd）。
// 日志关键字 GFDIAG skill monster / telegraph / skill node init … host=monster / skill monster repeat / chain-end / camera_shake。
using System;
using System.Collections.Generic;
using Il2CppInterop.Runtime.InteropTypes.Arrays;
using SkillBolt;
using UnityEngine;

namespace GFMod.Loader;

sealed partial class SkillRun
{
    readonly Dictionary<int, CCartoonBase> nodeCartoons = new();     // 链键 -> 节点（读服务器节点数据）
    int monsterPasses = 1;                                            // repeat_from：这是节点链的第几遍（逻辑层 _skill.chain_end 的 repeat_done）
    readonly Dictionary<SkillStep, float> telegraphWait = new();      // telegraph at="node"：开始等服务器节点数据的时刻

    /// <summary>用武器技能那套节点收尾 / 弹体表现（ModFire.cs）的施放：武器技能与怪物技能。</summary>
    bool FireLike => Row.IsWeapon || Row.IsMonster;

    static bool NodeKey(string where, out int key)
    {
        key = -1;
        return where != null && where.StartsWith("node", StringComparison.Ordinal) && int.TryParse(where.Substring(4), out key);
    }

    /// <summary>节点的服务器节点数据（m_NetReceive[0]）里的起点 / 终点；没有（节点还没收到数据、这个节点不带位置）返回 null。</summary>
    static Vector3? ServerPoint(CCartoonBase c, bool end)
    {
        try
        {
            var rec = c?.m_NetReceive;
            if (rec == null || rec.Count == 0) return null;
            var cd = rec[0];
            if (cd == null) return null;
            var v = end ? cd.skillend : cd.skillstart;
            if (v == null || !v.has_value) return null;
            return v.value;
        }
        catch
        {
            return null;
        }
    }

    Vector3? NodeServer(int key, bool end) => nodeCartoons.TryGetValue(key, out var c) ? ServerPoint(c, end) : null;

    /// <summary>at="node"：节点的服务器起点；没有时用节点的终点记录（NodeEnds），再没有是施放者的位置。</summary>
    Vector3 NodePos(string where)
    {
        if (NodeKey(where, out var key))
        {
            if (NodeServer(key, false) is Vector3 p) return p;
            if (NodeEnds.TryGetValue(key, out var e)) return e;
        }

        return CArgBase.CrtArgSelfPos(Skill);
    }

    /// <summary>
    ///     怪物技能节点结束时的终点（at="end" 与下一个节点用）：MonsterDash 是怪物此刻的位置；其它取节点的 GetFinal（射线 / 抛射弹的落点、范围检测中心），
    ///     节点没有自己的终点（Timer / MonsterDash 用基类实现，同一个桩，给零向量）时取服务器节点数据的终点、起点，再没有用已记的终点或怪物位置。
    /// </summary>
    Vector3 MonsterNodeEnd(int key, SkillNodeRow n, CCartoonBase c, Vector3 self)
    {
        if (n.Kind == "MonsterDash") return self;
        var fin = SafeFinal(c, Vector3.zero);
        if (fin.sqrMagnitude > 1e-4f) return fin;
        if (ServerPoint(c, true) is Vector3 e) return e;
        if (ServerPoint(c, false) is Vector3 s) return s;
        return NodeEnds.TryGetValue(key, out var old) ? old : self;
    }

    Vector3 MonsterMuzzlePos()
    {
        var m = Muzzle();
        return m != null ? m.position : CArgBase.CrtArgSelfPos(Skill);
    }

    void EnableMonsterDash(int i, SkillNodeRow n, MonsterDashCartoon md)
    {
        md.EnableShow(Skill);       // 没有参数：位移由服务器的移动包驱动
        SkillDiag.Log($"skill-init-{Row.Sid}-{i}", $"skill node InitSuccess sid={Row.Sid} node={i} kind=MonsterDash ctrl={Ctrl} start={(NodeServer(i, false)?.ToString() ?? "-")} end={(NodeServer(i, true)?.ToString() ?? "-")}", 10);
        Steps(n.Show, "start", $"node{i}");
    }

    /// <summary>技能缓存里 AI 给的连发次数（SkillCacheData.BallisticType：服务器随施放包下发，ShowRecv -> TransToRecvFunc(12)）；读不到为 1。</summary>
    int Ballistic()
    {
        try { return Skill?.CacheData?.BallisticType ?? 1; }
        catch { return 1; }
    }

    /// <summary>
    ///     怪物技能的节点链走完（最后一个节点结束，或 after_hit 没命中而停）：repeat_from 时按连发次数从那个节点再建一遍（与逻辑层 _skill.chain_end 同一规则），
    ///     这一遍的命中数从零算。再建的节点与逻辑层同序、同号（MonsterSkillMath.ChainNodeIds），节点数据按号对上。都走完了什么也不做（后摇是逻辑层的）。
    /// </summary>
    void MonsterChainEnd(int chain)
    {
        var times = MonsterSkillMath.RepeatTimes(Ballistic());
        if (MonsterSkillMath.NextPass(Row.RepeatIndex, monsterPasses, times) is not int from)
        {
            SkillDiag.Log($"skill-mchain-end-{Row.Sid}", $"skill monster chain-end sid={Row.Sid} passes={monsterPasses}/{times} repeat_from={Row.RepeatFrom ?? "-"}", 10);
            return;
        }

        monsterPasses++;
        Clock = Time.time;              // 每走一遍重新计时（max_time 是一遍的时长）
        for (var k = from; k < Row.Nodes.Count; k++) hits.Remove(SkillMath.ChainKey(chain, k));
        SkillDiag.Log($"skill-mrepeat-{Row.Sid}-{monsterPasses}", $"skill monster repeat sid={Row.Sid} from={from}({Row.RepeatFrom}) pass={monsterPasses}/{times}", 10);
        SpawnNode(from, chain);
    }

    /// <summary>
    ///     camera_shake（怪物技能，for="near"）：本机英雄离施放的怪物 range 米内才震。走 CActionBase.CustomCameraShake 的目标类型 3（GetSkillTar 3 = 本机英雄
    ///     HeroCtrlMgr.HeroObj 的 transform，IDA 核对），所以仍受游戏自己的"忽略震屏"开关（SwtichControlMgr.GetModeIgnore）管。
    /// </summary>
    void MonsterShake(SkillStep st, string where)
    {
        var range = MonsterSkillMath.ShakeRange(st);
        var ht = CharacterMotionManager.HeroTran;
        var caster = Skill.AttTran != null ? Skill.AttTran.position : CArgBase.CrtArgSelfPos(Skill);
        (double, double, double)? hero = ht != null ? (ht.position.x, ht.position.y, ht.position.z) : null;
        var near = MonsterSkillMath.ShakeNear(hero, (caster.x, caster.y, caster.z), range);
        var dist = ht != null ? (ht.position - caster).magnitude : -1f;
        if (!near)
        {
            SkillDiag.Log($"skill-mshake-far-{Row.Sid}", $"skill monster camera_shake sid={Row.Sid} at={where} skip dist={dist:0.0} range={range:0.0}{(ht == null ? " (no local hero)" : "")}", 5);
            return;
        }

        var amp = st.Vec is { Length: 3 } ? new Vector3((float)st.Vec[0], (float)st.Vec[1], (float)st.Vec[2]) : new Vector3(0, 0, 3);
        CActionBase.CustomCameraShake(Skill, (float)N(st, "speed", 9), (float)N(st, "time", 0.2), amp, (GO_ENUM.TARGET_TYPE)3);
        SkillDiag.Log($"skill-mshake-{Row.Sid}-{where}", $"skill monster camera_shake sid={Row.Sid} at={where} dist={dist:0.0} range={range:0.0}", 10);
    }

    /// <summary>monster_anim：trigger = 设施放怪物 Animator 的 Trigger（原版怪物技能 CAction 的写法）；state = 交叉淡入到第 layer 层的这个状态
    /// （fade 秒；layer 缺省 0，自带 controller 的怪物由 SDK 按资源包 controller 里状态所在的层写上）。</summary>
    void MonsterAnim(SkillStep st, string where)
    {
        st.Str.TryGetValue("trigger", out var trig);
        st.Str.TryGetValue("state", out var state);
        if (!string.IsNullOrEmpty(trig))
        {
            CActionBase.Animator_SetTrigger(Skill, trig, GO_ENUM.TARGET_TYPE.Attack, false, false);
            SkillDiag.Log($"skill-manim-{Row.Sid}-{trig}", $"skill monster_anim sid={Row.Sid} att={Skill.AttID} at={where} trigger={trig}", 10);
            return;
        }

        if (string.IsNullOrEmpty(state)) return;
        var a = MonsterView.Animator(Skill);
        if (a == null || !a.isActiveAndEnabled)
        {
            SkillDiag.Log($"skill-manim-none-{Row.Sid}", $"skill monster_anim sid={Row.Sid} att={Skill.AttID} state={state}: no active Animator on the caster", 5);
            return;
        }

        // 游戏保留的 Animator 方法里没有 CrossFadeInFixedTime（见 HandAnim）：按这一层当前状态的长度把秒换算成比例
        var fade = (float)N(st, "fade", 0.1);
        var layer = (int)N(st, "layer", 0);
        if (layer >= a.layerCount)
        {
            SkillDiag.Log($"skill-manim-layer-{Row.Sid}", $"skill monster_anim sid={Row.Sid} att={Skill.AttID} state={state} layer={layer}: the caster's controller has {a.layerCount} layers", 5);
            return;
        }

        var info = a.GetCurrentAnimatorStateInfo(layer);
        var len = info.length;
        var normalized = fade <= 0 ? 0f : len > 0.01f ? Math.Min(fade / len, 1f) : 0f;
        if (normalized <= 0f || info.IsName(state)) a.Play(state, layer, 0f);
        else a.CrossFade(state, normalized, layer, 0f);
        SkillDiag.Log($"skill-manim-{Row.Sid}-{state}", $"skill monster_anim sid={Row.Sid} att={Skill.AttID} at={where} state={state} layer={layer} fade={fade:0.###}s (normalized {normalized:0.###})", 10);
    }

    /// <summary>telegraph：地面预警圈（每个客户端都画）。</summary>
    void Telegraph(SkillStep st, string where)
    {
        var inNode = NodeKey(where, out var key);
        var at = st.Str.TryGetValue("at", out var a) ? a : inNode ? "node" : "self";
        double waited = 0;
        if (at == "node" && inNode)
        {
            // Timer / MonsterDash 不等节点数据就 InitSuccess：服务器的 Start / End 还没到时隔 0.05 秒再看，最多等 0.5 秒
            var now = Time.time;
            if (!telegraphWait.TryGetValue(st, out var since)) telegraphWait[st] = since = now;
            waited = now - since;
            switch (MonsterSkillMath.TelegraphWait(NodeServer(key, false) != null, waited))
            {
                case "wait":
                    later.Add((now + (float)MonsterSkillMath.TelegraphRetry, st, where));
                    return;
                case "fallback":
                    SkillDiag.Log($"skill-telegraph-nodata-{Row.Sid}-{where}", $"skill telegraph sid={Row.Sid} at={where}: no server node data after {waited:0.00}s, drawing at the fallback point", 10);
                    break;
            }

            telegraphWait.Remove(st);
        }

        var self = CArgBase.CrtArgSelfPos(Skill);
        var center = at == "node" ? NodePos(where) : self;
        var toward = inNode ? NodeServer(key, true) : null;
        var fwd = Skill.AttTran != null ? Skill.AttTran.forward : Vector3.forward;
        var facing = MonsterSkillMath.Facing(center.x, center.z, toward is Vector3 t ? (t.x, t.z) : null, fwd.x, fwd.z);
        double? nodeWait = null;
        if (inNode)
        {
            var (_, index) = SkillMath.SplitKey(key);
            if (index < Row.Nodes.Count && Row.Nodes[index].Kind == "Timer") nodeWait = V(Row.Nodes[index], "time", 0.1);
        }

        var time = MonsterSkillMath.TelegraphTime(st.Num.TryGetValue("time", out var tt) ? tt : null, nodeWait, 1.0, st.Delay + waited);   // time=null：画到节点结束（扣掉 delay 与等节点数据的时间）
        var shape = st.Str.TryGetValue("shape", out var sh) ? sh : "circle";
        var col = SkillMath.ParseColor(st.Str.TryGetValue("color", out var cs) ? cs : null) ?? (1f, 0.32f, 0.18f);
        Telegraphs.Show(this, Skill.AttID, center, facing, shape, N(st, "radius", 3), N(st, "angle", 90), N(st, "length", 6), N(st, "width", 2), (float)time,
                        new Color(col.R, col.G, col.B, 1f));
        SkillDiag.Log($"skill-telegraph-{Row.Sid}-{where}", $"skill telegraph sid={Row.Sid} att={Skill.AttID} at={where}/{at} shape={shape} center={center} toward={(toward?.ToString() ?? "-")} facing={facing * 180 / Math.PI:0} time={time:0.00} waited={waited:0.00}", 10);
    }
}

/// <summary>施放者（怪物）的 Animator 与死活。</summary>
static class MonsterView
{
    public static Animator Animator(CSkillBase skill)
    {
        try
        {
            var a = NewPlayerManager.GetPlayer(skill.AttID)?.AniCom?.Ani?.m_AniCtr;      // 怪物模型的 AnimCtrl（OCAni.SetTrigger 走的同一个）
            if (a != null) return a;
        }
        catch { }

        var t = skill.AttTran;
        if (t == null) return null;
        var all = t.GetComponentsInChildren<Animator>(true);
        for (var k = 0; k < all.Length; k++)
            if (all[k] != null && all[k].isActiveAndEnabled) return all[k];
        return all.Length > 0 ? all[0] : null;
    }

    /// <summary>施放者死了或已不在（回收、换场景）。</summary>
    public static bool Gone(int id)
    {
        try
        {
            var obj = NewPlayerManager.GetPlayer(id);
            if (obj == null || obj.gameTrans == null) return true;
            return obj.playerProp != null && obj.playerProp.Dead != 0;
        }
        catch
        {
            return false;
        }
    }
}

/// <summary>
///     地面预警圈：一块半透明的平面网格（TelegraphGeom）加一圈轮廓线，贴地（从上往下打落地掩码），持续到时间到、技能结束 / 打断、施放者死亡或离开战斗。
///     所有客户端都画（纯表现，不影响命中）。
/// </summary>
static class Telegraphs
{
    sealed class Item
    {
        public SkillRun Run;
        public int Caster;
        public GameObject Go;
        public Mesh Mesh;
        public float End;
    }

    const int GroundMask = Spec.Client.SceneMask;      // 游戏的落地掩码（层 0 / 24 / 30 / 31），同 AimIndicator
    const float Lift = 0.06f;
    static readonly List<Item> live = new();
    static readonly Dictionary<int, Material> mats = new();

    static Material Mat(Color c)
    {
        var key = ((int)(c.r * 255) << 16) | ((int)(c.g * 255) << 8) | (int)(c.b * 255) | ((int)(c.a * 15) << 24);
        if (mats.TryGetValue(key, out var m) && m != null) return m;
        var sh = Shader.Find("Sprites/Default") ?? Shader.Find("UI/Default");
        if (sh == null) return null;
        m = new Material(sh) { color = c };
        UnityEngine.Object.DontDestroyOnLoad(m);
        mats[key] = m;
        return m;
    }

    static Vector3 Ground(Vector3 p)
    {
        try
        {
            if (Physics.Raycast(p + Vector3.up * 2f, Vector3.down, out var hit, 8f, GroundMask)) return hit.point;
        }
        catch { }

        return p;
    }

    public static void Show(SkillRun run, int caster, Vector3 center, double facing, string shape, double radius, double angle, double length, double width, float seconds, Color color)
    {
        try
        {
            var g = TelegraphGeom.Build(shape, radius, angle, length, width, facing, 40);
            var go = new GameObject("gfmod_telegraph");
            go.transform.position = Ground(center) + Vector3.up * Lift;
            var mesh = new Mesh();
            var verts = new Il2CppStructArray<Vector3>(g.Verts.Count);
            for (var k = 0; k < g.Verts.Count; k++) verts[k] = new Vector3((float)g.Verts[k].X, 0f, (float)g.Verts[k].Z);
            var tris = new Il2CppStructArray<int>(g.Tris.Count);
            for (var k = 0; k < g.Tris.Count; k++) tris[k] = g.Tris[k];
            mesh.vertices = verts;
            mesh.triangles = tris;
            mesh.RecalculateBounds();
            go.AddComponent<MeshFilter>().mesh = mesh;
            var mr = go.AddComponent<MeshRenderer>();
            var fill = Mat(new Color(color.r, color.g, color.b, 0.33f));
            if (fill != null) mr.sharedMaterial = fill;

            var edgeGo = new GameObject("edge");
            edgeGo.transform.SetParent(go.transform, false);
            var edge = edgeGo.AddComponent<LineRenderer>();
            edge.useWorldSpace = false;
            edge.widthMultiplier = 0.08f;
            var line = Mat(new Color(color.r, color.g, color.b, 0.95f));
            if (line != null) edge.material = line;
            edge.startColor = edge.endColor = new Color(color.r, color.g, color.b, 0.95f);
            edge.positionCount = g.Outline.Count;
            for (var k = 0; k < g.Outline.Count; k++) edge.SetPosition(k, new Vector3((float)g.Outline[k].X, 0.01f, (float)g.Outline[k].Z));

            live.Add(new Item { Run = run, Caster = caster, Go = go, Mesh = mesh, End = Time.time + Math.Max(0.05f, seconds) });
        }
        catch (Exception e)
        {
            SkillDiag.Error("telegraph", e);
        }
    }

    static void Remove(int k, string why)
    {
        var it = live[k];
        live.RemoveAt(k);
        try
        {
            if (it.Go != null) UnityEngine.Object.Destroy(it.Go);
            if (it.Mesh != null) UnityEngine.Object.Destroy(it.Mesh);
        }
        catch { }

        SkillDiag.Log($"skill-telegraph-end-{it.Run?.Row.Sid}-{why}", $"skill telegraph end sid={it.Run?.Row.Sid} att={it.Caster} why={why}", 10);
    }

    public static void EndFor(SkillRun run, string why)
    {
        for (var k = live.Count - 1; k >= 0; k--)
            if (live[k].Run == run) Remove(k, why);
    }

    public static void Clear(string why)
    {
        for (var k = live.Count - 1; k >= 0; k--) Remove(k, why);
    }

    public static void Tick()
    {
        if (live.Count == 0) return;
        var now = Time.time;
        for (var k = live.Count - 1; k >= 0; k--)
        {
            var it = live[k];
            if (now >= it.End) Remove(k, "time");
            else if (it.Run == null || it.Run.Finished) Remove(k, "skill-finished");
            else if (it.Go == null) Remove(k, "destroyed");
            else if (MonsterView.Gone(it.Caster)) Remove(k, "caster-dead");
        }
    }
}
