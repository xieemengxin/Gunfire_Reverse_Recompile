// 形态准星（@mode(crosshair=...)）的纯逻辑：解析与校验、分段数、每段填充、弧、反馈状态机（CrosshairModel.cs）。
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using GFMod.Loader;

static class CrosshairTests
{
    static int failures;

    static void Check(string name, bool ok, string detail = "")
    {
        Console.WriteLine($"{(ok ? "ok  " : "FAIL")} 形态准星：{name} {(ok ? "" : detail)}");
        if (!ok) failures++;
    }

    static bool Near(double a, double b, double eps = 1e-6) => Math.Abs(a - b) < eps;

    static string Sk(int sid, string key, int charges = 1) =>
        $"{{\"sid\":{sid},\"key\":\"{key}\",\"name\":{{}},\"desc\":{{}},\"icon\":null,\"cooldown\":0.8,\"charges\":{charges},\"hold\":false,\"charge_time\":1.0,\"forbid_rule\":0,\"show\":{{}}," +
        "\"nodes\":[{\"index\":0,\"name\":\"W\",\"kind\":\"Timer\",\"params\":{\"time\":0.2},\"charge\":{},\"show\":{}}]}";

    static string ModeJ(string crosshair) =>
        "{\"id\":\"fist\",\"enter\":9090,\"exit_key\":\"F\",\"keys\":{\"Mouse0\":{\"skill\":9091,\"fallback\":\"swallow\"},\"Mouse1\":{\"skill\":9081,\"fallback\":\"swallow\"}}," +
        "\"forbid\":[\"fire\"],\"show\":{}" + (crosshair != null ? ",\"crosshair\":" + crosshair : "") + "}";

    static ScanResult Scan(Func<string> newRoot, string crosshair)
    {
        var d = Path.Combine(newRoot(), "a");
        Directory.CreateDirectory(Path.Combine(d, "logic"));
        File.WriteAllText(Path.Combine(d, "mod.json"), "{\"id\":\"a\",\"version\":\"1\",\"requires\":[],\"modules\":[\"m\"]}");
        File.WriteAllText(Path.Combine(d, "client.json"), $"{{\"skills\":[{Sk(9090, "X")},{Sk(9091, "Z", 4)},{Sk(9081, "V")}],\"modes\":[{ModeJ(crosshair)}]}}");
        File.WriteAllText(Path.Combine(d, "logic", "m.pyc"), "x");
        return ModScanner.Scan(Path.GetDirectoryName(d));
    }

