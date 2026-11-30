// 创意工坊"市场"页的纯逻辑：接口模型解析（docs/workshop_api.md）、地址校验、版本比较、注册冲突判定、状态判定、安装计划、压缩包条目校验。
// 不引用 Unity / 游戏类型，loader.tests 直接编译。网络与文件操作在 MarketInstaller.cs。
using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Text;
using System.Text.Json;

namespace GFMod.Loader;

public sealed class ModDependency
{
    public string Id;
    public string Version = "";      // 最低版本；空 = 任意
}

/// <summary>市场上一个 mod 的一个版本（ModVersion）。</summary>
public sealed class MarketVersion
{
    public string Version = "";
    public string Download = "";                                   // zip 地址（可为相对路径）
    public long Size;
    public string Sha256 = "";
    public string MinLoader = "";
    public List<string> GameVersions = new();
    public List<ModDependency> Requires = new();
    public SortedDictionary<string, List<string>> Declares = new(StringComparer.Ordinal);   // 种类 -> 编号（统一成字符串）
    public string Fingerprint = "";
    public string Changelog = "";
    public List<string> ConflictsWith = new();                     // mod.json 的 conflicts（gfmod pack 写进 ModVersion.conflicts）
    public bool HasCsharp;                                         // 带 C# 插件（csharp/*.dll）：只做显示（[C#] 标记）
    public string ReviewStatus = "";                               // 服务端审核状态 review.status（passed / pending / rejected）：只做显示，不据此放行或拦截一次
}

public sealed class MarketSummary
{
    public string Id = "";
    public Dictionary<string, string> Name = new();
    public Dictionary<string, string> Summary = new();
    public string Author = "";
    public List<string> Tags = new();
    public string Thumbnail = "";
    public MarketVersion Latest;
    public long Downloads;
    public double Rating;
    public string UpdatedAt = "";
}

public sealed class MarketDetail
{
    public MarketSummary Summary;
    public Dictionary<string, string> Description = new();
    public List<string> Screenshots = new();
    public List<MarketVersion> Versions = new();
    public string Homepage = "";
}

public sealed class MarketPage
{
    public int Total, Page, PageSize;
    public List<MarketSummary> Items = new();
}

public sealed class MarketException : Exception
{
    public string Code;
    public MarketException(string code, string message) : base(message) { Code = code; }
}

public static class MarketJson
{
    static string S(JsonElement e, string n, string d = "") => e.ValueKind == JsonValueKind.Object && e.TryGetProperty(n, out var v) && v.ValueKind == JsonValueKind.String ? v.GetString() : d;
    static long L(JsonElement e, string n) => e.ValueKind == JsonValueKind.Object && e.TryGetProperty(n, out var v) && v.ValueKind == JsonValueKind.Number && v.TryGetInt64(out var l) ? l : 0;
    static double D(JsonElement e, string n) => e.ValueKind == JsonValueKind.Object && e.TryGetProperty(n, out var v) && v.ValueKind == JsonValueKind.Number ? v.GetDouble() : 0;

    static List<string> Strs(JsonElement e, string n)
    {
        var list = new List<string>();
        if (e.ValueKind == JsonValueKind.Object && e.TryGetProperty(n, out var v) && v.ValueKind == JsonValueKind.Array)
            foreach (var x in v.EnumerateArray()) if (x.ValueKind == JsonValueKind.String) list.Add(x.GetString());
        return list;
    }

    /// <summary>{语言: 文本}，或单个字符串（记在键 ""）。</summary>
    public static Dictionary<string, string> Loc(JsonElement e, string n)
    {
        var map = new Dictionary<string, string>();
        if (e.ValueKind != JsonValueKind.Object || !e.TryGetProperty(n, out var v)) return map;
        if (v.ValueKind == JsonValueKind.String) map[""] = v.GetString();
        else if (v.ValueKind == JsonValueKind.Object)
            foreach (var p in v.EnumerateObject()) if (p.Value.ValueKind == JsonValueKind.String) map[p.Name] = p.Value.GetString();
        return map;
    }

