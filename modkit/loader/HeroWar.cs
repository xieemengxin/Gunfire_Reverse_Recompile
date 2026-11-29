// 局内的 mod 英雄。新英雄在客户端有自己的编号（局内英雄 SID = mod 编号，herodata / herorelevancedata / 技能位都按它查，不冒充 base）。
// 客户端里按英雄编号写死的比较靠"别名"处理：mod 英雄 -> base 英雄（HeroAlias.BaseOf）。目前覆盖的入口：HeroCtrlMgr.IsLion / IsOwl。
// 其余写死点（见 docs/hero_tables.md 的清单）靠下面的诊断日志（关键字 GFDIAG）在实机里定位后再补入口。
using System;
using System.Collections.Generic;
using HarmonyLib;
using SkillBolt;

namespace GFMod.Loader;

static class HeroAlias
{
    public static int BaseOf(int sid)
    {
        if (!Plugin.Active || sid == 0) return sid;
        foreach (var mod in Plugin.Scan.Mods)
        foreach (var h in mod.Heroes)
            if (h.Sid == sid) return h.Base;
        return sid;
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
            Active = HeroAlias.FindMod(CharaterData.CurFightheroSID);
            if (Active != null)
                Plugin.L.LogMessage($"GFDIAG war-begin hero={Active.Sid} base={Active.Base} CurWarHeroSID={HeroCtrlMgr.CurWarHeroSID} ({where})");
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

    /// <summary>拳师在 herodata 里登记给 Left / Right / Space / Reload 的技能（这些位的输入对象由 CreateMouseCareer 建，不该占 E 位）。</summary>
    public static bool IsMouseSlotSkill(int sid)
    {
        var a = Active;
        if (a == null) return false;
        try
        {
            var row = Singleton<DataHelper.HeroData>.Instance?.GetHeroData(a.Sid);
            var skill = row?.Skill;
            if (skill == null) return false;
            foreach (var slot in new[] { "Left", "Right", "Space", "Reload" })
                if (skill.ContainsKey(slot) && skill[slot] == sid) return true;
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"读英雄技能位失败: {e}");
        }

        return false;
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

// E 位保护：CreateCareerAttInfo 对每个"生涯技能"都会重建 E 位的输入对象（OCPlayerBase 的 +0x98），子类型为 1 的技能默认建 ASCareerNormal。
// 拳师在 herodata 里登记给 Left / Right / Space / Reload 的技能由 CreateMouseCareer 另建输入对象，不应再占 E 位——否则按 E 放出的是其中某个技能
// （实机：E 触发 CAction1331 的蓄力，姿态外抛 NRE、鼠标水平轴被锁）。只在本局本地玩家用 mod 英雄时生效。
[HarmonyPatch(typeof(OCPlayerBase), nameof(OCPlayerBase.CreateCareerAttInfo))]
static class CreateCareerAttInfoPatch
{
    static bool Prefix(int performid)
    {
        if (HeroWar.Active == null) return true;
        var sid = HeroWar.PerformSid(performid);
        var skip = HeroWar.IsMouseSlotSkill(sid);
        HeroWar.Diag("CreateCareerAttInfo", $"performid={performid} sid={sid} skip_mouse_slot_skill={skip}", 40);
        return !skip;
    }
}

[HarmonyPatch(typeof(OCPlayerBase), nameof(OCPlayerBase.CreateMouseCareer))]
static class CreateMouseCareerDiagPatch
{
    static void Prefix(int performSID, int performid, int performSubType) =>
        HeroWar.Diag("CreateMouseCareer", $"sid={performSID} performid={performid} subtype={performSubType}", 40);

    static void Postfix(int performSID, bool __result) =>
        HeroWar.Diag("CreateMouseCareer-result", $"sid={performSID} created={__result}", 40);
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
