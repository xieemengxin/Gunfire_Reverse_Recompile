// 文本的语言回退（LangFallback.cs）：链、6 处选文本的地方同一结果、mod.json 的 language_fallback、规格（Spec.Lang）与 SDK 同一组期望。
// 期望值与 sdk/tests/test_platform_spec.py 的 LANG_CASES 相同（两层同一条链）。
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json.Nodes;
using GFMod.Loader;

static class LangTests
{
    static int failures;

    static void Check(string name, bool ok, string detail = "")
    {
        Console.WriteLine($"{(ok ? "ok  " : "FAIL")} 语言回退：{name} {(ok ? "" : detail)}");
        if (!ok) failures++;
    }

    static string J(IEnumerable<string> keys) => string.Join(",", keys.Select(k => k == "" ? "''" : k));

    public static int Run(Func<string> newRoot)
    {
        Check("链：繁中先回退到简中", J(LangFallback.Chain("TraditionCN")) == "TraditionCN,SimpleCN,default,'',English", J(LangFallback.Chain("TraditionCN")));
        Check("链：其它语言 -> 不分语言 -> English -> SimpleCN", J(LangFallback.Chain("Japanese")) == "Japanese,default,'',English,SimpleCN", J(LangFallback.Chain("Japanese")));
        Check("链：读不到当前语言", J(LangFallback.Chain(null)) == "default,'',English,SimpleCN" && J(LangFallback.Chain("")) == "default,'',English,SimpleCN");
        Check("链：mod 的 language_fallback 换掉通用回退", J(LangFallback.Chain("English", new[] { "Japanese" })) == "English,default,'',Japanese");

        var both = new Dictionary<string, string> { ["SimpleCN"] = "简", ["English"] = "En" };
        Check("繁中玩家看简中（以前武器名显示英文、技能名显示简中）", LangFallback.Pick(both, "TraditionCN") == "简");
        Check("德语玩家看英文", LangFallback.Pick(both, "German") == "En");
        Check("空串当作没有", LangFallback.Pick(new Dictionary<string, string> { ["English"] = "", ["Korean"] = "k" }, "English") == "k");
        Check("都是空串时取空串，没有文本取 null", LangFallback.Pick(new Dictionary<string, string> { ["English"] = "" }, "SimpleCN") == "" &&
                                                LangFallback.Pick(new Dictionary<string, string>(), "SimpleCN") == null);

        // 6 处选文本的地方结果相同（以前顺序各不相同：繁中玩家武器名英文、技能名简中）
        const string lang = "TraditionCN";
        var desc = new Dictionary<string, List<string>> { ["SimpleCN"] = new() { "简1" }, ["English"] = new() { "En1" } };
        var ui = JsonNode.Parse("{\"SimpleCN\":\"简\",\"English\":\"En\"}");
        var picks = new[]
        {
            LangFallback.Pick(both, lang), StateRow.Pick(both, lang, "?"), ActLayers.PickName(both, lang, "?"), UiJson.Text(ui, lang),
            LangFallback.Pick(desc, lang, l => l.Count > 0)[0].Substring(0, 1),
        };
        Check("技能 / 状态 / 幕名 / 界面 / 觉醒说明同一结果", picks.All(p => p == "简"), string.Join(" ", picks));

        // mod.json 的 language_fallback：本 mod 的文本按它回退，别的 mod 不受影响
        var root = newRoot();
        void Mod(string id, string extra)
        {
            var d = Path.Combine(root, id);
            Directory.CreateDirectory(Path.Combine(d, "logic"));
            File.WriteAllText(Path.Combine(d, "mod.json"), $"{{\"id\":\"{id}\",\"version\":\"1.0\",\"requires\":[],\"modules\":[\"x\"]{extra}}}");
            File.WriteAllText(Path.Combine(d, "client.json"),
                "{\"states\":[{\"sid\":" + (id == "a" ? 51001 : 51002) + ",\"name\":{\"SimpleCN\":\"简\",\"English\":\"En\",\"Japanese\":\"日\"},\"kind\":\"buff\",\"max_stacks\":1}]}");
            File.WriteAllText(Path.Combine(d, "logic", "x.pyc"), "x");
        }

        Mod("a", ",\"language_fallback\":[\"Japanese\",\"Klingon\"]");
        Mod("b", "");
        var scan = ModScanner.Scan(root);
        var a = scan.Mods.FirstOrDefault(m => m.Id == "a");
        var b = scan.Mods.FirstOrDefault(m => m.Id == "b");
        Check("language_fallback：读入时只留认识的语言", a != null && J(a.LanguageFallback) == "Japanese" && b != null && b.LanguageFallback == null, scan.Error);
        Check("language_fallback：韩语玩家看本 mod 写的回退（日文），别的 mod 仍按缺省（英文）",
              a != null && b != null && StateRow.Pick(a.States[0].Name, "Korean", "?") == "日" && StateRow.Pick(b.States[0].Name, "Korean", "?") == "En");
        var tree = JsonNode.Parse("{\"t\":{\"English\":\"En\",\"Japanese\":\"日\"}}");
        LangFallback.Tag(tree, new[] { "Japanese" });
        Check("language_fallback：mod 界面里的文字按树的根查", UiJson.Text(tree["t"], "Korean") == "日");

        // 规格：语言代号是游戏文本表的后缀，与 SDK 同一组
        Check("规格：语言代号含简中 / 繁中 / 英文，近亲语言只有繁中 -> 简中",
              Spec.Lang.Codes.Contains("SimpleCN") && Spec.Lang.Codes.Contains("TraditionCN") && Spec.Lang.Codes.Contains("English") &&
              Spec.Lang.Regional.Count == 1 && Spec.Lang.Regional["TraditionCN"] == "SimpleCN");
        return failures;
    }
}