    public static int Run(Func<string> newRoot)
    {
        failures = 0;

        // ---- 解析与校验 ----
        var r = Scan(newRoot, "{\"style\":\"ring\",\"skill\":9091,\"segments\":\"charges\",\"size\":24,\"gap\":10,\"color\":\"#FFF0C0\",\"empty\":\"shake\"}");
        var c = r.Ok ? r.Mods[0].ModeRows[0].Crosshair : null;
        Check("解析：样式 / 技能 / 跟随充能格数 / 数值 / 颜色，没写的取缺省", c != null && c.Style == "ring" && c.Skill == 9091 && c.Segments == 0 && Near(c.Size, 24) && Near(c.Gap, 10) &&
              c.Color == "#FFF0C0" && c.Empty == "shake" && Near(c.Thickness, 2) && Near(c.Dot, 3) && c.Hit && c.HitColor == "auto", r.Error);
        r = Scan(newRoot, null);
        Check("没写 crosshair：形态没有准星（原版准星照常）", r.Ok && r.Mods[0].ModeRows[0].Crosshair == null, r.Error);
        r = Scan(newRoot, "{\"style\":\"ring\",\"skill\":9091,\"segments\":3}");
        Check("固定格数", r.Ok && r.Mods[0].ModeRows[0].Crosshair.Segments == 3, r.Error);
        foreach (var (bad, why) in new[]
                 {
                     ("{\"style\":\"cross\",\"skill\":9091}", "style"),
                     ("{\"style\":\"ring\",\"skill\":9090}", "不在形态的按键表里"),
                     ("{\"style\":\"ring\",\"skill\":9091,\"segments\":0}", "segments"),
                     ("{\"style\":\"ring\",\"skill\":9091,\"segments\":13}", "segments"),
                     ("{\"style\":\"ring\",\"skill\":9091,\"segments\":\"ammo\"}", "segments"),
                     ("{\"style\":\"ring\",\"skill\":9091,\"size\":200}", "size"),
                     ("{\"style\":\"ring\",\"skill\":9091,\"gap\":\"wide\"}", "gap"),
                     ("{\"style\":\"ring\",\"skill\":9091,\"empty\":\"boom\"}", "empty"),
                     ("{\"style\":\"ring\",\"skill\":9091,\"color\":\"yellow\"}", "color"),
                     ("{\"style\":\"ring\",\"skill\":9091,\"warn_color\":\"auto\"}", "warn_color"),
                     ("{\"style\":\"ring\",\"skill\":9091,\"glow\":1}", "不认识的参数"),
                     ("[1]", "对象"),
                 })
        {
            r = Scan(newRoot, bad);
            Check("校验拒绝：" + bad, !r.Ok && r.Error.Contains(why), r.Error);
        }

        Check("颜色解析", CrosshairModel.TryColor("#FF8000", out var col) && Near(col.R, 1) && Near(col.G, 128 / 255.0, 1e-4) && Near(col.B, 0) && Near(col.A, 1) &&
                          CrosshairModel.TryColor("#00000080", out var col2) && Near(col2.A, 128 / 255.0, 1e-4) && !CrosshairModel.TryColor("#12345", out _) && !CrosshairModel.TryColor("red", out _));

        // ---- 分段数：跟随当前充能格数（觉醒 / 秘卷改了就变），或固定 ----
        var follow = new CrosshairSpec();
        var fixed3 = new CrosshairSpec { Segments = 3 };
        Check("分段数跟随充能格数并夹到 1..12", CrosshairModel.SegmentCount(follow, 4) == 4 && CrosshairModel.SegmentCount(follow, 7) == 7 && CrosshairModel.SegmentCount(follow, 0) == 1 &&
                                              CrosshairModel.SegmentCount(follow, 40) == CrosshairModel.MaxSegments && CrosshairModel.SegmentCount(fixed3, 4) == 3 && CrosshairModel.SegmentCount(fixed3, 1) == 3);

        // ---- 充能状态（与技能栏同一个算法）：4 格、每格 0.8 秒 ----
        var (l0, p0) = CrosshairModel.ChargeState(0, 0.8, 4);
        var (l1, p1) = CrosshairModel.ChargeState(0.6, 0.8, 4);          // 刚打了一发 0.2 秒
        var (l2, p2) = CrosshairModel.ChargeState(0.8 * 4, 0.8, 4);      // 四发全打空
        var (l3, p3) = CrosshairModel.ChargeState(0.8 * 2 + 0.2, 0.8, 4); // 剩 1 格，正在恢复的那格还差 0.2 秒
        Check("充能状态：满 / 打了一发 / 全空 / 剩一格", l0 == 4 && Near(p0, 1) && l1 == 3 && Near(p1, 0.25) && l2 == 0 && Near(p2, 0) && l3 == 1 && Near(p3, 0.75),
              $"{l0}/{p0} {l1}/{p1} {l2}/{p2} {l3}/{p3}");
        var (s0, sp0) = CrosshairModel.ChargeState(0, 5, 1);
        var (s1, sp1) = CrosshairModel.ChargeState(4, 5, 1);
        Check("单格技能：冷却剩余 / 总长", s0 == 1 && Near(sp0, 1) && s1 == 0 && Near(sp1, 0.2), $"{s0}/{sp0} {s1}/{sp1}");

        // ---- 每段填充 ----
        Check("外段：只表示整发——前 left 段满、其余全暗（不画恢复进度）", CrosshairModel.Fills(4, 4, 2, 0.4).SequenceEqual(new double[] { 1, 1, 0, 0 }));
        Check("外段：满仓全亮", CrosshairModel.Fills(4, 4, 4, 1).SequenceEqual(new double[] { 1, 1, 1, 1 }));
        Check("外段：打空全暗", CrosshairModel.Fills(4, 4, 0, 0.3).SequenceEqual(new double[] { 0, 0, 0, 0 }));
        Check("外段：固定 3 段、技能 5 格时多出来的不显示", CrosshairModel.Fills(3, 5, 4, 0.5).SequenceEqual(new double[] { 1, 1, 1 }) &&
                                                            CrosshairModel.Fills(3, 5, 2, 0.5).SequenceEqual(new double[] { 1, 1, 0 }));
        {
            // 实机第一轮：每格恢复 0.8 秒、最小间隔 0.33 秒连发——第二枪时上一格已恢复约七成，旧画法看起来"只少了 1/4"。
            // 现在按 ChargeState 模拟连发：外段数严格等于 left，每枪 left 减 1 时恰好一段由满变暗；进度弧在第 left 段、满仓时隐藏。不依赖每格恢复时间的具体数值。
            var ok = true;
            foreach (var per in new[] { 0.8, 2.5, 6.0 })
            {
                var remaining = 0.0;
                for (var shot = 0; shot < 4; shot++)
                {
                    if (shot > 0) remaining = Math.Max(0, remaining - 0.33);                 // 两枪之间（期间可能恢复满一格：那是整段点亮，另算）
                    var (lb, pb) = CrosshairModel.ChargeState(remaining, per, 4);
                    var before = CrosshairModel.Fills(4, 4, lb, pb);
                    remaining += per;                                                       // 开一枪：总剩余冷却 + 一格
                    var (left, progress) = CrosshairModel.ChargeState(remaining, per, 4);
                    var fills = CrosshairModel.Fills(4, 4, left, progress);
                    ok &= left == lb - 1 && fills.Count(x => x >= 1) == left && fills.All(x => x == 0 || x == 1);
                    ok &= Enumerable.Range(0, 4).Count(i => before[i] == 1 && fills[i] == 0) == 1 && Enumerable.Range(0, 4).All(i => fills[i] <= before[i]);
                    var (ri, rf) = CrosshairModel.Recharge(4, 4, left, progress);
                    ok &= ri == left && rf >= 0 && rf <= 1;
                }
            }

            Check("连发：每枪恰好整整暗掉一段、外段数 = left、进度弧在下一段（每格 0.8 / 2.5 / 6 秒都一样）", ok);
        }
        Check("进度弧：满仓隐藏、在第 left 段、段不显示时隐藏", CrosshairModel.Recharge(4, 4, 4, 1).Index == -1 &&
              CrosshairModel.Recharge(4, 4, 1, 0.6) == (1, 0.6) && CrosshairModel.Recharge(3, 5, 3, 0.5).Index == -1 &&
              CrosshairModel.Recharge(4, 4, 0, 1.7) == (0, 1.0));

        // ---- 弧：从正上方顺时针，段间留空隙；一段时整圈 ----
        var a0 = CrosshairModel.Arc(0, 4, 8);
        var a3 = CrosshairModel.Arc(3, 4, 8);
        var one = CrosshairModel.Arc(0, 1, 8);
        var tight = CrosshairModel.Arc(0, 12, 30);
        Check("弧：起点与跨度", Near(a0.Start, 4) && Near(a0.Span, 82) && Near(a3.Start, 274) && Near(a3.Span, 82) && Near(one.Start, 0) && Near(one.Span, 360) &&
                               Near(tight.Span, 30 - 30 * 0.6), $"{a0} {a3} {one} {tight}");

        // ---- 反馈状态机 ----
        var fx = new CrosshairFx { Recover = 0.2 };
        var idle = fx.Sample(0, "both");
        fx.Fire(1.0);
        var k0 = fx.Sample(1.0, "both").Spread;
        var k1 = fx.Sample(1.1, "both").Spread;
        var k2 = fx.Sample(1.25, "both").Spread;
        Check("开火：扩散踢一下、recover 秒内缓出收回", Near(idle.Spread, 0) && Near(k0, 1) && k1 > 0 && k1 < 0.5 && Near(k2, 0), $"{k0} {k1} {k2}");
        fx.Fire(2.0);
        fx.Fire(2.02);
        fx.Fire(2.04);
        fx.Fire(2.06);
        Check("连发：扩散叠加但有上限", fx.Sample(2.06, "both").Spread <= CrosshairFx.MaxKick + 1e-9 && fx.Sample(2.06, "both").Spread > 1.2);
        fx.Empty(3.0);
        var e0 = fx.Sample(3.01, "both");
        var eShake = fx.Sample(3.01, "shake");
        var eFlash = fx.Sample(3.01, "flash");
        var eNone = fx.Sample(3.01, "none");
        var eEnd = fx.Sample(3.0 + CrosshairFx.EmptyTime + 0.01, "both");
        Check("空仓：抖动与警示色按 empty 取舍、到时消失", Math.Abs(e0.ShakeX) > 0.1 && e0.Warn > 0.9 && Math.Abs(eShake.ShakeX) > 0.1 && Near(eShake.Warn, 0) &&
                                                      Near(eFlash.ShakeX, 0) && eFlash.Warn > 0.9 && Near(eNone.ShakeX, 0) && Near(eNone.Warn, 0) && Near(eEnd.ShakeX, 0) && Near(eEnd.Warn, 0),
              $"{e0.ShakeX} {e0.Warn}");
        fx.Hit(4.0);
        Check("命中：闪光从 1 衰减到 0", Near(fx.Sample(4.0, "both").Hit, 1) && fx.Sample(4.1, "both").Hit < 0.6 && Near(fx.Sample(4.0 + CrosshairFx.HitTime, "both").Hit, 0));
        fx.Gained(2, 5.0);
        Check("某格充满：这一格短暂提亮，别的格不受影响", Near(fx.Pop(2, 5.0), 1) && fx.Pop(2, 5.1) < 1 && Near(fx.Pop(2, 5.0 + CrosshairFx.PopTime), 0) && Near(fx.Pop(1, 5.0), 0));
        fx.Reset();
        Check("重置后没有残留反馈", Near(fx.Sample(5.0, "both").Spread, 0) && Near(fx.Pop(2, 5.0), 0) && Near(fx.Sample(4.05, "both").Hit, 0));

        States(newRoot);
        return failures;
    }

