// 创意工坊"市场"的网络与安装：HttpClient 取接口 / 缩略图 / 压缩包，校验后解压到临时目录、原子替换 BepInEx/mods/<id>/，旧版本移到 BepInEx/gfmod/trash/。
// 不引用 Unity / 游戏类型（loader.tests 直接编译并用本机 HttpListener 端到端测试）。所有文件操作只发生在传入的 modsDir 与 stateDir 之下。
using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Net;
using System.Net.Http;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

namespace GFMod.Loader;

public sealed class MarketClient : IDisposable
{
    readonly HttpClient http;
    public string BaseUrl { get; }
    public const long MaxJsonBytes = 8 * 1024 * 1024;

    public MarketClient(string baseUrl, string loaderVersion, TimeSpan? timeout = null, HttpMessageHandler handler = null)
    {
        BaseUrl = MarketRules.CheckServerUrl(baseUrl, out var why) ?? throw new MarketException("bad_url", why);
        http = handler != null ? new HttpClient(handler, true) : new HttpClient();
        http.Timeout = timeout ?? TimeSpan.FromSeconds(20);
        // 请求里不带任何用户 / 机器标识：固定 User-Agent，不带 Cookie / 认证头
        http.DefaultRequestHeaders.UserAgent.ParseAdd(MarketRules.UserAgentPrefix + loaderVersion);
    }

    public void Dispose() => http.Dispose();

    static string Q(string s) => Uri.EscapeDataString(s ?? "");

    public Task<MarketPage> ListAsync(string q, string tag, string sort, int page, int pageSize, string game, string loader, CancellationToken ct = default) =>
        GetJson($"/api/v1/mods?q={Q(q)}&tag={Q(tag)}&sort={Q(sort)}&page={page}&page_size={pageSize}&game={Q(game)}&loader={Q(loader)}", MarketJson.Page, ct);

    public Task<MarketDetail> DetailAsync(string id, CancellationToken ct = default) => GetJson("/api/v1/mods/" + Q(id), MarketJson.Detail, ct);

    public Task<List<string>> TagsAsync(CancellationToken ct = default) => GetJson("/api/v1/tags", MarketJson.Tags, ct);

    async Task<T> GetJson<T>(string path, Func<string, T> parse, CancellationToken ct)
    {
        var bytes = await GetBytes(BaseUrl + path, MaxJsonBytes, ct, null);
        string text;
        try { text = new UTF8Encoding(false, true).GetString(bytes); }
        catch (Exception) { throw new MarketException("bad_format", "响应不是合法的 UTF-8 文本"); }
        try { return parse(text); }
        catch (MarketException) { throw; }
        catch (Exception e) { throw new MarketException("bad_format", "响应格式不符: " + e.Message); }
    }

    /// <summary>取二进制（缩略图 / 小文件）：超过 maxBytes 报错。</summary>
    public Task<byte[]> GetBytesAsync(string url, long maxBytes, CancellationToken ct = default) => GetBytes(url, maxBytes, ct, null);

    async Task<byte[]> GetBytes(string url, long maxBytes, CancellationToken ct, Action<long, long> progress)
    {
        using var ms = new MemoryStream();
        await Fetch(url, maxBytes, ct, progress, ms);
        return ms.ToArray();
    }

    /// <summary>下载到文件（进度回调 已下载 / 总大小，总大小未知为 -1）。</summary>
    public async Task DownloadAsync(string url, string file, long maxBytes, Action<long, long> progress, CancellationToken ct)
    {
        await using var fs = new FileStream(file, FileMode.Create, FileAccess.Write, FileShare.None);
        await Fetch(url, maxBytes, ct, progress, fs);
    }

    async Task Fetch(string url, long maxBytes, CancellationToken ct, Action<long, long> progress, Stream into)
    {
        try
        {
            using var resp = await http.GetAsync(url, HttpCompletionOption.ResponseHeadersRead, ct);
            if (!resp.IsSuccessStatusCode)
            {
                string body = "";
                try { body = await resp.Content.ReadAsStringAsync(); } catch { }
                var err = MarketJson.Error(body);
                throw new MarketException(err?.Code ?? "http_" + (int)resp.StatusCode, err?.Message ?? $"服务器返回 {(int)resp.StatusCode} {resp.ReasonPhrase}");
            }

            var len = resp.Content.Headers.ContentLength ?? -1;
            if (len > maxBytes) throw new MarketException("too_large", $"文件过大（{len} 字节，上限 {maxBytes}）");
            await using var src = await resp.Content.ReadAsStreamAsync();
            var buf = new byte[81920];
            long got = 0;
            int n;
            while ((n = await src.ReadAsync(buf, 0, buf.Length, ct)) > 0)
            {
                got += n;
                if (got > maxBytes) throw new MarketException("too_large", $"文件超过上限 {maxBytes} 字节");
                await into.WriteAsync(buf, 0, n, ct);
                progress?.Invoke(got, len);
            }
        }
        catch (OperationCanceledException) when (!ct.IsCancellationRequested) { throw new MarketException("timeout", "请求超时"); }
        catch (HttpRequestException e) { throw new MarketException("network", "网络错误: " + (e.InnerException?.Message ?? e.Message)); }
    }
}

