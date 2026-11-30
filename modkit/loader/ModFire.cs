// 武器技能（@skill(kind="shoot" | "charge" | "continuous")）在客户端的一半，接在 SkillRun 上（见 ModSkills.cs）：
//   输入 / 射速 / 弹药 / 换弹 / 开镜都是原版：武器行 ItemSkillInfo[槽].HitSkillType 选原版射击方式类（ASAutoShoot 等），它每发调 SkillManager.InitSkill(技能号)，
//   CSkillLoad.m_SkillAction[技能号] 指到解释器（ModSkills.OnAction），这里只做"一次射击"的节点与表现：
//   * RayCast（武器模式）：照原版 Cartoon900201 —— 起点 = 镜头中心、显示起点 = 枪口、终点 = GetAimTargetPosition（游戏自己的扩散），速度 < 500 是有飞行时间的直线弹；
//   * Projectile：ThrowByPowerCartoon（原版承载预制体带刚体 / GrenadeTrigger，本机模拟飞行与反弹，命中与落点报给逻辑层）；反弹次数由这里数（刚体速度突变），用完就引爆；
//   * Charge：ChargeCartoon（原版蓄力类 OnUp 通知它结束），结束时按蓄力等级定下比例；Beam：CastingRayCartoon（原版持续类松开结束）；
//   * 弹体表现：Res/ 原版预制体、gfmod:orb 程序光球、mod:<包>#<资源> mod 资源包；表现步骤 weapon_anim、at="muzzle"、for=all（队友客户端也执行）。
// 日志关键字 GFDIAG fire。
using System;
using System.Collections.Generic;
using System.IO;
using SkillBolt;
using UnityEngine;

namespace GFMod.Loader;

sealed partial class SkillRun
{
    int chargeLevel = -1;                      // Charge 节点结束时的蓄力等级（-1 = 这次施放没有 Charge 节点）
    readonly List<LiveProjectile> projectiles = new();
    readonly List<LiveBeam> beams = new();
    readonly Dictionary<int, List<GameObject>> made = new();       // 链键 -> 我们建的表现对象（节点结束时收掉）
    readonly Dictionary<int, List<Renderer>> hidden = new();       // 链键 -> 关掉的承载预制体渲染器（节点结束时还原：预制体会回到游戏的对象池）
    readonly Dictionary<int, List<Transform>> pooled = new();      // 链键 -> 挂到承载预制体上的原版预制体实例（节点结束时摘下、还给对象池）
    bool attrWarned;

    sealed class LiveProjectile
    {
        public int Key, Bounces, Seen;
        public ThrowByPowerCartoon C;
        public Vector3 LastV;
        public bool HasLast, Detonated;
    }

    sealed class LiveBeam
    {
        public int Key;
        public CastingRayCartoon C;
        public LineRenderer Line;
    }

    /// <summary>W("属性") 的取值：AttDis 走 CArgBase.GetWeaponAttDis（原版 Cartoon900201），其余 GetSkillItemAttr&lt;float&gt;(INFO_PROP_LIST)；与逻辑层 skill.m_Cache 同源。</summary>
    double? WeaponAttr(string attr)
    {
        if (!Row.IsWeapon) return null;
        try
        {
            if (attr == "AttDis") return CArgBase.GetWeaponAttDis(Skill);
            if (SkillMath.WAttrs.TryGetValue(attr, out var id)) return CArgBase.GetSkillItemAttr<float>(Skill, (STR_ENUM.INFO_PROP_LIST)id);
        }
        catch (Exception e)
        {
            if (!attrWarned) SkillDiag.Log($"fire-attr-{Row.Sid}", $"fire attr-error sid={Row.Sid} attr={attr}: {e.Message} (using W default)", 5);
            attrWarned = true;
        }

        return null;
    }

    static Vector3 SafeFinal(CCartoonBase c, Vector3 fallback)
    {
        try { return c != null ? c.GetFinal() : fallback; }
        catch { return fallback; }
    }

    Vector3 SafeStart(CCartoonBase c)
    {
        try { return c.GetStart(); }
        catch { return CArgBase.CrtArgSelfPos(Skill); }
    }

