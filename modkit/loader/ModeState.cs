// 形态（@mode）在客户端的一半：本地英雄当前的形态（逻辑层广播 "gfmod:mode:<id>:<0|1>" 确认，本地放出 enter 切换技能时先切换）、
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
    /// <summary>形态的 enter 表现里收了枪：形态期间技能自己的 weapon_up 不执行（不然放一个技能就把枪抬起来了）。</summary>
    public static bool Holstered;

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
        Set(Current == m.Id ? null : m.Id, "predict");
    }

    /// <summary>逻辑层的广播：obj 是哪个英雄（只认本地英雄的；队友的只记日志）。</summary>
    public static void OnSync(int obj, string id, bool on)
    {
        if (obj != HeroCtrlMgr.HeroID)
        {
            SkillDiag.Log($"mode-other-{obj}-{id}-{on}", $"mode other-hero obj={obj} id={id} on={on}", 10);
            return;
        }

        if (on) Set(id, "server");
        else if (Current == id) Set(null, "server");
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
        if (row != null)
        {
            var saved = currentRow;
            currentRow = row;
            Steps("exit");
            currentRow = saved;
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

    /// <summary>形态的进出表现：没有技能对象，只做不需要技能对象的步骤（收枪 / 抬枪直接调 HeroMotionCtrl，FOV、顿帧、起跳）。</summary>
    static void Steps(string ev)
    {
        var hand = false;
        if (currentRow != null && currentRow.Show.TryGetValue(ev, out var list))
            foreach (var st in list)
            {
                var delay = (float)st.Delay;
                if (delay > 0) SkillTicker.Later(delay, () => StepRunner.DoStatic(st, "mode-" + ev));
                else StepRunner.DoStatic(st, "mode-" + ev);
                if (ev == "enter" && st.Do == "weapon_down") Holstered = true;
                if (st.Do == "hand_anim") hand = true;
            }

        // 形态的进出没写 hand_anim：技能手直接切到形态待机 / 缺省状态（自带技能手的英雄才有效果）
        if (!hand && currentRow != null)
        {
            var m = HeroWar.Active?.Model;
            var target = ev == "enter" ? m?.HandFormIdle : m?.HandDefault;
            if (target != null) HandAnim.Play(target, 0.15f, "mode-" + ev + "-auto");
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
    }
}

/// <summary>不依赖技能对象的表现步骤（形态进出用）。</summary>
static class StepRunner
{
    static double N(SkillStep st, string name, double fallback) => st.Num.TryGetValue(name, out var v) ? v : fallback;

    public static void DoStatic(SkillStep st, string where)
    {
        try
        {
            var ctrl = CharacterMotionManager.heroMotionCtrl;
            switch (st.Do)
            {
                case "weapon_down":
                    ctrl?.AllDown_MianWeapon((float)N(st, "time", 0.1));
                    break;
                case "weapon_up":
                    ctrl?.AllUp_MianWeapon((float)N(st, "time", 0.2));
                    break;
                case "fov":
                    FovTween.To((float)N(st, "delta", 8), (float)N(st, "time", 0.1));
                    var back = (float)N(st, "back", 0);
                    SkillTicker.Later((float)N(st, "time", 0.1) + (back > 0 ? back : 0.3f), () => FovTween.Release(0.15f));
                    break;
                case "hand_anim":
                    HandAnim.Play(st.Str.TryGetValue("state", out var hs) ? hs : "", (float)N(st, "fade", 0.08), where);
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
                allow = ModeLogic.VanillaAllowed(action, ModeState.Row(ModeState.Current));
                src = "mode";
            }
        }

        var label = action == "active" ? "career" : action == "grenade" ? "throw" : action;      // E 位是外壳的职业技（career），Q 位是投掷（throw）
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

// 死亡 / 复活 / 换关 / 离开战斗：本地退出形态（逻辑层自己也在死亡、离开场景时退出）
[HarmonyPatch(typeof(HeroCtrlMgr), nameof(HeroCtrlMgr.BeKillView), new[] { typeof(int) })]
static class ModeOnDie { static void Postfix() => ModeState.Clear("die"); }

[HarmonyPatch(typeof(HeroCtrlMgr), nameof(HeroCtrlMgr.RelifeViewStart), new[] { typeof(Il2CppInterop.Runtime.InteropTypes.Arrays.Il2CppReferenceArray<Il2CppSystem.Object>) })]
static class ModeOnRelife { static void Postfix() => ModeState.Clear("relife"); }

[HarmonyPatch(typeof(HeroCtrlMgr), nameof(HeroCtrlMgr.WarLevelLoadOKView))]
static class ModeOnLevel { static void Postfix() => ModeState.Clear("level"); }

/// <summary>
///     原版 E / Q 的 HUD：英雄（形态外的按键覆盖或任一形态的按键表 / 退出键）占用了 E / Q 时隐藏，换成 mod 技能栏。
///     E 组是 HeroCtrlMgr.heroSkillTran（PC_Panel_war/hero_skill_1），Q 组是 PC_Panel_war/lay_skill/lay_grenade/button_grenade（只关按钮、保留槽位，排版不动）。
///     原版没有代码会重新打开它们（面板动画只写 localPosition）；面板每局重建，所以每帧检查一次。不是这个英雄时还原。
/// </summary>
static class HudHide
{
    const string QPath = "lay_skill/lay_grenade/button_grenade";
    static Transform hiddenE, hiddenQ;
    static bool errorLogged;

    static bool Uses(HeroRow hero, string key)
    {
        if (hero.Scratch) return true;                  // 从零的英雄没有原版 E / Q（输入对象为空），原版 HUD 一律隐藏
        if (hero.Keys.ContainsKey(key)) return true;
        foreach (var m in hero.Modes)
        {
            var r = ModeState.Row(m);
            if (r != null && (r.Keys.ContainsKey(key) || r.ExitKey == key)) return true;
        }

        return false;
    }

    public static void Tick(HeroRow hero)
    {
        try
        {
            var inWar = hero != null && HeroCtrlMgr.HeroObj != null;
            if (inWar && Uses(hero, "E"))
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

            if (inWar && Uses(hero, "Q"))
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

/// <summary>
///     外壳英雄原版 E / Q（输入位 PlayerSkillAttInfo / ThrowAttInfo 上的技能，太子是 1302 / 1410）的保底拦截：英雄声明 keys 占了这个键，
///     或者正处在形态里（形态内 E / Q 总归 mod）时，客户端发起这个技能（SkillManager.InitSkill）直接返回 null——与 IsCanUseSkill 拒绝时同一个结果。
///     原版按键入口已经由 InputGate 按本次按下的决定拦着；这里兜住别的入口（手部状态机缓存的按键操作在 FireHS.Exit / NormalHS.op 里补发等）。
///     逻辑层另有一道（_hero.shell_blocked：cl_war.UsePerform 拒绝）。
/// </summary>
static class ShellGate
{
    public static string BlockedKey(int sid)
    {
        var hero = HeroWar.Active;
        if (hero == null) return null;
        var p = HeroCtrlMgr.HeroObj?.PlayerCom;
        if (p == null) return null;
        var inMode = hero.Modes.Count > 0 && ModeState.Current != null;
        var e = p.PlayerSkillAttInfo;
        if (e != null && e.PerformSID == sid && (hero.Keys.ContainsKey("E") || inMode)) return "E";
        var q = p.ThrowAttInfo;
        if (q != null && q.PerformSID == sid && (hero.Keys.ContainsKey("Q") || inMode)) return "Q";
        return null;
    }
}

[HarmonyPatch(typeof(SkillBolt.SkillManager), nameof(SkillBolt.SkillManager.InitSkill))]
static class ShellSkillInitGate
{
    static bool Prefix(int __2, ref SkillBolt.CSkillBase __result)
    {
        string key;
        try { key = ShellGate.BlockedKey(__2); }
        catch { key = null; }
        if (key == null) return true;
        __result = null;
        SkillDiag.Log($"mode-gate-career-{__2}", $"mode gate action={(key == "E" ? "career" : "throw")} down blocked sid={__2} key={key} via=InitSkill mode={ModeState.Current ?? "-"}", 20);
        return false;
    }
}
