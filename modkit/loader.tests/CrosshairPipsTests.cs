// 形态准星的 pips 样式（中心点 + 正下方横杠上的一排充能段）：解析与校验（参数表 Spec.Crosshair，与 SDK 同一份）、版面纯函数（多分辨率、N = 1..8、弧、不超过屏幕的 25%）、
// 每段的填充（整发点亮、只有下一段画恢复进度、与每格恢复时间无关）、反馈状态机（开火收缩、恢复满闪光、空仓整条变红）、配色。
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using GFMod.Loader;

static class CrosshairPipsTests
{
    static int failures;

    static void Check(string name, bool ok, string detail = "")
    {
        Console.WriteLine($"{(ok ? "ok  " : "FAIL")} 形态准星 pips：{name} {(ok ? "" : detail)}");
        if (!ok) failures++;
    }

    static bool Near(double a, double b, double eps = 1e-6) => Math.Abs(a - b) < eps;

    static string Sk(int sid, string key, int charges = 1) =>
        $"{{\"sid\":{sid},\"key\":\"{key}\",\"name\":{{}},\"desc\":{{}},\"icon\":null,\"cooldown\":0.8,\"charges\":{charges},\"hold\":false,\"charge_time\":1.0,\"forbid_rule\":0,\"show\":{{}}," +
        "\"nodes\":[{\"index\":0,\"name\":\"W\",\"kind\":\"Timer\",\"params\":{\"time\":0.2},\"charge\":{},\"show\":{}}]}";

    static ScanResult Scan(Func<string> newRoot, string crosshair)
    {
        var d = Path.Combine(newRoot(), "a");
        Directory.CreateDirectory(Path.Combine(d, "logic"));
        File.WriteAllText(Path.Combine(d, "mod.json"), "{\"id\":\"a\",\"version\":\"1\",\"requires\":[],\"modules\":[\"m\"]}");
        var mode = "{\"id\":\"fist\",\"enter\":9090,\"exit_key\":\"F\",\"keys\":{\"Mouse0\":{\"skill\":9091,\"fallback\":\"swallow\"},\"Mouse1\":{\"skill\":9081,\"fallback\":\"swallow\"}}," +
                   "\"forbid\":[\"fire\"],\"show\":{},\"crosshair\":" + crosshair + "}";
        var hold = Sk(9081, "V").Replace("\"hold\":false", "\"hold\":true");
        File.WriteAllText(Path.Combine(d, "client.json"), $"{{\"skills\":[{Sk(9090, "X")},{Sk(9091, "Z", 4)},{hold}],\"modes\":[{mode}]}}");
        File.WriteAllText(Path.Combine(d, "logic", "m.pyc"), "x");
        return ModScanner.Scan(Path.GetDirectoryName(d));
    }

    // SDK 构建出的示例拳师准星（与 examples/build/example_brawler/client.json 同形）
    const string Brawler = "{\"style\":\"pips\",\"skill\":9091,\"segments\":\"charges\",\"dot\":{\"size\":6.0,\"outline\":1.0,\"color\":\"#3CD2FF\"}," +
                           "\"bar\":{\"length\":256.0,\"thickness\":2.0,\"offset\":70.0,\"end_dots\":5.0,\"color\":\"#BFEFFF73\"}," +
                           "\"pips\":{\"shape\":\"chevron\",\"width\":26.0,\"height\":10.0,\"spacing\":4.0,\"arc\":5.0,\"outline\":1.0,\"glow\":0.6,\"lit\":\"#3CD2FF\",\"dim\":\"#3CD2FF33\",\"recharge\":\"#3CD2FFA0\"}," +
                           "\"hit\":true,\"empty\":\"flash\",\"hit_color\":\"auto\",\"outline_color\":\"#000000A0\",\"warn_color\":\"#FF5040\"}";

    // 参数上限（含最多 8 段、弧 ±20）：任何分辨率都不能超过屏幕的 25%
    const string Max = "{\"style\":\"pips\",\"skill\":9091,\"segments\":8,\"dot\":{\"size\":16.0,\"outline\":3.0},\"bar\":{\"length\":270.0,\"thickness\":6.0,\"offset\":200.0,\"end_dots\":12.0}," +
                       "\"pips\":{\"width\":60.0,\"height\":30.0,\"spacing\":40.0,\"arc\":20.0,\"outline\":3.0,\"glow\":1.0}}";

    static readonly (double W, double H)[] Screens = { (1280, 720), (1920, 1080), (2560, 1440), (3440, 1440), (2560, 1080), (3840, 2160), (1280, 1024), (1024, 768) };

