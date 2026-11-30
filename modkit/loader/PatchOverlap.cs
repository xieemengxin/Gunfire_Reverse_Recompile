// 补丁重叠检测（纯逻辑，loader.tests 离线测试）：同一个游戏方法被两个及以上"来源"（mod 的 C# 插件、平台自己、外部的 BepInEx 插件）补丁时，
// 按补丁的种类分级并给出日志 / 创意工坊的文字。读 Harmony 补丁信息的那一半在 CSharpPluginsGame.cs（PatchOverlapScan）。见 docs/csharp_plugins.md「多个 mod 补丁同一个函数」。
using System;
using System.Collections.Generic;
using System.Linq;

namespace GFMod.Loader;

public enum PatchKind { Prefix, Postfix, Transpiler, Finalizer, ILManipulator }

/// <summary>一个补丁：Harmony owner、种类、能不能跳过原函数（返回 bool 的 Prefix）、写不写结果（参数里有 ref __result）。</summary>
public sealed class PatchFact
{
    public string Owner = "";
    public PatchKind Kind;
    public bool CanSkipOriginal;
    public bool WritesResult;
    public string Method = "";      // 补丁方法（类型.方法），日志用
}

public sealed class PatchedMethodFacts
{
    public string Method = "";      // 被补丁的方法：类型::方法(参数类型)
    public List<PatchFact> Patches = new();
}

public enum OverlapLevel { Normal, High }

public sealed class PatchOverlapItem
{
    public string Method = "";
    public OverlapLevel Level;
    public List<string> Sources = new();       // 来源：mod id / "platform" / "external:<owner>"，排序
    public List<string> Kinds = new();         // "来源:种类"
    public string Reason = "";                 // 高风险的原因
}

public static class PatchOverlap
{
    public const string PlatformOwner = "gfmod.loader";
    public const string PluginOwnerPrefix = "gfmod.plugin.";
    public const string Platform = "platform";

    /// <summary>本次启动检测到的重叠（CSharpPluginsGame 填，创意工坊读）。</summary>
    public static List<PatchOverlapItem> Current = new();

    /// <summary>Harmony owner -> 来源：gfmod.plugin.&lt;mod&gt;.&lt;插件&gt; -> mod id（按已知 mod id 取最长匹配，mod id 不含点）；gfmod.loader -> platform；其它 -> external:&lt;owner&gt;。</summary>
    public static string SourceOf(string owner, ICollection<string> modIds)
    {
        if (owner == PlatformOwner) return Platform;
        if (owner != null && owner.StartsWith(PluginOwnerPrefix, StringComparison.Ordinal))
        {
            var rest = owner.Substring(PluginOwnerPrefix.Length);
            var dot = rest.IndexOf('.');
            var id = dot < 0 ? rest : rest.Substring(0, dot);
            if (modIds == null || modIds.Contains(id)) return id;
        }

        return "external:" + (owner ?? "?");
    }

    /// <summary>找出被两个及以上来源补丁的方法并分级。高：≥2 个来源有 Transpiler；或 ≥2 个来源有能跳过原函数的 Prefix；或 ≥2 个来源的 Postfix 写 __result。其余叠加为一般。</summary>
    public static List<PatchOverlapItem> Find(IEnumerable<PatchedMethodFacts> methods, ICollection<string> modIds)
    {
        var outp = new List<PatchOverlapItem>();
        foreach (var m in methods)
        {
            var bySource = m.Patches.GroupBy(p => SourceOf(p.Owner, modIds)).ToDictionary(g => g.Key, g => g.ToList(), StringComparer.Ordinal);
            if (bySource.Count < 2) continue;
            int Count(Func<PatchFact, bool> f) => bySource.Count(kv => kv.Value.Any(f));
            var reasons = new List<string>();
            if (Count(p => p.Kind is PatchKind.Transpiler or PatchKind.ILManipulator) >= 2) reasons.Add("多个来源都有 Transpiler");
            if (Count(p => p.Kind == PatchKind.Prefix && p.CanSkipOriginal) >= 2) reasons.Add("多个来源的 Prefix 都可能跳过原函数");
            if (Count(p => p.Kind == PatchKind.Postfix && p.WritesResult) >= 2) reasons.Add("多个来源的 Postfix 都改返回值");
            var item = new PatchOverlapItem
            {
                Method = m.Method,
                Level = reasons.Count > 0 ? OverlapLevel.High : OverlapLevel.Normal,
                Sources = bySource.Keys.OrderBy(s => s, StringComparer.Ordinal).ToList(),
                Kinds = bySource.OrderBy(kv => kv.Key, StringComparer.Ordinal)
                                .SelectMany(kv => kv.Value.Select(p => $"{kv.Key}:{KindText(p)}").Distinct()).ToList(),
                Reason = string.Join("；", reasons),
            };
            outp.Add(item);
        }

        return outp.OrderByDescending(x => x.Level).ThenBy(x => x.Method, StringComparer.Ordinal).ToList();
    }

    static string KindText(PatchFact p) => p.Kind switch
    {
        PatchKind.Prefix => p.CanSkipOriginal ? "prefix(skip)" : "prefix",
        PatchKind.Postfix => p.WritesResult ? "postfix(result)" : "postfix",
        PatchKind.Transpiler => "transpiler",
        PatchKind.Finalizer => "finalizer",
        _ => "ilmanipulator",
    };

    public static string LogLine(PatchOverlapItem o) =>
        $"GFDIAG csharp patch-overlap level={(o.Level == OverlapLevel.High ? "high" : "normal")} method={o.Method} owners=[{string.Join(",", o.Sources)}] kinds=[{string.Join(",", o.Kinds)}]" +
        (o.Reason.Length > 0 ? $" why={o.Reason}" : "");

    public static string SourceName(string source, bool zh) =>
        source == Platform ? (zh ? "平台" : "the platform") : source.StartsWith("external:", StringComparison.Ordinal) ? (zh ? "外部插件 " : "external plugin ") + source.Substring(9) : source;

    /// <summary>某个 mod 的详情里列的行："与 &lt;mod&gt;（或平台）修改了同一函数：&lt;方法&gt;（风险：高 / 一般）"。</summary>
    public static List<string> LinesFor(string modId, IEnumerable<PatchOverlapItem> items, bool zh)
    {
        var lines = new List<string>();
        foreach (var o in items)
        {
            if (!o.Sources.Contains(modId)) continue;
            var others = string.Join(zh ? "、" : ", ", o.Sources.Where(s => s != modId).Select(s => SourceName(s, zh)));
            var level = o.Level == OverlapLevel.High ? (zh ? "高" : "high") : (zh ? "一般" : "normal");
            lines.Add(zh ? $"与 {others} 修改了同一函数：{o.Method}（风险：{level}{(o.Reason.Length > 0 ? "，" + o.Reason : "")}）"
                         : $"Patches the same method as {others}: {o.Method} (risk: {level})");
        }

        return lines;
    }

    public static bool HasHigh(string modId, IEnumerable<PatchOverlapItem> items) => items.Any(o => o.Level == OverlapLevel.High && o.Sources.Contains(modId));
}
