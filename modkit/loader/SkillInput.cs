// @skill 的按键与技能栏。完全不进原版输入体系：自己的 MonoBehaviour 每帧读键（按下 / 按住 / 松开），
// 本地先查（活着、没开界面、鼠标锁定在游戏里、冷却好了、没有别的 mod 技能在放），蓄力技能本地计算蓄力比例，
// 松开（或按下即放）时调通用入口 SkillManager.InitSkill(英雄ID, 客户端动作号, SID, 技能实例号, true, …)；
// 它同步执行技能委托（ModSkills 的解释器）再发开始包。其余禁止（眩晕、沉默等）由 InitSkill 内部的 IsCanUseSkill 兜底（返回 null）。
// 技能栏：自绘一排图标（或名字首字）、键名、冷却遮罩与读秒、蓄力进度条，跟随战内 HUD 显隐。日志关键字 GFDIAG skill。
using System;
using System.Collections.Generic;
using System.IO;
using Il2CppInterop.Runtime.InteropTypes.Arrays;
using SkillBolt;
using UnityEngine;
using UnityEngine.UI;

namespace GFMod.Loader;

public class SkillTicker : MonoBehaviour
{
    public SkillTicker(IntPtr ptr) : base(ptr) { }

    static readonly List<(float At, Action Fn)> later = new();

    public static void Later(float seconds, Action fn) => later.Add((Time.time + seconds, fn));

    void Update()
    {
        if (!Plugin.Active) return;
        RoundNotice.Tick();
        try
        {
            SkillInput.Tick();
            ModSkills.Tick(Time.time);
            for (var k = later.Count - 1; k >= 0; k--)
            {
                if (later[k].At > Time.time) continue;
                var fn = later[k].Fn;
                later.RemoveAt(k);
                fn();
            }
        }
        catch (Exception e)
        {
            SkillDiag.Error("tick", e);
        }
    }

    void LateUpdate()
    {
        if (!Plugin.Active) return;
        try
        {
            FovTween.LateTick();
            AimIndicator.Tick();
            Tracer.Tick();
            Momentum.Tick();
            SoundWatch.Tick();
            HoldSlow.Tick(SkillInput.HoldAlive);
            VanillaSight.Tick();
            TimerBar.Tick();
            Telegraphs.Tick();
            LaunchFx.LateTick();
            DizzyFx.LateTick();
            SkillBar.Tick();
            ModCrosshair.Tick();
            HudHide.Tick(HeroWar.Active);
        }
        catch (Exception e)
        {
            SkillDiag.Error("late-tick", e);
        }

        try { ModAudio.Tick(); }       // mod 自带的声音：到点回收声源、开发期探针（自己一层，出错不影响上面的 HUD）
        catch (Exception e) { SkillDiag.Error("sound-tick", e); }
    }
}

sealed class SkillBinding
{
    public SkillRow Row;            // null：只吃掉这个原版键（不放技能）
    public KeyBind Bind;            // 原版键（Mouse0 / E / LeftShift …）的绑定；普通额外键为 null
    public string Action;           // 原版动作名（ModeLogic.ActionOf）；普通额外键为 null
    public bool IsExit;             // 形态的退出键（放的是 enter 切换技能）
    public KeyCode Key;
    public string KeyName;
    public readonly SkillKeyState State = new();
    public HandOwner HandHold;      // 这次按住（蓄力 / 瞄准）切的技能手状态归它；松开放出去时转给施放，取消时按它收尾
    public HoldToken Hold;          // 这次按住：fov（hold 时间线）、减速份额、落点预览都登记在它名下（PresentOwners）
}

static class SkillInput
{
    static readonly Dictionary<int, double> pendingCharge = new();
    static readonly Dictionary<int, Vector3> pendingAim = new();
    static readonly Dictionary<int, HoldToken> pendingHold = new();
    public static readonly List<SkillBinding> Bindings = new();
    static int boundHero = -1;
    static string boundMode;

    public static void Reset()
    {
        Bindings.Clear();
        boundHero = -1;
        boundMode = null;
        EndHolds("reset");
        pendingCharge.Clear();
        pendingAim.Clear();
        pendingHold.Clear();
        InputGate.Clear();
        ResourceState.Clear();
        SkillBar.Rebuild();
    }

    /// <summary>技能的 aim 指示器松开时定下的落点（只取一次）。</summary>
    public static Vector3? TakePendingAim(int sid)
    {
        if (!pendingAim.TryGetValue(sid, out var p)) return null;
        pendingAim.Remove(sid);
        return p;
    }

    /// <summary>放出这次施放的那次按住（只取一次）：hold 时间线里 until=end 的 fov 转给施放。</summary>
    public static HoldToken TakePendingHold(int sid)
    {
        if (!pendingHold.TryGetValue(sid, out var h)) return null;
        pendingHold.Remove(sid);
        return h;
    }