    CCartoonBase NewFireNode(int i, int chain, int key, SkillNodeRow n)
    {
        switch (n.Kind)
        {
            case "Projectile":
            {
                var p = new ThrowByPowerCartoon();
                p.m_InitSuccessAct = (Il2CppSystem.Action<int>)(Action<int>)(_ => Guard("InitSuccess", key, () => EnableProjectile(key, n, p)));
                p.m_TriggerAct = (Il2CppSystem.Action)(Action)(() => SkillDiag.Log($"fire-trigger-{Row.Sid}-{i}", $"fire projectile trigger sid={Row.Sid} node={i} chain={chain} (fuse / detonate)", 20));
                p.m_HitStaticAct = (Il2CppSystem.Action)(Action)(() => SkillDiag.Log($"fire-static-{Row.Sid}-{i}", $"fire projectile hit-static sid={Row.Sid} node={i} chain={chain}", 20));
                return p;
            }
            case "Charge":
            {
                var c = new ChargeCartoon();
                c.m_InitSuccessAct = (Il2CppSystem.Action<int>)(Action<int>)(_ => Guard("InitSuccess", key, () => EnableCharge(key, n, c)));
                c.m_TriggerAct = (Il2CppSystem.Action)(Action)(() => SkillDiag.Log($"fire-charge-trigger-{Row.Sid}", $"fire charge trigger sid={Row.Sid}", 10));
                return c;
            }
            case "Beam":
            {
                var b = new CastingRayCartoon();
                b.m_InitSuccessAct = (Il2CppSystem.Action<int>)(Action<int>)(_ => Guard("InitSuccess", key, () => EnableBeam(key, n, b)));
                return b;
            }
        }

        return null;
    }

    void Keep(int key, GameObject go)
    {
        if (go == null) return;
        if (!made.TryGetValue(key, out var list)) made[key] = list = new List<GameObject>();
        list.Add(go);
    }

    /// <summary>节点的 visual / trail 参数 -> 交给节点的 Object（原版预制体实例 / 程序光球 / mod 资源包实例）；'' 返回 null。</summary>
    UnityEngine.Object Visual(SkillNodeRow n, string param, int key, out string what)
    {
        what = "-";
        if (!n.Str.TryGetValue(param, out var v) || string.IsNullOrEmpty(v)) return null;
        try
        {
            if (v.StartsWith("Res/", StringComparison.Ordinal))
            {
                var t = GameCoder.Engine.DYResourceManager.CreateObjectAsyncForSkill(Skill.SkillID, v);
                what = t != null ? "game" : "game-null";
                return t;
            }

            GameObject go = null;
            if (v == "gfmod:orb")
            {
                var col = SkillMath.ParseColor(n.Str.TryGetValue("color", out var cs) ? cs : null) ?? (1f, 0.8f, 0.4f);
                go = FireVisuals.Orb(new Color(col.R, col.G, col.B, 1f), V(n, "size", 0.12), V(n, "trail_time", 0.15));
                what = "orb";
            }
            else if (SkillMath.ModRef(v) is { } mr)
            {
                go = FireVisuals.FromBundle(Row.ModDir, mr.Bundle, mr.Asset);
                what = go != null ? "bundle" : "bundle-null";
            }

            if (go == null) return null;
            go.transform.position = CArgBase.CrtArgSelfPos(Skill);
            Keep(key, go);
            return go.transform;
        }
        catch (Exception e)
        {
            SkillDiag.Error($"sid={Row.Sid} visual {v}", e);
            what = "error";
            return null;
        }
    }

    void EnableWeaponRay(int i, SkillNodeRow n, RayCastCartoon r, int pierce, float dist, float radius)
    {
        var speed = V(n, "speed", SkillMath.RayHitscan);
        var ext = speed >= SkillMath.RayHitscan - 1e-3 ? GO_ENUM.EXT_CHECK.CRT_EXTCHECK_ONE_DISTANCE : GO_ENUM.EXT_CHECK.CRT_EXTCHECK_NONE;
        var effect = Visual(n, "visual", i, out var vw);
        var trail = Visual(n, "trail", i, out var tw);
        if (Ctrl)
        {
            MarkCharge(r);
            var start = CArgBase.GetCameraCenterPosition(Skill, r);
            var muzzle = CArgBase.GetMuzzlePosition(Skill, r);
            var end = CArgBase.GetAimTargetPosition(Skill, r, false);           // 游戏自己的扩散（每发不同）
            var dir = (end - start).sqrMagnitude > 1e-6f ? (end - start).normalized : AimFlat();
            NodeEnds[i] = Physics.Raycast(start, dir, out var hit, dist, RayMask) ? hit.point : start + dir * dist;
            Steps(n.Show, "start", $"node{i}");
            r.EnableCtrl(Skill, start, muzzle, end, Math.Max(1, pierce), dist, speed, Target(n), effect, 0f, trail, 0f, radius, 0f, 0, ext);
            var (chain, index) = SkillMath.SplitKey(i);
            SkillDiag.Log($"fire-ray-{Row.Sid}-{index}", $"fire ray sid={Row.Sid} node={index} chain={chain} dist={dist:0.0} pierce={pierce} speed={speed:0.0} visual={vw} trail={tw} end={NodeEnds[i]}", 30);
        }
        else
        {
            Steps(n.Show, "start", $"node{i}");
            r.EnableShow(Skill, pierce, dist, speed, Target(n), effect, 0f, trail, 0f, radius, 0f, 0, ext);
        }
    }

