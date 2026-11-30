// 形态准星（@mode(crosshair=...)）的纯逻辑：client.json 里 crosshair 的解析与校验、分段数、每段的填充、开火扩散 / 空仓反馈 / 命中闪光的状态机；
// 按技能状态切换（{"default": 圆环, "while": {"<SID>:aim" | "<SID>:charge": 数值 / 进度}}）的选择、刻度点亮、数字格式、满值提示；
// 松手后保持（while 项的 until = land / end）的状态机 CrosshairPicker。
// 不碰 Unity（loader.tests 离线测试）；画法与原版准星的隐藏见 ModCrosshair.cs。
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Text.Json;

namespace GFMod.Loader;

/// <summary>
///     形态准星的声明（client.json 的 modes[].crosshair；缺省值与 SDK 的 gfmod_sdk.extract 相同）。顶层是常驻的那一个（"default"，样式 ring）；
///     While 是按技能状态临时换上的（样式 value / progress），同一个类，按样式用到不同的字段。
/// </summary>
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

    // ---- 按技能状态换上的（style = value / progress）----
    public List<CrosshairState> While = new();      // 只在顶层（常驻的那一个）上有
    public string Value;                // 显示的数：状态所属技能的仪表量（@skill(gauges=) 的名字）；value 样式必填，progress 可选（进度环上方的数）
    public string Format = "{:.0f}";    // 数的格式（Python 写法：{} / {:.Nf} / {:d}，前后可带文字）
    public double Scale = 1;            // 显示前乘的倍数（1.5 倍 -> 150：scale = 100）
    public double FontSize = 34;        // 数的字号（1080p 像素；游戏字体）
    public int Ticks = 5;               // value：数下方左右对称的箭头，每边几个，按数在仪表量范围里的位置由内向外点亮（0 = 不画）
    public string Base = "dim";         // 这期间常驻的圆环：dim 变淡 / keep 照常 / hide 隐藏
    public string FullColor = "#FFF2C8";    // 到顶（value 到仪表量的最大值 / progress 蓄满）时的颜色
    public string Until = "release";    // 什么时候离开：release 松开 / 取消即离开；land 松开释放后数定格、显示到本次施放落地（最后一个位移节点结束）；end 显示到技能结束
}

/// <summary>按技能状态换上的准星：键 "<SID>:aim"（按住瞄准）/ "<SID>:charge"（按住蓄力）。</summary>
public sealed class CrosshairState
{
    public string Key;
    public int Sid;
    public string Phase;
    public CrosshairSpec Look;
}

public static class CrosshairModel
{
    public const int MaxSegments = 12, MaxTicks = 8, MaxStates = 8;
    public static readonly string[] Styles = { "ring" };                    // 常驻的（default）
    public static readonly string[] StateStyles = { "value", "progress" };  // 按技能状态换上的（while）
    public static readonly string[] Phases = { "aim", "charge" };
    public static readonly string[] Bases = { "dim", "keep", "hide" };
    public static readonly string[] Untils = { "release", "land", "end" };              // 与 SDK 的 _CROSSHAIR_UNTILS 相同
    public static readonly string[] LandKinds = { "WinkPos", "JumpAttack", "JumpCrash" };   // 位移节点（与 SDK skillspec.DISPLACEMENT_KINDS 相同）：最后一个结束 = 落地
    public static readonly string[] EmptyModes = { "shake", "flash", "both", "none" };
    public const double DimAlpha = 0.35;

    static readonly HashSet<string> RingKeys = new(StringComparer.Ordinal)
        { "style", "skill", "segments", "size", "thickness", "gap", "dot", "outline", "spread", "recover", "hit", "empty", "color", "empty_color", "outline_color", "hit_color", "warn_color" };
    static readonly HashSet<string> ValueKeys = new(StringComparer.Ordinal)
        { "style", "value", "format", "scale", "font_size", "ticks", "base", "until", "color", "full_color", "empty_color", "outline", "outline_color" };
    static readonly HashSet<string> ProgressKeys = new(StringComparer.Ordinal)
        { "style", "size", "thickness", "value", "format", "scale", "font_size", "base", "until", "color", "full_color", "empty_color", "outline", "outline_color" };

    // 按技能状态换上的准星的数值范围（与 SDK 的 _CROSSHAIR_STATE_RANGES 相同；size / thickness / outline 同 Ranges）
    public static readonly Dictionary<string, (double Lo, double Hi)> StateRanges = new(StringComparer.Ordinal)
    {
        ["scale"] = (0.001, 10000), ["font_size"] = (12, 96)
    };