    public static MarketVersion Version(JsonElement e)
    {
        var v = new MarketVersion
        {
            Version = S(e, "version"), Download = S(e, "download"), Size = L(e, "size"), Sha256 = S(e, "sha256").ToLowerInvariant(),
            MinLoader = S(e, "min_loader"), GameVersions = Strs(e, "game_versions"), Fingerprint = S(e, "fingerprint"), Changelog = S(e, "changelog"),
            HasCsharp = e.ValueKind == JsonValueKind.Object && e.TryGetProperty("has_csharp", out var hc) && hc.ValueKind == JsonValueKind.True,
            ReviewStatus = e.ValueKind == JsonValueKind.Object && e.TryGetProperty("review", out var rv) && rv.ValueKind == JsonValueKind.Object ? S(rv, "status") : "",
            ConflictsWith = Strs(e, "conflicts"),
        };
        if (e.ValueKind == JsonValueKind.Object && e.TryGetProperty("requires", out var req) && req.ValueKind == JsonValueKind.Array)
            foreach (var r in req.EnumerateArray())
                if (r.ValueKind == JsonValueKind.Object && S(r, "id").Length > 0) v.Requires.Add(new ModDependency { Id = S(r, "id"), Version = S(r, "version") });
                else if (r.ValueKind == JsonValueKind.String) v.Requires.Add(new ModDependency { Id = r.GetString() });
        if (e.ValueKind == JsonValueKind.Object && e.TryGetProperty("declares", out var dec) && dec.ValueKind == JsonValueKind.Object)
            foreach (var kind in dec.EnumerateObject())
            {
                if (kind.Value.ValueKind != JsonValueKind.Array) continue;
                var ids = new List<string>();
                foreach (var id in kind.Value.EnumerateArray())
                    if (id.ValueKind == JsonValueKind.String || id.ValueKind == JsonValueKind.Number) ids.Add(id.ToString());
                if (ids.Count > 0) v.Declares[kind.Name] = ids;
            }

        return v;
    }

    public static MarketSummary Summary(JsonElement e)
    {
        var s = new MarketSummary
        {
            Id = S(e, "id"), Name = Loc(e, "name"), Summary = Loc(e, "summary"), Author = S(e, "author"), Tags = Strs(e, "tags"), Thumbnail = S(e, "thumbnail"),
            Downloads = L(e, "downloads"), Rating = D(e, "rating"), UpdatedAt = S(e, "updated_at"),
        };
        if (e.ValueKind == JsonValueKind.Object && e.TryGetProperty("latest", out var latest) && latest.ValueKind == JsonValueKind.Object) s.Latest = Version(latest);
        if (string.IsNullOrEmpty(s.Id)) throw new MarketException("bad_format", "ModSummary 缺少 id");
        return s;
    }

    public static MarketDetail Detail(string json)
    {
        using var doc = Parse(json);
        var e = doc.RootElement;
        var d = new MarketDetail { Summary = Summary(e), Description = Loc(e, "description"), Screenshots = Strs(e, "screenshots"), Homepage = S(e, "homepage") };
        if (e.TryGetProperty("versions", out var vs) && vs.ValueKind == JsonValueKind.Array)
            foreach (var v in vs.EnumerateArray()) d.Versions.Add(Version(v));
        if (d.Summary.Latest == null && d.Versions.Count > 0) d.Summary.Latest = d.Versions[0];
        return d;
    }

    public static MarketPage Page(string json)
    {
        using var doc = Parse(json);
        var e = doc.RootElement;
        var p = new MarketPage { Total = (int)L(e, "total"), Page = (int)L(e, "page"), PageSize = (int)L(e, "page_size") };
        if (!e.TryGetProperty("items", out var items) || items.ValueKind != JsonValueKind.Array) throw new MarketException("bad_format", "响应缺少 items 数组");
        foreach (var it in items.EnumerateArray()) p.Items.Add(Summary(it));
        return p;
    }

    public static List<string> Tags(string json)
    {
        using var doc = Parse(json);
        var e = doc.RootElement;
        var list = new List<string>();
        var arr = e.ValueKind == JsonValueKind.Array ? e : (e.ValueKind == JsonValueKind.Object && e.TryGetProperty("tags", out var t) ? t : default);
        if (arr.ValueKind == JsonValueKind.Array)
            foreach (var x in arr.EnumerateArray())
            {
                if (x.ValueKind == JsonValueKind.String) list.Add(x.GetString());
                else if (x.ValueKind == JsonValueKind.Object && S(x, "id").Length > 0) list.Add(S(x, "id"));
            }

        return list;
    }

