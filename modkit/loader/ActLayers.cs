// 自定义幕的客户端数据（纯逻辑，不碰 Unity，离线可测）：读逻辑层回报里的 act_layers、实际层号 -> 显示用的原版层号、幕名、文字横幅的文本。
// 回报：{"layer_count": 3, "layers": {"1": {"mod": false, "orig": 1}, "2": {"mod": true, "id": "trial", "name": {...}, "like": 1, "orig": 1, "after": 1}, "3": {"mod": false, "orig": 2}}}
// 约定：客户端凡是"按层号取资源 / 取表"的地方都取 orig——被顺延的原版幕显示成它原来的样子；mod 幕借用 like 幕的资源，幕名用 mod 声明的名字。
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;

namespace GFMod.Loader;

sealed class ActLayer
{
    public bool Mod;
    public string Id;
    public Dictionary<string, string> Name = new();
    public int Like;
    public int Orig;
}

static class ActLayers
{
    static Dictionary<int, ActLayer> layers = new();
    static int layerCount;

    public static bool Any => layers.Count > 0;
    public static int LayerCount => layerCount;

    /// <summary>解析 act_layers；没有这个键 / 空对象 -> 空表。</summary>
    public static Dictionary<int, ActLayer> Parse(JsonElement report, out int count)
    {
        count = 0;
        var result = new Dictionary<int, ActLayer>();
        if (report.ValueKind != JsonValueKind.Object || !report.TryGetProperty("act_layers", out var a) || a.ValueKind != JsonValueKind.Object) return result;
        if (!a.TryGetProperty("layers", out var ls) || ls.ValueKind != JsonValueKind.Object) return result;
        if (a.TryGetProperty("layer_count", out var c) && c.ValueKind == JsonValueKind.Number) count = c.GetInt32();
        foreach (var p in ls.EnumerateObject())
        {
            if (!int.TryParse(p.Name, out var n) || p.Value.ValueKind != JsonValueKind.Object) continue;
            var v = p.Value;
            if (!v.TryGetProperty("orig", out var o) || o.ValueKind != JsonValueKind.Number) continue;
            var item = new ActLayer { Orig = o.GetInt32(), Like = o.GetInt32() };
            item.Mod = v.TryGetProperty("mod", out var m) && m.ValueKind == JsonValueKind.True;
            if (v.TryGetProperty("id", out var id) && id.ValueKind == JsonValueKind.String) item.Id = id.GetString();
            if (v.TryGetProperty("like", out var l) && l.ValueKind == JsonValueKind.Number) item.Like = l.GetInt32();
            if (v.TryGetProperty("name", out var nm))
            {
                if (nm.ValueKind == JsonValueKind.String) item.Name[""] = nm.GetString();
                else if (nm.ValueKind == JsonValueKind.Object)
                    foreach (var t in nm.EnumerateObject())
                        if (t.Value.ValueKind == JsonValueKind.String) item.Name[t.Name] = t.Value.GetString();
            }

            result[n] = item;
        }

        return result;
    }

    public static void Set(Dictionary<int, ActLayer> parsed, int count)
    {
        layers = parsed ?? new();
        layerCount = count;
    }

    public static bool IsMod(int real) => layers.TryGetValue(real, out var l) && l.Mod;

    /// <summary>实际层号 -> 客户端按它取资源 / 表的原版层号（mod 幕 = like，被顺延的原版幕 = 原层号，没有幕时原样）。</summary>
    public static int Alias(int real) => layers.TryGetValue(real, out var l) ? l.Orig : real;

    public static string IdOf(int real) => layers.TryGetValue(real, out var l) ? l.Id : null;

    /// <summary>包 63 里读进 WarLevelInfo 的三个层字段（CurLayer / CurResLayer / CurTotalLayer）：只换等于实际层号的（服务端已经发了原版层号的，如 CurBaseLayer，不能再换一次）。</summary>
    public static (int Layer, int Res, int Total) AliasFields(int real, int layer, int res, int total)
    {
        var to = Alias(real);
        return (layer == real ? to : layer, res == real ? to : res, total == real ? to : total);
    }

    /// <summary>
    /// 结算页的"最终关卡"标签：结束在 mod 幕里时显示 "幕名 · 第 k 关"（k 是 mod 幕内的关序；Boss 写 Boss）；原来的文字末尾若带 "[周目]" 之类的方括号后缀则保留。
    /// 准备关 / 隐藏关没有横幅文本时只写幕名。actName 为空返回 null（不替换）。
    /// </summary>
    public static string SettleText(string actName, int level, int maxLevel, int levelType, string lang, string original)
    {
        if (string.IsNullOrEmpty(actName)) return null;
        var text = BannerText(actName, level, maxLevel, levelType, lang) ?? actName;
        if (!string.IsNullOrEmpty(original))
        {
            var open = original.LastIndexOf('[');
            if (open > 0 && original.EndsWith("]")) text += original.Substring(open);
        }

        return text;
    }

    public const float FadeIn = 0.4f, Hold = 2.2f, FadeOut = 0.8f;

    /// <summary>文字横幅在显示开始后第 t 秒的不透明度（渐入 0.4 秒、停留 2.2 秒、渐出 0.8 秒）。</summary>
    public static float BannerAlpha(float t)
    {
        if (t < 0f) return 0f;
        if (t < FadeIn) return t / FadeIn;
        if (t < FadeIn + Hold) return 1f;
        if (t < FadeIn + Hold + FadeOut) return 1f - (t - FadeIn - Hold) / FadeOut;
        return 0f;
    }

    /// <summary>幕名：当前语言 -> English -> SimpleCN -> 随便一种 -> 幕标识；没有这一层的名字返回 null。</summary>
    public static string NameOf(int real, string lang)
    {
        if (!layers.TryGetValue(real, out var l) || !l.Mod) return null;
        return PickName(l.Name, lang, l.Id);
    }

    public static string PickName(Dictionary<string, string> names, string lang, string fallback)
    {
        if (names != null && names.Count > 0)
        {
            if (!string.IsNullOrEmpty(lang) && names.TryGetValue(lang, out var hit) && !string.IsNullOrEmpty(hit)) return hit;
            foreach (var key in new[] { "", "English", "SimpleCN" })
                if (names.TryGetValue(key, out hit) && !string.IsNullOrEmpty(hit)) return hit;
            var any = names.Values.FirstOrDefault(v => !string.IsNullOrEmpty(v));
            if (any != null) return any;
        }

        return fallback;
    }

    /// <summary>
    /// 进关文字横幅："幕名 · 第 k 关" / "幕名 · Boss"。level 是服务端 CurLevel，maxLevel 是 MaxLevel（小关数 + Boss）；
    /// 准备关（0）、隐藏关不出横幅（返回 null）。中文语言用中文格式，其它用英文。
    /// </summary>
    public static string BannerText(string actName, int level, int maxLevel, int levelType, string lang)
    {
        if (string.IsNullOrEmpty(actName) || level <= 0 || levelType == 3) return null;
        var zh = !string.IsNullOrEmpty(lang) && (lang.Contains("CN") || lang.StartsWith("Simple", StringComparison.OrdinalIgnoreCase) || lang.StartsWith("Trad", StringComparison.OrdinalIgnoreCase) || lang.StartsWith("Chinese", StringComparison.OrdinalIgnoreCase));
        if (levelType == 4 || level >= maxLevel) return actName + " · Boss";
        return zh ? $"{actName} · 第 {level} 关" : $"{actName} · Stage {level}";
    }
}
