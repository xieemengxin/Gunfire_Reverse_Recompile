// mod 自定义界面（gfmod.ui）在客户端的纯逻辑部分（不碰 Unity，loader.tests 离线测试）：
//  * UiMsg / UiAssembler：逻辑层 "gfmod:ui:<序号>:<片号>:<片数>:<base64>" 的分片收齐、zlib 解压（与 runtime/gfmod/_ui.encode 对应）；
//  * UiEventCodec：事件 JSON -> C2GSClientEvent 的 lstKey（[魔数, 字节数, 15 位一字...]，与 _uispec.pack_event_bytes 同一算法）；
//  * UiScreenDef：client.json 的 ui.screens 一项；UiBind：按数据展开绑定 {键} / 插值 / repeat / visible；
//  * UiLayout：锚点 + 偏移、h / v / grid 排列、窗口 / 页签的内边距，算出每个节点相对父节点左上角的矩形（y 向下）。
// 规格（控件与参数）见 runtime/gfmod/_uispec.py 与 modkit/docs/mod_ui.md。
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace GFMod.Loader;

public static class UiConst
{
    public const string Prefix = "gfmod:ui:";
    public const int EventType = 71;
    public const int EventMagic = 0x4755;
    public const int EventBits = 15;
    public const int MaxEventWords = 255;
    public const int MaxEventBytes = (MaxEventWords - 2) * EventBits / 8;
    public const float RefW = 1920f, RefH = 1080f;
    public const float WindowPadding = 36f, WindowTitle = 72f, TabHeader = 64f;
}

public static class UiMsg
{
    /// <summary>"gfmod:ui:12:0:3:xxxx" -> (序号, 片号, 片数, 数据)。</summary>
    public static bool TryParse(string text, out int seq, out int index, out int count, out string data)
    {
        seq = index = count = 0;
        data = null;
        if (text == null || !text.StartsWith(UiConst.Prefix, StringComparison.Ordinal)) return false;
        var parts = text.Substring(UiConst.Prefix.Length).Split(new[] { ':' }, 4);
        if (parts.Length != 4) return false;
        if (!int.TryParse(parts[0], NumberStyles.None, CultureInfo.InvariantCulture, out seq) ||
            !int.TryParse(parts[1], NumberStyles.None, CultureInfo.InvariantCulture, out index) ||
            !int.TryParse(parts[2], NumberStyles.None, CultureInfo.InvariantCulture, out count)) return false;
        if (count < 1 || index < 0 || index >= count) return false;
        data = parts[3];
        return true;
    }

    public static string Decode(string base64)
    {
        var z = Convert.FromBase64String(base64);
        using var src = new MemoryStream(z);
        using var zs = new ZLibStream(src, CompressionMode.Decompress);
        using var dst = new MemoryStream();
        zs.CopyTo(dst);
        return Encoding.UTF8.GetString(dst.ToArray());
    }
}

/// <summary>按序号收齐分片；收齐返回整条 JSON。超时（秒）的残片丢弃。</summary>
public sealed class UiAssembler
{
    sealed class Pending { public string[] Parts; public int Got; public double Since; }

    readonly Dictionary<int, Pending> pending = new();
    public double Timeout = 5.0;
    public int Dropped;

    public string Add(int seq, int index, int count, string data, double now)
    {
        Expire(now);
        if (!pending.TryGetValue(seq, out var p) || p.Parts.Length != count) pending[seq] = p = new Pending { Parts = new string[count], Since = now };
        if (p.Parts[index] == null) { p.Parts[index] = data; p.Got++; }
        if (p.Got < count) return null;
        pending.Remove(seq);
        return UiMsg.Decode(string.Concat(p.Parts));
    }

    public void Expire(double now)
    {
        foreach (var k in pending.Where(kv => now - kv.Value.Since > Timeout).Select(kv => kv.Key).ToList())
        {
            pending.Remove(k);
            Dropped++;
        }
    }

    public int PendingCount => pending.Count;
}

public static class UiEventCodec
{
    public static List<int> Pack(byte[] data)
    {
        if (data.Length > UiConst.MaxEventBytes) throw new ArgumentException($"event too large: {data.Length} bytes");
        var words = new List<int> { UiConst.EventMagic, data.Length };
        long acc = 0;
        var nbits = 0;
        foreach (var b in data)
        {
            acc = (acc << 8) | b;
            nbits += 8;
            while (nbits >= UiConst.EventBits)
            {
                nbits -= UiConst.EventBits;
                words.Add((int)((acc >> nbits) & 0x7fff));
                acc &= (1L << nbits) - 1;
            }
        }

        if (nbits > 0) words.Add((int)((acc << (UiConst.EventBits - nbits)) & 0x7fff));
        return words;
    }

