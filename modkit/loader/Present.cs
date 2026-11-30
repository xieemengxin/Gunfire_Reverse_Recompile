// 表现层持有者（PresentOwners.cs）在游戏里的一半：fov 步骤登记 / 撤销偏移、主相机按偏移栈缓动、收枪 / 抬枪按持有者计数。
// 规则与依据见 PresentOwners.cs 文件头；日志关键字 GFDIAG present。
using System;
using UnityEngine;

namespace GFMod.Loader;

static class Present
{
    static FovModel Fov => PresentOwners.Fov;
    static double N(SkillStep st, string name, double fallback) => st.Num.TryGetValue(name, out var v) ? v : fallback;

    /// <summary>
    ///     fov 步骤：按 until 登记一项偏移。group：所属的施放 / 按住 / 形态（null = 不属于任何分组，只按秒数撤）；timeline：FovUntil.Cast / Hold / ModeEnter / Close；
    ///     closing：施放收尾时执行的步骤（end 时间线、补放的延时步骤）——秒数项不随施放一起撤（让收招的回弹播完），其余随施放结束撤。
    ///     分组已经结束（延时步骤到点时按住已松开、形态已退出）就不登记。
    /// </summary>
    public static FovToken FovStep(SkillStep st, string where, object group, string timeline, bool closing = false)
    {
        var (until, secs) = FovUntil.Of(st, timeline, out var note);
        if (note != null) SkillDiag.Log($"present-fov-until-{where}", $"present fov until-fallback at={where} {note}", 5);
        var time = N(st, "time", 0.1);
        var owner = until == FovUntil.Seconds && (closing || timeline == FovUntil.Close) ? null : group;
        if (owner is IPresentGroup g && g.Closed)
        {
            SkillDiag.Log($"present-fov-late-{where}", $"present fov skip at={where} owner={owner} (owner already ended)", 10);
            return null;
        }

        var t = Fov.Step(owner, until, secs, N(st, "delta", 8), time, where);
        if (until == FovUntil.Seconds)
            SkillTicker.Later((float)(time + secs), () =>
            {
                if (Fov.Pop(t) != OwnedPop.Absent) SkillDiag.Log($"present-fov-pop-{where}", $"present fov pop owner={t} why=seconds stack={Fov}", 20);
            });
        SkillDiag.Log($"present-fov-push-{where}", $"present fov push owner={t} group={group?.ToString() ?? "-"} delta={N(st, "delta", 8):0.#} until={until}{(until == FovUntil.Seconds ? $"({secs:0.##}s)" : "")} stack={Fov}", 20);
        return t;
    }

    /// <summary>分组结束（施放收尾 / 按住结束 / 退出形态）：撤掉它的偏移（which 为 null 时全部）。</summary>
    public static void FovEnd(object group, string why, Func<FovToken, bool> which = null)
    {
        if (group == null) return;
        var n = Fov.PopGroup(group, 0.15, which);
        if (n > 0) SkillDiag.Log($"present-fov-end-{why}", $"present fov pop group={group} n={n} why={why} stack={Fov}", 20);
    }

    /// <summary>按住松开放出去：until=end 的偏移转给这次施放（施放结束时撤）。</summary>
    public static void FovAdopt(object hold, object cast)
    {
        var n = Fov.Regroup(hold, cast, t => t.Until == FovUntil.End);
        if (n > 0) SkillDiag.Log("present-fov-adopt", $"present fov adopt from={hold} to={cast} n={n} stack={Fov}", 20);
    }

    /// <summary>收枪：owner 要收着。返回这一步要不要真的收（之前没收着）。</summary>
    public static bool WeaponDown(object owner, string where)
    {
        if (owner == null) return true;
        if (owner is IPresentGroup g && g.Closed)
        {
            SkillDiag.Log($"present-weapon-late-{where}", $"present weapon down-skip at={where} owner={owner} (owner already ended)", 10);
            return false;
        }

        var w = PresentOwners.Holster;
        var lower = w.Lower(owner);
        if (!lower) SkillDiag.Log($"present-weapon-keep-{where}", $"present weapon down-skip at={where} owner={owner} (already down) holders={w}", 10);
        return lower;
    }

    /// <summary>抬枪：owner 不再要收着。返回这一步要不要真的抬（没有别的持有者、不在打断的批里）。</summary>
    public static bool WeaponUp(object owner, double time, string where)
    {
        if (owner == null) return true;
        var w = PresentOwners.Holster;
        var raise = w.Raise(owner, time);
        if (!raise) SkillDiag.Log($"present-weapon-hold-{where}", $"present weapon up-skip at={where} owner={owner} holders={w} (still held down{(w.Count == 0 ? ", interrupt batch" : "")})", 10);
        return raise;
    }

    /// <summary>
    ///     放技能前后的一批（ModSkills.InterruptFor + InitSkill）：旧技能收尾时没人收着了也先不抬，新技能这时收枪就一直收着；
    ///     批结束还没人收着才抬（HeroMotionCtrl.AllUp_MianWeapon，旧技能的技能对象已经收尾）。
    /// </summary>
    public static void WeaponBatch(Action body, string where)
    {
        var w = PresentOwners.Holster;
        w.BeginBatch();
        try { body(); }
        finally
        {
            if (w.EndBatch(out var t))
            {
                try { CharacterMotionManager.heroMotionCtrl?.AllUp_MianWeapon((float)t); }
                catch (Exception e) { SkillDiag.Error("weapon batch raise", e); }
                SkillDiag.Log($"present-weapon-batch-{where}", $"present weapon up at={where} after-interrupt time={t:0.##}", 10);
            }
        }
    }
}

/// <summary>主相机 FOV：按 PresentOwners.Fov 的生效偏移缓动（栈第一次有项时记下原值，栈空缓回原值后放开）。只有一个相机。</summary>
static class FovTween
{
    static float baseFov = -1, from, to, t0, dur;
    static long seen = -1;
    static bool releasing;

    static Camera Cam() => CameraManager.MainCameraCom;

    public static void LateTick()
    {
        var m = PresentOwners.Fov;
        var cam = Cam();
        if (cam == null)
        {
            baseFov = -1;
            return;
        }

        if (m.Version != seen || (m.Active && baseFov < 0))
        {
            seen = m.Version;
            if (m.Active)
            {
                if (baseFov < 0) baseFov = cam.fieldOfView;
                from = cam.fieldOfView;
                to = baseFov + (float)m.Target;
                t0 = Time.time;
                dur = (float)Math.Max(0.01, m.TweenTime);
                releasing = false;
            }
            else if (baseFov >= 0)
            {
                from = cam.fieldOfView;
                to = baseFov;
                t0 = Time.time;
                dur = (float)Math.Max(0.01, m.TweenTime);
                releasing = true;
            }
        }

        if (baseFov < 0) return;
        var k = Mathf.Clamp01((Time.time - t0) / dur);
        cam.fieldOfView = Mathf.Lerp(from, to, k);
        if (releasing && k >= 1) baseFov = -1;
    }
}
