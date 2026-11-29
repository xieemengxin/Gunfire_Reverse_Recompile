// 常驻诊断："检测到资源缺失！建议您检测客户端的完整性…"（大厅顶部红色提示）的来源。
// IDA 依据：提示控件 CheckResTips 的数据来自 DYResourceManager.LoseResource(path)——Load / LoadAsync / CreateObjectAsync(Right) / LoadAsyncObjectList / LoadSubSprite(InAtlas) /
// LoadFontAsset / BindObject / SaveAssetBundle 在"按路径找不到包（DetectAssetBundle 返回空）或包里取不到资产"时调用它，累加 loseResourceCount；
// UIScriptManager.ShowLoseResTips 据此显示提示，点提示 -> CheckResTips.Click -> ClearLoseResource + HideLoseResTips。
// 所以任何一个经原版加载入口、最终找不到的路径（包括 mod 往各表补行时给的路径）都会触发它。这里在 LoseResource 与 ShowLoseResTips 上各挂一个只读前缀，记：
//   GFDIAG res-miss path=<路径> owner=<它属于哪个 mod / 哪个编号（按路径里的数字匹配 mod 声明的编号）> via=<调用栈前几帧>
//   GFDIAG integrity-warning count=<累计缺失路径数> first=<前几个路径>
// 每个路径只记一次。没有任何 mod 编号匹配时 owner=none（即与 mod 无关的原版 / 其它插件的缺失）。
using System;
using System.Collections.Generic;
using System.Linq;
using HarmonyLib;

namespace GFMod.Loader;

static class ResMissDiag
{
    static readonly HashSet<string> Seen = new(StringComparer.Ordinal);
    static readonly List<string> Order = new();
    static Dictionary<string, string> idOwners;

    /// <summary>mod 声明的编号 -> "mod:表:编号"。路径里的数字段与之相等即认为属于它。</summary>
    static Dictionary<string, string> IdOwners()
    {
        if (idOwners != null) return idOwners;
        idOwners = new Dictionary<string, string>(StringComparer.Ordinal);
        if (Plugin.Scan == null) return idOwners;
        void Add(int id, string mod, string what) { if (id > 0) idOwners.TryAdd(id.ToString(), $"{mod}:{what}:{id}"); }
        foreach (var m in Plugin.Scan.Mods)
        {
            foreach (var w in m.Weapons) Add(w.Sid, m.Id, "weapon");
            foreach (var a in m.Attacks) Add(a.Sid, m.Id, "attack");
            foreach (var s in m.Skills) Add(s.Sid, m.Id, "skill");
            foreach (var h in m.Heroes) { Add(h.Sid, m.Id, "hero"); Add(h.Shape, m.Id, "hero-shape"); Add(h.Career, m.Id, "hero-career"); }
            foreach (var mo in m.Monsters) { Add(mo.Sid, m.Id, "monster"); Add(mo.Shape, m.Id, "monster-shape"); }
            foreach (var l in m.Levels) Add(l.Id, m.Id, "level");
            foreach (var mp in m.Maps) Add(mp.Id, m.Id, "map");
        }

        return idOwners;
    }

    public static string OwnerOf(string path)
    {
        var owners = IdOwners();
        if (path.IndexOf(ModIcons.Marker, StringComparison.Ordinal) >= 0) return "mod-icon-marker";
        var i = 0;
        while (i < path.Length)
        {
            if (!char.IsDigit(path[i])) { i++; continue; }
            var j = i;
            while (j < path.Length && char.IsDigit(path[j])) j++;
            if (owners.TryGetValue(path.Substring(i, j - i), out var o)) return o;
            i = j;
        }

        return "none";
    }

    public static void OnLose(string path)
    {
        try
        {
            if (string.IsNullOrEmpty(path) || !Seen.Add(path)) return;
            Order.Add(path);
            var frames = (Environment.StackTrace ?? "").Split('\n').Select(l => l.Trim()).Where(l => l.StartsWith("at ", StringComparison.Ordinal) && !l.Contains("ResMissDiag") && !l.Contains("DMD<") && !l.Contains("Harmony"))
                .Take(6).Select(l => l.Length > 90 ? l.Substring(0, 90) : l);
            Plugin.L.LogMessage($"GFDIAG res-miss path={path} owner={OwnerOf(path)} via=[{string.Join(" < ", frames)}]");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"GFDIAG res-miss diag-failed {e.Message}");
        }
    }

    public static void OnWarning(string via)
    {
        Plugin.L.LogMessage($"GFDIAG integrity-warning via={via} count={Order.Count} first=[{string.Join(" ; ", Order.Take(12).Select(p => p + " (" + OwnerOf(p) + ")"))}]");
    }
}

[HarmonyPatch(typeof(GameCoder.Engine.DYResourceManager), nameof(GameCoder.Engine.DYResourceManager.LoseResource))]
static class LoseResourceDiagPatch
{
    static void Prefix(string pathOrName) => ResMissDiag.OnLose(pathOrName);
}

[HarmonyPatch(typeof(UIScript.UIScriptManager), nameof(UIScript.UIScriptManager.ShowLoseResTips))]
static class ShowLoseResTipsDiagPatch
{
    static void Prefix() => ResMissDiag.OnWarning("UIScriptManager.ShowLoseResTips");
}
