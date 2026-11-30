// 形态准星的 pips 样式（@mode(crosshair={"style": "pips", ...})）的画法：中心点（与 ring 同一套：中心点、命中角标、空仓抖动在 ModCrosshair.TickCenter）
// + 正下方 bar.offset 处一条细横杠（左右两半、两端各一个小圆点）+ 横杠中间并排 N 段（每段 = 绑定技能的一格充能）。
// 版面全由纯函数给出（CrosshairLayout.Plan / PipCenter / PipsFit，loader.tests 按多分辨率、N = 1..8 核对）：这里按 Plan 的路径、尺寸、位置建节点，
// 分辨率变了按新的适配系数（PipsFit：整个准星不超过屏幕较短边的 25%）重新摆。每段五层：柔光、描边、底槽（dim）、亮段（lit）、恢复填充（recharge，Filled / Horizontal 从左往右）。
// 每帧的样子与颜色也由纯函数算（CrosshairModel.PipVisuals / PaintPip / PaintBar）：整发点亮、只有下一段画恢复进度；用掉一格 -> 那一段收缩着暗掉，
// 充满一格 -> 那一段闪一下；空仓按键 -> 整条（横杠、端点、各段）闪警示色。贴图全部运行时生成（按形状的有符号距离画，4 倍采样），不用资源。
using System;
using System.Collections.Generic;
using System.Globalization;
using Il2CppInterop.Runtime.InteropTypes.Arrays;
using UnityEngine;
using UnityEngine.UI;

namespace GFMod.Loader;

static partial class ModCrosshair
{
    sealed class PipView
    {
        public RectTransform Root;
        public Image Glow, Outline, Track, Fill, Recharge;
    }

    static readonly List<PipView> pipViews = new();
    static readonly Dictionary<string, RectTransform> pipNodes = new(StringComparer.Ordinal);   // Plan 的路径 -> 节点（分辨率变了按新 Plan 重摆）
    static readonly List<Image> stripBars = new(), stripEdges = new();                          // 横杠两半与两端点（同一个颜色）、它们的描边
    static RectTransform strip;
    static Sprite pipBody, pipEdge, pipGlow, stripBar, stripBarEdge, endDisc, endDiscEdge;
    static PipPalette pal;
    static double pipFit = 1;
    static int pipFitW = -1, pipFitH = -1;

    static Color C(Rgba c) => new((float)c.R, (float)c.G, (float)c.B, (float)c.A);

    /// <summary>pips 的配色：auto 换成原版准星 / 命中颜色（不透明度沿用缺省值的）；中心点与命中角标共用的 colLit / colHit / colTrack / colOutline / colWarn 跟着设。</summary>
    static void ReadPipColors(Color vanilla, Color vanillaHit)
    {
        pal = CrosshairModel.ResolvePips(spec, (vanilla.r, vanilla.g, vanilla.b), (vanillaHit.r, vanillaHit.g, vanillaHit.b));
        colLit = C(pal.Dot);
        colHit = C(pal.Hit);
        colTrack = C(pal.Dim);
        colOutline = C(pal.Outline);
        colWarn = C(pal.Warn);
    }

    /// <summary>日志 crosshair built 里 pips 的参数。</summary>
    static string PipsDescribe(CrosshairSpec s)
    {
        string N(string key) => s.P(key).ToString("0.##", CultureInfo.InvariantCulture);
        return $"dot={N("dot.size")}/{N("dot.outline")} bar={N("bar.length")}x{N("bar.thickness")}@{N("bar.offset")} ends={N("bar.end_dots")} shape={s.PipShape} " +
               $"pip={N("pips.width")}x{N("pips.height")} spacing={N("pips.spacing")} arc={N("pips.arc")} outline={N("pips.outline")} glow={N("pips.glow")} " +
               $"lit={s.PipColor["pips.lit"]} dim={s.PipColor["pips.dim"]} recharge={s.PipColor["pips.recharge"]} bar_color={s.PipColor["bar.color"]} dot_color={s.PipColor["dot.color"]} " +
               $"hit={s.Hit} empty={s.Empty} hit_color={s.HitColor} warn={s.WarnColor}";
    }