    /// <summary>错误体 {error:{code,message}}；不是这个格式返回 null。</summary>
    public static (string Code, string Message)? Error(string json)
    {
        try
        {
            using var doc = JsonDocument.Parse(json);
            if (doc.RootElement.ValueKind == JsonValueKind.Object && doc.RootElement.TryGetProperty("error", out var err) && err.ValueKind == JsonValueKind.Object)
                return (S(err, "code", "error"), S(err, "message"));
        }
        catch (JsonException) { }
        return null;
    }

    static JsonDocument Parse(string json)
    {
        try { return JsonDocument.Parse(json); }
        catch (JsonException e) { throw new MarketException("bad_format", "响应不是合法 JSON: " + e.Message); }
    }
}

public static class MarketRules
{
    public const string UserAgentPrefix = "GFMod/";
    public const long MaxZipBytes = 256L * 1024 * 1024;
    public const long MaxUnpackedBytes = 512L * 1024 * 1024;
    public const int MaxEntries = 4000;
    public const long MaxThumbBytes = 512 * 1024;

    /// <summary>服务端审核状态的显示文字（不认识的原样显示）。</summary>
    public static string ReviewLabel(string status, bool zh) => status switch
    {
        "passed" => zh ? "已通过" : "passed",
        "pending" => zh ? "审核中" : "pending",
        "rejected" => zh ? "未通过" : "rejected",
        _ => status ?? "",
    };

    /// <summary>压缩包内相对 &lt;id&gt;/ 的路径段是不是 C# 插件程序集：恰好 csharp/&lt;文件&gt;.dll。</summary>
    public static bool CsharpDll(string[] partsAfterRoot) =>
        partsAfterRoot.Length == 2 && partsAfterRoot[0] == CsharpRules.DirName && partsAfterRoot[1].EndsWith(".dll", StringComparison.OrdinalIgnoreCase) && partsAfterRoot[1].Length > 4;

    /// <summary>
    ///     只允许 mod 实际用到的扩展名；可执行 / 脚本（.dll .exe .bat .ps1 .py .cmd .sh .vbs .js …）一律拒绝。
    ///     唯一的例外：mod 的 C# 插件 &lt;id&gt;/csharp/*.dll（只在这个目录、不能有子目录；见 CsharpDll）。
    /// </summary>
    public static readonly HashSet<string> AllowedExt = new(StringComparer.OrdinalIgnoreCase)
    {
        ".json", ".pyc", ".bundle", ".png", ".jpg", ".jpeg", ".txt", ".md", ".fls", ".gfmesh", ".wav", ".ogg", ".mp3", ".bank", ".ttf", ".otf",
    };

    /// <summary>服务器地址只允许 https://，以及开发用的 http://127.0.0.1 / http://localhost。返回规范化的基址（无末尾斜杠）；不合格返回 null 并给原因。</summary>
    public static string CheckServerUrl(string url, out string why)
    {
        why = null;
        if (string.IsNullOrWhiteSpace(url)) { why = "未配置服务器地址"; return null; }
        if (!Uri.TryCreate(url.Trim(), UriKind.Absolute, out var u)) { why = "服务器地址不是合法的 URL"; return null; }
        if (!string.IsNullOrEmpty(u.UserInfo)) { why = "服务器地址不能带用户名 / 密码"; return null; }
        var loopback = u.Scheme == Uri.UriSchemeHttp && (u.Host == "127.0.0.1" || u.Host == "localhost");
        if (u.Scheme != Uri.UriSchemeHttps && !loopback) { why = "服务器地址必须是 https://（开发时可用 http://127.0.0.1 或 http://localhost）"; return null; }
        return u.GetLeftPart(UriPartial.Path).TrimEnd('/');
    }

