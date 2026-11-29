// 创意工坊面板（视图）：全屏覆盖层 Canvas，左侧 mod 列表（可滚动）、右侧详情（可滚动）、顶部汇总与操作、底部状态条。
// 借用原版的部分：游戏的 TMP 中文字体（UiKit.FindTmpFont）；面板底板与列表选中高亮的精灵取自大厅菜单按钮克隆源（Setting_button 的 desc 气泡与 index/Image），
// 取不到时退回纯色（日志 GFDIAG workshop borrow ...）。数据全部来自 Workshop.Snapshot（WorkshopModel.cs，已离线测试）。
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using Il2CppInterop.Runtime.InteropTypes.Arrays;
using TMPro;
using UnityEngine;
using UnityEngine.UI;

namespace GFMod.Loader;

static class WorkshopView
{
    // 配色：近黑深蓝底 + 金色线条（原版面板的深色调）；正文接近白色，次要信息浅灰，状态色提亮到在深底上清晰可读
    static readonly Color Ink = new(0.045f, 0.055f, 0.085f, 1f);
    static readonly Color Panel2 = new(0.085f, 0.10f, 0.15f, 1f);
    static readonly Color Gold = new(0.95f, 0.80f, 0.46f, 1f);
    static readonly Color Text = new(0.98f, 0.97f, 0.93f, 1f);
    static readonly Color Dim = new(0.80f, 0.82f, 0.86f, 1f);
    static readonly Color Good = new(0.50f, 0.95f, 0.60f, 1f);
    static readonly Color Bad = new(1f, 0.55f, 0.50f, 1f);
    static readonly Color Warn = new(1f, 0.82f, 0.40f, 1f);

    const float RowH = 98f;

    static Sprite borrowedBg, borrowedHighlight;
    static string borrowLog = "";

    static Canvas canvas;
    static RectTransform root, listContent, detailContent;
    static TextMeshProUGUI summary, fingerprint, footer, hint;
    static string fingerprintFull = "";
    static ScrollRect listScroll, detailScroll;
    static Image previewImage;
    static readonly Dictionary<string, Sprite> Previews = new(StringComparer.Ordinal);
    static string builtFor;
    static TMP_FontAsset boldFont;

    // 面板底板 / 按钮底：取自原版（见 workshop_sprites 清单）。UIbase 是游戏通用的 5px 九宫格纯底（界面里到处用，染色后当底板），btn_common2 是游戏通用按钮底（九宫格 33,29,34,29）。
    static Sprite BaseSprite() => UiKit.FindSprite("UIbase");
    static Sprite ButtonSprite() => UiKit.FindSprite("btn_common2");

    /// <summary>入口按钮克隆时顺手记下原版菜单按钮上的精灵（诊断用）。</summary>
    public static void Borrow(Transform settingButton)
    {
        try
        {
            var desc = settingButton.Find("desc")?.GetComponent<Image>();
            var idx = settingButton.Find("index/Image")?.GetComponent<Image>();
            if (desc != null && desc.sprite != null) borrowedBg = desc.sprite;
            if (idx != null && idx.sprite != null) borrowedHighlight = idx.sprite;
            borrowLog = $"bg={(borrowedBg != null ? borrowedBg.name : "null")} bgType={(desc != null ? desc.type.ToString() : "-")} highlight={(borrowedHighlight != null ? borrowedHighlight.name : "null")}";
            Workshop.Diag("borrow " + borrowLog);
        }
        catch (Exception e)
        {
            Workshop.Diag("borrow-failed " + e.Message);
        }
    }

    static string Tr(string zh, string en) => Workshop.IsZh ? zh : en;

    static TMP_FontAsset Bold()
    {
        if (boldFont != null) return boldFont;
        var all = Resources.FindObjectsOfTypeAll<TMP_FontAsset>();
        for (var i = 0; i < all.Length; i++)
            if (all[i] != null && all[i].name == "NotoSerifSC-Black SDF") { boldFont = all[i]; return boldFont; }
        boldFont = UiKit.FindTmpFont();
        return boldFont;
    }