    public static byte[] Unpack(IList<int> words)
    {
        if (words.Count < 2 || (words[0] & 0xffff) != UiConst.EventMagic) return null;
        var n = words[1] & 0xffff;
        var outp = new List<byte>();
        long acc = 0;
        var nbits = 0;
        for (var i = 2; i < words.Count; i++)
        {
            acc = (acc << UiConst.EventBits) | (uint)(words[i] & 0x7fff);
            nbits += UiConst.EventBits;
            while (nbits >= 8 && outp.Count < n)
            {
                nbits -= 8;
                outp.Add((byte)((acc >> nbits) & 0xff));
                acc &= (1L << nbits) - 1;
            }
        }

        return outp.Count == n ? outp.ToArray() : null;
    }

    /// <summary>事件 JSON：{"t", "s", "e", "w", "i", "l", "v"}。</summary>
    public static byte[] EventJson(int token, string screen, string evt, string widget, int index, string listKey, JsonNode value)
    {
        var o = new JsonObject { ["t"] = token, ["s"] = screen, ["e"] = evt };
        if (widget != null) o["w"] = widget;
        if (index >= 0) { o["i"] = index; if (listKey != null) o["l"] = listKey; }
        if (value != null) o["v"] = UiJson.Clone(value);
        var bytes = Encoding.UTF8.GetBytes(o.ToJsonString());
        if (bytes.Length > UiConst.MaxEventBytes && value is JsonValue jv && jv.TryGetValue<string>(out var s))
        {
            // 太长的文字截短（输入框限 120 字，正常到不了这里）
            o["v"] = s.Substring(0, Math.Min(s.Length, 100));
            bytes = Encoding.UTF8.GetBytes(o.ToJsonString());
        }

        return bytes;
    }
}

public static class UiJson
{
    public static JsonNode Clone(JsonNode n) => n == null ? null : JsonNode.Parse(n.ToJsonString());

    public static string Str(JsonNode n) => n is JsonValue v && v.TryGetValue<string>(out var s) ? s : null;

    public static bool Bool(JsonNode n, bool dflt)
    {
        if (n is JsonValue v)
        {
            if (v.TryGetValue<bool>(out var b)) return b;
            if (TryNum(v, out var d)) return d != 0;
            if (v.TryGetValue<string>(out var s)) return s.Length > 0 && s != "false" && s != "0";
        }

        return n == null ? dflt : true;
    }

    public static bool TryNum(JsonNode n, out double d)
    {
        d = 0;
        if (n is not JsonValue v) return false;
        if (v.TryGetValue<double>(out d)) return true;
        if (v.TryGetValue<int>(out var i)) { d = i; return true; }
        if (v.TryGetValue<long>(out var l)) { d = l; return true; }
        if (v.TryGetValue<JsonElement>(out var e) && e.ValueKind == JsonValueKind.Number) { d = e.GetDouble(); return true; }
        if (v.TryGetValue<string>(out var s) && double.TryParse(s, NumberStyles.Float, CultureInfo.InvariantCulture, out d)) return true;
        return false;
    }

    public static double Num(JsonNode n, double dflt) => TryNum(n, out var d) ? d : dflt;

    /// <summary>文字：字符串或 {语言: 文本}（按 LangFallback 的链选；mod 的 language_fallback 按界面树的根查）。数字按不带多余小数的写法。</summary>
    public static string Text(JsonNode n, string lang)
    {
        if (n == null) return "";
        if (n is JsonObject o)
        {
            var t = LangFallback.Pick<JsonNode>(o, lang, x => x != null && !(x is JsonValue jv && jv.TryGetValue<string>(out var s) && s.Length == 0));
            return t == null ? "" : Text(t, lang);
        }

        if (n is JsonArray) return n.ToJsonString();
        if (n is JsonValue v)
        {
            if (v.TryGetValue<string>(out var s)) return s;
            if (v.TryGetValue<bool>(out var b)) return b ? "true" : "false";
            if (TryNum(v, out var d)) return Math.Abs(d - Math.Round(d)) < 1e-9 ? ((long)Math.Round(d)).ToString(CultureInfo.InvariantCulture) : d.ToString("0.##", CultureInfo.InvariantCulture);
        }

        return n.ToJsonString();
    }

    public static (float, float) Vec2(JsonNode n, float dx, float dy)
    {
        if (n is JsonArray a && a.Count == 2) return ((float)Num(a[0], dx), (float)Num(a[1], dy));
        return (dx, dy);
    }
}

public sealed class UiScreenDef
{
    public string Mod, Id, Full, Hash;
    public bool Modal, EscClose, CloseOnDeath;
    public float Dim;
    public int Layer;
    public JsonObject Layout;
    public JsonObject Defaults;
    public readonly Dictionary<string, JsonObject> Sprites = new(StringComparer.Ordinal);   // "game:…" -> {atlas, name, w, h, border}
    public readonly Dictionary<string, JsonObject> Images = new(StringComparer.Ordinal);    // "mod:…" -> {path, w, h}
    public string ModDir;

