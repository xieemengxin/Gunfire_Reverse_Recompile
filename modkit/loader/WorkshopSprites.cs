// 诊断：列出当前已加载的、可作为面板底板 / 按钮 / 列表项 / 滚动条候选的原版精灵，写到 BepInEx/gfmod/workshop_sprites_<时间戳>.txt（每次新文件名，避免网络盘缓存）。
// 每行一个 Image：节点路径 | sprite 名 | border（左 下 右 上，九宫格边距，非零才适合拉伸）| 原始尺寸 | pixelsPerUnit | Image.type | 颜色 | 是否激活 | 所在场景（空 = 预制体资源）。
// 另有 TMP 字体资源清单。同一 (sprite, type, 颜色) 只列一次并记出现次数。面板打开时调用。
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using TMPro;
using UnityEngine;
using UnityEngine.UI;

namespace GFMod.Loader;

static class WorkshopSprites
{
    public static void Dump()
    {
        try
        {
            var sb = new StringBuilder();
            sb.AppendLine($"# gfmod workshop sprite survey {DateTime.Now:yyyy-MM-dd HH:mm:ss}  (path | sprite | border L,B,R,T | rect WxH | ppu | type | color | active | scene)");
            sb.AppendLine("# role hints: SLICE = border non-zero (stretchable panel/button/frame); WIDE = width>=600; LINE = height<=8 or width<=8; ICON = both sides<=128");
            var fonts = Resources.FindObjectsOfTypeAll<TMP_FontAsset>();
            sb.AppendLine($"# fonts: {fonts.Length}");
            for (var i = 0; i < fonts.Length; i++)
                if (fonts[i] != null) sb.AppendLine($"font | {fonts[i].name} | material={(fonts[i].material != null ? fonts[i].material.name : "null")}");

            var images = Resources.FindObjectsOfTypeAll<Image>();
            var seen = new Dictionary<string, int>(StringComparer.Ordinal);
            var rows = new List<(string Key, string Line)>();
            var total = 0;
            for (var i = 0; i < images.Length; i++)
            {
                var img = images[i];
                if (img == null || img.sprite == null) continue;
                var go = img.gameObject;
                if (go.name.StartsWith("gfmod_", StringComparison.Ordinal)) continue;
                var root = go.transform.root;
                if (root != null && root.name.StartsWith("gfmod_", StringComparison.Ordinal)) continue;
                total++;
                var sp = img.sprite;
                var b = sp.border;
                var r = sp.rect;
                var tags = new List<string>();
                if (b.x > 0 || b.y > 0 || b.z > 0 || b.w > 0) tags.Add("SLICE");
                if (r.width >= 600) tags.Add("WIDE");
                if (r.height <= 8 || r.width <= 8) tags.Add("LINE");
                if (r.width <= 128 && r.height <= 128) tags.Add("ICON");
                var c = img.color;
                var key = $"{sp.name}|{img.type}|{c.r:0.00},{c.g:0.00},{c.b:0.00},{c.a:0.00}";
                if (seen.TryGetValue(key, out var n)) { seen[key] = n + 1; continue; }
                seen[key] = 1;
                var scene = "";
                try { scene = go.scene.name ?? ""; } catch { }
                var line = $"{WorkshopEntryButton.PathOf(go.transform)} | {sp.name} | {b.x:0},{b.y:0},{b.z:0},{b.w:0} | {r.width:0}x{r.height:0} | {sp.pixelsPerUnit:0.#} | {img.type} | {c.r:0.00},{c.g:0.00},{c.b:0.00},{c.a:0.00} | {(go.activeInHierarchy ? "on" : "off")} | {scene} | {string.Join(",", tags)}";
                rows.Add((key, line));
            }

            sb.AppendLine($"# images with sprite: {total}, distinct (sprite,type,color): {rows.Count}");
            foreach (var (key, line) in rows.OrderBy(x => x.Line.Contains("SLICE") ? 0 : 1).ThenBy(x => x.Line, StringComparer.Ordinal).Take(6000))
                sb.AppendLine(line + (seen[key] > 1 ? $" | x{seen[key]}" : ""));
            var file = Path.Combine(Plugin.StateDir, $"workshop_sprites_{DateTime.Now:yyyyMMdd_HHmmss}.txt");
            File.WriteAllText(file, sb.ToString(), new UTF8Encoding(false));
            Workshop.Diag($"sprites-file name={Path.GetFileName(file)} images={total} distinct={rows.Count} fonts={fonts.Length}");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"GFDIAG workshop sprites-failed {e}");
        }
    }
}
