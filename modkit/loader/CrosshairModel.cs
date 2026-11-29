// 形态准星（@mode(crosshair=...)）的纯逻辑：client.json 里 crosshair 的解析与校验、分段数、每段的填充、开火扩散 / 空仓反馈 / 命中闪光的状态机。
// 不碰 Unity（loader.tests 离线测试）；画法与原版准星的隐藏见 ModCrosshair.cs。
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Text.Json;

namespace GFMod.Loader;

/// <summary>形态准星的声明（client.json 的 modes[].crosshair；缺省值与 SDK 的 gfmod_sdk.extract 相同）。</summary>
public sealed class CrosshairSpec
{
    public string Style = "ring";
    public int Skill;                   // 绑定的技能（形态 keys 里的 @skill）：分段 = 它的充能格数，填充 = 它的冷却
    public int Segments;                // 0 = 跟随技能当前的充能格数（"charges"），> 0 = 固定格数
    public double Size = 22;            // 圆环半径（1920x1080 下的像素，随分辨率缩放）
    public double Thickness = 2;        // 圆环线宽
    public double Gap = 8;              // 相邻两段之间的空隙（度；只有一段时没有空隙）
    public double Dot = 3;              // 中心点直径（0 = 不画）
    public double Outline = 1;          // 描边宽度（0 = 不描边）
    public double Spread = 5;           // 开火时圆环向外扩的像素（0 = 不扩）
    public double Recover = 0.15;       // 扩散收回的时间（秒）
    public bool Hit = true;             // 命中时中心闪光 + 四个命中角标
    public string Empty = "both";       // 没有充能时按键：shake（左右抖动）/ flash（变警示色）/ both / none
    public string Color = "auto";       // 亮段与中心点的颜色；auto = 玩家在设置里选的原版准星颜色
    public string EmptyColor = "#FFFFFF38";
    public string OutlineColor = "#000000A0";
    public string HitColor = "auto";    // auto = 原版命中准星颜色
    public string WarnColor = "#FF5040";
    public string ParseError;           // 类型不对（由 CrosshairModel.Check 报出）
}

public static class CrosshairModel
{
    public const int MaxSegments = 12;
    public static readonly string[] Styles = { "ring" };
    public static readonly string[] EmptyModes = { "shake", "flash", "both", "none" };

    // 数值参数的范围（与 SDK 的 _CROSSHAIR_RANGES 相同）
    public static readonly Dictionary<string, (double Lo, double Hi)> Ranges = new(StringComparer.Ordinal)
    {
        ["size"] = (8, 80), ["thickness"] = (1, 8), ["gap"] = (0, 30), ["dot"] = (0, 12), ["outline"] = (0, 3),
        ["spread"] = (0, 30), ["recover"] = (0.02, 1.0)
    };

    public static CrosshairSpec Parse(JsonElement e)
    {
        var c = new CrosshairSpec();
        if (e.ValueKind != JsonValueKind.Object) { c.ParseError = "crosshair 必须是对象"; return c; }
        foreach (var p in e.EnumerateObject())
        {
            var v = p.Value;
            switch (p.Name)
            {
                case "style": c.Style = v.ValueKind == JsonValueKind.String ? v.GetString() : Bad(c, p.Name); break;
                case "skill": if (v.ValueKind == JsonValueKind.Number && v.TryGetInt32(out var sid)) c.Skill = sid; else Bad(c, p.Name); break;
                case "segments":
                    if (v.ValueKind == JsonValueKind.String && v.GetString() == "charges") c.Segments = 0;
                    else if (v.ValueKind == JsonValueKind.Number && v.TryGetInt32(out var n) && n >= 1 && n <= MaxSegments) c.Segments = n;
                    else c.ParseError = $"segments 必须是 \"charges\" 或 1–{MaxSegments} 的整数";
                    break;
                case "size": c.Size = Num(c, p.Name, v); break;
                case "thickness": c.Thickness = Num(c, p.Name, v); break;
                case "gap": c.Gap = Num(c, p.Name, v); break;
                case "dot": c.Dot = Num(c, p.Name, v); break;
                case "outline": c.Outline = Num(c, p.Name, v); break;
                case "spread": c.Spread = Num(c, p.Name, v); break;
                case "recover": c.Recover = Num(c, p.Name, v); break;
                case "hit":
                    if (v.ValueKind is JsonValueKind.True or JsonValueKind.False) c.Hit = v.GetBoolean();
                    else Bad(c, p.Name);
                    break;
                case "empty": c.Empty = v.ValueKind == JsonValueKind.String ? v.GetString() : Bad(c, p.Name); break;
                case "color": c.Color = v.ValueKind == JsonValueKind.String ? v.GetString() : Bad(c, p.Name); break;
                case "empty_color": c.EmptyColor = v.ValueKind == JsonValueKind.String ? v.GetString() : Bad(c, p.Name); break;
                case "outline_color": c.OutlineColor = v.ValueKind == JsonValueKind.String ? v.GetString() : Bad(c, p.Name); break;
                case "hit_color": c.HitColor = v.ValueKind == JsonValueKind.String ? v.GetString() : Bad(c, p.Name); break;
                case "warn_color": c.WarnColor = v.ValueKind == JsonValueKind.String ? v.GetString() : Bad(c, p.Name); break;
                default: c.ParseError ??= $"不认识的参数 '{p.Name}'"; break;
            }
        }

        return c;
    }