    /// <summary>client.json 的 "ui" -> 这个 mod 的全部界面（共用该 mod 的精灵 / 图片登记表）。</summary>
    public static List<UiScreenDef> ParseAll(string modId, string modDir, string uiJson)
    {
        var list = new List<UiScreenDef>();
        if (string.IsNullOrEmpty(uiJson)) return list;
        var root = JsonNode.Parse(uiJson) as JsonObject;
        if (root == null) return list;
        var sprites = new Dictionary<string, JsonObject>(StringComparer.Ordinal);
        var images = new Dictionary<string, JsonObject>(StringComparer.Ordinal);
        if (root["sprites"] is JsonObject sp) foreach (var kv in sp) if (kv.Value is JsonObject o) sprites[kv.Key] = o;
        if (root["images"] is JsonObject im) foreach (var kv in im) if (kv.Value is JsonObject o) images[kv.Key] = o;
        if (root["screens"] is JsonArray arr)
            foreach (var s in arr.OfType<JsonObject>())
            {
                var d = new UiScreenDef
                {
                    Mod = modId, ModDir = modDir, Id = UiJson.Str(s["id"]), Hash = UiJson.Str(s["hash"]),
                    Modal = UiJson.Bool(s["modal"], true), EscClose = UiJson.Bool(s["esc_close"], true), CloseOnDeath = UiJson.Bool(s["close_on_death"], true),
                    Dim = (float)UiJson.Num(s["dim"], 0.6), Layer = (int)UiJson.Num(s["layer"], 0),
                    Layout = UiJson.Clone(s["layout"]) as JsonObject, Defaults = UiJson.Clone(s["defaults"]) as JsonObject ?? new JsonObject()
                };
                d.Full = modId + "." + d.Id;
                foreach (var kv in sprites) d.Sprites[kv.Key] = kv.Value;
                foreach (var kv in images) d.Images[kv.Key] = kv.Value;
                if (d.Id != null && d.Layout != null) list.Add(d);
            }

        return list;
    }
}

/// <summary>展开后的控件节点：参数都已代入数据；X/Y/W/H 是相对父节点左上角的矩形（y 向下，参考分辨率像素）。</summary>
public sealed class UiNode
{
    public string Type, Id;
    public readonly Dictionary<string, JsonNode> P = new(StringComparer.Ordinal);
    public readonly List<UiNode> Children = new();
    public readonly List<(string Text, List<UiNode> Children)> Tabs = new();
    public int Index = -1;
    public string ListKey;
    public float X, Y, W, H;
    public float ContentW, ContentH;      // scroll：内容区大小
    public float Scale = 1f;              // 根节点：放不下时等比缩小（UiLayout.Fit），X/Y 是缩小后矩形的左上角
    public int TabValue;                  // tabs：当前页

    public JsonNode this[string k] => P.TryGetValue(k, out var v) ? v : null;
    public string S(string k) => UiJson.Str(this[k]);
    public float F(string k, float d) => (float)UiJson.Num(this[k], d);
    public bool B(string k, bool d) => UiJson.Bool(this[k], d);
    public bool Has(string k) => P.ContainsKey(k) && P[k] != null;

    public IEnumerable<UiNode> Walk()
    {
        yield return this;
        foreach (var c in Children) foreach (var x in c.Walk()) yield return x;
        foreach (var t in Tabs) foreach (var c in t.Children) foreach (var x in c.Walk()) yield return x;
    }
}

public static class UiBind
{
    sealed class Scope
    {
        public JsonObject Data;
        public JsonNode Item;
        public int Index = -1;
        public string ListKey;
        public Scope Parent;

        public JsonNode Lookup(string path)
        {
            for (var s = this; s != null; s = s.Parent)
            {
                if (s.Index >= 0)
                {
                    if (path == "index") return JsonValue.Create(s.Index);
                    if (path == "n") return JsonValue.Create(s.Index + 1);
                    if (path == "item") return s.Item;
                    if (s.Item is JsonObject io && Get(io, path, out var iv)) return iv;
                }

                if (s.Data != null && Get(s.Data, path, out var dv)) return dv;
            }

            return null;
        }

        static bool Get(JsonObject root, string path, out JsonNode v)
        {
            JsonNode cur = root;
            foreach (var part in path.Split('.'))
            {
                if (cur is JsonObject o && o.TryGetPropertyValue(part, out var nx)) cur = nx;
                else if (cur is JsonArray a && int.TryParse(part, out var k) && k >= 0 && k < a.Count) cur = a[k];
                else { v = null; return false; }
            }

            v = cur;
            return true;
        }
    }

    public static bool IsBinding(string s) =>
        s != null && s.Length >= 3 && s[0] == '{' && s[s.Length - 1] == '}' && s[1] != '{' && s.IndexOf('{', 1) < 0 && s.IndexOf('}', 0, s.Length - 1) < 0;

    /// <summary>字符串里的 {键} 插值；{{ / }} 转义。</summary>
    static string Interpolate(string s, Scope sc, string lang)
    {
        if (s.IndexOf('{') < 0 && s.IndexOf('}') < 0) return s;
        var sb = new StringBuilder();
        for (var i = 0; i < s.Length; i++)
        {
            var c = s[i];
            if (c == '{' && i + 1 < s.Length && s[i + 1] == '{') { sb.Append('{'); i++; continue; }
            if (c == '}' && i + 1 < s.Length && s[i + 1] == '}') { sb.Append('}'); i++; continue; }
            if (c == '{')
            {
                var end = s.IndexOf('}', i + 1);
                if (end < 0) { sb.Append(s, i, s.Length - i); break; }
                var v = sc.Lookup(s.Substring(i + 1, end - i - 1).Trim());
                sb.Append(v == null ? "" : UiJson.Text(v, lang));
                i = end;
                continue;
            }

            sb.Append(c);
        }

        return sb.ToString();
    }

