// mod.json 的 load_after / load_before / conflicts（ModResolver），与补丁重叠检测的纯逻辑（PatchOverlap：归属、分级、报告文字）。
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using GFMod.Loader;

static class OrderOverlapTests
{
    public static int Run(Func<string> newRoot)
    {
        var failures = 0;
        void Check(string name, bool ok, string detail = "")
        {
            Console.WriteLine($"{(ok ? "ok  " : "FAIL")} 顺序 / 冲突 / 补丁重叠：{name} {(ok ? "" : detail)}");
            if (!ok) failures++;
        }

        void Mod(string root, string id, string extra = "")
        {
            var d = Path.Combine(root, id);
            Directory.CreateDirectory(d);
            File.WriteAllText(Path.Combine(d, "mod.json"), $"{{\"id\":\"{id}\",\"version\":\"1.0\"{extra}}}");
        }

        string Order(ScanResult r) => string.Join(",", r.Mods.Select(m => m.Id));

        {
            var root = newRoot();
            Mod(root, "a"); Mod(root, "b", ",\"load_after\":[\"c\"]"); Mod(root, "c");
            var r = ModScanner.Scan(root);
            Check("load_after 生效（b 排到 c 之后）", r.Ok && Order(r) == "a,c,b", Order(r) + r.Error);
        }
        {
            var root = newRoot();
            Mod(root, "a"); Mod(root, "z", ",\"load_before\":[\"a\"]");
            var r = ModScanner.Scan(root);
            Check("load_before 生效（z 排到 a 之前）", r.Ok && Order(r) == "z,a", Order(r));
        }
        {
            var root = newRoot();
            Mod(root, "a", ",\"load_after\":[\"nope\"],\"load_before\":[\"gone\"],\"conflicts\":[\"missing\"]"); Mod(root, "b");
            var r = ModScanner.Scan(root);
            Check("目标未安装：load_after / load_before / conflicts 都忽略", r.Ok && Order(r) == "a,b", Order(r) + r.Error);
            var r2 = ModScanner.Scan(root, new HashSet<string> { "b" });
            Check("load_after 的目标被禁用：忽略，不当依赖", r2.Ok && Order(r2) == "a");
        }
        {
            var root = newRoot();
            Mod(root, "base"); Mod(root, "addon", ",\"requires\":[\"base\"],\"load_before\":[\"base\"]");
            var r = ModScanner.Scan(root);
            Check("顺序声明与依赖相反 -> 加载顺序成环，整套不启用", !r.Ok && r.Error.Contains("加载顺序成环") && r.Error.Contains("addon") && r.Error.Contains("base"), r.Error);
            var root2 = newRoot();
            Mod(root2, "a", ",\"load_after\":[\"b\"]"); Mod(root2, "b", ",\"load_after\":[\"a\"]");
            var r2 = ModScanner.Scan(root2);
            Check("load_after 互相指向 -> 成环报错", !r2.Ok && r2.Error.Contains("加载顺序成环"), r2.Error);
            var res = ModResolver.Resolve(r2.All, new HashSet<string>());
            Check("成环的 mod 标冲突", res.Status["a"] == ModStatus.Conflict && res.Status["b"] == ModStatus.Conflict);
        }
        {
            var root = newRoot();
            Mod(root, "a"); Mod(root, "b", ",\"conflicts\":[\"a\"]"); Mod(root, "c");
            var r = ModScanner.Scan(root);
            Check("conflicts：两个都启用 -> 整套不启用、说明谁声明的", !r.Ok && r.Error.Contains("'b' 声明与 'a' 冲突"), r.Error);
            var res = ModResolver.Resolve(r.All, new HashSet<string>());
            Check("conflicts：两个都标冲突，第三个不受影响", res.Status["a"] == ModStatus.Conflict && res.Status["b"] == ModStatus.Conflict && res.Status["c"] == ModStatus.Enabled &&
                  res.Message["a"].Contains("'b' 声明"));
            var r2 = ModScanner.Scan(root, new HashSet<string> { "a" });
            Check("conflicts：禁用其中一个就能启用", r2.Ok && Order(r2) == "b,c", r2.Error);
            var snap = WorkshopBuilder.Build(r, new HashSet<string>(), new HashSet<string>(), null, "");
            Check("创意工坊列表把两个都标冲突", snap.Entries.Where(e => e.Id is "a" or "b").All(e => e.Status == ModStatus.Conflict && e.Message.Contains("conflicts")));
        }
        {
            // 市场：conflicts 双向生效
            var v = MarketJson.Version(JsonDocument.Parse("{\"version\":\"1.0\",\"conflicts\":[\"old\"]}").RootElement);
            var inst = new List<InstalledMod> { new() { Id = "old", Version = "1.0" }, new() { Id = "x", Version = "1.0", ConflictsWith = new List<string> { "neo" } } };
            var c1 = MarketLogic.FindConflicts("neo", v, inst);
            Check("市场：待装版本声明的 / 已装 mod 声明的 conflicts 都算冲突", c1.Count == 2 && c1.All(c => c.Kind == "conflicts") && c1.Any(c => c.ToString().Contains("neo 声明与已安装的 old 冲突")) &&
                  c1.Any(c => c.ToString().Contains("已安装的 x 声明与 neo 冲突")), string.Join(" | ", c1));
            inst[0].Enabled = false;
            inst[1].Enabled = false;
            Check("市场：被禁用的已装 mod 不算", MarketLogic.FindConflicts("neo", v, inst).Count == 0);
        }

        // ---- 补丁重叠 ----
        var mods = new List<string> { "alpha", "beta" };
        Check("归属：插件 owner -> mod id；平台；外部", PatchOverlap.SourceOf("gfmod.plugin.alpha.main", mods) == "alpha" && PatchOverlap.SourceOf("gfmod.plugin.beta.x.y", mods) == "beta" &&
              PatchOverlap.SourceOf("gfmod.loader", mods) == "platform" && PatchOverlap.SourceOf("com.someone.mod", mods) == "external:com.someone.mod" &&
              PatchOverlap.SourceOf("gfmod.plugin.gamma.main", mods) == "external:gfmod.plugin.gamma.main");
        PatchFact P(string owner, PatchKind k, bool skip = false, bool result = false) => new() { Owner = owner, Kind = k, CanSkipOriginal = skip, WritesResult = result };
        var facts = new List<PatchedMethodFacts>
        {
            new() { Method = "Hero::Jump()", Patches = { P("gfmod.plugin.alpha.main", PatchKind.Postfix), P("gfmod.plugin.beta.main", PatchKind.Prefix) } },
            new() { Method = "Hero::Fire(Int32)", Patches = { P("gfmod.plugin.alpha.main", PatchKind.Transpiler), P("gfmod.loader", PatchKind.Transpiler) } },
            new() { Method = "Hero::CanUse()", Patches = { P("gfmod.plugin.alpha.main", PatchKind.Prefix, skip: true), P("gfmod.plugin.beta.main", PatchKind.Prefix, skip: true) } },
            new() { Method = "Hero::Damage()", Patches = { P("gfmod.plugin.alpha.main", PatchKind.Postfix, result: true), P("com.other", PatchKind.Postfix, result: true) } },
            new() { Method = "Hero::Only()", Patches = { P("gfmod.plugin.alpha.main", PatchKind.Prefix), P("gfmod.plugin.alpha.second", PatchKind.Postfix) } },
            new() { Method = "Hero::OneSkip()", Patches = { P("gfmod.plugin.alpha.main", PatchKind.Prefix, skip: true), P("gfmod.plugin.beta.main", PatchKind.Prefix) } },
        };
        var found = PatchOverlap.Find(facts, mods);
        OverlapLevel? L(string m) => found.FirstOrDefault(o => o.Method == m)?.Level;
        Check("分级：各自叠加 -> 一般；两个 Transpiler / 两个可跳过的 Prefix / 两个改返回值的 Postfix -> 高",
              L("Hero::Jump()") == OverlapLevel.Normal && L("Hero::Fire(Int32)") == OverlapLevel.High && L("Hero::CanUse()") == OverlapLevel.High &&
              L("Hero::Damage()") == OverlapLevel.High && L("Hero::OneSkip()") == OverlapLevel.Normal, string.Join(" | ", found.Select(PatchOverlap.LogLine)));
        Check("同一个 mod 的两个插件不算重叠", L("Hero::Only()") == null);
        Check("高风险排在前面", found.First().Level == OverlapLevel.High);
        var fire = found.First(o => o.Method == "Hero::Fire(Int32)");
        Check("日志行", PatchOverlap.LogLine(fire).StartsWith("GFDIAG csharp patch-overlap level=high method=Hero::Fire(Int32) owners=[alpha,platform] kinds=[alpha:transpiler,platform:transpiler]"),
              PatchOverlap.LogLine(fire));
        var lines = PatchOverlap.LinesFor("alpha", found, true);
        Check("详情文字：与谁修改了同一函数、风险", lines.Count == 5 && lines.Any(l => l.Contains("与 平台 修改了同一函数：Hero::Fire(Int32)（风险：高")) &&
              lines.Any(l => l.Contains("与 beta 修改了同一函数：Hero::Jump()（风险：一般")) && lines.Any(l => l.Contains("外部插件 com.other")), string.Join(" | ", lines));
        Check("列表的高风险标记", PatchOverlap.HasHigh("alpha", found) && PatchOverlap.HasHigh("beta", found) && !PatchOverlap.HasHigh("gamma", found));
        return failures;
    }
}
