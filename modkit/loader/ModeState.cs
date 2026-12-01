// 形态（@mode）在客户端的一半：本地英雄当前的形态（逻辑层广播 "gfmod:mode:<id>:<0|1>" 确认，本地放出 enter 切换技能时先切换）、
// 缺省形态（@hero(default_mode=)，常驻形态）在客户端自己的生命周期点确定性地进入（出生视图建好 / 换关 / 复活，见文件末尾的补丁），不等逻辑层的广播、
// 形态内的客户端禁止（ForbidManager.AddOPForbid，每帧补加：死亡 / 复活 / 离开战斗时游戏会 ClearAll）、进出形态的表现（收枪 / 抬枪等），
// 以及原版输入入口的拦截（InputGate：开火、右键、E、Q、Shift、F、R、切枪各自的入口前缀，见 ModeLogic 的说明）。日志关键字 GFDIAG mode。
using System;
using System.Collections.Generic;
using HarmonyLib;
using UnityEngine;

namespace GFMod.Loader;

static class ModeState
{
    const string ForbidKey = "gfmod.mode";
    public static string Current;
    static ModeRow currentRow;
    static Il2CppSystem.Collections.Generic.List<int> forbidList;
    static Dictionary<string, ModeRow> rows;
    /// <summary>形态的 enter 表现里收了枪（形态内切枪推迟举枪用，StanceWeapon）。技能自己的 weapon_up 在形态期间不抬枪由收枪的持有者计数决定（PresentOwners.Holster）。</summary>
    public static bool Holstered;
    /// <summary>这一次形态（进入到退出）：形态 enter 时间线的 fov（until=exit）与收枪的持有者。</summary>
    static ModeToken token;

    public static ModeRow Row(string id)
    {
        if (rows == null)
        {
            rows = new Dictionary<string, ModeRow>(StringComparer.Ordinal);
            if (Plugin.Active)
                foreach (var mod in Plugin.Scan.Mods)
                foreach (var m in mod.ModeRows)
                    rows[m.Id] = m;
        }

        return id != null && rows.TryGetValue(id, out var r) ? r : null;
    }

    static ModeRow ModeOfEnter(int sid)
    {
        var hero = HeroWar.Active;
        if (hero == null) return null;
        foreach (var id in hero.Modes)
        {
            var r = Row(id);
            if (r != null && r.Enter == sid) return r;
        }

        return null;
    }

    public static void Set(string id, string why)
    {
        if (id == Current) return;
        try
        {
            if (Current != null) OnExit(why);
            Current = id;
            currentRow = Row(id);
            if (currentRow != null) OnEnter();
            ModCrosshair.Refresh(why);          // 形态准星：进入时隐藏原版准星、退出（含死亡 / 复活 / 换关）时还原
            SkillDiag.Log($"mode-set-{id ?? "-"}-{why}", $"mode state={id ?? "-"} why={why} hero={HeroWar.Active?.Sid}", 40);
        }
        catch (Exception e)
        {
            SkillDiag.Error("mode set " + id, e);
        }
    }

    /// <summary>本地放出了 enter 切换技能：先在本地切换，逻辑层随后广播确认（不一致时以逻辑层为准）。</summary>
    public static void OnSkillFired(int sid)
    {
        var m = ModeOfEnter(sid);
        if (m == null) return;
        Set(ModeLogic.Toggle(Current, m.Id, HeroWar.Active?.DefaultMode), "predict");
    }

    /// <summary>
    ///     生命周期点上进入本地英雄的缺省形态（没有就什么都不做）。已在这个形态里时 Set 直接返回（不重跑进入步骤），所以逻辑层随后的广播是幂等的。
    /// </summary>
    public static void EnterDefault(string why)
    {
        var id = HeroWar.Active?.DefaultMode;
        if (id == null) return;
        var obj = HeroCtrlMgr.HeroObj;
        var skip = ModeLogic.DefaultSkip(id, obj != null, obj != null && obj.playerProp != null && obj.playerProp.Dead != 0);
        // 实机判据：每个生命周期点一行，看先后与当时技能手 / 武器视图在不在
        SkillDiag.Log($"mode-default-{why}-{skip ?? "enter"}", $"mode default id={id} why={why} {(skip == null ? "enter" : "skip=" + skip)} current={Current ?? "-"} " +
                                                                 $"hand={(HeroHandSkinCtrl.HeroHandTrans != null)} motion={(CharacterMotionManager.heroMotionCtrl != null)}", 40);
        if (skip == null) Set(id, why);
    }