    /// <summary>InitSkill 同步执行技能委托时，解释器从这里取这次的蓄力比例（只取一次）。</summary>
    public static double TakePendingCharge(int sid)
    {
        if (!pendingCharge.TryGetValue(sid, out var r)) return 0;
        pendingCharge.Remove(sid);
        return r;
    }

    /// <summary>原版键按玩家当前的键位设置（SettingManager.GetMySettingVal）；读不到或不是键盘 / 鼠标键时按名字。</summary>
    internal static bool ResolveKey(string name, out KeyCode code)
    {
        var sid = ModeLogic.SettingSid(name);
        if (sid > 0)
        {
            try
            {
                var v = (int)Math.Round(Setting.SettingManager.GetMySettingVal(sid, false));
                if (v > 0 && v < 600 && v != 510 && v != 511 && Enum.IsDefined(typeof(KeyCode), v))
                {
                    code = (KeyCode)v;
                    return true;
                }
            }
            catch (Exception e)
            {
                SkillDiag.Log("skill-key-setting-" + name, $"skill key-setting-error key={name}: {e.Message}", 2);
            }
        }

        return Enum.TryParse(name, out code);
    }

    static void Add(string key, SkillRow row, KeyBind bind, bool isExit)
    {
        if (!ResolveKey(key, out var code))
        {
            SkillDiag.Log("skill-key-bad-" + key, $"skill key-bad key={key}", 3);
            return;
        }

        var action = ModeLogic.ActionOf(key);
        Bindings.Add(new SkillBinding { Row = row, Bind = action != null ? bind ?? new KeyBind { Skill = row?.Sid } : null, Action = action, IsExit = isExit, Key = code, KeyName = key });
    }

    static void Rebind(HeroRow hero, string mode)
    {
        EndHolds("rebind");
        Bindings.Clear();
        InputGate.Clear();
        boundHero = hero.Sid;
        boundMode = mode;
        var row = mode != null ? ModeState.Row(mode) : null;
        if (row != null)
        {
            // 形态内：形态的按键表 + 退出键（放 enter 切换技能）
            foreach (var kv in row.Keys) Add(kv.Key, kv.Value.Skill is int sid ? ModSkills.Find(sid) : null, kv.Value, false);
            if (row.ExitKey != null && row.Enter is int enter) Add(row.ExitKey, ModSkills.Find(enter), new KeyBind { Skill = enter }, true);      // 没有 enter 的形态没有退出键（ModeLogic.Check）
        }
        else
        {
            // 形态外：额外技能 + 按键覆盖
            foreach (var (key, sid) in hero.ExtraSkills)
            {
                var sk = ModSkills.Find(sid);
                if (sk != null && key != null) Add(key, sk, null, false);
            }

            foreach (var kv in hero.Keys) Add(kv.Key, kv.Value.Skill is int sid ? ModSkills.Find(sid) : null, kv.Value, false);
        }

        SkillDiag.Log($"skill-bind-{hero.Sid}-{mode ?? "-"}", $"skill bind hero={hero.Sid} mode={mode ?? "-"} keys={string.Join(",", Bindings.ConvertAll(b => b.KeyName + "(" + b.Key + ")=" + (b.Row?.Sid.ToString() ?? "swallow") + (b.Bind != null && b.Bind.Fallback == "vanilla" ? "/vanilla" : "") + (b.IsExit ? "/exit" : "")))}", 20);
        SkillBar.Rebuild();
    }

    /// <summary>本局英雄有形态或按键覆盖（原版输入入口要经 InputGate 判断）。</summary>
    public static bool Overriding => HeroWar.Active != null && (HeroWar.Active.Modes.Count > 0 || HeroWar.Active.Keys.Count > 0);

    public static SkillBinding BindingFor(string action)
    {
        foreach (var b in Bindings)
            if (b.Action == action) return b;
        return null;
    }

    /// <summary>此刻本地允许操作（与具体技能无关的部分）；不允许时返回原因。</summary>
    static string Blocked()
    {
        var obj = HeroCtrlMgr.HeroObj;
        if (obj == null) return "no-hero";
        var prop = obj.playerProp;
        if (prop != null && prop.Dead != 0) return "dead";
        if (PCWarPanelManager.HadPanelShow()) return "panel";
        if (Cursor.lockState != CursorLockMode.Locked) return "cursor";
        return null;
    }

    public static double Remaining(SkillRow row)
    {
        try { return CoolDownManager.Get?.GetCD(HeroCtrlMgr.HeroID, row.Sid, 0) ?? 0; }
        catch { return 0; }
    }

    public static double Total(SkillRow row)
    {
        try
        {
            var t = CoolDownManager.Get?.GetSumTime(HeroCtrlMgr.HeroID, row.Sid, 0) ?? 0;
            return t > 0 ? t : row.Cooldown;
        }
        catch { return row.Cooldown; }
    }