    static JsonNode Value(JsonNode v, Scope sc, string lang)
    {
        switch (v)
        {
            case null:
                return null;
            case JsonValue jv when jv.TryGetValue<string>(out var s):
                if (IsBinding(s)) return UiJson.Clone(sc.Lookup(s.Substring(1, s.Length - 2).Trim()));
                return JsonValue.Create(Interpolate(s, sc, lang));
            case JsonObject o:
            {
                var r = new JsonObject();
                foreach (var kv in o) r[kv.Key] = Value(kv.Value, sc, lang);
                return r;
            }
            case JsonArray a:
            {
                var r = new JsonArray();
                foreach (var x in a) r.Add(Value(x, sc, lang));
                return r;
            }
            default:
                return UiJson.Clone(v);
        }
    }

    /// <summary>规范化的控件树 + 数据 -> 展开后的节点（根节点 visible=false 时返回 null）。</summary>
    public static UiNode Resolve(JsonObject layout, JsonObject data, string lang)
    {
        var list = new List<UiNode>();
        Expand(layout, new Scope { Data = data ?? new JsonObject() }, lang, list);
        return list.Count > 0 ? list[0] : null;
    }

    static void Expand(JsonObject t, Scope sc, string lang, List<UiNode> into)
    {
        var type = UiJson.Str(t["type"]);
        if (type == "repeat")
        {
            var key = UiJson.Str(t["items"]);
            if (sc.Lookup(key) is JsonArray items && t["template"] is JsonObject tpl)
                for (var i = 0; i < items.Count; i++)
                    Expand(tpl, new Scope { Item = items[i], Index = i, ListKey = key, Parent = sc }, lang, into);
            return;
        }

        if (t.TryGetPropertyValue("visible", out var vis) && !UiJson.Bool(Value(vis, sc, lang), true)) return;
        var n = new UiNode { Type = type };
        for (var s = sc; s != null; s = s.Parent)
            if (s.Index >= 0) { n.Index = s.Index; n.ListKey = s.ListKey; break; }
        foreach (var kv in t)
        {
            if (kv.Key is "type" or "children" or "tabs" or "visible") continue;
            n.P[kv.Key] = Value(kv.Value, sc, lang);
        }

        n.Id = n.S("id");
        if (t["children"] is JsonArray ch)
            foreach (var c in ch.OfType<JsonObject>()) Expand(c, sc, lang, n.Children);
        if (t["tabs"] is JsonArray tabs)
            foreach (var tab in tabs.OfType<JsonObject>())
            {
                var kids = new List<UiNode>();
                if (tab["children"] is JsonArray tc) foreach (var c in tc.OfType<JsonObject>()) Expand(c, sc, lang, kids);
                n.Tabs.Add((UiJson.Text(Value(tab["text"], sc, lang), lang), kids));
            }

        into.Add(n);
    }

    /// <summary>增量合并（浅合并，同 _ui.update）。</summary>
    public static void Merge(JsonObject into, JsonObject patch)
    {
        if (patch == null) return;
        foreach (var kv in patch.ToList()) into[kv.Key] = UiJson.Clone(kv.Value);
    }
}

public static class UiLayout
{
    static readonly Dictionary<string, (float W, float H)> DefaultSize = new(StringComparer.Ordinal)
    {
        ["panel"] = (400, 300), ["window"] = (800, 600), ["image"] = (64, 64), ["text"] = (300, 40), ["button"] = (220, 60), ["checkbox"] = (300, 40),
        ["toggle"] = (300, 40), ["radio"] = (400, 40), ["slider"] = (320, 40), ["input"] = (320, 50), ["dropdown"] = (320, 50), ["scroll"] = (400, 300),
        ["tabs"] = (600, 400), ["progress"] = (300, 20), ["icon"] = (64, 64), ["card"] = (300, 420), ["countdown"] = (200, 40), ["spacer"] = (10, 10),
    };

    public static readonly Dictionary<string, (float X, float Y)> Anchors = new(StringComparer.Ordinal)
    {
        ["center"] = (0.5f, 0.5f), ["top"] = (0.5f, 1f), ["bottom"] = (0.5f, 0f), ["left"] = (0f, 0.5f), ["right"] = (1f, 0.5f),
        ["top_left"] = (0f, 1f), ["top_right"] = (1f, 1f), ["bottom_left"] = (0f, 0f), ["bottom_right"] = (1f, 0f),
    };

    public static (float X, float Y) Anchor(JsonNode n, (float, float) dflt)
    {
        if (UiJson.Str(n) is { } s && Anchors.TryGetValue(s, out var a)) return a;
        if (n is JsonArray arr && arr.Count == 2) return ((float)UiJson.Num(arr[0], 0.5), (float)UiJson.Num(arr[1], 0.5));
        return dflt;
    }

