// 文本的语言回退：{语言: 文本} 按当前语言选哪一条。加载器里所有选文本的地方都走这里（武器 / 技能 / 英雄 / 状态 / 觉醒 / 幕名 / mod 界面 / 创意工坊），
// 与 SDK、运行时 _skillspec.lang_chain / pick_text 同一条链（platform_spec.json 的 lang 节，Spec.Lang）：
//   当前语言 -> 近亲语言（TraditionCN -> SimpleCN）-> 不分语言的写法（default / ""）-> 通用回退（English -> SimpleCN）-> 第一个非空的。
// mod.json 的 language_fallback 换掉"通用回退"那一段（只对这个 mod 自己的文本）：扫描时把 mod 的文本字典登记上它的回退（TagMod），选文本时按字典查。
// 纯逻辑，不碰游戏类型，loader.tests 直接编译。
using System;
using System.Collections.Generic;
using System.Runtime.CompilerServices;
using System.Text.Json.Nodes;

namespace GFMod.Loader;

public static class LangFallback
{
    static readonly ConditionalWeakTable<object, string[]> tails = new();

    /// <summary>按顺序要试的键（去重）：lang -> 近亲语言 -> default / "" -> tail（缺省 Spec.Lang.Tail：English -> SimpleCN）。lang 为 null / 空时从不分语言的键开始。</summary>
    public static List<string> Chain(string lang, IReadOnlyList<string> tail = null)
    {
        var keys = new List<string>();
        void Add(string k)
        {
            if (k != null && !keys.Contains(k)) keys.Add(k);
        }

        if (!string.IsNullOrEmpty(lang))
        {
            Add(lang);
            if (Spec.Lang.Regional.TryGetValue(lang, out var near)) Add(near);
        }

        foreach (var k in Spec.Lang.Neutral) Add(k);
        foreach (var k in tail ?? Spec.Lang.Tail) Add(k);
        return keys;
    }

    /// <summary>mod.json 的 language_fallback：只留认识的语言代号（SDK 构建时已校验）；没写或全不认识返回 null（用缺省的通用回退）。</summary>
    public static string[] Normalize(IEnumerable<string> codes)
    {
        if (codes == null) return null;
        var outp = new List<string>();
        foreach (var c in codes)
            if (Array.IndexOf(Spec.Lang.Codes, c) >= 0 && !outp.Contains(c)) outp.Add(c);
        return outp.Count > 0 ? outp.ToArray() : null;
    }

    /// <summary>登记一份文本（字典，或 mod 界面 JSON 的根）属于用了 language_fallback 的 mod。tail 为 null 时不登记。</summary>
    public static void Tag(object texts, string[] tail)
    {
        if (texts == null || tail == null) return;
        tails.AddOrUpdate(texts, tail);
    }

    /// <summary>这份文本所属 mod 的通用回退（没登记为 null）。界面 JSON 的节点按它所在树的根查。</summary>
    public static string[] TailOf(object texts)
    {
        if (texts == null) return null;
        if (tails.TryGetValue(texts, out var t)) return t;
        return texts is JsonNode n && n.Root != n && tails.TryGetValue(n.Root, out t) ? t : null;
    }

    /// <summary>把一个 mod 的全部文本字典登记上它的 language_fallback（ModScanner 读完 client.json 后调）。</summary>
    public static void TagMod(ModInfo mod)
    {
        var t = mod?.LanguageFallback;
        if (t == null) return;
        Tag(mod.Meta?.Name, t);
        Tag(mod.Meta?.Description, t);
        foreach (var w in mod.Weapons) { Tag(w.Name, t); Tag(w.Desc, t); }
        foreach (var p in mod.Patches) { Tag(p.Name, t); Tag(p.Desc, t); }
        foreach (var k in mod.Skills) { Tag(k.Name, t); Tag(k.Desc, t); }
        foreach (var r in mod.ResourceRows) Tag(r.Name, t);
        foreach (var h in mod.Heroes)
        {
            Tag(h.Name, t);
            Tag(h.Desc, t);
            foreach (var (name, desc) in h.Trees) { Tag(name, t); Tag(desc, t); }
            foreach (var g in h.Grades) { Tag(g.Name, t); Tag(g.Desc, t); }
        }

        foreach (var m in mod.Monsters) Tag(m.Name, t);
        foreach (var l in mod.Levels) Tag(l.Name, t);
        foreach (var m in mod.Maps) Tag(m.Name, t);
        foreach (var a in mod.Awakens) { Tag(a.Name, t); Tag(a.Desc, t); }
        foreach (var s in mod.States) { Tag(s.Name, t); Tag(s.Desc, t); }
    }

    /// <summary>
    ///     按链选一条：usable 为假的（缺省：null）当作没有；链上都没有时取第一个可用的，再没有取第一个不是 null 的。
    ///     tail 不给时按这份文本登记的 mod 回退（<see cref="TailOf" />），没登记用 Spec.Lang.Tail。
    /// </summary>
    public static T Pick<T>(IDictionary<string, T> texts, string lang, Func<T, bool> usable = null, IReadOnlyList<string> tail = null) where T : class
    {
        if (texts == null || texts.Count == 0) return null;
        usable ??= v => v != null;
        foreach (var k in Chain(lang, tail ?? TailOf(texts)))
            if (texts.TryGetValue(k, out var v) && usable(v)) return v;
        foreach (var v in texts.Values)
            if (usable(v)) return v;
        foreach (var v in texts.Values)
            if (v != null) return v;
        return null;
    }

    /// <summary>字符串文本：空串当作没有（与 SDK / 运行时 pick_text 相同）。</summary>
    public static string Pick(IDictionary<string, string> texts, string lang) => Pick(texts, lang, s => !string.IsNullOrEmpty(s));
}