    /// <summary>文字：游戏的 TMP 中文字体；bold = 用 NotoSerifSC-Black（更粗）。不加描边（描边会吃字形）。</summary>
    static TextMeshProUGUI T(Transform parent, string name, string text, float size, Color color, Vector2 area, Vector2 pos, TextAlignmentOptions align, bool bold = false)
    {
        var t = UiKit.NewTmp(parent, name, text, size, color, area, pos);
        if (bold && Bold() != null) t.font = Bold();
        t.alignment = align;
        return t;
    }

    static Image Slice(Image img, Sprite sprite)
    {
        if (sprite != null) { img.sprite = sprite; img.type = Image.Type.Sliced; }
        return img;
    }

    static Image Box(Transform parent, string name, Color color, Vector2 size, Vector2 pos)
    {
        var img = Slice(UiKit.NewImage(parent, name, null, color, size, pos), BaseSprite());
        img.raycastTarget = false;
        return img;
    }

    public static void Build()
    {
        if (canvas != null) { canvas.gameObject.SetActive(true); return; }
        canvas = UiKit.NewOverlayCanvas("gfmod_workshop", 250);
        canvas.gameObject.AddComponent<GraphicRaycaster>();
        Workshop.Diag($"build font={(UiKit.FindTmpFont() != null ? UiKit.FindTmpFont().name : "null")} bold={(Bold() != null ? Bold().name : "null")} base={(BaseSprite() != null ? "UIbase" : "null")} button={(ButtonSprite() != null ? "btn_common2" : "null")} {borrowLog}");

        // 全屏黑色遮罩（挡住下面的原版界面与点击）
        var dim = UiKit.NewImage(canvas.transform, "dim", null, new Color(0, 0, 0, 0.80f), new Vector2(4000, 2400), Vector2.zero);
        dim.raycastTarget = true;

        root = UiKit.NewRect(canvas.transform, "panel", new Vector2(1740, 960), Vector2.zero);
        var bg = Slice(UiKit.NewImage(root, "bg", null, Ink, new Vector2(1740, 960), Vector2.zero), BaseSprite());
        bg.raycastTarget = true;
        var edge = new Color(Gold.r, Gold.g, Gold.b, 0.85f);
        Line(root, "edge_t", new Vector2(1740, 3), new Vector2(0, 479), edge);
        Line(root, "edge_b", new Vector2(1740, 3), new Vector2(0, -479), edge);
        Line(root, "edge_l", new Vector2(3, 960), new Vector2(-869, 0), edge);
        Line(root, "edge_r", new Vector2(3, 960), new Vector2(869, 0), edge);

        // 标题：金色粗体大字，两侧细金线收在小菱形上（仿原版面板标题，如暂停菜单的"游戏暂停"）
        T(root, "title", Tr("创意工坊", "Workshop"), 64f, Gold, new Vector2(420, 84), new Vector2(0, 420), TextAlignmentOptions.Center, true);
        Line(root, "title_l", new Vector2(560, 3), new Vector2(-540, 420), edge);
        Line(root, "title_r", new Vector2(480, 3), new Vector2(480, 420), edge);
        Diamond(root, "dia_l", new Vector2(-240, 420));
        Diamond(root, "dia_r", new Vector2(240, 420));
        MakeButton(root, "close", "×", new Vector2(76, 60), new Vector2(812, 424), () => Workshop.Close("button"), 40f);

        // 汇总行 + 操作按钮（右对齐成一排，宽度与间距固定）
        summary = T(root, "summary", "", 32f, Text, new Vector2(520, 50), new Vector2(-590, 345), TextAlignmentOptions.Left, true);
        MakeButton(root, "open_folder", Tr("打开 mods 文件夹", "Open mods folder"), new Vector2(300, 56), new Vector2(278, 345), OpenModsFolder, 28f);
        MakeButton(root, "all_on", Tr("全部启用", "Enable all"), new Vector2(190, 56), new Vector2(580, 345), () => { Workshop.SetAll(true); Redraw(); }, 28f);
        MakeButton(root, "all_off", Tr("全部禁用", "Disable all"), new Vector2(190, 56), new Vector2(784, 345), () => { Workshop.SetAll(false); Redraw(); }, 28f);

        // 指纹：单独一行小字；点击复制完整指纹
        var fpHit = UiKit.NewImage(root, "fingerprint_hit", null, new Color(1, 1, 1, 0.001f), new Vector2(1700, 40), new Vector2(0, 292));
        fpHit.raycastTarget = true;
        fpHit.gameObject.AddComponent<Button>().onClick.AddListener((UnityEngine.Events.UnityAction)(() => CopyFingerprint()));
        fingerprint = T(fpHit.transform, "fingerprint", "", 22f, Dim, new Vector2(1680, 36), Vector2.zero, TextAlignmentOptions.Left);
        fingerprint.raycastTarget = false;

        // 左：列表；右：详情（各自垫一层稍亮的底）
        Box(root, "list_bg", Panel2, new Vector2(640, 640), new Vector2(-530, -45));
        listScroll = MakeScroll(root, "list", new Vector2(640, 640), new Vector2(-530, -45), out listContent);
        Box(root, "detail_bg", Panel2, new Vector2(1040, 640), new Vector2(330, -45));
        detailScroll = MakeScroll(root, "detail", new Vector2(1040, 640), new Vector2(330, -45), out detailContent);

        // 状态条
        footer = T(root, "footer", "", 26f, Text, new Vector2(1700, 40), new Vector2(0, -400), TextAlignmentOptions.Left);
        footer.enableWordWrapping = false;
        footer.richText = true;
        hint = T(root, "hint", "", 22f, Dim, new Vector2(1700, 32), new Vector2(0, -443), TextAlignmentOptions.Left);
        builtFor = null;
    }