    /// <summary>内容区：左上角偏移与大小（窗口有边框与标题，页签有页头）。</summary>
    public static (float L, float T, float W, float H) Inner(UiNode n)
    {
        var pad = n.F("padding", n.Type == "window" ? UiConst.WindowPadding : 0f);
        var top = pad;
        if (n.Type == "window" && n.Has("title")) top += UiConst.WindowTitle;
        if (n.Type == "tabs") top += UiConst.TabHeader;
        return (pad, top, Math.Max(0, n.W - 2 * pad), Math.Max(0, n.H - top - pad));
    }

    static (float W, float H) SizeIn(UiNode n, float pw, float ph)
    {
        var d = DefaultSize.TryGetValue(n.Type ?? "", out var ds) ? ds : (W: 100f, H: 40f);
        var (w, h) = UiJson.Vec2(n["size"], d.W, d.H);
        if (w <= 0) w = Math.Max(0, pw + w);
        if (h <= 0) h = Math.Max(0, ph + h);
        return (w, h);
    }

    /// <summary>
    ///     根节点放在 w × h 的画布（画布单位，见 UiScale.CanvasSize）里，递归算出全部矩形；再按 Fit 规则把根节点等比缩小到放得下、整个夹在画布内。
    ///     子节点的坐标都相对父节点（不受根节点缩放影响）；根节点的 X/Y 是缩放后矩形的左上角，Scale 是缩放倍数。
    /// </summary>
    public static void Arrange(UiNode root, float w = UiConst.RefW, float h = UiConst.RefH, float margin = UiScale.Margin)
    {
        (root.W, root.H) = SizeIn(root, w, h);
        Place(root, w, h);
        Layout(root);
        Fit(root, w, h, margin);
    }

    /// <summary>
    ///     放不下（比画布减去两侧安全边距还大）时等比缩小，按声明的锚点 / 轴心重新定位；最后把矩形夹在画布内（不越出屏幕）。
    /// </summary>
    public static void Fit(UiNode root, float cw, float ch, float margin)
    {
        var f = 1f;
        if (root.W > 0 && root.H > 0) f = Math.Min(1f, Math.Min(Math.Max(1f, cw - 2 * margin) / root.W, Math.Max(1f, ch - 2 * margin) / root.H));
        root.Scale = f;
        if (f < 1f)
        {
            var a = Anchor(root["anchor"], (0.5f, 0.5f));
            var p = Anchor(root["pivot"], a);
            var (dx, dy) = UiJson.Vec2(root["pos"], 0, 0);
            root.X = a.X * cw + dx - p.X * root.W * f;
            root.Y = (1 - a.Y) * ch - dy - (1 - p.Y) * root.H * f;
        }

        var sw = root.W * f;
        var sh = root.H * f;
        root.X = Math.Max(0f, Math.Min(root.X, cw - sw));
        root.Y = Math.Max(0f, Math.Min(root.Y, ch - sh));
    }

    static void Place(UiNode n, float pw, float ph)
    {
        var a = Anchor(n["anchor"], (0.5f, 0.5f));
        var p = Anchor(n["pivot"], a);
        var (dx, dy) = UiJson.Vec2(n["pos"], 0, 0);
        n.X = a.X * pw + dx - p.X * n.W;
        n.Y = (1 - a.Y) * ph - dy - (1 - p.Y) * n.H;
    }

    static void Layout(UiNode n)
    {
        var (l, t, iw, ih) = Inner(n);
        if (n.Type == "tabs")
        {
            n.TabValue = Math.Max(0, Math.Min(n.Tabs.Count - 1, (int)n.F("value", 0)));
            foreach (var (_, kids) in n.Tabs) LayoutChildren(n, kids, l, t, iw, ih, "none");
            return;
        }

        if (n.Children.Count == 0) return;
        var mode = n.S("layout") ?? "none";
        LayoutChildren(n, n.Children, l, t, iw, ih, mode);
    }

