// 创意工坊市场（MarketModel.cs / MarketInstaller.cs）的离线测试：接口解析、地址校验、版本比较、冲突与状态判定、安装计划、恶意压缩包、
// 以及用本机 HttpListener 起一个静态服务端做的端到端安装 / 更新 / 回滚 / 卸载。返回失败个数。
using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Net;
using System.Text;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using GFMod.Loader;

static class MarketTests
{
    static int failures;

    static void Check(string name, bool ok, string detail = "")
    {
        Console.WriteLine($"{(ok ? "ok  " : "FAIL")} 市场：{name} {(ok ? "" : detail)}");
        if (!ok) failures++;
    }

    static string ModJson(string id, string version, string requires = "") =>
        $"{{\"id\":\"{id}\",\"version\":\"{version}\",\"requires\":[{requires}],\"modules\":[\"m\"]}}";

    static MarketVersion V(string version, params (string Kind, string[] Ids)[] declares)
    {
        var v = new MarketVersion { Version = version };
        foreach (var (k, ids) in declares) v.Declares[k] = ids.ToList();
        return v;
    }

    static InstalledMod I(string id, string version, bool enabled, params (string Kind, string[] Ids)[] declares)
    {
        var m = new InstalledMod { Id = id, Version = version, Enabled = enabled };
        foreach (var (k, ids) in declares) m.Declares[k] = ids.ToList();
        return m;
    }

    static byte[] MakeZip(Action<ZipArchive> fill)
    {
        var ms = new MemoryStream();
        using (var z = new ZipArchive(ms, ZipArchiveMode.Create, true)) fill(z);
        return ms.ToArray();
    }

    static void Add(ZipArchive z, string name, string text)
    {
        var e = z.CreateEntry(name);
        using var w = new StreamWriter(e.Open(), new UTF8Encoding(false));
        w.Write(text);
    }

    static string Zcheck(byte[] zip, string id)
    {
        using var z = new ZipArchive(new MemoryStream(zip), ZipArchiveMode.Read);
        return ZipSafety.Check(z, id, out _);
    }

    /// <summary>正常的 mod 压缩包：根目录 &lt;id&gt;/，内含 mod.json / client.json / logic / assets。</summary>
    static byte[] GoodZip(string id, string version, string client = null, string requires = "") => MakeZip(z =>
    {
        Add(z, id + "/mod.json", ModJson(id, version, requires));
        Add(z, id + "/client.json", client ?? "{\"weapons\":[{\"sid\":1901,\"template\":1002,\"name\":{\"English\":\"g\"},\"desc\":{}}]}");
        Add(z, id + "/logic/m.pyc", "x");
        Add(z, id + "/assets/a.png", "png");
    });

    static string FingerprintOf(byte[] zip, string id, string work)
    {
        var dir = Path.Combine(work, "fp_" + Guid.NewGuid().ToString("N"));
        ZipFile.ExtractToDirectory(new MemoryStream(zip), dir);
        return ModScanner.Fingerprint(new[] { ModScanner.ReadMod(Path.Combine(dir, id)) });
    }

    sealed class Server : IDisposable
    {
        readonly HttpListener listener = new();
        readonly Dictionary<string, (string Type, byte[] Body, int Status)> routes = new();
        public string Base;
        public readonly List<string> UserAgents = new();
        public readonly List<string> Headers = new();
        bool stop;

        public Server()
        {
            var port = new Random().Next(20000, 40000);
            for (var i = 0; i < 20; i++)
            {
                try { listener.Prefixes.Clear(); listener.Prefixes.Add($"http://127.0.0.1:{port + i}/"); listener.Start(); Base = $"http://127.0.0.1:{port + i}"; break; }
                catch (HttpListenerException) { }
            }

            Task.Run(Loop);
        }

        public void Put(string path, byte[] body, string type = "application/octet-stream", int status = 200) => routes[path] = (type, body, status);
        public void PutJson(string path, string json, int status = 200) => Put(path, Encoding.UTF8.GetBytes(json), "application/json", status);