    static readonly Dictionary<int, float> lastFire = new();

    /// <summary>
    ///     充能技能此刻的冷却读数：GetCD（CDNode.RemainTime，全部格子恢复完还要多久，每帧递减）、GetCacheRemainTime、GetSumTime。
    ///     不用 GetTotalRemainTime——它是收到上一个冷却包那一刻的值（CDNode.TotalRemainTime 只在 Init 时赋值），
    ///     用它算格数会停在打空时的 0 格、直到节点删除时一次跳满（实机"要等四发都恢复完才能打"），见 <see cref="ChargeClock" />。
    /// </summary>
    public static ChargeClock Clock(SkillRow row)
    {
        try
        {
            var m = CoolDownManager.Get;
            if (m == null) return default;
            var id = HeroCtrlMgr.HeroID;
            return new ChargeClock(m.GetCD(id, row.Sid, 0), m.GetCacheRemainTime(id, row.Sid, 0), m.GetSumTime(id, row.Sid, 0));
        }
        catch { return new ChargeClock(Remaining(row)); }
    }

    /// <summary>
    ///     客户端技能属性里同步过来的充能格数上限（逻辑层技能的 MaxCover，m_ExtSynAttr 同步；觉醒的 AttrChange、秘卷的 CommonChangeCareerPerformAttr 都改在它上面）：
    ///     ItemPropCache.GetPropByItem(施放实例号).MaxCover——原版 E 技能 HUD（HeroSKillLogicBase.RefreshViewSkillMaxCover）同一个读法。没有时 0。
    /// </summary>
    public static int SyncedMaxCover(int sid)
    {
        try
        {
            var map = HeroCtrlMgr.HeroObj?.PlayerCom?.Sid2Id;
            if (map == null || !map.ContainsKey(sid)) return 0;
            var prop = ItemPropCache.GetPropByItem(map[sid]);
            return prop != null ? prop.MaxCover : 0;
        }
        catch { return 0; }
    }

    /// <summary>当前的充能格数上限：同步过来的 MaxCover，没有时用技能行（声明值 + 觉醒修正）。技能栏、本地能否施放、形态准星共用。</summary>
    public static int MaxCharges(SkillRow row)
    {
        var synced = SyncedMaxCover(row.Sid);
        return synced > 0 ? synced : row.Charges;
    }

    /// <summary>当前可用格数（不是充能技能时 0 或 1）。</summary>
    public static int ChargesLeft(SkillRow row)
    {
        var max = MaxCharges(row);
        return max > 1 ? Clock(row).Left(row.Cooldown, max) : (Remaining(row) > 0.01 ? 0 : 1);
    }

    /// <summary>这个绑定的技能此刻能不能放（原版入口在没收到本帧决定时也用它）。</summary>
    public static bool CanFire(SkillBinding b, out string why)
    {
        why = null;
        if (b.Row == null) { why = "no-skill"; return false; }
        why = Blocked();
        if (why != null) return false;
        if (ChargesLeft(b.Row) <= 0) { why = "cooling"; return false; }
        if (b.Row.Cost.Count > 0 && !SkillMath.CanPay(b.Row.Cost, ResourceState.Get, ResourceState.TableMax, out var poor)) { why = poor; return false; }
        if (b.Row.Interval > 0 && lastFire.TryGetValue(b.Row.Sid, out var t) && Time.time - t < b.Row.Interval) { why = "interval"; return false; }
        var blocker = ModSkills.BlockingRun(b.Row);
        if (blocker != null) { why = $"blocked-by:{blocker.Row.Sid}"; return false; }     // 由正在放的技能的 blocking / cancel_by 决定
        return true;
    }

    public static bool HasInteractTarget()
    {
        try
        {
            var tm = TriggerManager.instance;
            return tm != null && !tm.CheckOP();        // CheckOP 为假 = 有可交互对象（会出现交互提示）
        }
        catch { return false; }
    }