    // ---- 按技能状态切换：{"default": 常驻圆环, "while": {"<SID>:aim" | "<SID>:charge": value / progress}} ----

    const string Ring = "{\"style\":\"ring\",\"skill\":9091,\"segments\":\"charges\",\"size\":22.0,\"thickness\":2.0,\"gap\":10.0,\"dot\":3.0,\"outline\":1.0,\"spread\":6.0,\"recover\":0.16," +
                        "\"hit\":true,\"empty\":\"both\",\"color\":\"auto\",\"hit_color\":\"auto\",\"empty_color\":\"#FFFFFF38\",\"outline_color\":\"#000000A0\",\"warn_color\":\"#FF5040\"}";
    const string ValueSt = "{\"style\":\"value\",\"value\":\"slam_mult\",\"format\":\"{:.0f}\",\"scale\":100.0,\"font_size\":34.0,\"ticks\":5,\"base\":\"dim\",\"color\":\"#FF8A2A\"," +
                           "\"full_color\":\"#FFE2A0\",\"empty_color\":\"#FFFFFF38\",\"outline\":1.0,\"outline_color\":\"#000000A0\"}";
    const string ProgSt = "{\"style\":\"progress\",\"size\":30.0,\"thickness\":3.0,\"format\":\"{:.0f}\",\"scale\":1.0,\"font_size\":26.0,\"base\":\"dim\",\"color\":\"#FF8A2A\"," +
                          "\"full_color\":\"#FFE2A0\",\"empty_color\":\"#FFFFFF38\",\"outline\":1.0,\"outline_color\":\"#000000A0\"}";