    /// <summary>
    ///     本地英雄的视图重建了（出生视图 OC1stPlayer.BornView 做完：技能手由之前的 SetHeroCtrl 建好，武器刚建好并拔出）：缺省形态从头进入一次
    ///     （先按"视图已重建"退出、清掉收枪的持有者，再进入：收枪、技能手切到形态待机）。没有缺省形态的英雄不动（切换式形态的退出时点不变）。
    /// </summary>
    public static void Rearm(string why)
    {
        if (HeroWar.Active?.DefaultMode == null) return;
        Clear(why);
        EnterDefault(why);
    }

    /// <summary>逻辑层的广播：obj 是哪个英雄（只认本地英雄的；队友的只记日志）。</summary>
    public static void OnSync(int obj, string id, bool on)
    {
        if (obj != HeroCtrlMgr.HeroID)
        {
            SkillDiag.Log($"mode-other-{obj}-{id}-{on}", $"mode other-hero obj={obj} id={id} on={on}", 10);
            return;
        }

        if (ModeLogic.Sync(Current, id, on, HeroWar.Active?.DefaultMode, out var target)) Set(target, "server");
        else if (!on && Current == id) SkillDiag.Log($"mode-sync-keep-{id}", $"mode sync-keep id={id} (default mode: exit follows the client lifecycle, not the broadcast)", 20);
    }

    static void OnEnter()
    {
        forbidList = new Il2CppSystem.Collections.Generic.List<int>();
        foreach (var t in ModeLogic.ForbidTypes(currentRow)) forbidList.Add(t);
        try
        {
            HeroAttackCtrl.ReleaseFire();       // 停掉正在按住的连射
            HeroAttackCtrl.CancelAllSight();    // 退出开镜
        }
        catch (Exception e)
        {
            SkillDiag.Error("mode enter release", e);
        }

        Holstered = false;
        StanceWeapon.Reset();
        token = new ModeToken(currentRow.Id);
        Steps("enter");
        ApplyForbid();
        SkillDiag.Log("mode-enter-" + currentRow.Id, $"mode enter id={currentRow.Id} forbid=[{string.Join(",", ModeLogic.ForbidTypes(currentRow))}] holstered={Holstered}", 20);
    }

    static void OnExit(string why)
    {
        try { ForbidManager.DelOPForbid(HeroCtrlMgr.HeroID, ForbidKey); }
        catch (Exception e) { SkillDiag.Error("mode unforbid", e); }
        var row = currentRow;
        currentRow = null;
        forbidList = null;
        var redo = StanceWeapon.TakeOnExit(why);       // 形态内切过枪：退出时补做切枪动作（拔出切到的那把），代替 weapon_up
        if (row != null)
        {
            var saved = currentRow;
            currentRow = row;
            Steps("exit", redo != null);
            currentRow = saved;
        }

        if (redo is { } r) StanceWeapon.Redo(r, row, why);
        if (token != null)
        {
            Present.FovEnd(token, "mode-exit");                         // 形态 enter 里 until=exit（缺省）的视野偏移
            PresentOwners.Holster.Forget(token, raised: redo != null);   // 形态不再收着枪（exit 没写 weapon_up 时枪保持收着，由之后的 weapon_up 抬）
            token.Close();
            token = null;
        }

        Holstered = false;
        SkillDiag.Log("mode-exit-" + row?.Id + "-" + why, $"mode exit id={row?.Id} why={why}", 20);
    }

    static void ApplyForbid()
    {
        if (forbidList == null || forbidList.Count == 0) return;
        try { ForbidManager.AddOPForbid(HeroCtrlMgr.HeroID, ForbidKey, forbidList); }     // 同一个 key 已有就直接返回
        catch (Exception e) { SkillDiag.Error("mode forbid", e); }
    }

