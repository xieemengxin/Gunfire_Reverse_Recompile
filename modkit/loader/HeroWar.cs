// 局内的 mod 英雄。新英雄在客户端有自己的编号（局内英雄 SID = mod 编号，herodata / herorelevancedata / 技能位都按它查，不冒充 base）。
// 客户端里按英雄编号写死的比较靠"别名"处理：mod 英雄 -> base 英雄（HeroAlias.BaseOf）。目前覆盖的入口：HeroCtrlMgr.IsLion / IsOwl。
// 其余写死点（见 docs/hero_tables.md 的清单）靠下面的诊断日志（关键字 GFDIAG）在实机里定位后再补入口。
using System;
using System.Collections.Generic;
using HarmonyLib;
using System.Runtime.InteropServices;
using Il2CppInterop.Runtime;
using Il2CppInterop.Runtime.InteropTypes;
using SkillBolt;

namespace GFMod.Loader;

static class HeroAlias
{
    /// <summary>克隆英雄 -> base；从零的英雄（Base = 0）没有可以冒充的原版英雄，返回自己（按英雄号写死的比较全不命中 = 普通英雄）。</summary>
    public static int BaseOf(int sid)
    {
        if (!Plugin.Active || sid == 0) return sid;
        foreach (var mod in Plugin.Scan.Mods)
        foreach (var h in mod.Heroes)
            if (h.Sid == sid) return h.Scratch ? sid : h.Base;
        return sid;
    }

    /// <summary>有 base 的 mod 英雄（只有它们需要编号别名）。</summary>
    public static HeroRow FindClone(int sid)
    {
        var h = FindMod(sid);
        return h != null && !h.Scratch ? h : null;
    }

    public static HeroRow FindMod(int sid)
    {
        if (!Plugin.Active || sid == 0) return null;
        foreach (var mod in Plugin.Scan.Mods)
        foreach (var h in mod.Heroes)
            if (h.Sid == sid) return h;
        return null;
    }
}

static class HeroWar
{
    /// <summary>本局本地玩家用的 mod 英雄；null 表示不是。只用来决定诊断日志与"E 位不被技能位技能占用"的保护，不换任何表行。</summary>
    public static HeroRow Active;

    static readonly Dictionary<string, int> diagCount = new();
    const int DiagMax = 3;

    public static void Diag(string key, string text, int max = DiagMax)
    {
        if (Active == null) return;
        diagCount.TryGetValue(key, out var n);
        if (n >= max) return;
        diagCount[key] = n + 1;
        Plugin.L.LogMessage($"GFDIAG {key} {text}");
    }

    public static void Begin(string where)
    {
        try
        {
            diagCount.Clear();
            HandAnim.Forget();
            Active = HeroAlias.FindMod(CharaterData.CurFightheroSID);
            AwakenState.Recompute("war-begin");      // 等级被动（本局英雄的）与觉醒等级（TalentManager）
            if (Active != null)
                Plugin.L.LogMessage($"GFDIAG war-begin hero={Active.Sid} base={Active.Base} ({where})" +
                                    (Active.Scratch ? $" GFDIAG hero-scratch war-begin career={Active.Career} shape={Active.Shape}" : ""));
        }
        catch (Exception e)
        {
            Active = null;
            Plugin.L.LogError($"记录局内 mod 英雄失败（{where}）: {e}");
        }
    }

    public static void End(string where)
    {
        if (Active == null) return;
        Plugin.L.LogMessage($"GFDIAG war-end hero={Active.Sid} ({where})");
        Active = null;
    }