    const string TimerNodes = "\"nodes\":[{\"index\":0,\"name\":\"W\",\"kind\":\"Timer\",\"params\":{\"time\":0.2},\"charge\":{},\"show\":{}}]";

    // 砸地的节点图（同示例拳师）：起跳 JumpAttack -> 扑向落点 JumpAttack（最后一个位移节点：它结束 = 落地）-> 落地冲击 DirectPos -> 收招 Timer
    const string SlamNodes = "\"nodes\":[{\"index\":0,\"name\":\"Hop\",\"kind\":\"JumpAttack\",\"params\":{\"toward\":\"mark\",\"time\":0.15},\"charge\":{},\"show\":{}}," +
                             "{\"index\":1,\"name\":\"Dive\",\"kind\":\"JumpAttack\",\"params\":{\"toward\":\"mark\",\"time\":0.6},\"charge\":{},\"show\":{}}," +
                             "{\"index\":2,\"name\":\"Impact\",\"kind\":\"DirectPos\",\"params\":{\"radius\":3.0},\"charge\":{},\"show\":{}}," +
                             "{\"index\":3,\"name\":\"Recover\",\"kind\":\"Timer\",\"params\":{\"time\":0.25},\"charge\":{},\"show\":{}}]";

    static string StateSkills() =>
        $"{Sk(9090, "X")},{Sk(9091, "Z", 4)}," +
        // 崩拳：hold=True（按住蓄力）；这里只有一个 Timer 节点（没有位移节点）
        Sk(9081, "V").Replace("\"hold\":false", "\"hold\":true") + "," +
        // 砸地：有 aim（按住瞄准）与仪表量 slam_mult（离地 0 -> 1 倍、5 米 -> 1.5 倍）
        Sk(9082, "B").Replace(TimerNodes, SlamNodes)
                     .Replace("\"forbid_rule\":0,\"show\":{}", "\"forbid_rule\":0,\"show\":{},\"aim\":{\"max_range\":25.0,\"shape\":\"cone\",\"line\":false}," +
                                                                "\"gauges\":{\"slam_mult\":{\"from\":\"height\",\"curve\":[[0.0,1.0],[5.0,1.5]]}}");

    static ScanResult ScanStates(Func<string> newRoot, string crosshair)
    {
        var d = Path.Combine(newRoot(), "a");
        Directory.CreateDirectory(Path.Combine(d, "logic"));
        File.WriteAllText(Path.Combine(d, "mod.json"), "{\"id\":\"a\",\"version\":\"1\",\"requires\":[],\"modules\":[\"m\"]}");
        var mode = "{\"id\":\"fist\",\"enter\":9090,\"exit_key\":\"F\",\"keys\":{\"Mouse0\":{\"skill\":9091,\"fallback\":\"swallow\"},\"Mouse1\":{\"skill\":9081,\"fallback\":\"swallow\"}," +
                   "\"E\":{\"skill\":9082,\"fallback\":\"swallow\"}},\"forbid\":[\"fire\"],\"show\":{},\"crosshair\":" + crosshair + "}";
        File.WriteAllText(Path.Combine(d, "client.json"), $"{{\"skills\":[{StateSkills()}],\"modes\":[{mode}]}}");
        File.WriteAllText(Path.Combine(d, "logic", "m.pyc"), "x");
        return ModScanner.Scan(Path.GetDirectoryName(d));
    }

    static string Both(string states) => "{\"default\":" + Ring + ",\"while\":{" + states + "}}";

    static string Until(string look, string until) => look.Replace("\"base\":\"dim\"", $"\"base\":\"dim\",\"until\":\"{until}\"");

