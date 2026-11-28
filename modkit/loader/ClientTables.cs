// 客户端表：把 mod 声明的行加进游戏的 TableData 字典。
// 行以 base 行的浅拷贝为起点，只覆盖声明里给出的字段。
using System;
using System.Collections.Generic;
using System.Reflection;
using HarmonyLib;
using Il2CppInterop.Runtime.InteropTypes;

namespace GFMod.Loader;

static class ClientTables
{
    /// <summary>
    ///     按声明改武器行的攻击槽。克隆出来的行与 base 行共享 ItemSkillInfo 字典和里面的对象，
    ///     所以字典和被改的槽都要换成副本，不能改到 base。
    /// </summary>
    static void ApplySkills(DataHelper.itemdataclass row, int sid, SortedDictionary<int, SkillSlot> skills)
    {
        if (skills.Count == 0 || row.ItemSkillInfo == null) return;
        var copy = new Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.SItemSkillInfoSub>();
        foreach (var entry in row.ItemSkillInfo) copy[entry.Key] = entry.Value;

        foreach (var (slot, cfg) in skills)
        {
            if (!copy.ContainsKey(slot))
            {
                Plugin.L.LogError($"武器 {sid}: 没有攻击槽 {slot}");
                continue;
            }

            var sub = copy[slot].MemberwiseClone().Cast<DataHelper.SItemSkillInfoSub>();
            sub.HitSkill = cfg.Skill;
            if (cfg.Trigger != null) sub.HitSkillType = cfg.Trigger;
            copy[slot] = sub;
        }

        row.ItemSkillInfo = copy;
    }