    /// <summary>形态的进出表现：没有技能对象，只做不需要技能对象的步骤（收枪 / 抬枪直接调 HeroMotionCtrl，FOV、顿帧、起跳）。skipWeaponUp：退出时补做切枪（它本身拔枪）。</summary>
    static void Steps(string ev, bool skipWeaponUp = false)
    {
        var handStep = false;
        var owner = HandAnim.NewMode(ev);           // 形态进出换底：之前开始的施放 / 按住让路（它们之后的收尾不再盖掉形态的动作）
        HandAnim.Rebase(owner);
        if (currentRow != null && currentRow.Show.TryGetValue(ev, out var list))
            foreach (var st in list)
            {
                if (skipWeaponUp && st.Do == "weapon_up")
                {
                    SkillDiag.Log("mode-step-skip-weapon-up", $"mode step-skip do=weapon_up at=mode-{ev} (switched weapon is pulled out instead)", 10);
                    continue;
                }

                var delay = (float)st.Delay;
                var group = token;
                var timeline = ev == "enter" ? FovUntil.ModeEnter : FovUntil.Close;
                if (delay > 0) SkillTicker.Later(delay, () => StepRunner.DoStatic(st, "mode-" + ev, owner, false, group, timeline));
                else StepRunner.DoStatic(st, "mode-" + ev, owner, false, group, timeline);
                if (ev == "enter" && st.Do == "weapon_down") Holstered = true;
                if (st.Do == "hand_anim") handStep = true;
            }

        // 形态的进出没写 hand_anim：技能手直接切到形态待机 / 缺省状态（自带技能手的英雄才有效果）
        if (!handStep && currentRow != null)
        {
            var m = HeroWar.Active?.Model;
            var target = ev == "enter" ? m?.HandFormIdle : m?.HandDefault;
            if (target != null) HandAnim.Play(target, 0.15f, "mode-" + ev + "-auto", owner);
        }
    }

    public static void Tick()
    {
        if (currentRow == null) return;
        ApplyForbid();
    }

    public static void Clear(string why)
    {
        Set(null, why);
        HandAnim.Reset(why);         // 死亡 / 复活 / 换关：技能手回到缺省状态（不淡入）
        if (ModeLogic.ViewRebuilt(why)) PresentOwners.Holster.Reset();     // 游戏重建武器视图 / 英雄视图已拆：收枪的持有者清空（不抬）
    }
}

/// <summary>不依赖技能对象的表现步骤（形态进出、技能的 hold 时间线、收尾的 halt / cancel 时间线用）。</summary>
static class StepRunner
{
    static double N(SkillStep st, string name, double fallback) => st.Num.TryGetValue(name, out var v) ? v : fallback;

    /// <summary>
    ///     收尾时间线（mod 写的 halt / cancel）：mod 接管收尾，平台不复位技能手；空列表什么都不做。步骤按 delay 延后，
    ///     里面的 hand_anim 是收尾步骤（owner 开始以来有更新的拥有者接手了就跳过，HandAnim.Play closing）。
    /// </summary>
    public static void Close(List<SkillStep> steps, string where, HandOwner owner)
    {
        HandAnim.CloseByMod(where, owner, steps.Count);
        foreach (var st in steps)
        {
            var delay = (float)st.Delay;
            if (delay > 0) SkillTicker.Later(delay, () => DoStatic(st, where, owner, true));
            else DoStatic(st, where, owner, true);
        }
    }