    public static void Tick()
    {
        var hero = HeroWar.Active;
        if (hero == null || (hero.ExtraSkills.Count == 0 && hero.Modes.Count == 0 && hero.Keys.Count == 0))
        {
            if (Bindings.Count > 0 || boundHero >= 0) Reset();
            return;
        }

        ModeState.Tick();
        if (boundHero != hero.Sid || boundMode != ModeState.Current) Rebind(hero, ModeState.Current);
        if (Bindings.Count == 0) return;
        var now = Time.time;
        string confirmKey = null;
        if (SkillConfirm.Run != null && !SkillConfirm.Run.Finished && ResolveKey(SkillConfirm.Key, out var ck))
        {
            confirmKey = SkillConfirm.Key;
            if (Input.GetKeyDown(ck))
            {
                SkillConfirm.Run.Confirm(SkillConfirm.Node);
                var act = ModeLogic.ActionOf(confirmKey);
                if (act != null) InputGate.SetPress(act, PressDecision.Swallow);
            }
        }

        string viewKey = null;
        if (SkillConfirm.ViewRun != null && !SkillConfirm.ViewRun.Finished && ResolveKey(SkillConfirm.ViewKey, out var vkc))
        {
            viewKey = SkillConfirm.ViewKey;
            if (Input.GetKeyDown(vkc))
            {
                CameraRig.Toggle();
                var act = ModeLogic.ActionOf(viewKey);
                if (act != null) InputGate.SetPress(act, PressDecision.Swallow);
            }
        }

        foreach (var b in Bindings)
        {
            var down = Input.GetKeyDown(b.Key);
            var up = Input.GetKeyUp(b.Key);
            if (confirmKey != null && b.KeyName == confirmKey && (down || up)) continue;      // 这一下是确认键
            if (viewKey != null && b.KeyName == viewKey && (down || up)) continue;            // 这一下是视角切换键
            if (!down && !up && !b.State.Charging) continue;
            var can = CanFire(b, out var why);
            if (down && !can && why == "cooling" && b.Row != null) ModCrosshair.OnEmpty(b.Row.Sid);     // 空仓按键：形态准星的反馈
            if (down && b.Action != null)
            {
                // 原版键：这一下按下交给谁，在原版分发（LateUpdate）之前定好，up 沿用
                var dec = ModeLogic.Decide(b.Bind, b.IsExit, can, b.IsExit && HasInteractTarget());
                InputGate.SetPress(b.Action, dec);
                SkillDiag.Log($"skill-press-{b.KeyName}-{dec}-{why}", $"skill press key={b.KeyName} action={b.Action} decision={dec} why={why ?? "-"} mode={ModeState.Current ?? "-"}", 20);
                if (dec == PressDecision.Exit)
                {
                    Fire(b, 0);
                    continue;
                }

                if (dec != PressDecision.Fire) continue;
            }
            else if (down && !can)
                SkillDiag.Log($"skill-key-refused-{b.Row?.Sid}-{why}", $"skill key refused sid={b.Row?.Sid} key={b.KeyName} why={why}", 10);

            if (b.Row == null) continue;
            // 有落点指示器（aim）的技能：按住瞄准、松开释放（不论 hold）；没有蓄力参数时蓄力比例无用
            var aimed = b.Row.Aim != null;
            var d = SkillInputLogic.Step(b.State, down, up, can, b.Row.Hold || aimed, b.Row.ChargeTime, now, out var ratio);
            switch (d)
            {
                case SkillDecision.StartCharge:
                {
                    var held = OtherHolding(b);
                    if (held != null && !HoldRules.Replaces(held.Row))
                    {
                        // 正在按住别的技能（缺省 hold_exclusive="refuse"）：这一下不开始按住
                        b.State.Charging = false;
                        b.State.LastRatio = 0;
                        SkillDiag.Log($"skill-hold-refused-{b.Row.Sid}-{held.Row.Sid}", $"skill hold-refused sid={b.Row.Sid} key={b.KeyName} holding={held.Row.Sid} owner={held.Hold} (hold_exclusive=refuse)", 20);
                        break;
                    }

                    if (held != null)
                    {
                        // 正在按住的技能写了 hold_exclusive="replace"：取消它（同按住取消），换成这次
                        SkillDiag.Log($"skill-hold-replaced-{held.Row.Sid}-{b.Row.Sid}", $"skill hold-replaced sid={held.Row.Sid} owner={held.Hold} by={b.Row.Sid}", 20);
                        held.State.Charging = false;
                        held.State.LastRatio = 0;
                        CancelHold(held, "replaced");
                    }

                    b.Hold = new HoldToken(b.Row.Sid);
                    SkillDiag.Log("skill-charge-" + b.Row.Sid, $"skill charge-start sid={b.Row.Sid} key={b.KeyName} owner={b.Hold}", 10);
                    if (aimed) AimIndicator.BeginPreview(b.Hold, b.Row);
                    HoldSlow.On(b.Hold, b.Row);
                    b.HandHold = HandAnim.NewHold(b.Row.Sid);
                    HoldShow(b.Row, b.HandHold, b.Hold);
                    break;
                }
                case SkillDecision.Cancel:
                    SkillDiag.Log("skill-cancel-" + b.Row.Sid, $"skill charge-cancel sid={b.Row.Sid} reason={why} owner={b.Hold}", 10);
                    CancelHold(b, why ?? "cancel");
                    break;
                case SkillDecision.Fire:
                {
                    var hold = b.Hold;
                    ModAudio.StopHold(hold);
                    HoldSlow.Off(hold, "release");
                    Present.FovEnd(hold, "hold-release", t => t.Until != FovUntil.End);     // release / 秒数：松开就撤；until=end 的等施放接手
                    if (aimed)
                    {
                        var p = AimIndicator.EndPreview(hold, true, "release");          // 按这次按住自己的设定取落点（同时按住的别的技能不串）
                        if (p is Vector3 pv) pendingAim[b.Row.Sid] = pv;
                    }

                    var gauges = ReleaseGauges(b.Row, ratio);
                    ModCrosshair.OnRelease(b.Row, ratio, gauges);      // 形态准星：until=land / end 的那一项定格为这一份数（与 gauge-predict 同一份）
                    if (hold != null) pendingHold[b.Row.Sid] = hold;
                    var fired = Fire(b, ratio);
                    ModCrosshair.OnFired(b.Row.Sid, fired);
                    pendingAim.Remove(b.Row.Sid);
                    pendingHold.Remove(b.Row.Sid);
                    if (!fired) CloseHold(b, "refused");     // 松开了却没放出去：同按住取消
                    Present.FovEnd(hold, fired ? "hold-fired" : "hold-refused");      // 没转给施放的（没放出去）一并撤
                    hold?.Close();
                    b.Hold = null;
                    HandAnim.Release(b.HandHold);             // 放出去了：按住那一项已转给施放（InitSkill 同步建施放，SkillRun.Start → HandAnim.AdoptHold），这里只清掉没转出去的
                    b.HandHold = null;
                    break;
                }
            }
        }
    }

