// 版本与兼容握手的离线测试：版本号单一来源（功能表 sdk/gfmod_sdk/data/loader_features.json -> LoaderVersionInfo）、
// mod.json 的 min_loader / gfmod 检查与隔离（LoaderCompat）、联机指纹的平台前缀（PlatformStamp）、市场的兼容判断。由 Program.cs 在汇总前调用，返回失败个数。
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text.Json;
using GFMod.Loader;

static class VersionTests
{
    static int failures;

    static void Check(string name, bool ok, string detail = "")
    {
        Console.WriteLine($"{(ok ? "ok  " : "FAIL")} 版本：{name} {(ok ? "" : detail)}");
        if (!ok) failures++;
    }

    static void Mod(string root, string folder, string id, string requires = "", string modJsonExtra = "", string client = "{\"weapons\":[]}")
    {
        var d = Path.Combine(root, folder);
        Directory.CreateDirectory(Path.Combine(d, "logic"));
        File.WriteAllText(Path.Combine(d, "mod.json"), $"{{\"id\":\"{id}\",\"version\":\"1.0\",\"requires\":[{requires}],\"modules\":[\"m\"]{modJsonExtra}}}");
        File.WriteAllText(Path.Combine(d, "client.json"), client);
        File.WriteAllText(Path.Combine(d, "logic", "m.pyc"), "x");
    }