    void EnableProjectile(int i, SkillNodeRow n, ThrowByPowerCartoon p)
    {
        var (chain, index) = SkillMath.SplitKey(i);
        var speed = V(n, "speed", 30);
        var gravity = V(n, "gravity", 9.8);
        var radius = V(n, "radius", 0.2);
        var bounces = (int)Math.Round(V(n, "bounces", 0));
        var bounce = V(n, "bounce", 0.6);
        var fuse = V(n, "fuse", 3);
        var hitOver = !n.Flag.TryGetValue("hit_over", out var ho) || ho;
        var pierce = (int)Math.Round(V(n, "pierce", 0));
        var inner = V(n, "inner_radius", 0);
        var carrierPath = n.Str.TryGetValue("carrier", out var cp) && cp.StartsWith("Res/", StringComparison.Ordinal) ? cp : FireVisuals.DefaultCarrier;
        Transform carrier = null;
        try { carrier = GameCoder.Engine.DYResourceManager.CreateObjectAsyncForSkill(Skill.SkillID, carrierPath); }
        catch (Exception e) { SkillDiag.Error($"sid={Row.Sid} carrier {carrierPath}", e); }
        var rb = carrier != null ? carrier.GetComponent<Rigidbody>() : null;
        var useGravity = rb == null || rb.useGravity;
        var sceneG = -Physics.gravity.y;
        var up = new Vector3(0, (float)SkillMath.UpForce(sceneG, useGravity, gravity), 0);
        var look = Visual(n, "visual", i, out var vw);
        if (look != null && carrier != null)
        {
            var lt = look.TryCast<Transform>();
            if (lt != null)
            {
                lt.SetParent(carrier, false);
                lt.localPosition = Vector3.zero;
                if (vw == "game")
                {
                    if (!pooled.TryGetValue(i, out var pl)) pooled[i] = pl = new List<Transform>();
                    pl.Add(lt);
                }
            }

            hidden[i] = FireVisuals.HideRenderers(carrier, lt);
        }

        var trail = Visual(n, "trail", i, out var tw);
        var delay = (int)Math.Round(fuse * 100);
        var bv = new Vector2(bounce, bounce);       // 其余参数照原版"萤火"（Cartoon951200）：liveTime 0、拖尾留 1 秒、最大半径 3
        SkillDiag.Log($"fire-carrier-{Row.Sid}-{index}-{Ctrl}",
                      $"fire projectile carrier sid={Row.Sid} node={index} chain={chain} ctrl={Ctrl} path={carrierPath} object={(carrier != null ? carrier.name : "null")} rigidbody={(rb != null ? "yes" : "NO (node ends at once)")} useGravity={useGravity} sceneG={sceneG:0.00} want={gravity:0.00} upForce={up.y:0.00} visual={vw} trail={tw}", 20);
        if (Ctrl)
        {
            MarkCharge(p);
            var start = CArgBase.GetMuzzlePosition(Skill, p);
            var aim = CArgBase.GetAimTargetPosition(Skill, p, false);
            var dir = (aim - start).sqrMagnitude > 1e-6f ? (aim - start).normalized : CArgBase.CalCameraDir(Skill, false).normalized;
            NodeEnds[i] = start;
            Steps(n.Show, "start", $"node{i}");
            p.EnableCtrl(Skill, start, dir, speed, radius, up, bv, delay, hitOver, bounces == 0, carrier, 0f, trail, 1f, inner, pierce, false, Vector2.zero,
                         Target(n), GO_ENUM.HIT_OVER_TYPE.HIT_OVER_NORMAL, 0f, Math.Max(3f, radius), false, 0, false, 0f, 0f, false, 0f, 0.7f);
            if (bounces != 0) projectiles.Add(new LiveProjectile { Key = i, C = p, Bounces = bounces });
            SkillDiag.Log($"fire-proj-{Row.Sid}-{index}", $"fire projectile sid={Row.Sid} node={index} chain={chain} speed={speed:0.0} gravity={gravity:0.0} bounces={bounces} bounce={bounce:0.00} fuse={fuse:0.00} hit_over={hitOver} start={start} dir={dir}", 30);
        }
        else
        {
            Steps(n.Show, "start", $"node{i}");
            p.EnableShow(Skill, radius, up, bv, delay, hitOver, bounces == 0, carrier, 0f, trail, 1f, inner, pierce, false, Vector2.zero,
                         Target(n), GO_ENUM.HIT_OVER_TYPE.HIT_OVER_NORMAL, 0f, Math.Max(3f, radius), 0, 0f, 0f);
        }
    }