    /// <summary>
    ///     hand：这一步切的技能手状态归谁；closing：收尾步骤（见 HandAnim.Play）。group：fov / 收枪的持有者分组（一次按住 / 一次形态；收尾时间线没有分组）；
    ///     timeline：fov 的 until 按哪条时间线取（FovUntil.Hold / ModeEnter / Close）。
    /// </summary>
    public static void DoStatic(SkillStep st, string where, HandOwner hand, bool closing = false, object group = null, string timeline = FovUntil.Close)
    {
        try
        {
            var ctrl = CharacterMotionManager.heroMotionCtrl;
            switch (st.Do)
            {
                case "weapon_down":
                    if (Present.WeaponDown(group, where)) ctrl?.AllDown_MianWeapon((float)N(st, "time", 0.1));
                    break;
                case "weapon_up":
                    if (Present.WeaponUp(group, N(st, "time", 0.2), where)) ctrl?.AllUp_MianWeapon((float)N(st, "time", 0.2));
                    break;
                case "fov":
                    Present.FovStep(st, where, group, timeline, closing);      // 形态 enter：until=exit 缺省；按住：release 缺省；收尾 / 形态 exit：秒数
                    break;
                case "hand_anim":
                    HandAnim.Play(st.Str.TryGetValue("state", out var hs) ? hs : "", (float)N(st, "fade", 0.08), where, hand, closing, st.Optional);
                    break;
                case "hitstop":
                    SkillDiag.Log("mode-step-skip-hitstop", $"mode step-skip do=hitstop at={where} (needs a skill object)", 3);
                    return;
                default:
                    SkillDiag.Log("mode-step-skip-" + st.Do, $"mode step-skip do={st.Do} at={where} (needs a skill object)", 3);
                    return;
            }

            SkillDiag.Log($"mode-step-{where}-{st.Do}", $"mode step at={where} do={st.Do}", 5);
        }
        catch (Exception e)
        {
            SkillDiag.Error($"mode step {st.Do}", e);
        }
    }
}

/// <summary>
///     原版输入入口的拦截（前缀返回 false = 这一下不交给原版）。决定由 SkillInput 在本帧 Update（早于原版的 LateUpdate 分发）按下时定好，up 沿用同一个决定；
///     没收到本帧决定（例如这个动作此刻没有 mod 绑定）时，按形态的 forbid 判断。
/// </summary>
static class InputGate
{
    static readonly Dictionary<string, PressDecision> press = new(StringComparer.Ordinal);

    public static void Clear() => press.Clear();

    public static void SetPress(string action, PressDecision d) => press[action] = d;

    static bool Decide(string action, bool isUp)
    {
        // 从零的英雄没有原版 E / Q / 单位技能的输入对象（OCPlayerBase 的 PlayerSkillAttInfo / ThrowAttInfo / PlayerUnitSkillInfo 为空），原版入口一律不进
        if ((action == "active" || action == "grenade" || action == "unit") && HeroScratch.LocalActive)
        {
            HeroScratch.Diag("gate-" + action, $"vanilla {action} {(isUp ? "up" : "down")} blocked (hero has no original input object)", 3);
            if (isUp) press.Remove(action);
            return false;
        }

        if (!SkillInput.Overriding) return true;
        bool allow;
        string src;
        if (press.TryGetValue(action, out var d))
        {
            allow = d == PressDecision.Vanilla;
            src = "press:" + d;
            if (isUp) press.Remove(action);
        }
        else
        {
            var b = SkillInput.BindingFor(action);
            if (b != null)
            {
                var can = SkillInput.CanFire(b, out _);
                allow = ModeLogic.Decide(b.Bind, b.IsExit, can, b.IsExit && SkillInput.HasInteractTarget()) == PressDecision.Vanilla;
                src = "bind";
            }
            else
            {
                var sec = action == "secondary" ? SecondaryKind.Current() : null;      // 右键按当前武器是开镜还是武器技能分别查 aim / weapon_skill
                allow = ModeLogic.VanillaAllowed(action, ModeState.Row(ModeState.Current), sec);
                src = sec != null ? "mode:" + sec : "mode";
            }
        }

        var label = action == "active" ? "career" : action == "grenade" ? "throw" : action;      // E 位是原版的职业技（career），Q 位是投掷（throw）
        if (!allow) SkillDiag.Log($"mode-gate-{action}-{isUp}-{src}", $"mode gate action={label} {(isUp ? "up" : "down")} blocked by={src} mode={ModeState.Current ?? "-"}", 20);
        return allow;
    }

    public static bool Down(string action)
    {
        try { return Decide(action, false); }
        catch (Exception e) { SkillDiag.Error("gate " + action, e); return true; }
    }

