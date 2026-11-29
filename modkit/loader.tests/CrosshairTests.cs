// 形态准星（@mode(crosshair=...)）的纯逻辑：解析与校验、分段数、每段填充、弧、反馈状态机（CrosshairModel.cs）。
using System;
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

        return failures;
    }
}
