// 怪物技能 client.json 契约（SDK / 逻辑层 <-> 加载器）的对账：节点的 casting 参数、MonsterDash 的参数、表现步骤（camera_shake near、telegraph 的 delay）、
// repeat_from 的重复节点与服务器节点号的对应，以及示例 example_brute 的真实产物（examples/build/example_brute/client.json）整份解析。
using System;
using System.Collections.Generic;
using System.IO;
using GFMod.Loader;

static partial class MonsterSkillTests
{
    // SDK 对一个怪物技能真实产出的行（与 example_brute 的冲撞同形：Timer + MonsterDash，MonsterDash 的全部参数都写出来）
    const string Ram = @"
    {""sid"": 46103, ""key"": null, ""name"": {""SimpleCN"": ""冲撞""}, ""desc"": {}, ""icon"": null, ""cooldown"": 8.0, ""hold"": false, ""charge_time"": 1.0, ""charges"": 1,
     ""interval"": 0.0, ""blocking"": -1.0, ""cancel_by"": [], ""hold_move_scale"": 1.0, ""forbid_rule"": 0, ""show"": {},
     ""nodes"": [
       {""index"": 0, ""name"": ""Brace"", ""kind"": ""Timer"", ""params"": {""time"": 0.8, ""times"": 1, ""when"": ""after"", ""at"": ""self"", ""toward"": ""cast_target"", ""offset"": [0.0, 0.0, 0.0], ""casting"": true},
        ""charge"": {}, ""show"": {""start"": [{""do"": ""telegraph"", ""color"": ""#ffb000"", ""length"": 14.0, ""shape"": ""rect"", ""width"": 2.6, ""angle"": 90.0, ""at"": ""node"", ""for"": ""all"", ""radius"": 3.0, ""time"": null, ""delay"": 0.2}]}},
       {""index"": 1, ""name"": ""Rush"", ""kind"": ""MonsterDash"", ""params"": {""distance"": 14.0, ""slide"": 0.3, ""speed"": 18.0, ""stop_on_hit"": true, ""stop_on_wall"": true, ""damage"": ""skill"",
        ""full_time"": false, ""max_distance"": 30.0, ""overshoot"": 0.0, ""push"": true, ""target"": ""enemy"", ""time"": 0.0, ""when"": ""after"", ""at"": ""self"", ""toward"": ""cast_target"",
        ""offset"": [0.0, 0.0, 0.0], ""casting"": true},
        ""charge"": {}, ""show"": {""end"": [{""do"": ""monster_anim"", ""trigger"": ""Attack"", ""delay"": 0.0, ""for"": ""all""},
                                         {""do"": ""camera_shake"", ""range"": 10.0, ""time"": 0.25, ""amp"": [0.0, 0.0, 3.0], ""for"": ""near"", ""speed"": 9.0, ""delay"": 0.0}]}},
       {""index"": 2, ""name"": ""Lob"", ""kind"": ""Projectile"", ""params"": {""speed"": 11.0, ""gravity"": 16.0, ""lob"": true, ""casting"": false, ""damage"": {""kind"": ""weapon"", ""base"": ""skill"", ""scale"": 1.5, ""fallback"": 1.0}},
        ""charge"": {}, ""show"": {}},
       {""index"": 3, ""name"": ""Ray"", ""kind"": ""RayCast"", ""params"": {""speed"": 30.0}, ""charge"": {}, ""show"": {}}],
     ""host"": ""monster"", ""range"": [5.0, 18.0], ""interruptible"": false, ""backswing"": 0.8, ""repeat_from"": ""Rush""}";

    static SkillStep StepFor(string what, string forWho, params (string K, double V)[] nums)
    {
        var st = new SkillStep { Do = what };
        if (forWho != null) st.Str["for"] = forWho;
        foreach (var (k, v) in nums) st.Num[k] = v;
        return st;
    }

    static void RunContract(Func<string> newRoot)
    {
        // ---- 怪物技能行的四个字段与节点参数 ----
        var r = ScanWith(newRoot, Ram, "");
        var ram = r.Ok ? r.Mods[0].Skills.Find(s => s.Sid == 46103) : null;
        Check("契约：怪物技能行读 range / interruptible / backswing / repeat_from（节点名 -> 序号）", ram != null && ram.Range == (5.0, 18.0) && !ram.Interruptible &&
              Math.Abs(ram.Backswing - 0.8) < 1e-9 && ram.RepeatFrom == "Rush" && ram.RepeatIndex == 1, r.Error);
        Check("契约：整行校验通过（MonsterDash 的 distance / overshoot / max_distance / speed / time / slide / stop_on_hit / stop_on_wall / push / full_time / target / damage）",
              ram != null && SkillMath.Check(ram) == null, ram != null ? SkillMath.Check(ram) : r.Error);
        var dash = ram?.Nodes[1];
        Check("契约：MonsterDash 参数按类型读进来（数 / 布尔 / 枚举字符串）", dash != null && dash.Num["distance"] == 14 && dash.Num["max_distance"] == 30 && dash.Num["slide"] == 0.3 &&
              dash.Flag["stop_on_hit"] && dash.Flag["stop_on_wall"] && dash.Flag["push"] && !dash.Flag["full_time"] && dash.Str["target"] == "enemy" && dash.Str["damage"] == "skill");
        Check("契约：声明式 damage（对象）不影响解析", ram != null && ram.Nodes[2].Kind == "Projectile" && !ram.Nodes[2].Num.ContainsKey("damage") && ram.Nodes[2].Flag["lob"]);
        var hero = new SkillRow { Sid = 9001, Nodes = { new SkillNodeRow { Index = 0, Kind = "Timer", Num = { ["time"] = 1 } } } };
        Check("契约：英雄技能行没有这四个字段时取缺省（原有行为不变）", hero.Range == null && hero.Interruptible && hero.Backswing == 0 && hero.RepeatFrom == null && hero.RepeatIndex == null);

        // ---- casting：怪物技能按节点参数，缺省按原语（逻辑层 _skillspec.MONSTER_CASTING） ----
        Check("契约：casting 读节点参数（true / false）", ram != null && MonsterSkillMath.NodeCasting(ram.Nodes[0]) == 1 && MonsterSkillMath.NodeCasting(ram.Nodes[1]) == 1 &&
              MonsterSkillMath.NodeCasting(ram.Nodes[2]) == 0);
        Check("契约：casting 没写时按原语：计时 / 范围 / 冲锋 1，飞行物 0", MonsterSkillMath.NodeCasting(new SkillNodeRow { Kind = "Timer" }) == 1 &&
              MonsterSkillMath.NodeCasting(new SkillNodeRow { Kind = "DirectPos" }) == 1 && MonsterSkillMath.NodeCasting(new SkillNodeRow { Kind = "MonsterDash" }) == 1 &&
              MonsterSkillMath.NodeCasting(new SkillNodeRow { Kind = "RayCast" }) == 0 && MonsterSkillMath.NodeCasting(new SkillNodeRow { Kind = "Projectile" }) == 0 &&
              ram != null && MonsterSkillMath.NodeCasting(ram.Nodes[3]) == 0);
        Check("契约：Timer 写 casting=false 时是 0", MonsterSkillMath.NodeCasting(new SkillNodeRow { Kind = "Timer", Flag = { ["casting"] = false } }) == 0);
        Check("契约：英雄技能的 casting 规则不变", SkillMath.NodeCasting("active", 3) == 1 && SkillMath.NodeCasting("shoot", 0) == 0 && SkillMath.NodeCasting("charge", 0) == 1);

        // ---- 行级校验 ----
        SkillRow Bad(Action<SkillRow> edit)
        {
            var row = new SkillRow { Sid = 46109, Host = "monster", Range = (0, 5), Nodes = { new SkillNodeRow { Index = 0, Name = "A", Kind = "Timer", Num = { ["time"] = 1 } },
                                                                                                new SkillNodeRow { Index = 1, Name = "B", Kind = "DirectPos" } } };
            edit(row);
            return row;
        }

        Check("契约：repeat_from 不是本技能的节点", SkillMath.Check(Bad(x => x.RepeatFrom = "Nope"))?.Contains("repeat_from") == true);
        Check("契约：repeat_from 是节点名时通过", SkillMath.Check(Bad(x => x.RepeatFrom = "B")) == null);
        Check("契约：range 不合法（最远 <= 最近、超过 100）", SkillMath.Check(Bad(x => x.Range = (5, 5)))?.Contains("range") == true &&
              SkillMath.Check(Bad(x => x.Range = (0, 120)))?.Contains("range") == true);
        Check("契约：backswing 超出 [0, 5]", SkillMath.Check(Bad(x => x.Backswing = 9))?.Contains("backswing") == true);
        Check("契约：casting 不是布尔", SkillMath.Check(Bad(x => x.Nodes[1].Str["casting"] = "yes"))?.Contains("casting") == true &&
              SkillMath.Check(Bad(x => x.Nodes[1].Num["casting"] = 1))?.Contains("casting") == true);
        Check("契约：camera_shake 的 for 只能是 near", SkillMath.Check(Bad(x => x.Show["start"] = new List<SkillStep> { StepFor("camera_shake", "all") }))?.Contains("near") == true &&
              SkillMath.Check(Bad(x => x.Show["start"] = new List<SkillStep> { StepFor("camera_shake", "near", ("range", 12)) })) == null &&
              SkillMath.Check(Bad(x => x.Show["start"] = new List<SkillStep> { StepFor("camera_shake", "near", ("range", 0)) }))?.Contains("range") == true);

        // ---- 表现步骤：camera_shake near ----
        Check("契约：怪物技能的 camera_shake 只在 for=near（或没写）时执行，镜头 / 武器的其它步骤照旧跳过",
              MonsterSkillMath.StepRuns(StepFor("camera_shake", "near"), false) && MonsterSkillMath.StepRuns(StepFor("camera_shake", null), false) &&
              !MonsterSkillMath.StepRuns(StepFor("camera_shake", "all"), false) && !MonsterSkillMath.StepRuns(StepFor("fov", null), false) &&
              !MonsterSkillMath.StepRuns(StepFor("hitstop", "all"), false));
        Check("契约：near 的范围缺省 12 米", MonsterSkillMath.ShakeRange(StepFor("camera_shake", "near")) == 12 &&
              MonsterSkillMath.ShakeRange(StepFor("camera_shake", "near", ("range", 16))) == 16);
        Check("契约：本机英雄离施放的怪物 range 米内（含边界、三维距离）才震屏；没有本机英雄不震",
              MonsterSkillMath.ShakeNear((0, 0, 11.9), (0, 0, 0), 12) && MonsterSkillMath.ShakeNear((12, 0, 0), (0, 0, 0), 12) &&
              !MonsterSkillMath.ShakeNear((0, 9, 9), (0, 0, 0), 12) && !MonsterSkillMath.ShakeNear(null, (0, 0, 0), 12));

        // ---- telegraph 的 delay：time 为 null（= 节点时长）时扣掉 delay，到节点结束时收 ----
        Check("契约：telegraph delay 0.2、time=null、Timer 0.8 秒 -> 画 0.6 秒；写了 time 时不扣；扣完至少 0.05 秒",
              Math.Abs(MonsterSkillMath.TelegraphTime(null, 0.8, 1.0, 0.2) - 0.6) < 1e-9 && MonsterSkillMath.TelegraphTime(1.4, 0.8, 1.0, 0.2) == 1.4 &&
              MonsterSkillMath.TelegraphTime(null, 0.3, 1.0, 0.5) == 0.05 && MonsterSkillMath.TelegraphTime(null, null, 1.0, 0.2) == 1.0);
        var tgStep = ram?.Nodes[0].Show["start"][0];
        Check("契约：telegraph 的 delay 读进 SkillStep.Delay（time=null 不写进参数）", tgStep != null && Math.Abs(tgStep.Delay - 0.2) < 1e-9 && !tgStep.Num.ContainsKey("time"));

        // ---- repeat_from：客户端照逻辑层的规则重建节点，节点号 = (m_SID << 8) + 这个节点第几次建（两层的 GetCartoonIndex 同一个计数） ----
        Check("契约：连发次数 = 技能缓存 BallisticType，<= 0 当 1", MonsterSkillMath.RepeatTimes(3) == 3 && MonsterSkillMath.RepeatTimes(0) == 1 && MonsterSkillMath.RepeatTimes(-2) == 1);
        Check("契约：链走完时：还没走够次数就从 repeat_from 再来（返回节点序号），走够了 / 没有 repeat_from 返回 null",
              MonsterSkillMath.NextPass(1, 1, 3) == 1 && MonsterSkillMath.NextPass(1, 2, 3) == 1 && MonsterSkillMath.NextPass(1, 3, 3) == null &&
              MonsterSkillMath.NextPass(null, 1, 3) == null && MonsterSkillMath.NextPass(0, 1, 1) == null);
        Check("契约：节点号序列与逻辑层相同（runtime test_repeat_from_uses_ballistic_count：[0, 256, 512, 257, 513, 258, 514]）",
              string.Join(",", MonsterSkillMath.ChainNodeIds(3, 1, 3)) == "0,256,512,257,513,258,514" &&
              string.Join(",", MonsterSkillMath.ChainNodeIds(3, 0, 2)) == "0,256,512,1,257,513" &&
              string.Join(",", MonsterSkillMath.ChainNodeIds(2, null, 5)) == "0,256");

        // ---- telegraph at="node"：Timer / MonsterDash 不等服务器节点数据（NeedCtrlNet = false，IDA 核对），InitSuccess 当场就调，数据可能还没到 ----
        Check("契约：节点数据到了就画；没到时最多等 0.5 秒（每 0.05 秒再看一次），等不到按退路画（怪物脚下 / 已记的终点）",
              MonsterSkillMath.TelegraphWait(true, 0) == "draw" && MonsterSkillMath.TelegraphWait(false, 0) == "wait" &&
              MonsterSkillMath.TelegraphWait(false, 0.49) == "wait" && MonsterSkillMath.TelegraphWait(false, 0.5) == "fallback" &&
              MonsterSkillMath.TelegraphWait(true, 0.3) == "draw");
        Check("契约：等过的时间从「画到节点结束」里扣掉", Math.Abs(MonsterSkillMath.TelegraphTime(null, 0.8, 1.0, 0.1 + 0.2) - 0.5) < 1e-9);

        RunExampleBrute(newRoot);
    }

    /// <summary>示例 example_brute 的真实产物（gfmod build examples/example_brute -o examples/build）整份过扫描与校验。</summary>
    static void RunExampleBrute(Func<string> newRoot)
    {
        var built = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "../../../../examples/build/example_brute"));
        if (!File.Exists(Path.Combine(built, "client.json")))
        {
            Console.WriteLine("skip 示例 example_brute：没有 examples/build/example_brute（先 gfmod build）");
            failures++;          // 产物入库，缺了就是错
            return;
        }

        var tmp = newRoot();
        var dst = Path.Combine(tmp, "example_brute");
        Directory.CreateDirectory(Path.Combine(dst, "logic"));
        File.Copy(Path.Combine(built, "client.json"), Path.Combine(dst, "client.json"));
        File.Copy(Path.Combine(built, "mod.json"), Path.Combine(dst, "mod.json"));
        foreach (var f in Directory.GetFiles(Path.Combine(built, "levels"))) { Directory.CreateDirectory(Path.Combine(dst, "levels")); File.Copy(f, Path.Combine(dst, "levels", Path.GetFileName(f))); }
        File.WriteAllText(Path.Combine(dst, "logic", "brute.pyc"), "x");
        File.WriteAllText(Path.Combine(dst, "logic", "stage.pyc"), "x");
        var r = ModScanner.Scan(tmp);
        Check("example_brute：产物能读、整套校验通过", r.Ok, r.Error);
        if (!r.Ok) return;
        var mod = r.Mods[0];
        var slam = mod.Skills.Find(s => s.Sid == 46101);
        var lob = mod.Skills.Find(s => s.Sid == 46102);
        var ram = mod.Skills.Find(s => s.Sid == 46103);
        Check("example_brute：三个怪物技能、都是 host=monster、行校验通过", slam != null && lob != null && ram != null && slam.IsMonster && lob.IsMonster && ram.IsMonster &&
              SkillMath.Check(slam) == null && SkillMath.Check(lob) == null && SkillMath.Check(ram) == null);
        Check("example_brute：震地重锤 = Timer（身前地面、圆形预警圈）+ DirectPos（prev_end），免打断、后摇", slam != null &&
              string.Join(",", slam.Nodes.ConvertAll(n => n.Kind)) == "Timer,DirectPos" && slam.Nodes[0].Str["at"] == "front" && slam.Nodes[1].Str["at"] == "prev_end" &&
              slam.Nodes[0].Show["start"][0].Do == "telegraph" && !slam.Interruptible && slam.Backswing > 0 && slam.Range is { Hi: > 5 });
        var quakeShake = slam?.Nodes[1].Show["start"].Find(s => s.Do == "camera_shake");
        Check("example_brute：砸地的 camera_shake 是 near 16 米（会执行）", quakeShake != null && quakeShake.Str["for"] == "near" && MonsterSkillMath.ShakeRange(quakeShake) == 16 &&
              MonsterSkillMath.StepRuns(quakeShake, false));
        Check("example_brute：腐蚀弹 = Timer + Projectile（lob、casting=false）+ DirectPos，repeat_from=Aim（序号 0）", lob != null &&
              string.Join(",", lob.Nodes.ConvertAll(n => n.Kind)) == "Timer,Projectile,DirectPos" && lob.Nodes[1].Flag["lob"] && MonsterSkillMath.NodeCasting(lob.Nodes[1]) == 0 &&
              lob.RepeatIndex == 0 && string.Join(",", MonsterSkillMath.ChainNodeIds(lob.Nodes.Count, lob.RepeatIndex, 2)) == "0,256,512,1,257,513");
        Check("example_brute：冲撞 = Timer（矩形预警圈）+ MonsterDash", ram != null && string.Join(",", ram.Nodes.ConvertAll(n => n.Kind)) == "Timer,MonsterDash" &&
              ram.Nodes[0].Show["start"][0].Str["shape"] == "rect" && ram.Nodes[1].Num["distance"] > 0);
        var anims = new List<string>();
        foreach (var s in new[] { slam, lob, ram })
        foreach (var list in s.Show.Values)
        foreach (var st in list)
            if (st.Do == "monster_anim") anims.Add(st.Str["trigger"]);
        foreach (var s in new[] { slam, lob, ram })
        foreach (var n in s.Nodes)
        foreach (var list in n.Show.Values)
        foreach (var st in list)
            if (st.Do == "monster_anim") anims.Add(st.Str["trigger"]);
        Check("example_brute：monster_anim 只用荒漠泰坦的触发器（HugeFire / Attack）", anims.Count >= 3 && anims.TrueForAll(a => a == "HugeFire" || a == "Attack"), string.Join(",", anims));
        var brute = mod.Monsters.Find(m => m.Sid == 40101);
        Check("example_brute：怪物行 = 骨架 21821、三个技能、移速 80、体型 1.15、普通档位、种类号 = 自己的 sid、声明了破绽", brute != null && brute.Skeleton == 21821 && brute.Source == 21821 && brute.CopyProp &&
              string.Join(",", brute.Skills ?? new List<int>()) == "46101,46102,46103" && brute.MoveSpeed == 80 && brute.Scale == 1.15 && brute.Tier == "normal" && brute.Base == 0 &&
              brute.DataSid == 40101 && brute.Flaw != null && brute.Flaw.MaxKillLine == 10000 && !brute.Flaw.ExecuteImmune);
        Check("example_brute：关卡行（第 1 幕，like 原版关）", mod.Levels.Exists(l => l.Id == 8100111 && l.Layer == 1 && l.Like == 1101177));
    }
}