public sealed class InstallResult
{
    public string Dir;
    public string Fingerprint = "";
    public string TrashDir;            // 被替换的旧版本移到了哪里（没有旧版本为 null）
}

public static class MarketInstaller
{
    static string Stamp() => DateTime.Now.ToString("yyyyMMddHHmmss");

    static string Safe(string s) => new string(s.Select(c => char.IsLetterOrDigit(c) || c == '_' || c == '.' || c == '-' ? c : '_').ToArray());

    public static string TrashDir(string stateDir) => Path.Combine(stateDir, "trash");

    /// <summary>下载 -> 校验 size / sha256 -> 检查条目 -> 解压到临时目录 -> 校验 mod.json 与指纹 -> 原子替换。失败不改动 mods 目录（旧版本已移走时恢复）。</summary>
    public static async Task<InstallResult> InstallAsync(MarketClient client, string id, MarketVersion v, string modsDir, string stateDir, Action<string, long, long> progress, CancellationToken ct,
                                                          string existingDir = null)
    {
        if (!System.Text.RegularExpressions.Regex.IsMatch(id ?? "", "^[a-z][a-z0-9_]*$")) throw new MarketException("bad_id", $"mod id 不合法: {id}");
        var url = MarketRules.ResolveUrl(client.BaseUrl, v.Download, out var why) ?? throw new MarketException("bad_url", why);
        if (string.IsNullOrEmpty(v.Sha256) || v.Sha256.Length != 64) throw new MarketException("no_sha256", "市场信息缺少 sha256，拒绝安装");
        var tmp = Path.Combine(stateDir, "tmp", Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(tmp);
        try
        {
            var zipFile = Path.Combine(tmp, "pack.zip");
            var cap = v.Size > 0 ? Math.Min(v.Size, MarketRules.MaxZipBytes) : MarketRules.MaxZipBytes;
            progress?.Invoke("下载中", 0, v.Size);
            await client.DownloadAsync(url, zipFile, cap, (g, t) => progress?.Invoke("下载中", g, t >= 0 ? t : v.Size), ct);
            var actual = new FileInfo(zipFile).Length;
            if (v.Size > 0 && actual != v.Size) throw new MarketException("size_mismatch", $"文件大小与市场信息不符（{actual} != {v.Size}）");
            progress?.Invoke("校验中", actual, actual);
            var sha = MarketRules.Sha256Hex(zipFile);
            if (!string.Equals(sha, v.Sha256, StringComparison.OrdinalIgnoreCase)) throw new MarketException("sha256_mismatch", "sha256 校验失败，文件已损坏或被篡改");

            ct.ThrowIfCancellationRequested();
            progress?.Invoke("解压中", 0, 0);
            var staged = Path.Combine(tmp, "x");
            Directory.CreateDirectory(staged);
            ExtractChecked(zipFile, id, staged);
            var modDir = Path.Combine(staged, id);

            // 校验 mod.json 的 id / version 与市场信息一致，指纹一致
            ModInfo info;
            try { info = ModScanner.ReadMod(modDir); }
            catch (Exception e) { throw new MarketException("bad_mod", "mod 内容无法解析: " + e.Message); }
            if (info.Id != id) throw new MarketException("id_mismatch", $"mod.json 的 id（{info.Id}）与市场信息（{id}）不一致");
            if (info.Version != v.Version) throw new MarketException("version_mismatch", $"mod.json 的 version（{info.Version}）与市场信息（{v.Version}）不一致");
            var fp = ModScanner.Fingerprint(new[] { info });
            if (!string.IsNullOrEmpty(v.Fingerprint) && !string.Equals(fp, v.Fingerprint, StringComparison.OrdinalIgnoreCase))
                throw new MarketException("fingerprint_mismatch", "解压后的指纹与市场信息不一致");

            ct.ThrowIfCancellationRequested();
            var result = Swap(modDir, id, info.Version, modsDir, stateDir, existingDir);
            result.Fingerprint = fp;
            progress?.Invoke("完成", 1, 1);
            return result;
        }
        finally
        {
            try { Directory.Delete(tmp, true); } catch (Exception) { /* 临时目录清不掉不影响结果 */ }
        }
    }

    /// <summary>逐条解压（条目已经 ZipSafety 检查）：目标路径必须仍在 staged 之内，实际写出的字节数不得超过条目声明的长度（防伪造的 zip 头）。</summary>
    static void ExtractChecked(string zipFile, string id, string staged)
    {
        using var zip = ZipFile.OpenRead(zipFile);
        var err = ZipSafety.Check(zip, id, out _);
        if (err != null) throw new MarketException("bad_zip", err);
        var root = Path.GetFullPath(staged) + Path.DirectorySeparatorChar;
        long total = 0;
        foreach (var e in zip.Entries)
        {
            var name = e.FullName.Replace('\\', '/');
            var target = Path.GetFullPath(Path.Combine(staged, name));
            if (!target.StartsWith(root, StringComparison.Ordinal)) throw new MarketException("bad_zip", "解压目标越出临时目录: " + e.FullName);
            if (name.EndsWith("/", StringComparison.Ordinal)) { Directory.CreateDirectory(target); continue; }
            Directory.CreateDirectory(Path.GetDirectoryName(target));
            using var src = e.Open();
            using var dst = new FileStream(target, FileMode.CreateNew, FileAccess.Write, FileShare.None);
            var buf = new byte[81920];
            long wrote = 0;
            int n;
            while ((n = src.Read(buf, 0, buf.Length)) > 0)
            {
                wrote += n;
                total += n;
                if (wrote > e.Length || total > MarketRules.MaxUnpackedBytes) throw new MarketException("bad_zip", $"条目实际大小超过声明（疑似压缩炸弹）: {e.FullName}");
                dst.Write(buf, 0, n);
            }
        }
    }

    /// <summary>把 stagedModDir 换成 mods/&lt;id&gt;（或已装的目录 existingDir）；旧版本先移到 trash，失败时移回。</summary>
    public static InstallResult Swap(string stagedModDir, string id, string version, string modsDir, string stateDir, string existingDir = null)
    {
        Directory.CreateDirectory(modsDir);
        var target = existingDir ?? Path.Combine(modsDir, id);
        EnsureUnder(modsDir, target);
        var result = new InstallResult { Dir = target };
        string trash = null;
        if (Directory.Exists(target))
        {
            var oldVersion = "unknown";
            try { oldVersion = ModMeta.Read(target).Version; } catch (Exception) { }
            trash = Path.Combine(TrashDir(stateDir), $"{Safe(id)}-{Safe(oldVersion)}-{Stamp()}");
            Directory.CreateDirectory(TrashDir(stateDir));
            Directory.Move(target, trash);
            result.TrashDir = trash;
        }

        try
        {
            Directory.Move(stagedModDir, target);
        }
        catch (Exception)
        {
            if (trash != null && !Directory.Exists(target)) { try { Directory.Move(trash, target); } catch (Exception) { } }
            throw;
        }

        return result;
    }

    /// <summary>卸载：移到 trash（可恢复）。返回 trash 目录。</summary>
    public static string Uninstall(string modDir, string id, string modsDir, string stateDir)
    {
        EnsureUnder(modsDir, modDir);
        if (!Directory.Exists(modDir)) throw new MarketException("not_installed", "没有安装: " + id);
        var version = "unknown";
        try { version = ModMeta.Read(modDir).Version; } catch (Exception) { }
        var trash = Path.Combine(TrashDir(stateDir), $"{Safe(id)}-{Safe(version)}-{Stamp()}");
        Directory.CreateDirectory(TrashDir(stateDir));
        Directory.Move(modDir, trash);
        return trash;
    }

    /// <summary>重新校验：已装 mod 目录的指纹是否与市场信息一致。返回 null = 一致，否则原因。</summary>
    public static string Verify(string modDir, MarketVersion v)
    {
        try
        {
            var info = ModScanner.ReadMod(modDir);
            if (info.Version != v.Version) return $"本地版本 {info.Version} 与市场版本 {v.Version} 不同";
            if (string.IsNullOrEmpty(v.Fingerprint)) return "市场信息没有指纹，无法校验";
            var fp = ModScanner.Fingerprint(new[] { info });
            return string.Equals(fp, v.Fingerprint, StringComparison.OrdinalIgnoreCase) ? null : "本地文件的指纹与市场信息不一致（文件被改动或损坏）";
        }
        catch (Exception e)
        {
            return "无法读取本地 mod: " + e.Message;
        }
    }

    static void EnsureUnder(string parent, string child)
    {
        var p = Path.GetFullPath(parent).TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
        var c = Path.GetFullPath(child);
        if (!c.StartsWith(p, StringComparison.OrdinalIgnoreCase)) throw new MarketException("bad_path", "目标不在 mods 目录之下: " + child);
    }
}

/// <summary>缩略图磁盘缓存：文件名取地址的 SHA1；超过文件数 / 总大小上限时按最后写入时间从旧到新删。</summary>
public static class ThumbCache
{
    public const int MaxFiles = 300;
    public const long MaxBytes = 60L * 1024 * 1024;

    public static string FileFor(string cacheDir, string url)
    {
        using var sha = SHA1.Create();
        return Path.Combine(cacheDir, Convert.ToHexString(sha.ComputeHash(Encoding.UTF8.GetBytes(url))).ToLowerInvariant() + ".img");
    }

    public static void Prune(string cacheDir, int maxFiles = MaxFiles, long maxBytes = MaxBytes)
    {
        if (!Directory.Exists(cacheDir)) return;
        var files = new DirectoryInfo(cacheDir).GetFiles("*.img").OrderBy(f => f.LastWriteTimeUtc).ToList();
        var total = files.Sum(f => f.Length);
        while (files.Count > 0 && (files.Count > maxFiles || total > maxBytes))
        {
            var len = files[0].Length;
            try { files[0].Delete(); } catch (IOException) { }
            total -= len;
            files.RemoveAt(0);
        }
    }
}