    static CrosshairSpec Parse(Func<string> newRoot, string json, out string error)
    {
        var r = Scan(newRoot, json);
        error = r.Error;
        return r.Ok ? r.Mods[0].ModeRows[0].Crosshair : null;
    }

    public static int Run(Func<string> newRoot)
    {
        failures = 0;
        ParseAndCheck(newRoot);
        Layout(newRoot);
        Fills();
        Feedback();
        Colors(newRoot);
        return failures;
    }

    // ---- 解析与校验：参数表来自 Spec.Crosshair（SDK 的 skillspec.PIPS_* 同一份）----

    static void ParseAndCheck(Func<string> newRoot)
    {
        var c = Parse(newRoot, Brawler, out var err);
        Check("解析：示例拳师的 pips 准星", c != null && c.IsPips && c.Style == "pips" && c.Skill == 9091 && c.Segments == 0 && c.PipShape == "chevron" &&
                                          Near(c.P("bar.length"), 256) && Near(c.P("bar.offset"), 70) && Near(c.P("pips.width"), 26) && Near(c.P("pips.height"), 10) &&
                                          Near(c.P("pips.arc"), 5) && c.PipColor["pips.lit"] == "#3CD2FF" && c.Empty == "flash" && c.Hit && c.HitColor == "auto", err);
        c = Parse(newRoot, "{\"style\":\"pips\",\"skill\":9091}", out err);
        Check("解析：只写样式与技能——其余全取规格的缺省值（亮青蓝、chevron、空仓 flash）", c != null && c.PipShape == CrosshairModel.PipShapes[0] && c.Empty == CrosshairModel.PipsEmpty &&
              c.Hit == CrosshairModel.PipsHit && CrosshairModel.PipParams.All(kv => Near(c.P(kv.Key), kv.Value.Default)) &&
              c.PipColor["pips.lit"] == CrosshairModel.PipColors["pips.lit"] && c.PipColor["pips.lit"] != "auto" && c.WarnColor == CrosshairModel.PipColors["warn_color"] &&
              c.OutlineColor == CrosshairModel.PipColors["outline_color"], err);
        c = Parse(newRoot, "{\"style\":\"pips\",\"skill\":9091,\"segments\":8,\"pips\":{\"lit\":\"auto\",\"dim\":\"auto\",\"shape\":\"rect\"},\"dot\":{\"color\":\"auto\"}}", out err);
        Check("解析：auto 颜色、固定 8 段、rect", c != null && c.Segments == 8 && c.PipColor["pips.lit"] == "auto" && c.PipColor["dot.color"] == "auto" && c.PipShape == "rect", err);
        Check("分段数：pips 最多 8 段（跟随充能格数时夹到 8）", c != null && CrosshairModel.SegmentCount(new CrosshairSpec { Style = "pips" }, 12) == CrosshairModel.PipsMaxSegments &&
                                                       CrosshairModel.SegmentCount(new CrosshairSpec { Style = "pips" }, 4) == 4 && CrosshairModel.SegmentCount(new CrosshairSpec(), 12) == 12);

        foreach (var (bad, why) in new[]
                 {
                     ("{\"style\":\"pips\",\"skill\":9091,\"segments\":9}", "segments"),
                     ("{\"style\":\"pips\",\"skill\":9091,\"segments\":0}", "segments"),
                     ("{\"style\":\"pips\",\"skill\":9090}", "不在形态的按键表里"),
                     ("{\"style\":\"pips\",\"skill\":9091,\"bar\":{\"length\":300}}", "bar.length"),
                     ("{\"style\":\"pips\",\"skill\":9091,\"bar\":{\"length\":true}}", "bar.length"),
                     ("{\"style\":\"pips\",\"skill\":9091,\"bar\":{\"len\":3}}", "'bar.len'"),
                     ("{\"style\":\"pips\",\"skill\":9091,\"bar\":[240]}", "bar 必须是对象"),
                     ("{\"style\":\"pips\",\"skill\":9091,\"bar\":{\"offset\":5}}", "bar.offset"),
                     ("{\"style\":\"pips\",\"skill\":9091,\"bar\":{\"color\":\"white\"}}", "bar.color"),
                     ("{\"style\":\"pips\",\"skill\":9091,\"dot\":{\"size\":-1}}", "dot.size"),
                     ("{\"style\":\"pips\",\"skill\":9091,\"dot\":{\"outline_color\":\"#000000\"}}", "'dot.outline_color'"),
                     ("{\"style\":\"pips\",\"skill\":9091,\"pips\":{\"shape\":\"star\"}}", "pips.shape"),
                     ("{\"style\":\"pips\",\"skill\":9091,\"pips\":{\"arc\":40}}", "pips.arc"),
                     ("{\"style\":\"pips\",\"skill\":9091,\"pips\":{\"glow\":2}}", "pips.glow"),
                     ("{\"style\":\"pips\",\"skill\":9091,\"pips\":{\"width\":0}}", "pips.width"),
                     ("{\"style\":\"pips\",\"skill\":9091,\"pips\":{\"lit\":\"cyan\"}}", "pips.lit"),
                     ("{\"style\":\"pips\",\"skill\":9091,\"size\":24}", "'size'"),
                     ("{\"style\":\"pips\",\"skill\":9091,\"spread\":5}", "'spread'"),
                     ("{\"style\":\"pips\",\"skill\":9091,\"warn_color\":\"auto\"}", "warn_color"),
                     ("{\"style\":\"pips\",\"skill\":9091,\"outline_color\":\"auto\"}", "outline_color"),
                     ("{\"style\":\"pips\",\"skill\":9091,\"empty\":\"boom\"}", "empty"),
                     ("{\"style\":\"pips\",\"skill\":9091,\"hit\":1}", "hit"),
                     ("{\"style\":\"cross\",\"skill\":9091}", "ring / pips"),
                 })
        {
            var r = Scan(newRoot, bad);
            Check("校验拒绝：" + bad, !r.Ok && r.Error.Contains(why), r.Error);
        }

        // 分状态写法：default 是 pips，while 的蓄力进度照旧叠在上面
        var split = "{\"default\":" + Brawler + ",\"while\":{\"9081:charge\":{\"style\":\"progress\",\"size\":30.0,\"thickness\":3.0,\"format\":\"{:.0f}\",\"scale\":1.0,\"font_size\":26.0," +
                    "\"base\":\"dim\",\"until\":\"release\",\"color\":\"#FF8A2A\",\"full_color\":\"#FFE2A0\",\"empty_color\":\"#FFFFFF38\",\"outline\":1.0,\"outline_color\":\"#000000A0\"}}}";
        c = Parse(newRoot, split, out err);
        Check("分状态：default = pips、while 照旧", c != null && c.IsPips && c.While.Count == 1 && c.While[0].Look.Style == "progress", err);
    }