    // 数值参数的范围（与 SDK 的 _CROSSHAIR_RANGES 相同）
    public static readonly Dictionary<string, (double Lo, double Hi)> Ranges = new(StringComparer.Ordinal)
    {
        ["size"] = (8, 80), ["thickness"] = (1, 8), ["gap"] = (0, 30), ["dot"] = (0, 12), ["outline"] = (0, 3),
        ["spread"] = (0, 30), ["recover"] = (0.02, 1.0)
    };

    /// <summary>
    ///     crosshair 的两种写法：旧的单个声明（就是常驻的那一个），或 {"default": 常驻的, "while": {"<SID>:aim|charge": 换上的}}。
    ///     返回常驻的那一个，按状态换上的在它的 While 里。
    /// </summary>
    public static CrosshairSpec Parse(JsonElement e)
    {
        if (e.ValueKind == JsonValueKind.Object && (e.TryGetProperty("default", out _) || e.TryGetProperty("while", out _)))
        {
            CrosshairSpec root = null;
            string err = null;
            foreach (var p in e.EnumerateObject())
                if (p.Name != "default" && p.Name != "while") err ??= $"不认识的参数 '{p.Name}'（分状态的写法只有 default / while）";
            if (e.TryGetProperty("default", out var d)) root = ParseLook(d, false);
            root ??= new CrosshairSpec { ParseError = "分状态的写法必须有 default（常驻的圆环）" };
            if (e.TryGetProperty("while", out var w))
            {
                if (w.ValueKind != JsonValueKind.Object) err ??= "while 必须是 {\"<SID>:aim|charge\": {...}}";
                else
                    foreach (var p in w.EnumerateObject())
                    {
                        var st = new CrosshairState { Key = p.Name, Look = ParseLook(p.Value, true) };
                        var parts = p.Name.Split(':');
                        if (parts.Length == 2 && int.TryParse(parts[0], NumberStyles.Integer, CultureInfo.InvariantCulture, out var sid))
                        {
                            st.Sid = sid;
                            st.Phase = parts[1];
                        }

                        root.While.Add(st);
                    }
            }

            if (err != null) root.ParseError ??= err;
            return root;
        }

        return ParseLook(e, false);
    }