    static void LayoutChildren(UiNode n, List<UiNode> kids, float l, float t, float iw, float ih, string mode)
    {
        var sp = n.F("spacing", 0);
        foreach (var c in kids) (c.W, c.H) = SizeIn(c, iw, ih);
        var align = n.S("align") ?? "center";
        var justify = n.S("justify") ?? "start";
        float Off(string how, float free) => how == "center" ? free / 2 : how == "end" ? free : 0;
        if (mode == "h" || mode == "v")
        {
            var horiz = mode == "h";
            var total = kids.Sum(c => horiz ? c.W : c.H) + sp * Math.Max(0, kids.Count - 1);
            var main = Off(justify, (horiz ? iw : ih) - total);
            if (n.Type == "scroll") main = 0;
            foreach (var c in kids)
            {
                if (horiz) { c.X = l + main; c.Y = t + Off(align, ih - c.H); main += c.W + sp; }
                else { c.Y = t + main; c.X = l + Off(align, iw - c.W); main += c.H + sp; }
            }

            n.ContentW = horiz ? total + 2 * l : iw + 2 * l;
            n.ContentH = horiz ? ih + t + l : total + t + l;
        }
        else if (mode == "grid")
        {
            var first = kids.Count > 0 ? (kids[0].W, kids[0].H) : (64f, 64f);
            var (cw, chh) = UiJson.Vec2(n["cell"], first.Item1, first.Item2);
            var cols = (int)n.F("cols", 0);
            if (cols <= 0) cols = Math.Max(1, (int)Math.Floor((iw + sp) / Math.Max(1, cw + sp)));
            var rows = (kids.Count + cols - 1) / cols;
            var gw = cols * cw + (cols - 1) * sp;
            var x0 = l + Off(justify, iw - gw);
            for (var i = 0; i < kids.Count; i++)
            {
                var c = kids[i];
                c.X = x0 + i % cols * (cw + sp) + (cw - c.W) / 2;
                c.Y = t + i / cols * (chh + sp) + (chh - c.H) / 2;
            }

            n.ContentW = iw + 2 * l;
            n.ContentH = t + rows * chh + Math.Max(0, rows - 1) * sp + l;
        }
        else
        {
            foreach (var c in kids)
            {
                Place(c, iw, ih);
                c.X += l;
                c.Y += t;
            }

            n.ContentW = n.W;
            n.ContentH = n.H;
        }

        foreach (var c in kids) Layout(c);
    }
}

/// <summary>
///     画布缩放（与 UGUI CanvasScaler 的 ScaleWithScreenSize 同一公式）：参考分辨率 1920×1080，matchWidthOrHeight = Match。
///     mod 界面按高度匹配（Match = 1）：任何宽高比下画布高度都是 1080 个单位，按 1080 高设计的界面在 16:9 / 21:9 / 32:9 上大小一致、竖直方向总放得下；
///     比 16:9 窄的屏（4:3、16:10）画布宽度小于 1920，放不下的由 UiLayout.Fit 等比缩小。
///     渲染时画布尺寸用这里按 Screen.width/height 算出的值，不读刚建好的 Canvas 的 rect（新建的 Canvas 在 CanvasScaler 跑之前 rect 是 0：实机第一次打开时窗口左上角落在屏幕中心）。
/// </summary>
public static class UiScale
{
    public const float Match = 1f;
    public const float HudMatch = 0.5f;           // 平台 HUD 画布（UiKit.NewOverlayCanvas：技能栏、准星、计时条、横幅…）：宽高各占一半
    public const float Margin = 16f;

    public static float Factor(float screenW, float screenH, float match = Match)
    {
        if (screenW <= 0 || screenH <= 0) return 1f;
        var lw = Math.Log(screenW / UiConst.RefW, 2);
        var lh = Math.Log(screenH / UiConst.RefH, 2);
        return (float)Math.Pow(2, lw + (lh - lw) * match);
    }

    public static (float W, float H) CanvasSize(float screenW, float screenH, float match = Match)
    {
        var f = Factor(screenW, screenH, match);
        return (screenW / f, screenH / f);
    }

    /// <summary>根节点在屏幕上的矩形（像素，左上角原点，y 向下）。</summary>
    public static (float X, float Y, float W, float H) ScreenRect(UiNode root, float screenW, float screenH, float match = Match)
    {
        var f = Factor(screenW, screenH, match);
        return (root.X * f, root.Y * f, root.W * root.Scale * f, root.H * root.Scale * f);
    }
}

/// <summary>
///     平台运行时界面的超尺寸兜底（准星图层 crosshair layer-oversize、旧版 Text 的 ui text-oversize）：屏幕上的大小超过屏幕高度的 Fraction 就不画。
///     平台 HUD 上没有正常该这么大的东西（准星最大的一层在声明允许的上限下，16:9 约为屏幕高度的 18%，21:9 约 21%；loader.tests 按六种分辨率核对）；
///     超过了就是算错了（画布缩放、字体度量、贴图尺寸），
///     宁可那一层不显示，也不能盖住半个屏幕。非有限数 / 负数也算超（算出异常）。
/// </summary>
public static class UiOversize
{
    public const double Fraction = 0.25;

    public static double Limit(double screenH) => screenH * Fraction;

    public static bool Exceeds(double extentPx, double screenH) =>
        double.IsNaN(extentPx) || double.IsInfinity(extentPx) || extentPx < 0 || (screenH > 0 && extentPx > Limit(screenH));
}

/// <summary>
///     旧版 UGUI Text（输入框、平台 HUD 上的少量文字）用哪个字体：只用动态字体（TTF，按字号与画布缩放现场栅格化）；
///     非动态字体（位图字体：字形是固定像素的贴图）的大小由字体自己的 fontSize 与字形尺寸决定，UGUI Text 按 字号 / font.fontSize 缩放它
///     （Text.get_pixelsPerUnit 0x183b59e70），游戏里的位图数字字体会被放大成满屏的色块（实机：试玩玩家变身后技能栏的数字 / 按键名 / 资源条标签盖住大半个屏幕）。
///     以前取 Resources.FindObjectsOfTypeAll&lt;Font&gt;() 的第一个，顺序随加载顺序变、每台机器不一样；现在按固定优先级：动态且含中文 > 动态，同级按名字排序；
///     一个动态字体都没有时用内置 Arial（UiKit 里取）。
/// </summary>
public static class UiFontPick
{
    public const char CjkProbe = '中';