    // ---- 版面（CrosshairLayout 的 pips 部分）：每段中心、弧、横杠两半、适配（不超过屏幕的 25%）、图层清单 ----

    static void Layout(Func<string> newRoot)
    {
        var c = Parse(newRoot, Brawler, out var err);
        var m = Parse(newRoot, Max, out var err2);
        Check("版面：示例与参数上限的声明解析成功", c != null && m != null, err + " " + err2);
        if (c == null || m == null) return;

        // 每段中心：间距 = 宽 + spacing，以中心对称；弧按抛物线（最中间比最外两段高 arc），最外两段压在横杠上
        var p = Enumerable.Range(0, 4).Select(i => CrosshairLayout.PipCenter(c, i, 4)).ToArray();
        Check("版面：4 段的横向位置 -45 / -15 / 15 / 45（宽 26 + 间距 4）", Near(p[0].X, -45) && Near(p[1].X, -15) && Near(p[2].X, 15) && Near(p[3].X, 45), string.Join(" ", p));
        Check("版面：最外两段在横杠上（y = -70），中间两段高 5 × (1 - 1/9)", Near(p[0].Y, -70) && Near(p[3].Y, -70) && Near(p[1].Y, -70 + 5 * (1 - 1.0 / 9)) && Near(p[2].Y, p[1].Y),
              string.Join(" ", p));
        var one = CrosshairLayout.PipCenter(c, 0, 1);
        var three = Enumerable.Range(0, 3).Select(i => CrosshairLayout.PipCenter(c, i, 3)).ToArray();
        Check("版面：1 段在正中、压在横杠上；3 段时中间那段最高（+arc）", Near(one.X, 0) && Near(one.Y, -70) && Near(three[1].X, 0) && Near(three[1].Y, -65) && Near(three[0].Y, -70));
        var ok = true;
        foreach (var arc in new[] { -20.0, -5, 0, 5, 20 })
        {
            var s = Parse(newRoot, Brawler.Replace("\"arc\":5.0", $"\"arc\":{arc:0.0}"), out _);
            for (var n = 1; n <= 8; n++)
            {
                var pts = Enumerable.Range(0, n).Select(i => CrosshairLayout.PipCenter(s, i, n)).ToArray();
                var plain = Enumerable.Range(0, n).Select(i => CrosshairLayout.PipCenter(c.With("pips.arc", 0), i, n)).ToArray();
                for (var i = 0; i < n; i++)
                {
                    var j = n - 1 - i;
                    ok &= Near(pts[i].X, -pts[j].X) && Near(pts[i].Y, pts[j].Y) && Near(pts[i].X, plain[i].X);      // 对称；弧只改高度
                    if (i > 0) ok &= Near(pts[i].X - pts[i - 1].X, 30);                                            // 间距不变
                    var lift = pts[i].Y + 70;
                    ok &= arc >= 0 ? lift >= -1e-9 && lift <= arc + 1e-9 : lift <= 1e-9 && lift >= arc - 1e-9;      // 在横杠与 arc 之间
                    if (n >= 3 && Math.Abs(pts[i].X) < Math.Abs(pts[0].X) - 1e-9) ok &= arc > 0 ? lift > 0 : arc < 0 ? lift < 0 : Near(lift, 0);
                }

                if (n >= 3) ok &= Near(pts[0].Y, -70) && Near(pts[n - 1].Y, -70);
            }
        }

        Check("版面：N = 1..8、弧 -20..20：左右对称、间距不变、弧只改高度、最外两段在横杠上、越靠中间越高（负 arc 越低）", ok);

        var bh = CrosshairLayout.BarHalf(c, 4);
        Check("版面：横杠两半从最外一段外沿 + 4 到端点（半长 128）", bh != null && Near(bh.Value.Inner, 4 * 13 + 3 * 2 + CrosshairLayout.BarGap) && Near(bh.Value.Outer, 128), $"{bh}");
        Check("版面：横杠比整排充能段还短 / 线宽 0 时不画横杠", CrosshairLayout.BarHalf(c.With("bar.length", 100), 4) == null && CrosshairLayout.BarHalf(c.With("bar.thickness", 0), 4) == null);
        var box = CrosshairLayout.PipBox(c);
        Check("版面：每段贴图 = 段 + 四周留白（柔光 + 抗锯齿）", Near(box.W, 26 + 2 * CrosshairLayout.PipPad) && Near(box.H, 10 + 2 * CrosshairLayout.PipPad));

        // 图层清单：Build 建出来的就是这些（名字、尺寸、位置）
        var plan = CrosshairLayout.Plan(c, 4);
        CrosshairLayer L(string path) => plan.Find(x => x.Path == path);
        Check("图层：4 段 × 五层（柔光 / 描边 / 底槽 / 亮段 / 恢复填充）+ 横杠两半（各带描边）+ 两端点（各带描边）",
              plan.Count(x => x.Path.StartsWith("base/strip/pip", StringComparison.Ordinal) && x.Kind == "image") == 4 * 5 &&
              plan.Count(x => x.Path.StartsWith("base/strip/bar", StringComparison.Ordinal)) == 4 && plan.Count(x => x.Path.StartsWith("base/strip/end", StringComparison.Ordinal)) == 4 &&
              L("base/strip/pip4") == null && L("base/ring") == null, string.Join(",", plan.Select(x => x.Path)));
        Check("图层：段的位置 = PipCenter、横杠在中心下方 70、端点在 ±128", Near(L("base/strip/pip0").X, -45) && Near(L("base/strip/pip1").Y, p[1].Y) &&
                                                                         Near(L("base/strip/bar1").Y, -70) && Near(L("base/strip/end0").X, -128) && Near(L("base/strip/end1").X, 128) &&
                                                                         Near(L("base/strip/bar1").W, bh.Value.Outer - bh.Value.Inner) && Near(L("base/strip/bar1").H, 2) &&
                                                                         Near(CrosshairLayout.Absolute(plan, L("base/strip/pip3/fill")).X, 45));
        var visible = plan.Where(x => x.Kind != "group" && CrosshairLayout.InitiallyVisible(plan, x)).Select(x => x.Path).ToList();
        Check("图层：建好时可见的只有横杠 / 端点 / 各段（柔光透明）/ 中心点；命中角标与切枪提示看不见",
              visible.All(x => x.StartsWith("base/strip/", StringComparison.Ordinal) || x.StartsWith("base/dot", StringComparison.Ordinal)) &&
              !visible.Any(x => x.EndsWith("/glow", StringComparison.Ordinal)) && visible.Contains("base/strip/pip0/track") && visible.Contains("base/dot"), string.Join(",", visible));
        Check("中心：值样式的数在中心点之上、箭头在之下，都不碰到横杠与充能段", CrosshairLayout.ValueTextY(c, new CrosshairSpec { FontSize = 34 }) - 17 > CrosshairLayout.CenterOuter(c) &&
                                                                    CrosshairLayout.TickY(c) > p[1].Y + 5 + CrosshairLayout.PipGlowPad && CrosshairLayout.CenterOuter(c) < 20 &&
                                                                    CrosshairLayout.ToastY(c) + CrosshairLayout.ToastH / 2 < -70 - 5);

        // 多分辨率 × N = 1..8 × 示例 / 参数上限 / 弧取负：适配后整个准星（中心点到横杠下沿、两端点之间）与每一层都不超过屏幕的 25%
        foreach (var (sw, sh) in Screens)
        {
            var limit = 0.25 * Math.Min(sw, sh);
            var worst = 0.0;
            var worstWhat = "";
            var fits = true;
            foreach (var (name, s) in new[] { ("示例", c), ("参数上限", m), ("弧 -20", m.With("pips.arc", -20)), ("横杠 0", m.With("bar.length", 0)) })
            for (var n = 1; n <= 8; n++)
            {
                var k = CrosshairLayout.PipsFit(s, n, sw, sh);
                fits &= k > 0 && k <= 1 && CrosshairLayout.Finite(k);
                var pl = CrosshairLayout.Plan(s, n, k);
                var (x0, y0, x1, y1) = CrosshairLayout.Bounds(pl, "base");
                var bw = CrosshairLayout.ScreenPx(x1 - x0, sw, sh);
                var bhh = CrosshairLayout.ScreenPx(y1 - y0, sw, sh);
                foreach (var (what, px) in new[] { ("宽", bw), ("高", bhh) })
                    if (px > worst)
                    {
                        worst = px;
                        worstWhat = $"{name} N={n} {what}";
                    }

                foreach (var l in pl.Where(x => x.Kind != "group"))
                    fits &= !UiOversize.Exceeds(CrosshairLayout.Extent(l.Kind, CrosshairLayout.ScreenPx(l.W, sw, sh), CrosshairLayout.ScreenPx(l.H, sw, sh)), sh);
            }

            Check($"适配 {sw}x{sh}：整个准星最大 {worst:0}px（{worstWhat}）≤ 屏幕的 25%（{limit:0}px），每层都不触发超尺寸兜底", fits && worst <= limit + 1e-6, $"{worstWhat}={worst:0}px");
        }

        var k1080 = CrosshairLayout.PipsFit(c, 4, 1920, 1080);
        var kUw = CrosshairLayout.PipsFit(c, 4, 3440, 1440);
        Check("适配：示例在 16:9（1080p / 1440p / 4K）不缩，在 21:9 缩小（横杠 256 单位在 3440x1440 上超过高度的 25%）",
              Near(k1080, 1) && Near(CrosshairLayout.PipsFit(c, 4, 2560, 1440), 1) && Near(CrosshairLayout.PipsFit(c, 4, 3840, 2160), 1) && kUw < 1 && kUw > 0.8, $"{k1080} {kUw}");
        Check("适配：结果只按屏幕尺寸算（同一屏幕同一个数），非有限的屏幕尺寸给 1", Near(CrosshairLayout.PipsFit(c, 4, 3440, 1440), kUw) && Near(CrosshairLayout.PipsFit(c, 4, double.NaN, 1080), 1) &&
                                                                    Near(CrosshairLayout.PipsFit(c, 4, 0, 0), 1));
        var planUw = CrosshairLayout.Plan(c, 4, kUw);
        Check("适配：缩小时尺寸与位置一起乘 k（段 26 × k、横杠 y = -70 × k）", Near(planUw.Find(x => x.Path == "base/strip/pip0").W, CrosshairLayout.PipBox(c).W * kUw) &&
                                                                     Near(planUw.Find(x => x.Path == "base/strip/bar0").Y, -70 * kUw) &&
                                                                     Near(planUw.Find(x => x.Path == "base/dot").W, plan.Find(x => x.Path == "base/dot").W));

        // 形状：顶点都在 宽 × 高 的框里；chevron 右尖左凹，slant 向右倾，rect 有圆角
        foreach (var shape in CrosshairModel.PipShapes)
        {
            var (pts, round) = CrosshairLayout.PipPolygon(shape, 26, 10);
            Check($"形状 {shape}：顶点在 26x10 的框里、左右都碰到框边", pts.Length >= 4 && pts.All(q => Math.Abs(q.X) <= 13 + 1e-9 && Math.Abs(q.Y) <= 5 + 1e-9) &&
                                                                 Near(pts.Max(q => q.X) + round, 13) && Near(pts.Min(q => q.X) - round, -13) && Near(pts.Max(q => q.Y) + round, 5));
        }

        var (chev, _) = CrosshairLayout.PipPolygon("chevron", 26, 10);
        var (slant, _) = CrosshairLayout.PipPolygon("slant", 26, 10);
        var (_, rr) = CrosshairLayout.PipPolygon("rect", 26, 10);
        Check("形状：chevron 的尖朝右（右端在中线）、左边内凹；slant 上边比下边靠右；rect 圆角",
              chev.Any(q => Near(q.X, 13) && Near(q.Y, 0)) && chev.Any(q => q.X > -13 && Near(q.Y, 0) && q.X < 0) &&
              slant.Where(q => q.Y > 0).Min(q => q.X) > slant.Where(q => q.Y < 0).Min(q => q.X) && rr > 0);
        Check("恢复填充：进度 0 -> 不显示，1 -> 整段（贴图四周留白按比例扣掉），单调", Near(CrosshairLayout.RechargeFill(c, 0), 0) &&
              Near(CrosshairLayout.RechargeFill(c, 1), (CrosshairLayout.PipPad + 26) / (26 + 2 * CrosshairLayout.PipPad)) &&
              CrosshairLayout.RechargeFill(c, 0.3) < CrosshairLayout.RechargeFill(c, 0.6) && Near(CrosshairLayout.RechargeFill(c, double.NaN), 0));
    }