    public static bool Up(string action)
    {
        try { return Decide(action, true); }
        catch (Exception e) { SkillDiag.Error("gate up " + action, e); return true; }
    }
}

[HarmonyPatch(typeof(WeaponShotBaseLogic), nameof(WeaponShotBaseLogic.OnFire))]
static class GateFireDown { static bool Prefix() => InputGate.Down("fire"); }

[HarmonyPatch(typeof(WeaponShotBaseLogic), nameof(WeaponShotBaseLogic.OnEndFire))]
static class GateFireUp { static bool Prefix() => InputGate.Up("fire"); }

[HarmonyPatch(typeof(WeaponShotBaseLogic), nameof(WeaponShotBaseLogic.OnSecondaryDown))]
static class GateSecondaryDown { static bool Prefix() => InputGate.Down("secondary"); }

[HarmonyPatch(typeof(WeaponShotBaseLogic), nameof(WeaponShotBaseLogic.OnSecondaryUp))]
static class GateSecondaryUp { static bool Prefix() => InputGate.Up("secondary"); }

[HarmonyPatch(typeof(PCWarPanelManager), nameof(PCWarPanelManager.OnStartActiveSkills))]
static class GateActiveDown { static bool Prefix() => InputGate.Down("active"); }

[HarmonyPatch(typeof(PCWarPanelManager), nameof(PCWarPanelManager.OnButtonUpActiveSkills))]
static class GateActiveUp { static bool Prefix() => InputGate.Up("active"); }

[HarmonyPatch(typeof(PCWarPanelManager), nameof(PCWarPanelManager.OnThrowGrenadeDown))]
static class GateGrenadeDown { static bool Prefix() => InputGate.Down("grenade"); }

[HarmonyPatch(typeof(PCWarPanelManager), nameof(PCWarPanelManager.OnThrowGrenadeUP))]
static class GateGrenadeUp { static bool Prefix() => InputGate.Up("grenade"); }

[HarmonyPatch(typeof(PCWarPanelManager), nameof(PCWarPanelManager.OnStartUnitSkills))]
static class GateUnitDown { static bool Prefix() => InputGate.Down("unit"); }

[HarmonyPatch(typeof(PCWarPanelManager), nameof(PCWarPanelManager.OnEndUnitSkills))]
static class GateUnitUp { static bool Prefix() => InputGate.Up("unit"); }

[HarmonyPatch(typeof(TriggerManager), nameof(TriggerManager.OPDown))]
static class GateInteractDown { static bool Prefix() => InputGate.Down("interact"); }

[HarmonyPatch(typeof(TriggerManager), nameof(TriggerManager.OPUp))]
static class GateInteractUp { static bool Prefix() => InputGate.Up("interact"); }

[HarmonyPatch(typeof(UIScript.PCWP_Hotkey_logic), nameof(UIScript.PCWP_Hotkey_logic.FillBulletSkill))]
static class GateReload { static bool Prefix() => InputGate.Up("reload"); }

[HarmonyPatch(typeof(HeroAttackCtrl), nameof(HeroAttackCtrl.OnSwitchWeapon), new[] { typeof(int), typeof(bool) })]
static class GateSwitchWeapon { static bool Prefix() => InputGate.Up("switch"); }

/// <summary>形态内切枪（见 SkillModel.cs 的 StanceSwitchState）：推迟原版的切枪动作，退出形态时补做；切完在形态准星下方短暂显示武器名与图标。日志 GFDIAG mode switch-weapon …</summary>
static class StanceWeapon
{
    static readonly StanceSwitchState state = new();
    public static bool InPropChange;

    public static void Reset() => state.Reset();

    public static (int Id, int Pos, int Shape)? TakeOnExit(string why) => state.TakeOnExit(why);

    /// <summary>HeroMotionCtrl.SetCurWeapon / SwitchCurWeapon 的前缀：返回 false = 这一次不播（推迟）。</summary>
    public static bool Allow(string via, int id, int pos, int shape)
    {
        try
        {
            if (!state.Defer(InPropChange, ModeState.Current, ModeState.Holstered, id, pos, shape)) return true;
            SkillDiag.Log($"mode-switch-defer-{via}", $"mode switch-weapon deferred via={via} weapon={id} pos={pos} shape={shape} mode={ModeState.Current} (kept holstered)", 40);
            return false;
        }
        catch (Exception e)
        {
            SkillDiag.Error("switch-weapon defer", e);
            return true;
        }
    }