    /// <summary>
    ///     技能的 hold 时间线：按住蓄力 / 瞄准开始时执行（技能对象还没建，只有不需要它的步骤：hand_anim、fov、本机按住循环声）。
    ///     fov 登记在这次按住名下（until 缺省 release：松开 / 取消才撤；end：放出去后跟着施放），延时步骤到点时按住已结束就不执行。
    /// </summary>
    static void HoldShow(SkillRow row, HandOwner hand, HoldToken hold)
    {
        if (!row.Show.TryGetValue("hold", out var list)) return;
        foreach (var st in list)
        {
            var delay = (float)st.Delay;
            void Run()
            {
                if (hold.Closed) return;
                if (SoundRoute.IsMod(st)) ModAudio.Play(row.Sid, row.ModDir, st, new List<Vector3> { Vector3.zero }, "hold", hold);
                else StepRunner.DoStatic(st, "hold" + row.Sid, hand, false, hold, FovUntil.Hold);
            }
            if (delay > 0) SkillTicker.Later(delay, Run);
            else Run();
        }
    }

    /// <summary>正在按住（蓄力 / 瞄准）的另一个绑定；没有返回 null。</summary>
    static SkillBinding OtherHolding(SkillBinding b)
    {
        foreach (var o in Bindings)
            if (o != b && o.Row != null && o.State.Charging && o.Hold != null) return o;
        return null;
    }

    /// <summary>按住结束却没放（取消 / 被顶替）：收掉这次按住登记的一切——落点预览、减速份额、fov，以及技能手（CloseHold）。</summary>
    static void CancelHold(SkillBinding b, string why)
    {
        var hold = b.Hold;
        if (b.Row?.Aim != null) AimIndicator.EndPreview(hold, false, why);
        ModAudio.StopHold(hold);
        HoldSlow.Off(hold, why);
        Present.FovEnd(hold, "hold-" + why);
        hold?.Close();
        b.Hold = null;
        CloseHold(b, why);
    }

    /// <summary>换绑 / 重置：每个还在按住的绑定都按取消收掉（不动技能手：死亡 / 换关的复位另有 HandAnim.Reset）。</summary>
    static void EndHolds(string why)
    {
        foreach (var b in Bindings)
        {
            if (b.Hold == null) continue;
            if (b.Row?.Aim != null) AimIndicator.EndPreview(b.Hold, false, why);
            ModAudio.StopHold(b.Hold);
            HoldSlow.Off(b.Hold, why);
            Present.FovEnd(b.Hold, "hold-" + why);
            b.Hold.Close();
            b.Hold = null;
        }

        HoldSlow.Clear(why);
        AimIndicator.EndAllPreviews(why);
    }

    /// <summary>这次按住还在吗（绑定仍处于按住、仍是这次）：减速份额每帧按它收掉已经不在的。</summary>
    public static bool HoldAlive(object owner)
    {
        for (var k = 0; k < Bindings.Count; k++)
            if (ReferenceEquals(Bindings[k].Hold, owner) && Bindings[k].State.Charging) return true;
        return false;
    }

