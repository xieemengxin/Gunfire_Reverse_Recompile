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
    /// <summary>survey_ids 文件里每行写一个表名（TableData 下的类名），就把那张表整张导出成 JSON。</summary>
    static void DumpTables(string flag)
    {
        var dir = Path.Combine(Plugin.StateDir, "tables");
        foreach (var line in File.ReadAllLines(flag))
        {
            var name = line.Trim();
            if (name == "") continue;
            try
            {
                var type = typeof(TableData.weapondata).Assembly.GetType("TableData." + name);
                var dict = type?.GetMethod("GetData", BindingFlags.Public | BindingFlags.Static)?.Invoke(null, null)
                               as Il2CppInterop.Runtime.InteropTypes.Il2CppObjectBase;
                if (dict == null)
                {
                    Plugin.L.LogWarning($"导出表 {name}: 找不到");
                    continue;
                }

                Directory.CreateDirectory(dir);
                var json = Newtonsoft.Json.JsonConvert.SerializeObject(dict.Cast<Il2CppSystem.Object>());
                File.WriteAllText(Path.Combine(dir, name + ".json"), json);
                Plugin.L.LogMessage($"导出表 {name}: {json.Length} 字符");
            }
            catch (Exception e)
            {
                Plugin.L.LogWarning($"导出表 {name} 失败: {e.InnerException?.Message ?? e.Message}");
            }
        }
    }

    /// <summary>资源路径 -> 资源包、资源包 -> 依赖包 两张索引，离线导出资源时用。</summary>
    static int resTick;

    /// <summary>每帧调用：存在 BepInEx/gfmod/dump_res 文件且索引已就绪时导出一次。索引是异步加载的，启动早期还是空的。</summary>
    public static void TickResourceIndex()
    {
        if (++resTick % 120 != 0) return;
        var flag = Path.Combine(Plugin.StateDir, "dump_res");
        if (!File.Exists(flag)) return;
        var paths = ABMapInfoManager.ResPath2ABNameDict;
        if (paths == null || paths.Count == 0) return;
        DumpResourceIndex();
        File.Delete(flag);
    }

    static void DumpResourceIndex()
    {
        try
        {
            var dir = Path.Combine(Plugin.StateDir, "tables");
            Directory.CreateDirectory(dir);
            var paths = ABMapInfoManager.ResPath2ABNameDict;
            var refs = ABMapInfoManager.ABName2RefABListDict;
            if (paths != null)
                File.WriteAllText(Path.Combine(dir, "respath2ab.json"),
                                  Newtonsoft.Json.JsonConvert.SerializeObject(paths.Cast<Il2CppSystem.Object>()));
            if (refs != null)
                File.WriteAllText(Path.Combine(dir, "abrefs.json"),
                                  Newtonsoft.Json.JsonConvert.SerializeObject(refs.Cast<Il2CppSystem.Object>()));
            Plugin.L.LogMessage($"导出资源索引：路径 {(paths == null ? -1 : paths.Count)} 条，依赖 {(refs == null ? -1 : refs.Count)} 条");
        }
        catch (Exception e)
        {
            Plugin.L.LogWarning($"导出资源索引失败: {e.Message}");
        }
    }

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
        DumpTables(flag);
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