    void EnableCharge(int i, SkillNodeRow n, ChargeCartoon c)
    {
        var interval = (int)Math.Round(V(n, "interval", 0.1) * 100);
        var max = (int)Math.Round(V(n, "max_level", 10));
        var per = (int)Math.Round(V(n, "per_bullet_cost", 0));
        var autoEnd = Flag(n, "auto_end");
        var advance = !n.Flag.TryGetValue("advance_end", out var a) || a;
        Steps(n.Show, "start", $"node{i}");
        if (Ctrl)
            c.EnableCtrl(Skill, interval, max, per, autoEnd, advance, null, false, 0f, true, null, 0f, 0f, 1f, 0, 0, 0, false, false, 0, false, false, 0, false);
        else
            c.EnableShow(Skill, interval, max, per, autoEnd, advance, null, false, 0f, true, false);
        SkillDiag.Log($"fire-charge-{Row.Sid}-{Ctrl}", $"fire charge start sid={Row.Sid} ctrl={Ctrl} interval={interval} max_level={max} per_bullet_cost={per} auto_end={autoEnd} advance_end={advance}", 20);
    }

    void EnableBeam(int i, SkillNodeRow n, CastingRayCartoon b)
    {
        var dist = V(n, "distance", 30);
        var pierce = (int)Math.Round(V(n, "pierce", 1));
        var radius = V(n, "radius", 0);
        var cost = !n.Flag.TryGetValue("cost_bullet", out var cb) || cb;
        n.Str.TryGetValue("visual", out var vis);
        UnityEngine.Object effect = null;
        if (vis != null && vis.StartsWith("Res/", StringComparison.Ordinal)) effect = Visual(n, "visual", i, out _);
        Steps(n.Show, "start", $"node{i}");
        if (Ctrl)
        {
            var start = CArgBase.GetCameraCenterPosition(Skill, b);
            var end = CArgBase.GetAimTargetPosition(Skill, b, false);
            b.EnableCtrl(Skill, start, end, pierce, dist, Target(n), effect, false, true, false, radius > 0, radius > 0 ? radius : 1f, false, 0, 0, cost);
        }
        else
            b.EnableShow(Skill, pierce, dist, Target(n), effect, false, true, false, 0, 0, cost);

        if (vis == "gfmod:beam")
        {
            var col = SkillMath.ParseColor(n.Str.TryGetValue("color", out var cs) ? cs : null) ?? (0.5f, 0.9f, 1f);
            var line = FireVisuals.BeamLine(new Color(col.R, col.G, col.B, 0.9f), V(n, "size", 0.06));
            if (line != null)
            {
                Keep(i, line.gameObject);
                beams.Add(new LiveBeam { Key = i, C = b, Line = line });
            }
        }

        SkillDiag.Log($"fire-beam-{Row.Sid}-{Ctrl}", $"fire beam start sid={Row.Sid} ctrl={Ctrl} dist={dist:0.0} pierce={pierce} cost_bullet={cost} visual={vis}", 20);
    }

