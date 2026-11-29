// 创意工坊纯逻辑（WorkshopModel.cs）与 ModScanner 禁用规则的离线测试。由 Program.cs 在汇总前调用，返回失败个数。
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using GFMod.Loader;

static class WorkshopTests
{
    static int failures;

    static void Check(string name, bool ok, string detail = "")
    {
        Console.WriteLine($"{(ok ? "ok  " : "FAIL")} 工坊：{name} {(ok ? "" : detail)}");
        if (!ok) failures++;
    }

    static void Mod(string root, string folder, string id, string requires = "", string weapons = "", string modJsonExtra = "", string client = null)
    {
        var d = Path.Combine(root, folder);
        Directory.CreateDirectory(Path.Combine(d, "logic"));
        File.WriteAllText(Path.Combine(d, "mod.json"),
            $"{{\"id\":\"{id}\",\"version\":\"1.0\",\"requires\":[{requires}],\"modules\":[\"guns\"]{modJsonExtra}}}");
        File.WriteAllText(Path.Combine(d, "client.json"), client ?? $"{{\"weapons\":[{weapons}]}}");
        File.WriteAllText(Path.Combine(d, "logic", "guns.pyc"), "x");
    }

    static string W(int sid) => $"{{\"sid\":{sid},\"template\":1002,\"name\":{{\"English\":\"g\"}},\"desc\":{{}}}}";

    static ISet<string> Set(params string[] ids) => new HashSet<string>(ids, StringComparer.Ordinal);