    /// <summary>各输入位对象最终绑定的技能（类型与技能 SID）：E 位 / Left / Right / Reload / Space / Q。</summary>
    public static void DiagSlots(string when, OCPlayerBase p)
    {
        if (Active == null || p == null) return;
        try
        {
            string D(string name, AttackSkillBase o) => o == null ? $"{name}=-" : $"{name}={ClassName(o)}({o.PerformSID})";
            Diag("slots", $"{when}: {D("E", p.PlayerSkillAttInfo)} {D("Left", p.LeftMouseASSlot)} {D("Right", p.RightMouseASSlot)} " +
                          $"{D("Reload", p.ReloadMouseASSlot)} {D("Space", p.SpaceASSlot)} {D("Q", p.ThrowAttInfo)}", 300);
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"GFDIAG 技能位记录失败: {e.Message}");
        }
    }

    /// <summary>对象在游戏里的真实类名（interop 的 GetType() 只给声明类型 AttackSkillBase）。</summary>
    public static string ClassName(Il2CppObjectBase o)
    {
        try { return Marshal.PtrToStringAnsi(IL2CPP.il2cpp_class_get_name(IL2CPP.il2cpp_object_get_class(o.Pointer))) ?? "?"; }
        catch { return "?"; }
    }

    public static int PerformSid(int performId)
    {
        try { return ItemPropCache.GetPropByItem(performId)?.SID ?? 0; }
        catch { return 0; }
    }
}

[HarmonyPatch(typeof(HeroCtrlMgr), nameof(HeroCtrlMgr.SetHeroCtrl))]
static class HeroWarBeginPatch
{
    static void Prefix() => HeroWar.Begin("SetHeroCtrl");
}

[HarmonyPatch(typeof(HeroCtrlMgr), nameof(HeroCtrlMgr.SetHeroCtrl))]
static class HeroWarAfterSetPatch
{
    static void Postfix() { if (HeroWar.Active != null) Plugin.L.LogMessage($"GFDIAG war-hero-set CurWarHeroSID={HeroCtrlMgr.CurWarHeroSID}"); }
}

[HarmonyPatch(typeof(HeroCtrlMgr), nameof(HeroCtrlMgr.ClearHero))]
static class HeroWarClearPatch
{
    static void Postfix() => HeroWar.End("ClearHero");
}

[HarmonyPatch(typeof(HeroCtrlMgr), nameof(HeroCtrlMgr.OutWarClear))]
static class HeroWarOutPatch
{
    static void Postfix() => HeroWar.End("OutWarClear");
}

// 客户端按英雄编号写死的判断：mod 英雄视同 base
[HarmonyPatch(typeof(HeroCtrlMgr), nameof(HeroCtrlMgr.IsLion))]
static class IsLionPatch
{
    static void Postfix(ref bool __result)
    {
        if (!__result && HeroAlias.BaseOf(HeroCtrlMgr.CurWarHeroSID) == 220) __result = true;
    }
}

[HarmonyPatch(typeof(HeroCtrlMgr), nameof(HeroCtrlMgr.IsOwl))]
static class IsOwlPatch
{
    static void Postfix(ref bool __result)
    {
        if (!__result && HeroAlias.BaseOf(HeroCtrlMgr.CurWarHeroSID) == 219) __result = true;
    }
}

// 按技能 SID 常量选输入类的地方（CreateCareerAttInfo：1329 -> ASFormShift、1334 -> ASHulkStrengthen、1342 -> ASXianYinNormal……）：
// 派生技能在这个函数执行期间对它读到的 SID 是 base 的（"技能道具"的 SID 临时换成 base，函数返回后还原），于是走与 base 完全相同的分支。
// 为什么不在入口换参数：函数只收 performid，SID 是它内部经 ItemPropCache.GetPropByItem(performid).SID 读的；输入对象的构造函数也读同一处，
// 所以对象记下的是 base 的 SID（同一套表、同一份委托，等价）。AddClientSkill / CreateMouseCareer 不换：它们要拿技能 SID 与 herodata 里登记的（自己的）技能比。
static class AttackAlias
{
    public static int BaseOf(int sid)
    {
        if (!Plugin.Active) return sid;
        foreach (var mod in Plugin.Scan.Mods)
        foreach (var a in mod.Attacks)
            if (a.Sid == sid) return a.Base;
        return sid;
    }
}