    // ---- 构建 ----

    /// <summary>Build 里调：建横杠与各段的容器、生成每段的三张贴图（本体 / 描边 / 柔光，形状与大小只取决于声明）。横杠与各段在第一帧按分段数建（BuildPipsSegments）。</summary>
    static void BuildPipsBase()
    {
        strip = UiKit.NewRect(basis, "strip", new Vector2(10, 10), Vector2.zero);
        pipViews.Clear();
        pipNodes.Clear();
        stripBars.Clear();
        stripEdges.Clear();
        pipFitW = pipFitH = -1;
        var poly = CrosshairLayout.PipPolygon(spec.PipShape, spec.P("pips.width"), spec.P("pips.height"));
        var (bw, bh) = CrosshairLayout.PipBox(spec);
        var o = spec.P("pips.outline");
        pipBody = ShapeSprite(poly, bw, bh, 0, false);
        pipEdge = o > 0 ? ShapeSprite(poly, bw, bh, o, false) : null;
        pipGlow = ShapeSprite(poly, bw, bh, CrosshairLayout.PipGlowPad, true);
        var eh = (float)CrosshairLayout.EndHalf(spec);
        var d = (float)spec.P("bar.end_dots");
        endDisc = d > 0 ? RingSprite(-1, d / 2, eh) : null;
        endDiscEdge = d > 0 && o > 0 ? RingSprite(-1, d / 2 + (float)o, eh) : null;
    }

    /// <summary>按分段数 n 与适配系数 k 建横杠与各段：节点与 CrosshairLayout.Plan 的 base/strip/… 一一对应（名字、尺寸、位置）。</summary>
    static void BuildPipsSegments(int n, double k)
    {
        UiKit.Clear(strip);
        pipViews.Clear();
        pipNodes.Clear();
        stripBars.Clear();
        stripEdges.Clear();
        var o = spec.P("pips.outline");
        var bar = CrosshairLayout.BarHalf(spec, n);
        if (bar != null)
        {
            // 横杠的一半：圆头的细杠，贴图就是它本身的大小（描边那张大一圈）
            var len = bar.Value.Outer - bar.Value.Inner;
            var t = spec.P("bar.thickness");
            stripBar = ShapeSprite(Capsule(len, t), len, t, 0, false);
            stripBarEdge = o > 0 ? ShapeSprite(Capsule(len + 2 * o, t + 2 * o), len + 2 * o, t + 2 * o, 0, false) : null;
        }

        foreach (var l in CrosshairLayout.Plan(spec, n, k))
        {
            if (!l.Path.StartsWith("base/strip/", StringComparison.Ordinal)) continue;
            var rel = l.Path.Substring("base/strip/".Length);
            var slash = rel.IndexOf('/');
            var parent = slash < 0 ? strip : pipNodes.TryGetValue(l.Path.Substring(0, l.Path.LastIndexOf('/')), out var pp) ? pp : null;
            if (parent == null) continue;
            var name = slash < 0 ? rel : rel.Substring(slash + 1);
            var size = new Vector2((float)l.W, (float)l.H);
            var pos = new Vector2((float)l.X, (float)l.Y);
            if (l.Kind == "group")
            {
                var g = UiKit.NewRect(parent, name, size, pos);
                pipNodes[l.Path] = g;
                pipViews.Add(new PipView { Root = g });
                continue;
            }

            Sprite sprite;
            if (name.StartsWith("bar_edge", StringComparison.Ordinal)) sprite = stripBarEdge;
            else if (name.StartsWith("bar", StringComparison.Ordinal)) sprite = stripBar;
            else if (name.StartsWith("end_edge", StringComparison.Ordinal)) sprite = endDiscEdge;
            else if (name.StartsWith("end", StringComparison.Ordinal)) sprite = endDisc;
            else if (name == "glow") sprite = pipGlow;
            else if (name == "outline") sprite = pipEdge;
            else sprite = pipBody;
            var img = UiKit.NewImage(parent, name, sprite, new Color(1, 1, 1, (float)l.Alpha), size, pos);
            pipNodes[l.Path] = img.rectTransform;
            if (slash < 0)
            {
                if (name.Contains("edge")) stripEdges.Add(img);
                else stripBars.Add(img);
                continue;
            }

            var v = pipViews[pipViews.Count - 1];
            switch (name)
            {
                case "glow": v.Glow = img; break;
                case "outline": v.Outline = img; break;
                case "track": v.Track = img; break;
                case "fill": v.Fill = img; break;
                case "recharge":
                    img.type = Image.Type.Filled;
                    img.fillMethod = Image.FillMethod.Horizontal;
                    img.fillOrigin = 0;                // Horizontal：0 左 -> 从左往右填
                    img.fillAmount = 0f;
                    v.Recharge = img;
                    break;
            }
        }

        builtN = n;
        builtFrame = Time.frameCount;
        layoutWhy ??= "segments";
    }