    /// <summary>技能的两张参数表：从 base 行克隆。</summary>
    public static void InjectAttackData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.attackdataclass> table, string source)
    {
        if (!Plugin.Active || table == null) return;
        try
        {
            var lang = CurrentLanguage();
            var added = 0;
            foreach (var mod in Plugin.Scan.Mods)
            foreach (var a in mod.Attacks)
            {
                if (table.ContainsKey(a.Sid) || !table.ContainsKey(a.Base)) continue;
                var row = table[a.Base].MemberwiseClone().Cast<DataHelper.attackdataclass>();
                var name = Pick(a.Name, lang);
                if (name != null) row.Name = name;
                table[a.Sid] = row;
                added++;
            }

            if (added > 0) Plugin.L.LogMessage($"客户端技能表 attackdata（{source}）：补入 {added} 行");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"写 attackdata 失败（{source}）: {e}");
        }
    }

    public static void InjectSkillInfo(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.skillinfoclass> table, string source)
    {
        if (!Plugin.Active || table == null) return;
        try
        {
            var lang = CurrentLanguage();
            var added = 0;
            foreach (var mod in Plugin.Scan.Mods)
            foreach (var a in mod.Attacks)
            {
                if (table.ContainsKey(a.Sid) || !table.ContainsKey(a.Base)) continue;
                var row = table[a.Base].MemberwiseClone().Cast<DataHelper.skillinfoclass>();
                var name = Pick(a.Name, lang);
                if (name != null) row.Name = name;
                table[a.Sid] = row;
                added++;
            }

            if (added > 0) Plugin.L.LogMessage($"客户端技能表 skillinfo（{source}）：补入 {added} 行");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"写 skillinfo 失败（{source}）: {e}");
        }
    }

    /// <summary>
    ///     新怪物的 monsterdata 行（五个模式各一张表，行类型相同）：克隆 base 行，改名字、DataSID（= SID / 10）和模型号。
    ///     这个模式的表里没有 base 的话不补（该模式里这只怪不会出现）。
    /// </summary>
    public static void InjectMonsterData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.monsterdataclass> table, string source)
    {
        if (!Plugin.Active || table == null) return;
        try
        {
            var lang = CurrentLanguage();
            var added = 0;
            foreach (var mod in Plugin.Scan.Mods)
            foreach (var m in mod.Monsters)
            {
                if (table.ContainsKey(m.Sid) || !table.ContainsKey(m.Base)) continue;
                var row = table[m.Base].MemberwiseClone().Cast<DataHelper.monsterdataclass>();
                var name = Pick(m.Name, lang);
                if (name != null) row.Name = name;
                row.DataSID = m.DataSid;
                if (m.Shape > 0) row.ModelID = m.Shape;
                table[m.Sid] = row;
                added++;
            }

            if (added > 0) Plugin.L.LogMessage($"客户端怪物表 {source}：补入 {added} 行");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"写怪物表失败（{source}）: {e}");
        }
    }

    /// <summary>按 DataSID 的 monsterconfig_16：关卡预加载按 DataSID 查模型号，新怪的 DataSID 需要有行。行克隆自 base 怪的 DataSID。</summary>
    public static void InjectMonsterConfig(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.monsterconfigclass> table, string source)
    {
        if (!Plugin.Active || table == null) return;
        try
        {
            var lang = CurrentLanguage();
            var added = 0;
            foreach (var mod in Plugin.Scan.Mods)
            foreach (var m in mod.Monsters)
            {
                var baseDataSid = BaseDataSid(m.Base);
                if (table.ContainsKey(m.DataSid) || baseDataSid == 0 || !table.ContainsKey(baseDataSid)) continue;
                var row = table[baseDataSid].MemberwiseClone().Cast<DataHelper.monsterconfigclass>();
                var name = Pick(m.Name, lang);
                if (name != null) row.Name = name;
                if (m.Shape > 0) row.Shape = m.Shape;
                table[m.DataSid] = row;
                added++;
            }

            if (added > 0) Plugin.L.LogMessage($"客户端表 monsterconfig_16（{source}）：补入 {added} 行");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"写 monsterconfig_16 失败（{source}）: {e}");
        }
    }

    public static void InjectMonsterFlaw(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.monsterflawdataclass> table, string source)
    {
        if (!Plugin.Active || table == null) return;
        try
        {
            var added = 0;
            foreach (var mod in Plugin.Scan.Mods)
            foreach (var m in mod.Monsters)
            {
                var baseDataSid = BaseDataSid(m.Base);
                if (table.ContainsKey(m.DataSid) || baseDataSid == 0 || !table.ContainsKey(baseDataSid)) continue;
                table[m.DataSid] = table[baseDataSid].MemberwiseClone().Cast<DataHelper.monsterflawdataclass>();
                added++;
            }

            if (added > 0) Plugin.L.LogMessage($"客户端表 monsterflawdata（{source}）：补入 {added} 行");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"写 monsterflawdata 失败（{source}）: {e}");
        }
    }

    /// <summary>base 怪（实例 SID）的 DataSID：从 monsterdata 表里读，任何一个模式有它就行。</summary>
    static int BaseDataSid(int baseSid)
    {
        foreach (var get in new Func<Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.monsterdataclass>>[]
                 {
                     TableData.monsterdata_3001.GetNormalData, TableData.monsterdata_3004.GetNormalData,
                     TableData.monsterdata_3008.GetNormalData, TableData.monsterdata_3011.GetNormalData,
                     TableData.monsterdata_3020.GetNormalData
                 })
        {
            var table = get();
            if (table != null && table.ContainsKey(baseSid)) return table[baseSid].DataSID;
        }

        return 0;
    }

    /// <summary>
    ///     新关卡的 levelconfigdata 行（名字、图标说明等只用于显示）：克隆自 like 关；没有指定时挑同幕、同游戏类型（id 百位）里 id 最小的原版关，
    ///     再不行取同幕任意一个。
    /// </summary>
    public static void InjectLevelConfig(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.levelconfigdataclass> table, string source)
    {
        if (!Plugin.Active || table == null) return;
        try
        {
            var lang = CurrentLanguage();
            var added = 0;
            foreach (var mod in Plugin.Scan.Mods)
            foreach (var l in mod.Levels)
            {
                if (table.ContainsKey(l.Id)) continue;
                var like = l.Like != 0 && table.ContainsKey(l.Like) ? l.Like : PickLikeLevel(table, l.Id);
                if (like == 0) continue;
                var row = table[like].MemberwiseClone().Cast<DataHelper.levelconfigdataclass>();
                row.LevelID = l.Id;
                var name = Pick(l.Name, lang);
                if (name != null) row.Name = name;
                table[l.Id] = row;
                added++;
            }

            if (added > 0) Plugin.L.LogMessage($"客户端关卡表 levelconfigdata（{source}）：补入 {added} 行");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"写 levelconfigdata 失败（{source}）: {e}");
        }
    }

    public static int PickLikeLevel(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.levelconfigdataclass> table, int id)
    {
        int layer = id / 100000 % 10, type = id / 100 % 10, sameLayer = 0, sameBoth = 0;
        foreach (var entry in table)
        {
            var key = entry.Key;
            if (key / 1000000 == 8 || key / 100000 % 10 != layer) continue;
            if (sameLayer == 0 || key < sameLayer) sameLayer = key;
            if (key / 100 % 10 == type && (sameBoth == 0 || key < sameBoth)) sameBoth = key;
        }

        return sameBoth != 0 ? sameBoth : sameLayer;
    }

    const string TextTablePrefix = "normaltextdata_";
    const int SampleSize = 64;

    static bool SameEntries(Il2CppSystem.Collections.Generic.Dictionary<string, string> table,
                            List<KeyValuePair<string, string>> sample)
    {
        foreach (var entry in sample)
            if (!table.ContainsKey(entry.Key) || table[entry.Key] != entry.Value)
                return false;
        return true;
    }
    static readonly string[] Fallback = { "default", "English", "SimpleCN" };

    /// <summary>
    ///     把 mod 的行加进一份武器表。游戏每次取表拿到的都是新字典，所以不能改一次了事，
    ///     而是在取表函数返回时补进去（见下面的补丁）。幂等。
    /// </summary>
    public static void Inject(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.itemdataclass> table, string source)
    {
        if (!Plugin.Active || table == null) return;
        try
        {
            var lang = CurrentLanguage();
            var added = 0;

            foreach (var mod in Plugin.Scan.Mods)
            foreach (var w in mod.Weapons)
            {
                if (table.ContainsKey(w.Sid)) continue;
                if (!table.ContainsKey(w.Base))
                {
                    Plugin.L.LogError($"mod '{mod.Id}' 武器 {w.Sid}: 客户端表里没有 base {w.Base}");
                    continue;
                }

                var row = table[w.Base].MemberwiseClone().Cast<DataHelper.itemdataclass>();
                row.ID = w.Sid;
                var name = Pick(w.Name, lang);
                var desc = Pick(w.Desc, lang);
                if (name != null) row.Name = name;
                if (desc != null) row.Desc = desc;
                ApplySkills(row, w.Sid, w.Skills);
                Looks.Register(mod, w, row);
                table[w.Sid] = row;
                added++;
            }

            // 对原版武器的修改：按 mod 顺序、声明顺序依次改到这份表的行上
            var patched = 0;
            foreach (var mod in Plugin.Scan.Mods)
            foreach (var p in mod.Patches)
            {
                if (!table.ContainsKey(p.Sid))
                {
                    Plugin.L.LogError($"mod '{mod.Id}' 要修改的武器 {p.Sid} 不在客户端表里");
                    continue;
                }

                var row = table[p.Sid];
                var name = p.Name == null ? null : Pick(p.Name, lang);
                var desc = p.Desc == null ? null : Pick(p.Desc, lang);
                if (name != null) row.Name = name;
                if (desc != null) row.Desc = desc;
                ApplySkills(row, p.Sid, p.Skills);
                patched++;
            }

            if (added > 0 || patched > 0)
                Plugin.L.LogMessage($"客户端武器表（{source}，语言 {lang}）：补入 {added} 行，修改 {patched} 处，总行数 {table.Count}");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"写客户端表失败（{source}）: {e}");
        }
    }

    static readonly Dictionary<int, string> LanguageCodes = new();

    /// <summary>
    ///     当前语言的代号（SimpleCN / English / ...），即游戏文本表 TableData.normaltextdata_&lt;代号&gt; 的后缀。
    ///     游戏只给语言版本号和显示名，这里靠"当前语言的文本字典就是哪张表的数据"来反查，不维护对照表。
    /// </summary>
    static string CurrentLanguage()
    {
        try
        {
            var manager = UI.LanguageManager.Instance;
            if (manager == null) return "";
            var version = manager.LanguageVersion;
            if (LanguageCodes.TryGetValue(version, out var cached)) return cached;

            // 游戏给当前语言的是一份拷贝，所以按内容比：取当前字典的前若干条，哪张文本表里这些条目完全相同就是哪种语言
            var code = "";
            var current = Singleton<DataHelper.MultilanguageData>.Instance?.GetNormalTextData(version, false);
            if (current != null && current.Count > 0)
            {
                var sample = new List<KeyValuePair<string, string>>();
                foreach (var entry in current)
                {
                    sample.Add(new KeyValuePair<string, string>(entry.Key, entry.Value));
                    if (sample.Count >= SampleSize) break;
                }

                var candidates = new List<Type>();
                foreach (var type in typeof(TableData.weapondata).Assembly.GetTypes())
                    if (type.Namespace == "TableData" && type.Name.StartsWith(TextTablePrefix))
                        candidates.Add(type);
                candidates.Sort((a, b) => a.Name.Length != b.Name.Length
                                              ? a.Name.Length.CompareTo(b.Name.Length)
                                              : string.CompareOrdinal(a.Name, b.Name));

                foreach (var type in candidates)
                {
                    var data = (type.GetMethod("GetData", BindingFlags.Public | BindingFlags.Static)?.Invoke(null, null)
                                    as Il2CppObjectBase)?.Cast<Il2CppSystem.Collections.Generic.Dictionary<string, string>>();
                    if (data == null || !SameEntries(data, sample)) continue;
                    code = type.Name.Substring(TextTablePrefix.Length).Split('_')[0];
                    break;
                }
            }

            if (code == "")
                Plugin.L.LogWarning($"没能确定当前语言的代号（版本 {version}，显示名 {manager.GetCurLanguageName()}），文本按回退顺序选取");
            LanguageCodes[version] = code;
            return code;
        }
        catch (Exception e)
        {
            Plugin.L.LogWarning($"读取当前语言失败: {e.Message}");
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

[HarmonyPatch(typeof(TableData.weapondata))]
static class WeaponTablePatch
{
    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.weapondata.GetData))]
    static void GetData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.itemdataclass> __result) =>
        ClientTables.Inject(__result, "GetData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.weapondata.GetNormalData))]
    static void GetNormalData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.itemdataclass> __result) =>
        ClientTables.Inject(__result, "GetNormalData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.weapondata.GetPressData))]
    static void GetPressData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.itemdataclass> __result) =>
        ClientTables.Inject(__result, "GetPressData");
}

