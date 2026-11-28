// 客户端表：把 mod 声明的行加进游戏的 TableData 字典。
// 行以 base 行的浅拷贝为起点，只覆盖声明里给出的字段。
using System;
using System.Collections.Generic;
using HarmonyLib;

namespace GFMod.Loader;

static class ClientTables
{
    static readonly string[] Fallback = { "default", "English", "SimpleCN" };

    /// <summary>幂等：行不在就加，在就只刷新文本（语言切换后再调一次即可）。</summary>
    public static void Apply(string when)
    {
        if (!Plugin.Active) return;
        try
        {
            var lang = CurrentLanguage();
            var table = TableData.weapondata.GetData();
            int added = 0, refreshed = 0;

            foreach (var mod in Plugin.Scan.Mods)
            foreach (var w in mod.Weapons)
            {
                DataHelper.itemdataclass row;
                if (table.ContainsKey(w.Sid))
                {
                    row = table[w.Sid];
                    refreshed++;
                }
                else
                {
                    if (!table.ContainsKey(w.Base))
                    {
                        Plugin.L.LogError($"mod '{mod.Id}' 武器 {w.Sid}: 客户端表里没有 base {w.Base}");
                        continue;
                    }

                    row = table[w.Base].MemberwiseClone().Cast<DataHelper.itemdataclass>();
                    row.ID = w.Sid;
                    table[w.Sid] = row;
                    added++;
                }

                var name = Pick(w.Name, lang);
                var desc = Pick(w.Desc, lang);
                if (name != null) row.Name = name;
                if (desc != null) row.Desc = desc;
            }

            Plugin.L.LogMessage($"客户端武器表（{when}，语言 {lang}）：新增 {added}，刷新 {refreshed}，总行数 {table.Count}");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"写客户端表失败（{when}）: {e}");
        }
    }

    static string CurrentLanguage()
    {
        try
        {
            return UI.LanguageManager.Instance?.GetCurLanguageName() ?? "";
        }
        catch
        {
            return "";
        }
    }

    static string Pick(Dictionary<string, string> texts, string lang)
    {
        if (texts == null || texts.Count == 0) return null;
        if (!string.IsNullOrEmpty(lang) && texts.TryGetValue(lang, out var hit)) return hit;
        foreach (var key in Fallback)
            if (texts.TryGetValue(key, out hit))
                return hit;
        foreach (var value in texts.Values) return value;
        return null;
    }
}

[HarmonyPatch(typeof(DataHelper.TableDataManager), nameof(DataHelper.TableDataManager.Init))]
static class TableInitPatch
{
    static void Postfix() => ClientTables.Apply("TableDataManager.Init");
}

[HarmonyPatch(typeof(DataHelper.ItemData), nameof(DataHelper.ItemData.Init))]
static class ItemDataInitPatch
{
    static void Prefix() => ClientTables.Apply("ItemData.Init");
}

[HarmonyPatch(typeof(DataHelper.TableDataManager), nameof(DataHelper.TableDataManager.UpdateLanguage))]
static class UpdateLanguagePatch
{
    static void Postfix() => ClientTables.Apply("UpdateLanguage");
}
