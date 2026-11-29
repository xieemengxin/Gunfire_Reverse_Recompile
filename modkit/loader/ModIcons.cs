// mod 技能（@skill）与从零英雄的图标行（icondata）。游戏界面按"表行 IconID -> icondata 行 -> 路径 -> 图集里的精灵"取图标，
// 行缺了就空引用（选人界面、背包技能页按 herodata.Skill 的 Career / Throw 技能取 careerpfdata / throwdata 行再取 icondata）。
// 每个 @skill 一行（键 SkillBase + 技能号），每个从零英雄最多 6 行（键 HeroBase + 英雄号 * 10 + k：0 头像四种、1 附加、2 祝福、3–5 觉醒）。
// 行从一个原版图标行复制（保留它的图集路径），mod 给了 PNG 的字段把路径最后一段换成带标记的名字，取精灵时（LoadSubSprite / LoadSubSpriteInAtlas）
// 据此交出 mod 的图（与武器图标同一套机制，标记不同：见 Looks.IconMarker）。没给 PNG 的字段保留原版路径（显示那张原版图）。
using System;
using System.Collections.Generic;
using System.IO;
using Il2CppInterop.Runtime.InteropTypes.Arrays;
using UnityEngine;

namespace GFMod.Loader;

static class ModIcons
{
    public const string Marker = "gfmodicn_";
    public const int SkillBase = 9_100_000;
    public const int HeroBase = 9_200_000;
    public const int AwakenBase = 9_300_000;
    const int GenericAwakenIcon = 2025;     // 没有图的觉醒的退路：原版觉醒图标行（只借它显示）
    const int TemplateIcon = 3002;          // 原版英雄头像行（四个路径齐全），只借它的图集路径

    sealed class Entry
    {
        public readonly string[] Files = new string[4];      // IconPath / BigIconPath / ShopIconPath / LockedIconPath 各自的 PNG（绝对路径；null = 保留原版路径）
        public string What;
    }

    static Dictionary<int, Entry> entries;
    static readonly Dictionary<string, Sprite> sprites = new(StringComparer.Ordinal);

    public static int SkillIconId(int sid) => SkillBase + sid;

    static int HeroKey(int sid, int k) => HeroBase + sid * 10 + k;

    static string Abs(string dir, string rel) => string.IsNullOrEmpty(rel) || dir == null ? null : Path.Combine(dir, rel);

    static Dictionary<int, Entry> Entries()
    {
        if (entries != null) return entries;
        entries = new Dictionary<int, Entry>();
        if (!Plugin.Active) return entries;
        foreach (var mod in Plugin.Scan.Mods)
        foreach (var s in mod.Skills)
        {
            if (!MonsterSkillMath.Plan(s).Icon) continue;      // 怪物技能不进技能栏 / 背包，没有图标
            var e = new Entry { What = "skill " + s.Sid };
            var f = Abs(s.ModDir, s.Icon);
            for (var i = 0; i < 4; i++) e.Files[i] = f;
            entries[SkillIconId(s.Sid)] = e;
        }

        foreach (var a in AwakenState.Rows)
        {
            var f = Abs(a.ModDir, a.Icon);
            if (f == null) continue;
            var e = new Entry { What = "awaken " + a.Sid };
            for (var i = 0; i < 4; i++) e.Files[i] = f;
            entries[AwakenBase + a.Sid] = e;
        }

        foreach (var (key, file, what) in StateTables.IconFiles())      // @state 的图标（statedata.IconPath 指向带标记的路径）
        {
            var e = new Entry { What = what };
            for (var i = 0; i < 4; i++) e.Files[i] = file;
            entries[key] = e;
        }

        foreach (var (_, h) in HeroScratch.All())
        {
            var m = h.Model;
            if (m == null) continue;
            string I(string k) => m.Icons.TryGetValue(k, out var v) ? Abs(m.Dir, v) : null;
            var head = I("head");
            if (head != null || I("head_big") != null)
            {
                var e = new Entry { What = $"hero {h.Sid} head" };
                e.Files[0] = head;
                e.Files[1] = I("head_big") ?? head;
                e.Files[2] = I("head_shop") ?? head;
                e.Files[3] = I("head_locked") ?? head;
                entries[HeroKey(h.Sid, 0)] = e;
            }

            void One(int k, string file, string what)
            {
                if (file == null) return;
                var e = new Entry { What = $"hero {h.Sid} {what}" };
                for (var i = 0; i < 4; i++) e.Files[i] = file;
                entries[HeroKey(h.Sid, k)] = e;
            }

            One(1, I("addition"), "addition");
            One(2, I("benediction"), "benediction");
            for (var t = 0; t < m.TalentIcons.Count && t < 3; t++) One(3 + t, Abs(m.Dir, m.TalentIcons[t]), "talent" + (t + 1));
        }

        return entries;
    }