    public readonly struct Candidate
    {
        public readonly string Name;
        public readonly bool Dynamic, Cjk;
        public readonly int FontSize;

        public Candidate(string name, bool dynamic, bool cjk, int fontSize)
        {
            Name = name ?? "";
            Dynamic = dynamic;
            Cjk = cjk;
            FontSize = fontSize;
        }
    }

    /// <summary>选中的下标；没有动态字体时 -1（调用方用内置 Arial）。与列表的顺序无关（同名同级时取靠前的那个）。</summary>
    public static int Choose(IReadOnlyList<Candidate> fonts)
    {
        var best = -1;
        for (var i = 0; i < fonts.Count; i++)
        {
            var c = fonts[i];
            if (!c.Dynamic) continue;
            if (best < 0) { best = i; continue; }
            var b = fonts[best];
            if (c.Cjk != b.Cjk) { if (c.Cjk) best = i; continue; }
            if (string.CompareOrdinal(c.Name, b.Name) < 0) best = i;
        }

        return best;
    }

    /// <summary>日志用：被排除的非动态字体（名字(fontSize)）。</summary>
    public static string Static(IReadOnlyList<Candidate> fonts)
    {
        var names = new List<string>();
        foreach (var c in fonts)
            if (!c.Dynamic) names.Add($"{c.Name}({c.FontSize})");
        names.Sort(StringComparer.Ordinal);
        return "[" + string.Join(",", names) + "]";
    }
}

public static class UiColor
{
    static readonly Dictionary<string, string> Named = new(StringComparer.Ordinal)
    {
        ["white"] = "#ffffff", ["black"] = "#000000", ["gold"] = "#f2cc75", ["cream"] = "#f8edcc", ["red"] = "#ff6b5e", ["green"] = "#7ff09a",
        ["blue"] = "#6fb6ff", ["purple"] = "#c08bff", ["orange"] = "#ffa64d", ["gray"] = "#a0a4ab", ["dim"] = "#ccd1db",
    };

    /// <summary>"#rrggbb" / "#rrggbbaa" / 颜色名 -> (r, g, b, a) 0..1；不认识返回 null。</summary>
    public static (float R, float G, float B, float A)? Parse(string s)
    {
        if (s == null) return null;
        if (Named.TryGetValue(s, out var hex)) s = hex;
        if (s.Length is not (7 or 9) || s[0] != '#') return null;
        if (!uint.TryParse(s.Substring(1), NumberStyles.HexNumber, CultureInfo.InvariantCulture, out var v)) return null;
        if (s.Length == 7) v = (v << 8) | 0xff;
        return (((v >> 24) & 0xff) / 255f, ((v >> 16) & 0xff) / 255f, ((v >> 8) & 0xff) / 255f, (v & 0xff) / 255f);
    }
}

/// <summary>倒计时文字：$s 剩余整秒、$mm:$ss 分秒、$t 一位小数（不用花括号：花括号是数据绑定）。</summary>
public static class UiCountdown
{
    public static string Format(string fmt, double remain)
    {
        remain = Math.Max(0, remain);
        var s = (int)Math.Ceiling(remain - 1e-6);
        fmt = string.IsNullOrEmpty(fmt) ? "$s" : fmt;
        return fmt.Replace("$mm", (s / 60).ToString("00", CultureInfo.InvariantCulture))
            .Replace("$ss", (s % 60).ToString("00", CultureInfo.InvariantCulture))
            .Replace("$t", remain.ToString("0.0", CultureInfo.InvariantCulture))
            .Replace("$s", s.ToString(CultureInfo.InvariantCulture));
    }
}

/// <summary>强制关闭模态界面的按键（加载器配置 Ui.ForceCloseKey）："&lt;KeyCode 名&gt;[:&lt;按住秒数&gt;]"，缺省 "Escape:1.5"（按住 Esc 1.5 秒）；
/// none / off / false / 空 = 关掉。与界面的 esc_close 无关：任何模态界面都能这样关掉（作者回调出错、逻辑层没响应时玩家不至于只能退游戏）。</summary>
public static class UiForceClose
{
    public const string Default = "Escape:1.5";
    public const float DefaultHold = 1.5f, MinHold = 0.3f, MaxHold = 10f;

