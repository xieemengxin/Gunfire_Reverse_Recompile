// 加载器与 mod / 市场版本 / 联机对端的版本兼容（docs/workshop_api.md「版本与兼容」）。纯逻辑，loader.tests 直接编译。
//   * mod.json：顶层 min_loader（gfmod build 按功能表推算写入，sdk/gfmod_sdk/data/loader_features.json）、旧写法 csharp.min_loader、结构版本 gfmod；
//     不满足的 mod 在扫描阶段只剔出它自己（状态 LoaderTooOld"需要加载器 ≥ x.y"），与解析失败同一套隔离规则；
//   * 市场：ModVersion.min_loader 用同一个判断（MarketLogic.Evaluate / PlanInstall）；
//   * 联机：指纹前缀带加载器版本与运行时 pyc 的哈希（PlatformStamp），两端平台不同就是指纹不同，逻辑层握手拒绝进局并写清原因。
using System;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace GFMod.Loader;

/// <summary>不满足版本要求的原因。</summary>
public sealed class LoaderNeed
{
    public string Need = "";            // 需要的最低加载器版本；只知道结构版本太新时为空
    public string Why = "";             // 给人看的原因
    public string Label(bool zh) => Need.Length > 0 ? (zh ? $"需要加载器 ≥ {Need}" : $"Needs loader ≥ {Need}") : (zh ? "需要更新的加载器" : "Needs a newer loader");
}

/// <summary>mod 需要更新的加载器（扫描阶段抛出，Scan 记成 LoaderTooOld；文本以 "mod '&lt;目录&gt;': " 开头）。</summary>
public sealed class LoaderTooOldException : Exception
{
    public readonly LoaderNeed Need;
    public LoaderTooOldException(string message, LoaderNeed need) : base(message) => Need = need;
}

public static class LoaderCompat
{
    /// <summary>本加载器的版本与支持的最高 mod.json 结构版本（编译时由 GFModVersion.props 从功能表生成）。</summary>
    public const string Version = LoaderVersionInfo.Loader;
    public const int Structure = LoaderVersionInfo.Structure;
    static readonly Regex VersionRe = new(@"^\d+(\.\d+)*$");

    /// <summary>满足返回 null。minLoader 空 = 不限；structure 0 = 没写（旧 SDK 的产物）。</summary>
    public static LoaderNeed Check(string minLoader, int structure, string loaderVersion = Version, int maxStructure = Structure)
    {
        var tooOld = !string.IsNullOrEmpty(minLoader) && MarketRules.CompareVersions(loaderVersion, minLoader) < 0;
        if (structure > maxStructure)
            return new LoaderNeed
            {
                Need = tooOld ? minLoader : "",
                Why = $"mod 结构版本 gfmod={structure} 高于本加载器支持的 {maxStructure}（当前加载器 {loaderVersion}），需要{(tooOld ? $"加载器 ≥ {minLoader}" : "更新的加载器")}",
            };
        if (tooOld) return new LoaderNeed { Need = minLoader, Why = $"需要加载器 ≥ {minLoader}（当前 {loaderVersion}）" };
        return null;
    }

    /// <summary>
    ///     mod.json 要求的最低加载器：顶层 min_loader 与 csharp.min_loader 取高；有 csharp 段时至少 CsharpRules.MinCsharpLoader。
    ///     格式不对（不是点分数字版本）抛 InvalidDataException。
    /// </summary>
    public static string MinLoaderOf(JsonElement root)
    {
        string need = null;
        void Take(string v, string where)
        {
            if (v == null) return;
            if (!VersionRe.IsMatch(v)) throw new InvalidDataException($"mod.json {where} 必须是点分数字版本（如 \"{Version}\"），实际是 '{v}'");
            if (need == null || MarketRules.CompareVersions(v, need) > 0) need = v;
        }

        Take(VersionString(root, "min_loader", "min_loader"), "min_loader");
        if (root.TryGetProperty("csharp", out var cs) && cs.ValueKind == JsonValueKind.Object)
        {
            Take(VersionString(cs, "min_loader", "csharp.min_loader"), "csharp.min_loader");
            Take(CsharpRules.MinCsharpLoader, "csharp");
        }

        return need ?? "";
    }