    /// <summary>
    ///     按住结束却没放出技能（取消 / 松开了没放出去）：技能手收尾（HandClose）——写了 show["cancel"] 只执行 mod 的步骤（空列表 = 什么都不做），
    ///     没写平台缺省复位；都只在技能手没被之后开始的施放 / 按住 / 形态进出接手时动手。
    /// </summary>
    static void CloseHold(SkillBinding b, string why)
    {
        var hold = b.HandHold;
        b.HandHold = null;
        if (hold == null || b.Row == null) return;
        var where = $"hold{b.Row.Sid}-{why}";
        if (HandClose.OnCancel(b.Row.Show.TryGetValue("cancel", out var steps)) == HandCloseMode.ModSteps) StepRunner.Close(steps, where, hold);
        else HandAnim.Settle(hold, where);
        HandAnim.Release(hold);
    }

    /// <summary>
    ///     松开释放时客户端预测的仪表量（名字 -> (值, 输入)），算一次：记 gauge-predict 日志（与逻辑层 GFDIAG skill logic gauge-input / gauge 对照：
    ///     两层同一条曲线，输入差在位置同步的延迟），也交给形态准星定格（until = land / end），两处是同一份数。没有仪表量返回空表、不记日志。
    /// </summary>
    static Dictionary<string, (double Value, double Input)> ReleaseGauges(SkillRow row, double ratio)
    {
        var values = new Dictionary<string, (double Value, double Input)>(StringComparer.Ordinal);
        if (row.Gauges.Count == 0) return values;
        try
        {
            var parts = new List<string>();
            foreach (var g in row.Gauges.Values)
            {
                var v = ClientGauges.Value(g, ratio, out var input);
                values[g.Name] = (v, input);
                parts.Add($"{g.Name}={v:0.000}({g.From}={input:0.00})");
            }

            SkillDiag.Log("skill-gauge-release-" + row.Sid, $"skill gauge-predict sid={row.Sid} at=release {string.Join(" ", parts)}", 200);
        }
        catch (Exception e)
        {
            SkillDiag.Error("gauge predict", e);
        }

        return values;
    }

    /// <summary>此刻按住中（蓄力 / 瞄准）的技能与蓄力比例（按住时长 / 蓄满时长，与松开时 Fire 的同一个算法）；没有按住的返回 null。形态准星按它切换。</summary>
    public static (SkillRow Row, double Ratio)? Holding()
    {
        for (var k = 0; k < Bindings.Count; k++)
        {
            var b = Bindings[k];
            if (b.Row != null && b.State.Charging) return (b.Row, SkillMath.ChargeRatio(Time.time - b.State.ChargeStart, b.Row.ChargeTime));
        }

        return null;
    }

    public static bool StillHolding(int sid)
    {
        for (var k = 0; k < Bindings.Count; k++)
            if (Bindings[k].Row?.Sid == sid && Bindings[k].State.Charging) return true;
        return false;
    }

    /// <summary>放技能（InitSkill：同步执行技能委托、建起这次施放，再发开始包）；返回是否放出去了。</summary>
    static bool Fire(SkillBinding b, double ratio)
    {
        var sid = b.Row.Sid;
        try
        {
            var pc = HeroCtrlMgr.HeroObj?.PlayerCom;
            var map = pc?.Sid2Id;
            if (map == null || !map.ContainsKey(sid))
            {
                // 逻辑层没把这个技能加给英雄（英雄声明里没有它，或 mod 没在逻辑层启用）
                SkillDiag.Log("skill-not-owned-" + sid, $"skill fire-refused sid={sid} reason=not-owned (Sid2Id has no entry)", 5);
                return false;
            }

            var performId = map[sid];
            CSkillBase skill = null;
            var actNum = 0;
            // 打断与新技能在同一批里结算收枪：旧技能收尾时先不抬枪，新技能接着收着就一直收着（不抬起再放下）
            Present.WeaponBatch(() =>
            {
                ModSkills.InterruptFor(b.Row);         // 可被打断的旧技能先走 Halt 收尾（客户端 SkillHalt 会把 Halt 发给逻辑层）
                pendingCharge[sid] = ratio;
                actNum = SkillManager.GetClientActNum();
                skill = SkillManager.InitSkill(HeroCtrlMgr.HeroID, actNum, sid, performId, true, null, new SkillCusData(), 0, false, 0, false);
            }, "fire" + sid);
            pendingCharge.Remove(sid);
            SkillDiag.Log("skill-init-" + sid, $"skill InitSkill sid={sid} performId={performId} act={actNum} charge={ratio:0.000} result={(skill != null ? "ok" : "null (IsCanUseSkill refused: forbid / Enable / energy)")}", 20);
            if (skill != null)
            {
                lastFire[sid] = Time.time;
                ModCrosshair.OnFire(sid);
                ModeState.OnSkillFired(sid);       // enter 切换技能：先在本地切换（逻辑层的广播随后确认）
            }

            return skill != null;
        }
        catch (Exception e)
        {
            pendingCharge.Remove(sid);
            SkillDiag.Error($"fire sid={sid}", e);
            return false;
        }
    }
}

