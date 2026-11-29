// 从零英雄没有原版 E / Q / 单位技能：OCPlayerBase 的 PlayerSkillAttInfo（+0x98）/ PlayerUnitSkillInfo（+0xA0）/ ThrowAttInfo（+0xA8）等输入位整局为空。
// 客户端里不判空就用这些输入位的函数（IDA 全量扫描的结论，清单与依据见 modkit/docs/hero_from_scratch.md「E/Q 输入位为空」）按两种办法处理：
//
// 1. 输入位作用域（NullSlots）：函数执行期间，本地英雄为空的输入位临时填一个惰性的 AttackSkillBase（基类：OnBreakPower / BreakSkillByOtherWay / OnDown
//    都返回 false，EndFire / OnUp 什么也不做，PerformID / PerformSID / BulletSID 都是 0；构造只建两个字典，不注册事件、不建 UI），返回后还原成空。
//    原函数照原逻辑走完，只是"这个位上没有技能"。OCPlayerBase.Destroy 同样处理（基类 Destroy 安全）。
// 2. 英雄 HUD 的"有没有英雄"开关：原版 E 组 / 投掷组 HUD 的 RefreshHasHero 对这个英雄一律当作"没有英雄"（bHasHero = false），不注册按 E / Q 技能号的事件。
//    这两个是 Hero_Change 事件的监听者：事件分发没有 try/catch，监听者抛错会中断 HeroCtrlMgr.SetHeroCtrl 的后半段。
//
// 所有补丁都带 Finalizer：对从零英雄，原函数里仍有异常就记 GFDIAG hero-scratch guard-error 并吞掉（不让它抛回事件分发 / 换弹 / 切枪流程）。
// 原版 E / Q / 单位技能的按键入口（PCWarPanelManager 那一层）由 InputGate 对这个英雄一律拦下。
using System;
using System.Collections.Generic;
using System.Reflection;
using HarmonyLib;

namespace GFMod.Loader;

static class NullSlots
{
    public sealed class State
    {
        public readonly List<(OCPlayerBase P, int Slot)> Filled = new();
    }

    // 输入位编号：E / U / Q / Qd / 药 / 切枪 / 救援 / 观战（与 OCPlayerBase 的字段一一对应）
    const int E = 0, U = 1, Q = 2, Qd = 3, Drug = 4, Switch = 5, Help = 6, Spectate = 7;
    public static readonly int[] Combat = { E, U, Q };
    public static readonly int[] All = { E, U, Q, Qd, Drug, Switch, Help, Spectate };
    static readonly string[] Names = { "E", "U", "Q", "Qd", "Drug", "Switch", "Help", "Spectate" };

    static AttackSkillBase Get(OCPlayerBase p, int slot) => slot switch
    {
        E => p.PlayerSkillAttInfo,
        U => p.PlayerUnitSkillInfo,
        Q => p.ThrowAttInfo,
        Qd => p.DepThrowAttInfo,
        Drug => p.DrugAttInfo,
        Switch => p.SwitchWeaponAttInfo,
        Help => p.HelpSkillInfo,
        _ => p.SpectateSkillInfo
    };

    static void Set(OCPlayerBase p, int slot, AttackSkillBase v)
    {
        switch (slot)
        {
            case E: p.PlayerSkillAttInfo = v; break;
            case U: p.PlayerUnitSkillInfo = v; break;
            case Q: p.ThrowAttInfo = v; break;
            case Qd: p.DepThrowAttInfo = v; break;
            case Drug: p.DrugAttInfo = v; break;
            case Switch: p.SwitchWeaponAttInfo = v; break;
            case Help: p.HelpSkillInfo = v; break;
            default: p.SpectateSkillInfo = v; break;
        }
    }

    static readonly Dictionary<int, AttackSkillBase> inert = new();   // 拥有者对象号 -> 惰性输入对象（同一个英雄复用；托管引用让它不被回收）

    public static bool IsScratch(OCPlayerBase p) => p != null && (HeroScratch.Find(p.SID) != null || HeroScratch.Find(CharaterData.CurFightheroSID) != null);

    /// <summary>本地英雄（HeroCtrlMgr / HeroEquipWeapon 各自缓存的那个）。</summary>
    public static IEnumerable<OCPlayerBase> Locals()
    {
        OCPlayerBase a = null, b = null;
        try { a = HeroCtrlMgr.HeroObj?.PlayerCom; } catch { }
        try { b = HeroEquipWeapon.HeroObj?.PlayerCom; } catch { }
        if (a != null) yield return a;
        if (b != null && (a == null || b.Pointer != a.Pointer)) yield return b;
    }

