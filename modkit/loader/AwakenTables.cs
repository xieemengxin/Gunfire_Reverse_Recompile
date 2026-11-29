// 觉醒（@awaken）的客户端表：talentdata 每个觉醒一行（从无参构造开始填）。
// 键 = 觉醒 SID（逻辑层 CTalent 的技能号）；Type = 树（1–3，herodata.TalentIconInfo 的键，与逻辑层 m_TalentType 一致）；Career = 英雄的 Career；
// UpLevel = 最大等级 - 1（只能是 0 或 2：选择面板每个选项只有 3 个等级槽）；TalentDescDic 1..最大等级（Desc 与 BriefDesc 用同一条）；IconID -> icondata（ModIcons）。
// 客户端没有按 Career 建的索引（TalentData.Init 只存整张表，按 Career / Type 的查询每次全表扫），所以只要在表的三个取数入口补行。
// 所有客户端都要有同一套行（结算页对缺行不判空）——mod 指纹保证双方装的是同一份 mod。依据：modkit/dev/build/awaken/client/NOTES.md、docs/hero_from_scratch.md「觉醒」。
using System;
using HarmonyLib;

namespace GFMod.Loader;

static class AwakenTables
{
    public static void Inject(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.talentdataclass> table, string source)
    {
        if (!Plugin.Active || table == null) return;
        try
        {
            var lang = ClientTables.CurrentLanguageCode();
            var added = 0;
            foreach (var row in AwakenState.Rows)
            {
                if (table.ContainsKey(row.Sid)) continue;
                var hero = HeroScratch.Find(row.Hero);
                if (hero == null) continue;
                var r = new DataHelper.talentdataclass();
                r.ID = row.Sid;
                r.Name = ModSkills.Text(row.Name, lang) ?? ("awaken" + row.Sid);
                r.IconID = ModIcons.AwakenIconId(row, hero);
                r.Type = row.Tree;
                r.Career = hero.Career;
                r.UpLevel = row.MaxLevel - 1;
                var levels = Texts(row, lang);
                var dict = new Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.STalentDescSub>();
                for (var k = 1; k <= row.MaxLevel; k++)
                {
                    var one = new DataHelper.STalentDescSub();
                    one.Level = k;
                    one.Desc = levels[k - 1];
                    one.BriefDesc = levels[k - 1];
                    one.UpCost = 0;
                    dict[k] = one;
                }

                r.TalentDescDic = dict;
                r.Desc = levels[row.MaxLevel - 1];      // 概述（tooltip、头像、被动图鉴）：满级的说明
                r.Rare = 0;
                r.PassiveMap = 0;
                r.CommonTalent = 0;
                table[row.Sid] = r;
                added++;
            }

            if (added > 0) HeroScratch.Diag("talentdata-" + source, $"talentdata {source}: added {added} rows", 3);
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"写 talentdata 失败（{source}）: {e}");
        }
    }

    /// <summary>每级一条说明（当前语言；缺语言取 SimpleCN / default / 任一；没有就空串）。</summary>
    static string[] Texts(AwakenRow row, string lang)
    {
        var outp = new string[row.MaxLevel];
        System.Collections.Generic.List<string> pick = null;
        if (lang != null) row.Desc.TryGetValue(lang, out pick);
        if (pick == null) row.Desc.TryGetValue("SimpleCN", out pick);
        if (pick == null) row.Desc.TryGetValue("default", out pick);
        if (pick == null)
            foreach (var v in row.Desc.Values) { pick = v; break; }
        for (var i = 0; i < outp.Length; i++) outp[i] = pick != null && i < pick.Count ? pick[i] : "";
        return outp;
    }

    /// <summary>等级被动的说明（只有一级）。</summary>
    public static string GradeText(AwakenRow grade, string lang) => Texts(grade, lang)[0];
}

[HarmonyPatch(typeof(TableData.talentdata))]
static class AwakenTablePatch
{
    [HarmonyPostfix, HarmonyPatch(nameof(TableData.talentdata.GetData))]
    static void GetData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.talentdataclass> __result) => AwakenTables.Inject(__result, "GetData");

    [HarmonyPostfix, HarmonyPatch(nameof(TableData.talentdata.GetNormalData))]
    static void GetNormalData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.talentdataclass> __result) => AwakenTables.Inject(__result, "GetNormalData");

    [HarmonyPostfix, HarmonyPatch(nameof(TableData.talentdata.GetPressData))]
    static void GetPressData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.talentdataclass> __result) => AwakenTables.Inject(__result, "GetPressData");
}