/// <summary>自绘技能栏：屏幕下方一排格子（位置见配置 SkillBar.*），不碰原版 HUD。</summary>
static class SkillBar
{
    const float Size = 64f, Gap = 10f;
    static Canvas canvas;
    static readonly List<Slot> slots = new();
    static readonly List<ResBar> bars = new();

    sealed class ResBar
    {
        public ResourceRow Row;
        public RectTransform Fill;
        public Image FillImage;
        public Text Label;
        public float Width;
        public string Name;
        public bool WasFull;
    }
    public static float AnchorX = 0.5f, OffsetX = 330f, OffsetY = 110f;

    sealed class Slot
    {
        public SkillBinding B;
        public RectTransform Mask;
        public Text Count, Key, Charges;
        public RectTransform Bar;
        public GameObject BarBack;
    }

    public static void Rebuild()
    {
        try
        {
            if (canvas != null) UiKit.Clear(canvas.transform);
            slots.Clear();
            bars.Clear();
            if (SkillInput.Bindings.Count == 0)
            {
                if (canvas != null) canvas.gameObject.SetActive(false);
                return;
            }

            if (canvas == null) canvas = UiKit.NewOverlayCanvas("gfmod_skillbar", 5);
            var lang = ClientTables.CurrentLanguageCode();
            var shown = SkillInput.Bindings.FindAll(x => x.Row != null && !x.IsExit);       // 只吃掉原版键的绑定（没有技能）与退出键不画
            for (var i = 0; i < shown.Count; i++)
            {
                var b = shown[i];
                var root = UiKit.NewRect(canvas.transform, "slot" + b.Row.Sid, new Vector2(Size, Size), Vector2.zero);
                root.anchorMin = root.anchorMax = new Vector2(AnchorX, 0f);
                root.pivot = new Vector2(0f, 0f);
                root.anchoredPosition = new Vector2(OffsetX + i * (Size + Gap), OffsetY);
                UiKit.NewImage(root, "back", null, new Color(0f, 0f, 0f, 0.55f), new Vector2(Size, Size), Vector2.zero);
                var icon = LoadIcon(b.Row);
                if (icon != null) UiKit.NewImage(root, "icon", icon, Color.white, new Vector2(Size - 8, Size - 8), Vector2.zero);
                else
                {
                    var name = ModSkills.Text(b.Row.Name, lang) ?? b.Row.Sid.ToString();
                    UiKit.NewTmp(root, "glyph", name.Length > 0 ? name.Substring(0, 1) : "?", 34f, new Color(1f, 0.93f, 0.78f), new Vector2(Size, Size), Vector2.zero);
                }

                var mask = UiKit.NewImage(root, "cd", null, new Color(0f, 0f, 0f, 0.6f), new Vector2(Size, Size), Vector2.zero).rectTransform;
                mask.pivot = new Vector2(0.5f, 0f);
                mask.anchoredPosition = new Vector2(0, -Size / 2);
                var count = UiKit.NewText(root, "count", "", 22, Color.white, new Vector2(Size, Size), Vector2.zero);
                var key = UiKit.NewText(root, "key", b.KeyName, 14, new Color(1f, 0.85f, 0.4f), new Vector2(Size - 6, 18), new Vector2(0, Size / 2 - 10), TextAnchor.UpperLeft);
                var barBack = UiKit.NewImage(root, "chargeback", null, new Color(0f, 0f, 0f, 0.6f), new Vector2(Size, 6), new Vector2(0, -Size / 2 - 7));
                var bar = UiKit.NewImage(barBack.transform, "charge", null, new Color(1f, 0.75f, 0.2f, 0.95f), new Vector2(Size, 6), Vector2.zero).rectTransform;
                bar.pivot = new Vector2(0f, 0.5f);
                bar.anchoredPosition = new Vector2(-Size / 2, 0);
                barBack.gameObject.SetActive(false);
                Text charges = null;
                if (b.Row != null && (b.Row.Charges > 1 || SkillInput.MaxCharges(b.Row) > 1))
                    charges = UiKit.NewText(root, "charges", b.Row.Charges.ToString(), 16, new Color(0.6f, 0.95f, 1f), new Vector2(Size - 6, 18), new Vector2(0, -Size / 2 + 10), TextAnchor.LowerRight);
                UiKit.GuardText(key, "skillbar");
                if (charges != null) UiKit.GuardText(charges, "skillbar");
                slots.Add(new Slot { B = b, Mask = mask, Count = count, Key = key, Charges = charges, Bar = bar, BarBack = barBack.gameObject });
            }

            // 资源条：技能格上方，一条一行（形态限定的只在形态内）
            var width = Math.Max(200f, shown.Count * (Size + Gap) - Gap);
            var resList = ResourceState.Shown(HeroWar.Active, ModeState.Current);
            for (var r = 0; r < resList.Count; r++)
            {
                var res = resList[r];
                var root = UiKit.NewRect(canvas.transform, "res_" + res.Id, new Vector2(width, 14), Vector2.zero);
                root.anchorMin = root.anchorMax = new Vector2(AnchorX, 0f);
                root.pivot = new Vector2(0f, 0f);
                root.anchoredPosition = new Vector2(OffsetX, OffsetY + Size + 26 + r * 30);
                UiKit.NewImage(root, "back", null, new Color(0f, 0f, 0f, 0.6f), new Vector2(width, 14), Vector2.zero);
                var fillImg = UiKit.NewImage(root, "fill", null, new Color(0.95f, 0.35f, 0.15f, 0.95f), new Vector2(width, 14), Vector2.zero);
                var fill = fillImg.rectTransform;
                fill.pivot = new Vector2(0f, 0.5f);
                fill.anchoredPosition = new Vector2(-width / 2, 0);
                var name = ModSkills.Text(res.Name, lang) ?? res.Id;
                var label = UiKit.NewText(root, "label", name, 14, Color.white, new Vector2(width, 18), new Vector2(0, 16), TextAnchor.LowerLeft);
                UiKit.GuardText(label, "resource-bar");
                bars.Add(new ResBar { Row = res, Fill = fill, FillImage = fillImg, Label = label, Width = width, Name = name });
            }

            canvas.gameObject.SetActive(false);
        }
        catch (Exception e)
        {
            SkillDiag.Error("skillbar build", e);
        }
    }