    static void CopyFingerprint()
    {
        if (string.IsNullOrEmpty(fingerprintFull)) return;
        GUIUtility.systemCopyBuffer = fingerprintFull;
        Workshop.Diag("fingerprint-copied");
        fingerprint.text = Tr("已复制指纹", "Fingerprint copied") + "  " + fingerprintFull;
    }

    public static void Destroy()
    {
        if (canvas == null) return;
        UnityEngine.Object.Destroy(canvas.gameObject);
        canvas = null; root = null; listContent = null; detailContent = null; listScroll = null; detailScroll = null;
        previewImage = null;
    }

    public static void Tick()
    {
        // 面板打开期间"逻辑层回报"出现 / 变化时刷新一次状态条
        if (canvas == null) return;
        var err = Workshop.RuntimeError(out var reported);
        var key = (reported ? "r" : "-") + (err ?? "");
        if (builtFor != null && key != builtFor)
        {
            Workshop.Refresh();
            Redraw();
        }
    }

    // ------------------------------------------------------------ 绘制

    public static void Redraw()
    {
        if (canvas == null || Workshop.Snapshot == null) return;
        var snap = Workshop.Snapshot;
        builtFor = (File.Exists(Path.Combine(Plugin.StateDir, "report.json")) ? "r" : "-") + (Workshop.RuntimeError(out _) ?? "");
        summary.text = Workshop.IsZh ? snap.SummaryLine() : $"{snap.Total} mods, {snap.EnabledCount} enabled";
        fingerprintFull = snap.Fingerprint ?? "";
        fingerprint.text = Tr("指纹（联机一致性，点击复制）  ", "Fingerprint (click to copy)  ") + (fingerprintFull.Length == 0 ? Tr("（无）", "(none)") : fingerprintFull);

        DrawList(snap);
        DrawDetail(snap);
        DrawFooter(snap);
        Workshop.Diag($"redraw rows={snap.Entries.Count} selected={Workshop.SelectedId} pending={snap.Pending.Count}");
    }