    public static int Run(Func<string> newRoot)
    {
        failures = 0;

        // ---- 元数据
        {
            var root = newRoot();
            Mod(root, "m", "m", modJsonExtra: ",\"name\":{\"SimpleCN\":\"测试\",\"English\":\"Test\"},\"author\":\"me\",\"description\":\"d\",\"homepage\":\"http://x\",\"preview\":\"p.png\"");
            var meta = ModMeta.Read(Path.Combine(root, "m"));
            Check("元数据：多语言 name、author、字符串 description、homepage、preview",
                meta.DisplayName("SimpleCN") == "测试" && meta.DisplayName("English") == "Test" && meta.Author == "me" && meta.DisplayDesc("English") == "d" && meta.Homepage == "http://x" && meta.Preview == "p.png",
                $"{meta.DisplayName("SimpleCN")}/{meta.Author}/{meta.DisplayDesc("English")}/{meta.Preview}");
            Mod(root, "s", "s", modJsonExtra: ",\"name\":\"单字符串\"");
            var s = ModMeta.Read(Path.Combine(root, "s"));
            Check("元数据：name 是字符串时任何语言都显示它；缺 preview 缺省 preview.png", s.DisplayName("English") == "单字符串" && s.Preview == "preview.png");
            Directory.CreateDirectory(Path.Combine(root, "bad"));
            File.WriteAllText(Path.Combine(root, "bad", "mod.json"), "{oops");
            var bad = ModMeta.Read(Path.Combine(root, "bad"));
            Check("元数据：坏 mod.json 不抛异常，id 取目录名并带原因", bad.Id == "bad" && bad.Error != null);
        }

        // ---- 禁用与依赖传播
        {
            var root = newRoot();
            Mod(root, "a", "a"); Mod(root, "b", "b", "\"a\""); Mod(root, "c", "c", "\"b\""); Mod(root, "z", "z");
            var none = ModScanner.Scan(root);
            Check("无禁用：全部启用，指纹非空", none.Ok && none.Mods.Count == 4 && none.All.Count == 4 && none.Fingerprint != "");
            var r = ModScanner.Scan(root, Set("a"));
            var order = string.Join(",", r.Mods.Select(m => m.Id));
            Check("禁用 a：a 不加载，依赖链 b、c 随之不加载（传播），z 照常", r.Ok && order == "z" && r.All.Count == 4, order + " " + r.Error);
            var res = ModResolver.Resolve(r.All, Set("a"));
            Check("状态：a 已禁用、b 与 c 依赖被禁用、z 已启用",
                res.Status["a"] == ModStatus.Disabled && res.Status["b"] == ModStatus.DependencyDisabled && res.Status["c"] == ModStatus.DependencyDisabled && res.Status["z"] == ModStatus.Enabled);
            Check("禁用后指纹只算加载的 mod（与只装 z 时相同）", r.Fingerprint == ModScanner.Scan(CopyOnly(root, "z")).Fingerprint);
            var onlyB = ModScanner.Scan(root, Set("b"));
            Check("只禁 b：c 依赖被禁用，a、z 加载", onlyB.Ok && string.Join(",", onlyB.Mods.Select(m => m.Id)) == "a,z");
            var all = ModScanner.Scan(root, Set("a", "b", "c", "z"));
            Check("全部禁用：无错、没有加载的 mod、列表仍有 4 项", all.Ok && all.Mods.Count == 0 && all.All.Count == 4 && all.Fingerprint == "");
        }

        // ---- 冲突与禁用的关系
        {
            var root = newRoot();
            Mod(root, "a", "a", weapons: W(1901)); Mod(root, "b", "b", weapons: W(1901)); Mod(root, "c", "c");
            var r = ModScanner.Scan(root);
            var res = ModResolver.Resolve(r.All, Set());
            Check("武器 SID 冲突：整套不启用，冲突的后者标 Conflict，原因带两个 mod", !r.Ok && r.Mods.Count == 0 && res.Status["b"] == ModStatus.Conflict && res.Message["b"].Contains("'a'") && res.Message["b"].Contains("'b'") && res.Status["a"] == ModStatus.Enabled, r.Error);
            var fixedR = ModScanner.Scan(root, Set("b"));
            Check("禁用冲突的一方后冲突解除，整套可启用", fixedR.Ok && string.Join(",", fixedR.Mods.Select(m => m.Id)) == "a,c", fixedR.Error);
        }
        {
            var root = newRoot();
            Mod(root, "a", "a", "\"nope\""); Mod(root, "b", "b", "\"a\""); Mod(root, "c", "c");
            var r = ModScanner.Scan(root);
            var res = ModResolver.Resolve(r.All, Set());
            Check("依赖缺失：a 标 DependencyMissing、依赖它的 b 也标缺失，整套不启用，c 仍显示已启用", !r.Ok && res.Status["a"] == ModStatus.DependencyMissing && res.Status["b"] == ModStatus.DependencyMissing && res.Status["c"] == ModStatus.Enabled && r.Error.Contains("'nope'"));
            var off = ModScanner.Scan(root, Set("a"));
            Check("缺依赖的 mod 被禁用后整套恢复（b 依赖被禁用）", off.Ok && string.Join(",", off.Mods.Select(m => m.Id)) == "c", off.Error);
        }
        {
            var root = newRoot();
            Mod(root, "a", "a", "\"b\""); Mod(root, "b", "b", "\"a\""); Mod(root, "c", "c");
            var r = ModScanner.Scan(root);
            var res = ModResolver.Resolve(r.All, Set());
            Check("依赖成环：环上的 mod 标 Conflict", !r.Ok && res.Status["a"] == ModStatus.Conflict && res.Status["b"] == ModStatus.Conflict && res.Status["c"] == ModStatus.Enabled);
        }
        {
            var root = newRoot();
            Mod(root, "ok", "ok");
            Directory.CreateDirectory(Path.Combine(root, "bad"));
            File.WriteAllText(Path.Combine(root, "bad", "mod.json"), "{oops");
            var r = ModScanner.Scan(root);
            Check("坏 mod.json：整套不启用（与原规则一致），但列入 Broken 供界面显示", !r.Ok && r.Mods.Count == 0 && r.Broken.Count == 1 && r.Broken[0].Folder == "bad" && r.All.Count == 1);
        }

        // ---- 配置
        {
            var set = ModsEnabledConfig.Parse("{\"disabled\":[\"b\",\"a\",\"a\"]}", out var w);
            Check("配置：解析 disabled 列表（去重）", w == null && set.Count == 2 && set.Contains("a") && set.Contains("b"));
            Check("配置：空内容 = 全部启用", ModsEnabledConfig.Parse("", out w).Count == 0 && w == null);
            ModsEnabledConfig.Parse("{oops", out w);
            Check("配置：坏文件给出警告并按全部启用处理", w != null);
            var text = ModsEnabledConfig.Serialize(new[] { "b", "a" });
            Check("配置：序列化排序且可回读", ModsEnabledConfig.Parse(text, out _).SetEquals(new[] { "a", "b" }) && text.IndexOf("\"a\"") < text.IndexOf("\"b\""));
            var dir = newRoot();
            Check("配置：保存与读回", ModsEnabledConfig.Save(dir, new[] { "q" }) == null && ModsEnabledConfig.Load(dir, out _).SetEquals(new[] { "q" }) && !File.Exists(Path.Combine(dir, "mods_enabled.json.tmp")));
            Check("配置：缺文件 = 空", ModsEnabledConfig.Load(newRoot(), out _).Count == 0);
        }

        // ---- 开关语义
        {
            var root = newRoot();
            Mod(root, "a", "a"); Mod(root, "b", "b", "\"a\""); Mod(root, "c", "c", "\"b\"");
            var all = ModScanner.Scan(root).All;
            var off = ModsEnabledConfig.SetEnabled(Set(), "b", false, all);
            Check("开关：禁用只禁自己", off.SetEquals(new[] { "b" }));
            var allOff = ModsEnabledConfig.SetAll(false, all);
            var on = ModsEnabledConfig.SetEnabled(allOff, "c", true, all);
            Check("开关：启用连带启用它依赖的全部 mod", on.Count == 0, string.Join(",", on));
            Check("开关：全部启用 / 全部禁用", ModsEnabledConfig.SetAll(true, all).Count == 0 && ModsEnabledConfig.SetAll(false, all).Count == 3);
        }

        // ---- 待生效变更
        {
            var root = newRoot();
            Mod(root, "a", "a"); Mod(root, "b", "b", "\"a\""); Mod(root, "z", "z");
            var all = ModScanner.Scan(root).All;
            var p = WorkshopPending.Compute(all, Set(), Set("a"));
            Check("待生效：禁用 a 使 a、b 将不再加载（含传播）", p.Count == 2 && p.All(x => !x.WillLoad) && p.Any(x => x.Id == "a") && p.Any(x => x.Id == "b"));
            Check("待生效：改回原样后清空", WorkshopPending.Compute(all, Set("a"), Set("a")).Count == 0 && WorkshopPending.Compute(all, Set("a"), Set()).All(x => x.WillLoad));
        }

        // ---- 内容清单
        {
            var client = "{\"weapons\":[{\"sid\":1901,\"name\":{\"SimpleCN\":\"试作\",\"English\":\"Proto\"}}],\"heroes\":[{\"sid\":540,\"name\":{\"English\":\"Pug\"}}],\"acts\":[{\"id\":\"trial\",\"name\":{\"SimpleCN\":\"试炼之幕\"}}],\"awakens\":[{\"sid\":9101,\"name\":{\"SimpleCN\":\"觉醒一\"}}],\"weird\":[{\"sid\":5}],\"attacks\":[]}";
            var g = ContentSummary.FromClientJson(client, "SimpleCN");
            var kinds = string.Join(",", g.Select(x => x.Kind));
            Check("内容清单：类别、顺序与不认识的键（空数组不出）", kinds == "武器,英雄,觉醒,幕,weird", kinds);
            Check("内容清单：编号 + 当前语言的名称，缺语言时回退", g[0].Items[0] == "1901  试作" && g[1].Items[0] == "540  Pug" && g[3].Items[0] == "trial  试炼之幕" && g[4].Items[0] == "5");
            Check("内容清单：坏 JSON 返回空", ContentSummary.FromClientJson("{oops", "SimpleCN").Count == 0);
            var root = newRoot();
            Mod(root, "m", "m", client: client);
            Directory.CreateDirectory(Path.Combine(root, "m", "assets", "grunt"));
            File.WriteAllText(Path.Combine(root, "m", "assets", "grunt", "a.png"), "x");
            File.WriteAllText(Path.Combine(root, "m", "assets", "grunt", "b.png"), "x");
            File.WriteAllText(Path.Combine(root, "m", "assets", "icon.png"), "x");
            var all = ContentSummary.Of(Path.Combine(root, "m"), new List<string> { "guns" }, "English");
            var last = all.Last();
            Check("内容清单：逻辑层模块与资源按顶层目录分组", all.Any(x => x.Kind == "逻辑层模块" && x.Items[0] == "guns") && last.Kind == "资源" && last.Items.Contains("grunt  (2 个文件)") && last.Items.Contains("icon.png  (1 个文件)"));
        }

        // ---- 逻辑层回报
        {
            Check("回报：ok", RuntimeReport.Parse("{\"ok\":true}", out var err) && err == null);
            Check("回报：失败带 error", !RuntimeReport.Parse("{\"ok\":false,\"error\":\"boom\"}", out err) && err == "boom");
            var tb = "Traceback (most recent call last):\n  File \"a.py\", line 1\n  File \"gfmod/loader.py\", line 2, in mod demo_mod\n\nValueError: bad value\n";
            Check("回报：截取末尾几行并跳过空行", RuntimeReport.Tail(tb, 2) == "  File \"gfmod/loader.py\", line 2, in mod demo_mod\nValueError: bad value");
            var root = newRoot();
            Mod(root, "demo", "demo_mod"); Mod(root, "other", "other");
            var mods = ModScanner.Scan(root).Mods;
            var hit = RuntimeReport.Attribute(tb, mods);
            Check("回报：按 id 整词归因到被提到的 mod（other 不会被 demo_mod 误中）", hit.Count == 1 && hit[0].Id == "demo_mod");
            Check("回报：没提到任何 mod 时不归因", RuntimeReport.Attribute("ImportError: no module", mods).Count == 0);
        }

        // ---- 快照
        {
            var root = newRoot();
            Mod(root, "a", "a"); Mod(root, "b", "b", "\"a\""); Mod(root, "z", "z");
            var scan = ModScanner.Scan(root, Set("z"));
            var snap = WorkshopBuilder.Build(scan, Set("z"), Set("z"), null, "SimpleCN");
            Check("快照：共 3 个，启用 2 个，加载序号 1、2，z 已禁用无序号", snap.SummaryLine() == "共 3 个，启用 2 个" && snap.Entries[0].Id == "a" && snap.Entries[0].Index == 1 && snap.Entries[1].Index == 2 && snap.Entries[2].Id == "z" && snap.Entries[2].Index == 0 && snap.GlobalOk);
            var now = Set("a", "z");
            var snap2 = WorkshopBuilder.Build(scan, now, Set("z"), null, "SimpleCN");
            var e = snap2.Entries.Single(x => x.Id == "b");
            Check("快照：当场禁用 a 后 b 显示依赖被禁用，且标出待生效", e.Status == ModStatus.DependencyDisabled && e.PendingChange && !e.PendingWillLoad && snap2.Entries.Single(x => x.Id == "a").PendingChange && snap2.Pending.Count == 2);
            var snap3 = WorkshopBuilder.Build(scan, Set("z"), Set("z"), "Traceback\nValueError in a\n", "SimpleCN");
            Check("快照：逻辑层失败归因到 a，状态条给出原因", snap3.Entries.Single(x => x.Id == "a").Status == ModStatus.LoadError && !snap3.GlobalOk && snap3.GlobalMessage.Contains("ValueError"));
            Mod(root, "bad", "bad"); File.WriteAllText(Path.Combine(root, "bad", "mod.json"), "{oops");
            var snap4 = WorkshopBuilder.Build(ModScanner.Scan(root), Set(), Set(), null, "SimpleCN");
            Check("快照：坏 mod 作为加载出错的一项出现，整体不生效", snap4.Entries.Any(x => x.Id == "bad" && x.Status == ModStatus.LoadError) && !snap4.GlobalOk);
        }

        return failures;
    }

    // 只拷贝一个 mod 到新目录，用来比较指纹
    static string CopyOnly(string root, string folder)
    {
        var dst = Path.Combine(Path.GetTempPath(), "gfmod-tests-copy-" + Guid.NewGuid().ToString("N"));
        foreach (var f in Directory.GetFiles(Path.Combine(root, folder), "*", SearchOption.AllDirectories))
        {
            var target = Path.Combine(dst, folder, Path.GetRelativePath(Path.Combine(root, folder), f));
            Directory.CreateDirectory(Path.GetDirectoryName(target));
            File.Copy(f, target);
        }

        return dst;
    }
}