    // ---- 每段的填充：整发点亮、只有下一段画恢复进度，只看剩几格与进度（与每格恢复时间无关）----

    static void Fills()
    {
        string D((double Lit, double Recharge)[] s) => string.Join(" ", s.Select(x => $"{x.Lit:0.##}/{x.Recharge:0.##}"));
        var half = CrosshairModel.PipStates(4, 4, 2, 0.4);
        Check("填充：剩 2 格——前两段亮、第 3 段画 40% 的恢复、第 4 段全暗", D(half) == "1/0 1/0 0/0.4 0/0", D(half));
        Check("填充：满仓全亮、没有恢复进度", D(CrosshairModel.PipStates(4, 4, 4, 1)) == "1/0 1/0 1/0 1/0");
        Check("填充：打空——全暗、第 1 段画恢复进度", D(CrosshairModel.PipStates(4, 4, 0, 0.7)) == "0/0.7 0/0 0/0 0/0");
        Check("填充：固定 3 段、技能 5 格——多出来的不显示，进度在第 left 段（没有就不画）", D(CrosshairModel.PipStates(3, 5, 2, 0.5)) == "1/0 1/0 0/0.5" &&
                                                                                       D(CrosshairModel.PipStates(3, 5, 4, 0.5)) == "1/0 1/0 1/0");
        Check("填充：进度夹到 0..1、NaN 当 0", D(CrosshairModel.PipStates(2, 2, 1, 1.7)) == "1/0 0/1" && D(CrosshairModel.PipStates(2, 2, 1, double.NaN)) == "1/0 0/0");

        var ok = true;
        var seqs = new List<string>();
        foreach (var per in new[] { 0.8, 2.5, 6.0 })
        {
            // 连发 4 枪，每枪之间隔每格冷却的 30%：外段数 = left、只有一段画进度、进度只取决于"这一格恢复了几成"
            var remaining = 0.0;
            var seq = new List<string>();
            for (var shot = 0; shot < 4; shot++)
            {
                if (shot > 0) remaining = Math.Max(0, remaining - per * 0.3);
                remaining += per;
                var (left, progress) = CrosshairModel.ChargeState(remaining, per, 4);
                var st = CrosshairModel.PipStates(4, 4, left, progress);
                ok &= st.Count(x => x.Lit >= 1) == left && st.Count(x => x.Recharge > 0) <= 1 && st.All(x => x.Lit == 0 || x.Lit == 1) &&
                      (left >= 4 || st[left].Recharge == progress || (progress <= 0 && st[left].Recharge == 0));
                seq.Add(D(st));
            }

            seqs.Add(string.Join(" | ", seq));
        }

        Check("填充：每格恢复 0.8 / 2.5 / 6 秒，按同样的比例连发，显示完全相同", ok && seqs.Distinct().Count() == 1, string.Join(" || ", seqs));
    }