    /// <summary>分辨率变了：按新的适配系数重摆横杠与各段（尺寸、位置都取 Plan 的数），不重建。</summary>
    static void ApplyPipsGeometry(int n, double k)
    {
        foreach (var l in CrosshairLayout.Plan(spec, n, k))
        {
            if (!pipNodes.TryGetValue(l.Path, out var rt) || rt == null) continue;
            rt.sizeDelta = new Vector2((float)l.W, (float)l.H);
            rt.anchoredPosition = new Vector2((float)l.X, (float)l.Y);
        }
    }

    // ---- 每帧 ----

    static void TickPips(bool show, ChargeRead c, double now)
    {
        int sw = Screen.width, sh = Screen.height;
        if (c.N != builtN || sw != pipFitW || sh != pipFitH)
        {
            var k = CrosshairLayout.PipsFit(spec, c.N, sw, sh);
            if (!CrosshairLayout.Finite(k) || k <= 0)
            {
                anomaly ??= $"pips-fit(k={k})";
                k = 1;
            }

            if (c.N != builtN)
            {
                BuildPipsSegments(c.N, k);
                SkillDiag.Log($"crosshair-segments-{c.N}-{c.Max}", $"crosshair segments style=pips n={c.N} max={c.Max} synced={c.Synced} row={skill.Charges} sid={skill.Sid}", 30);
            }
            else ApplyPipsGeometry(c.N, k);

            if (Math.Abs(k - pipFit) > 1e-4 || pipFitW < 0)
            {
                var plan = CrosshairLayout.Plan(spec, c.N, k);
                var (x0, y0, x1, y1) = CrosshairLayout.Bounds(plan, "base");
                SkillDiag.Log($"crosshair-pips-fit-{sw}x{sh}-{c.N}", $"crosshair pips-fit k={k:0.###} screen={sw}x{sh} n={c.N} box={CrosshairLayout.ScreenPx(x1 - x0, sw, sh):0}x" +
                                                                    $"{CrosshairLayout.ScreenPx(y1 - y0, sw, sh):0}px limit={CrosshairLayout.OversizeFraction * Math.Min(sw, sh):0}px", 20);
            }

            pipFit = k;
            pipFitW = sw;
            pipFitH = sh;
        }

        var (lost, gained) = TrackCharge(c, now);
        foreach (var i in lost) SkillDiag.Log($"crosshair-pip-lost-{i}", $"crosshair pip-lost sid={skill.Sid} i={i} left={c.Left}/{c.Max} (shrink {CrosshairFx.ShrinkTime:0.00}s)", 40);
        foreach (var i in gained) SkillDiag.Log($"crosshair-pip-gained-{i}", $"crosshair pip-gained sid={skill.Sid} i={i} left={c.Left}/{c.Max} (flash {CrosshairFx.PopTime:0.00}s)", 40);
        if (!show || pal == null) return;

        var f = fx.Sample(now, spec.Empty);
        var warn = CrosshairLayout.Finite(f.Warn) ? f.Warn : 0;
        var glow = spec.P("pips.glow");
        var vis = CrosshairModel.PipVisuals(c.N, c.Max, c.Left, c.Progress, fx, now);
        for (var i = 0; i < pipViews.Count && i < vis.Length; i++)
        {
            var view = pipViews[i];
            var v = vis[i];
            var sc = (float)v.Scale;
            if (!CrosshairLayout.Finite(sc) || !CrosshairLayout.Finite(v.Lit))
            {
                anomaly ??= $"pip-fx(i={i},scale={v.Scale},lit={v.Lit})";
                sc = 1f;
                v.Lit = 0;
            }

            var paint = CrosshairModel.PaintPip(pal, v, warn, glow);
            view.Root.localScale = new Vector3(sc, sc, 1f);
            if (view.Glow != null) view.Glow.color = C(paint.Glow);
            if (view.Outline != null) view.Outline.color = C(paint.Outline);
            if (view.Track != null) view.Track.color = C(paint.Track);
            if (view.Fill != null) view.Fill.color = C(paint.Fill);
            if (view.Recharge != null)
            {
                view.Recharge.fillAmount = (float)CrosshairLayout.RechargeFill(spec, v.Recharge);
                view.Recharge.color = C(paint.Recharge);
            }
        }

        var barColor = C(CrosshairModel.PaintBar(pal, warn));
        foreach (var b in stripBars) b.color = barColor;
        foreach (var e in stripEdges) e.color = colOutline;
        TickCenter(f, c.Left == 0);
    }

