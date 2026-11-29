// 武器技能（@skill(kind=...)）与 template 武器在客户端的纯数据部分：client.json 的解析、W 绑定取值、链键 / casting / 分叉、反弹判定、颜色与资源包写法（SkillModel.cs）。
using System;
using System.IO;
using GFMod.Loader;

static class FireTests
{
    static int failures;

    static void Check(string name, bool ok, string detail = "")
    {
        Console.WriteLine($"{(ok ? "ok  " : "FAIL")} 武器技能：{name} {(ok ? "" : detail)}");
        if (!ok) failures++;
    }

    const string Client = @"{
  ""skills"": [{""sid"": 9861, ""key"": null, ""name"": {""SimpleCN"": ""回弹弹""}, ""desc"": {}, ""icon"": null, ""cooldown"": 0.01, ""hold"": false, ""charge_time"": 1.0,
    ""charges"": 1, ""interval"": 0.0, ""blocking"": -1.0, ""cancel_by"": [], ""hold_move_scale"": 1.0, ""forbid_rule"": 0, ""show"": {},
    ""kind"": ""shoot"", ""per_trajectory"": true, ""bullet_use"": 2, ""pf_type"": ""PF_TYPE_SHOOT"",
    ""nodes"": [{""index"": 0, ""name"": ""Shell"", ""kind"": ""Projectile"", ""charge"": {}, ""show"": {},
                 ""params"": {""speed"": {""w"": ""BulletSpeed"", ""scale"": 0.5, ""add"": 0.0, ""default"": 30.0, ""min"": 1.0, ""max"": 200.0, ""int"": false},
                              ""bounces"": 2, ""hit_over"": true, ""visual"": ""gfmod:orb"", ""color"": ""#ff9a3c""}},
               {""index"": 1, ""name"": ""Blast"", ""kind"": ""DirectPos"", ""charge"": {}, ""show"": {},
                 ""params"": {""radius"": {""w"": ""Radius"", ""scale"": 1.0, ""add"": 0.0, ""default"": 3.0, ""min"": 0.1, ""max"": 20.0, ""int"": false},
                              ""explosion"": true, ""center"": ""prev_end""}}]}],
  ""weapons"": [{""sid"": 1951, ""base"": 1205, ""name"": {""SimpleCN"": ""回弹炮""}, ""desc"": {}, ""skills"": {}, ""effects"": null, ""model"": null,
    ""template"": 1205, ""fire"": {""0"": {""skill"": 9861, ""trigger"": ""TRIGGER_SINGLE"", ""burst"": 3, ""burst_interval"": 0.08, ""name"": ""单发"", ""cont_cd"": 8}},
    ""ammo"": {""type"": 4504, ""clip"": 6, ""fill_time"": 220, ""reload_skill"": 1003, ""dual_reload_skill"": 1004},
    ""fly"": {""bullet_speed"": 60, ""att_dis"": 100}}]
}";

    public static int Run(Func<string> newRoot)
    {
        var root = newRoot();
        var d = Path.Combine(root, "ricochet");
        Directory.CreateDirectory(Path.Combine(d, "logic"));
        File.WriteAllText(Path.Combine(d, "mod.json"), "{\"id\":\"ricochet\",\"version\":\"1.0\",\"requires\":[],\"modules\":[\"x\"]}");
        File.WriteAllText(Path.Combine(d, "client.json"), Client);
        File.WriteAllText(Path.Combine(d, "logic", "x.pyc"), "x");
        var r = ModScanner.Scan(root);
        var sk = r.Ok ? r.Mods[0].Skills[0] : null;
        Check("解析 kind / per_trajectory / bullet_use / pf_type", sk != null && sk.Kind == "shoot" && sk.IsWeapon && sk.PerTrajectory && sk.BulletUse == 2 && sk.PfType == "PF_TYPE_SHOOT", r.Error);
        var shell = sk?.Nodes[0];
        Check("W 绑定解析成 WBinding（不进 Num）", shell != null && shell.W.TryGetValue("speed", out var w) && w.Attr == "BulletSpeed" && w.Scale == 0.5 && w.Max == 200 && !w.IsInt &&
              !shell.Num.ContainsKey("speed") && shell.Num["bounces"] == 2 && shell.Str["visual"] == "gfmod:orb");
        if (shell != null)
        {
            Check("W 取值 = 属性 × scale + add，夹到范围；取不到用 default", SkillMath.Value(shell, "speed", 0, 0, a => a == "BulletSpeed" ? 150 : null) == 75 &&
                  SkillMath.Value(shell, "speed", 0, 0, a => 1000) == 200 && SkillMath.Value(shell, "speed", 0, 0, a => null) == 30 && SkillMath.Value(shell, "speed", 0, 0) == 30);
        }

        var ib = new WBinding { Attr = "Pierce", Scale = 1, Add = 0.5, Default = 1, Min = 1, Max = 10, IsInt = true };
        Check("整数参数四舍六入五成双（与 Python round 同）", SkillMath.WValue(ib, 2) == 2 && SkillMath.WValue(ib, 3) == 4 && SkillMath.WValue(ib, null) == 1);
        var wp = r.Ok ? r.Mods[0].Weapons[0] : null;
        Check("template 武器：模板号 / 开火槽 / 弹匣 / 飞行", wp != null && wp.Template == 1205 && wp.Base == 1205 && wp.Fire[0].Skill == 9861 && wp.Fire[0].Trigger == "TRIGGER_SINGLE" &&
              wp.Fire[0].Burst == 3 && wp.Fire[0].ContCD == 8 && wp.Fire[0].Name == "单发" && wp.Ammo.Type == 4504 && wp.Ammo.Clip == 6 && wp.Ammo.FillTime == 220 &&
              wp.FlySpeed == 60 && wp.FlyDis == 100, r.Error);
        Check("技能行校验接受武器技能", sk != null && SkillMath.Check(sk) == null, sk != null ? SkillMath.Check(sk) : "");
        var bad = new SkillRow { Sid = 9862, Kind = "charge", Nodes = { new SkillNodeRow { Index = 0, Name = "A", Kind = "Projectile" } } };
        Check("charge 的第一个节点必须是 Charge", SkillMath.CheckWeapon(bad)?.Contains("Charge") == true);
        Check("不认识的 kind", SkillMath.CheckWeapon(new SkillRow { Kind = "laser" })?.Contains("laser") == true);

        Check("casting：英雄 1、射击 0、蓄力 / 持续首节点 1", SkillMath.NodeCasting("active", 2) == 1 && SkillMath.NodeCasting("shoot", 0) == 0 &&
              SkillMath.NodeCasting("charge", 0) == 1 && SkillMath.NodeCasting("charge", 1) == 0 && SkillMath.NodeCasting("continuous", 0) == 1);
        Check("分叉点：射击 0、蓄力 1；链数夹到 1..30", SkillMath.FanIndex("shoot") == 0 && SkillMath.FanIndex("charge") == 1 && SkillMath.TrajectoryCount(0) == 1 &&
              SkillMath.TrajectoryCount(3) == 3 && SkillMath.TrajectoryCount(500) == SkillMath.MaxTrajectory);
        Check("链键：第 0 条链的键 = 节点序号（英雄技能不变）", SkillMath.ChainKey(0, 3) == 3 && SkillMath.SplitKey(SkillMath.ChainKey(2, 1)) == (2, 1));
        Check("蓄力比例量化同网络精度", SkillMath.Quantize(1.0 / 3) == 0.333 && SkillMath.Quantize(0.75) == 0.75);

        var fx = new SkillStep { Do = "effect" };
        var fxSelf = new SkillStep { Do = "effect", Str = { ["for"] = "self" } };
        var fxOthers = new SkillStep { Do = "effect", Str = { ["for"] = "others" } };
        Check("for 缺省：武器技能 all、英雄技能 self", SkillMath.StepRuns(fx, "shoot", false) && SkillMath.StepRuns(fx, "shoot", true) && !SkillMath.StepRuns(fx, "active", false) &&
              SkillMath.StepRuns(fx, "active", true));
        Check("for=self / others", !SkillMath.StepRuns(fxSelf, "shoot", false) && SkillMath.StepRuns(fxSelf, "shoot", true) && SkillMath.StepRuns(fxOthers, "shoot", false) &&
              !SkillMath.StepRuns(fxOthers, "shoot", true));

        Check("upForce：刚体受重力时 = 场景重力 - 想要的", SkillMath.UpForce(20, true, 9.8) == 20 - 9.8 && SkillMath.UpForce(20, false, 9.8) == -9.8);
        Check("反弹判定：速度突变算、重力下的弧线不算、太慢不算", SkillMath.IsBounce(5, -8, 0, 5, 6, 0) && !SkillMath.IsBounce(10, -1, 0, 10, -1.3, 0) &&
              !SkillMath.IsBounce(0.5, -1, 0, 0.5, 1, 0) && SkillMath.IsBounce(10, 0, 0, -8, 0, 0));
        Check("反弹次数：-1 不限、0 交给游戏、N 次之后第 N+1 次碰撞引爆", !SkillMath.BouncesSpent(-1, 99) && !SkillMath.BouncesSpent(0, 5) && !SkillMath.BouncesSpent(2, 2) &&
              SkillMath.BouncesSpent(2, 3));
        Check("颜色 #rrggbb", SkillMath.ParseColor("#ff8000") is { } c && Math.Abs(c.R - 1) < 1e-6 && Math.Abs(c.G - 128 / 255f) < 1e-6 && c.B == 0 &&
              SkillMath.ParseColor("red") == null);
        Check("mod 资源包写法", SkillMath.ModRef("mod:assets/fx.bundle#orb") == ("assets/fx.bundle", "orb") && SkillMath.ModRef("mod:../x.bundle#a") == null &&
              SkillMath.ModRef("Res/x") == null && SkillMath.ModRef("mod:assets/fx.bundle#") == null);
        var (v, t) = SkillMath.SphereMesh();
        Check("程序光球网格：顶点 / 三角形个数", v.Length == 7 * 11 * 3 && t.Length == 6 * 10 * 6);
        Check("触发方式白名单 17 个，kind 能用的都在里面", SkillMath.Triggers.Length == 17 && Array.TrueForAll(new[] { "shoot", "charge", "continuous" },
              k => Array.TrueForAll(SkillMath.KindTriggers[k], x => Array.IndexOf(SkillMath.Triggers, x) >= 0)));
        return failures;
    }
}