    // ---- 反馈状态机：开火（最右边那个亮段收缩着暗掉）、恢复满一格（闪一下）、空仓（整条闪红）、命中不变 ----

    static void Feedback()
    {
        var fx = new CrosshairFx();
        var first = fx.Charges(4, 4, 4, 0.0);
        var fire = fx.Charges(3, 4, 4, 1.0);
        Check("开火：剩余从 4 变 3——最右边那个亮段（第 4 段）收缩暗掉；第一次读数不算变化", first.Lost.Count == 0 && first.Gained.Count == 0 && fire.Lost.SequenceEqual(new[] { 3 }) &&
                                                                         fire.Gained.Count == 0, $"{string.Join(",", fire.Lost)}");
        var t = CrosshairFx.ShrinkTime;
        var v0 = CrosshairModel.PipVisuals(4, 4, 3, 0.0, fx, 1.0);
        var vMid = CrosshairModel.PipVisuals(4, 4, 3, 0.05, fx, 1.0 + t / 2);
        var vEnd = CrosshairModel.PipVisuals(4, 4, 3, 0.1, fx, 1.0 + t + 0.001);
        Check("开火：那一段刚开始时还亮着、不缩；半程缩到最小（1 - 深度）、亮度淡到 1/4；脉冲结束后全暗、原大",
              Near(v0[3].Lit, 1) && Near(v0[3].Scale, 1) && Near(vMid[3].Scale, 1 - CrosshairFx.ShrinkDepth, 1e-6) && Near(vMid[3].Lit, 0.25, 1e-6) &&
              Near(vEnd[3].Lit, 0) && Near(vEnd[3].Scale, 1) && vMid.Take(3).All(x => Near(x.Scale, 1) && Near(x.Lit, 1)),
              $"{v0[3].Lit}/{v0[3].Scale} {vMid[3].Lit}/{vMid[3].Scale} {vEnd[3].Lit}/{vEnd[3].Scale}");
        Check("开火：暗掉的那一段同时开始画恢复进度（下一段就是它）", Near(vEnd[3].Recharge, 0.1) && vEnd.Take(3).All(x => Near(x.Recharge, 0)));
        var two = fx.Charges(1, 4, 4, 1.05);
        Check("连发：一次掉两格——两段都收缩（第 2、3 段）", two.Lost.SequenceEqual(new[] { 1, 2 }) && fx.Shrink(1, 1.1).Pulse > 0 && fx.Shrink(2, 1.1).Pulse > 0);

        var gain = fx.Charges(2, 4, 4, 2.0);
        var g0 = CrosshairModel.PipVisuals(4, 4, 2, 0.0, fx, 2.0);
        var gEnd = CrosshairModel.PipVisuals(4, 4, 2, 0.0, fx, 2.0 + CrosshairFx.PopTime + 0.001);
        Check("恢复满一格：那一段（第 2 段）点亮时闪一下（泛白、略放大），PopTime 秒后恢复常态", gain.Gained.SequenceEqual(new[] { 1 }) && gain.Lost.Count == 0 &&
                                                                          Near(g0[1].Flash, 1) && g0[1].Scale > 1 && Near(g0[1].Lit, 1) && Near(gEnd[1].Flash, 0) && Near(gEnd[1].Scale, 1));
        var quick = new CrosshairFx();
        quick.Charges(4, 4, 4, 0);
        quick.Charges(3, 4, 4, 1.0);
        var shrinking = quick.Shrink(3, 1.05).Pulse > 0;
        quick.Charges(4, 4, 4, 1.06);              // 收缩还没放完就恢复满了（预测的冷却被服务器纠正等）
        Check("点亮会取消同一段还没放完的收缩，改为闪光", shrinking && Near(quick.Shrink(3, 1.07).Pulse, 0) && Near(quick.Shrink(3, 1.07).Fade, 0) && quick.Pop(3, 1.07) > 0);
        var maxUp = fx.Charges(2, 5, 4, 3.0);
        Check("格数上限变了（觉醒加格）：不算开火也不算恢复", maxUp.Lost.Count == 0 && maxUp.Gained.Count == 0);
        Check("时间倒退 / NaN：脉冲给 0、不出 NaN", Near(fx.Shrink(2, 0.5).Pulse, 0) && Near(fx.Shrink(2, double.NaN).Pulse, 0) &&
                                               CrosshairModel.PipVisuals(4, 4, 2, 0.5, fx, double.NaN).All(x => CrosshairLayout.Finite(x.Scale) && CrosshairLayout.Finite(x.Lit)));

        // 空仓：沿用 empty 的反馈（pips 缺省 flash：整条闪红，不抖动）
        var e = new CrosshairFx();
        e.Empty(5.0);
        var w0 = e.Sample(5.01, CrosshairModel.PipsEmpty);
        var w1 = e.Sample(5.0 + CrosshairFx.EmptyTime + 0.01, CrosshairModel.PipsEmpty);
        Check("空仓：pips 缺省 flash——警示色从 1 退到 0、不抖动", w0.Warn > 0.9 && Near(w0.ShakeX, 0) && Near(w1.Warn, 0));
        var pal = CrosshairModel.ResolvePips(new CrosshairSpec { Style = "pips" }.WithDefaults(), (1, 1, 1), (1, 0, 0));
        var warn = CrosshairModel.TryColor(CrosshairModel.PipColors["warn_color"], out var wc) ? wc : default;
        var bar = CrosshairModel.PaintBar(pal, 1);
        var dimPaint = CrosshairModel.PaintPip(pal, new PipVisual { Lit = 0, Scale = 1 }, 1, 0.6);
        var litPaint = CrosshairModel.PaintPip(pal, new PipVisual { Lit = 1, Scale = 1 }, 1, 0.6);
        Check("空仓：整条变红——横杠 / 端点、暗段、亮段都换成警示色", Near(bar.R, wc.R, 1e-4) && Near(bar.G, wc.G, 1e-4) && Near(bar.B, wc.B, 1e-4) && bar.A >= pal.Bar.A &&
                                                                 Near(dimPaint.Track.R, wc.R, 1e-4) && Near(dimPaint.Track.G, wc.G, 1e-4) && litPaint.Fill.R > 0.8 && litPaint.Fill.G < 0.5);
        var calm = CrosshairModel.PaintPip(pal, new PipVisual { Lit = 0, Scale = 1 }, 0, 0.6);
        var calmLit = CrosshairModel.PaintPip(pal, new PipVisual { Lit = 1, Scale = 1 }, 0, 0.6);
        var flash = CrosshairModel.PaintPip(pal, new PipVisual { Lit = 1, Scale = 1.1, Flash = 1 }, 0, 0.6);
        Check("配色：暗段只显示底槽（亮段与柔光透明）；亮段 = lit、柔光 = glow × 0.55；闪光时泛白", Near(calm.Fill.A, 0) && Near(calm.Glow.A, 0) && Near(calm.Track.A, pal.Dim.A) &&
                                                                                    Near(calmLit.Fill.R, pal.Lit.R) && Near(calmLit.Fill.A, pal.Lit.A) && Near(calmLit.Glow.A, 0.6 * CrosshairModel.PipGlowAlpha) &&
                                                                                    flash.Fill.R > calmLit.Fill.R && flash.Glow.A > calmLit.Glow.A);
        Check("配色：glow = 0 时没有柔光", Near(CrosshairModel.PaintPip(pal, new PipVisual { Lit = 1, Scale = 1, Flash = 1 }, 0, 0).Glow.A, 0));

        // 帧率：按绝对时间算，480 帧与 30 帧在同一时刻同一个值
        var a = new CrosshairFx();
        var b = new CrosshairFx();
        a.Charges(4, 4, 4, 0);
        b.Charges(4, 4, 4, 0);
        a.Charges(3, 4, 4, 1.0);
        b.Charges(3, 4, 4, 1.0);
        var same = true;
        for (var k = 0; k < 16 * 12; k++)
        {
            var now = 1.0 + k / 480.0;
            var va = CrosshairModel.PipVisuals(4, 4, 3, 0, a, now);
            if (k % 16 != 0) continue;
            var vb = CrosshairModel.PipVisuals(4, 4, 3, 0, b, now);
            same &= Near(va[3].Scale, vb[3].Scale) && Near(va[3].Lit, vb[3].Lit);
        }

        Check("帧率：收缩脉冲 480 帧与 30 帧在同一时刻相同", same);
    }