        async Task Loop()
        {
            while (!stop)
            {
                HttpListenerContext ctx;
                try { ctx = await listener.GetContextAsync(); } catch { return; }
                UserAgents.Add(ctx.Request.UserAgent ?? "");
                Headers.AddRange(ctx.Request.Headers.AllKeys.Select(k => k.ToLowerInvariant()));
                var key = ctx.Request.Url.PathAndQuery;
                if (!routes.TryGetValue(key, out var r) && !routes.TryGetValue(ctx.Request.Url.AbsolutePath, out r))
                    r = ("application/json", Encoding.UTF8.GetBytes("{\"error\":{\"code\":\"not_found\",\"message\":\"没有这个 mod\"}}"), 404);
                ctx.Response.StatusCode = r.Status;
                ctx.Response.ContentType = r.Type;
                ctx.Response.ContentLength64 = r.Body.Length;
                await ctx.Response.OutputStream.WriteAsync(r.Body, 0, r.Body.Length);
                ctx.Response.Close();
            }
        }

        public void Dispose() { stop = true; try { listener.Stop(); } catch { } }
    }

    public static int Run(Func<string> newRoot)
    {
        failures = 0;

        // ---- 地址与版本
        {
            string why;
            Check("服务器地址：https 通过，末尾斜杠去掉", MarketRules.CheckServerUrl("https://mods.example.com/", out why) == "https://mods.example.com", why);
            Check("服务器地址：开发用 http 只允许 127.0.0.1 / localhost", MarketRules.CheckServerUrl("http://127.0.0.1:8080", out _) != null && MarketRules.CheckServerUrl("http://localhost:1", out _) != null);
            Check("服务器地址：拒绝普通 http、ftp、带密码、空", MarketRules.CheckServerUrl("http://example.com", out _) == null && MarketRules.CheckServerUrl("ftp://x", out _) == null
                  && MarketRules.CheckServerUrl("https://u:p@x.com", out _) == null && MarketRules.CheckServerUrl("", out why) == null && why.Contains("未配置"));
            Check("下载地址：相对路径按基址解析，绝对 http（非本机）被拒", MarketRules.ResolveUrl("https://a.com/", "/files/x.zip", out _) == "https://a.com/files/x.zip"
                  && MarketRules.ResolveUrl("https://a.com", "http://evil.com/x.zip", out _) == null && MarketRules.ResolveUrl("https://a.com", "https://cdn.b.com/x.zip", out _) != null);
            Check("版本比较", MarketRules.CompareVersions("1.2.10", "1.2.9") > 0 && MarketRules.CompareVersions("1.0", "1.0.0") == 0 && MarketRules.CompareVersions("1.0.0-beta", "1.0.0") < 0
                  && MarketRules.CompareVersions("0.9.9", "1.0") < 0 && MarketRules.CompareVersions("v2.0", "1.9") > 0);
        }

        // ---- 接口解析
        {
            var json = "{\"total\":2,\"page\":1,\"page_size\":20,\"items\":[{\"id\":\"a\",\"name\":{\"SimpleCN\":\"甲\",\"English\":\"A\"},\"summary\":\"s\",\"author\":\"me\",\"tags\":[\"weapons\"],\"thumbnail\":\"/t/a.png\",\"downloads\":5,\"rating\":4.5,\"updated_at\":\"2026-11-01T00:00:00Z\","
                       + "\"latest\":{\"version\":\"1.2.0\",\"download\":\"/d/a.zip\",\"size\":10,\"sha256\":\"AB\",\"min_loader\":\"0.1.0\",\"game_versions\":[\"1.0\"],\"requires\":[{\"id\":\"b\",\"version\":\"1.0\"},\"c\"],\"declares\":{\"weapons\":[1901,\"x\"],\"acts\":[\"trial\"]},\"fingerprint\":\"ff\",\"changelog\":\"cl\"}},{\"id\":\"b\"}]}";
            var p = MarketJson.Page(json);
            var a = p.Items[0];
            Check("解析：分页与 ModSummary 字段", p.Total == 2 && p.Items.Count == 2 && a.Id == "a" && a.Name["SimpleCN"] == "甲" && a.Summary[""] == "s" && a.Downloads == 5 && a.Rating == 4.5 && a.Thumbnail == "/t/a.png");
            Check("解析：ModVersion（依赖对象 / 字符串两种写法，编号统一成字符串，sha256 转小写）", a.Latest.Requires.Count == 2 && a.Latest.Requires[0].Version == "1.0" && a.Latest.Requires[1].Id == "c"
                  && a.Latest.Declares["weapons"].SequenceEqual(new[] { "1901", "x" }) && a.Latest.Sha256 == "ab" && a.Latest.MinLoader == "0.1.0" && a.Latest.GameVersions[0] == "1.0");
            Check("解析：错误体 / 坏 JSON / 缺字段给明确的 MarketException", MarketJson.Error("{\"error\":{\"code\":\"x\",\"message\":\"m\"}}")?.Code == "x" && MarketJson.Error("nope") == null
                  && Throws(() => MarketJson.Page("{oops"), "bad_format") && Throws(() => MarketJson.Page("{\"total\":1}"), "bad_format") && Throws(() => MarketJson.Page("{\"items\":[{\"name\":\"x\"}]}"), "bad_format"));
            var d = MarketJson.Detail("{\"id\":\"a\",\"description\":{\"English\":\"long\"},\"screenshots\":[\"/s/1.png\"],\"versions\":[{\"version\":\"1.0\"},{\"version\":\"0.9\"}]}");
            Check("解析：ModDetail（版本列表、截图；latest 缺省取第一项）", d.Versions.Count == 2 && d.Screenshots.Count == 1 && d.Summary.Latest.Version == "1.0" && d.Description["English"] == "long");
            Check("解析：标签列表（字符串 / 对象两种）", MarketJson.Tags("[\"a\",{\"id\":\"b\"}]").SequenceEqual(new[] { "a", "b" }) && MarketJson.Tags("{\"tags\":[\"x\"]}").Count == 1);
        }

        // ---- 注册冲突与状态
        {
            var installed = new List<InstalledMod>
            {
                I("a", "1.0", true, ("weapons", new[] { "1901" }), ("acts", new[] { "trial" })),
                I("off", "1.0", false, ("weapons", new[] { "2000" })),
            };
            var c = MarketLogic.FindConflicts("new", V("1.0", ("weapons", new[] { "1901", "1902" })), installed);
            Check("冲突：与已安装且启用的 mod 同种类同编号，说明具体是哪个 mod 的哪个编号", c.Count == 1 && c[0].Owner == "a" && c[0].Kind == "weapons" && c[0].Id == "1901" && c[0].ToString().Contains("与 a 的 weapons 1901 冲突"));
            Check("冲突：被禁用的 mod 不参与；同 id 的旧版本不算（更新）", MarketLogic.FindConflicts("new", V("1.0", ("weapons", new[] { "2000" })), installed).Count == 0
                  && MarketLogic.FindConflicts("a", V("2.0", ("weapons", new[] { "1901" })), installed).Count == 0);
            Check("冲突：不同种类的同号不冲突", MarketLogic.FindConflicts("new", V("1.0", ("skills", new[] { "1901" })), installed).Count == 0);
            var occ = new Dictionary<string, ISet<string>> { ["weapons"] = new HashSet<string> { "1002" } };
            var g = MarketLogic.FindConflicts("new", V("1.0", ("weapons", new[] { "1002" }), ("heroes", new[] { "205" }), ("maps", new[] { "1" })), installed, occ);
            Check("冲突：游戏已占用号、英雄 / 地图越出 mod 区间", g.Count == 3 && g.All(x => x.Owner == "<game>"), string.Join(";", g));

            var ev = MarketLogic.Evaluate("new", V("1.0", ("weapons", new[] { "1901" })), installed, "0.1.0");
            Check("状态：冲突", ev.Status == MarketStatus.Conflict && ev.CanInstall && ev.Conflicts.Count == 1);
            var lo = V("1.0"); lo.MinLoader = "0.5.0";
            Check("状态：加载器过低（不可装）", MarketLogic.Evaluate("new", lo, installed, "0.1.0") is { Status: MarketStatus.LoaderTooOld, CanInstall: false });
            var dep = V("1.0"); dep.Requires.Add(new ModDependency { Id = "zzz" }); dep.Requires.Add(new ModDependency { Id = "a", Version = "2.0" });
            var evd = MarketLogic.Evaluate("new", dep, installed, "0.1.0");
            Check("状态：依赖缺失（未装 / 版本过低都算）", evd.Status == MarketStatus.DependencyMissing && evd.MissingDeps.Count == 2);
            Check("状态：未安装 / 已安装 / 可更新", MarketLogic.Evaluate("fresh", V("1.0"), installed, "0.1.0").Status == MarketStatus.NotInstalled
                  && MarketLogic.Evaluate("a", V("1.0"), installed, "0.1.0").Status == MarketStatus.Installed && MarketLogic.Evaluate("a", V("1.1"), installed, "0.1.0").Status == MarketStatus.UpdateAvailable);
            var gv = V("1.0"); gv.GameVersions.Add("1.0");
            Check("状态：游戏版本不符", MarketLogic.Evaluate("n", gv, installed, "0.1.0", "2.0").Status == MarketStatus.GameVersionMismatch && MarketLogic.Evaluate("n", gv, installed, "0.1.0", "1.0").Status == MarketStatus.NotInstalled);

            var top = V("1.0"); top.Requires.Add(new ModDependency { Id = "mid" });
            var mid = V("1.0"); mid.Requires.Add(new ModDependency { Id = "leaf" });
            var cand = new Dictionary<string, MarketVersion> { ["mid"] = mid, ["leaf"] = V("1.0") };
            var err = MarketLogic.PlanInstall("top", top, new List<InstalledMod>(), cand, "0.1.0", out var plan);
            Check("安装计划：依赖在前（递归），目标最后", err == null && string.Join(",", plan.Select(x => x.Id)) == "leaf,mid,top" && plan[0].IsDependency && !plan[2].IsDependency, err);
            Check("安装计划：已装的依赖不重复装；市场上找不到的依赖报错；成环报错",
                  MarketLogic.PlanInstall("top", top, new List<InstalledMod> { I("mid", "1.0", true) }, cand, "0.1.0", out plan) == null && plan.Count == 1
                  && MarketLogic.PlanInstall("top", top, new List<InstalledMod>(), new Dictionary<string, MarketVersion>(), "0.1.0", out _).Contains("找不到")
                  && MarketLogic.PlanInstall("top", top, new List<InstalledMod>(), new Dictionary<string, MarketVersion> { ["mid"] = V("1.0", ("x", new[] { "1" })) }.Also(c2 => c2["mid"].Requires.Add(new ModDependency { Id = "top" })), "0.1.0", out _).Contains("成环"));
        }

        // ---- 压缩包条目校验（恶意用例）
        {
            Check("压缩包：正常包通过", Zcheck(GoodZip("m", "1.0"), "m") == null);
            Check("压缩包：路径穿越 ../", Zcheck(MakeZip(z => { Add(z, "m/mod.json", "{}"); Add(z, "m/../evil.json", "x"); }), "m")?.Contains("穿越") == true);
            Check("压缩包：反斜杠穿越 ..\\", Zcheck(MakeZip(z => { Add(z, "m/mod.json", "{}"); Add(z, "m\\..\\evil.json", "x"); }), "m")?.Contains("穿越") == true);
            Check("压缩包：绝对路径与盘符", Zcheck(MakeZip(z => Add(z, "/etc/x.json", "x")), "m")?.Contains("绝对") == true && Zcheck(MakeZip(z => Add(z, "C:/x.json", "x")), "m")?.Contains("绝对") == true);
            Check("压缩包：禁用扩展名 .dll .exe .bat .ps1 .py 无扩展名", new[] { "a.dll", "a.exe", "a.bat", "a.ps1", "a.py", "noext", "a.cmd", "a.js", "a.sh" }
                  .All(n => Zcheck(MakeZip(z => { Add(z, "m/mod.json", "{}"); Add(z, "m/" + n, "x"); }), "m")?.Contains("文件类型") == true));
            Check("压缩包：大小写扩展名也认（.DLL 被拒，.PNG 放行）", Zcheck(MakeZip(z => { Add(z, "m/mod.json", "{}"); Add(z, "m/a.DLL", "x"); }), "m") != null
                  && Zcheck(MakeZip(z => { Add(z, "m/mod.json", "{}"); Add(z, "m/a.PNG", "x"); }), "m") == null);
            Check("压缩包：根目录名与 id 不符 / 多个根目录 / 根目录直接放文件", Zcheck(MakeZip(z => Add(z, "other/mod.json", "{}")), "m")?.Contains("根目录") == true
                  && Zcheck(MakeZip(z => { Add(z, "m/mod.json", "{}"); Add(z, "n/a.json", "{}"); }), "m")?.Contains("根目录") == true && Zcheck(MakeZip(z => Add(z, "mod.json", "{}")), "m")?.Contains("根目录") == true);
            Check("压缩包：缺 mod.json", Zcheck(MakeZip(z => Add(z, "m/client.json", "{}")), "m")?.Contains("mod.json") == true);
            Check("压缩包：符号链接条目", Zcheck(MakeZip(z => { Add(z, "m/mod.json", "{}"); var e = z.CreateEntry("m/link.json"); e.ExternalAttributes = unchecked((int)(0xA1FFu << 16)); using var w = new StreamWriter(e.Open()); w.Write("/etc/passwd"); }), "m")?.Contains("符号链接") == true);
            Check("压缩包：大小写不同的重复路径", Zcheck(MakeZip(z => { Add(z, "m/mod.json", "{}"); Add(z, "m/a.json", "1"); Add(z, "m/A.json", "2"); }), "m")?.Contains("重复") == true);
            Check("压缩包：条目数与解压后总大小上限", ZipCheckLimits(MakeZip(z => { Add(z, "m/mod.json", "{}"); for (var i = 0; i < 6; i++) Add(z, $"m/f{i}.json", "x"); }), maxEntries: 5)?.Contains("过多") == true
                  && ZipCheckLimits(MakeZip(z => { Add(z, "m/mod.json", "{}"); Add(z, "m/big.json", new string('x', 5000)); }), maxUnpacked: 1000)?.Contains("上限") == true);
        }

        // ---- 端到端：本机 HttpListener 当服务端
        {
            var work = newRoot();
            var modsDir = Path.Combine(work, "mods");
            var stateDir = Path.Combine(work, "gfmod");
            using var server = new Server();
            var zip1 = GoodZip("demo", "1.0");
            var zip2 = GoodZip("demo", "1.1", "{\"weapons\":[{\"sid\":1902,\"template\":1002,\"name\":{\"English\":\"g\"},\"desc\":{}}]}");
            string Sha(byte[] b) => MarketRules.Sha256Hex(new MemoryStream(b));
            MarketVersion Ver(string version, byte[] zip) => new() { Version = version, Download = "/files/demo-" + version + ".zip", Size = zip.Length, Sha256 = Sha(zip), Fingerprint = FingerprintOf(zip, "demo", work) };
            var v1 = Ver("1.0", zip1);
            var v2 = Ver("1.1", zip2);
            server.Put("/files/demo-1.0.zip", zip1);
            server.Put("/files/demo-1.1.zip", zip2);
            server.PutJson("/api/v1/tags", "[\"weapons\",\"heroes\"]");
            server.PutJson("/api/v1/mods/demo", "{\"id\":\"demo\",\"versions\":[{\"version\":\"1.1\",\"download\":\"/files/demo-1.1.zip\"}]}");
            using var client = new MarketClient(server.Base, "0.1.0");

            var tags = client.TagsAsync().GetAwaiter().GetResult();
            Check("端到端：取标签、详情；请求只带固定 User-Agent，没有 Cookie / 认证头", tags.Count == 2 && client.DetailAsync("demo").GetAwaiter().GetResult().Versions.Count == 1
                  && server.UserAgents.All(u => u == "GFMod/0.1.0") && !server.Headers.Contains("cookie") && !server.Headers.Contains("authorization"), string.Join("|", server.UserAgents));
            var nf = CatchCode(() => client.DetailAsync("missing").GetAwaiter().GetResult());
            Check("端到端：404 带错误体 -> MarketException(code, message)", nf == "not_found");
            Check("端到端：连不上服务器 -> network 错误而不崩", CatchCode(() => { using var c2 = new MarketClient("http://127.0.0.1:1", "0.1.0", TimeSpan.FromSeconds(3)); c2.TagsAsync().GetAwaiter().GetResult(); }) is "network" or "timeout");
            server.PutJson("/api/v1/mods/bad", "<html>not json</html>");
            Check("端到端：服务器回了非 JSON -> bad_format", CatchCode(() => client.DetailAsync("bad").GetAwaiter().GetResult()) == "bad_format");

            var steps = new List<string>();
            var r1 = MarketInstaller.InstallAsync(client, "demo", v1, modsDir, stateDir, (s, g, t) => { if (!steps.Contains(s)) steps.Add(s); }, CancellationToken.None).GetAwaiter().GetResult();
            Check("安装：下载 / 校验 / 解压 / 完成各步，mods/demo 就位且指纹一致", File.Exists(Path.Combine(modsDir, "demo", "mod.json")) && r1.TrashDir == null && r1.Fingerprint == v1.Fingerprint
                  && string.Join(",", steps) == "下载中,校验中,解压中,完成", string.Join(",", steps));
            Check("安装：临时目录已清理", !Directory.Exists(Path.Combine(stateDir, "tmp")) || Directory.GetDirectories(Path.Combine(stateDir, "tmp")).Length == 0);
            Check("安装后 ModScanner 能读到它", ModScanner.Scan(modsDir).Mods.Any(m => m.Id == "demo" && m.Version == "1.0"));

            var r2 = MarketInstaller.InstallAsync(client, "demo", v2, modsDir, stateDir, null, CancellationToken.None).GetAwaiter().GetResult();
            Check("更新：旧版本移到 trash/<id>-<版本>-<时间>，新版本就位", r2.TrashDir != null && Path.GetFileName(r2.TrashDir).StartsWith("demo-1.0-") && File.Exists(Path.Combine(r2.TrashDir, "mod.json"))
                  && ModMeta.Read(Path.Combine(modsDir, "demo")).Version == "1.1");
            Check("重新校验：一致返回 null；文件被改后报告不一致", MarketInstaller.Verify(Path.Combine(modsDir, "demo"), v2) == null && Tamper(Path.Combine(modsDir, "demo", "assets", "a.png")) && MarketInstaller.Verify(Path.Combine(modsDir, "demo"), v2)?.Contains("不一致") == true);

            // 各类失败：都不改动现有安装
            var before = ModMeta.Read(Path.Combine(modsDir, "demo")).Version;
            var badSha = Ver("1.1", zip2); badSha.Sha256 = new string('0', 64);
            Check("失败：sha256 不符被拒，现有安装不变", CatchCode(() => Install(client, "demo", badSha, modsDir, stateDir)) == "sha256_mismatch" && ModMeta.Read(Path.Combine(modsDir, "demo")).Version == before);
            var badSize = Ver("1.1", zip2); badSize.Size = zip2.Length + 5;
            Check("失败：size 不符被拒", CatchCode(() => Install(client, "demo", badSize, modsDir, stateDir)) is "size_mismatch" or "too_large");
            var noSha = Ver("1.1", zip2); noSha.Sha256 = "";
            Check("失败：市场信息缺 sha256 拒绝安装", CatchCode(() => Install(client, "demo", noSha, modsDir, stateDir)) == "no_sha256");
            var wrongVer = Ver("9.9", zip2); wrongVer.Download = "/files/demo-1.1.zip";
            Check("失败：mod.json 的 version 与市场信息不一致", CatchCode(() => Install(client, "demo", wrongVer, modsDir, stateDir)) == "version_mismatch");
            var wrongFp = Ver("1.1", zip2); wrongFp.Fingerprint = new string('a', 64);
            Check("失败：解压后指纹与市场信息不一致", CatchCode(() => Install(client, "demo", wrongFp, modsDir, stateDir)) == "fingerprint_mismatch");
            var otherId = GoodZip("other", "1.0");
            server.Put("/files/other.zip", otherId);
            var mismatch = new MarketVersion { Version = "1.0", Download = "/files/other.zip", Size = otherId.Length, Sha256 = Sha(otherId) };
            Check("失败：包里的 id 与要安装的 id 不符（根目录不对）", CatchCode(() => Install(client, "demo", mismatch, modsDir, stateDir)) == "bad_zip");
            var evil = MakeZip(z => { Add(z, "demo/mod.json", ModJson("demo", "1.1")); Add(z, "demo/../../escape.json", "x"); });
            server.Put("/files/evil.zip", evil);
            var evilV = new MarketVersion { Version = "1.1", Download = "/files/evil.zip", Size = evil.Length, Sha256 = Sha(evil) };
            Check("失败：路径穿越包被拒，且没有文件逃出", CatchCode(() => Install(client, "demo", evilV, modsDir, stateDir)) == "bad_zip" && !File.Exists(Path.Combine(work, "escape.json")) && !File.Exists(Path.Combine(stateDir, "escape.json")));
            var dll = MakeZip(z => { Add(z, "demo/mod.json", ModJson("demo", "1.1")); Add(z, "demo/payload.dll", "MZ"); });
            server.Put("/files/dll.zip", dll);
            Check("失败：含 .dll 的包被拒", CatchCode(() => Install(client, "demo", new MarketVersion { Version = "1.1", Download = "/files/dll.zip", Size = dll.Length, Sha256 = Sha(dll) }, modsDir, stateDir)) == "bad_zip");
            Check("失败：下载地址是外部 http 被拒", CatchCode(() => Install(client, "demo", new MarketVersion { Version = "1.1", Download = "http://evil.example.com/x.zip", Sha256 = new string('a', 64) }, modsDir, stateDir)) == "bad_url");
            Check("失败：下载 404 -> 明确错误", CatchCode(() => Install(client, "demo", new MarketVersion { Version = "1.1", Download = "/files/none.zip", Sha256 = new string('a', 64) }, modsDir, stateDir)) == "not_found");
            var cts = new CancellationTokenSource(); cts.Cancel();
            Check("取消：已取消的令牌立即停止且不留半成品", Throws2(() => MarketInstaller.InstallAsync(client, "demo", v2, modsDir, stateDir, null, cts.Token).GetAwaiter().GetResult())
                  && ModMeta.Read(Path.Combine(modsDir, "demo")).Version == before);
            Check("失败后：mods 目录里只有 demo，没有半成品", Directory.GetDirectories(modsDir).Select(Path.GetFileName).SequenceEqual(new[] { "demo" }));

            // 压缩炸弹：zip 头声明很小，实际解出来更大（这里用 Stored 条目手工改 central directory 不易，改测 ExtractChecked 的"超过声明"分支由 ZipSafety 总量上限覆盖）
            var trashDirs = Directory.GetDirectories(MarketInstaller.TrashDir(stateDir)).Length;
            var tr = MarketInstaller.Uninstall(Path.Combine(modsDir, "demo"), "demo", modsDir, stateDir);
            Check("卸载：移到 trash 而不是删除，mods 里没有了", !Directory.Exists(Path.Combine(modsDir, "demo")) && Directory.Exists(tr) && Directory.GetDirectories(MarketInstaller.TrashDir(stateDir)).Length == trashDirs + 1);
            Check("卸载：目标不在 mods 之下被拒（不会删别处）", CatchCode(() => MarketInstaller.Uninstall(work, "demo", modsDir, stateDir)) == "bad_path");
            Check("全新安装到不存在的 mods 目录", MarketInstaller.InstallAsync(client, "demo", v1, Path.Combine(work, "mods2"), stateDir, null, CancellationToken.None).GetAwaiter().GetResult().TrashDir == null);

            // 换位失败回滚：目标被占用的文件阻止 Move 时，旧版本要移回
            var stagedRoot = Path.Combine(work, "staged"); Directory.CreateDirectory(Path.Combine(stagedRoot, "demo"));
            File.WriteAllText(Path.Combine(stagedRoot, "demo", "mod.json"), ModJson("demo", "3.0"));
            var m3 = Path.Combine(work, "mods3"); Directory.CreateDirectory(Path.Combine(m3, "demo")); File.WriteAllText(Path.Combine(m3, "demo", "mod.json"), ModJson("demo", "2.0"));
            Check("原子替换：staged 目录不存在时抛错并把旧版本移回", Throws2(() => MarketInstaller.Swap(Path.Combine(work, "no-such"), "demo", "3.0", m3, stateDir)) && ModMeta.Read(Path.Combine(m3, "demo")).Version == "2.0");
            Check("原子替换：成功时 mods/demo 是新版本", MarketInstaller.Swap(Path.Combine(stagedRoot, "demo"), "demo", "3.0", m3, stateDir).TrashDir != null && ModMeta.Read(Path.Combine(m3, "demo")).Version == "3.0");
        }

        // ---- 缩略图缓存
        {
            var dir = newRoot();
            for (var i = 0; i < 6; i++)
            {
                var f = ThumbCache.FileFor(dir, "https://x/" + i);
                File.WriteAllBytes(f, new byte[100]);
                File.SetLastWriteTimeUtc(f, DateTime.UtcNow.AddMinutes(-10 + i));
            }

            ThumbCache.Prune(dir, maxFiles: 4, maxBytes: 1000);
            Check("缩略图缓存：超过文件数上限按最旧优先删", Directory.GetFiles(dir).Length == 4 && File.Exists(ThumbCache.FileFor(dir, "https://x/5")) && !File.Exists(ThumbCache.FileFor(dir, "https://x/0")));
            ThumbCache.Prune(dir, maxFiles: 100, maxBytes: 250);
            Check("缩略图缓存：超过总大小上限继续删", Directory.GetFiles(dir).Length == 2);
            Check("缩略图缓存：同一地址同一文件名，不同地址不同", ThumbCache.FileFor(dir, "u") == ThumbCache.FileFor(dir, "u") && ThumbCache.FileFor(dir, "u") != ThumbCache.FileFor(dir, "v"));
        }

        // ---- 与 SDK 产物的契约：开发机上用 gfmod pack / market-index 生成的样例（modkit/dev/build/market，不入库），有就逐项核对
        {
            var modkit = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "../../../.."));
            var index = Path.Combine(modkit, "dev/build/market/index.json");
            if (!File.Exists(index)) Console.WriteLine($"skip 市场样例契约：没有 {index}（先跑 gfmod market-index）");
            else
            {
                var page = MarketJson.Page(File.ReadAllText(index));
                Check("契约：SDK 生成的索引能被 C# 解析，条目有 id / 最新版本 / 下载地址 / sha256 / 声明", page.Items.Count > 0 && page.Items.All(i => i.Latest != null && i.Latest.Download.Length > 0 && i.Latest.Sha256.Length == 64 && i.Latest.Declares != null));
                var root = Path.GetDirectoryName(index);
                var bad = new List<string>();
                foreach (var item in page.Items)
                {
                    var zipPath = Path.Combine(root, item.Latest.Download.TrimStart('/').Replace('/', Path.DirectorySeparatorChar));
                    if (!File.Exists(zipPath)) { bad.Add(item.Id + ": 找不到 " + zipPath); continue; }
                    if (MarketRules.Sha256Hex(zipPath) != item.Latest.Sha256) bad.Add(item.Id + ": sha256 不符");
                    using var z = ZipFile.OpenRead(zipPath);
                    var err = ZipSafety.Check(z, item.Id, out _);
                    if (err != null) bad.Add(item.Id + ": " + err);
                }

                Check("契约：每个包 sha256 与索引一致、条目校验通过", bad.Count == 0, string.Join("; ", bad));

                // 跨语言核对：Python 算的 sha256 / 指纹与 C# 安装器算的一致——真的把每个包经本机服务端装一遍
                using var srv = new Server();
                var work2 = newRoot();
                var failed = new List<string>();
                using var cl = new MarketClient(srv.Base, "0.1.0");
                foreach (var item in page.Items)
                {
                    var rel = item.Latest.Download.TrimStart('/');
                    srv.Put("/" + rel, File.ReadAllBytes(Path.Combine(root, rel.Replace('/', Path.DirectorySeparatorChar))));
                    try { MarketInstaller.InstallAsync(cl, item.Id, item.Latest, Path.Combine(work2, "mods"), Path.Combine(work2, "gfmod"), null, CancellationToken.None).GetAwaiter().GetResult(); }
                    catch (Exception e) { failed.Add($"{item.Id}: {(e is MarketException m ? m.Code + " " : "")}{e.Message}"); }
                }

                Check($"契约：SDK 打的 {page.Items.Count} 个包都能被 C# 安装器装上（含指纹一致）", failed.Count == 0, string.Join("; ", failed));
            }
        }

        return failures;
    }

    static string ZipCheckLimits(byte[] zip, long maxUnpacked = MarketRules.MaxUnpackedBytes, int maxEntries = MarketRules.MaxEntries)
    {
        using var z = new ZipArchive(new MemoryStream(zip), ZipArchiveMode.Read);
        return ZipSafety.Check(z, "m", out _, maxUnpacked, maxEntries);
    }

    static void Install(MarketClient c, string id, MarketVersion v, string modsDir, string stateDir) =>
        MarketInstaller.InstallAsync(c, id, v, modsDir, stateDir, null, CancellationToken.None).GetAwaiter().GetResult();

    static bool Tamper(string file) { File.AppendAllText(file, "changed"); return true; }

    static T Also<T>(this T x, Action<T> f) { f(x); return x; }

    static bool Throws(Action a, string code)
    {
        try { a(); return false; }
        catch (MarketException e) { return e.Code == code; }
    }

    static bool Throws2(Action a)
    {
        try { a(); return false; }
        catch (Exception) { return true; }
    }

    static string CatchCode(Action a)
    {
        try { a(); return null; }
        catch (MarketException e) { return e.Code; }
        catch (AggregateException e) when (e.InnerException is MarketException m) { return m.Code; }
    }
}