    /// <summary>把（可能是相对的）下载 / 缩略图地址解析成绝对地址并校验协议；不合格返回 null。</summary>
    public static string ResolveUrl(string baseUrl, string url, out string why)
    {
        why = null;
        if (string.IsNullOrWhiteSpace(url)) { why = "地址为空"; return null; }
        Uri abs;
        if (url.Contains("://") && Uri.TryCreate(url, UriKind.Absolute, out var a)) abs = a;     // 注意 Unix 上 "/x/y" 也会被当成绝对（file://）路径，所以必须带 ://
        else if (!Uri.TryCreate(new Uri(baseUrl.TrimEnd('/') + "/"), url, out abs)) { why = "地址无法解析: " + url; return null; }
        var loopback = abs.Scheme == Uri.UriSchemeHttp && (abs.Host == "127.0.0.1" || abs.Host == "localhost");
        if (abs.Scheme != Uri.UriSchemeHttps && !loopback) { why = "只允许 https:// 地址: " + url; return null; }
        if (!string.IsNullOrEmpty(abs.UserInfo)) { why = "地址不能带用户名 / 密码"; return null; }
        return abs.AbsoluteUri;
    }

    /// <summary>点分数字版本比较（1.2.10 > 1.2.9）；非数字后缀（-beta）排在同数字版本之前；缺的段按 0。</summary>
    public static int CompareVersions(string a, string b)
    {
        Split(a, out var na, out var pa);
        Split(b, out var nb, out var pb);
        for (var i = 0; i < Math.Max(na.Count, nb.Count); i++)
        {
            var x = i < na.Count ? na[i] : 0;
            var y = i < nb.Count ? nb[i] : 0;
            if (x != y) return x < y ? -1 : 1;
        }

        if (pa == pb) return 0;
        if (pa.Length == 0) return 1;       // 正式版 > 预发布版
        if (pb.Length == 0) return -1;
        return string.CompareOrdinal(pa, pb) < 0 ? -1 : 1;
    }

    static void Split(string v, out List<long> nums, out string pre)
    {
        nums = new List<long>();
        pre = "";
        v = (v ?? "").Trim().TrimStart('v', 'V');
        var dash = v.IndexOfAny(new[] { '-', '+' });
        if (dash >= 0) { pre = v.Substring(dash + 1); v = v.Substring(0, dash); }
        foreach (var part in v.Split('.'))
            nums.Add(long.TryParse(part, out var n) ? n : 0);
    }

    public static string Sha256Hex(Stream s)
    {
        using var sha = System.Security.Cryptography.SHA256.Create();
        return Convert.ToHexString(sha.ComputeHash(s)).ToLowerInvariant();
    }

    public static string Sha256Hex(string file)
    {
        using var f = File.OpenRead(file);
        return Sha256Hex(f);
    }
}

/// <summary>一个 mod 注册的全部编号（种类 -> 编号集合），与 client.json 同源。</summary>
public static class Declares
{
    /// <summary>从 client.json 文本提取：每个顶层数组，条目有 sid 或 id 就记下（与 ContentSummary 同一规则）。</summary>
    public static SortedDictionary<string, List<string>> FromClientJson(string json)
    {
        var result = new SortedDictionary<string, List<string>>(StringComparer.Ordinal);
        if (string.IsNullOrWhiteSpace(json)) return result;
        try
        {
            using var doc = JsonDocument.Parse(json);
            if (doc.RootElement.ValueKind != JsonValueKind.Object) return result;
            foreach (var p in doc.RootElement.EnumerateObject())
            {
                if (p.Value.ValueKind != JsonValueKind.Array) continue;
                var ids = new List<string>();
                foreach (var item in p.Value.EnumerateArray())
                {
                    if (item.ValueKind != JsonValueKind.Object) continue;
                    foreach (var k in new[] { "sid", "id" })
                        if (item.TryGetProperty(k, out var v) && (v.ValueKind == JsonValueKind.Number || v.ValueKind == JsonValueKind.String)) { ids.Add(v.ToString()); break; }
                }

                if (ids.Count > 0) result[p.Name] = ids;
            }
        }
        catch (JsonException) { }
        return result;
    }

    public static SortedDictionary<string, List<string>> FromModDir(string dir)
    {
        var f = Path.Combine(dir, "client.json");
        return File.Exists(f) ? FromClientJson(File.ReadAllText(f)) : new SortedDictionary<string, List<string>>(StringComparer.Ordinal);
    }

    // mod 英雄 SID / 地图号的保留区间（ModScanner 的常量，即 Spec.Ranges 的 hero / map）：区间外的号码不属于 mod，不允许声明
    public static string RangeProblem(string kind, string id)
    {
        if (!long.TryParse(id, out var n)) return null;
        if (kind == "heroes" && (n < ModScanner.HeroSidMin || n > ModScanner.HeroSidMax)) return $"英雄 SID {n} 不在 mod 区间 {ModScanner.HeroSidMin}-{ModScanner.HeroSidMax} 内";
        if (kind == "maps" && (n < ModScanner.MapIdMin || n > ModScanner.MapIdMax)) return $"地图号 {n} 不在 mod 区间 {ModScanner.MapIdMin}-{ModScanner.MapIdMax} 内";
        return null;
    }
}