    /// <summary>每帧：反弹计数（刚体速度突变）、用完就引爆（把引信时间改成现在，原版 HitTargetCtrl 下一帧 Trigger + Over）；gfmod:beam 跟着节点的终点画。</summary>
    void FireTick(float now)
    {
        for (var k = projectiles.Count - 1; k >= 0; k--)
        {
            var lp = projectiles[k];
            try
            {
                var rb = lp.C.m_rigidbody;
                if (rb == null || lp.Detonated) continue;
                var v = rb.velocity;
                if (lp.HasLast && SkillMath.IsBounce(lp.LastV.x, lp.LastV.y, lp.LastV.z, v.x, v.y, v.z))
                {
                    lp.Seen++;
                    var (chain, index) = SkillMath.SplitKey(lp.Key);
                    SkillDiag.Log($"fire-bounce-{Row.Sid}-{lp.Seen}", $"fire projectile bounce sid={Row.Sid} node={index} chain={chain} n={lp.Seen}/{(lp.Bounces < 0 ? "inf" : lp.Bounces.ToString())} pos={rb.position} v={v}", 40);
                    if (SkillMath.BouncesSpent(lp.Bounces, lp.Seen))
                    {
                        lp.Detonated = true;
                        lp.C.m_waitTime = 0f;          // 引信"到点"：原版 ThrowByPowerCartoon.HitTargetCtrl 在 Time.time > m_waitTime 时 Trigger、SetOver
                        SkillDiag.Log($"fire-detonate-{Row.Sid}", $"fire projectile detonate sid={Row.Sid} node={index} chain={chain} reason=bounces({lp.Seen - 1}) pos={rb.position}", 20);
                    }
                }

                lp.LastV = v;
                lp.HasLast = true;
            }
            catch (Exception e)
            {
                SkillDiag.Error($"sid={Row.Sid} projectile tick", e);
                projectiles.RemoveAt(k);
            }
        }

        foreach (var lb in beams)
        {
            try
            {
                var from = CArgBase.GetMuzzlePosition(Skill, lb.C);
                var to = SafeFinal(lb.C, from);
                lb.Line.SetPosition(0, from);
                lb.Line.SetPosition(1, to);
            }
            catch (Exception e)
            {
                SkillDiag.Error($"sid={Row.Sid} beam tick", e);
            }
        }
    }

    /// <summary>武器技能的节点结束（在通用的 OnNodeEnd 之前）：记终点（at="end" 与下一个节点 prev_end 用）、蓄力等级、收掉表现对象。</summary>
    void FireNodeEnd(int key, SkillNodeRow n, CCartoonBase c)
    {
        var (chain, index) = SkillMath.SplitKey(key);
        var self = CArgBase.CrtArgSelfPos(Skill);
        var slowRay = n.Kind == "RayCast" && V(n, "speed", SkillMath.RayHitscan) < SkillMath.RayHitscan - 1e-3;
        if (c != null && (n.Kind == "Projectile" || slowRay || n.Kind == "Beam" || !Ctrl))
            NodeEnds[key] = Row.IsMonster ? MonsterNodeEnd(key, n, c, self) : SafeFinal(c, NodeEnds.TryGetValue(key, out var e0) ? e0 : self);
        if (n.Kind == "Projectile")
        {
            var lp = projectiles.Find(x => x.Key == key);
            if (lp != null) projectiles.Remove(lp);
            hits.TryGetValue(key, out var nh);
            var reason = nh > 0 ? "hit" : lp != null && lp.Detonated ? "bounces" : "fuse-or-static";
            SkillDiag.Log($"fire-proj-end-{Row.Sid}-{reason}", $"fire projectile end sid={Row.Sid} node={index} chain={chain} ctrl={Ctrl} reason={reason} bounces={(lp != null ? lp.Seen : 0)} hits={nh} pos={(NodeEnds.TryGetValue(key, out var pe) ? pe : self)}", 40);
        }

        if (n.Kind == "Charge" && c != null)
        {
            try
            {
                var cc = c.TryCast<ChargeCartoon>();
                var level = cc != null ? cc.GetChargeLevel() : 0;
                var max = cc != null ? Math.Max(1, cc.GetMaxChargeLevel()) : 1;
                chargeLevel = level;
                Charge = SkillMath.Quantize((double)level / max);
                SkillDiag.Log($"fire-charge-end-{Row.Sid}-{Ctrl}", $"fire charge end sid={Row.Sid} ctrl={Ctrl} level={level}/{max} ratio={Charge:0.000}", 20);
            }
            catch (Exception e)
            {
                SkillDiag.Error($"sid={Row.Sid} charge level", e);
            }
        }

        if (n.Kind == "Beam")
        {
            beams.RemoveAll(b => b.Key == key);
            SkillDiag.Log($"fire-beam-end-{Row.Sid}-{Ctrl}", $"fire beam end sid={Row.Sid} ctrl={Ctrl} hits={(hits.TryGetValue(key, out var bh) ? bh : 0)}", 20);
        }

        Cleanup(key);
    }

