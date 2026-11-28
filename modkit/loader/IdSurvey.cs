// ID 普查：把客户端所有以整数为键的配置表的键范围写到 BepInEx/gfmod/client_ids.json。
// 用来给各类 mod 内容选不与现有数据冲突的 ID 区间。只在存在 BepInEx/gfmod/survey_ids 这个文件时运行一次。
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text.Json;
using HarmonyLib;

namespace GFMod.Loader;

static class IdSurvey
{
    public static void Run()
    {
        var flag = Path.Combine(Plugin.StateDir, "survey_ids");
        if (!File.Exists(flag)) return;
        var result = new SortedDictionary<string, object>(StringComparer.Ordinal);
        foreach (var type in typeof(TableData.weapondata).Assembly.GetTypes())
        {
            if (type.Namespace != "TableData") continue;
            var method = type.GetMethod("GetData", BindingFlags.Public | BindingFlags.Static);
            if (method == null || !method.ReturnType.IsGenericType) continue;
            var args = method.ReturnType.GetGenericArguments();
            if (args.Length != 2 || args[0] != typeof(int)) continue;
            try
            {
                var dict = method.Invoke(null, null);
                if (dict == null) continue;
                var keys = new List<int>();
                var keyCollection = dict.GetType().GetProperty("Keys").GetValue(dict);
                var enumerator = keyCollection.GetType().GetMethod("GetEnumerator").Invoke(keyCollection, null);
                var moveNext = enumerator.GetType().GetMethod("MoveNext");
                var current = enumerator.GetType().GetProperty("Current");
                while ((bool)moveNext.Invoke(enumerator, null)) keys.Add((int)current.GetValue(enumerator));
                keys.Sort();
                result[type.Name] = new Dictionary<string, object>
                {
                    ["count"] = keys.Count,
                    ["min"] = keys.Count > 0 ? keys[0] : 0,
                    ["max"] = keys.Count > 0 ? keys[^1] : 0,
                    ["keys"] = keys
                };
            }
            catch (Exception e)
            {
                result[type.Name] = "error: " + (e.InnerException?.Message ?? e.Message);
            }
        }

        File.WriteAllText(Path.Combine(Plugin.StateDir, "client_ids.json"), JsonSerializer.Serialize(result));
        File.Delete(flag);
        Plugin.L.LogMessage($"ID 普查完成：{result.Count} 张表 -> client_ids.json");
    }
}

[HarmonyPatch(typeof(DataHelper.TableDataManager), nameof(DataHelper.TableDataManager.Init))]
static class IdSurveyPatch
{
    static void Postfix()
    {
        try
        {
            IdSurvey.Run();
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"ID 普查失败: {e}");
        }
    }
}