    static void DrawList(WorkshopSnapshot snap)
    {
        var keep = listScroll.verticalNormalizedPosition;
        UiKit.Clear(listContent);
        listContent.sizeDelta = new Vector2(0, Math.Max(RowH * snap.Entries.Count, 10));
        var y = 0f;
        foreach (var e in snap.Entries)
        {
            var entry = e;
            var selected = entry.Id == Workshop.SelectedId;
            var row = Slice(UiKit.NewImage(listContent, "row_" + entry.Id, null, selected ? new Color(0.25f, 0.21f, 0.10f, 1f) : new Color(0.12f, 0.14f, 0.20f, 1f), new Vector2(628, RowH - 6), Vector2.zero), BaseSprite());
            row.raycastTarget = true;
            var rt = row.rectTransform;
            rt.anchorMin = rt.anchorMax = new Vector2(0.5f, 1f);
            rt.anchoredPosition = new Vector2(0, -(y + RowH / 2f));
            y += RowH;
            var click = row.gameObject.AddComponent<Button>();
            click.onClick.AddListener((UnityEngine.Events.UnityAction)(() => { Workshop.SelectedId = entry.Id; Redraw(); }));
            if (selected)
            {
                Line(rt, "bar", new Vector2(6, RowH - 16), new Vector2(-306, 0), Gold);
                Line(rt, "ln_t", new Vector2(628, 2), new Vector2(0, (RowH - 6) / 2f - 1), new Color(Gold.r, Gold.g, Gold.b, 0.6f));
                Line(rt, "ln_b", new Vector2(628, 2), new Vector2(0, -(RowH - 6) / 2f + 1), new Color(Gold.r, Gold.g, Gold.b, 0.6f));
            }

            T(rt, "order", entry.Index > 0 ? entry.Index.ToString() : "-", 26f, Dim, new Vector2(48, 36), new Vector2(-280, 0), TextAlignmentOptions.Center);
            // 名称两行内放得下（宽 400，可换行），版本 / 作者一行小字在下
            var name = T(rt, "name", entry.Meta.DisplayName(Workshop.Lang()), 30f, Text, new Vector2(390, 62), new Vector2(-45, 12), TextAlignmentOptions.Left, true);
            name.enableWordWrapping = true;
            name.overflowMode = TextOverflowModes.Ellipsis;
            T(rt, "sub", $"v{entry.Meta.Version}   {entry.Meta.Author}".TrimEnd(), 22f, Dim, new Vector2(390, 28), new Vector2(-45, -30), TextAlignmentOptions.Left);
            T(rt, "status", StatusText.Label(entry.Status, Workshop.IsZh) + (entry.PendingChange ? "*" : ""), 25f, StatusColor(entry.Status), new Vector2(170, 36), new Vector2(222, 16), TextAlignmentOptions.Right, true);
            if (entry.PendingChange)
                T(rt, "pending", entry.PendingWillLoad ? Tr("重启后启用", "on after restart") : Tr("重启后停用", "off after restart"), 20f, Warn, new Vector2(170, 28), new Vector2(222, -22), TextAlignmentOptions.Right);
        }

        listScroll.verticalNormalizedPosition = keep;
    }