    void Cleanup(int key)
    {
        if (pooled.TryGetValue(key, out var pl))
        {
            pooled.Remove(key);
            foreach (var t in pl)
            {
                if (t == null) continue;
                t.SetParent(null, true);
                try { ObjectPoolManager.Instance?.DeleteObject(t, 0.3f, true); }
                catch (Exception e) { SkillDiag.Error($"sid={Row.Sid} pooled visual", e); }
            }
        }

        if (hidden.TryGetValue(key, out var rs))
        {
            foreach (var r in rs)
                if (r != null) r.enabled = true;
            hidden.Remove(key);
        }

        if (!made.TryGetValue(key, out var list)) return;
        made.Remove(key);
        foreach (var go in list)
        {
            if (go == null) continue;
            go.transform.SetParent(null, true);            // 挂在承载预制体上的：先摘下来（承载预制体回游戏的对象池）
            UnityEngine.Object.Destroy(go, 0.3f);          // 留一点时间给拖尾淡出
        }
    }

    void FireFinish(string why)
    {
        foreach (var k in new List<int>(made.Keys)) Cleanup(k);
        foreach (var k in new List<int>(hidden.Keys)) Cleanup(k);
        foreach (var k in new List<int>(pooled.Keys)) Cleanup(k);
        projectiles.Clear();
        beams.Clear();
        SkillDiag.Log($"fire-finish-{Row.Sid}-{why}", $"fire finish sid={Row.Sid} why={why} ctrl={Ctrl}", 20);
    }

    // ---- 表现步骤：weapon_anim、at="muzzle"、mod 资源包特效 ----

    void WeaponAnim(SkillStep st, string where)
    {
        var trig = st.Str.TryGetValue("trigger", out var t) ? t : "Fire";
        var clip = st.Str.TryGetValue("clip", out var c) ? c : "attack";
        if (!string.IsNullOrEmpty(trig)) CActionBase.Animator_SetTrigger(Skill, trig, GO_ENUM.TARGET_TYPE.Weapon, false, false);     // 原版 CAction9002 的两句
        if (!string.IsNullOrEmpty(clip)) CActionBase.TransformAni(Skill, clip);
        SkillDiag.Log($"fire-anim-{Row.Sid}-{Ctrl}", $"fire weapon_anim sid={Row.Sid} at={where} ctrl={Ctrl} trigger={trig} clip={clip}", 10);
    }

    Transform Muzzle()
    {
        try { return CArgBase.CrtArgMuzzleTransform(Skill, "muzzle"); }
        catch { return null; }
    }

    void MuzzleEffect(SkillStep st, string where)
    {
        var path = SkillMath.FxPath(st.Str.TryGetValue("path", out var ep) ? ep : "explosion");
        var muzzle = Muzzle();
        var sid = Skill.SkillID;
        var mref = SkillMath.ModRef(path);
        var modDir = Row.ModDir;
        var made1 = "?";
        var creator = (Il2CppSystem.Func<UnityEngine.Object>)(Func<UnityEngine.Object>)(() =>
        {
            UnityEngine.Object o = mref is { } r ? FireVisuals.FromBundle(modDir, r.Bundle, r.Asset)?.transform : GameCoder.Engine.DYResourceManager.CreateObjectAsyncForSkill(sid, path);
            made1 = o != null ? "yes" : "null";
            return o;
        });
        var scale = (float)N(st, "scale", 1);
        CActionBase.EffectInstantiateNew(Skill, creator, Vector3.zero, Vector3.zero, muzzle, Vector3.one * scale, (float)N(st, "time", 0.35), 1001,
                                         GO_ENUM.ATT_VIEW_STRING.VIEW_MUZZLE_EFFECT, false, false, "", false, BoltBehavior.Define.POSITION_TYPE.World, false, 10,
                                         SkillEffectManager.EffectSpecialRule.None);
        SkillDiag.Log($"fire-muzzle-{Row.Sid}-{Ctrl}", $"fire muzzle effect sid={Row.Sid} at={where} ctrl={Ctrl} path={path} muzzle={(muzzle != null ? muzzle.name : "null")} object={made1}", 10);
    }