    /// <summary>从零英雄的图标号：mod 给了图就是自己的行，否则 fallback（原版占位）。k：0 头像、1 附加、2 祝福、3–5 觉醒。</summary>
    public static int HeroIconId(HeroRow h, int k, int fallback) => Entries().ContainsKey(HeroKey(h.Sid, k)) ? HeroKey(h.Sid, k) : fallback;

    /// <summary>觉醒的图标号：自己的图 &gt; 所在树的图标（英雄模型的 talent 图）&gt; 原版觉醒 2025 的图。</summary>
    public static int AwakenIconId(AwakenRow a, HeroRow h)
    {
        if (Entries().ContainsKey(AwakenBase + a.Sid)) return AwakenBase + a.Sid;
        var tree = HeroKey(h.Sid, 2 + a.Tree);
        return Entries().ContainsKey(tree) ? tree : GenericAwakenIcon;
    }

    /// <summary>herodata.BigIconPath（直接存路径的字段）：mod 给了大头像就是带标记的路径。</summary>
    public static string HeroBigIconPath(HeroRow h, string fallback)
    {
        var key = HeroKey(h.Sid, 0);
        if (!Entries().TryGetValue(key, out var e) || e.Files[1] == null) return fallback;
        return Mark(string.IsNullOrEmpty(fallback) ? "Res/UI/Icon/x" : fallback, key, 1);
    }

    static string Mark(string path, int key, int field)
    {
        if (string.IsNullOrEmpty(path)) path = "Res/UI/Icon/x";
        var slash = path.LastIndexOf('/');
        return path.Substring(0, slash + 1) + Marker + key + "_" + field;
    }

    public static void Inject(Il2CppSystem.Collections.Generic.Dictionary<int, DataHelper.icondataclass> table)
    {
        if (!Plugin.Active || table == null) return;
        try
        {
            var all = Entries();
            if (all.Count == 0) return;
            if (!table.ContainsKey(TemplateIcon))
            {
                Plugin.L.LogError($"图标表里没有模板行 {TemplateIcon}：mod 技能 / 英雄的图标行没补（界面取图标会空引用）");
                return;
            }

            var tpl = table[TemplateIcon];
            var added = 0;
            foreach (var kv in all)
            {
                if (table.ContainsKey(kv.Key)) continue;
                var row = tpl.MemberwiseClone().Cast<DataHelper.icondataclass>();
                var e = kv.Value;
                if (e.Files[0] != null) row.IconPath = Mark(tpl.IconPath, kv.Key, 0);
                if (e.Files[1] != null) row.BigIconPath = Mark(tpl.BigIconPath, kv.Key, 1);
                if (e.Files[2] != null) row.ShopIconPath = Mark(tpl.ShopIconPath, kv.Key, 2);
                if (e.Files[3] != null) row.LockedIconPath = Mark(tpl.LockedIconPath, kv.Key, 3);
                table[kv.Key] = row;
                added++;
            }

            if (added > 0) HeroScratch.Diag("icondata", $"icon table: added {added} rows (skills / scratch heroes)", 3);
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"写 mod 图标行失败: {e}");
        }
    }

    /// <summary>路径里带标记的就是 mod 的图标；没有标记返回 null。</summary>
    public static Sprite For(string text)
    {
        if (text == null) return null;
        var at = text.IndexOf(Marker, StringComparison.Ordinal);
        if (at < 0) return null;
        var rest = text.Substring(at + Marker.Length);
        var us = rest.IndexOf('_');
        if (us <= 0 || !int.TryParse(rest.Substring(0, us), out var key)) return null;
        var end = us + 1;
        while (end < rest.Length && char.IsDigit(rest[end])) end++;
        if (!int.TryParse(rest.Substring(us + 1, end - us - 1), out var field) || field < 0 || field > 3) return null;
        if (!Entries().TryGetValue(key, out var e) || e.Files[field] == null) return null;
        var file = e.Files[field];
        if (sprites.TryGetValue(file, out var cached) && cached != null) return cached;
        try
        {
            var texture = new Texture2D(2, 2, TextureFormat.RGBA32, false, false);
            if (!ImageConversion.LoadImage(texture, (Il2CppStructArray<byte>)File.ReadAllBytes(file)))
            {
                Plugin.L.LogError($"图标 {e.What}：无法解码 {file}");
                return null;
            }

            texture.hideFlags = HideFlags.DontUnloadUnusedAsset;
            var sprite = Sprite.Create(texture, new Rect(0, 0, texture.width, texture.height), new Vector2(0.5f, 0.5f), 100f, 0);
            sprite.name = Marker + key + "_" + field;
            sprite.hideFlags = HideFlags.DontUnloadUnusedAsset;
            sprites[file] = sprite;
            HeroScratch.Diag("icon-" + key + "-" + field, $"icon {e.What} field={field} <- {Path.GetFileName(file)} {texture.width}x{texture.height}", 1);
            return sprite;
        }
        catch (Exception ex)
        {
            Plugin.L.LogError($"图标 {e.What}：读取 {file} 失败: {ex.Message}");
            return null;
        }
    }
}