    // ---- 配色：auto = 原版准星颜色，不透明度沿用缺省值的 ----

    static void Colors(Func<string> newRoot)
    {
        var c = Parse(newRoot, "{\"style\":\"pips\",\"skill\":9091,\"pips\":{\"lit\":\"auto\",\"dim\":\"auto\",\"recharge\":\"#FFFFFF80\"},\"dot\":{\"color\":\"auto\"},\"hit_color\":\"#00FF00\"}", out var err);
        Check("配色：解析", c != null, err);
        if (c == null) return;
        var pal = CrosshairModel.ResolvePips(c, (0.2, 1.0, 0.3), (1, 0, 0));
        CrosshairModel.TryColor(CrosshairModel.PipColors["pips.dim"], out var dimDefault);
        Check("配色：auto -> 原版准星颜色（RGB），不透明度沿用缺省值的（dim 0x33）", Near(pal.Lit.R, 0.2) && Near(pal.Lit.G, 1) && Near(pal.Lit.A, 1) &&
                                                                         Near(pal.Dim.G, 1) && Near(pal.Dim.A, dimDefault.A, 1e-4) && Near(pal.Dot.B, 0.3));
        Check("配色：写死的颜色照写（recharge #FFFFFF80、hit_color #00FF00）", Near(pal.Recharge.R, 1) && Near(pal.Recharge.A, 128 / 255.0, 1e-4) && Near(pal.Hit.G, 1) && Near(pal.Hit.R, 0));
        var d = CrosshairModel.ResolvePips(Parse(newRoot, "{\"style\":\"pips\",\"skill\":9091}", out _), (0, 0, 0), (1, 0, 0));
        Check("配色：缺省是亮青蓝（不看原版准星颜色），hit_color 缺省 auto = 原版命中颜色", d.Lit.B > 0.95 && d.Lit.G > 0.7 && d.Lit.R < 0.3 && Near(d.Hit.R, 1) && Near(d.Hit.G, 0));
    }
}