    void MuzzleSound(SkillStep st, string where)
    {
        var path = SkillMath.FxPath(st.Str.TryGetValue("path", out var sp) ? sp : "sound_shot");
        var muzzle = Muzzle();
        var sid = Skill.SkillID;
        Transform obj = null;
        var pos = muzzle != null ? muzzle.position : CArgBase.CrtArgSelfPos(Skill);
        CActionBase.SoundEffectNew(Skill, (Il2CppSystem.Func<UnityEngine.Object>)(Func<UnityEngine.Object>)(() =>
        {
            obj = GameCoder.Engine.DYResourceManager.CreateObjectAsyncForSkill(sid, path);
            return obj;
        }), pos, muzzle, 3f, "", "", 0f, GO_ENUM.SoundType.Normal, false, "", 10);
        SoundWatch.Add(Row.Sid, path, obj);
        SkillDiag.Log($"fire-muzzle-sound-{Row.Sid}-{Ctrl}", $"fire muzzle sound sid={Row.Sid} at={where} ctrl={Ctrl} path={path} object={(obj != null ? "yes" : "null")}", 10);
    }

    void ModEffect(SkillStep st, string where)
    {
        var r = SkillMath.ModRef(st.Str["path"]);
        if (r == null) return;
        var time = (float)N(st, "time", 2);
        var sc = (float)N(st, "scale", 1);
        foreach (var pos in StepPositions(st, where))
        {
            var go = FireVisuals.FromBundle(Row.ModDir, r.Value.Bundle, r.Value.Asset);
            if (go == null) break;
            go.transform.position = pos;
            if (Math.Abs(sc - 1) > 1e-3) go.transform.localScale = Vector3.one * sc;
            UnityEngine.Object.Destroy(go, time);
        }

        SkillDiag.Log($"fire-modfx-{Row.Sid}", $"fire mod effect sid={Row.Sid} at={where} bundle={r.Value.Bundle} asset={r.Value.Asset}", 10);
    }
}

/// <summary>武器技能的程序表现与 mod 资源包：光球（gfmod:orb）、光束线（gfmod:beam）、资源包里的预制体、承载预制体的渲染器开关。</summary>
static class FireVisuals
{
    public const string DefaultCarrier = "Res/Effects/Prefabs/weapon/9512/9512_trail";      // _skillspec.PROJECTILE_CARRIER
    static Mesh sphere;
    static readonly Dictionary<int, Material> mats = new();
    static readonly Dictionary<string, AssetBundle> bundles = new(StringComparer.OrdinalIgnoreCase);
    static readonly HashSet<string> failed = new(StringComparer.OrdinalIgnoreCase);

    static Material Mat(Color col)
    {
        var key = ((int)(col.r * 255) << 16) | ((int)(col.g * 255) << 8) | (int)(col.b * 255) | ((int)(col.a * 15) << 24);
        if (mats.TryGetValue(key, out var m) && m != null) return m;
        var sh = Shader.Find("Sprites/Default") ?? Shader.Find("UI/Default");
        if (sh == null) return null;
        m = new Material(sh) { color = col };
        UnityEngine.Object.DontDestroyOnLoad(m);
        mats[key] = m;
        return m;
    }

    static Mesh Sphere()
    {
        if (sphere != null) return sphere;
        var (v, t) = SkillMath.SphereMesh();
        var verts = new Il2CppInterop.Runtime.InteropTypes.Arrays.Il2CppStructArray<Vector3>(v.Length / 3);
        for (var k = 0; k < v.Length / 3; k++) verts[k] = new Vector3(v[k * 3], v[k * 3 + 1], v[k * 3 + 2]);
        var tris = new Il2CppInterop.Runtime.InteropTypes.Arrays.Il2CppStructArray<int>(t.Length);
        for (var k = 0; k < t.Length; k++) tris[k] = t[k];
        sphere = new Mesh();
        sphere.vertices = verts;
        sphere.triangles = tris;
        sphere.RecalculateBounds();
        UnityEngine.Object.DontDestroyOnLoad(sphere);
        return sphere;
    }