    static void DrawDetail(WorkshopSnapshot snap)
    {
        UiKit.Clear(detailContent);
        previewImage = null;
        var e = snap.Entries.FirstOrDefault(x => x.Id == Workshop.SelectedId);
        if (e == null)
        {
            T(detailContent, "empty", Tr("没有安装任何 mod。把 mod 文件夹放进 BepInEx/mods 后重启游戏。", "No mods installed. Put mod folders into BepInEx/mods and restart."), 28f, Dim, new Vector2(980, 70), new Vector2(0, -80), TextAlignmentOptions.Center);
            detailContent.sizeDelta = new Vector2(0, 160);
            return;
        }

        var lang = Workshop.Lang();
        var sb = new StringBuilder();
        string Hex(Color c) => "#" + ColorUtility.ToHtmlStringRGB(c);

        var sprite = e.Info != null ? LoadPreview(e) : null;
        if (sprite != null)
        {
            var h = 230f;
            var w = Math.Min(400f, h * sprite.rect.width / Math.Max(1f, sprite.rect.height));
            previewImage = UiKit.NewImage(detailContent, "preview", sprite, Color.white, new Vector2(w, h), Vector2.zero);
            var prt = previewImage.rectTransform;
            prt.anchorMin = prt.anchorMax = new Vector2(1f, 1f);
            prt.pivot = new Vector2(1f, 1f);
            prt.anchoredPosition = new Vector2(-20, -20);
        }

        sb.Append($"<size=44><color={Hex(Gold)}>{Esc(e.Meta.DisplayName(lang))}</color></size>\n");
        sb.Append($"<color={Hex(Dim)}>id  </color>{Esc(e.Id)}     <color={Hex(Dim)}>{Tr("版本", "version")}  </color>{Esc(e.Meta.Version)}\n");
        if (!string.IsNullOrEmpty(e.Meta.Author)) sb.Append($"<color={Hex(Dim)}>{Tr("作者", "author")}  </color>{Esc(e.Meta.Author)}\n");
        if (!string.IsNullOrEmpty(e.Meta.Homepage)) sb.Append($"<color={Hex(Dim)}>{Tr("主页", "homepage")}  </color>{Esc(e.Meta.Homepage)}\n");
        sb.Append($"<color={Hex(Dim)}>{Tr("状态", "status")}  </color><color={Hex(StatusColor(e.Status))}>{StatusText.Label(e.Status, Workshop.IsZh)}</color>");
        if (e.PendingChange) sb.Append($"    <color={Hex(Warn)}>{(e.PendingWillLoad ? Tr("重启后将加载", "will load after restart") : Tr("重启后将不再加载", "will not load after restart"))}</color>");
        sb.Append('\n');
        if (e.Index > 0) sb.Append($"<color={Hex(Dim)}>{Tr("加载顺序", "load order")}  </color>#{e.Index}\n");
        var desc = e.Meta.DisplayDesc(lang);
        if (!string.IsNullOrEmpty(desc)) sb.Append($"\n{Esc(desc)}\n");
        if (e.Meta.Requires.Count > 0)
        {
            sb.Append($"\n<color={Hex(Gold)}>{Tr("依赖", "Requires")}</color>\n");
            foreach (var dep in e.Meta.Requires)
            {
                var d = snap.Entries.FirstOrDefault(x => x.Id == dep);
                var st = d == null ? Tr("未安装", "not installed") : StatusText.Label(d.Status, Workshop.IsZh);
                sb.Append($"  {Esc(dep)}   <color={Hex(d == null || d.Status != ModStatus.Enabled ? Bad : Good)}>{st}</color>\n");
            }
        }

        if (e.Info != null)
        {
            var groups = ContentSummary.Of(e.Info.Dir, e.Meta.Modules, lang);
            sb.Append($"\n<color={Hex(Gold)}>{Tr("内容清单", "Contents")}</color>\n");
            if (groups.Count == 0) sb.Append($"  <color={Hex(Dim)}>{Tr("（没有声明任何内容）", "(nothing declared)")}</color>\n");
            foreach (var g in groups)
            {
                sb.Append($"  <color={Hex(Gold)}>{Esc(g.Kind)}</color> ×{g.Items.Count}\n");
                foreach (var item in g.Items.Take(30)) sb.Append($"      {Esc(item)}\n");
                if (g.Items.Count > 30) sb.Append($"      <color={Hex(Dim)}>… {Tr("还有", "and")} {g.Items.Count - 30}</color>\n");
            }
        }

        if (e.Status == ModStatus.LoadError || e.Status == ModStatus.Conflict || e.Status == ModStatus.DependencyMissing || e.Status == ModStatus.DependencyDisabled)
        {
            sb.Append($"\n<color={Hex(Bad)}>{Tr("原因", "Reason")}</color>\n");
            sb.Append($"{Esc(e.Message)}\n");
        }

        var width = previewImage != null ? 560f : 980f;
        var tmp = T(detailContent, "text", sb.ToString(), 28f, Text, new Vector2(width, 100), Vector2.zero, TextAlignmentOptions.TopLeft);
        tmp.enableWordWrapping = true;
        tmp.richText = true;
        var trt = tmp.rectTransform;
        trt.anchorMin = trt.anchorMax = new Vector2(0f, 1f);
        trt.pivot = new Vector2(0f, 1f);
        trt.anchoredPosition = new Vector2(20, -20);
        var textH = Math.Max(tmp.GetPreferredValues(tmp.text, width, 0f).y, 40f);
        trt.sizeDelta = new Vector2(width, textH);
        var y = 20 + textH + 24;
        if (previewImage != null) y = Math.Max(y, 20 + 230 + 24);

        if (e.Info != null)
        {
            var label = e.UserEnabled ? Tr("禁用此 mod（重启后生效）", "Disable (after restart)") : Tr("启用此 mod（重启后生效）", "Enable (after restart)");
            var id = e.Id;
            var enable = !e.UserEnabled;
            var btn = MakeButton(detailContent, "toggle", label, new Vector2(470, 64), Vector2.zero, () => { Workshop.SetEnabled(id, enable); Redraw(); }, 30f);
            var brt = btn.GetComponent<RectTransform>();
            brt.anchorMin = brt.anchorMax = new Vector2(0f, 1f);
            brt.pivot = new Vector2(0.5f, 0.5f);
            brt.anchoredPosition = new Vector2(20 + 235, -(y + 32));
            y += 64 + 24;
        }

        detailContent.sizeDelta = new Vector2(0, y);
        detailScroll.verticalNormalizedPosition = 1f;
    }