    static string VersionString(JsonElement e, string key, string where)
    {
        if (!e.TryGetProperty(key, out var v) || v.ValueKind == JsonValueKind.Null) return null;
        if (v.ValueKind != JsonValueKind.String) throw new InvalidDataException($"mod.json {where} 必须是字符串版本号（如 \"{Version}\"）");
        return v.GetString();
    }

    /// <summary>mod.json 的结构版本 gfmod（gfmod build 写入）；没写为 0（旧 SDK 的产物，按 1 处理）。</summary>
    public static int StructureOf(JsonElement root)
    {
        if (!root.TryGetProperty("gfmod", out var v) || v.ValueKind == JsonValueKind.Null) return 0;
        if (v.ValueKind != JsonValueKind.Number || !v.TryGetInt32(out var s) || s < 0) throw new InvalidDataException("mod.json gfmod（结构版本）必须是非负整数");
        return s;
    }

    /// <summary>扫描阶段的检查（ModScanner.ReadMod 读完 id / version 就调，先于解析 client.json：太新的 mod 的 client.json 这个加载器可能读不懂）。</summary>
    public static void Require(JsonElement root, string folder, string loaderVersion = Version, int maxStructure = Structure)
    {
        var need = Check(MinLoaderOf(root), StructureOf(root), loaderVersion, maxStructure);
        if (need != null) throw new LoaderTooOldException($"mod '{folder}': {need.Why}", need);
    }
}

/// <summary>
///     联机指纹的平台前缀：加载器版本 + 运行时 pyc 的哈希。两端 mod 相同、平台不同（通道 71/72、节点数据键、消息前缀改过）也必须拒绝进局，
///     所以它进 ScanResult.Fingerprint（session.json 的 fingerprint）并单独写进 session.json 给逻辑层握手（_netcheck）。
///     市场的单个 mod 指纹（ModVersion.fingerprint，SDK market.fingerprint）不带它：那是"装好后的文件内容"，与本机平台无关。
/// </summary>
public sealed class PlatformStamp
{
    public string Loader = "";
    public string Runtime = "";         // 运行时哈希：runtime/**/*.pyc（去掉 12 字节头：魔数 / mtime / 大小，只算代码）+ bootstrap.b64，按相对路径排序；没有运行时目录为空

    public string Line => $"platform loader={Loader} runtime={Runtime}";

    /// <summary>短形式（日志 / 提示）：加载器版本 + 运行时哈希前 12 位。</summary>
    public string Short => $"{Loader}/{(Runtime.Length > 12 ? Runtime.Substring(0, 12) : Runtime)}";

    public static PlatformStamp Of(string pluginDir, string loaderVersion = LoaderCompat.Version) =>
        new() { Loader = loaderVersion, Runtime = RuntimeHash(pluginDir) };

    public static string RuntimeHash(string pluginDir)
    {
        if (string.IsNullOrEmpty(pluginDir)) return "";
        var runtime = Path.Combine(pluginDir, "runtime");
        var boot = Path.Combine(pluginDir, "bootstrap.b64");
        if (!Directory.Exists(runtime) && !File.Exists(boot)) return "";
        using var sha = SHA256.Create();
        var sb = new StringBuilder();
        var files = Directory.Exists(runtime)
            ? Directory.GetFiles(runtime, "*.pyc", SearchOption.AllDirectories)
                       .Select(f => (Rel: "runtime/" + Path.GetRelativePath(runtime, f).Replace('\\', '/'), Full: f))
                       .OrderBy(f => f.Rel, StringComparer.Ordinal).ToList()
            : new();
        foreach (var (rel, full) in files)
        {
            var data = File.ReadAllBytes(full);
            var body = data.Length > 12 ? data.AsSpan(12).ToArray() : data;
            sb.Append(rel).Append(':').Append(Convert.ToHexString(sha.ComputeHash(body))).Append('\n');
        }

        if (File.Exists(boot)) sb.Append("bootstrap.b64:").Append(Convert.ToHexString(sha.ComputeHash(File.ReadAllBytes(boot)))).Append('\n');
        return Convert.ToHexString(sha.ComputeHash(Encoding.UTF8.GetBytes(sb.ToString()))).ToLowerInvariant();
    }
}