public sealed class InstalledMod
{
    public string Id = "";
    public string Version = "";
    public bool Enabled = true;                  // 配置里启用（被禁用的 mod 不参与冲突判定）
    public SortedDictionary<string, List<string>> Declares = new(StringComparer.Ordinal);
    public List<string> ConflictsWith = new();   // 它的 mod.json conflicts
}

public sealed class ConflictItem
{
    public string Kind, Id, Owner;               // Owner = 已装 mod 的 id，或 "<game>"（游戏已占用 / 区间不符）
    public override string ToString() => Owner == "<game>" || Kind == "conflicts" ? (Kind == "conflicts" ? Reason : $"{Kind} {Id}：{Reason}") : $"与 {Owner} 的 {Kind} {Id} 冲突";
    public string Reason = "";
}

public enum MarketStatus { NotInstalled, Installed, UpdateAvailable, Conflict, LoaderTooOld, DependencyMissing, GameVersionMismatch }

public sealed class MarketEvaluation
{
    public MarketStatus Status;
    public List<ConflictItem> Conflicts = new();
    public List<ModDependency> MissingDeps = new();      // 未安装（或版本过低）的依赖
    public string Note = "";
    public bool CanInstall => Status != MarketStatus.LoaderTooOld && Status != MarketStatus.GameVersionMismatch;
}

public static class MarketLogic
{
    /// <summary>
    ///     注册冲突：待装版本的 declares 与"已安装且启用的其它 mod"（同 id 的旧版本不算，更新时会被替换）逐种类比对编号；
    ///     occupied = 游戏已占用的编号（种类 -> 集合，调用方按需提供，可为 null）；并检查英雄 / 地图的 mod 区间。
    /// </summary>
    public static List<ConflictItem> FindConflicts(string id, MarketVersion v, IEnumerable<InstalledMod> installed, IReadOnlyDictionary<string, ISet<string>> occupied = null)
    {
        var list = new List<ConflictItem>();
        foreach (var kv in v.Declares)
        foreach (var n in kv.Value)
        {
            var range = Declares.RangeProblem(kv.Key, n);
            if (range != null) list.Add(new ConflictItem { Kind = kv.Key, Id = n, Owner = "<game>", Reason = range });
            if (occupied != null && occupied.TryGetValue(kv.Key, out var set) && set.Contains(n))
                list.Add(new ConflictItem { Kind = kv.Key, Id = n, Owner = "<game>", Reason = "游戏原版已占用" });
        }

        foreach (var other in installed)
        {
            if (other.Id == id || !other.Enabled) continue;
            // mod.json 的 conflicts（双向：待装版本声明了它，或它声明了待装的 mod）
            if (v.ConflictsWith.Contains(other.Id))
                list.Add(new ConflictItem { Kind = "conflicts", Id = other.Id, Owner = other.Id, Reason = $"{id} 声明与已安装的 {other.Id} 冲突（conflicts）" });
            else if (other.ConflictsWith.Contains(id))
                list.Add(new ConflictItem { Kind = "conflicts", Id = other.Id, Owner = other.Id, Reason = $"已安装的 {other.Id} 声明与 {id} 冲突（conflicts）" });
            foreach (var kv in v.Declares)
            {
                if (!other.Declares.TryGetValue(kv.Key, out var theirs)) continue;
                var set = new HashSet<string>(theirs, StringComparer.Ordinal);
                foreach (var n in kv.Value)
                    if (set.Contains(n)) list.Add(new ConflictItem { Kind = kv.Key, Id = n, Owner = other.Id });
            }
        }

        return list;
    }