[HarmonyPatch(typeof(OCPlayerBase), nameof(OCPlayerBase.CreateCareerAttInfo))]
static class CreateCareerAttInfoPatch
{
    static void Prefix(int performid, out (NewItemProp prop, int own) __state)
    {
        __state = (null, 0);
        if (HeroWar.Active == null) return;
        try
        {
            var prop = ItemPropCache.GetPropByItem(performid);
            if (prop == null) return;
            var own = prop.SID;
            var baseSid = AttackAlias.BaseOf(own);
            HeroWar.Diag("CreateCareerAttInfo", $"performid={performid} sid={own} as={baseSid}", 40);
            if (baseSid == own) return;
            prop.SID = baseSid;
            __state = (prop, own);
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"CreateCareerAttInfo 别名失败: {e}");
        }
    }

    static void Postfix(OCPlayerBase __instance, int performid, (NewItemProp prop, int own) __state)
    {
        if (__state.prop != null)
        {
            __state.prop.SID = __state.own;
            // 输入对象的构造函数读到的是 base 的 SID（上面临时换的）；对象记的技能 SID 写回自己的，performid 本来就是自己的
            try
            {
                foreach (var o in new AttackSkillBase[] { __instance.PlayerSkillAttInfo, __instance.PlayerUnitSkillInfo })
                    if (o != null && o.PerformID == performid) o.PerformSID = __state.own;
            }
            catch (Exception e)
            {
                Plugin.L.LogError($"GFDIAG 写回技能 SID 失败: {e.Message}");
            }
        }

        HeroWar.DiagSlots("after CreateCareerAttInfo", __instance);
    }

    static Exception Finalizer(Exception __exception, (NewItemProp prop, int own) __state)
    {
        if (__exception != null && __state.prop != null) __state.prop.SID = __state.own;
        return __exception;
    }
}

[HarmonyPatch(typeof(OCPlayerBase), nameof(OCPlayerBase.CreateMouseCareer))]
static class CreateMouseCareerDiagPatch
{
    static void Prefix(int performSID, int performid, int performSubType) =>
        HeroWar.Diag("CreateMouseCareer", $"sid={performSID} performid={performid} subtype={performSubType}", 40);

    static void Postfix(OCPlayerBase __instance, int performSID, bool __result)
    {
        HeroWar.Diag("CreateMouseCareer-result", $"sid={performSID} created={__result}", 40);
        HeroWar.DiagSlots("after CreateMouseCareer", __instance);
    }
}

[HarmonyPatch(typeof(OCPlayerBase), nameof(OCPlayerBase.AddClientSkill))]
static class AddClientSkillDiagPatch
{
    static void Prefix(int sid, int id) => HeroWar.Diag("AddClientSkill", $"sid={sid} performid={id}", 60);
}

[HarmonyPatch(typeof(InitiativeSkill), nameof(InitiativeSkill.AddSkill))]
static class InitiativeSkillDiagPatch
{
    static void Prefix(int skillSID, int performID, int itemID) =>
        HeroWar.Diag("InitiativeSkill.AddSkill", $"skillSID={skillSID} performID={performID} itemID={itemID}", 40);
}

[HarmonyPatch(typeof(CSkillLoad), nameof(CSkillLoad.DoAction))]
static class DoActionDiagPatch
{
    static readonly Dictionary<int, int> seen = new();

    static void Prefix(CSkillBase skill)
    {
        if (HeroWar.Active == null) return;
        try
        {
            var sid = skill.SkillID;
            seen.TryGetValue(sid, out var n);
            if (n >= 3) return;
            seen[sid] = n + 1;
            Plugin.L.LogMessage($"GFDIAG CSkillLoad.DoAction skillSID={sid} perform={skill.Perform} attID={skill.AttID} (#{n + 1})");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"GFDIAG DoAction 记录失败: {e.Message}");
        }
    }
}