    static void DrawFooter(WorkshopSnapshot snap)
    {
        var sb = new StringBuilder();
        if (snap.GlobalOk) sb.Append($"<color=#{ColorUtility.ToHtmlStringRGB(Good)}>{Tr("本次启动：mod 已生效", "This session: mods active")}</color>");
        else
        {
            var first = (snap.GlobalMessage ?? "").Replace("\r", "").Split('\n').LastOrDefault(l => l.Trim().Length > 0) ?? "";
            if (first.Length > 100) first = first.Substring(0, 100) + "…";
            sb.Append($"<color=#{ColorUtility.ToHtmlStringRGB(Bad)}>{Tr("本次启动：mod 未生效（任一 mod 出错整套不启用）", "This session: mods NOT active (any error disables all)")}  {Esc(first)}</color>");
        }

        if (snap.Pending.Count > 0)
            sb.Append($"      <color=#{ColorUtility.ToHtmlStringRGB(Warn)}>{snap.Pending.Count} {Tr("项变更将在重启游戏后生效", "change(s) apply after restarting the game")}</color>");
        footer.text = sb.ToString();
        hint.text = Tr("Esc / 热键 关闭", "Esc / hotkey to close") + $" ({Workshop.Hotkey})"
                    + (Workshop.InWar ? Tr("    局内打开：启用 / 禁用同样只写配置，重启后生效", "    opened in a run: toggles are saved, applied after restart") : "")
                    + (Workshop.DevConsoleOn ? Tr("    开发控制台已开启（F8）", "    dev console on (F8)") : "");
    }

    // ------------------------------------------------------------ 小部件

    /// <summary>面板按钮：原版通用按钮底 btn_common2（九宫格）+ 我们自己的粗体 TMP 文字（克隆菜单按钮在这个尺寸下文字发虚，已弃用）。</summary>
    static GameObject MakeButton(Transform parent, string name, string label, Vector2 size, Vector2 pos, Action onClick, float fontSize)
    {
        var img = UiKit.NewImage(parent, name, null, Color.white, size, pos);
        var sprite = ButtonSprite();
        if (sprite != null) Slice(img, sprite); else img.color = new Color(0.30f, 0.24f, 0.10f, 1f);
        img.raycastTarget = true;
        var b = img.gameObject.AddComponent<Button>();
        b.onClick.AddListener((UnityEngine.Events.UnityAction)(() =>
        {
            try { onClick(); }
            catch (Exception e) { Plugin.L.LogError($"GFDIAG workshop click-failed name={name} {e}"); }
        }));
        var t = T(img.transform, "label", label, fontSize, Text, size, Vector2.zero, TextAlignmentOptions.Center, true);
        t.raycastTarget = false;
        return img.gameObject;
    }