    /// <summary>退出形态时补做：forceSet 的 SetCurWeapon（放下 / 隐藏旧枪、拔出切到的那把），拔枪时长取形态 exit 里 weapon_up 的 time（没有用 0.25 秒）。</summary>
    public static void Redo((int Id, int Pos, int Shape) r, ModeRow row, string why)
    {
        try
        {
            var up = 0.25;
            if (row != null && row.Show.TryGetValue("exit", out var list))
                foreach (var st in list)
                    if (st.Do == "weapon_up" && st.Num.TryGetValue("time", out var t)) up = t;
            CharacterMotionManager.heroMotionCtrl?.SetCurWeapon(r.Id, r.Pos, r.Shape, 0.05f, (float)Math.Max(0.05, up), true);
            SkillDiag.Log($"mode-switch-redo-{why}", $"mode switch-weapon redo weapon={r.Id} pos={r.Pos} shape={r.Shape} pull={up:0.00}s why={why}", 40);
        }
        catch (Exception e)
        {
            SkillDiag.Error("switch-weapon redo", e);
        }
    }

    /// <summary>属性同步的切枪做完（OC1stPlayer.PropCurWeaponChange 之后）：形态内在准星下方提示切到的武器。</summary>
    public static void Switched(OC1stPlayer p)
    {
        try
        {
            if (ModeState.Current == null || p == null) return;
            var sid = p.CurWeaponSID;
            var itemId = p.CurWeaponID;
            SkillDiag.Log($"mode-switch-done-{sid}", $"mode switch-weapon done weapon={itemId} sid={sid} mode={ModeState.Current} deferred={state.Pending != null}", 40);
            ModCrosshair.ShowWeapon(sid, itemId);
        }
        catch (Exception e)
        {
            SkillDiag.Error("switch-weapon done", e);
        }
    }
}

[HarmonyPatch(typeof(OC1stPlayer), nameof(OC1stPlayer.PropCurWeaponChange))]
static class StanceWeaponProp
{
    static void Prefix() => StanceWeapon.InPropChange = true;

    static void Postfix(OC1stPlayer __instance)
    {
        StanceWeapon.InPropChange = false;
        StanceWeapon.Switched(__instance);
    }

    static Exception Finalizer(Exception __exception)
    {
        StanceWeapon.InPropChange = false;
        return __exception;
    }
}

[HarmonyPatch(typeof(HeroMotionCtrl), nameof(HeroMotionCtrl.SetCurWeapon), new[] { typeof(int), typeof(int), typeof(int), typeof(float), typeof(float), typeof(bool) })]
static class StanceWeaponSet { static bool Prefix(int __0, int __1, int __2) => StanceWeapon.Allow("set", __0, __1, __2); }

[HarmonyPatch(typeof(HeroMotionCtrl), nameof(HeroMotionCtrl.SwitchCurWeapon), new[] { typeof(int), typeof(int), typeof(int) })]
static class StanceWeaponSwitch { static bool Prefix(int __0, int __1, int __2) => StanceWeapon.Allow("switch", __0, __1, __2); }

// 死亡 / 复活 / 换关 / 离开战斗：本地退出形态（逻辑层自己也在死亡、离开场景时退出）。
// 有缺省形态的英雄在复活 / 换关的同一个点上紧接着重新进入，并在出生视图建好时从头进入（下面的 ModeOnBorn）——
// 三个点各自"先退出再进入"，所以不管它们之间、它们与逻辑层广播之间谁先谁后，最后一个点之后都处在缺省形态里且进入步骤是对着当时的视图跑的。
[HarmonyPatch(typeof(HeroCtrlMgr), nameof(HeroCtrlMgr.BeKillView), new[] { typeof(int) })]
static class ModeOnDie { static void Postfix() => ModeState.Clear("die"); }