// 各技能位输入对象的构造：记下技能 SID 与对象类型（E 位是哪个类、哪个技能一目了然）
static class InputCtorDiag
{
    public static void Log(string type, int ownerid, int performid) =>
        HeroWar.Diag("input-ctor", $"{type} performid={performid} sid={HeroWar.PerformSid(performid)}", 60);
}

[HarmonyPatch(typeof(ASCareerNormal), MethodType.Constructor, typeof(int), typeof(int))]
static class CareerNormalCtorDiag { static void Postfix(int ownerid, int performid) => InputCtorDiag.Log("ASCareerNormal(E)", ownerid, performid); }

[HarmonyPatch(typeof(ASCareerMouse), MethodType.Constructor, typeof(int), typeof(int))]
static class CareerMouseCtorDiag { static void Postfix(int ownerid, int performid) => InputCtorDiag.Log("ASCareerMouse(Left)", ownerid, performid); }

[HarmonyPatch(typeof(ASCareerSpace), MethodType.Constructor, typeof(int), typeof(int))]
static class CareerSpaceCtorDiag { static void Postfix(int ownerid, int performid) => InputCtorDiag.Log("ASCareerSpace(Space)", ownerid, performid); }

[HarmonyPatch(typeof(ASHulkReload), MethodType.Constructor, typeof(int), typeof(int))]
static class HulkReloadCtorDiag { static void Postfix(int ownerid, int performid) => InputCtorDiag.Log("ASHulkReload(Reload)", ownerid, performid); }

[HarmonyPatch(typeof(ASRightMouse), MethodType.Constructor, typeof(int), typeof(int))]
static class RightMouseCtorDiag { static void Postfix(int ownerid, int performid) => InputCtorDiag.Log("ASRightMouse(Right)", ownerid, performid); }

// 派生技能在客户端写死的"需要变身状态"表里与 base 等价（见 ClientSkills 的委托别名，同一思路）
static class SkillState
{
    public static void Alias(Il2CppSystem.Collections.Generic.Dictionary<int, int> table)
    {
        if (!Plugin.Active || table == null) return;
        try
        {
            foreach (var mod in Plugin.Scan.Mods)
            foreach (var a in mod.Attacks)
                if (table.ContainsKey(a.Base) && !table.ContainsKey(a.Sid))
                    table[a.Sid] = table[a.Base];
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"派生技能的状态表别名失败: {e}");
        }
    }
}

[HarmonyPatch(typeof(ASCareerMouse), MethodType.Constructor, typeof(int), typeof(int))]
static class CareerMouseStatePatch
{
    static void Postfix(ASCareerMouse __instance) => SkillState.Alias(__instance.skillsid2state);
}

[HarmonyPatch(typeof(ASCareerSpace), MethodType.Constructor, typeof(int), typeof(int))]
static class CareerSpaceStatePatch
{
    static void Postfix(ASCareerSpace __instance) => SkillState.Alias(__instance.skillsid2state);
}


// ---- 创建期的英雄编号别名 ----
// 客户端创建本地英雄的各个子系统时，有不少地方内联读 PlayerProp 的 SID 做写死的比较 / 取名（例如 HeroHandSkinCtrl.Init：201 -> 手部节点名 hero_fpp_102_A、205 -> hero_fpp_101_A，
// 其它英雄按 herodata 的 Career 拼 hero_fpp_<Career>_A；Career 102 恰是 201 的名字，所以以 205 为底的 mod 英雄找不到手部节点，ChangeHandSkin 抛 NRE，SetHeroCtrl 中断）。
// 这些读取是内联字段访问，没法逐处别名；统一做法：在这些创建函数执行期间，本地英雄的 PlayerProp.SID 临时是 base 的，返回（或抛异常）后还原成 mod 的。
// 创建完成后的稳态（按 herodata 取技能位、开局武器、名字）仍用 mod 编号。CurWarHeroSID 同样在 SetHeroCtrl 之后还原成 mod 编号。
static class SidScope
{
    /// <summary>临时换过 SID 的对象：PlayerProp（服务端属性包里的 SID）与本地英雄的各个组件（LuaComBase.SID，构造函数参数存下来的编号）。</summary>
    public sealed class State
    {
        public PlayerProp Prop;
        public int Own;
        public readonly List<LuaComBase> Coms = new();
    }