    static string Bad(CrosshairSpec c, string name)
    {
        c.ParseError ??= $"{name} 的类型不对";
        return null;
    }

    static double Num(CrosshairSpec c, string name, JsonElement v)
    {
        if (v.ValueKind == JsonValueKind.Number) return v.GetDouble();
        Bad(c, name);
        return double.NaN;
    }

    /// <summary>形态准星的校验：样式、绑定的技能必须在形态的按键表里、数值范围、颜色。合法返回 null。</summary>
    public static string Check(CrosshairSpec c, ModeRow row)
    {
        if (c.ParseError != null) return "crosshair: " + c.ParseError;
        if (Array.IndexOf(Styles, c.Style) < 0) return $"crosshair 的 style '{c.Style}' 不认识（只有 ring）";
        var bound = false;
        foreach (var kv in row.Keys)
            if (kv.Value.Skill == c.Skill) bound = true;
        if (!bound) return $"crosshair 的 skill {c.Skill} 不在形态的按键表里";
        foreach (var (name, v) in new[] { ("size", c.Size), ("thickness", c.Thickness), ("gap", c.Gap), ("dot", c.Dot), ("outline", c.Outline), ("spread", c.Spread), ("recover", c.Recover) })
        {
            var (lo, hi) = Ranges[name];
            if (double.IsNaN(v) || v < lo || v > hi) return $"crosshair 的 {name} 必须在 [{lo}, {hi}] 内";
        }

        if (Array.IndexOf(EmptyModes, c.Empty) < 0) return $"crosshair 的 empty '{c.Empty}' 不认识（shake / flash / both / none）";
        foreach (var (name, v, auto) in new[] { ("color", c.Color, true), ("hit_color", c.HitColor, true), ("empty_color", c.EmptyColor, false), ("outline_color", c.OutlineColor, false), ("warn_color", c.WarnColor, false) })
            if (!(auto && v == "auto") && !TryColor(v, out _)) return $"crosshair 的 {name} '{v}' 不是 #RRGGBB / #RRGGBBAA{(auto ? " / auto" : "")}";
        return null;
    }

    /// <summary>"#RRGGBB" / "#RRGGBBAA" -> 0..1 的 RGBA。</summary>
    public static bool TryColor(string s, out (float R, float G, float B, float A) c)
    {
        c = default;
        if (s == null || s.Length is not (7 or 9) || s[0] != '#') return false;
        var v = new float[4] { 0, 0, 0, 1 };
        for (var k = 0; k < (s.Length - 1) / 2; k++)
        {
            if (!int.TryParse(s.Substring(1 + k * 2, 2), NumberStyles.HexNumber, CultureInfo.InvariantCulture, out var b)) return false;
            v[k] = b / 255f;
        }

        c = (v[0], v[1], v[2], v[3]);
        return true;
    }

    /// <summary>画几段：跟随技能当前的充能格数（觉醒 / 秘卷改了就跟着变），或声明的固定格数；夹到 1..MaxSegments。</summary>
    public static int SegmentCount(CrosshairSpec c, int maxCharges) => Math.Max(1, Math.Min(MaxSegments, c.Segments > 0 ? c.Segments : maxCharges));

    /// <summary>
    ///     充能状态：剩几格、正在恢复的那一格进度（0..1；满格时 1）。与技能栏同一个算法（SkillMath.ChargesAvailable / NextChargeRemaining）：
    ///     充能技能（max > 1）传冷却节点的实时读数（<see cref="ChargeClock" />）与每格冷却；单格技能传本次冷却剩余（GetCD）与总长（GetSumTime）。
    /// </summary>
    public static (int Left, double Progress) ChargeState(double remaining, double perCharge, int max) => ChargeState(new ChargeClock(remaining), perCharge, max);

    public static (int Left, double Progress) ChargeState(ChargeClock clock, double perCharge, int max)
    {
        if (max <= 1)
        {
            if (clock.Remaining <= 0.01) return (1, 1);
            return (0, perCharge > 0 ? Clamp01(1 - clock.Remaining / perCharge) : 0);
        }

        var left = clock.Left(perCharge, max);
        if (left >= max) return (max, 1);
        var span = clock.NextTotal(perCharge);
        return (left, span > 0 ? Clamp01(1 - clock.Next(perCharge) / span) : 0);
    }