    static Sprite LoadIcon(SkillRow row)
    {
        if (string.IsNullOrEmpty(row.Icon) || row.ModDir == null) return null;
        try
        {
            var path = Path.Combine(row.ModDir, row.Icon);
            if (!File.Exists(path)) return null;
            var tex = new Texture2D(2, 2, TextureFormat.RGBA32, false);
            if (!ImageConversion.LoadImage(tex, (Il2CppStructArray<byte>)File.ReadAllBytes(path))) return null;
            return Sprite.Create(tex, new Rect(0, 0, tex.width, tex.height), new Vector2(0.5f, 0.5f), 100f, 0);
        }
        catch (Exception e)
        {
            SkillDiag.Error("icon " + row.Icon, e);
            return null;
        }
    }

    /// <summary>战内 HUD 可见时才显示：有 mod 英雄、没开界面、鼠标锁定在游戏里。</summary>
    public static void Tick()
    {
        if (canvas == null || slots.Count == 0) return;
        var show = HeroWar.Active != null && HeroCtrlMgr.HeroObj != null && !PCWarPanelManager.HadPanelShow() && Cursor.lockState == CursorLockMode.Locked;
        if (canvas.gameObject.activeSelf != show) canvas.gameObject.SetActive(show);
        if (!show) return;
        foreach (var s in slots)
        {
            if (s.B.Row == null) continue;
            double rem;
            double total;
            var maxCharges = SkillInput.MaxCharges(s.B.Row);
            if (maxCharges > 1)
            {
                var clock = SkillInput.Clock(s.B.Row);
                var left = clock.Left(s.B.Row.Cooldown, maxCharges);
                rem = left > 0 ? 0 : clock.Next(s.B.Row.Cooldown);
                total = clock.NextTotal(s.B.Row.Cooldown);
                UiKit.SetText(s.Charges, left.ToString(), "skillbar");
            }
            else
            {
                rem = SkillInput.Remaining(s.B.Row);
                total = SkillInput.Total(s.B.Row);
            }

            var frac = (float)SkillMath.CooldownFraction(rem, total);
            s.Mask.sizeDelta = new Vector2(Size, Size * frac);
            UiKit.SetText(s.Count, SkillMath.CooldownText(rem), "skillbar");
            var charging = s.B.State.Charging;
            if (s.BarBack.activeSelf != charging) s.BarBack.SetActive(charging);
            if (charging) s.Bar.sizeDelta = new Vector2(Size * (float)s.B.State.LastRatio, 6);
        }

        foreach (var b in bars)
        {
            var (v, max) = ResourceState.Get(b.Row.Id);
            if (max <= 0) max = b.Row.Max;
            var frac = max > 0 ? Mathf.Clamp01((float)v / max) : 0f;
            b.Fill.sizeDelta = new Vector2(b.Width * frac, 14);
            var full = max > 0 && v >= max;
            UiKit.SetText(b.Label, full ? $"{b.Name}  {v}/{max}  ★ {SkillMath.ReadyText(ClientTables.CurrentLanguageCode())}" : $"{b.Name}  {v}/{max}", "resource-bar");
            if (full != b.WasFull)
            {
                b.FillImage.color = full ? new Color(1f, 0.85f, 0.2f, 1f) : new Color(0.95f, 0.35f, 0.15f, 0.95f);
                b.WasFull = full;
            }
        }
    }
}