    public static State Fill(IEnumerable<OCPlayerBase> players, int[] slots, string where, bool fresh = false)
    {
        State st = null;
        try
        {
            foreach (var p in players)
            {
                if (!IsScratch(p)) continue;
                foreach (var slot in slots)
                {
                    if (Get(p, slot) != null) continue;
                    AttackSkillBase obj;
                    if (fresh) obj = new AttackSkillBase(p.ObjectID);
                    else if (!inert.TryGetValue(p.ObjectID, out obj) || obj == null) inert[p.ObjectID] = obj = new AttackSkillBase(p.ObjectID);
                    Set(p, slot, obj);
                    (st ??= new State()).Filled.Add((p, slot));
                }
            }

            if (st != null)
            {
                var names = new List<string>();
                foreach (var (_, s) in st.Filled) names.Add(Names[s]);
                HeroScratch.Diag("slots-" + where, $"null-slot scope {where}: inert {string.Join(",", names)}", 3);
            }
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"GFDIAG hero-scratch null-slot fill 失败（{where}）: {e.Message}");
        }

        return st;
    }

    public static void Restore(State st)
    {
        if (st == null) return;
        foreach (var (p, slot) in st.Filled)
            try { Set(p, slot, null); }
            catch { }
    }

    public static Exception Swallow(Exception e, string where)
    {
        if (e == null) return null;
        var scratch = false;
        foreach (var p in Locals()) scratch |= IsScratch(p);
        scratch |= HeroScratch.Find(CharaterData.CurFightheroSID) != null;
        if (!scratch) return e;
        HeroScratch.Diag("guard-error-" + where, $"guard-error {where} (swallowed): {e.GetType().Name}: {e.Message}", 5);
        return null;
    }
}

/// <summary>本地英雄的输入位作用域：静态函数（HeroAttackCtrl / HeroEquipWeapon / 公式 / 技能图条件 / 技能信息页）。</summary>
[HarmonyPatch]
static class NullSlotScopePatch
{
    static readonly (Type Type, string Name)[] Targets =
    {
        (typeof(HeroAttackCtrl), nameof(HeroAttackCtrl.BreakPower)),                 // 切枪、打开要鼠标指针的界面（QuitFPS）、取消键、行为节点
        (typeof(HeroAttackCtrl), nameof(HeroAttackCtrl.BreakSkillByOtherWay)),       // 取消键 259 / 手柄取消
        (typeof(HeroAttackCtrl), nameof(HeroAttackCtrl.EndSkillCharge)),
        (typeof(HeroAttackCtrl), nameof(HeroAttackCtrl.OnPCEndSkillCharge)),
        (typeof(HeroAttackCtrl), nameof(HeroAttackCtrl.StartAutoPunch)),
        (typeof(HeroAttackCtrl), nameof(HeroAttackCtrl.IsUnitSkillsStart)),          // 单位技能键 261
        (typeof(HeroEquipWeapon), nameof(HeroEquipWeapon.RefreshGrenadeNumber)),     // 每次换弹 / 子弹刷新（Item_Event RefreshBullet）
        (typeof(BulletChange.CFormula), nameof(BulletChange.CFormula.PerformFunc343)),
        (typeof(SkillBolt.CArgBase), nameof(SkillBolt.CArgBase.CheckPointSkillIsEnable)),
        (typeof(UIScript.PC_SkillInfo_Logic), nameof(UIScript.PC_SkillInfo_Logic.InitSkillInfo)),   // 背包技能页：表行与图标由加载器补，只差输入位
    };

    static IEnumerable<MethodBase> TargetMethods()
    {
        foreach (var (t, n) in Targets)
        {
            MethodBase m = null;
            try { m = AccessTools.Method(t, n); }
            catch (Exception e) { Plugin.L.LogError($"GFDIAG hero-scratch guard target {t.Name}.{n}: {e.Message}"); }
            if (m != null) yield return m;
            else Plugin.L.LogError($"GFDIAG hero-scratch guard target {t.Name}.{n} not found");
        }
    }

    static void Prefix(MethodBase __originalMethod, out NullSlots.State __state) =>
        __state = NullSlots.Fill(NullSlots.Locals(), NullSlots.Combat, __originalMethod.Name);

    static Exception Finalizer(Exception __exception, MethodBase __originalMethod, NullSlots.State __state)
    {
        NullSlots.Restore(__state);
        return NullSlots.Swallow(__exception, __originalMethod.Name);
    }
}

/// <summary>英雄销毁：E / U / Q（以及药、救援、观战等）任何一个为空都会让后面的清理（武器槽注销事件、子弹信息等）做不完。</summary>
[HarmonyPatch(typeof(OCPlayerBase), nameof(OCPlayerBase.Destroy))]
static class NullSlotDestroyPatch
{
    static void Prefix(OCPlayerBase __instance, out NullSlots.State __state) =>
        __state = NullSlots.Fill(new[] { __instance }, NullSlots.All, "OCPlayerBase.Destroy", fresh: true);

