// @state 的客户端纯数据部分：client.json 的 states 项、跨 mod 校验、statedata 行要填的值（StateModel.cs）。
using System;
using System.Collections.Generic;
using System.IO;
using GFMod.Loader;

static class StateTests
{
    static int failures;

    static void Check(string name, bool ok, string detail = "")
    {
        Console.WriteLine($"{(ok ? "ok  " : "FAIL")} 状态：{name} {(ok ? "" : detail)}");
        if (!ok) failures++;
    }

    static void Mod(string root, string folder, string id, string states)
    {
        var d = Path.Combine(root, folder);
        Directory.CreateDirectory(Path.Combine(d, "logic"));
        File.WriteAllText(Path.Combine(d, "mod.json"), $"{{\"id\":\"{id}\",\"version\":\"1.0\",\"requires\":[],\"modules\":[\"x\"]}}");
        File.WriteAllText(Path.Combine(d, "client.json"), $"{{\"states\":[{states}]}}");
        File.WriteAllText(Path.Combine(d, "logic", "x.pyc"), "x");
    }

    static string S(int sid, string kind = "debuff", int stacks = 5, string icon = "\"icons/burn.png\"", string extra = "") =>
        $"{{\"sid\":{sid},\"name\":{{\"SimpleCN\":\"灼烧\",\"English\":\"Burn\"}},\"desc\":{{\"SimpleCN\":\"每秒受到火焰伤害\"}},\"icon\":{icon}," +
        $"\"kind\":\"{kind}\",\"show\":true,\"max_stacks\":{stacks},\"effect\":null{extra}}}";

    public static int Run(Func<string> newRoot)
    {
        var root = newRoot();
        Mod(root, "a", "a", S(51001) + "," + S(51002, kind: "buff", stacks: 1, icon: "null", extra: ",\"effect\":\"Res/Effects/x\",\"weight\":13,\"show\":false"));
        var r = ModScanner.Scan(root);
        var st = r.Ok ? r.Mods[0].States : null;
        Check("解析 sid / 名字 / 说明 / 图标 / kind / 层数 / 特效 / 排序", st != null && st.Count == 2 && st[0].Sid == 51001 && st[0].Name["English"] == "Burn" &&
              st[0].Desc["SimpleCN"] == "每秒受到火焰伤害" && st[0].Icon == "icons/burn.png" && st[0].Kind == "debuff" && st[0].MaxStacks == 5 && st[0].Effect == null &&
              st[1].Icon == null && st[1].Effect == "Res/Effects/x" && st[1].Weight == 13 && !st[1].Show && st[0].Show, r.Error);
        Check("statedata 行的值：JudgeType 按 kind、有图标时是带标记的路径（ModIcons 键 9400000 + 号，字段 0）、没图标是空串",
              st != null && st[0].JudgeType == "STATE_CLS_ABNORMAL" && st[1].JudgeType == "STATE_CLS_HELP" &&
              st[0].IconPath == "Res/Atlas/State/State/gfmodicn_9451001_0" && st[1].IconPath == "" && StateRow.IconKey(51001) == 9451001 &&
              new StateRow { Kind = "special" }.JudgeType == "STATE_CLS_SPECIAL");
        Check("取文本：按 LangFallback 的链（当前语言 > 繁中回退简中 > default > English > SimpleCN > 任一）> 退路",
              StateRow.Pick(new Dictionary<string, string> { ["English"] = "e", ["SimpleCN"] = "c" }, "English", "f") == "e" &&
              StateRow.Pick(new Dictionary<string, string> { ["English"] = "e", ["SimpleCN"] = "c" }, "Japanese", "f") == "e" &&
              StateRow.Pick(new Dictionary<string, string> { ["English"] = "e", ["SimpleCN"] = "c" }, "TraditionCN", "f") == "c" &&
              StateRow.Pick(new Dictionary<string, string> { ["default"] = "d" }, "English", "f") == "d" &&
              StateRow.Pick(new Dictionary<string, string>(), "English", "f") == "f" && StateRow.Pick(null, null, "f") == "f");

        foreach (var (json, want) in new (string, string)[]
                 {
                     (S(45000), "不在 50000-65535"),
                     (S(65536), "不在 50000-65535"),
                     (S(51001, kind: "curse"), "kind"),
                     (S(51001, stacks: 0), "max_stacks"),
                     (S(51001) + "," + S(51001), "冲突"),
                 })
        {
            root = newRoot();
            Mod(root, "a", "a", json);
            var bad = ModScanner.Scan(root);
            Check($"非法声明（{want}）-> 整套不启用", !bad.Ok && bad.Error.Contains(want), bad.Error);
        }

        root = newRoot();
        Mod(root, "a", "a", S(51001));
        Mod(root, "b", "b", S(51001));
        var dup = ModScanner.Scan(root);
        Check("跨 mod 状态号冲突", !dup.Ok && dup.Error.Contains("状态号 51001 冲突") && dup.Error.Contains("'a'") && dup.Error.Contains("'b'"), dup.Error);
        root = newRoot();
        Mod(root, "a", "a", "");
        var none = ModScanner.Scan(root);
        Check("没有状态的 mod：空表、照常启用", none.Ok && none.Mods[0].States.Count == 0, none.Error);
        return failures;
    }
}