    static void Line(Transform parent, string name, Vector2 size, Vector2 pos, Color color) =>
        UiKit.NewImage(parent, name, null, color, size, pos).raycastTarget = false;

    static void Diamond(Transform parent, string name, Vector2 pos) =>
        UiKit.NewImage(parent, name, null, Gold, new Vector2(12, 12), pos, 45f).raycastTarget = false;

    static ScrollRect MakeScroll(Transform parent, string name, Vector2 size, Vector2 pos, out RectTransform content)
    {
        var holder = UiKit.NewImage(parent, name, null, new Color(0, 0, 0, 0.01f), size, pos);
        holder.raycastTarget = true;
        var viewport = UiKit.NewRect(holder.transform, "viewport", size, Vector2.zero);
        viewport.anchorMin = Vector2.zero; viewport.anchorMax = Vector2.one; viewport.sizeDelta = Vector2.zero;
        viewport.gameObject.AddComponent<RectMask2D>();
        var c = UiKit.NewRect(viewport, "content", new Vector2(0, 100), Vector2.zero);
        c.anchorMin = new Vector2(0f, 1f); c.anchorMax = new Vector2(1f, 1f); c.pivot = new Vector2(0.5f, 1f);
        c.anchoredPosition = Vector2.zero; c.sizeDelta = new Vector2(0, 100);
        var scroll = holder.gameObject.AddComponent<ScrollRect>();
        scroll.viewport = viewport;
        scroll.content = c;
        scroll.horizontal = false;
        scroll.vertical = true;
        scroll.movementType = ScrollRect.MovementType.Clamped;
        scroll.scrollSensitivity = 40f;
        content = c;
        return scroll;
    }

    static Color StatusColor(ModStatus s) => s switch
    {
        ModStatus.Enabled => Good,
        ModStatus.Disabled => Dim,
        ModStatus.DependencyDisabled => Warn,
        _ => Bad,
    };

    static string Esc(string s) => (s ?? "").Replace("<", "‹");

    static void OpenModsFolder()
    {
        var dir = Path.Combine(BepInEx.Paths.BepInExRootPath, "mods");
        Directory.CreateDirectory(dir);
        Workshop.Diag($"open-folder dir={dir}");
        Application.OpenURL("file:///" + dir.Replace('\\', '/'));
    }

    static Sprite LoadPreview(WorkshopEntry e)
    {
        try
        {
            var rel = string.IsNullOrEmpty(e.Meta.Preview) ? "preview.png" : e.Meta.Preview;
            var file = Path.GetFullPath(Path.Combine(e.Info.Dir, rel));
            if (!file.StartsWith(Path.GetFullPath(e.Info.Dir), StringComparison.Ordinal) || !File.Exists(file)) return null;   // 只读 mod 目录内的文件
            if (Previews.TryGetValue(file, out var cached) && cached != null) return cached;
            var tex = new Texture2D(2, 2, TextureFormat.RGBA32, false, false);
            if (!ImageConversion.LoadImage(tex, (Il2CppStructArray<byte>)File.ReadAllBytes(file)))
            {
                Workshop.Diag($"preview-decode-failed mod={e.Id} file={file}");
                return null;
            }

            tex.hideFlags = HideFlags.DontUnloadUnusedAsset;
            var sprite = Sprite.Create(tex, new Rect(0, 0, tex.width, tex.height), new Vector2(0.5f, 0.5f), 100f, 0);
            sprite.hideFlags = HideFlags.DontUnloadUnusedAsset;
            Previews[file] = sprite;
            Workshop.Diag($"preview mod={e.Id} {tex.width}x{tex.height}");
            return sprite;
        }
        catch (Exception ex)
        {
            Workshop.Diag($"preview-failed mod={e.Id} {ex.Message}");
            return null;
        }
    }
}