    /// <summary>某个市场版本相对本机的状态。优先级：加载器过低 > 游戏版本不符 > 依赖缺失 > 注册冲突 > 可更新 / 已安装 / 未安装。</summary>
    public static MarketEvaluation Evaluate(string id, MarketVersion latest, IReadOnlyList<InstalledMod> installed, string loaderVersion, string gameVersion = null,
                                            IReadOnlyDictionary<string, ISet<string>> occupied = null)
    {
        var ev = new MarketEvaluation();
        var self = installed.FirstOrDefault(m => m.Id == id);
        if (latest == null) { ev.Status = self != null ? MarketStatus.Installed : MarketStatus.NotInstalled; return ev; }
        if (!string.IsNullOrEmpty(latest.MinLoader) && MarketRules.CompareVersions(loaderVersion, latest.MinLoader) < 0)
        {
            ev.Status = MarketStatus.LoaderTooOld;
            ev.Note = $"需要加载器 {latest.MinLoader} 或更高（当前 {loaderVersion}）";
            return ev;
        }

        if (!string.IsNullOrEmpty(gameVersion) && latest.GameVersions.Count > 0 && !latest.GameVersions.Contains(gameVersion))
        {
            ev.Status = MarketStatus.GameVersionMismatch;
            ev.Note = $"适用游戏版本 {string.Join(" / ", latest.GameVersions)}（当前 {gameVersion}）";
            return ev;
        }

        foreach (var dep in latest.Requires)
        {
            var have = installed.FirstOrDefault(m => m.Id == dep.Id);
            if (have == null || (!string.IsNullOrEmpty(dep.Version) && MarketRules.CompareVersions(have.Version, dep.Version) < 0)) ev.MissingDeps.Add(dep);
        }

        ev.Conflicts = FindConflicts(id, latest, installed, occupied);
        if (ev.MissingDeps.Count > 0) { ev.Status = MarketStatus.DependencyMissing; return ev; }
        if (ev.Conflicts.Count > 0) { ev.Status = MarketStatus.Conflict; return ev; }
        if (self == null) ev.Status = MarketStatus.NotInstalled;
        else ev.Status = MarketRules.CompareVersions(self.Version, latest.Version) < 0 ? MarketStatus.UpdateAvailable : MarketStatus.Installed;
        return ev;
    }

    public static string Label(MarketStatus s, bool zh) => s switch
    {
        MarketStatus.NotInstalled => zh ? "未安装" : "Not installed",
        MarketStatus.Installed => zh ? "已安装" : "Installed",
        MarketStatus.UpdateAvailable => zh ? "可更新" : "Update available",
        MarketStatus.Conflict => zh ? "与已安装内容冲突" : "Conflicts",
        MarketStatus.LoaderTooOld => zh ? "加载器版本过低" : "Loader too old",
        MarketStatus.DependencyMissing => zh ? "依赖缺失" : "Missing dependency",
        MarketStatus.GameVersionMismatch => zh ? "游戏版本不符" : "Game version mismatch",
        _ => "?",
    };

    public sealed class PlanStep
    {
        public string Id;
        public MarketVersion Version;
        public bool IsDependency;
    }

    /// <summary>
    ///     安装计划：目标 + 它缺的依赖（依赖在前，递归）。candidates = 已从市场取到的 id -> 最新版本；依赖不在 candidates 里时返回错误，由调用方先去取。
    ///     返回错误文本（null = 成功）。
    /// </summary>
    public static string PlanInstall(string id, MarketVersion target, IReadOnlyList<InstalledMod> installed, IReadOnlyDictionary<string, MarketVersion> candidates, string loaderVersion,
                                     out List<PlanStep> plan)
    {
        var steps = new List<PlanStep>();
        plan = steps;
        var seen = new HashSet<string>(StringComparer.Ordinal) { id };

        string Visit(string depId, MarketVersion v, bool isDep)
        {
            if (!string.IsNullOrEmpty(v.MinLoader) && MarketRules.CompareVersions(loaderVersion, v.MinLoader) < 0)
                return $"{depId} 需要加载器 {v.MinLoader} 或更高（当前 {loaderVersion}）";
            foreach (var dep in v.Requires)
            {
                var have = installed.FirstOrDefault(m => m.Id == dep.Id);
                if (have != null && (string.IsNullOrEmpty(dep.Version) || MarketRules.CompareVersions(have.Version, dep.Version) >= 0)) continue;
                if (!seen.Add(dep.Id)) { if (steps.Any(p => p.Id == dep.Id)) continue; return $"依赖成环: {depId} -> {dep.Id}"; }
                if (!candidates.TryGetValue(dep.Id, out var dv)) return $"依赖 {dep.Id} 在市场上找不到";
                if (!string.IsNullOrEmpty(dep.Version) && MarketRules.CompareVersions(dv.Version, dep.Version) < 0) return $"市场上的 {dep.Id} 版本 {dv.Version} 低于要求的 {dep.Version}";
                var err = Visit(dep.Id, dv, true);
                if (err != null) return err;
            }

            steps.Add(new PlanStep { Id = depId, Version = v, IsDependency = isDep });
            return null;
        }

        return Visit(id, target, false);
    }
}

