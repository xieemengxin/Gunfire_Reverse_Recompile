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
    /// <summary>配置 Diag.HideResMissTip（缺省 true）：不显示大厅的"检测到资源缺失"提示。是不是真缺失由日志判断（res-miss / integrity-warning suppressed）。</summary>
    public static bool HideTip = true;
    /// <summary>本次运行经 LoseResource 记下的缺失路径与归属（创意工坊状态条 / mod 详情用）。</summary>
    public static readonly List<(string Path, string Owner)> Entries = new();
    static string lastSuppressed = "";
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
            Entries.Add((path, OwnerOf(path)));
            var frames = (Environment.StackTrace ?? "").Split('\n').Select(l => l.Trim()).Where(l => l.StartsWith("at ", StringComparison.Ordinal) && !l.Contains("ResMissDiag") && !l.Contains("DMD<") && !l.Contains("Harmony"))
                .Take(6).Select(l => l.Length > 90 ? l.Substring(0, 90) : l);
            Plugin.L.LogMessage($"GFDIAG res-miss path={path} owner={OwnerOf(path)} via=[{string.Join(" < ", frames)}]");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"GFDIAG res-miss diag-failed {e.Message}");
        }
    }

    static object Static(string name)
    {
        var t = typeof(GameCoder.Engine.DYResourceManager);
        const System.Reflection.BindingFlags F = System.Reflection.BindingFlags.Static | System.Reflection.BindingFlags.Public | System.Reflection.BindingFlags.NonPublic;
        try
        {
            var p = t.GetProperty(name, F);
            if (p != null) return p.GetValue(null);
            var f = t.GetField(name, F);
            return f != null ? f.GetValue(null) : "(no member)";
        }
        catch (Exception e) { return "(err " + e.GetType().Name + ")"; }
    }

    /// <summary>IsLoseResource 的判定读这三个静态量：loseResourceCount >= maxloseResourceCount，或 needShowLoseResource；再加 loseResources 字典里的路径。</summary>
    public static string Fields()
    {
        var keys = "";
        try
        {
            var dict = Static("loseResources") as Il2CppSystem.Collections.Generic.Dictionary<string, int>;
            if (dict != null)
            {
                var arr = new Il2CppInterop.Runtime.InteropTypes.Arrays.Il2CppStringArray(dict.Count);
                dict.Keys.CopyTo(arr, 0);
                var list = new List<string>();
                for (var i = 0; i < arr.Length && i < 20; i++) list.Add(arr[i]);
                keys = $" dictCount={dict.Count} keys=[{string.Join(" ; ", list)}]";
            }
            else keys = " loseResources=" + (Static("loseResources") ?? "null");
        }
        catch (Exception e) { keys = " keys-failed=" + e.GetType().Name; }
        return $"loseResourceCount={Static("loseResourceCount")} maxloseResourceCount={Static("maxloseResourceCount")} needShowLoseResource={Static("needShowLoseResource")}{keys}";
    }

    static string lastWarn = "";

    /// <summary>属于某个 mod 的缺失（owner 形如 "<mod>:<表>:<编号>"）。</summary>
    public static List<string> PathsOf(string modId) => Entries.Where(e => e.Owner.StartsWith(modId + ":", StringComparison.Ordinal)).Select(e => $"{e.Path}  ({e.Owner})").ToList();

    public static int UnrelatedCount => Entries.Count(e => e.Owner == "none");

    /// <summary>原本会显示提示的那一刻：记一条 suppressed（状态变化才记），并让已显示的收起（游戏自己的 HideLoseResTips，只影响这条 UI）。</summary>
    public static void OnSuppressed(string via)
    {
        try
        {
            var f = Fields();
            var key = via + f;
            if (key != lastSuppressed)
            {
                lastSuppressed = key;
                Plugin.L.LogMessage($"GFDIAG integrity-warning suppressed via={via} count={Entries.Count} {f} paths=[{string.Join(" ; ", Entries.Take(12).Select(e => e.Path + " (" + e.Owner + ")"))}]");
            }

            UIScript.UIScriptManager.HideLoseResTips();
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"GFDIAG integrity-warning suppress-failed {e.Message}");
        }
    }
    static bool earlyInstalled;

    /// <summary>
    ///     Plugin.Load 的第一件事：先把 LoseResource / IsLoseResource / ShowLoseResTips 的诊断补丁装上（任何其它初始化之前）。
    ///     这一刻不读游戏静态量（类可能还没初始化，读它有风险）；之后在 Timeline() 各阶段 dump。逐类补丁循环会再装一次，日志已去重。
    /// </summary>
    public static void InstallEarly()
    {
        if (earlyInstalled) return;
        earlyInstalled = true;
        try
        {
            var harmony = new Harmony("gfmod.resmiss");
            harmony.CreateClassProcessor(typeof(LoseResourceDiagPatch)).Patch();
            harmony.CreateClassProcessor(typeof(IsLoseResourceDiagPatch)).Patch();
            harmony.CreateClassProcessor(typeof(ShowLoseResTipsDiagPatch)).Patch();
            harmony.CreateClassProcessor(typeof(SceneRuleShowLoseResTipsDiagPatch)).Patch();
            Plugin.L.LogMessage($"GFDIAG integrity-diag installed first thing in Plugin.Load (no other init has run yet) tick={Environment.TickCount}");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"GFDIAG integrity-diag install-failed {e}");
        }
    }

    /// <summary>某个阶段（游戏已在运行）dump 一次三个静态量与字典，用来界定缺失发生在哪个阶段之前 / 之后。</summary>
    public static void Timeline(string stage)
    {
        try { Plugin.L.LogMessage($"GFDIAG integrity-timeline stage={stage} tick={Environment.TickCount} fields: {Fields()}"); }
        catch (Exception e) { Plugin.L.LogError($"GFDIAG integrity-timeline failed {e.Message}"); }
    }

    public static void OnWarning(string via)
    {
        var msg = $"via={via} ownCount={Order.Count} fields: {Fields()}";
        if (msg == lastWarn) return;
        lastWarn = msg;
        Plugin.L.LogMessage("GFDIAG integrity-warning " + msg + $" first=[{string.Join(" ; ", Order.Take(12).Select(p => p + " (" + OwnerOf(p) + ")"))}]");
    }

    static string lastCheck = "";

    public static void OnCheck(bool result)
    {
        var f = Fields();
        var key = result + f;
        if (key == lastCheck) return;
        lastCheck = key;
        Plugin.L.LogMessage($"GFDIAG integrity-check IsLoseResource={result} {f}");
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
    // 提示的两个入口（IDA：IsLoseResource 只有这两个调用者，都只是 ShowUIForm("check_tips")，没有别的副作用）：返回 false = 不显示；LoseResource 的计数不动
    static bool Prefix()
    {
        if (!ResMissDiag.HideTip) { ResMissDiag.OnWarning("UIScriptManager.ShowLoseResTips"); return true; }
        ResMissDiag.OnSuppressed("UIScriptManager.ShowLoseResTips");
        return false;
    }
}

[HarmonyPatch(typeof(UIScript.UISceneRule), nameof(UIScript.UISceneRule.ShowLoseResTips))]
static class SceneRuleShowLoseResTipsDiagPatch
{
    static bool Prefix()
    {
        if (!ResMissDiag.HideTip) { ResMissDiag.OnWarning("UISceneRule.ShowLoseResTips"); return true; }
        ResMissDiag.OnSuppressed("UISceneRule.ShowLoseResTips");
        return false;
    }
}

[HarmonyPatch(typeof(GameCoder.Engine.DYResourceManager), nameof(GameCoder.Engine.DYResourceManager.IsLoseResource))]
static class IsLoseResourceDiagPatch
{
    static void Postfix(bool __result) => ResMissDiag.OnCheck(__result);
}