[HarmonyPatch(typeof(TableData.attackdata))]
static class AttackTablePatch
{
    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.attackdata.GetData))]
    static void GetData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.attackdataclass> __result) =>
        ClientTables.InjectAttackData(__result, "GetData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.attackdata.GetNormalData))]
    static void GetNormalData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.attackdataclass> __result) =>
        ClientTables.InjectAttackData(__result, "GetNormalData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.attackdata.GetPressData))]
    static void GetPressData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.attackdataclass> __result) =>
        ClientTables.InjectAttackData(__result, "GetPressData");
}

[HarmonyPatch(typeof(TableData.skillinfo))]
static class SkillInfoTablePatch
{
    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.skillinfo.GetData))]
    static void GetData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.skillinfoclass> __result) =>
        ClientTables.InjectSkillInfo(__result, "GetData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.skillinfo.GetNormalData))]
    static void GetNormalData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.skillinfoclass> __result) =>
        ClientTables.InjectSkillInfo(__result, "GetNormalData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.skillinfo.GetPressData))]
    static void GetPressData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.skillinfoclass> __result) =>
        ClientTables.InjectSkillInfo(__result, "GetPressData");
}

[HarmonyPatch]
static class MonsterTablePatch
{
    static IEnumerable<MethodBase> TargetMethods()
    {
        foreach (var type in new[]
                 {
                     typeof(TableData.monsterdata_3001), typeof(TableData.monsterdata_3004), typeof(TableData.monsterdata_3008),
                     typeof(TableData.monsterdata_3011), typeof(TableData.monsterdata_3020)
                 })
        foreach (var name in new[] { "GetData", "GetNormalData", "GetPressData" })
            yield return AccessTools.Method(type, name);
    }