    static void SwapCom(State st, LuaComBase c, int baseSid)
    {
        if (c == null || c.SID != st.Own) return;
        c.SID = baseSid;
        st.Coms.Add(c);
    }

    /// <summary>
    ///     实机反汇编（IDA：HeroHandSkinCtrl.Init）：手部节点名读的是 HeroHandSkinCtrl.playerCom（OCPlayerBase）的 SID 字段——LuaComBase.SID，OCHero 等组件的构造函数存下的英雄号——
    ///     不是 PlayerProp.SID，所以只换 PlayerProp 不够。两处都换：PlayerProp、本地英雄的组件列表（NewPlayerObject.ComLst）、以及传入的 playerCom。
    /// </summary>
    public static State Enter(PlayerProp prop, NewPlayerObject obj, LuaComBase com, string where)
    {
        try
        {
            var own = prop != null ? prop.SID : com != null ? com.SID : 0;
            // 从零的英雄不进：它没有 base，换成 0 会让手部节点名落进 101 分支（HeroHandSkinCtrl.Init：SID 0 -> hero_fpp_101_A）
            var h = HeroAlias.FindClone(own);
            if (h == null) return null;
            var st = new State { Prop = prop, Own = own };
            if (prop != null && prop.SID == own) prop.SID = h.Base;
            else st.Prop = null;
            SwapCom(st, com, h.Base);
            var lst = obj?.ComLst;
            if (lst != null)
                for (var i = 0; i < lst.Count; i++) SwapCom(st, lst[i], h.Base);
            HeroWar.Diag("sid-scope", $"{where}: hero SID {own} -> {h.Base} (PlayerProp={(st.Prop != null)}, components={st.Coms.Count}; only while it runs)", 40);
            return st;
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"GFDIAG sid-scope enter 失败（{where}）: {e.Message}");
            return null;
        }
    }

    public static void Leave(State s)
    {
        if (s == null) return;
        try
        {
            if (s.Prop != null) s.Prop.SID = s.Own;
            foreach (var c in s.Coms) c.SID = s.Own;
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"GFDIAG sid-scope leave 失败: {e.Message}");
        }
    }
}

[HarmonyPatch(typeof(HeroCtrlMgr), nameof(HeroCtrlMgr.SetHeroCtrl))]
static class SetHeroCtrlScopePatch
{
    [HarmonyPriority(Priority.First)]
    static void Prefix(NewPlayerObject playerobj, out SidScope.State __state) =>
        __state = SidScope.Enter(playerobj?.playerProp, playerobj, null, "SetHeroCtrl");

    // 兜底：创建本地英雄时抛异常会让后面的初始化全部跳过，玩家卡在局内（鼠标焦点、Esc 菜单都坏）。mod 英雄时记下异常并吞掉，让调用方继续往下走。
    static Exception Finalizer(Exception __exception, SidScope.State __state, NewPlayerObject playerobj)
    {
        SidScope.Leave(__state);
        if (__state != null)
        {
            HeroCtrlMgr.CurWarHeroSID = __state.Own;
            if (__exception != null)
            {
                Plugin.L.LogError($"GFDIAG SetHeroCtrl-exception（mod 英雄 {__state.Own}，已吞掉，后续初始化可能不完整）: {__exception}");
                return null;
            }
        }
        else if (__exception != null)
        {
            int sid = 0;
            try { sid = playerobj?.playerProp?.SID ?? 0; } catch { }
            if (HeroScratch.Find(sid) != null)
            {
                Plugin.L.LogError($"GFDIAG hero-scratch SetHeroCtrl-exception（mod 英雄 {sid}，已吞掉，后续初始化可能不完整）: {__exception}");
                return null;
            }
        }

        return __exception;
    }
}

