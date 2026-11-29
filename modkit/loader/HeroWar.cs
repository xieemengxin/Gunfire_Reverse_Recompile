// 局内的 mod 英雄：逻辑层局内英雄对象的 SID 是 base 的（客户端对英雄 SID 的专属初始化——第三人称相机、变身形态、音效组等——都按 base 走），
// mod 英雄的身份由这里记下：大厅里选中的英雄是 mod 英雄时，开局（HeroCtrlMgr.SetHeroCtrl）起，局内按 base SID 取 herodata 的结果换成 mod 英雄那一行
// （技能位、开局武器、名字、简介），局结束 / 离开战斗时恢复。
using System;
using HarmonyLib;
using SkillBolt;

namespace GFMod.Loader;

static class HeroWar
{
    /// <summary>本局本地玩家用的 mod 英雄（大厅选中的就是 mod 英雄时）；null 表示不是。</summary>
    public static HeroRow Active;

    public static HeroRow FindMod(int sid)
    {
        if (!Plugin.Active || sid == 0) return null;
        foreach (var mod in Plugin.Scan.Mods)
        foreach (var h in mod.Heroes)
            if (h.Sid == sid) return h;
        return null;
    }

    public static void Begin(string where)
    {
        try
        {
            Active = FindMod(CharaterData.CurFightheroSID);
            if (Active != null) Plugin.L.LogMessage($"局内英雄：本地玩家用 mod 英雄 {Active.Sid}（base {Active.Base}），局内按 {Active.Base} 取英雄表时换成 {Active.Sid} 的行（{where}）");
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
        Plugin.L.LogInfo($"局内英雄：恢复（{where}）");
        Active = null;
    }

    /// <summary>GetHeroData 的结果：局内、本地玩家用 mod 英雄、查的正是它的 base 时，换成 mod 英雄的行。表里取不到（不该发生）就保持原结果。</summary>
    public static DataHelper.herodataclass Swap(int sid, DataHelper.herodataclass result)
    {
        var a = Active;
        if (a == null || sid != a.Base) return result;
        try
        {
            var table = Singleton<DataHelper.HeroData>.Instance?.m_HeroData;
            if (table != null && table.ContainsKey(a.Sid)) return table[a.Sid];
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"局内取 mod 英雄行失败: {e}");
        }

        return result;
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

[HarmonyPatch(typeof(DataHelper.HeroData), nameof(DataHelper.HeroData.GetHeroData))]
static class HeroWarGetHeroDataPatch
{
    static void Postfix(int sid, ref DataHelper.herodataclass __result) => __result = HeroWar.Swap(sid, __result);
}

// 客户端的"主动技能位"输入类里有按技能 SID 写死的"需要哪个状态"表（ASCareerMouse / ASCareerSpace 的 skillsid2state：1330、1331、1435 -> 苍玦变身状态），
// 表里没有的技能 CheckState 直接返回 false（放不出）。派生技能沿用 base 的那一项。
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