    [HarmonyPostfix]
    static void Post(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.monsterdataclass> __result, MethodBase __originalMethod) =>
        ClientTables.InjectMonsterData(__result, __originalMethod.DeclaringType?.Name + "." + __originalMethod.Name);
}

[HarmonyPatch(typeof(TableData.monsterconfig_16))]
static class MonsterConfigTablePatch
{
    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.monsterconfig_16.GetData))]
    static void GetData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.monsterconfigclass> __result) =>
        ClientTables.InjectMonsterConfig(__result, "GetData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.monsterconfig_16.GetNormalData))]
    static void GetNormalData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.monsterconfigclass> __result) =>
        ClientTables.InjectMonsterConfig(__result, "GetNormalData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.monsterconfig_16.GetPressData))]
    static void GetPressData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.monsterconfigclass> __result) =>
        ClientTables.InjectMonsterConfig(__result, "GetPressData");
}

[HarmonyPatch(typeof(TableData.monsterflawdata))]
static class MonsterFlawTablePatch
{
    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.monsterflawdata.GetData))]
    static void GetData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.monsterflawdataclass> __result) =>
        ClientTables.InjectMonsterFlaw(__result, "GetData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.monsterflawdata.GetNormalData))]
    static void GetNormalData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.monsterflawdataclass> __result) =>
        ClientTables.InjectMonsterFlaw(__result, "GetNormalData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.monsterflawdata.GetPressData))]
    static void GetPressData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.monsterflawdataclass> __result) =>
        ClientTables.InjectMonsterFlaw(__result, "GetPressData");
}

[HarmonyPatch(typeof(TableData.levelconfigdata))]
static class LevelConfigTablePatch
{
    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.levelconfigdata.GetData))]
    static void GetData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.levelconfigdataclass> __result) =>
        ClientTables.InjectLevelConfig(__result, "GetData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.levelconfigdata.GetNormalData))]
    static void GetNormalData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.levelconfigdataclass> __result) =>
        ClientTables.InjectLevelConfig(__result, "GetNormalData");

    [HarmonyPostfix]
    [HarmonyPatch(nameof(TableData.levelconfigdata.GetPressData))]
    static void GetPressData(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.levelconfigdataclass> __result) =>
        ClientTables.InjectLevelConfig(__result, "GetPressData");
}