    public static int Run(Func<string> newRoot)
    {
        failures = 0;
        var modkit = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "../../../.."));
        using var doc = JsonDocument.Parse(File.ReadAllText(Path.Combine(modkit, "sdk", "gfmod_sdk", "data", "loader_features.json")));
        var t = doc.RootElement;

        // ---- 版本号单一来源：功能表 -> 编译时生成的常量；GFMod.Api 的程序集版本
        Check("加载器版本来自功能表（GFModVersion.props 生成），各处同值", LoaderVersionInfo.Loader == t.GetProperty("loader_version").GetString() &&
              CsharpRules.LoaderVersion == LoaderVersionInfo.Loader && LoaderCompat.Version == LoaderVersionInfo.Loader, LoaderVersionInfo.Loader);
        Check("本次升到 0.11.0、GFMod.Api 1.2、结构版本 1", LoaderVersionInfo.Loader == "0.11.0" && LoaderVersionInfo.Api == "1.2" && LoaderCompat.Structure == t.GetProperty("structure").GetInt32() && LoaderCompat.Structure == 1);
        // 版本按数字分段比，不按字符串（"0.10.0" < "0.9.0" 按字符串成立）：0.10.0 的加载器接受 min_loader 0.9.0 / 0.10.0 的 mod，0.9.0 的加载器拒绝 0.10.0 的 mod
        Check("版本按数字分段比较：0.10.0 > 0.9.0", MarketRules.CompareVersions("0.10.0", "0.9.0") > 0 && MarketRules.CompareVersions("0.9.0", "0.10.0") < 0 &&
              MarketRules.CompareVersions("0.10", "0.10.0") == 0 && LoaderCompat.Check("0.9.0", 1, "0.10.0") == null && LoaderCompat.Check("0.10.0", 1, "0.10.0") == null &&
              LoaderCompat.Check("0.10.0", 1, "0.9.0") is { Need: "0.10.0" } && LoaderCompat.Check("0.11.0", 1, "0.10.0") is { Need: "0.11.0" });
        Check("GFMod.Api 1.2：ctx.Camera / ctx.Crosshair（按持有者的视野偏移与原版准星显隐）",
              typeof(GFMod.Api.IGFModContext).GetProperty("Camera") != null && typeof(GFMod.Api.IGFModContext).GetProperty("Crosshair") != null &&
              typeof(PluginContext).GetProperty("Camera") != null && typeof(PluginContext).GetProperty("Crosshair") != null);
        var verField = typeof(GFMod.Api.ApiInfo).GetField("Version", BindingFlags.Public | BindingFlags.Static);
        Check("ApiInfo.Version 是 static readonly（不会被内联进插件），值 = 实际加载的 GFMod.Api 的程序集版本 = 功能表 api_version",
              verField != null && verField.IsInitOnly && !verField.IsLiteral && GFMod.Api.ApiInfo.Version == t.GetProperty("api_version").GetString(), GFMod.Api.ApiInfo.Version);
        Check("ctx.LoaderVersion：接口有这个属性，平台实现返回加载器版本",
              typeof(GFMod.Api.IGFModContext).GetProperty("LoaderVersion") != null && typeof(PluginContext).GetProperty("LoaderVersion") != null);

        // 功能表登记的枚举取值与加载器认识的一致（加载器加了节点种类 / 步骤 / 样式却没登记进功能表 -> 这里失败，登记后 SDK 的快照测试逼着递增版本）
        HashSet<string> Known(string path)
        {
            var set = new HashSet<string>(StringComparer.Ordinal);
            foreach (var v in t.GetProperty("client").GetProperty("values").EnumerateArray())
                if (v.GetProperty("paths").EnumerateArray().Any(p => p.GetString() == path))
                    foreach (var k in v.GetProperty("known").EnumerateArray()) set.Add(k.GetString());
            return set;
        }

        Check("功能表的节点种类 = SkillMath.Kinds", Known("skills[].nodes[].kind").SetEquals(SkillMath.Kinds), string.Join(",", Known("skills[].nodes[].kind")));
        Check("功能表的表现步骤 = SkillMath.Steps（三处 show 同一组）", Known("skills[].show.*[].do").SetEquals(SkillMath.Steps) &&
              Known("skills[].nodes[].show.*[].do").SetEquals(SkillMath.Steps) && Known("modes[].show.*[].do").SetEquals(SkillMath.Steps));
        Check("功能表的准星样式 = CrosshairModel.Styles / StateStyles", Known("modes[].crosshair.default.style").SetEquals(CrosshairModel.Styles) &&
              Known("modes[].crosshair.while.*.style").SetEquals(CrosshairModel.StateStyles));
        Check("功能表的 pips 形状 = CrosshairModel.PipShapes（两种写法的位置）", Known("modes[].crosshair.default.pips.shape").SetEquals(CrosshairModel.PipShapes) &&
              Known("modes[].crosshair.pips.shape").SetEquals(CrosshairModel.PipShapes));
        Check("功能表的形态 forbid = ModeLogic.ClientForbid", Known("modes[].forbid[]").SetEquals(ModeLogic.ClientForbid.Keys));
        Check("功能表的怪物档位 = Spec.MonsterKind.Tiers（MonsterKind.Check 认的）", Known("monsters[].tier").SetEquals(Spec.MonsterKind.Tiers));
        Check("功能表的 mod 声音 bus / space = Spec.Sound.Buses / Spaces（两处 show 同一组），每个组合 SoundRoute 都有分组",
              Known("skills[].show.*[].bus").SetEquals(Spec.Sound.Buses) && Known("skills[].nodes[].show.*[].bus").SetEquals(Spec.Sound.Buses) &&
              Known("skills[].show.*[].space").SetEquals(Spec.Sound.Spaces) && Known("skills[].nodes[].show.*[].space").SetEquals(Spec.Sound.Spaces) &&
              Spec.Sound.Buses.All(b => Spec.Sound.Spaces.All(sp => SoundRoute.Group(b, sp) != null)));
        var keys = t.GetProperty("client").GetProperty("keys").EnumerateArray().Select(k => k.GetString()).ToHashSet();
        Check("功能表登记了 sound 步骤的新键（SoundRoute.Check 读的 wav / bus / space / volume / pitch，两处 show）",
              new[] { "skills[].show.*[]", "skills[].nodes[].show.*[]" }.All(tl => new[] { SoundRoute.WavKey, "bus", "space", "volume", "pitch" }.All(k => keys.Contains(tl + "." + k))));

        // ---- LoaderCompat.Check（扫描与市场同一个判断）
        Check("Check：不限 / 等于当前 / 低于当前 -> 满足", LoaderCompat.Check("", 0) == null && LoaderCompat.Check("0.3.0", 1) == null && LoaderCompat.Check("0.3", 1) == null && LoaderCompat.Check("0.2.0", 1) == null);
        var hi = LoaderCompat.Check("0.3.1", 1, "0.3.0");
        Check("Check：高于当前 -> 需要加载器 ≥ x.y", hi != null && hi.Need == "0.3.1" && hi.Why == "需要加载器 ≥ 0.3.1（当前 0.3.0）" && hi.Label(true) == "需要加载器 ≥ 0.3.1", hi?.Why);
        var st = LoaderCompat.Check("0.2.0", 2, "0.3.0", 1);
        Check("Check：结构版本太新 -> 需要更新的加载器（不知道版本时不写）", st != null && st.Need == "" && st.Why.Contains("gfmod=2") && st.Label(true) == "需要更新的加载器", st?.Why);
        Check("Check：结构版本与 min_loader 都太新 -> 写出 min_loader", LoaderCompat.Check("0.9.0", 2, "0.3.0", 1) is { Need: "0.9.0" });

        // ---- 扫描：拒绝过新的 mod，只剔出它与依赖它的
        {
            var root = newRoot();
            Mod(root, "good", "good");
            // 太新的 mod 的 client.json 这个加载器读不懂（英雄缺 sid）：版本检查在解析之前，状态是"需要加载器"而不是"解析失败"
            Mod(root, "future", "future", modJsonExtra: ",\"min_loader\":\"99.0.0\",\"gfmod\":1", client: "{\"heroes\":[{\"name\":{}}]}");
            Mod(root, "addon", "addon", "\"future\"");
            Mod(root, "newstruct", "newstruct", modJsonExtra: ",\"gfmod\":2");
            Mod(root, "same", "same", modJsonExtra: $",\"min_loader\":\"{LoaderVersionInfo.Loader}\"");
            var r = ModScanner.Scan(root);
            var order = string.Join(",", r.Mods.Select(m => m.Id));
            Check("过新的 mod 只剔出它：其它照常加载（min_loader = 当前版本的照常）", r.Ok && order == "good,same", order + " " + r.Error);
            var f = r.Skipped.SingleOrDefault(s => s.Folder == "future");
            Check("加载器拒绝过新的 mod：状态 LoaderTooOld、需要的版本、原因带目录名", f != null && f.Status == ModStatus.LoaderTooOld && f.NeedLoader == "99.0.0" &&
                  f.Error == $"mod 'future': 需要加载器 ≥ 99.0.0（当前 {LoaderVersionInfo.Loader}）", f?.Error);
            var ns = r.Skipped.SingleOrDefault(s => s.Folder == "newstruct");
            Check("结构版本 gfmod 太新：同样剔出", ns != null && ns.Status == ModStatus.LoaderTooOld && ns.NeedLoader == "" && ns.Error.Contains("gfmod=2"), ns?.Error);
            var res = ModResolver.Resolve(r.All, null, r.Skipped);
            Check("依赖过新 mod 的也剔出（依赖未加载，原因写出需要的版本）", res.Error == null && res.Status["addon"] == ModStatus.DependencyBroken && res.Message["addon"].Contains("需要加载器 ≥ 99.0.0"), res.Message.GetValueOrDefault("addon"));
            Check("读到的 mod 记下它要求的版本", r.Mods.Single(m => m.Id == "same").MinLoader == LoaderVersionInfo.Loader && r.Mods.Single(m => m.Id == "good").MinLoader == "");
            var snap = WorkshopBuilder.Build(r, new HashSet<string>(), new HashSet<string>(), null, "SimpleCN");
            var fe = snap.Entries.Single(e => e.Folder == "future");
            Check("创意工坊：状态「需要加载器 ≥ 99.0.0」、详情写原因、勾选框可用，整套仍生效", fe.Status == ModStatus.LoaderTooOld && StatusText.Label(fe, true) == "需要加载器 ≥ 99.0.0" &&
                  StatusText.Describe(fe, true) == $"需要加载器 ≥ 99.0.0：mod 'future': 需要加载器 ≥ 99.0.0（当前 {LoaderVersionInfo.Loader}）" && fe.UserEnabled && fe.ToggleKey == "future" &&
                  snap.GlobalOk && snap.SkippedCount == 2 && StatusText.Label(snap.Entries.Single(e => e.Folder == "newstruct"), true) == "需要更新的加载器", StatusText.Describe(fe, true));
            var r2 = ModScanner.Scan(root, new HashSet<string> { "future" });
            Check("过新的 mod 可以按目录名禁用（不再检查、不再解析）", r2.Ok && r2.Skipped.All(s => s.Folder != "future") && r2.All.Any(m => m.Folder == "future" && !m.Parsed));
        }
        foreach (var (extra, want) in new[]
                 {
                     (",\"min_loader\":\"latest\"", "mod 'bad': mod.json min_loader 必须是点分数字版本"),
                     (",\"min_loader\":3", "mod 'bad': mod.json min_loader 必须是字符串版本号"),
                     (",\"gfmod\":\"1\"", "mod 'bad': mod.json gfmod（结构版本）必须是非负整数"),
                 })
        {
            var root = newRoot();
            Mod(root, "bad", "bad", modJsonExtra: extra);
            var r = ModScanner.Scan(root);
            var e = r.Skipped.SingleOrDefault();
            Check($"版本字段格式不对 -> 解析失败：{extra}", e != null && e.Status == ModStatus.ParseError && e.Error.StartsWith(want), e?.Error);
        }

        // ---- 联机指纹含平台（加载器版本 + 运行时哈希）
        {
            var root = newRoot();
            Mod(root, "a", "a"); Mod(root, "b", "b");
            string F(PlatformStamp p) => ModScanner.Scan(root, null, p).Fingerprint;
            var baseFp = F(new PlatformStamp { Loader = "0.3.0", Runtime = "aa" });
            Check("指纹含加载器版本：mod 相同、加载器不同 -> 指纹不同", baseFp != F(new PlatformStamp { Loader = "0.3.1", Runtime = "aa" }));
            Check("指纹含运行时哈希：mod 与加载器相同、运行时不同 -> 指纹不同", baseFp != F(new PlatformStamp { Loader = "0.3.0", Runtime = "bb" }));
            Check("同平台同 mod -> 指纹相同；不带平台（市场的单个 mod 指纹）与带平台的不同", baseFp == F(new PlatformStamp { Loader = "0.3.0", Runtime = "aa" }) && baseFp != F(null) && baseFp.Length == 64);
            var scan = ModScanner.Scan(root, null, new PlatformStamp { Loader = "0.3.0", Runtime = "aa" });
            Check("ScanResult 记下平台（session.json 的 loader_version / runtime_hash 取它）", scan.Platform.Loader == "0.3.0" && scan.Platform.Runtime == "aa" && scan.Platform.Line == "platform loader=0.3.0 runtime=aa");

            var plug = newRoot();
            Directory.CreateDirectory(Path.Combine(plug, "runtime", "gfmod"));
            var pyc = Path.Combine(plug, "runtime", "gfmod", "x.pyc");
            byte[] Pyc(byte mtime, byte body) => new byte[] { 0x33, 0x0d, 0x0d, 0x0a, mtime, 0, 0, 0, 9, 0, 0, 0, 0xe3, body, 1, 2 };
            File.WriteAllBytes(pyc, Pyc(1, 7));
            File.WriteAllText(Path.Combine(plug, "bootstrap.b64"), "AAAA");
            var h1 = PlatformStamp.RuntimeHash(plug);
            File.WriteAllBytes(pyc, Pyc(2, 7));
            var h2 = PlatformStamp.RuntimeHash(plug);
            File.WriteAllBytes(pyc, Pyc(2, 8));
            var h3 = PlatformStamp.RuntimeHash(plug);
            File.WriteAllText(Path.Combine(plug, "bootstrap.b64"), "BBBB");
            var h4 = PlatformStamp.RuntimeHash(plug);
            Check("运行时哈希：只算 pyc 的代码（12 字节头里的 mtime 不算）、代码或引导代码变了就变、没有运行时为空",
                  h1.Length == 64 && h1 == h2 && h2 != h3 && h3 != h4 && PlatformStamp.RuntimeHash(newRoot()) == "" && PlatformStamp.Of(plug).Loader == LoaderVersionInfo.Loader);
        }

        // ---- 市场的兼容判断：同一个 LoaderCompat，传游戏版本
        {
            var none = new List<InstalledMod>();
            var v = new MarketVersion { Version = "1.0", MinLoader = "0.4.0" };
            var ev = MarketLogic.Evaluate("x", v, none, "0.3.0");
            Check("市场：min_loader 高于本机加载器 -> 加载器版本过低、不可装，说明与扫描同一句", ev.Status == MarketStatus.LoaderTooOld && !ev.CanInstall && ev.Note == LoaderCompat.Check("0.4.0", 0, "0.3.0").Why, ev.Note);
            Check("市场：min_loader 等于本机 -> 可装", MarketLogic.Evaluate("x", new MarketVersion { Version = "1.0", MinLoader = "0.3.0" }, none, "0.3.0").Status == MarketStatus.NotInstalled);
            var gv = new MarketVersion { Version = "1.0", MinLoader = "0.2.0", GameVersions = new List<string> { "1.2.3" } };
            Check("市场：传了游戏版本才比较 game_versions", MarketLogic.Evaluate("x", gv, none, "0.3.0", "1.2.4").Status == MarketStatus.GameVersionMismatch &&
                  MarketLogic.Evaluate("x", gv, none, "0.3.0", "1.2.3").Status == MarketStatus.NotInstalled && MarketLogic.Evaluate("x", gv, none, "0.3.0", null).Status == MarketStatus.NotInstalled);
            var dep = new MarketVersion { Version = "1.0", MinLoader = "0.5.0" };
            var top = new MarketVersion { Version = "1.0" };
            top.Requires.Add(new ModDependency { Id = "dep" });
            var err = MarketLogic.PlanInstall("top", top, none, new Dictionary<string, MarketVersion> { ["dep"] = dep }, "0.3.0", out _);
            Check("市场：依赖需要更新的加载器 -> 安装计划报出同一句", err != null && err.Contains("dep") && err.Contains("需要加载器 ≥ 0.5.0"), err);
        }

        return failures;
    }
}