    static Exception Finalizer(Exception __exception, NullSlots.State __state)
    {
        NullSlots.Restore(__state);
        return NullSlots.Swallow(__exception, "OCPlayerBase.Destroy");
    }
}

/// <summary>原版 E 组 HUD（基类 HeroSKillLogicBase；新英雄号走基类）：当作没有英雄，不注册按 E / Q / 单位技能号的事件。</summary>
[HarmonyPatch(typeof(UIScript.HeroSKillLogicBase), nameof(UIScript.HeroSKillLogicBase.RefreshHasHero))]
static class ScratchSkillHudPatch
{
    static bool Prefix(UIScript.HeroSKillLogicBase __instance, int heroid)
    {
        if (HeroScratch.Find(CharaterData.CurFightheroSID) == null) return true;
        try
        {
            if (__instance.bHasHero) __instance.ClearRegisterHeroEvent();
            __instance.HeroID = heroid;
            __instance.bHasHero = false;
            HeroScratch.Diag("hud-e", $"HeroSKillLogicBase.RefreshHasHero hero={heroid}: no original E/Q -> bHasHero=false", 3);
        }
        catch (Exception e)
        {
            HeroScratch.Diag("hud-e-error", $"HeroSKillLogicBase.RefreshHasHero: {e.Message}", 3);
        }

        return false;
    }

    static Exception Finalizer(Exception __exception) => NullSlots.Swallow(__exception, "HeroSKillLogicBase.RefreshHasHero");
}

/// <summary>原版投掷 HUD：同上。</summary>
[HarmonyPatch(typeof(UIScript.PCWP_Throw_logic), nameof(UIScript.PCWP_Throw_logic.RefreshHasHero))]
static class ScratchThrowHudPatch
{
    static bool Prefix(UIScript.PCWP_Throw_logic __instance, int heroid)
    {
        if (HeroScratch.Find(CharaterData.CurFightheroSID) == null) return true;
        try
        {
            if (__instance.bHasHero) __instance.ClearRegisterHeroEvent();
            __instance.HeroID = heroid;
            __instance.bHasHero = false;
            HeroScratch.Diag("hud-q", $"PCWP_Throw_logic.RefreshHasHero hero={heroid}: no original Q -> bHasHero=false", 3);
        }
        catch (Exception e)
        {
            HeroScratch.Diag("hud-q-error", $"PCWP_Throw_logic.RefreshHasHero: {e.Message}", 3);
        }

        return false;
    }

    static Exception Finalizer(Exception __exception) => NullSlots.Swallow(__exception, "PCWP_Throw_logic.RefreshHasHero");
}

/// <summary>另一套投掷 HUD（WP_Throw_logic）、背包弹药面板的投掷物格（节点名 skill_section）、投掷路径标记：从零英雄没有 Q，整段跳过。</summary>
[HarmonyPatch]
static class ScratchNoThrowPatch
{
    static IEnumerable<MethodBase> TargetMethods()
    {
        foreach (var n in new[] { nameof(UIScript.WP_Throw_logic.Start), nameof(UIScript.WP_Throw_logic.InitWeaponItemPanel), nameof(UIScript.WP_Throw_logic.RefreshHasGrenadeLogo) })
        {
            var m = AccessTools.Method(typeof(UIScript.WP_Throw_logic), n);
            if (m != null) yield return m;
        }

        var show = AccessTools.Method(typeof(UIScript.PackageBulletInfo_Logic), nameof(UIScript.PackageBulletInfo_Logic.ShowBulletPanel));
        if (show != null) yield return show;
        var open = AccessTools.Method(typeof(HeroWarSign.ThrowPathSign), nameof(HeroWarSign.ThrowPathSign.SetOpen));
        if (open != null) yield return open;
    }

    static bool Prefix(MethodBase __originalMethod, object __instance, object[] __args)
    {
        try
        {
            if (HeroScratch.Find(CharaterData.CurFightheroSID) == null) return true;
            var q = HeroCtrlMgr.HeroObj?.PlayerCom?.ThrowAttInfo;
            if (q != null) return true;
            var name = __originalMethod.DeclaringType?.Name + "." + __originalMethod.Name;
            if (__instance is UIScript.PackageBulletInfo_Logic pkg && pkg.name != "skill_section") return true;
            if (__instance is HeroWarSign.ThrowPathSign && __args.Length > 0 && __args[0] is bool open && !open) return true;
            HeroScratch.Diag("skip-" + name, $"skip {name}: hero has no original throw", 3);
            return false;
        }
        catch (Exception e)
        {
            HeroScratch.Diag("skip-error", $"no-throw guard {__originalMethod.Name}: {e.Message}", 3);
            return true;
        }
    }

    static Exception Finalizer(Exception __exception, MethodBase __originalMethod) => NullSlots.Swallow(__exception, __originalMethod.Name);
}