    /// <summary>
    ///     外圈每段的填充：只表示可用的整发——前 left 段满、其余全暗（每开一枪整整暗掉一段，恢复满一格时整段点亮）。
    ///     恢复进度不画在外段上（实机第一轮：上一格已恢复了七成时再开一枪，看起来像"只少了 1/4"），见 <see cref="Recharge" />。
    ///     n 少于 max 时多出来的格不显示。
    /// </summary>
    public static double[] Fills(int n, int max, int left, double progress)
    {
        var f = new double[Math.Max(0, n)];
        for (var i = 0; i < f.Length; i++)
            f[i] = i < left ? 1 : 0;
        return f;
    }

    /// <summary>
    ///     恢复进度弧：画在"下一个将被点亮的那一段"（第 left 段）的内侧，从 0 填到 1，满了就消失并点亮对应的外段。
    ///     满仓（left ≥ max）或那一段不显示（left ≥ n）时 Index = -1（隐藏）。只依赖剩几格与进度，不依赖每格恢复时间的具体数值。
    /// </summary>
    public static (int Index, double Fill) Recharge(int n, int max, int left, double progress)
    {
        if (left < 0 || left >= max || left >= n) return (-1, 0);
        return (left, Clamp01(progress));
    }

    /// <summary>第 i 段的弧：起点（从正上方顺时针的角度）与跨度（度）。一段时是整圈。</summary>
    public static (double Start, double Span) Arc(int i, int n, double gap)
    {
        if (n <= 1) return (0, 360);
        var step = 360.0 / n;
        var g = Math.Min(gap, step * 0.6);
        return (i * step + g / 2, step - g);
    }

    public static bool HasShake(string empty) => empty == "shake" || empty == "both";
    public static bool HasFlash(string empty) => empty == "flash" || empty == "both";

    static double Clamp01(double v) => v < 0 ? 0 : v > 1 ? 1 : v;
}

/// <summary>一帧的反馈量：扩散（0..约 1.6，乘 spread 像素）、左右抖动（像素）、警示色（0..1）、命中闪光（0..1）。</summary>
public struct CrosshairFrame
{
    public double Spread, ShakeX, Warn, Hit;
}

/// <summary>
///     准星反馈的状态机（时间由调用方给，秒）：
///     开火 -> 扩散踢一下（连发叠加，上限 MaxKick），recover 秒内缓出收回；
///     空仓按键 -> EmptyTime 秒的左右抖动（衰减正弦）与 / 或警示色；命中 -> HitTime 秒的闪光；
///     某一格充满 -> 这一格 PopTime 秒的提亮。
/// </summary>
public sealed class CrosshairFx
{
    public const double MaxKick = 1.6, EmptyTime = 0.3, HitTime = 0.2, PopTime = 0.25, ShakeAmp = 4, ShakeHz = 18;
    public double Recover = 0.15;
    double kick, kickAt = double.NegativeInfinity, emptyAt = double.NegativeInfinity, hitAt = double.NegativeInfinity;
    readonly Dictionary<int, double> popAt = new();

    public double KickNow(double now)
    {
        var dt = now - kickAt;
        if (dt < 0) dt = 0;
        if (Recover <= 0 || dt >= Recover) return 0;
        var t = 1 - dt / Recover;
        return kick * t * t;           // 缓出：一开始收得快
    }

    public void Fire(double now)
    {
        kick = Math.Min(MaxKick, KickNow(now) + 1);
        kickAt = now;
    }

    public void Empty(double now) => emptyAt = now;
    public void Hit(double now) => hitAt = now;
    public void Gained(int segment, double now) => popAt[segment] = now;

    public void Reset()
    {
        kick = 0;
        kickAt = emptyAt = hitAt = double.NegativeInfinity;
        popAt.Clear();
    }

    public double Pop(int segment, double now)
    {
        if (!popAt.TryGetValue(segment, out var at)) return 0;
        var dt = now - at;
        return dt < 0 || dt >= PopTime ? 0 : 1 - dt / PopTime;
    }

    public CrosshairFrame Sample(double now, string emptyMode)
    {
        var f = new CrosshairFrame { Spread = KickNow(now) };
        var de = now - emptyAt;
        if (de >= 0 && de < EmptyTime)
        {
            var fade = 1 - de / EmptyTime;
            if (CrosshairModel.HasShake(emptyMode)) f.ShakeX = ShakeAmp * fade * Math.Sin(2 * Math.PI * ShakeHz * de);
            if (CrosshairModel.HasFlash(emptyMode)) f.Warn = fade;
        }

        var dh = now - hitAt;
        if (dh >= 0 && dh < HitTime) f.Hit = 1 - dh / HitTime;
        return f;
    }
}
