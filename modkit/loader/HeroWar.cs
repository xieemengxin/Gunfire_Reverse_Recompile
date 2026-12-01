// 局内的 mod 英雄（只有从零的一种）：客户端里也是自己的编号（局内英雄 SID = mod 编号，herodata / 技能位都按它查），不冒充任何原版英雄，
// 按英雄编号写死的比较全不命中（= 普通英雄）。这里只记"本局是不是 mod 英雄"（诊断日志、各模块的开关）与创建期的兜底，不换任何编号。
using System;
using System.Collections.Generic;
using HarmonyLib;
using System.Runtime.InteropServices;
using Il2CppInterop.Runtime;
using Il2CppInterop.Runtime.InteropTypes;
using SkillBolt;

namespace GFMod.Loader;

static class HeroWar
{
    public static HeroRow FindMod(int sid)
    {
        if (!Plugin.Active || sid == 0) return null;
        foreach (var mod in Plugin.Scan.Mods)
        foreach (var h in mod.Heroes)
            if (h.Sid == sid) return h;
        return null;
    }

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
        try { ModAudio.StopAll("war-begin"); }      // 换场景：上一场景的 mod 声音停掉（ModAudio 的声源由它建、由它收）
        catch (Exception e) { Plugin.L.LogError($"GFDIAG sound stop-all-failed {e}"); }
        try
        {
            diagCount.Clear();
            ModUi.CloseAll("hero-ctrl");             // mod 自定义界面只活在一个英雄对象的生命期内（换关重建英雄）
            HandAnim.Forget();
            Active = FindMod(CharaterData.CurFightheroSID);
            AwakenState.Recompute("war-begin");      // 等级被动（本局英雄的）与觉醒等级（TalentManager）
            if (Active != null)
                Plugin.L.LogMessage($"GFDIAG war-begin hero={Active.Sid} ({where}) GFDIAG hero-scratch war-begin career={Active.Career} shape={Active.Shape}");
        }
        catch (Exception e)
        {
            Active = null;
            Plugin.L.LogError($"记录局内 mod 英雄失败（{where}）: {e}");
        }
    }

    public static void End(string where)
    {
        try { ModUi.CloseAll("war-end"); } catch (Exception e) { Plugin.L.LogError($"GFDIAG ui close-all-failed {e}"); }
        try { ModAudio.StopAll("war-end"); } catch (Exception e) { Plugin.L.LogError($"GFDIAG sound stop-all-failed {e}"); }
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

// E 位输入对象的创建（CreateCareerAttInfo）：mod 英雄的技能都是 @skill（非生涯类型），正常不会走到这里；走到了就记下来（诊断）
[HarmonyPatch(typeof(OCPlayerBase), nameof(OCPlayerBase.CreateCareerAttInfo))]
static class CreateCareerAttInfoDiagPatch
{
    static void Prefix(int performid) =>
        HeroWar.Diag("CreateCareerAttInfo", $"performid={performid} sid={HeroWar.PerformSid(performid)}", 40);

    static void Postfix(OCPlayerBase __instance) => HeroWar.DiagSlots("after CreateCareerAttInfo", __instance);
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

// 兜底：创建本地英雄时抛异常会让后面的初始化全部跳过，玩家卡在局内（鼠标焦点、Esc 菜单都坏）。mod 英雄时记下异常并吞掉，让调用方继续往下走。
[HarmonyPatch(typeof(HeroCtrlMgr), nameof(HeroCtrlMgr.SetHeroCtrl))]
static class SetHeroCtrlGuardPatch
{
    static Exception Finalizer(Exception __exception, NewPlayerObject playerobj)
    {
        if (__exception == null) return null;
        int sid = 0;
        try { sid = playerobj?.playerProp?.SID ?? 0; } catch { }
        if (HeroScratch.Find(sid) == null) return __exception;
        Plugin.L.LogError($"GFDIAG hero-scratch SetHeroCtrl-exception（mod 英雄 {sid}，已吞掉，后续初始化可能不完整）: {__exception}");
        return null;
    }
}

// 每次换手 / 换武器的诊断：手部节点名由 HeroHandSkinCtrl.Init 按英雄号决定（201 -> hero_fpp_102_A，205 / 0 -> hero_fpp_101_A，其它 hero_fpp_<Career>_A），
// mod 英雄是自己的号 -> 自带技能手里的 hero_fpp_<Career>_A_L/R
[HarmonyPatch]
static class HandSkinDiagPatch
{
    static System.Collections.Generic.IEnumerable<System.Reflection.MethodBase> TargetMethods()
    {
        foreach (var name in new[] { "Init", "InitSeasonHand", "ChangeHeroHand", "ChangeWeaponHand", "ChangeHandSkin", "GetHandSkinned", "TryInitInstallationHand", "InitInstallationHand" })
            yield return AccessTools.Method(typeof(HeroHandSkinCtrl), name);
    }

    static void Postfix(System.Reflection.MethodBase __originalMethod)
    {
        if (HeroWar.Active == null) return;
        try
        {
            HeroWar.Diag("hand", $"{__originalMethod.Name}: heroSID={HeroHandSkinCtrl.playerCom?.SID} " +
                                 $"leftSmr={(HeroHandSkinCtrl.herohandleftsmr != null)} rightSmr={(HeroHandSkinCtrl.herohandrightsmr != null)} " +
                                 $"handTrans={(HeroHandSkinCtrl.HeroHandTrans != null ? HeroHandSkinCtrl.HeroHandTrans.name : "-")}", 60);
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"GFDIAG hand 记录失败: {e.Message}");
        }
    }
}
