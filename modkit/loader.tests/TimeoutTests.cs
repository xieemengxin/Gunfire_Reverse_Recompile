// 技能的收尾秒数（SkillTimeout.cs）：client.json 的 max_time / timeout -> 客户端超时，与逻辑层 _skillspec.skill_timeout 同一规则、同一组常量。
// 审计 P0-4：客户端写死 20 秒、逻辑层 30 秒；按住超过 20 秒的光束被客户端单方面切断。
using System;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;
using GFMod.Loader;

static class TimeoutTests
{
    static int failures;

    static void Check(string name, bool ok, string detail = "")
    {
        Console.WriteLine($"{(ok ? "ok  " : "FAIL")} 技能超时：{name} {(ok ? "" : detail)}");
        if (!ok) failures++;
    }

    static SkillRow Parse(Func<string, string> root, string skill)
    {
        var dir = root("timeout");
        Directory.CreateDirectory(Path.Combine(dir, "m", "logic"));
        File.WriteAllText(Path.Combine(dir, "m", "mod.json"), "{\"id\":\"m\",\"version\":\"1.0\",\"modules\":[]}");
        File.WriteAllText(Path.Combine(dir, "m", "client.json"), "{\"skills\":[" + skill + "]}");
        var r = ModScanner.Scan(dir);
        return r.Ok && r.Mods.Count == 1 && r.Mods[0].Skills.Count == 1 ? r.Mods[0].Skills[0] : null;
    }

    const string Node = "\"nodes\":[{\"index\":0,\"name\":\"T\",\"kind\":\"Timer\",\"params\":{\"time\":1.0}}]";

    public static int Run(Func<string> newRoot)
    {
        failures = 0;
        string Root(string _) => newRoot();

        var legacy = Parse(Root, "{\"sid\":9081," + Node + "}");
        Check("旧的 client.json（没有 max_time）：20 秒（以前写死的值）", legacy != null && !legacy.HasMaxTime && SkillTimeout.Seconds(legacy) == 20.0);
        var shortSkill = Parse(Root, "{\"sid\":9081,\"max_time\":0.85," + Node + "}");
        Check("短技能：max(0.85 + 2, 20) = 20", shortSkill != null && shortSkill.HasMaxTime && SkillTimeout.Seconds(shortSkill) == 20.0);
        var longSkill = Parse(Root, "{\"sid\":9081,\"max_time\":90.55," + Node + "}");
        Check("长技能（Timer 30 秒 × 3）：90.55 + 2", longSkill != null && Math.Abs(SkillTimeout.Seconds(longSkill).Value - 92.55) < 1e-9);
        var held = Parse(Root, "{\"sid\":9861,\"max_time\":null," + Node + "}");
        Check("按住决定时长（continuous）：不超时，跟着技能对象", held != null && held.HasMaxTime && held.MaxTime == null && SkillTimeout.Seconds(held) == null);
        var explicitT = Parse(Root, "{\"sid\":9081,\"max_time\":150.55,\"timeout\":100," + Node + "}");
        Check("写了 timeout=：就是它", explicitT != null && SkillTimeout.Seconds(explicitT) == 100.0);
        Check("超时判定：超过才算（20 秒整还不算）", !SkillTimeout.Expired(20.0, 1.0, 21.0) && SkillTimeout.Expired(20.0, 1.0, 21.01) && !SkillTimeout.Expired(null, 0, 1e6));
        Check("持续光束按住 25 秒不被切（旧的 20 秒会切）", !SkillTimeout.Expired(SkillTimeout.Seconds(held), 0, 25));
        Check("Timer 30 秒的技能 25 秒时还在（旧的 20 秒会切）", !SkillTimeout.Expired(SkillTimeout.Seconds(Parse(Root, "{\"sid\":9081,\"max_time\":30.0," + Node + "}")), 0, 25));

        // 常量两边同值（_skillspec.SKILL_TIMEOUT_FLOOR / SLACK / SKILL_MAX_SECONDS）
        var modkit = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "../../../.."));
        var spec = File.ReadAllText(Path.Combine(modkit, "runtime", "gfmod", "_skillspec.py"));
        double Num(string name) => double.Parse(Regex.Match(spec, "\n" + name + @" = ([0-9.]+)").Groups[1].Value, System.Globalization.CultureInfo.InvariantCulture);
        Check("常量两边同值", Num("SKILL_TIMEOUT_FLOOR") == SkillTimeout.Floor && Num("SKILL_TIMEOUT_SLACK") == SkillTimeout.Slack && Num("SKILL_MAX_SECONDS") == SkillTimeout.MaxSeconds,
              $"py={Num("SKILL_TIMEOUT_FLOOR")}/{Num("SKILL_TIMEOUT_SLACK")}/{Num("SKILL_MAX_SECONDS")}");
        return failures;
    }
}