    static CrosshairSpec ParseLook(JsonElement e, bool state)
    {
        var c = new CrosshairSpec();
        if (e.ValueKind != JsonValueKind.Object) { c.ParseError = "crosshair 必须是对象"; return c; }
        if (state)
        {
            c.Style = e.TryGetProperty("style", out var sv) && sv.ValueKind == JsonValueKind.String ? sv.GetString() : null;
            c.Color = "auto";
            if (c.Style == "progress")
            {
                c.Size = 30;
                c.Thickness = 3;
                c.FontSize = 26;
            }
        }

        var allowed = !state ? RingKeys : c.Style == "progress" ? ProgressKeys : ValueKeys;
        foreach (var p in e.EnumerateObject())
        {
            var v = p.Value;
            if (!allowed.Contains(p.Name))
            {
                c.ParseError ??= $"不认识的参数 '{p.Name}'";
                continue;
            }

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
                case "value": c.Value = v.ValueKind == JsonValueKind.String ? v.GetString() : Bad(c, p.Name); break;
                case "format": c.Format = v.ValueKind == JsonValueKind.String ? v.GetString() : Bad(c, p.Name); break;
                case "scale": c.Scale = Num(c, p.Name, v); break;
                case "font_size": c.FontSize = Num(c, p.Name, v); break;
                case "ticks": if (v.ValueKind == JsonValueKind.Number && v.TryGetInt32(out var tk)) c.Ticks = tk; else Bad(c, p.Name); break;
                case "base": c.Base = v.ValueKind == JsonValueKind.String ? v.GetString() : Bad(c, p.Name); break;
                case "full_color": c.FullColor = v.ValueKind == JsonValueKind.String ? v.GetString() : Bad(c, p.Name); break;
                case "until": c.Until = v.ValueKind == JsonValueKind.String ? v.GetString() : Bad(c, p.Name); break;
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

    /// <summary>
    ///     形态准星的校验：常驻的那一个（样式、绑定的技能必须在形态的按键表里、数值范围、颜色）与按状态换上的（键、技能有没有那个阶段、仪表量、范围、格式）。
    ///     skills：全部 mod 的 @skill（核对 aim / hold / gauges；null 时只查形状）。合法返回 null。
    /// </summary>
    public static string Check(CrosshairSpec c, ModeRow row, IReadOnlyDictionary<int, SkillRow> skills = null)
    {
        var bad = CheckRing(c, row);
        if (bad != null) return bad;
        if (c.While.Count > MaxStates) return $"crosshair 的 while 最多 {MaxStates} 个";
        foreach (var st in c.While)
            if (CheckState(st, row, skills) is string sb) return $"crosshair 的 while[{st.Key}]: {sb}";
        return null;
    }

    static string CheckState(CrosshairState st, ModeRow row, IReadOnlyDictionary<int, SkillRow> skills)
    {
        var c = st.Look;
        if (st.Phase == null || Array.IndexOf(Phases, st.Phase) < 0) return "键必须是 \"<SID>:aim\"（按住瞄准）或 \"<SID>:charge\"（按住蓄力）";
        var bound = false;
        foreach (var kv in row.Keys)
            if (kv.Value.Skill == st.Sid) bound = true;
        if (!bound) return $"技能 {st.Sid} 不在形态的按键表里";
        if (c.ParseError != null) return c.ParseError;
        if (c.Style == null || Array.IndexOf(StateStyles, c.Style) < 0) return $"style '{c.Style}' 不认识（value / progress）";
        if (c.Style == "value" && string.IsNullOrEmpty(c.Value)) return "value 样式必须写 value（技能的仪表量名字）";
        if (skills != null)
        {
            if (!skills.TryGetValue(st.Sid, out var sk)) return $"技能 {st.Sid} 不是 @skill 技能";
            if (st.Phase == "aim" && sk.Aim == null) return $"技能 {st.Sid} 没有 aim（没有按住瞄准的阶段）";
            if (st.Phase == "charge" && (!sk.Hold || sk.Aim != null)) return $"技能 {st.Sid} 不是 hold=True 的按住蓄力技能（有 aim 的技能按住是瞄准，用 :aim）";
            if (c.Value != null && !sk.Gauges.ContainsKey(c.Value)) return $"技能 {st.Sid} 没有仪表量 '{c.Value}'（@skill(gauges=)）";
            if (c.Until == "land" && LandNode(sk) < 0)
                return $"技能 {st.Sid} 没有位移节点（{string.Join(" / ", LandKinds)}），until=\"land\" 无从判断落地（用 \"end\"：显示到技能结束）";
        }

        foreach (var (name, v, lo, hi) in new[]
                 {
                     ("scale", c.Scale, StateRanges["scale"].Lo, StateRanges["scale"].Hi), ("font_size", c.FontSize, StateRanges["font_size"].Lo, StateRanges["font_size"].Hi),
                     ("outline", c.Outline, Ranges["outline"].Lo, Ranges["outline"].Hi), ("size", c.Size, Ranges["size"].Lo, Ranges["size"].Hi),
                     ("thickness", c.Thickness, Ranges["thickness"].Lo, Ranges["thickness"].Hi)
                 })
            if (double.IsNaN(v) || v < lo || v > hi) return $"{name} 必须在 [{lo}, {hi}] 内";
        if (c.Ticks < 0 || c.Ticks > MaxTicks) return $"ticks 必须是 0–{MaxTicks} 的整数";
        if (Array.IndexOf(Bases, c.Base) < 0) return $"base '{c.Base}' 不认识（dim / keep / hide）";
        if (Array.IndexOf(Untils, c.Until) < 0) return $"until '{c.Until}' 不认识（release 松开即离开 / land 松开后定格显示到落地 / end 显示到技能结束）";
        if (!FormatOk(c.Format)) return $"format '{c.Format}' 不对：只能有一个 {{}} / {{:.Nf}}（N = 0–3）/ {{:d}}，前后可带文字（最多 24 个字符）";
        foreach (var (name, v, auto) in new[] { ("color", c.Color, true), ("full_color", c.FullColor, false), ("empty_color", c.EmptyColor, false), ("outline_color", c.OutlineColor, false) })
            if (!(auto && v == "auto") && !TryColor(v, out _)) return $"{name} '{v}' 不是 #RRGGBB / #RRGGBBAA{(auto ? " / auto" : "")}";
        return null;
    }

    static string CheckRing(CrosshairSpec c, ModeRow row)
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

    // ---- 按技能状态切换 ----

    /// <summary>技能按住时处在哪个阶段：有 aim 的是 aim（按住瞄准，不论 hold），hold=True 的是 charge，其余 null（按下就放，没有按住阶段）。</summary>
    public static string PhaseOf(SkillRow row) => row == null ? null : row.Aim != null ? "aim" : row.Hold ? "charge" : null;

    /// <summary>此刻该换上哪个：正在按住的技能（holdSid，没有为 null）在这个阶段有声明就是它，否则 null（常驻的那一个）。</summary>
    public static CrosshairState Select(CrosshairSpec root, int? holdSid, string phase)
    {
        if (root == null || holdSid == null || phase == null) return null;
        foreach (var st in root.While)
            if (st.Sid == holdSid && st.Phase == phase) return st;
        return null;
    }

    /// <summary>
    ///     until="land" 的"落地"：技能的最后一个位移节点（<see cref="LandKinds" />：WinkPos / JumpAttack / JumpCrash）的序号，它结束就是落地
    ///     （之后的节点是落地冲击 / 收招；动量阶段不算）。没有位移节点为 -1。
    /// </summary>
    public static int LandNode(SkillRow row)
    {
        if (row == null) return -1;
        for (var i = row.Nodes.Count - 1; i >= 0; i--)
            if (Array.IndexOf(LandKinds, row.Nodes[i].Kind) >= 0) return i;
        return -1;
    }

    /// <summary>
    ///     数在显示范围里的位置（0..1）：progress 是蓄力比例，value 是仪表量的数在曲线取值范围里的位置（没有仪表量为 0）。
    ///     每帧的实时显示与松手时的定格用同一个算法。
    /// </summary>
    public static double Position(CrosshairSpec look, GaugeSpec gauge, double ratio, double value) =>
        look.Style == "progress" ? ratio : gauge != null && !double.IsNaN(value) ? GaugeMath.Normalized(gauge, value) : 0;

    /// <summary>换上状态期间常驻圆环的不透明度：keep 1、dim DimAlpha、hide 0；没换上（state = null）为 1。</summary>
    public static double BaseAlpha(CrosshairSpec state) => state == null ? 1 : state.Base == "hide" ? 0 : state.Base == "dim" ? DimAlpha : 1;

    /// <summary>
    ///     每边 n 个箭头的点亮程度（0..1）：t = 数在仪表量范围里的位置（0..1），由内向外依次点亮，第 i 个 = clamp(t × n - i)。
    ///     t = 0 全暗，t = 1 全亮；中间那个按比例半亮（连续变化，不跳）。
    /// </summary>
    public static double[] TickFills(int n, double t)
    {
        var f = new double[Math.Max(0, n)];
        t = Clamp01(t);
        for (var i = 0; i < f.Length; i++) f[i] = Clamp01(t * n - i);
        return f;
    }

    static readonly System.Text.RegularExpressions.Regex FormatRe = new(@"^[^{}]*\{(:\.[0-3]f|:d)?\}[^{}]*$");

    public static bool FormatOk(string fmt) => fmt != null && fmt.Length <= 24 && FormatRe.IsMatch(fmt);

    /// <summary>
    ///     按 Python 写法格式化一个数（只认 {} / {:.Nf} / {:d}；{} 是最多 3 位小数、去掉末尾的 0）。不合法时原样输出数。
    ///     先自己按"四舍六入五成双"取到位（Python 的 format / round 同一规则：112.5 -> "112"），再定点输出，不依赖运行时的 "F" 格式怎么舍入。
    /// </summary>
    public static string Format(string fmt, double v)
    {
        if (!FormatOk(fmt)) return v.ToString("0.###", CultureInfo.InvariantCulture);
        var a = fmt.IndexOf('{');
        var b = fmt.IndexOf('}');
        var spec = fmt.Substring(a + 1, b - a - 1);
        string s;
        if (spec == ":d") s = Math.Round(v, MidpointRounding.ToEven).ToString("0", CultureInfo.InvariantCulture);
        else if (spec.StartsWith(":."))
        {
            var n = spec[2] - '0';
            s = Math.Round(v, n, MidpointRounding.ToEven).ToString("F" + n, CultureInfo.InvariantCulture);
        }
        else s = v.ToString("0.###", CultureInfo.InvariantCulture);
        return fmt.Substring(0, a) + s + fmt.Substring(b + 1);
    }

    public const double ToastHold = 1.0, ToastFade = 0.4, ToastIn = 0.08;

    /// <summary>切枪提示（准星下方的武器名与图标）在显示后 dt 秒的不透明度：ToastIn 秒淡入、保持到 ToastHold、ToastFade 秒淡出；没显示过（dt 为负 / NaN）为 0。</summary>
    public static double ToastAlpha(double dt)
    {
        if (double.IsNaN(dt) || dt < 0 || dt >= ToastHold + ToastFade) return 0;
        if (dt < ToastIn) return dt / ToastIn;
        return dt <= ToastHold ? 1 : 1 - (dt - ToastHold) / ToastFade;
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

/// <summary>
///     到顶的提示（value 到仪表量最大值 / progress 蓄满）：刚到顶时一次闪光（Flash 1 -> 0，FlashTime 秒），保持在顶时缓慢脉动（Pulse 0..1，PulseHz）；
///     掉下来再到顶会再闪一次。时间由调用方给（秒）。
/// </summary>
public sealed class CrosshairCue
{
    public const double FlashTime = 0.3, PulseHz = 2.5, FullAt = 1 - 1e-6;
    bool full;
    double fullAt = double.NegativeInfinity;

    public void Reset()
    {
        full = false;
        fullAt = double.NegativeInfinity;
    }

    /// <summary>t：0..1 的进度 / 位置。返回是否到顶、闪光（0..1）、脉动（0..1）、这一帧是不是刚到顶。</summary>
    public (bool Full, double Flash, double Pulse, bool Rose) Sample(double t, double now)
    {
        var nowFull = t >= FullAt;
        var rose = nowFull && !full;
        if (rose) fullAt = now;
        full = nowFull;
        if (!full) return (false, 0, 0, false);
        var dt = Math.Max(0, now - fullAt);
        var flash = dt >= FlashTime ? 0 : 1 - dt / FlashTime;
        var pulse = 0.5 - 0.5 * Math.Cos(2 * Math.PI * PulseHz * dt);
        return (true, flash, pulse, rose);
    }
}

/// <summary>
///     准星的一次切换（<see cref="CrosshairPicker" /> 的方法返回；没有变化返回 null）：Left 离开的、Entered 换上的（null = 常驻圆环）、Why 原因。
///     Keep：同一项从实时转为松手后保持（不切换图层，只是数定格）；WasKept：离开的那一项是松手后保持中。
/// </summary>
public sealed class CrosshairChange
{
    public CrosshairState Left, Entered;
    public string Why;
    public bool Keep, WasKept;
}

/// <summary>
///     形态准星此刻换上哪一项（纯逻辑状态机；ModCrosshair 每帧调 Frame，SkillInput / SkillRun 的事件调其余方法；loader.tests 覆盖）：
///       常驻 --按住某技能、while 有它这一阶段（Frame）--> 换上（实时的数，why=hold）
///       换上 --松开 / 取消，until=release（Frame）--> 常驻（why=release；改按别的技能为 other-hold）
///       换上 --松开释放，until=land / end（Release）--> 松手后保持（Keep）：数定格在松开那一刻（SkillInput 在松开时算的那一份，
///             与日志 skill gauge-predict at=release 同一个数；progress 定格蓄力比例），到顶的颜色 / 脉动照旧
///       保持 --InitSkill 里建起这次施放（Cast）--> 归属于这次施放；InitSkill 被拒（Fired ok=false）-> 常驻（why=refused），放出了却没建起施放 -> why=no-run
///       保持 --这次施放的最后一个位移节点结束、until=land（NodeEnd）--> 常驻（why=land）
///       保持 --这次施放结束（Finish）--> 常驻（why=end；打断 halt / interrupted -> halt；超时 timeout、离开战斗 out-war 原样）
///       保持 --死亡（Frame dead）--> 常驻（why=dead）；又按住了 while 里有声明的技能（Frame）--> 换上那一项（why=other-hold）
///     只认这次施放（按对象认）：旧施放的节点 / 结束事件不影响。决定离开的全是本机的按键与技能节点 / 结束回调，不走网络。
/// </summary>
public sealed class CrosshairPicker
{
    public CrosshairState Current { get; private set; }
    public bool Kept { get; private set; }               // 松手后保持中（数定格）
    public double KeptValue = double.NaN, KeptInput = double.NaN, KeptT;     // 定格的数（仪表量；progress 没写 value 时 NaN）、它的输入、位置（0..1）
    public object Owner { get; private set; }            // 保持归属的施放（SkillRun）；null = 松开了、还没建起施放
    int keptSid, landNode = -1;

    public void Reset()
    {
        Current = null;
        Drop();
    }

    void Drop()
    {
        Kept = false;
        Owner = null;
        keptSid = 0;
        landNode = -1;
        KeptValue = KeptInput = double.NaN;
        KeptT = 0;
    }

    CrosshairChange Switch(CrosshairState next, string why)
    {
        var ch = new CrosshairChange { Left = Current, Entered = next, Why = why, WasKept = Kept };
        Current = next;
        Drop();
        return ch;
    }

    /// <summary>每帧：holdSid / phase = 此刻按住中的技能与它的阶段（SkillInput.Holding）；dead = 自己死了。</summary>
    public CrosshairChange Frame(CrosshairSpec root, int? holdSid, string phase, bool dead)
    {
        var held = CrosshairModel.Select(root, holdSid, phase);
        if (held != null)
        {
            if (Kept) return Switch(held, held == Current ? "hold" : "other-hold");      // 保持中又按住（同一技能再按住 = 重新换上实时的）
            return held == Current ? null : Switch(held, Current == null ? "hold" : "other-hold");
        }

        if (Kept) return dead ? Switch(null, "dead") : null;      // 保持中：没按住不离开（等落地 / 技能结束）
        return Current == null ? null : Switch(null, holdSid != null ? "other-hold" : "release");
    }

    /// <summary>
    ///     松开释放（SkillInput 的 Fire 决定，InitSkill 之前）：这个技能这一阶段的那一项写了 until=land / end 就转为保持，数定格。
    ///     values：松开那一刻客户端预测的仪表量（名字 -> (值, 输入)），ratio：蓄力比例。
    /// </summary>
    public CrosshairChange Release(CrosshairSpec root, SkillRow row, double ratio, IReadOnlyDictionary<string, (double Value, double Input)> values)
    {
        var st = CrosshairModel.Select(root, row?.Sid, CrosshairModel.PhaseOf(row));
        if (st == null || st.Look.Until == "release") return null;
        var prev = Current;
        var wasKept = Kept;
        Current = st;
        Drop();
        Kept = true;
        keptSid = row.Sid;
        landNode = st.Look.Until == "land" ? CrosshairModel.LandNode(row) : -1;
        GaugeSpec gauge = null;
        if (st.Look.Value != null && row.Gauges.TryGetValue(st.Look.Value, out gauge) && values != null && values.TryGetValue(st.Look.Value, out var v))
        {
            KeptValue = v.Value;
            KeptInput = v.Input;
        }

        KeptT = CrosshairModel.Position(st.Look, gauge, ratio, KeptValue);
        return new CrosshairChange { Left = prev, Entered = st, Why = "release", Keep = prev == st, WasKept = wasKept };
    }

    /// <summary>InitSkill 里建起了本机的一次施放（ModSkills.OnAction）：松开后还没归属的保持归到它。返回是否归属了。</summary>
    public bool Cast(object owner, int sid)
    {
        if (!Kept || Owner != null || keptSid != sid || owner == null) return false;
        Owner = owner;
        return true;
    }

    /// <summary>松开后的 InitSkill 返回了（ok = 放出去了）：保持还没归属到施放就离开（被拒 refused / 没建起施放 no-run）。</summary>
    public CrosshairChange Fired(int sid, bool ok) => Kept && Owner == null && keptSid == sid ? Switch(null, ok ? "no-run" : "refused") : null;

    /// <summary>本机施放的一个节点结束（key = 节点号，含链号）：until=land 时这次施放的最后一个位移节点结束即落地，离开。</summary>
    public CrosshairChange NodeEnd(object owner, int key) =>
        Kept && owner != null && owner == Owner && landNode >= 0 && SkillMath.SplitKey(key).Index == landNode ? Switch(null, "land") : null;

    /// <summary>本机施放结束（SkillRun.Finish 的原因）：end -> end，halt / interrupted -> halt，其余（timeout / out-war）原样。</summary>
    public CrosshairChange Finish(object owner, string why) =>
        Kept && owner != null && owner == Owner ? Switch(null, why == "interrupted" ? "halt" : why ?? "end") : null;
}