[HarmonyPatch]
static class HandSkinScopePatch
{
    static System.Collections.Generic.IEnumerable<System.Reflection.MethodBase> TargetMethods()
    {
        foreach (var name in new[] { "Init", "InitSeasonHand", "ChangeHeroHand", "ChangeWeaponHand", "ChangeHandSkin", "GetHandSkinned", "TryInitInstallationHand", "InitInstallationHand" })
            yield return AccessTools.Method(typeof(HeroHandSkinCtrl), name);
    }

    static void Prefix(out SidScope.State __state) =>
        __state = SidScope.Enter(HeroHandSkinCtrl.playerProp, null, HeroHandSkinCtrl.playerCom, "HeroHandSkinCtrl");

    // 每次换手 / 换武器的诊断：这时 SID 仍是 base 的（Finalizer 才还原）；手部节点名由 Init 按 SID 决定（201 -> hero_fpp_102_A，205 / 0 -> hero_fpp_101_A，其它 hero_fpp_<Career>_A）
    static void Postfix(System.Reflection.MethodBase __originalMethod, SidScope.State __state)
    {
        if (HeroWar.Active == null) return;
        try
        {
            HeroWar.Diag("hand", $"{__originalMethod.Name}: heroSID(during)={HeroHandSkinCtrl.playerCom?.SID} scoped={(__state != null)} " +
                                 $"leftSmr={(HeroHandSkinCtrl.herohandleftsmr != null)} rightSmr={(HeroHandSkinCtrl.herohandrightsmr != null)} " +
                                 $"handTrans={(HeroHandSkinCtrl.HeroHandTrans != null ? HeroHandSkinCtrl.HeroHandTrans.name : "-")}", 60);
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"GFDIAG hand 记录失败: {e.Message}");
        }
    }

    static Exception Finalizer(Exception __exception, SidScope.State __state)
    {
        SidScope.Leave(__state);
        return __exception;
    }
}


// ---- E 位（ASFormShift）与第三人称相机的诊断 ----
// ASFormShift.OnDown / CheckCanUse 先查 OCTransformation 的 Normal 形态的 IsCanShiftForm：需要 HeroCtrlMgr 控制器下有 TPSCamBoom（CameraBoom 组件）、
// 场景里有 tag 为 TPSCamera 的物体（CameraManager.TpsCameraCom），再做头顶 / 周围的空间检测；任何一项不满足都是静默返回 false（没有 DoAction、没有报错）。
static class FormDiag
{
    public static void Log(string where, bool result)
    {
        if (HeroWar.Active == null) return;
        try
        {
            var tag = UnityEngine.GameObject.FindGameObjectWithTag("TPSCamera") != null;
            HeroWar.Diag("form-shift", $"{where}={result} map={GameSceneManager.GetMapId()} tag(TPSCamera)={tag} TpsCameraCom={(CameraManager.TpsCameraCom != null)}", 30);
        }
        catch (Exception e)
        {
            HeroWar.Diag("form-shift", $"{where}={result} （读相机状态失败 {e.Message}）", 30);
        }
    }
}

[HarmonyPatch(typeof(ASFormShift), nameof(ASFormShift.OnDown))]
static class FormShiftOnDownDiag { static void Postfix(bool __result) => FormDiag.Log("ASFormShift.OnDown", __result); }

[HarmonyPatch(typeof(ASFormShift), nameof(ASFormShift.CheckCanUse))]
static class FormShiftCanUseDiag { static void Postfix(bool __result) => FormDiag.Log("ASFormShift.CheckCanUse", __result); }

[HarmonyPatch(typeof(HeroCtrlMgr), nameof(HeroCtrlMgr.SetHeroCtrl))]
static class HeroWarCameraDiag
{
    static void Postfix() => FormDiag.Log("after SetHeroCtrl", true);
}