    static void States(Func<string> newRoot)
    {
        var r = ScanStates(newRoot, Both($"\"9082:aim\":{ValueSt},\"9081:charge\":{ProgSt}"));
        var c = r.Ok ? r.Mods[0].ModeRows[0].Crosshair : null;
        Check("分状态：解析 default（常驻圆环）与 while 的两项", c != null && c.Style == "ring" && c.Skill == 9091 && c.While.Count == 2, r.Error);
        var sv = c?.While.Find(s => s.Key == "9082:aim");
        var sp = c?.While.Find(s => s.Key == "9081:charge");
        Check("分状态：value 项（技能 / 阶段 / 仪表量 / 格式 / 刻度 / 颜色）", sv != null && sv.Sid == 9082 && sv.Phase == "aim" && sv.Look.Style == "value" && sv.Look.Value == "slam_mult" &&
                                                                     sv.Look.Format == "{:.0f}" && Near(sv.Look.Scale, 100) && sv.Look.Ticks == 5 && sv.Look.Base == "dim" && sv.Look.Color == "#FF8A2A");
        Check("分状态：progress 项（缺省半径 30、线宽 3）", sp != null && sp.Sid == 9081 && sp.Phase == "charge" && sp.Look.Style == "progress" && Near(sp.Look.Size, 30) && Near(sp.Look.Thickness, 3) &&
                                                        sp.Look.Value == null && sp.Look.FullColor == "#FFE2A0");
        r = ScanStates(newRoot, Ring);
        Check("旧写法（单个圆环）照旧：没有按状态换上的", r.Ok && r.Mods[0].ModeRows[0].Crosshair.While.Count == 0 && r.Mods[0].ModeRows[0].Crosshair.Skill == 9091, r.Error);
        Check("until：没写是 release（松开即离开，原有行为）", sv?.Look.Until == "release" && sp?.Look.Until == "release");
        r = ScanStates(newRoot, Both($"\"9082:aim\":{Until(ValueSt, "land")},\"9081:charge\":{Until(ProgSt, "end")}"));
        Check("until：land（砸地有位移节点）/ end（任何技能）", r.Ok && r.Mods[0].ModeRows[0].Crosshair.While.Find(s => s.Key == "9082:aim").Look.Until == "land" &&
                                                           r.Mods[0].ModeRows[0].Crosshair.While.Find(s => s.Key == "9081:charge").Look.Until == "end", r.Error);
        Check("until 的取值与落地节点的种类（与 SDK 的 _CROSSHAIR_UNTILS / skillspec.DISPLACEMENT_KINDS 相同）",
              CrosshairModel.Untils.SequenceEqual(new[] { "release", "land", "end" }) && CrosshairModel.LandKinds.SequenceEqual(new[] { "WinkPos", "JumpAttack", "JumpCrash" }));

        foreach (var (bad, why) in new[]
                 {
                     (Both($"\"9082:hold\":{ValueSt}"), "<SID>:aim"),
                     (Both($"\"9083:aim\":{ValueSt}"), "不在形态的按键表里"),
                     (Both($"\"9081:aim\":{ProgSt}"), "没有 aim"),
                     (Both($"\"9082:charge\":{ProgSt}"), "按住蓄力"),
                     (Both($"\"9082:aim\":{ValueSt.Replace("slam_mult", "nope")}"), "没有仪表量 'nope'"),
                     (Both($"\"9082:aim\":{ValueSt.Replace("\"value\":\"slam_mult\",", "")}"), "必须写 value"),
                     (Both($"\"9082:aim\":{ValueSt.Replace("\"style\":\"value\"", "\"style\":\"ring\"")}"), "style"),
                     (Both($"\"9082:aim\":{ValueSt.Replace("\"ticks\":5", "\"ticks\":9")}"), "ticks"),
                     (Both($"\"9082:aim\":{ValueSt.Replace("\"scale\":100.0", "\"scale\":0")}"), "scale"),
                     (Both($"\"9082:aim\":{ValueSt.Replace("{:.0f}", "{:x}")}"), "format"),
                     (Both($"\"9082:aim\":{ValueSt.Replace("\"base\":\"dim\"", "\"base\":\"fade\"")}"), "base"),
                     (Both($"\"9082:aim\":{ValueSt.Replace("#FFE2A0", "gold")}"), "full_color"),
                     (Both($"\"9081:charge\":{ProgSt.Replace("\"size\":30.0", "\"ticks\":3")}"), "不认识的参数 'ticks'"),
                     (Both($"\"9082:aim\":{Until(ValueSt, "fly")}"), "until 'fly'"),
                     (Both($"\"9082:aim\":{ValueSt.Replace("\"base\":\"dim\"", "\"base\":\"dim\",\"until\":1")}"), "until 的类型不对"),
                     (Both($"\"9081:charge\":{Until(ProgSt, "land")}"), "没有位移节点"),
                     ("{\"while\":{}}", "必须有 default"),
                     ("{\"default\":" + Ring + ",\"extra\":1}", "default / while"),
                 })
        {
            r = ScanStates(newRoot, bad);
            Check("分状态校验拒绝：" + why, !r.Ok && r.Error.Contains(why), r.Error);
        }

        // ---- 选择：正在按住的技能 + 它的阶段（有 aim 的是 aim，hold=True 的是 charge）----
        var rows = ScanStates(newRoot, Both($"\"9082:aim\":{ValueSt},\"9081:charge\":{ProgSt}"));
        var skills = rows.Mods[0].Skills;
        var fist = skills.Find(k => k.Sid == 9081);
        var slam = skills.Find(k => k.Sid == 9082);
        var cannon = skills.Find(k => k.Sid == 9091);
        var xh = rows.Mods[0].ModeRows[0].Crosshair;
        Check("阶段：aim / charge / 按下就放的没有", CrosshairModel.PhaseOf(slam) == "aim" && CrosshairModel.PhaseOf(fist) == "charge" && CrosshairModel.PhaseOf(cannon) == null &&
                                                CrosshairModel.PhaseOf(null) == null);
        Check("选择：按住砸地 -> 倍率；按住崩拳 -> 蓄力进度；没按住 / 别的技能 -> 常驻圆环",
              CrosshairModel.Select(xh, 9082, "aim")?.Key == "9082:aim" && CrosshairModel.Select(xh, 9081, "charge")?.Key == "9081:charge" &&
              CrosshairModel.Select(xh, null, null) == null && CrosshairModel.Select(xh, 9091, null) == null && CrosshairModel.Select(xh, 9081, "aim") == null &&
              CrosshairModel.Select(new CrosshairSpec(), 9082, "aim") == null);
        {
            // 一次完整的按住砸地 -> 松开，再按住崩拳 -> 取消：每帧选到的状态，常驻圆环的不透明度；没有"一个都不显示"的帧
            var frames = new (int? Sid, SkillRow Row, string Want, double Alpha)[]
            {
                (null, null, null, 1), (9082, slam, "9082:aim", CrosshairModel.DimAlpha), (9082, slam, "9082:aim", CrosshairModel.DimAlpha), (null, null, null, 1),
                (9081, fist, "9081:charge", CrosshairModel.DimAlpha), (null, null, null, 1)
            };
            var ok = true;
            foreach (var (sid, row, want, alpha) in frames)
            {
                var st = CrosshairModel.Select(xh, sid, CrosshairModel.PhaseOf(row));
                ok &= st?.Key == want && Near(CrosshairModel.BaseAlpha(st?.Look), alpha) && (st != null || CrosshairModel.BaseAlpha(null) > 0);
            }

            Check("切换序列：按住换上、松开 / 取消回到常驻圆环；换上期间常驻圆环变淡（dim）而不消失", ok);
        }
        Check("常驻圆环的不透明度：keep / dim / hide", Near(CrosshairModel.BaseAlpha(new CrosshairSpec { Base = "keep" }), 1) &&
                                                     Near(CrosshairModel.BaseAlpha(new CrosshairSpec { Base = "dim" }), CrosshairModel.DimAlpha) &&
                                                     Near(CrosshairModel.BaseAlpha(new CrosshairSpec { Base = "hide" }), 0));

        // ---- 数值 -> 刻度：砸地倍率 1.0 -> 1.5 在仪表量范围里的位置，每边 5 个箭头由内向外点亮（与逻辑层同一条曲线） ----
        var g = slam.Gauges["slam_mult"];
        double T(double height) => GaugeMath.Normalized(g, GaugeMath.Curve(g.Curve, height));
        Check("刻度：地面全暗、2.5 米亮一半（第 3 个半亮）、5 米及以上全亮",
              CrosshairModel.TickFills(5, T(0)).All(x => x == 0) &&
              CrosshairModel.TickFills(5, T(2.5)).SequenceEqual(new[] { 1.0, 1.0, 0.5, 0, 0 }) &&
              CrosshairModel.TickFills(5, T(5)).All(x => x == 1) && CrosshairModel.TickFills(5, T(12)).All(x => x == 1));
        Check("刻度：每 0.1 倍点亮一个（1.3 倍 = 前 3 个）", CrosshairModel.TickFills(5, GaugeMath.Normalized(g, 1.3)).Select(x => Math.Round(x, 9)).SequenceEqual(new[] { 1.0, 1, 1, 0, 0 }) &&
                                                         CrosshairModel.TickFills(0, 0.5).Length == 0 && CrosshairModel.TickFills(3, -1).All(x => x == 0) && CrosshairModel.TickFills(3, 9).All(x => x == 1));

        // ---- 数字格式（Python 写法的子集）----
        // 与 Python 同一舍入（'{:.0f}'.format(112.5) == '112'、113.5 -> '114'、'{:.2f}'.format(1.125) == '1.12'）
        Check("格式：{:.0f} × 100 = 150；{:.2f}；{:d}；{} 去掉末尾的 0；前后的文字；五成双与 Python 一致",
              CrosshairModel.Format("{:.0f}", 1.5 * 100) == "150" && CrosshairModel.Format("{:.0f}", 1.125 * 100) == "112" && CrosshairModel.Format("{:.0f}", 113.5) == "114" &&
              CrosshairModel.Format("x{:.2f}%", 1.25) == "x1.25%" && CrosshairModel.Format("{:.2f}", 1.125) == "1.12" &&
              CrosshairModel.Format("{:d}", 112.5) == "112" && CrosshairModel.Format("{:d}", 140.2) == "140" && CrosshairModel.Format("{}", 1.5) == "1.5" && CrosshairModel.Format("{}", 2.0) == "2",
              CrosshairModel.Format("{:.0f}", 112.5));
        Check("格式校验：只能一个占位", CrosshairModel.FormatOk("{:.0f}") && CrosshairModel.FormatOk("{}") && CrosshairModel.FormatOk("{:d}倍") && !CrosshairModel.FormatOk("{:x}") &&
                                      !CrosshairModel.FormatOk("{}{}") && !CrosshairModel.FormatOk("150") && !CrosshairModel.FormatOk("{:.4f}") && !CrosshairModel.FormatOk(null));

        // ---- 到顶的提示：刚到顶闪一下、保持时脉动；掉下来再到顶再闪 ----
        var cue = new CrosshairCue();
        var c0 = cue.Sample(0.5, 0);
        var c1 = cue.Sample(1.0, 1.0);
        var c2 = cue.Sample(1.0, 1.0 + CrosshairCue.FlashTime / 2);
        var c3 = cue.Sample(1.0, 1.0 + CrosshairCue.FlashTime + 0.01);
        var c4 = cue.Sample(0.8, 2.0);
        var c5 = cue.Sample(1.0, 3.0);
        Check("到顶：未满无提示；刚满闪光 1、半程 0.5、过后 0；保持时脉动；掉下再满再闪一次",
              !c0.Full && c0.Flash == 0 && c1.Full && c1.Rose && Near(c1.Flash, 1) && !c2.Rose && Near(c2.Flash, 0.5) && Near(c3.Flash, 0) && c3.Full && c3.Pulse > 0 &&
              !c4.Full && c5.Rose && Near(c5.Flash, 1));
        cue.Reset();
        Check("到顶：重置后重新计（下一次按住）", cue.Sample(1.0, 9).Rose);
        {
            // 崩拳蓄满（charge_time 1 秒）：按住 0.5 秒进度一半、不闪；1 秒时闪；松开前一直脉动
            var held = new[] { 0.0, 0.5, 0.99, 1.0, 1.2, 1.5 };
            var cue2 = new CrosshairCue();
            var rises = held.Select(h => cue2.Sample(SkillMath.ChargeRatio(h, 1.0), h)).Count(s => s.Rose);
            Check("崩拳蓄力：进度 = 按住时长 / 蓄满时长，蓄满那一帧闪一次", rises == 1 && Near(SkillMath.ChargeRatio(0.5, 1.0), 0.5));
        }

        Keep(newRoot);
    }

    // ---- 松手后保持（until = land / end）：松开释放那一刻的数定格，空中一直显示，由本次施放的节点 / 结束事件决定何时离开 ----

    static string Desc(CrosshairChange ch) =>
        ch == null ? "-" : $"{(ch.Keep ? "keep" : "switch")}:{ch.Left?.Key ?? "base"}->{ch.Entered?.Key ?? "base"}:{ch.Why}{(ch.WasKept ? ":kept" : "")}";

    static void Keep(Func<string> newRoot)
    {
        var scan = ScanStates(newRoot, Both($"\"9082:aim\":{Until(ValueSt, "land")},\"9081:charge\":{Until(ProgSt, "end")}"));
        var xh = scan.Mods[0].ModeRows[0].Crosshair;
        var slam = scan.Mods[0].Skills.Find(k => k.Sid == 9082);
        var fist = scan.Mods[0].Skills.Find(k => k.Sid == 9081);
        var g = slam.Gauges["slam_mult"];
        Check("落地节点：最后一个位移节点（砸地：起跳 0、扑向落点 1 -> 1）；没有位移节点为 -1",
              CrosshairModel.LandNode(slam) == 1 && CrosshairModel.LandNode(fist) == -1 && CrosshairModel.LandNode(null) == -1);

        // 松开那一刻客户端预测的仪表量（SkillInput 在松开时算一次：gauge-predict at=release 日志与准星定格的是同一份）
        var release = new Dictionary<string, (double Value, double Input)> { ["slam_mult"] = (GaugeMath.Curve(g.Curve, 4.2), 4.2) };   // 1.42 倍

        {
            // 按住瞄准 -> 松开（定格）-> 起跳结束（还在空中）-> 扑向落点结束（落地）-> 离开
            var p = new CrosshairPicker();
            var log = new List<string>
            {
                Desc(p.Frame(xh, 9082, "aim", false)), Desc(p.Frame(xh, 9082, "aim", false)),
                Desc(p.Release(xh, slam, 0.3, release))
            };
            var run = new object();
            var bound = p.Cast(run, 9082);
            log.Add(Desc(p.Fired(9082, true)));
            var frozen = p.Kept && Near(p.KeptValue, 1.42) && Near(p.KeptInput, 4.2) && Near(p.KeptT, GaugeMath.Normalized(g, 1.42)) && p.Current?.Key == "9082:aim";
            log.Add(Desc(p.Frame(xh, null, null, false)));          // 松手后的帧：没有按住，仍保持
            log.Add(Desc(p.NodeEnd(new object(), 1)));              // 别的施放（旧的同号施放）的事件不影响
            log.Add(Desc(p.Finish(new object(), "end")));
            log.Add(Desc(p.NodeEnd(run, 0)));                       // 起跳结束：还在空中
            var still = p.Kept && Near(p.KeptValue, 1.42);
            log.Add(Desc(p.NodeEnd(run, 1)));                       // 扑向落点结束 = 落地
            log.Add(Desc(p.Frame(xh, null, null, false)));
            log.Add(Desc(p.Finish(run, "end")));                    // 落地后技能结束：已经离开了，不再有变化
            var want = "switch:base->9082:aim:hold,-,keep:9082:aim->9082:aim:release,-,-,-,-,-,switch:9082:aim->base:land:kept,-,-";
            Check("until=land：按住瞄准 -> 松开定格（数 = 松开那一刻的预测）-> 起跳结束仍保持 -> 扑向落点结束（落地）离开",
                  bound && frozen && still && string.Join(",", log) == want && p.Current == null && !p.Kept, string.Join(",", log));
        }
        {
            // 定格后不再随高度变化：之后每帧按住别的没有声明的技能 / 没按住都不改数
            var p = new CrosshairPicker();
            p.Frame(xh, 9082, "aim", false);
            p.Release(xh, slam, 0.3, new Dictionary<string, (double Value, double Input)> { ["slam_mult"] = (1.5, 6.1) });
            p.Cast("run", 9082);
            var changes = new[] { p.Frame(xh, null, null, false), p.Frame(xh, 9091, null, false), p.Frame(xh, null, null, false) };
            Check("定格：到顶（1.5 倍、t = 1）一直保持，按住没有声明的技能（手炮）不打断",
                  changes.All(x => x == null) && p.Kept && Near(p.KeptValue, 1.5) && Near(p.KeptT, 1) && p.Current?.Key == "9082:aim");
        }
        {
            // 打断 / 死亡 / 超时：离开
            string Leave(Func<CrosshairPicker, object, CrosshairChange> after)
            {
                var p = new CrosshairPicker();
                p.Frame(xh, 9082, "aim", false);
                p.Release(xh, slam, 0.3, release);
                var run = new object();
                p.Cast(run, 9082);
                p.NodeEnd(run, 0);
                var ch = after(p, run);
                return Desc(ch) + (p.Current == null && !p.Kept ? "" : ":still");
            }

            var halt = Leave((p, run) => p.Finish(run, "halt"));
            var interrupted = Leave((p, run) => p.Finish(run, "interrupted"));
            var dead = Leave((p, _) => p.Frame(xh, null, null, true));
            var timeout = Leave((p, run) => p.Finish(run, "timeout"));
            Check("空中被打断（halt / interrupted）-> why=halt；死亡 -> why=dead；超时 -> why=timeout",
                  halt == "switch:9082:aim->base:halt:kept" && interrupted == halt && dead == "switch:9082:aim->base:dead:kept" && timeout == "switch:9082:aim->base:timeout:kept",
                  $"{halt} {interrupted} {dead} {timeout}");
        }
        {
            // until=end：落地不离开，技能结束才离开（progress：定格的是松开那一刻的蓄力比例）
            var p = new CrosshairPicker();
            p.Frame(xh, 9081, "charge", false);
            var keep = Desc(p.Release(xh, fist, 0.62, new Dictionary<string, (double Value, double Input)>()));
            p.Cast("fist-run", 9081);
            var t = p.KeptT;
            var nodeEnd = Desc(p.NodeEnd("fist-run", 0));
            var end = Desc(p.Finish("fist-run", "end"));
            Check("until=end：节点结束不离开、技能结束离开（why=end）；progress 定格松开时的蓄力比例",
                  keep == "keep:9081:charge->9081:charge:release" && Near(t, 0.62) && double.IsNaN(p.KeptValue) && nodeEnd == "-" && end == "switch:9081:charge->base:end:kept", $"{keep} {t} {nodeEnd} {end}");
        }
        {
            // InitSkill 被拒（冷却 / 禁止）或没建起施放：不保持
            var p = new CrosshairPicker();
            p.Frame(xh, 9082, "aim", false);
            p.Release(xh, slam, 0.3, release);
            var refused = Desc(p.Fired(9082, false));
            var p2 = new CrosshairPicker();
            p2.Frame(xh, 9082, "aim", false);
            p2.Release(xh, slam, 0.3, release);
            var noRun = Desc(p2.Fired(9082, true));
            Check("松开后 InitSkill 被拒 -> why=refused；放出了但没建起施放 -> why=no-run", refused == "switch:9082:aim->base:refused:kept" && noRun == "switch:9082:aim->base:no-run:kept",
                  $"{refused} {noRun}");
        }
        {
            // 保持中又按住了有声明的技能：换上那一项（why=other-hold），之前那次施放的落地不再影响
            var p = new CrosshairPicker();
            p.Frame(xh, 9082, "aim", false);
            p.Release(xh, slam, 0.3, release);
            var run = new object();
            p.Cast(run, 9082);
            var other = Desc(p.Frame(xh, 9081, "charge", false));
            var land = Desc(p.NodeEnd(run, 1));
            var back = Desc(p.Frame(xh, null, null, false));
            // 同一个技能再按住（充能技能）：实时的那一项重新换上
            var p2 = new CrosshairPicker();
            p2.Frame(xh, 9082, "aim", false);
            p2.Release(xh, slam, 0.3, release);
            p2.Cast("r1", 9082);
            var again = Desc(p2.Frame(xh, 9082, "aim", false));
            Check("保持中按住别的有声明的技能 -> 换上（other-hold），旧施放落地不影响；同一技能再按住 -> 重新换上实时的",
                  other == "switch:9082:aim->9081:charge:other-hold:kept" && land == "-" && back == "switch:9081:charge->base:release" &&
                  again == "switch:9082:aim->9082:aim:hold:kept" && !p2.Kept, $"{other} {land} {back} {again}");
        }
        {
            // until 没写（release）：松开即离开，与原来一致；Reset（退出形态）清掉保持
            var plain = ScanStates(newRoot, Both($"\"9082:aim\":{ValueSt}")).Mods[0].ModeRows[0].Crosshair;
            var p = new CrosshairPicker();
            var seq = new[] { Desc(p.Frame(plain, 9082, "aim", false)), Desc(p.Release(plain, slam, 0.3, release)), Desc(p.Fired(9082, true)), Desc(p.Frame(plain, null, null, false)) };
            var p2 = new CrosshairPicker();
            p2.Frame(xh, 9082, "aim", false);
            p2.Release(xh, slam, 0.3, release);
            p2.Cast("r", 9082);
            p2.Reset();
            Check("until=release：松开即回到常驻（why=release）；Reset 清掉保持",
                  string.Join(",", seq) == "switch:base->9082:aim:hold,-,-,switch:9082:aim->base:release" && p2.Current == null && !p2.Kept && p2.NodeEnd("r", 1) == null,
                  string.Join(",", seq));
        }
        {
            // 没按住就松开（按下即放的技能、没有声明的阶段）：什么都不变
            var p = new CrosshairPicker();
            var cannon = scan.Mods[0].Skills.Find(k => k.Sid == 9091);
            Check("没有那一阶段的声明：松开不保持", p.Release(xh, cannon, 0, release) == null && p.Fired(9091, true) == null && p.Current == null);
        }
    }
}