[HarmonyPatch(typeof(HeroCtrlMgr), nameof(HeroCtrlMgr.RelifeViewStart), new[] { typeof(Il2CppInterop.Runtime.InteropTypes.Arrays.Il2CppReferenceArray<Il2CppSystem.Object>) })]
static class ModeOnRelife
{
    static void Postfix()
    {
        ModeState.Clear("relife");
        ModeState.EnterDefault("relife");
    }
}

[HarmonyPatch(typeof(HeroCtrlMgr), nameof(HeroCtrlMgr.WarLevelLoadOKView))]
static class ModeOnLevel
{
    static void Postfix()
    {
        ModeState.Clear("level");
        ModeState.EnterDefault("level");
    }
}

// 本地英雄的出生视图（进局 / 换关重建英雄）：s2cnetaddobject.MakeHeroAddPacket 0x1806bbd10 对本机英雄先 MainManager.InitHero（0x1806bc324 -> HeroCtrlMgr.SetHeroCtrl：
// HeroWar.Begin 定下本局英雄、HeroHandSkinCtrl.StartHero 建技能手、CharacterMotionManager.StartHero），再 NewPlayerObject.BornView（0x1806bc0ef，同一次调用里同步执行）
// -> OC1stPlayer.BornView 0x180e236a0：PropDescChange 建武器、HeroMotionCtrl.SwitchCurWeapon 拔出当前武器。所以这个后置点上技能手与武器视图都已建好，
// 形态进入步骤的 weapon_down / hand_anim 可以直接做；BornView 里的 SwitchCurWeapon 不在属性同步里（StanceWeapon 不推迟它），枪先被拔出、随即由进入步骤收起。
[HarmonyPatch(typeof(OC1stPlayer), nameof(OC1stPlayer.BornView))]
static class ModeOnBorn { static void Postfix() => ModeState.Rearm("born"); }

/// <summary>
///     原版 E / Q 的 HUD：mod 英雄没有原版 E / Q（输入对象为空），一律隐藏，换成 mod 技能栏。
///     E 组是 HeroCtrlMgr.heroSkillTran（PC_Panel_war/hero_skill_1），Q 组是 PC_Panel_war/lay_skill/lay_grenade/button_grenade（只关按钮、保留槽位，排版不动）。
///     原版没有代码会重新打开它们（面板动画只写 localPosition）；面板每局重建，所以每帧检查一次。不是 mod 英雄时还原。
/// </summary>
static class HudHide
{
    const string QPath = "lay_skill/lay_grenade/button_grenade";
    static Transform hiddenE, hiddenQ;
    static bool errorLogged;

    public static void Tick(HeroRow hero)
    {
        try
        {
            var inWar = hero != null && HeroCtrlMgr.HeroObj != null;
            if (inWar)
            {
                var t = HeroCtrlMgr.heroSkillTran;
                if (t != null && t.gameObject.activeSelf)
                {
                    t.gameObject.SetActive(false);
                    hiddenE = t;
                    SkillDiag.Log("hud-hide-e", $"mode hud-hide E (hero_skill_1) hero={hero.Sid}", 10);
                }
            }
            else Restore(ref hiddenE, "E");

            if (inWar)
            {
                var panel = WarPanelManager.instance?.warPanelInstance;
                var q = panel != null ? panel.transform.Find(QPath) : null;
                if (q != null && q.gameObject.activeSelf)
                {
                    q.gameObject.SetActive(false);
                    hiddenQ = q;
                    SkillDiag.Log("hud-hide-q", $"mode hud-hide Q ({QPath}) hero={hero.Sid}", 10);
                }
            }
            else Restore(ref hiddenQ, "Q");
        }
        catch (Exception e)
        {
            if (errorLogged) return;
            errorLogged = true;
            SkillDiag.Error("hud hide", e);
        }
    }

    static void Restore(ref Transform t, string which)
    {
        if (t == null) return;
        try
        {
            t.gameObject.SetActive(true);
            SkillDiag.Log("hud-restore-" + which, $"mode hud-restore {which}", 10);
        }
        catch { }

        t = null;
    }
}