    /// <summary>程序光球：一个低面数球 + 拖尾（TrailRenderer，trailTime 秒，0 = 不拖尾），颜色用 Sprites/Default 着色器的材质色。没有碰撞体。</summary>
    public static GameObject Orb(Color col, float size, float trailTime)
    {
        var go = new GameObject("gfmod_orb");
        var mf = go.AddComponent<MeshFilter>();
        mf.sharedMesh = Sphere();
        var mr = go.AddComponent<MeshRenderer>();
        var mat = Mat(col);
        if (mat != null) mr.sharedMaterial = mat;
        go.transform.localScale = Vector3.one * Math.Max(0.01f, size);
        if (trailTime > 0)
        {
            var tr = go.AddComponent<TrailRenderer>();
            tr.time = trailTime;
            tr.startWidth = size * 0.8f;
            tr.endWidth = 0f;
            var tm = Mat(new Color(col.r, col.g, col.b, 0.6f));
            if (tm != null) tr.material = tm;
        }

        return go;
    }

    public static LineRenderer BeamLine(Color col, float width)
    {
        var go = new GameObject("gfmod_beam");
        var line = go.AddComponent<LineRenderer>();
        line.useWorldSpace = true;
        line.positionCount = 2;
        line.widthMultiplier = Math.Max(0.005f, width);
        var m = Mat(col);
        if (m != null) line.material = m;
        line.startColor = col;
        line.endColor = col;
        return line;
    }

    static readonly Dictionary<string, MaterialFixState> fixedPrefabs = new(StringComparer.Ordinal);

    /// <summary>mod 资源包里的预制体（必须用 Unity 2018.4 打、目标 Windows）：材质经 ModMaterials 处理一次，实例化一份。</summary>
    public static GameObject FromBundle(string modDir, string bundle, string asset)
    {
        if (modDir == null) return null;
        var full = Path.Combine(modDir, bundle);
        if (!bundles.TryGetValue(full, out var b) || b == null)
        {
            if (failed.Contains(full)) return null;
            b = AssetBundle.LoadFromFile(full);
            if (b == null)
            {
                failed.Add(full);
                SkillDiag.Log("fire-bundle-" + bundle, $"fire bundle load-failed path={full} (Unity 2018.4 / Windows 打包？)", 3);
                return null;
            }

            bundles[full] = b;
        }

        var prefab = b.LoadAsset(asset, Il2CppInterop.Runtime.Il2CppType.Of<GameObject>())?.TryCast<GameObject>();
        if (prefab == null)
        {
            SkillDiag.Log($"fire-bundle-asset-{bundle}-{asset}", $"fire bundle no-asset bundle={bundle} asset={asset}", 3);
            return null;
        }

        var key = full + "|" + asset;
        if (!fixedPrefabs.TryGetValue(key, out var st) || st.ShouldRetry(Time.realtimeSinceStartup))
        {
            // 材质统一走 ModMaterials（预制体本身改一次，不再每个实例各换一遍）：可用的 shader（随包打进来的特效 shader）保留；
            // 坏掉的按原名在游戏里找（Shader.Find / 游戏 shader 表），找不到记 GFDIAG mat shader-missing，下次实例化时重试
            var job = new MaterialJob
            {
                Owner = "fire:" + bundle, Role = asset, Roles = new[] { asset },
                Target = (_, cur) => ModMaterials.Usable(cur) ? null : cur != null && !cur.name.StartsWith("Hidden/", StringComparison.Ordinal) ? cur.name : null
            };
            var res = ModMaterials.Fix(prefab, job);
            if (st == null) fixedPrefabs[key] = st = new MaterialFixState();
            st.Record(res.Missing, Time.realtimeSinceStartup);
        }

        return UnityEngine.Object.Instantiate(prefab).Cast<GameObject>();
    }

    /// <summary>关掉承载预制体自己的渲染器（keep 及其子物体除外），返回关掉的那些（节点结束时还原）。</summary>
    public static List<Renderer> HideRenderers(Transform carrier, Transform keep)
    {
        var off = new List<Renderer>();
        foreach (var r in carrier.GetComponentsInChildren<Renderer>(true))
        {
            if (r == null || !r.enabled) continue;
            if (keep != null && r.transform.IsChildOf(keep)) continue;
            r.enabled = false;
            off.Add(r);
        }

        return off;
    }
}
