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

    // ---- pips 样式（style = pips）：中心点 + 正下方横杠上的一排充能段。参数表 Spec.Crosshair（= SDK 的 skillspec.PIPS_*，同一份校验与缺省值）----
    // 分组的参数按 "组.参数"（dot.size、bar.length、pips.width…）存；顶层的 hit / empty / hit_color / warn_color / outline_color 用上面同名的字段。
    public Dictionary<string, double> Pip = new(StringComparer.Ordinal);
    public Dictionary<string, string> PipColor = new(StringComparer.Ordinal);     // "组.参数" -> "#RRGGBB(AA)" / "auto"
    public string PipShape = "chevron";

    public bool IsPips => Style == "pips";

    /// <summary>pips 的一个数值参数（"组.参数"）；没解析到时取规格的缺省值。</summary>
    public double P(string key) => Pip.TryGetValue(key, out var v) ? v : CrosshairModel.PipParams.TryGetValue(key, out var d) ? d.Default : double.NaN;

    /// <summary>pips：填上规格里的全部缺省值（解析前调；分组参数只补缺的）。返回自己。</summary>
    public CrosshairSpec WithDefaults()
    {
        if (!IsPips) return this;
        foreach (var kv in CrosshairModel.PipParams)
            if (!Pip.ContainsKey(kv.Key)) Pip[kv.Key] = kv.Value.Default;
        foreach (var kv in CrosshairModel.PipColors)
            if (kv.Key.Contains('.') && !PipColor.ContainsKey(kv.Key)) PipColor[kv.Key] = kv.Value;
        PipShape ??= CrosshairModel.PipShapes[0];
        Empty = CrosshairModel.PipsEmpty;
        Hit = CrosshairModel.PipsHit;
        HitColor = CrosshairModel.PipColors["hit_color"];
        WarnColor = CrosshairModel.PipColors["warn_color"];
        OutlineColor = CrosshairModel.PipColors["outline_color"];
        return this;
    }

    /// <summary>复制一份、改一个 pips 数值参数（测试与版面推演用）。</summary>
    public CrosshairSpec With(string key, double value)
    {
        var c = (CrosshairSpec)MemberwiseClone();
        c.Pip = new Dictionary<string, double>(Pip, StringComparer.Ordinal) { [key] = value };
        c.PipColor = new Dictionary<string, string>(PipColor, StringComparer.Ordinal);
        return c;
    }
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
    public static readonly string[] Styles = Spec.Crosshair.Styles;                 // 常驻的（default）：ring / pips（skillspec.CROSSHAIR_STYLES）
    public static readonly string[] StateStyles = { "value", "progress" };  // 按技能状态换上的（while）
    public static readonly string[] Phases = { "aim", "charge" };
    public static readonly string[] Bases = { "dim", "keep", "hide" };
    public static readonly string[] Untils = { "release", "land", "end" };              // 与 SDK 的 _CROSSHAIR_UNTILS 相同
    public static readonly string[] LandKinds = Spec.Skill.DisplacementKinds;   // 位移节点（skillspec.DISPLACEMENT_KINDS）：最后一个结束 = 落地
    public static readonly string[] EmptyModes = Spec.Crosshair.EmptyModes;     // skillspec.CROSSHAIR_EMPTY
    public const double DimAlpha = 0.35;

    // pips 样式的参数表（skillspec.PIPS_*：SDK extract、运行时 _mode 与这里同一份校验与缺省值）
    public const int PipsMaxSegments = Spec.Crosshair.PipsMaxSegments;
    public static readonly string[] PipShapes = Spec.Crosshair.PipsShapes;
    public static readonly string[] PipGroups = Spec.Crosshair.PipsGroups;
    public static readonly Dictionary<string, (double Lo, double Hi, double Default)> PipParams = Spec.Crosshair.PipsParams;
    public static readonly Dictionary<string, string> PipColors = Spec.Crosshair.PipsColors;
    public static readonly string[] PipAutoColors = Spec.Crosshair.PipsAutoColors;
    public const string PipsEmpty = Spec.Crosshair.PipsEmpty;
    public const bool PipsHit = Spec.Crosshair.PipsHit;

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
        if (!state && e.TryGetProperty("style", out var ps) && ps.ValueKind == JsonValueKind.String && ps.GetString() == "pips") return ParsePips(e);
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

    /// <summary>
    ///     pips 样式（常驻的那一项）：先填规格的缺省值，再读顶层（style / skill / segments / hit / empty / hit_color / warn_color / outline_color）
    ///     与三个分组（dot / bar / pips：各自的参数名是 Spec.Crosshair.PipsParams / PipsColors 里 "组." 开头的，pips 另有 shape）。范围与颜色在 CheckPips 里查。
    /// </summary>
    static CrosshairSpec ParsePips(JsonElement e)
    {
        var c = new CrosshairSpec { Style = "pips" }.WithDefaults();
        foreach (var p in e.EnumerateObject())
        {
            var v = p.Value;
            switch (p.Name)
            {
                case "style": break;
                case "skill": if (v.ValueKind == JsonValueKind.Number && v.TryGetInt32(out var sid)) c.Skill = sid; else Bad(c, p.Name); break;
                case "segments":
                    if (v.ValueKind == JsonValueKind.String && v.GetString() == "charges") c.Segments = 0;
                    else if (v.ValueKind == JsonValueKind.Number && v.TryGetInt32(out var n) && n >= 1 && n <= PipsMaxSegments) c.Segments = n;
                    else c.ParseError ??= $"segments 必须是 \"charges\" 或 1–{PipsMaxSegments} 的整数（pips 最多 {PipsMaxSegments} 段）";
                    break;
                case "hit":
                    if (v.ValueKind is JsonValueKind.True or JsonValueKind.False) c.Hit = v.GetBoolean();
                    else Bad(c, p.Name);
                    break;
                case "empty": c.Empty = v.ValueKind == JsonValueKind.String ? v.GetString() : Bad(c, p.Name); break;
                case "hit_color": c.HitColor = v.ValueKind == JsonValueKind.String ? v.GetString() : Bad(c, p.Name); break;
                case "warn_color": c.WarnColor = v.ValueKind == JsonValueKind.String ? v.GetString() : Bad(c, p.Name); break;
                case "outline_color": c.OutlineColor = v.ValueKind == JsonValueKind.String ? v.GetString() : Bad(c, p.Name); break;
                default:
                    if (Array.IndexOf(PipGroups, p.Name) >= 0) ParsePipGroup(c, p.Name, v);
                    else c.ParseError ??= $"不认识的参数 '{p.Name}'（pips 样式可用：style / skill / segments / {string.Join(" / ", PipGroups)} / hit / empty / hit_color / warn_color / outline_color）";
                    break;
            }
        }

        return c;
    }

    static void ParsePipGroup(CrosshairSpec c, string group, JsonElement v)
    {
        if (v.ValueKind != JsonValueKind.Object)
        {
            c.ParseError ??= $"{group} 必须是对象（{{\"参数\": 值, ...}}）";
            return;
        }

        foreach (var p in v.EnumerateObject())
        {
            var key = group + "." + p.Name;
            if (group == "pips" && p.Name == "shape") c.PipShape = p.Value.ValueKind == JsonValueKind.String ? p.Value.GetString() : Bad(c, key);
            else if (PipParams.ContainsKey(key)) c.Pip[key] = Num(c, key, p.Value);
            else if (PipColors.ContainsKey(key)) c.PipColor[key] = p.Value.ValueKind == JsonValueKind.String ? p.Value.GetString() : Bad(c, key);
            else c.ParseError ??= $"不认识的参数 '{key}'";
        }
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
        if (Array.IndexOf(Styles, c.Style) < 0) return $"crosshair 的 style '{c.Style}' 不认识（{string.Join(" / ", Styles)}）";
        var bound = false;
        foreach (var kv in row.Keys)
            if (kv.Value.Skill == c.Skill) bound = true;
        if (!bound) return $"crosshair 的 skill {c.Skill} 不在形态的按键表里";
        if (c.IsPips) return CheckPips(c);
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

    /// <summary>pips 的范围、形状、颜色、空仓反馈（与 SDK 的 skillspec.check_crosshair_pips 同一张表、同样的规则）。</summary>
    static string CheckPips(CrosshairSpec c)
    {
        foreach (var kv in PipParams)
        {
            var v = c.P(kv.Key);
            if (double.IsNaN(v) || v < kv.Value.Lo || v > kv.Value.Hi) return $"crosshair 的 {kv.Key} 必须在 [{kv.Value.Lo}, {kv.Value.Hi}] 内";
        }

        if (Array.IndexOf(PipShapes, c.PipShape) < 0) return $"crosshair 的 pips.shape '{c.PipShape}' 不认识（{string.Join(" / ", PipShapes)}）";
        if (c.Segments > PipsMaxSegments) return $"crosshair 的 segments 最多 {PipsMaxSegments}";
        if (Array.IndexOf(EmptyModes, c.Empty) < 0) return $"crosshair 的 empty '{c.Empty}' 不认识（{string.Join(" / ", EmptyModes)}）";
        foreach (var kv in PipColors)
        {
            var v = kv.Key == "hit_color" ? c.HitColor : kv.Key == "warn_color" ? c.WarnColor : kv.Key == "outline_color" ? c.OutlineColor : c.PipColor.GetValueOrDefault(kv.Key, kv.Value);
            var auto = Array.IndexOf(PipAutoColors, kv.Key) >= 0;
            if (!(auto && v == "auto") && !TryColor(v, out _)) return $"crosshair 的 {kv.Key} '{v}' 不是 #RRGGBB / #RRGGBBAA{(auto ? " / auto" : "")}";
        }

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
    public static int SegmentCount(CrosshairSpec c, int maxCharges) =>
        Math.Max(1, Math.Min(c.IsPips ? PipsMaxSegments : MaxSegments, c.Segments > 0 ? c.Segments : maxCharges));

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

    // ---- pips 样式：每段的填充、反馈后的样子、配色（纯计算；ModCrosshair 每帧照着画）----

    /// <summary>
    ///     pips 每段的填充：Lit = 这一段是不是可用的整发（前 left 段 1、其余 0，与圆环的外段同一规则 <see cref="Fills" />）；
    ///     Recharge = 恢复进度，只画在"下一个将被点亮的那一段"（第 left 段，<see cref="Recharge" />），从左往右 0..1；满仓 / 那一段不显示时都是 0。
    ///     只看剩几格与进度，不依赖每格恢复时间的具体数值。
    /// </summary>
    public static (double Lit, double Recharge)[] PipStates(int n, int max, int left, double progress)
    {
        var fills = Fills(n, max, left, progress);
        var (ri, rf) = Recharge(n, max, left, progress);
        var s = new (double Lit, double Recharge)[fills.Length];
        for (var i = 0; i < s.Length; i++) s[i] = (fills[i], i == ri ? rf : 0);
        return s;
    }

    /// <summary>
    ///     这一帧每段的样子：<see cref="PipStates" /> 叠上反馈（<see cref="CrosshairFx" />）——刚暗掉的那一段在收缩脉冲里从亮淡到暗（Lit = 剩余亮度）、缩小再弹回（Scale）；
    ///     刚充好的那一段闪一下（Flash 1 -> 0）、略放大。时间按绝对时间算（与帧率无关）。
    /// </summary>
    public static PipVisual[] PipVisuals(int n, int max, int left, double progress, CrosshairFx fx, double now)
    {
        var st = PipStates(n, max, left, progress);
        var v = new PipVisual[st.Length];
        for (var i = 0; i < v.Length; i++)
        {
            var (pulse, fade) = fx.Shrink(i, now);
            var pop = fx.Pop(i, now);
            if (!(pop >= 0 && pop <= 1)) pop = 0;
            v[i].Lit = Math.Max(st[i].Lit, fade);
            v[i].Recharge = st[i].Lit >= 1 ? 0 : st[i].Recharge;
            v[i].Scale = 1 - CrosshairFx.ShrinkDepth * pulse + CrosshairFx.PopGrow * pop;
            v[i].Flash = pop;
        }

        return v;
    }

    public const double PipGlowAlpha = 0.55, PipFlashWhite = 0.6, PipWarnMix = 0.85;

    /// <summary>
    ///     pips 的配色（RGBA 0..1）：写死的颜色照写；auto = 原版准星颜色（vanilla，玩家在设置里选的）的 RGB、不透明度沿用这一项缺省值的；
    ///     hit_color 的 auto = 原版命中颜色（vanillaHit）。
    /// </summary>
    public static PipPalette ResolvePips(CrosshairSpec s, (double R, double G, double B) vanilla, (double R, double G, double B) vanillaHit)
    {
        Rgba Of(string key, string value, (double R, double G, double B) auto)
        {
            var def = PipColors.TryGetValue(key, out var d) ? d : "#FFFFFF";
            if (value == "auto")
                return new Rgba(auto.R, auto.G, auto.B, TryColor(def, out var dc) ? dc.A : 1);
            if (TryColor(value, out var c) || TryColor(def, out c)) return new Rgba(c.R, c.G, c.B, c.A);
            return new Rgba(auto.R, auto.G, auto.B, 1);
        }

        string G(string key) => s.PipColor.TryGetValue(key, out var v) ? v : PipColors.GetValueOrDefault(key, "auto");
        return new PipPalette
        {
            Dot = Of("dot.color", G("dot.color"), vanilla), Bar = Of("bar.color", G("bar.color"), vanilla), Lit = Of("pips.lit", G("pips.lit"), vanilla),
            Dim = Of("pips.dim", G("pips.dim"), vanilla), Recharge = Of("pips.recharge", G("pips.recharge"), vanilla), Hit = Of("hit_color", s.HitColor, vanillaHit),
            Warn = Of("warn_color", s.WarnColor, vanilla), Outline = Of("outline_color", s.OutlineColor, (0, 0, 0))
        };
    }

    /// <summary>
    ///     一段此刻的颜色：底槽 = dim；亮段 = lit × 亮度（闪光时泛白）；恢复填充 = recharge；柔光 = 亮段的颜色、不透明度 glow × PipGlowAlpha × (亮度 + 闪光)；
    ///     空仓的警示（warn 0..1）把底槽换成警示色、亮段 / 恢复 / 柔光偏向警示色——整条变红。
    /// </summary>
    public static PipPaint PaintPip(PipPalette p, PipVisual v, double warn, double glow)
    {
        warn = Clamp01(warn);
        var lit01 = Clamp01(v.Lit);
        var flash = Clamp01(v.Flash);
        var lit = Rgba.Lerp(p.Lit, new Rgba(1, 1, 1, 1), PipFlashWhite * flash);
        lit = Rgba.Lerp(lit, p.Warn.WithAlpha(lit.A), PipWarnMix * warn);
        var track = Rgba.Lerp(p.Dim, p.Warn.WithAlpha(Math.Max(p.Dim.A, 0.55)), warn);
        var glowA = Clamp01(Clamp01(glow) * PipGlowAlpha * (lit01 + 0.6 * flash));
        return new PipPaint
        {
            Track = track,
            Fill = lit.WithAlpha(lit.A * lit01),
            Recharge = Rgba.Lerp(p.Recharge, p.Warn.WithAlpha(p.Recharge.A), PipWarnMix * warn),
            Glow = lit.WithAlpha(glowA),
            Outline = p.Outline
        };
    }

    /// <summary>横杠与两端点此刻的颜色：平时 bar.color，空仓警示时换成警示色（不透明度至少 0.8）。</summary>
    public static Rgba PaintBar(PipPalette p, double warn) => Rgba.Lerp(p.Bar, p.Warn.WithAlpha(Math.Max(p.Bar.A, 0.8)), Clamp01(warn));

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

    /// <summary>夹到 0..1；NaN 当 0（算出异常的数不能变成 NaN 颜色 / 填充）。</summary>
    internal static double Clamp01(double v) => double.IsNaN(v) || v < 0 ? 0 : v > 1 ? 1 : v;
}

/// <summary>RGBA（0..1）：pips 的配色在纯逻辑里算（ModCrosshair 换成 UnityEngine.Color）。</summary>
public readonly struct Rgba
{
    public readonly double R, G, B, A;

    public Rgba(double r, double g, double b, double a)
    {
        R = r;
        G = g;
        B = b;
        A = a;
    }

    public Rgba WithAlpha(double a) => new(R, G, B, a);

    /// <summary>插值；t 夹到 0..1、NaN 当 0（不画出 NaN 颜色）。</summary>
    public static Rgba Lerp(Rgba a, Rgba b, double t)
    {
        t = CrosshairModel.Clamp01(t);
        return new Rgba(a.R + (b.R - a.R) * t, a.G + (b.G - a.G) * t, a.B + (b.B - a.B) * t, a.A + (b.A - a.A) * t);
    }

    public override string ToString() => FormattableString.Invariant($"({R:0.###},{G:0.###},{B:0.###},{A:0.###})");
}

/// <summary>pips 解析好的配色（<see cref="CrosshairModel.ResolvePips" />）。</summary>
public sealed class PipPalette
{
    public Rgba Dot, Bar, Lit, Dim, Recharge, Hit, Warn, Outline;
}

/// <summary>pips 一段这一帧的样子（<see cref="CrosshairModel.PipVisuals" />）：亮度 0..1、恢复填充 0..1、缩放、闪光 0..1。</summary>
public struct PipVisual
{
    public double Lit, Recharge, Scale, Flash;
}

/// <summary>pips 一段这一帧各层的颜色（<see cref="CrosshairModel.PaintPip" />）。</summary>
public struct PipPaint
{
    public Rgba Glow, Outline, Track, Fill, Recharge;
}

/// <summary>
///     准星的一个图层（<see cref="CrosshairLayout.Plan" /> 给出）：路径（相对准星根，"/" 分隔）、种类、尺寸（1920x1080 参考分辨率的单位）、相对上一层的位置（单位，y 向上）、
///     建好时是否激活、建好时的不透明度、所属的按状态换上的项（null = 常驻 / 切枪提示）。
/// </summary>
public sealed class CrosshairLayer
{
    public string Path, Kind;           // Kind：group（只有 RectTransform / CanvasGroup）/ image / text
    public double W, H, X, Y;
    public bool Active = true;
    public double Alpha = 1;
    public string State;
}

/// <summary>运行时量到的一个图层（ModCrosshair 每次排版核对时遍历出来，日志 crosshair layout 的 layers=[…]）：屏幕像素尺寸、是否激活、实际不透明度（含上层 CanvasGroup）。</summary>
public readonly struct CrosshairLayerInfo
{
    public readonly string Path;
    public readonly double W, H, Alpha;
    public readonly bool Active;

    public CrosshairLayerInfo(string path, double w, double h, bool active, double alpha)
    {
        Path = path;
        W = w;
        H = h;
        Active = active;
        Alpha = alpha;
    }
}

/// <summary>
///     形态准星的版面（纯计算，ModCrosshair 建图层时用的就是这里的数；loader.tests 按多种分辨率核对）：
///     准星画在自己的覆盖层 Canvas（UiKit.NewOverlayCanvas：参考 1920x1080、宽高各占一半匹配 UiScale.HudMatch）上，所有图层锚在中心、尺寸显式给出，
///     不读画布的 rect（新建的 Canvas 在 CanvasScaler 跑之前 rect 是 0），屏幕上的大小 = 单位 × UiScale.Factor(屏幕宽, 屏幕高, HudMatch)。
///     另有：画布就绪判断（首帧 0×0 时不画、等下一帧）、图层超尺寸判断（屏幕高度的 25%）、日志里图层清单的汇总。
/// </summary>
public static class CrosshairLayout
{
    public const double OversizeFraction = UiOversize.Fraction;
    public const double TickX0 = 20, TickStep = 12, ArmLen = 10, ArmThick = 2.6, ArmAngle = 40;     // 箭头：最内一个离中心多远、间距、短杠长 / 粗、张角（单位 / 度）
    public const double ToastW = 160, ToastH = 70, ToastIconW = 120, ToastIconH = 40, ToastNameW = 240, ToastNameH = 24, ToastGap = 44;
    public const double TextW = 220, TextLine = 1.4;            // 数字的文本框：宽、高 = 字号 × TextLine
    public const double HitLongBack = 7, HitShortBack = 2.6, HitLong = 6.5, HitShort = 2.2;

    /// <summary>常驻圆环的外沿（圆环半径 + 半个线宽 + 描边）：数在它上方、箭头 / 切枪提示在它下方。</summary>
    public static double RingOuter(CrosshairSpec s) => s.Size + s.Thickness / 2 + s.Outline;

    /// <summary>常驻圆环贴图的半边长（外沿再留 2 个单位的抗锯齿边）：每段的描边 / 底槽 / 亮段、恢复弧都是这个大小的正方形。</summary>
    public static double RingHalf(CrosshairSpec s) => RingOuter(s) + 2;

    /// <summary>中心点的直径与描边：ring 是 dot / outline，pips 是 dot.size / dot.outline。</summary>
    public static double DotDiameter(CrosshairSpec s) => s.IsPips ? s.P("dot.size") : s.Dot;

    public static double CenterOutline(CrosshairSpec s) => s.IsPips ? s.P("dot.outline") : s.Outline;

    /// <summary>中心点贴图的半边长（直径的一半 + 描边 + 1.5）。</summary>
    public static double DotHalf(CrosshairSpec s) => DotDiameter(s) / 2 + CenterOutline(s) + 1.5;

    /// <summary>恢复进度弧（外圈内侧一条更细的弧）的内外半径；放不下（圆环太小）时 null。</summary>
    public static (double Inner, double Outer)? RechargeBand(CrosshairSpec s)
    {
        var rt = Math.Max(1, s.Thickness * 0.45);
        var rr = s.Size - s.Thickness / 2 - s.Outline - rt / 2 - 1.5;
        return rr - rt / 2 > 1 ? (rr - rt / 2, rr + rt / 2) : null;
    }

    /// <summary>四个命中角标离中心的距离：ring 按圆环半径；pips 紧贴在中心点外面。</summary>
    public static double HitDist(CrosshairSpec s) => s.IsPips ? Math.Max(6, DotDiameter(s) / 2 + CenterOutline(s) + 4) : Math.Max(5, s.Size * 0.42);

    /// <summary>
    ///     准星中心那一团的外沿：ring 是圆环外沿；pips 是命中角标的外沿（中心点 + 角标）。按状态换上的数在它上方、箭头在它下方，
    ///     pips 的横杠在中心下方 bar.offset（≥ 16），不会与箭头一行相碰。
    /// </summary>
    public static double CenterOuter(CrosshairSpec s) => s.IsPips ? HitDist(s) + HitLong / 2 + CenterOutline(s) + 1 : RingOuter(s);

    /// <summary>第 k 个命中角标（斜 45° 的短线）的位置与旋转（度）。</summary>
    public static (double X, double Y, double Rot) Hit(CrosshairSpec s, int k)
    {
        var ang = 45 + 90 * k;
        var rad = ang * Math.PI / 180;
        var d = HitDist(s);
        return (Math.Sin(rad) * d, Math.Cos(rad) * d, -ang);
    }

    /// <summary>progress 样式的进度环贴图半边长（比常驻圆环大一圈；留 10 个单位给蓄满时的光圈）。</summary>
    public static double ProgressHalf(CrosshairSpec look) => look.Size + look.Thickness / 2 + look.Outline + 10;

    /// <summary>value 样式：数的中心高度（常驻圆环外沿之上）。</summary>
    public static double ValueTextY(CrosshairSpec ring, CrosshairSpec look) => CenterOuter(ring) + 4 + look.FontSize * 0.5;

    /// <summary>progress 样式：环上方的数的中心高度。</summary>
    public static double ProgressTextY(CrosshairSpec look) => look.Size + look.Thickness + look.FontSize * 0.5 + 6;

    /// <summary>value 样式：箭头一行的中心高度（常驻圆环外沿之下）。</summary>
    public static double TickY(CrosshairSpec ring) => -(CenterOuter(ring) + 9);

    /// <summary>数背后那块柔光的大小。</summary>
    public static (double W, double H) GlowSize(double fontSize) => (84 + fontSize, 34 + fontSize * 0.6);

    /// <summary>数的文本框大小。</summary>
    public static (double W, double H) TextSize(double fontSize) => (TextW, fontSize * TextLine);

    /// <summary>
    ///     第 i 个箭头（由内向外）在 side 边（-1 左、1 右）的第 arm 条短杠（0 上、1 下）的中心与旋转：两条短杠在尖端相接、尖朝外（左边 "&lt;"、右边 "&gt;"）。
    /// </summary>
    public static (double X, double Y, double Rot) Arm(int i, int side, int arm, double tickY)
    {
        var rad = ArmAngle * Math.PI / 180;
        var tipX = side * (TickX0 + i * TickStep + ArmLen * Math.Cos(rad) * 0.5);
        var up = arm == 0 ? 1 : -1;
        var half = (ArmLen - ArmThick) / 2;
        return (tipX - side * half * Math.Cos(rad), tickY + up * half * Math.Sin(rad), -side * up * ArmAngle);
    }

    /// <summary>切枪提示的中心高度：ring 在倍率箭头的下方；pips 在横杠与充能段的下方（按未缩小的版面算）。</summary>
    public static double ToastY(CrosshairSpec ring) => ring.IsPips ? -(ring.P("bar.offset") + PipsBelowBar(ring) + 6) - ToastH / 2 : -RingOuter(ring) - ToastGap;

    /// <summary>按技能状态换上的那一项的根节点名（"state_9082_aim"）。</summary>
    public static string StateRootName(string key) => "state_" + (key ?? "").Replace(':', '_');

    /// <summary>
    ///     建好时的全部图层（ModCrosshair.Build 建出来的就是这些：名字、尺寸、激活与不透明度一一对应）。segments：常驻圆环此刻分几段。
    ///     建好时能看见的只有常驻圆环（描边 / 底槽 / 亮段、恢复弧、中心点）；命中角标、按状态换上的每一项（根节点不激活）、切枪提示（整组不透明度 0）一律看不见，
    ///     直到进入对应状态。
    /// </summary>
    public static List<CrosshairLayer> Plan(CrosshairSpec spec, int segments, double fit = 1)
    {
        var L = new List<CrosshairLayer>();
        void Add(string path, string kind, double w, double h, bool active = true, double alpha = 1, string state = null, double x = 0, double y = 0) =>
            L.Add(new CrosshairLayer { Path = path, Kind = kind, W = w, H = h, X = x, Y = y, Active = active, Alpha = alpha, State = state });

        Add("base", "group", 10, 10);
        if (spec.IsPips) PlanPips(spec, Math.Max(0, segments), fit, Add);
        else
        {
            var half = RingHalf(spec);
            Add("base/ring", "group", half * 2, half * 2);
            for (var i = 0; i < Math.Max(0, segments); i++)
            {
                if (spec.Outline > 0) Add($"base/ring/outline{i}", "image", half * 2, half * 2);
                Add($"base/ring/track{i}", "image", half * 2, half * 2);
                Add($"base/ring/fill{i}", "image", half * 2, half * 2);
            }

            if (segments > 0 && RechargeBand(spec) != null) Add("base/ring/recharge", "image", half * 2, half * 2);
        }

        var co = CenterOutline(spec);
        for (var k = 0; k < 4; k++)
        {
            var (hx, hy, _) = Hit(spec, k);
            Add($"base/hit_back{k}", "image", HitShortBack + co * 2, HitLongBack + co * 2, alpha: 0, x: hx, y: hy);
            Add($"base/hit{k}", "image", HitShort, HitLong, alpha: 0, x: hx, y: hy);
        }

        if (DotDiameter(spec) > 0)
        {
            var dh = DotHalf(spec);
            if (co > 0) Add("base/dot_outline", "image", dh * 2, dh * 2);
            Add("base/dot", "image", dh * 2, dh * 2);
        }

        foreach (var st in spec.While)
        {
            var look = st.Look;
            var root = StateRootName(st.Key);
            Add(root, "group", 10, 10, active: false, state: st.Key);
            if (look.Style == "value")
            {
                var (gw, gh) = GlowSize(look.FontSize);
                var (tw, th) = TextSize(look.FontSize);
                Add(root + "/glow", "image", gw, gh, alpha: 0, state: st.Key);
                Add(root + "/shadow", "text", tw, th, state: st.Key);
                Add(root + "/value", "text", tw, th, state: st.Key);
                for (var i = 0; i < look.Ticks; i++)
                for (var side = -1; side <= 1; side += 2)
                for (var arm = 0; arm < 2; arm++)
                {
                    Add($"{root}/tick{i}_{side}_glow{arm}", "image", ArmLen + 8, ArmThick + 8, alpha: 0, state: st.Key);
                    if (look.Outline > 0) Add($"{root}/tick{i}_{side}_edge{arm}", "image", ArmLen + look.Outline * 2, ArmThick + look.Outline * 2, state: st.Key);
                    Add($"{root}/tick{i}_{side}_arm{arm}", "image", ArmLen, ArmThick, state: st.Key);
                }
            }
            else
            {
                var h = ProgressHalf(look);
                if (look.Outline > 0) Add(root + "/outline", "image", h * 2, h * 2, state: st.Key);
                Add(root + "/track", "image", h * 2, h * 2, state: st.Key);
                Add(root + "/fill", "image", h * 2, h * 2, state: st.Key);
                Add(root + "/shock", "image", h * 2, h * 2, alpha: 0, state: st.Key);
                if (look.Value != null)
                {
                    var (tw, th) = TextSize(look.FontSize);
                    Add(root + "/shadow", "text", tw, th, state: st.Key);
                    Add(root + "/value", "text", tw, th, state: st.Key);
                }
            }
        }

        Add("weapon_toast", "group", ToastW, ToastH, alpha: 0, y: ToastY(spec));
        Add("weapon_toast/icon", "image", ToastIconW, ToastIconH, y: 8);
        Add("weapon_toast/name", "text", ToastNameW, ToastNameH, y: -22);
        return L;
    }

    // ---- pips 样式的版面：中心点（同 ring 的画法）+ 正下方 bar.offset 处一条横杠（左右两半、两端圆点）+ 横杠中间并排 N 段 ----

    public const double PipGlowPad = 6;                 // 亮段的柔光比段向外多出的单位
    public const double PipPad = PipGlowPad + 2;        // 每段贴图四周的留白（柔光 + 抗锯齿）：柔光 / 描边 / 底槽 / 亮段 / 恢复填充都是同一个大小的贴图
    public const double BarGap = 4;                     // 横杠与最外一段之间的空隙
    public const double FitMargin = 0.995;              // 适配时再留 0.5%（浮点误差不至于压线触发超尺寸兜底）

    /// <summary>
    ///     第 i 段（从左数，0..n-1）的中心（单位，相对准星中心，y 向上；未缩小）：横向等距（宽 + spacing）、以中心对称；
    ///     纵向在横杠上（-bar.offset）再按抛物线抬高 arc × (1 - (x / 最外一段的 x)²)——最外两段压在横杠上、越靠中间越高（arc 为负则越低）；一段或两段时都在横杠上。
    /// </summary>
    public static (double X, double Y) PipCenter(CrosshairSpec s, int i, int n)
    {
        var step = s.P("pips.width") + s.P("pips.spacing");
        var x = (i - (n - 1) / 2.0) * step;
        var xo = (n - 1) / 2.0 * step;
        var lift = xo > 1e-9 ? s.P("pips.arc") * (1 - x / xo * (x / xo)) : 0;
        return (x, -s.P("bar.offset") + lift);
    }

    /// <summary>每段贴图的大小（未缩小）：段的宽高 + 四周 PipPad。</summary>
    public static (double W, double H) PipBox(CrosshairSpec s) => (s.P("pips.width") + 2 * PipPad, s.P("pips.height") + 2 * PipPad);

    /// <summary>一排 n 段的半宽（最外一段的外沿，不含柔光）。</summary>
    public static double PipsRowHalf(CrosshairSpec s, int n) => n <= 0 ? 0 : (n * s.P("pips.width") + (n - 1) * s.P("pips.spacing")) / 2;

    /// <summary>横杠的一半：从最外一段外沿 + BarGap（Inner）到端点（Outer = 全长的一半）；线宽为 0、或横杠比整排段还短（放不下）时 null。</summary>
    public static (double Inner, double Outer)? BarHalf(CrosshairSpec s, int n)
    {
        var inner = PipsRowHalf(s, n) + BarGap;
        var outer = s.P("bar.length") / 2;
        return s.P("bar.thickness") > 0 && outer - inner >= 1 ? (inner, outer) : null;
    }

    /// <summary>端点圆点贴图的半边长（直径的一半 + 描边 + 1.5，同中心点）。</summary>
    public static double EndHalf(CrosshairSpec s) => s.P("bar.end_dots") / 2 + s.P("pips.outline") + 1.5;

    /// <summary>横杠以下还要多少（未缩小）：段的下半 + 描边、端点半径 + 描边、半个线宽 + 描边取最大。</summary>
    public static double PipsBelowBar(CrosshairSpec s) =>
        Math.Max(Math.Max(s.P("pips.height") / 2, s.P("bar.end_dots") / 2), s.P("bar.thickness") / 2) + s.P("pips.outline");

    static void PlanPips(CrosshairSpec s, int n, double fit, Action<string, string, double, double, bool, double, string, double, double> add)
    {
        var k = CrosshairLayout.Finite(fit) && fit > 0 ? fit : 1;
        var o = s.P("pips.outline");
        var y = -s.P("bar.offset");
        add("base/strip", "group", 10, 10, true, 1, null, 0, 0);
        var bh = BarHalf(s, n);
        if (bh != null)
        {
            var (inner, outer) = bh.Value;
            var len = outer - inner;
            var t = s.P("bar.thickness");
            for (var side = 0; side < 2; side++)
            {
                var cx = (side == 0 ? -1 : 1) * (inner + outer) / 2;
                if (o > 0) add($"base/strip/bar_edge{side}", "image", (len + 2 * o) * k, (t + 2 * o) * k, true, 1, null, cx * k, y * k);
                add($"base/strip/bar{side}", "image", len * k, t * k, true, 1, null, cx * k, y * k);
            }
        }

        if (s.P("bar.end_dots") > 0 && s.P("bar.length") > 0)
        {
            var eh = EndHalf(s);
            for (var side = 0; side < 2; side++)
            {
                var cx = (side == 0 ? -1 : 1) * s.P("bar.length") / 2;
                if (o > 0) add($"base/strip/end_edge{side}", "image", eh * 2 * k, eh * 2 * k, true, 1, null, cx * k, y * k);
                add($"base/strip/end{side}", "image", eh * 2 * k, eh * 2 * k, true, 1, null, cx * k, y * k);
            }
        }

        var (bw, bhh) = PipBox(s);
        for (var i = 0; i < n; i++)
        {
            var (px, py) = PipCenter(s, i, n);
            var root = $"base/strip/pip{i}";
            add(root, "group", bw * k, bhh * k, true, 1, null, px * k, py * k);
            add(root + "/glow", "image", bw * k, bhh * k, true, 0, null, 0, 0);
            if (o > 0) add(root + "/outline", "image", bw * k, bhh * k, true, 1, null, 0, 0);
            add(root + "/track", "image", bw * k, bhh * k, true, 1, null, 0, 0);
            add(root + "/fill", "image", bw * k, bhh * k, true, 1, null, 0, 0);
            add(root + "/recharge", "image", bw * k, bhh * k, true, 1, null, 0, 0);
        }
    }

    /// <summary>
    ///     适配：整个准星（中心点 / 命中角标、横杠与端点、各段含柔光；按 <see cref="Plan" /> 的图层框量）在这个屏幕上不超过屏幕较短边的 25%。
    ///     超了就把横杠与各段（尺寸、位置一起）乘 k 缩小（中心点不缩），k 取放得下的最大值（≤ 1）。屏幕尺寸不是有限正数时给 1。
    ///     例：示例拳师（横杠 256、端点 5）在 16:9 的任何分辨率都是 1，在 3440x1440 约 0.87（HUD 画布宽高各占一半匹配，21:9 上单位更大）。
    /// </summary>
    public static double PipsFit(CrosshairSpec s, int n, double screenW, double screenH)
    {
        if (!Finite(screenW) || !Finite(screenH) || screenW <= 0 || screenH <= 0) return 1;
        var f = UiScale.Factor((float)screenW, (float)screenH, UiScale.HudMatch);
        if (!(f > 0)) return 1;
        var limit = OversizeFraction * Math.Min(screenW, screenH) / f * FitMargin;
        var plan = Plan(s, n, 1);
        double cx0 = 0, cy0 = 0, cx1 = 0, cy1 = 0, sx0 = 0, sy0 = 0, sx1 = 0, sy1 = 0;
        foreach (var l in plan)
        {
            if (l.Kind == "group" || !l.Path.StartsWith("base/", StringComparison.Ordinal)) continue;
            var (ax, ay) = Absolute(plan, l);
            var strip = l.Path.StartsWith("base/strip/", StringComparison.Ordinal);
            if (strip)
            {
                sx0 = Math.Min(sx0, ax - l.W / 2);
                sx1 = Math.Max(sx1, ax + l.W / 2);
                sy0 = Math.Min(sy0, ay - l.H / 2);
                sy1 = Math.Max(sy1, ay + l.H / 2);
            }
            else
            {
                cx0 = Math.Min(cx0, ax - l.W / 2);
                cx1 = Math.Max(cx1, ax + l.W / 2);
                cy0 = Math.Min(cy0, ay - l.H / 2);
                cy1 = Math.Max(cy1, ay + l.H / 2);
            }
        }

        bool Fits(double k) => Math.Max(cx1, k * sx1) - Math.Min(cx0, k * sx0) <= limit && Math.Max(cy1, k * sy1) - Math.Min(cy0, k * sy0) <= limit;
        if (Fits(1)) return 1;
        double lo = 0, hi = 1;                 // 宽高都随 k 单调不减（中心那一团跨着原点）：二分出放得下的最大 k
        for (var it = 0; it < 50; it++)
        {
            var mid = (lo + hi) / 2;
            if (Fits(mid)) lo = mid;
            else hi = mid;
        }

        return Math.Max(lo, 0.01);
    }

    /// <summary>
    ///     每段的形状（段自己的坐标，单位，中心在原点，y 向上）：多边形顶点（逆时针）+ 圆角半径（顶点已向内收了这么多，画时把距离减去它）。
    ///     chevron：朝右的箭形（右端尖、左边内凹，尖的深度 = min(高 / 2, 宽 / 3)）；slant：向右倾的平行四边形（上边比下边右移 min(0.8 × 高, 0.4 × 宽)）；rect：圆角矩形（圆角 0.2 × 较短边）。
    /// </summary>
    public static ((double X, double Y)[] Points, double Round) PipPolygon(string shape, double w, double h)
    {
        var hw = w / 2;
        var hh = h / 2;
        switch (shape)
        {
            case "slant":
            {
                var sk = Math.Min(0.8 * h, 0.4 * w);
                return (new[] { (-hw, -hh), (hw - sk, -hh), (hw, hh), (-hw + sk, hh) }, 0);
            }
            case "rect":
            {
                var r = 0.2 * Math.Min(w, h);
                return (new[] { (-hw + r, -hh + r), (hw - r, -hh + r), (hw - r, hh - r), (-hw + r, hh - r) }, r);
            }
            default:
            {
                var t = Math.Min(hh, w / 3);
                return (new[] { (-hw, -hh), (hw - t, -hh), (hw, 0.0), (hw - t, hh), (-hw, hh), (-hw + t, 0.0) }, 0);
            }
        }
    }

    /// <summary>
    ///     点到形状的有符号距离（单位；里面为负）：到多边形各边的最短距离，按奇偶规则定里外，再减去圆角半径。贴图生成（ModCrosshair）按它画本体 / 描边 / 柔光。
    /// </summary>
    public static double PipDistance(((double X, double Y)[] Points, double Round) poly, double x, double y)
    {
        var pts = poly.Points;
        var best = double.PositiveInfinity;
        var inside = false;
        for (int i = 0, j = pts.Length - 1; i < pts.Length; j = i++)
        {
            var (ax, ay) = pts[j];
            var (bx, by) = pts[i];
            double ex = bx - ax, ey = by - ay;
            var len2 = ex * ex + ey * ey;
            var t = len2 > 0 ? Math.Max(0, Math.Min(1, ((x - ax) * ex + (y - ay) * ey) / len2)) : 0;
            double dx = x - (ax + ex * t), dy = y - (ay + ey * t);
            best = Math.Min(best, dx * dx + dy * dy);
            if ((ay > y) != (by > y) && x < ax + (y - ay) / (by - ay) * ex) inside = !inside;
        }

        return (inside ? -Math.Sqrt(best) : Math.Sqrt(best)) - poly.Round;
    }

    /// <summary>
    ///     恢复填充（Image Filled / Horizontal、从左往右）的 fillAmount：进度 0..1 映射到段本身的横向范围（贴图两侧的留白按比例扣掉）；进度 0 / NaN 不显示。
    /// </summary>
    public static double RechargeFill(CrosshairSpec s, double progress)
    {
        var p = CrosshairModel.Clamp01(progress);
        if (p <= 0) return 0;
        var w = s.P("pips.width");
        return (PipPad + p * w) / (w + 2 * PipPad);
    }

    /// <summary>一层相对准星根的位置：自己的 X / Y 加上所有上层的（按路径找上层）。</summary>
    public static (double X, double Y) Absolute(List<CrosshairLayer> plan, CrosshairLayer layer)
    {
        double x = 0, y = 0;
        for (var p = layer.Path; p != null; p = Parent(p))
        {
            var l = p == layer.Path ? layer : plan.Find(q => q.Path == p);
            if (l == null) continue;
            x += l.X;
            y += l.Y;
        }

        return (x, y);
    }

    /// <summary>某一层（prefix）以下全部图片 / 文字图层的外框（单位，相对准星根：左、下、右、上；含原点）。</summary>
    public static (double X0, double Y0, double X1, double Y1) Bounds(List<CrosshairLayer> plan, string prefix)
    {
        double x0 = 0, y0 = 0, x1 = 0, y1 = 0;
        foreach (var l in plan)
        {
            if (l.Kind == "group" || !(l.Path == prefix || l.Path.StartsWith(prefix + "/", StringComparison.Ordinal))) continue;
            var (ax, ay) = Absolute(plan, l);
            x0 = Math.Min(x0, ax - l.W / 2);
            x1 = Math.Max(x1, ax + l.W / 2);
            y0 = Math.Min(y0, ay - l.H / 2);
            y1 = Math.Max(y1, ay + l.H / 2);
        }

        return (x0, y0, x1, y1);
    }

    /// <summary>建好时这一层看不看得见：自己与所有上层都激活、自己与上层（组）的不透明度都大于 0。</summary>
    public static bool InitiallyVisible(List<CrosshairLayer> plan, CrosshairLayer layer)
    {
        for (var p = layer.Path; p != null; p = Parent(p))
        {
            var l = plan.Find(x => x.Path == p);
            if (l == null) continue;
            if (!l.Active || l.Alpha <= 0) return false;
        }

        return true;
    }

    static string Parent(string path)
    {
        var i = path.LastIndexOf('/');
        return i < 0 ? null : path.Substring(0, i);
    }

    /// <summary>按状态换上的那一项此刻该不该激活：只有当前那一项（current = 当前项的键，null = 常驻圆环）。</summary>
    public static bool StateActive(string stateKey, string currentKey) => stateKey != null && stateKey == currentKey;

    /// <summary>屏幕上的像素尺寸 = 单位 × 画布缩放（UiScale.Factor，HUD 画布宽高各占一半匹配）。</summary>
    public static double ScreenPx(double units, double screenW, double screenH) => units * UiScale.Factor((float)screenW, (float)screenH, UiScale.HudMatch);

    /// <summary>超尺寸判断用的那一边：图片取较长边（旋转的短杠、圆环），文字取高度（文本框的宽是排版用的框，不是字形）。</summary>
    public static double Extent(string kind, double w, double h) => kind == "text" ? h : Math.Max(w, h);

    /// <summary>画布可以用来画了：尺寸已由 CanvasScaler 定好（两边都 ≥ 2）、缩放是有限正数。否则这一帧不画、等下一帧（日志 crosshair layout-wait）。</summary>
    public static bool Ready(double canvasW, double canvasH, double scale) =>
        Finite(canvasW) && Finite(canvasH) && Finite(scale) && canvasW >= 2 && canvasH >= 2 && scale > 0;

    public static bool Finite(double v) => !double.IsNaN(v) && !double.IsInfinity(v);

    /// <summary>
    ///     日志里的图层清单：每项 "路径:宽x高:on|off:不透明度"（屏幕像素）；同一层级下只差序号的（每段的 fill0 / fill1…、箭头的 tick0_-1_arm0…）合成一项
    ///     "路径×个数:最大宽x最大高:on|off|mixed(k/n):最大不透明度"，顶层节点（base / state_… / weapon_toast）不合并。
    /// </summary>
    public static string Summarize(IEnumerable<CrosshairLayerInfo> layers)
    {
        var groups = new List<(string Key, List<CrosshairLayerInfo> Items)>();
        foreach (var l in layers)
        {
            var key = GroupKey(l.Path);
            var g = groups.FindIndex(x => x.Key == key);
            if (g < 0) groups.Add((key, new List<CrosshairLayerInfo> { l }));
            else groups[g].Items.Add(l);
        }

        var parts = new List<string>();
        foreach (var (key, items) in groups)
        {
            double w = 0, h = 0, a = 0;
            var on = 0;
            foreach (var x in items)
            {
                w = Math.Max(w, Finite(x.W) ? x.W : double.PositiveInfinity);
                h = Math.Max(h, Finite(x.H) ? x.H : double.PositiveInfinity);
                a = Math.Max(a, Finite(x.Alpha) ? x.Alpha : 0);
                if (x.Active) on++;
            }

            var act = on == items.Count ? "on" : on == 0 ? "off" : $"mixed({on}/{items.Count})";
            var name = items.Count == 1 ? items[0].Path : $"{key}×{items.Count}";
            parts.Add($"{name}:{Px(w)}x{Px(h)}:{act}:{a.ToString("0.00", CultureInfo.InvariantCulture)}");
        }

        return "[" + string.Join(", ", parts) + "]";
    }

    static string Px(double v) => Finite(v) ? v.ToString("0", CultureInfo.InvariantCulture) : "inf";

    static readonly System.Text.RegularExpressions.Regex Digits = new(@"-?\d+");

    static string GroupKey(string path)
    {
        var i = path.LastIndexOf('/');
        return i < 0 ? path : path.Substring(0, i + 1) + Digits.Replace(path.Substring(i + 1), "#");
    }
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
///     某一格充满 -> 这一格 PopTime 秒的提亮；某一格用掉（pips）-> 这一格 ShrinkTime 秒的收缩脉冲（缩小再弹回，同时从亮淡到暗）。
///     用掉 / 充满由 <see cref="Charges" /> 比较前后两次的可用格数得出（只认实际的读数，不按按键预测）。
/// </summary>
public sealed class CrosshairFx
{
    public const double MaxKick = 1.6, EmptyTime = 0.3, HitTime = 0.2, PopTime = 0.25, ShakeAmp = 4, ShakeHz = 18;
    public const double ShrinkTime = 0.22, ShrinkDepth = 0.35, PopGrow = 0.18;      // pips：收缩脉冲的时长、最深缩多少；充满闪光时放大多少
    public double Recover = 0.15;
    double kick, kickAt = double.NegativeInfinity, emptyAt = double.NegativeInfinity, hitAt = double.NegativeInfinity;
    readonly Dictionary<int, double> popAt = new();
    readonly Dictionary<int, double> lostAt = new();
    int lastLeft = -1, lastMax = -1;

    /// <summary>
    ///     每帧报一次此刻的可用格数（left / max）与画了几段（n）：比上一次少了 -> 少掉的那几段（第 left..上一次 left-1 段，即最右边的亮段）记为用掉（收缩脉冲）；
    ///     多了 -> 多出的那几段记为充满（闪光）。第一次读数、格数上限变了（觉醒 / 秘卷改了格数）不算。只记 n 以内的段。返回这一帧用掉 / 充满的段。
    /// </summary>
    public (List<int> Lost, List<int> Gained) Charges(int left, int max, int n, double now)
    {
        var lost = new List<int>();
        var gained = new List<int>();
        if (lastLeft >= 0 && max == lastMax)
        {
            for (var g = left; g < lastLeft && g < n; g++)
            {
                lost.Add(g);
                Lost(g, now);
            }

            for (var g = lastLeft; g < left && g < n; g++)
            {
                gained.Add(g);
                Gained(g, now);
            }
        }

        lastLeft = left;
        lastMax = max;
        return (lost, gained);
    }

    /// <summary>第 segment 段用掉了：开始收缩脉冲（取消这一段还没放完的闪光）。</summary>
    public void Lost(int segment, double now)
    {
        lostAt[segment] = now;
        popAt.Remove(segment);
    }

    /// <summary>
    ///     第 segment 段的收缩脉冲：Pulse = sin(π t / ShrinkTime)（0 -> 1 -> 0，半程最深），Fade = (1 - t / ShrinkTime)²（剩余亮度，开始时 1）；
    ///     不在脉冲里（没用掉过、已结束、时间倒退 / NaN）为 (0, 0)。
    /// </summary>
    public (double Pulse, double Fade) Shrink(int segment, double now)
    {
        if (!lostAt.TryGetValue(segment, out var at)) return (0, 0);
        var dt = now - at;
        if (double.IsNaN(dt) || dt < 0 || dt >= ShrinkTime) return (0, 0);
        var u = dt / ShrinkTime;
        return (Math.Sin(Math.PI * u), (1 - u) * (1 - u));
    }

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
    /// <summary>第 segment 段充满了：开始闪光（取消这一段还没放完的收缩）。</summary>
    public void Gained(int segment, double now)
    {
        popAt[segment] = now;
        lostAt.Remove(segment);
    }

    public void Reset()
    {
        kick = 0;
        kickAt = emptyAt = hitAt = double.NegativeInfinity;
        popAt.Clear();
        lostAt.Clear();
        lastLeft = lastMax = -1;
    }

    public double Pop(int segment, double now)
    {
        if (!popAt.TryGetValue(segment, out var at)) return 0;
        var dt = now - at;
        return double.IsNaN(dt) || dt < 0 || dt >= PopTime ? 0 : 1 - dt / PopTime;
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
