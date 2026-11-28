// 资源请求跟踪：BepInEx/gfmod/trace_res 文件里每行写一个子串，游戏通过资源管理器请求的路径只要包含其中之一
// 就记一条日志（每个"方法+路径"只记一次）。用来摸清某类资源是经哪个入口、按什么路径加载的。没有这个文件时不装钩子。
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using HarmonyLib;

namespace GFMod.Loader;

static class ResTrace
{
    static string[] filters = Array.Empty<string>();
    static readonly HashSet<string> Seen = new();

    public static void Install(Harmony harmony)
    {
        var file = Path.Combine(Plugin.StateDir, "trace_res");
        if (!File.Exists(file)) return;
        filters = File.ReadAllLines(file).Select(l => l.Trim()).Where(l => l != "").ToArray();
        if (filters.Length == 0) return;

        var prefix = new HarmonyMethod(typeof(ResTrace).GetMethod(nameof(PathPrefix), BindingFlags.Static | BindingFlags.NonPublic));
        var patched = 0;
        foreach (var method in typeof(GameCoder.Engine.DYResourceManager).GetMethods(BindingFlags.Public | BindingFlags.Static | BindingFlags.DeclaredOnly))
        {
            var ps = method.GetParameters();
            if (method.IsGenericMethod || ps.Length == 0 || ps[0].ParameterType != typeof(string)) continue;
            if (!(method.Name.StartsWith("Load") || method.Name.StartsWith("Create") || method.Name == "IsAssetExists")) continue;
            try
            {
                harmony.Patch(method, prefix: prefix);
                patched++;
            }
            catch (Exception e)
            {
                Plugin.L.LogWarning($"资源跟踪：无法监视 {method.Name}: {e.Message}");
            }
        }

        Plugin.L.LogMessage($"资源跟踪：监视 {patched} 个入口，过滤词 {string.Join(" | ", filters)}");
    }

    static void PathPrefix(MethodBase __originalMethod, string __0)
    {
        if (__0 == null) return;
        foreach (var f in filters)
        {
            if (__0.IndexOf(f, StringComparison.OrdinalIgnoreCase) < 0) continue;
            if (Seen.Add(__originalMethod.Name + "|" + __0)) Plugin.L.LogInfo($"资源请求 {__originalMethod.Name}: {__0}");
            return;
        }
    }
}