    /// <summary>解析配置；返回是否启用。key 是 KeyCode 名（是否真有这个键由 ModUi 用 Enum.TryParse 核对）；note 非空表示写法有问题、已按缺省 / 夹到范围内处理。</summary>
    public static bool Parse(string spec, out string key, out float hold, out string note)
    {
        key = "Escape";
        hold = DefaultHold;
        note = null;
        var s = (spec ?? "").Trim();
        if (s.Length == 0 || s.Equals("none", StringComparison.OrdinalIgnoreCase) || s.Equals("off", StringComparison.OrdinalIgnoreCase) ||
            s.Equals("false", StringComparison.OrdinalIgnoreCase)) return false;
        var parts = s.Split(':');
        if (parts.Length > 2 || parts[0].Trim().Length == 0)
        {
            note = $"bad value '{spec}', using {Default}";
            return true;
        }

        key = parts[0].Trim();
        if (parts.Length == 2)
        {
            if (!float.TryParse(parts[1].Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out var h) || float.IsNaN(h) || float.IsInfinity(h))
                note = $"bad hold seconds '{parts[1].Trim()}', using {DefaultHold.ToString(CultureInfo.InvariantCulture)}";
            else if (h < MinHold || h > MaxHold)
            {
                hold = Math.Clamp(h, MinHold, MaxHold);
                note = $"hold seconds {h.ToString(CultureInfo.InvariantCulture)} clamped to {hold.ToString(CultureInfo.InvariantCulture)}";
            }
            else hold = h;
        }

        return true;
    }

    public static string KeyLabel(string key) => key == "Escape" ? "Esc" : key;

    /// <summary>模态界面打开时角落里的淡提示（配置 Ui.ForceCloseHint 可关）。</summary>
    public static string Hint(string key, string lang) => lang switch
    {
        "SimpleCN" or "" or null => $"按住 {KeyLabel(key)} 强制关闭",
        "TraditionalCN" => $"按住 {KeyLabel(key)} 強制關閉",
        _ => $"Hold {KeyLabel(key)} to force close",
    };
}

/// <summary>按住强制关闭的计时（纯逻辑，每帧喂一次）：只从"有模态界面时按下"开始计时，松开或没有模态界面就清零；
/// 这次按下已被普通 Esc 关闭（esc_close=True 的界面）用掉的不计时；触发一次后要松开再按才会再触发（按住不放不会连着关掉下面的界面）。</summary>
public sealed class UiHoldClose
{
    public float Hold;
    float since = -1f;

    public UiHoldClose(float hold) { Hold = hold; }

    public bool Holding => since >= 0;

    public float Progress(float now) => since < 0 || Hold <= 0 ? 0f : Math.Clamp((now - since) / Hold, 0f, 1f);

    public float HeldFor(float now) => since < 0 ? 0f : now - since;

    /// <summary>hasModal：现在有模态界面；pressed：这一帧按下；down：按着；consumed：这次按下已被普通 Esc 关闭用掉。返回 true = 现在强制关闭最上面的模态界面。</summary>
    public bool Update(bool hasModal, bool pressed, bool down, bool consumed, float now)
    {
        if (Hold <= 0 || !down || !hasModal)
        {
            since = -1f;
            return false;
        }

        if (pressed) since = consumed ? -1f : now;
        if (since < 0 || now - since < Hold) return false;
        since = -1f;
        return true;
    }
}

/// <summary>逻辑层久不响应模态界面的提示（只记日志，不自动关闭）：玩家对这个界面发出事件后，逻辑层对它一直没有任何消息（更新 / 关闭 / 重开）
/// 满 Timeout 秒时报一次（GFDIAG ui logic-silent）；逻辑层再发来消息就清零。回调本来就不改界面的事件（如勾选框）也会报，所以只是提示。</summary>
public sealed class UiLogicWatch
{
    public const float Timeout = 30f;
    float since = -1f;
    string first;
    int count;
    bool warned;

    public void OnSend(string evt, float now)
    {
        if (since < 0) { since = now; first = evt; count = 0; warned = false; }
        count++;
    }

    public void OnLogic()
    {
        since = -1f;
        first = null;
        count = 0;
        warned = false;
    }

    /// <summary>该报了返回 true（每段等待只报一次）；evt 是这段等待里第一个没得到响应的事件，count 是这段里发出的事件数。</summary>
    public bool Poll(float now, out string evt, out int sent, out float waited)
    {
        evt = first;
        sent = count;
        waited = since < 0 ? 0f : now - since;
        if (since < 0 || warned || waited < Timeout) return false;
        warned = true;
        return true;
    }
}

/// <summary>游戏图集精灵的取用与缓存键："图集路径/名字"——与 DYResourceManager.LoadSubSpriteInAtlas 的参数是同一个串
/// （IDA 0x181388580：按最后一个 / 分成图集路径与名字，Load(图集路径, SpriteAtlas) 后 GetSprite(名字)，结果按整串缓存在 gameObjectPool）。
/// 同名精灵在多个图集里（清单 game_sprites.json 有约 190 个名字重名，如 1001 在 pet / monster / weaponicon），按名字取或按名字缓存都会取错图集，所以没有图集不取。</summary>
public static class UiSpriteKey
{
    public static string Of(string atlas, string name) =>
        string.IsNullOrEmpty(atlas) || string.IsNullOrEmpty(name) || name.IndexOf('/') >= 0 || name.IndexOf('\\') >= 0 ? null : atlas.TrimEnd('/') + "/" + name;
}