/// <summary>压缩包条目校验（不解压）：路径穿越、符号链接、扩展名、数量与大小、根目录结构。</summary>
public static class ZipSafety
{
    public sealed class Entry
    {
        public string Name;          // 规范化后的路径（/ 分隔，含根目录 <id>/）
        public string Relative;      // 去掉根目录后的路径
        public bool IsDirectory;
        public long Length;
    }

    /// <summary>
    ///     返回错误文本（null = 通过）。约定：根目录下恰好一个与 id 同名的目录，内容是 BepInEx/mods/&lt;id&gt;/ 的布局，必须含 mod.json。
    /// </summary>
    public static string Check(ZipArchive zip, string id, out List<Entry> entries, long maxUnpacked = MarketRules.MaxUnpackedBytes, int maxEntries = MarketRules.MaxEntries)
    {
        entries = new List<Entry>();
        if (zip.Entries.Count > maxEntries) return $"压缩包条目过多（{zip.Entries.Count} > {maxEntries}）";
        long total = 0;
        var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var hasModJson = false;
        foreach (var e in zip.Entries)
        {
            var raw = e.FullName ?? "";
            if (raw.Length == 0) return "压缩包里有空路径的条目";
            var name = raw.Replace('\\', '/');
            if (name.StartsWith("/", StringComparison.Ordinal) || (name.Length >= 2 && name[1] == ':')) return $"拒绝绝对路径 / 盘符: {raw}";
            if (name.Contains('\0')) return $"拒绝含空字符的路径: {raw}";
            var parts = name.TrimEnd('/').Split('/');
            if (parts.Any(p => p == ".." || p == ".")) return $"拒绝路径穿越: {raw}";
            if (parts.Any(p => p.Length == 0)) return $"路径格式异常: {raw}";
            foreach (var p in parts)
                if (p.IndexOfAny(new[] { ':', '*', '?', '"', '<', '>', '|' }) >= 0) return $"路径含非法字符: {raw}";
            // 符号链接（Unix 模式在外部属性高 16 位：0xA000 = S_IFLNK）
            if (((e.ExternalAttributes >> 16) & 0xF000) == 0xA000) return $"拒绝符号链接条目: {raw}";
            if (parts[0] != id) return $"压缩包根目录必须恰好是 '{id}/'，发现 '{parts[0]}'（路径 {raw}）";
            var isDir = name.EndsWith("/", StringComparison.Ordinal);
            if (parts.Length == 1 && !isDir) return $"压缩包根目录下不能直接放文件: {raw}";
            if (!seen.Add(name.TrimEnd('/'))) return $"压缩包里有重复（含大小写不同）的路径: {raw}";
            if (!isDir)
            {
                var ext = Path.GetExtension(parts[^1]);
                if (!MarketRules.AllowedExt.Contains(ext) && !MarketRules.CsharpDll(parts.Skip(1).ToArray()))
                    return ext.Equals(".dll", StringComparison.OrdinalIgnoreCase)
                        ? $"拒绝的文件类型 '.dll'（C# 插件只能放在 {id}/csharp/ 下，不能有子目录）: {raw}"
                        : $"拒绝的文件类型 '{(ext.Length == 0 ? "(无扩展名)" : ext)}': {raw}";
                total += e.Length;
                if (total > maxUnpacked) return $"解压后总大小超过上限 {maxUnpacked / 1024 / 1024} MB";
                if (parts.Length == 2 && parts[1].Equals("mod.json", StringComparison.OrdinalIgnoreCase)) hasModJson = true;
            }

            entries.Add(new Entry { Name = name, Relative = string.Join("/", parts.Skip(1)), IsDirectory = isDir, Length = e.Length });
        }

        if (!hasModJson) return $"压缩包里没有 {id}/mod.json";
        return null;
    }
}
