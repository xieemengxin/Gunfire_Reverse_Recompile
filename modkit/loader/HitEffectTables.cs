// 命中特效的两张客户端表（按武器号查）：mod 武器补自己号的行，照抄借用的那把武器的行（AttID 写成自己的号）；
// @patch_weapon(effects=) 把原版武器的行整行换成照抄的那把。不在查表入口换号。借用清单与写表规则见 HitEffectsModel.cs。
// * GetComHitInfoData(attid)（0x1809ea0e0）查 m_ComHitInfoDataDict[attid]，这张字典就是 Init（0x1809ea160）里 TableData.commoneffectdata.GetData() 的返回值
//   （键 = AttID）：在取表函数返回时补行（与 ClientTables 同一做法）。
// * GetThrowHitData(attid, element)（0x180be9940）查 throwHitData[attid][element]，这张两层字典是 Init（0x180be99f0）按 grenadeeffectsdata 每一行的
//   AttID / ElementID 重新分组建的（原表的键不是武器号；grenadeeffectsdata.GetData 只有这一处调用）：在 Init 返回时往 throwHitData 里补。
// 不 foreach 游戏字典：两层表的内层（元素号 -> 行）用 Keys.CopyTo 取键。
using System;
using System.Collections.Generic;
using HarmonyLib;
using Il2CppInterop.Runtime.InteropTypes.Arrays;

namespace GFMod.Loader;

static class HitEffectTables
{
    static List<HitEffectBorrow> plan;

    static List<HitEffectBorrow> Plan => plan ??= Plugin.Active ? HitEffectsModel.Plan(Plugin.Scan.Mods) : new List<HitEffectBorrow>();

    public static void InjectCommon(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.commoneffectdataclass> table, string source)
    {
        if (table == null || Plan.Count == 0) return;
        try
        {
            var n = HitEffectsModel.Apply(Plan, table.ContainsKey, k => table[k], (k, v) => table[k] = v, k => table.Remove(k), (row, id) =>
            {
                var copy = row.MemberwiseClone().Cast<DataHelper.commoneffectdataclass>();
                copy.AttID = id;
                return copy;
            });
            if (n > 0) Plugin.L.LogMessage($"客户端命中特效表 commoneffectdata（{source}）：补 / 改 {n} 行");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"写 commoneffectdata 失败（{source}）: {e}");
        }
    }

    public static void InjectThrow(DataHelper.ThrowHitData data)
    {
        var table = data?.throwHitData;
        if (table == null || Plan.Count == 0) return;
        try
        {
            var n = HitEffectsModel.Apply(Plan, table.ContainsKey, k => table[k], (k, v) => table[k] = v, k => table.Remove(k), CloneElements);
            if (n > 0) Plugin.L.LogMessage($"客户端投掷物命中表 ThrowHitData：补 / 改 {n} 把武器的行");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"写 ThrowHitData 失败: {e}");
        }
    }

    static Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.grenadeeffectsdataclass> CloneElements(
        Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.grenadeeffectsdataclass> rows, int id)
    {
        var copy = new Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.grenadeeffectsdataclass>();
        var keys = new Il2CppStructArray<int>(rows.Count);
        rows.Keys.CopyTo(keys, 0);
        for (var i = 0; i < keys.Length; i++)
        {
            var row = rows[keys[i]].MemberwiseClone().Cast<DataHelper.grenadeeffectsdataclass>();
            row.AttID = id;
            copy[keys[i]] = row;
        }
        return copy;
    }
}

[HarmonyPatch(typeof(TableData.commoneffectdata))]
static class CommonEffectTablePatch
{
    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.commoneffectdata.GetData))]
    static void GetData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.commoneffectdataclass> __result) =>
        HitEffectTables.InjectCommon(__result, "GetData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.commoneffectdata.GetNormalData))]
    static void GetNormalData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.commoneffectdataclass> __result) =>
        HitEffectTables.InjectCommon(__result, "GetNormalData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.commoneffectdata.GetPressData))]
    static void GetPressData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.commoneffectdataclass> __result) =>
        HitEffectTables.InjectCommon(__result, "GetPressData");
}

[HarmonyPatch(typeof(DataHelper.ThrowHitData), nameof(DataHelper.ThrowHitData.Init))]
static class ThrowHitTablePatch
{
    static void Postfix(DataHelper.ThrowHitData __instance) => HitEffectTables.InjectThrow(__instance);
}
