// 怪物技能（@skill(host="monster")）与骨架怪物（@monster(skeleton=...)）在客户端的纯数据部分：client.json 解析与校验、登记计划、
// 同时显示上限、表现步骤的执行规则、预警圈几何、FightType 精英位（MonsterSkill.cs）。
using System;
using System.Collections.Generic;
using System.IO;
using GFMod.Loader;

static partial class MonsterSkillTests
{
    static int failures;

    static void Check(string name, bool ok, string detail = "")
    {
        Console.WriteLine($"{(ok ? "ok  " : "FAIL")} 怪物技能：{name} {(ok ? "" : detail)}");
        if (!ok) failures++;
    }

    const string Skills = @"
    {""sid"": 9871, ""host"": ""monster"", ""key"": null, ""name"": {""SimpleCN"": ""震地""}, ""desc"": {}, ""icon"": null, ""cooldown"": 0, ""hold"": false, ""charge_time"": 1.0,
     ""charges"": 1, ""interval"": 0.0, ""blocking"": -1.0, ""cancel_by"": [], ""hold_move_scale"": 1.0, ""forbid_rule"": 0,
     ""show"": {""start"": [{""do"": ""monster_anim"", ""trigger"": ""Attack""}, {""do"": ""camera_shake"", ""time"": 0.2}]},
     ""nodes"": [
       {""index"": 0, ""name"": ""Wind"", ""kind"": ""Timer"", ""charge"": {}, ""params"": {""time"": 1.2, ""at"": ""target"", ""toward"": ""target"", ""offset"": [0, 0.5, 2]},
        ""show"": {""start"": [{""do"": ""telegraph"", ""shape"": ""circle"", ""radius"": 4.0, ""at"": ""node"", ""time"": null, ""color"": null},
                              {""do"": ""monster_anim"", ""state"": ""Charge"", ""fade"": 0.1}]}},
       {""index"": 1, ""name"": ""Slam"", ""kind"": ""DirectPos"", ""charge"": {}, ""params"": {""radius"": 4.0, ""center"": ""prev_end""},
        ""show"": {""start"": [{""do"": ""effect"", ""path"": ""explosion"", ""at"": ""node""}, {""do"": ""sound"", ""path"": ""sound_slam"", ""at"": ""muzzle""}]}},
       {""index"": 2, ""name"": ""Bolt"", ""kind"": ""RayCast"", ""charge"": {}, ""params"": {""speed"": 18.0, ""distance"": 40.0, ""visual"": ""gfmod:orb""}, ""show"": {}},
       {""index"": 3, ""name"": ""Lob"", ""kind"": ""Projectile"", ""charge"": {}, ""params"": {""speed"": 12.0, ""fuse"": 2.0}, ""show"": {}},
       {""index"": 4, ""name"": ""Rush"", ""kind"": ""MonsterDash"", ""charge"": {}, ""params"": {},
        ""show"": {""start"": [{""do"": ""telegraph"", ""shape"": ""rect"", ""length"": 8, ""width"": 2, ""at"": ""self"", ""time"": 0.6, ""color"": ""#ff3300""}]}}]},
    {""sid"": 9001, ""key"": ""G"", ""name"": {""SimpleCN"": ""英雄技能""}, ""desc"": {}, ""icon"": null, ""cooldown"": 3, ""hold"": false, ""charge_time"": 1.0,
     ""charges"": 1, ""interval"": 0.0, ""blocking"": -1.0, ""cancel_by"": [], ""hold_move_scale"": 1.0, ""forbid_rule"": 0, ""show"": {},
     ""nodes"": [{""index"": 0, ""name"": ""Boom"", ""kind"": ""DirectPos"", ""charge"": {}, ""params"": {""radius"": 3.0}, ""show"": {}}]}";

    const string Monsters = @"
    {""sid"": 880001, ""name"": {""SimpleCN"": ""骨架怪""}, ""shape"": 0, ""model"": null, ""skeleton"": 2101, ""skills"": [9871, 20222], ""move_speed"": 320, ""elite"": true, ""scale"": 1.25},
    {""sid"": 880002, ""base"": 2101, ""name"": {""SimpleCN"": ""老写法""}, ""shape"": 0, ""model"": null}";

    static ScanResult ScanWith(Func<string> newRoot, string skills, string monsters, string heroes = "")
    {
        var root = newRoot();
        var d = Path.Combine(root, "monsterskill");
        Directory.CreateDirectory(Path.Combine(d, "logic"));
        File.WriteAllText(Path.Combine(d, "mod.json"), "{\"id\":\"monsterskill\",\"version\":\"1.0\",\"requires\":[],\"modules\":[\"x\"]}");
        File.WriteAllText(Path.Combine(d, "client.json"), $"{{\"skills\": [{skills}], \"monsters\": [{monsters}], \"heroes\": [{heroes}]}}");
        File.WriteAllText(Path.Combine(d, "logic", "x.pyc"), "x");
        return ModScanner.Scan(root);
    }

    static SkillStep Step(string what, params (string K, object V)[] kv)
    {
        var st = new SkillStep { Do = what };
        foreach (var (k, v) in kv)
            if (v is string s) st.Str[k] = s;
            else st.Num[k] = Convert.ToDouble(v);
        return st;
    }

    static SkillRow MonRow(params SkillStep[] steps)
    {
        var row = new SkillRow { Sid = 9872, Host = "monster", Nodes = { new SkillNodeRow { Index = 0, Name = "T", Kind = "Timer", Num = { ["time"] = 1 } } } };
        row.Show["start"] = new List<SkillStep>(steps);
        return row;
    }

    public static int Run(Func<string> newRoot)
    {
        // ---- 解析 ----
        var r = ScanWith(newRoot, Skills, Monsters);
        Check("client.json 能读、整套校验通过", r.Ok, r.Error);
        var mon = r.Ok ? r.Mods[0].Skills.Find(s => s.Sid == 9871) : null;
        var hero = r.Ok ? r.Mods[0].Skills.Find(s => s.Sid == 9001) : null;
        Check("host：monster / 不写 = hero（原有行为）", mon != null && mon.IsMonster && mon.Host == "monster" && hero != null && !hero.IsMonster && hero.Host == "hero" && !hero.IsWeapon);
        var wind = mon?.Nodes[0];
        Check("节点参数 at / toward（字符串）、offset（数组）", wind != null && wind.Str["at"] == "target" && wind.Str["toward"] == "target" && wind.Vec.TryGetValue("offset", out var off) &&
              off.Length == 3 && off[1] == 0.5 && off[2] == 2 && wind.Num["time"] == 1.2);
        var tg = wind?.Show["start"][0];
        Check("telegraph 步骤：shape / radius / at；time、color 为 null 时不写进去", tg != null && tg.Do == "telegraph" && tg.Str["shape"] == "circle" && tg.Num["radius"] == 4 && tg.Str["at"] == "node" &&
              !tg.Num.ContainsKey("time") && !tg.Str.ContainsKey("color"));
        var ma = wind?.Show["start"][1];
        Check("monster_anim 步骤：trigger / state + fade", mon != null && mon.Show["start"][0].Str["trigger"] == "Attack" && ma != null && ma.Str["state"] == "Charge" && ma.Num["fade"] == 0.1);
        Check("MonsterDash 节点、rect 预警圈", mon != null && mon.Nodes[4].Kind == "MonsterDash" && mon.Nodes[4].Show["start"][0].Str["shape"] == "rect" &&
              mon.Nodes[4].Show["start"][0].Num["length"] == 8 && mon.Nodes[4].Show["start"][0].Str["color"] == "#ff3300");
        var sk = r.Ok ? r.Mods[0].Monsters.Find(m => m.Sid == 880001) : null;
        var old = r.Ok ? r.Mods[0].Monsters.Find(m => m.Sid == 880002) : null;
        Check("骨架怪：skeleton / skills / move_speed / elite（0.10.0 以前的写法，读成 tier）/ scale，没写 base", sk != null && sk.Skeleton == 2101 && sk.Base == 0 && sk.Source == 2101 && sk.CopyProp &&
              sk.Skills is { Count: 2 } && sk.Skills[0] == 9871 && sk.Skills[1] == 20222 && sk.MoveSpeed == 320 && sk.Tier == "elite" && sk.Scale == 1.25);
        Check("老写法（base=）不变：新字段都是 null、克隆 base、不拷 Prop", old != null && old.Base == 2101 && old.Source == 2101 && old.Skeleton == null && old.Skills == null &&
              old.MoveSpeed == null && old.Tier == null && old.Scale == null && !old.CopyProp && old.DataSid == null && old.Flaw == null);
        var nulls = ScanWith(newRoot, "", @"{""sid"": 880003, ""base"": 2101, ""name"": {}, ""skeleton"": null, ""skills"": null, ""move_speed"": null, ""elite"": null, ""scale"": null, ""tier"": null, ""flaw"": null}");
        var n3 = nulls.Ok ? nulls.Mods[0].Monsters[0] : null;
        Check("新字段写 null 等于没写", n3 != null && n3.Skeleton == null && n3.Skills == null && n3.MoveSpeed == null && n3.Tier == null && n3.Scale == null && n3.Source == 2101 &&
              n3.Flaw == null, nulls.Error);

        // ---- 校验 ----
        Check("怪物技能行校验通过（SID 不受英雄技能的 9001–9999 限制）", mon != null && SkillMath.Check(mon) == null && SkillMath.Check(new SkillRow
              { Sid = 120001, Host = "monster", Nodes = { new SkillNodeRow { Index = 0, Name = "T", Kind = "Timer", Num = { ["time"] = 1 } } } }) == null);
        Check("host 不认识", SkillMath.Check(new SkillRow { Sid = 9001, Host = "boss", Nodes = { new SkillNodeRow { Index = 0, Kind = "Timer", Num = { ["time"] = 1 } } } })?.Contains("boss") == true);
        var keyed = MonRow();
        keyed.Key = "G";
        Check("怪物技能不能有按键", SkillMath.Check(keyed)?.Contains("按键") == true);
        var wink = new SkillRow { Sid = 9873, Host = "monster", Nodes = { new SkillNodeRow { Index = 0, Kind = "WinkPos", Num = { ["distance"] = 5 } } } };
        Check("怪物技能不能用英雄的位移节点", SkillMath.Check(wink)?.Contains("WinkPos") == true);
        var heroDash = new SkillRow { Sid = 9002, Nodes = { new SkillNodeRow { Index = 0, Kind = "MonsterDash" } } };
        Check("英雄技能不能用 MonsterDash", SkillMath.Check(heroDash)?.Contains("MonsterDash") == true);
        var heroTg = new SkillRow { Sid = 9003, Nodes = { new SkillNodeRow { Index = 0, Kind = "Timer", Num = { ["time"] = 1 } } } };
        heroTg.Show["start"] = new List<SkillStep> { Step("telegraph", ("radius", 3)) };
        Check("英雄技能不能用 telegraph / monster_anim", SkillMath.Check(heroTg)?.Contains("telegraph") == true);
        Check("telegraph：shape 不认识 / rect 缺宽度 / 半径 0 / 扇形角度 / 颜色写错 / at 不认识",
              SkillMath.Check(MonRow(Step("telegraph", ("shape", "star"), ("radius", 3))))?.Contains("star") == true &&
              SkillMath.Check(MonRow(Step("telegraph", ("shape", "rect"), ("length", 5))))?.Contains("width") == true &&
              SkillMath.Check(MonRow(Step("telegraph", ("shape", "circle"))))?.Contains("radius") == true &&
              SkillMath.Check(MonRow(Step("telegraph", ("shape", "sector"), ("radius", 3), ("angle", 400))))?.Contains("angle") == true &&
              SkillMath.Check(MonRow(Step("telegraph", ("radius", 3), ("color", "red"))))?.Contains("color") == true &&
              SkillMath.Check(MonRow(Step("telegraph", ("radius", 3), ("at", "end"))))?.Contains("at") == true &&
              SkillMath.Check(MonRow(Step("telegraph", ("shape", "sector"), ("radius", 3), ("angle", 60), ("time", 0.8), ("color", "#ffaa00")))) == null);
        Check("monster_anim：trigger 与 state 恰好一个",
              SkillMath.Check(MonRow(Step("monster_anim")))?.Contains("monster_anim") == true &&
              SkillMath.Check(MonRow(Step("monster_anim", ("trigger", "Attack"), ("state", "Idle"))))?.Contains("monster_anim") == true &&
              SkillMath.Check(MonRow(Step("monster_anim", ("state", "Idle"), ("fade", 0.2)))) == null);

        const string Extra = @"{""sid"": 510, ""name"": {}, ""desc"": {}, ""extra_skills"": [{""key"": ""G"", ""skill"": 9871}]}";
        var bound = ScanWith(newRoot, Skills, Monsters, Extra);
        Check("英雄不能把怪物技能绑到键上", !bound.Ok && bound.Error.Contains("9871") && bound.Error.Contains("怪物技能"), bound.Error);
        var heroSkillOnMonster = ScanWith(newRoot, Skills, @"{""sid"": 880004, ""skeleton"": 2101, ""name"": {}, ""skills"": [9001]}");
        Check("怪物的 skills 不能是英雄 @skill", !heroSkillOnMonster.Ok && heroSkillOnMonster.Error.Contains("9001"), heroSkillOnMonster.Error);
        var noSource = ScanWith(newRoot, "", @"{""sid"": 880005, ""name"": {}}");
        Check("怪物既没有 base 也没有 skeleton", !noSource.Ok && noSource.Error.Contains("skeleton"), noSource.Error);
        var badSpeed = ScanWith(newRoot, "", @"{""sid"": 880006, ""skeleton"": 2101, ""name"": {}, ""move_speed"": 0}");
        Check("move_speed 必须大于 0", !badSpeed.Ok && badSpeed.Error.Contains("move_speed"), badSpeed.Error);

        // ---- 登记计划与同时显示上限 ----
        var heroPlan = MonsterSkillMath.Plan(new SkillRow { Sid = 9001 });
        var weaponPlan = MonsterSkillMath.Plan(new SkillRow { Sid = 9861, Kind = "shoot", PerTrajectory = true });
        var monPlan = MonsterSkillMath.Plan(new SkillRow { Sid = 9871, Host = "monster" });
        Check("登记计划：英雄技能补表行 / skillinfo / 图标，不改显示上限（原有行为）", heroPlan.Delegates && heroPlan.TableRows && heroPlan.SkillInfo && heroPlan.Icon && !heroPlan.CacheIndex &&
              !heroPlan.KeepVanilla && heroPlan.ShowNum == null);
        Check("登记计划：per_trajectory 的武器技能登记缓存索引", weaponPlan.TableRows && weaponPlan.CacheIndex && weaponPlan.ShowNum == null);
        Check("登记计划：怪物技能只登记委托 + 显示上限，不补表行 / 图标，号被原版占了不覆盖", monPlan.Delegates && !monPlan.TableRows && !monPlan.SkillInfo && !monPlan.Icon &&
              !monPlan.CacheIndex && monPlan.KeepVanilla && monPlan.ShowNum == MonsterSkillMath.ShowNum && MonsterSkillMath.ShowNum > 5);
        Check("显示上限：没有或更小就写，已经够大不动", MonsterSkillMath.ShowNumToWrite(null, 20) == 20 && MonsterSkillMath.ShowNumToWrite(5, 20) == 20 &&
              MonsterSkillMath.ShowNumToWrite(20, 20) == null && MonsterSkillMath.ShowNumToWrite(100, 20) == null);

        // ---- 表现步骤在哪些客户端执行 ----
        var fx = Step("effect");
        Check("怪物技能步骤：缺省每个客户端都执行；for=self 不执行（怪物没有自己的客户端）、others 执行",
              MonsterSkillMath.StepRuns(fx, false) && MonsterSkillMath.StepRuns(Step("telegraph"), false) && MonsterSkillMath.StepRuns(Step("monster_anim"), false) &&
              !MonsterSkillMath.StepRuns(Step("effect", ("for", "self")), false) && MonsterSkillMath.StepRuns(Step("sound", ("for", "others")), false));
        Check("怪物技能跳过本机英雄的 FOV / 武器 / 技能手 / 跳跃 / 顿帧步骤（camera_shake 改为 near，见契约测试）", Array.TrueForAll(new[] { "fov", "weapon_down", "weapon_up", "weapon_anim", "hand_anim", "jump", "hitstop" },
              d => !MonsterSkillMath.StepRuns(Step(d), false) && !MonsterSkillMath.StepRuns(Step(d, ("for", "all")), false)));
        Check("英雄技能的 for 规则不变", !SkillMath.StepRuns(fx, "active", false) && SkillMath.StepRuns(fx, "active", true) && SkillMath.StepRuns(fx, "shoot", false));

        // ---- 预警圈的时长与朝向 ----
        Check("预警圈时长：写了用写的；null 用 Timer 的等待；都没有 1 秒；夹到 [0.05, 30]", MonsterSkillMath.TelegraphTime(2, 1.2) == 2 && MonsterSkillMath.TelegraphTime(null, 1.2) == 1.2 &&
              MonsterSkillMath.TelegraphTime(null, null) == 1 && MonsterSkillMath.TelegraphTime(100, null) == 30 && MonsterSkillMath.TelegraphTime(0.001, null) == 0.05);
        Check("预警圈朝向：朝节点终点；终点太近或没有时用怪物朝向；都没有为 0",
              Near(MonsterSkillMath.Facing(0, 0, (0, 5), 1, 0), 0) && Near(MonsterSkillMath.Facing(1, 1, (6, 1), 0, 1), Math.PI / 2) &&
              Near(MonsterSkillMath.Facing(0, 0, (0.01, 0.02), 1, 0), Math.PI / 2) && Near(MonsterSkillMath.Facing(0, 0, null, 0, -1), Math.PI) &&
              MonsterSkillMath.Facing(0, 0, null, 0, 0) == 0);

        // ---- 预警圈几何 ----
        foreach (var (shape, f) in new[] { ("circle", 0.0), ("sector", 0.7), ("sector", -2.5), ("rect", 0.0), ("rect", 1.9) })
        {
            var g = TelegraphGeom.Build(shape, 4, 70, 6, 2, f, 24);
            var inside = true;
            for (var k = 0; k + 2 < g.Tris.Count; k += 3)
            {
                var (a, b, c) = (g.Verts[g.Tris[k]], g.Verts[g.Tris[k + 1]], g.Verts[g.Tris[k + 2]]);
                inside &= TelegraphGeom.Contains(shape, 4, 70, 6, 2, f, (a.X + b.X + c.X) / 3, (a.Z + b.Z + c.Z) / 3);
                inside &= TelegraphGeom.Contains(shape, 4, 70, 6, 2, f, a.X, a.Z) && TelegraphGeom.Contains(shape, 4, 70, 6, 2, f, b.X, b.Z);
            }

            var closed = g.Outline.Count > 2 && Near(g.Outline[0].X, g.Outline[^1].X) && Near(g.Outline[0].Z, g.Outline[^1].Z);
            Check($"几何 {shape} facing={f}：三角形都在形状里、轮廓闭合、三角形索引有效", inside && closed && g.Tris.Count % 3 == 0 && g.Tris.TrueForAll(t => t >= 0 && t < g.Verts.Count));
        }

        var circle = TelegraphGeom.Build("circle", 3, 0, 0, 0, 0, 40);
        Check("几何 circle：圆心 + 41 个圆周点、40 个三角形，圆周点都在半径上", circle.Verts.Count == 42 && circle.Tris.Count == 120 &&
              circle.Verts.GetRange(1, 41).TrueForAll(p => Near(Math.Sqrt(p.X * p.X + p.Z * p.Z), 3)));
        var rect = TelegraphGeom.Build("rect", 0, 0, 6, 2, Math.PI / 2, 8);
        Check("几何 rect：从原点沿朝向铺开（朝 +x 时远端在 x = 6，宽度方向是 z）", rect.Verts.Count == 4 && rect.Tris.Count == 6 &&
              rect.Verts.Exists(p => Near(p.X, 6) && Near(p.Z, -1)) && rect.Verts.Exists(p => Near(p.X, 6) && Near(p.Z, 1)) &&
              rect.Verts.Exists(p => Near(p.X, 0) && Near(p.Z, 1)) && !TelegraphGeom.Contains("rect", 0, 0, 6, 2, Math.PI / 2, -0.5, 0) &&
              TelegraphGeom.Contains("rect", 0, 0, 6, 2, Math.PI / 2, 5.9, 0.9));
        var sector = TelegraphGeom.Build("sector", 4, 90, 0, 0, 0, 16);
        Check("几何 sector：两条边在朝向 ±45°，身后不算", Near(sector.Verts[1].X, -4 * Math.Sin(Math.PI / 4)) && Near(sector.Verts[^1].X, 4 * Math.Sin(Math.PI / 4)) &&
              Near(sector.Verts[1].Z, 4 * Math.Cos(Math.PI / 4)) && TelegraphGeom.Contains("sector", 4, 90, 0, 0, 0, 0, 3.9) &&
              !TelegraphGeom.Contains("sector", 4, 90, 0, 0, 0, 0, -1) && !TelegraphGeom.Contains("sector", 4, 90, 0, 0, 0, 3, 1) && !TelegraphGeom.Contains("sector", 4, 90, 0, 0, 0, 0, 4.2));
        var full = TelegraphGeom.Build("sector", 2, 360, 0, 0, 1, 12);
        Check("几何：满 360° 的扇形按圆画", full.Verts.Count == 14 && TelegraphGeom.Contains("sector", 2, 360, 0, 0, 1, 0, -1.9));

        RunContract(newRoot);

        // ---- FightType 档位位（与逻辑层 _monster._tier_bits 同规则：写了 tier 就是那一档，分类位保留，怪物位带上）----
        Check("FightType：tier=elite 改成精英、normal 改成普通（首领也改，同逻辑层）、boss 改成首领、null 不改", MonsterFlags.ApplyTier(0x8001002, "elite") == 0x8002002 &&
              MonsterFlags.ApplyTier(0x8002002, "normal") == 0x8001002 && MonsterFlags.ApplyTier(0x8004000, "normal") == 0x8001000 &&
              MonsterFlags.ApplyTier(0x8001006, "boss") == 0x8004006 && MonsterFlags.ApplyTier(0x8001002, null) == 0x8001002 &&
              MonsterFlags.ApplyTier(0x1002, "elite") == 0x8002002 &&
              MonsterFlags.IsElite(134225920) && !MonsterFlags.IsElite(134221824) && MonsterFlags.ApplyTier(134234112, "elite") == 134225920);
        RunKind(newRoot);
        return failures;
    }

    static bool Near(double a, double b) => Math.Abs(a - b) < 1e-6;

    // ---- 自己的种类号（DataSID = sid）、档位、破绽（MonsterKind.cs，加载器 0.10.0）----
    static void RunKind(Func<string> newRoot)
    {
        var r = ScanWith(newRoot, "", @"{""sid"": 40101, ""data_sid"": 40101, ""name"": {}, ""skeleton"": 2101, ""tier"": ""boss"", ""flaw"": {""max_kill_line"": 3333, ""execute_immune"": true}},
            {""sid"": 40102, ""data_sid"": 40102, ""base"": 2101, ""name"": {}, ""tier"": null, ""flaw"": null}");
        var a = r.Ok ? r.Mods[0].Monsters[0] : null;
        var b = r.Ok ? r.Mods[0].Monsters[1] : null;
        Check("读 data_sid / tier / flaw", a != null && a.DataSid == 40101 && a.Tier == "boss" && a.Flaw is { MaxKillLine: 3333, ExecuteImmune: true } &&
              b != null && b.DataSid == 40102 && b.Tier == null && b.Flaw == null, r.Error);
        Check("行的破绽两项：声明了取声明、没声明 0 / 0（不沿用克隆来的原版种类的值）", MonsterKind.FlawFields(a?.Flaw) == (3333, 1) && MonsterKind.FlawFields(null) == (0, 0) &&
              MonsterKind.FlawFields(new MonsterFlawRow { MaxKillLine = 10000 }) == (10000, 0));
        Check("档位名与功能表 / 规格同一组", string.Join(",", Spec.MonsterKind.Tiers) == "normal,elite,boss" && Spec.MonsterKind.RatioMax == 10000);
        foreach (var (row, want) in new[]
                 {
                     (@"{""sid"": 40101, ""data_sid"": 2182, ""name"": {}, ""skeleton"": 2101}", "种类号 data_sid 应为 40101"),
                     (@"{""sid"": 40101, ""name"": {}, ""skeleton"": 2101, ""tier"": ""super""}", "tier 'super' 不认识"),
                     (@"{""sid"": 40101, ""name"": {}, ""skeleton"": 2101, ""tier"": 2}", "tier 必须是字符串"),
                     (@"{""sid"": 40101, ""name"": {}, ""skeleton"": 2101, ""flaw"": {""max_kill_line"": 12000, ""execute_immune"": false}}", "max_kill_line 必须是 0–10000"),
                     (@"{""sid"": 40101, ""name"": {}, ""skeleton"": 2101, ""flaw"": {""max_kill_line"": 5000}}", "flaw.execute_immune 缺失"),
                     (@"{""sid"": 40101, ""name"": {}, ""skeleton"": 2101, ""flaw"": {""max_kill_line"": 5000, ""execute_immune"": 1}}", "execute_immune 必须是 true / false"),
                     (@"{""sid"": 40101, ""name"": {}, ""skeleton"": 2101, ""flaw"": 3}", "flaw 必须是对象"),
                 })
        {
            var bad = ScanWith(newRoot, "", row);
            var err = !bad.Ok ? bad.Error : bad.Skipped.Count > 0 ? bad.Skipped[0].Error : "";       // 读不懂的字段：剔出这个 mod；核对不过：整套报错
            Check($"拒绝：{want}", err.Contains(want) && bad.Mods.Count == 0, err);
        }
    }
}