    // ---- 贴图 ----

    /// <summary>圆头的杠（w × h，两端半圆）：PipPolygon 的写法（顶点向内收半个高度、圆角 = 半个高度）。</summary>
    static ((double X, double Y)[] Points, double Round) Capsule(double w, double h)
    {
        var r = Math.Min(w, h) / 2;
        double hw = w / 2 - r, hh = h / 2 - r;
        return (new[] { (-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh) }, r);
    }

    /// <summary>
    ///     形状（多边形 + 圆角，单位）画成白色贴图，贴图覆盖 boxW × boxH 单位、形状在正中：本体 / 向外扩 grow 的描边（1 像素抗锯齿）或柔光（soft：里面 1、向外 grow 单位内平方衰减到 0）。
    ///     每单位 4 个像素（4K 下仍有 2 倍），长边最多 256 像素。
    /// </summary>
    static Sprite ShapeSprite(((double X, double Y)[] Points, double Round) poly, double boxW, double boxH, double grow, bool soft)
    {
        var scale = 4.0;
        if (Math.Max(boxW, boxH) * scale > 256) scale = 256 / Math.Max(boxW, boxH);
        var sx = Math.Max(4, (int)Math.Ceiling(boxW * scale));
        var sy = Math.Max(4, (int)Math.Ceiling(boxH * scale));
        var px = new Il2CppStructArray<Color32>(sx * sy);
        for (var y = 0; y < sy; y++)
        for (var x = 0; x < sx; x++)
        {
            var ux = (x + 0.5) / sx * boxW - boxW / 2;
            var uy = (y + 0.5) / sy * boxH - boxH / 2;
            var d = CrosshairLayout.PipDistance(poly, ux, uy);
            double a;
            if (soft)
            {
                var t = d <= 0 ? 1 : 1 - d / Math.Max(0.01, grow);
                a = t <= 0 ? 0 : t * t;
            }
            else a = 0.5 - (d - grow) * scale;

            a = a < 0 || double.IsNaN(a) ? 0 : a > 1 ? 1 : a;
            px[y * sx + x] = new Color32(255, 255, 255, (byte)Math.Round(a * 255));
        }

        var tex = new Texture2D(sx, sy, TextureFormat.RGBA32, false);
        tex.wrapMode = TextureWrapMode.Clamp;
        tex.filterMode = FilterMode.Bilinear;
        tex.SetPixels32(px);
        tex.Apply();
        return Sprite.Create(tex, new Rect(0, 0, sx, sy), new Vector2(0.5f, 0.5f), 100f, 0, SpriteMeshType.FullRect);
    }
}
