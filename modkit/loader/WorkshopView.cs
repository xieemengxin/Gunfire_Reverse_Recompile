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
    internal static readonly Color Ink = new(0.045f, 0.055f, 0.085f, 1f);
    internal static readonly Color Panel2 = new(0.085f, 0.10f, 0.15f, 1f);
    internal static readonly Color Gold = new(0.95f, 0.80f, 0.46f, 1f);
    internal static readonly Color Text = new(0.98f, 0.97f, 0.93f, 1f);
    internal static readonly Color Dim = new(0.80f, 0.82f, 0.86f, 1f);
    internal static readonly Color Good = new(0.50f, 0.95f, 0.60f, 1f);
    internal static readonly Color Bad = new(1f, 0.55f, 0.50f, 1f);
    internal static readonly Color Warn = new(1f, 0.82f, 0.40f, 1f);

    const float RowH = 108f;

    static Sprite borrowedBg, borrowedHighlight;
    static string borrowLog = "";

    static Canvas canvas;
    static RectTransform root, listContent, detailContent;
    static TextMeshProUGUI summary, fingerprint, footer, hint;
    static string fingerprintFull = "";
    static TextMeshProUGUI banner, disableAllLabel;
    static RectTransform inst;
    static Image tabInstalledImg, tabMarketImg;
    internal static bool MarketTab;
    internal static RectTransform Root => root;
    static float confirmDisableUntil;
    static bool firstListDraw = true;
    static ScrollRect listScroll, detailScroll;
    static Image previewImage;
    static readonly Dictionary<string, Sprite> Previews = new(StringComparer.Ordinal);
    static string builtFor;
    static TMP_FontAsset boldFont;

    // 面板底板 / 按钮底：取自原版（见 workshop_sprites 清单）。UIbase 是游戏通用的 5px 九宫格纯底（界面里到处用，染色后当底板），btn_common2 是游戏通用按钮底（九宫格 33,29,34,29）。
    internal static Sprite BaseSprite() => UiKit.FindSprite("UIbase");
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

    internal static string Tr(string zh, string en) => Workshop.IsZh ? zh : en;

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
    internal static TextMeshProUGUI T(Transform parent, string name, string text, float size, Color color, Vector2 area, Vector2 pos, TextAlignmentOptions align, bool bold = false)
    {
        var t = UiKit.NewTmp(parent, name, text, size, color, area, pos);
        if (bold && Bold() != null) t.font = Bold();
        t.alignment = align;
        return t;
    }

    /// <summary>
    ///     左对齐文字：矩形左缘固定在 left（相对父节点中心），宽度取文字实际宽度（超过 maxW 就按 maxW 换行、高度取 wrapH）——
    ///     不依赖 TMP 的对齐设置（实机上 Left 对齐没有生效，文字被居中）。
    /// </summary>
    internal static TextMeshProUGUI L(Transform parent, string name, string text, float size, Color color, float left, float y, float maxW, float h, bool bold = false, float wrapH = 0f)
    {
        var t = UiKit.NewTmp(parent, name, text, size, color, new Vector2(maxW, h), new Vector2(left, y));
        if (bold && Bold() != null) t.font = Bold();
        t.alignment = TextAlignmentOptions.Left;
        t.enableWordWrapping = false;
        var rt = t.rectTransform;
        rt.pivot = new Vector2(0f, 0.5f);
        rt.anchoredPosition = new Vector2(left, y);
        var w = t.preferredWidth + 4f;
        if (wrapH > 0 && w > maxW) { t.enableWordWrapping = true; t.overflowMode = TextOverflowModes.Ellipsis; rt.sizeDelta = new Vector2(maxW, wrapH); }
        else rt.sizeDelta = new Vector2(Math.Min(maxW, Math.Max(w, 8f)), h);
        t.raycastTarget = false;
        return t;
    }

    /// <summary>右对齐文字：矩形右缘固定在 right（相对父节点中心），宽度取文字实际宽度。</summary>
    internal static TextMeshProUGUI R(Transform parent, string name, string text, float size, Color color, float right, float y, float maxW, float h, bool bold = false)
    {
        var t = UiKit.NewTmp(parent, name, text, size, color, new Vector2(maxW, h), new Vector2(right, y));
        if (bold && Bold() != null) t.font = Bold();
        t.alignment = TextAlignmentOptions.Right;
        t.enableWordWrapping = false;
        var rt = t.rectTransform;
        rt.pivot = new Vector2(1f, 0.5f);
        rt.anchoredPosition = new Vector2(right, y);
        rt.sizeDelta = new Vector2(Math.Min(maxW, Math.Max(t.preferredWidth + 4f, 8f)), h);
        t.raycastTarget = false;
        return t;
    }

    /// <summary>改文字并把矩形宽度调成文字实际宽度（配合 L / R：对齐靠矩形边缘，不靠 TMP 的对齐设置）。</summary>
    internal static void SetText(TextMeshProUGUI t, string text)
    {
        if (t == null) return;
        t.text = text;
        var rt = t.rectTransform;
        rt.sizeDelta = new Vector2(Math.Min(1680f, Math.Max(t.preferredWidth + 6f, 8f)), rt.sizeDelta.y);
    }

    internal static Image Slice(Image img, Sprite sprite)
    {
        if (sprite != null) { img.sprite = sprite; img.type = Image.Type.Sliced; }
        return img;
    }

    internal static Image Box(Transform parent, string name, Color color, Vector2 size, Vector2 pos)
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
        // 面板本体：配置 Workshop.PanelSprite（缺省 bg_popup）指定的原版精灵（九宫格），取不到 / 配成 none 时用 UIbase 纯底 + 自画金边
        var panelName = Workshop.PanelSpriteName;
        var panelSprite = string.IsNullOrEmpty(panelName) || panelName == "none" ? null : UiKit.FindSprite(panelName);
        Workshop.Diag($"panel-sprite want={panelName} got={(panelSprite != null ? panelSprite.name + " border=" + panelSprite.border + " rect=" + panelSprite.rect.width.ToString("0") + "x" + panelSprite.rect.height.ToString("0") : "null")}");
        // bg_popup 本身是灰褐色，乘一个深蓝灰的色调，与里面的深蓝列表区协调；边框随之变暗但仍可见
        var bg = UiKit.NewImage(root, "bg", null, panelSprite != null ? new Color(0.30f, 0.34f, 0.50f, 1f) : Ink, new Vector2(1740, 960), Vector2.zero);
        Slice(bg, panelSprite ?? BaseSprite());
        bg.raycastTarget = true;
        var edge = new Color(Gold.r, Gold.g, Gold.b, 0.85f);
        if (panelSprite == null)
        {
            Line(root, "edge_t", new Vector2(1740, 3), new Vector2(0, 479), edge);
            Line(root, "edge_b", new Vector2(1740, 3), new Vector2(0, -479), edge);
            Line(root, "edge_l", new Vector2(3, 960), new Vector2(-869, 0), edge);
            Line(root, "edge_r", new Vector2(3, 960), new Vector2(869, 0), edge);
        }

        // 标题：金色粗体大字，两侧细金线收在小菱形上（仿原版面板标题，如暂停菜单的"游戏暂停"）
        T(root, "title", Tr("创意工坊", "Workshop"), 64f, Gold, new Vector2(420, 84), new Vector2(0, 424), TextAlignmentOptions.Center, true);
        Line(root, "title_l", new Vector2(560, 3), new Vector2(-540, 424), edge);
        Line(root, "title_r", new Vector2(480, 3), new Vector2(480, 424), edge);
        Diamond(root, "dia_l", new Vector2(-240, 424));
        Diamond(root, "dia_r", new Vector2(240, 424));
        MakeButton(root, "close", "×", new Vector2(76, 60), new Vector2(812, 424), () => Workshop.Close("button"), 40f);

        // 页签：已安装 | 市场
        var tabA = MakeButton(root, "tab_installed", Tr("已安装", "Installed"), new Vector2(180, 56), new Vector2(-765, 358), () => SetTab(false), 28f);
        var tabB = MakeButton(root, "tab_market", Tr("市场", "Market"), new Vector2(180, 56), new Vector2(-575, 358), () => SetTab(true), 28f);
        tabInstalledImg = tabA.GetComponent<Image>();
        tabMarketImg = tabB.GetComponent<Image>();

        // "已安装"页的所有控件放在 inst 下，切到"市场"页时整组隐藏
        inst = UiKit.NewRect(root, "installed", new Vector2(1740, 960), Vector2.zero);

        // 汇总行 + 操作按钮（右对齐成一排，宽度与间距固定）
        summary = L(inst, "summary", "", 30f, Text, -450f, 358f, 440f, 50f, true);
        MakeButton(inst, "open_folder", Tr("打开 mods 文件夹", "Open mods folder"), new Vector2(300, 56), new Vector2(244, 358), OpenModsFolder, 28f);
        MakeButton(inst, "all_on", Tr("全部启用", "Enable all"), new Vector2(190, 56), new Vector2(551, 358), () => { Workshop.SetAll(true); Redraw(); }, 28f);
        var offBtn = MakeButton(inst, "all_off", Tr("全部禁用", "Disable all"), new Vector2(190, 56), new Vector2(755, 358), OnDisableAll, 28f);
        disableAllLabel = offBtn.transform.Find("label").GetComponent<TextMeshProUGUI>();

        // 指纹：单独一行小字（只显示前 16 位），点击复制完整值
        var fpHit = UiKit.NewImage(inst, "fingerprint_hit", null, new Color(1, 1, 1, 0.001f), new Vector2(1000, 36), new Vector2(-340, 303));
        fpHit.raycastTarget = true;
        fpHit.gameObject.AddComponent<Button>().onClick.AddListener((UnityEngine.Events.UnityAction)(() => CopyFingerprint()));
        fingerprint = L(fpHit.transform, "fingerprint", "", 22f, Dim, -495f, 0f, 990f, 34f);
        fingerprint.raycastTarget = false;

        // 左：列表；右：详情（各自垫一层不透明的暗底）
        Box(inst, "list_bg", Panel2, new Vector2(640, 630), new Vector2(-530, -55));
        listScroll = MakeScroll(inst, "list", new Vector2(640, 630), new Vector2(-530, -55), out listContent);
        Box(inst, "detail_bg", Panel2, new Vector2(1040, 630), new Vector2(330, -55));
        detailScroll = MakeScroll(inst, "detail", new Vector2(1040, 630), new Vector2(330, -55), out detailContent);

        // "重启后生效"醒目条 + 状态条
        banner = L(root, "banner", "", 30f, Warn, -840f, -392f, 1680f, 40f, true);
        footer = L(root, "footer", "", 24f, Text, -840f, -424f, 1680f, 36f);
        footer.enableWordWrapping = false;
        footer.richText = true;
        hint = L(root, "hint", "", 20f, Dim, -840f, -456f, 1680f, 30f);
        builtFor = null;
        firstListDraw = true;
        MarketTab = false;
        SetTab(false, redraw: false);
    }

    /// <summary>切换页签：已安装 / 市场。</summary>
    internal static void SetTab(bool market, bool redraw = true)
    {
        MarketTab = market;
        if (inst != null) inst.gameObject.SetActive(!market);
        if (tabInstalledImg != null) tabInstalledImg.color = market ? Color.white : new Color(0.75f, 0.60f, 0.25f, 1f);
        if (tabMarketImg != null) tabMarketImg.color = market ? new Color(0.75f, 0.60f, 0.25f, 1f) : Color.white;
        WorkshopMarketView.Show(market);
        if (redraw && !market) Redraw();
    }

    /// <summary>"全部禁用"要二次确认：第一次点击把按钮改成"再点一次确认"，3 秒内再点才执行。</summary>
    static void OnDisableAll()
    {
        if (Time.unscaledTime < confirmDisableUntil)
        {
            confirmDisableUntil = 0;
            Workshop.SetAll(false);
            Redraw();
            return;
        }

        confirmDisableUntil = Time.unscaledTime + 3f;
        disableAllLabel.text = Tr("再点一次确认", "Click again");
        disableAllLabel.color = Bad;
    }

    static void CopyFingerprint()
    {
        if (string.IsNullOrEmpty(fingerprintFull)) return;
        GUIUtility.systemCopyBuffer = fingerprintFull;
        Workshop.Diag("fingerprint-copied");
        SetText(fingerprint, Tr("已复制完整指纹（", "Copied full fingerprint (") + fingerprintFull.Length + Tr(" 位）", " chars)"));
    }

    public static void Destroy()
    {
        if (canvas == null) return;
        UnityEngine.Object.Destroy(canvas.gameObject);
        canvas = null; root = null; listContent = null; detailContent = null; listScroll = null; detailScroll = null;
        previewImage = null; inst = null; tabInstalledImg = null; tabMarketImg = null;
        WorkshopMarketView.Destroy();
        Bars.Clear();
    }

    public static void Tick()
    {
        // 面板打开期间"逻辑层回报"出现 / 变化时刷新一次状态条
        if (canvas == null) return;
        if (disableAllLabel != null && confirmDisableUntil > 0 && Time.unscaledTime >= confirmDisableUntil)
        {
            confirmDisableUntil = 0;
            disableAllLabel.text = Tr("全部禁用", "Disable all");
            disableAllLabel.color = Text;
        }

        UpdateBars();
        if (MarketTab) { WorkshopMarketView.Tick(); return; }
        Wheel();
        var err = Workshop.RuntimeError(out var reported);
        var key = (reported ? "r" : "-") + (err ?? "");
        if (builtFor != null && key != builtFor)
        {
            Workshop.Refresh();
            Redraw();
        }
    }

    /// <summary>滚轮 / PageUp / PageDown：自己处理（不依赖 ScrollRect 收到事件），鼠标在哪个区域就滚哪个。</summary>
    static void Wheel()
    {
        var wheel = Input.mouseScrollDelta.y;
        var page = (Input.GetKeyDown(KeyCode.PageUp) ? 1 : 0) - (Input.GetKeyDown(KeyCode.PageDown) ? 1 : 0);
        if (Math.Abs(wheel) < 0.01f && page == 0) return;
        var pos = (Vector2)Input.mousePosition;
        ScrollBy(detailScroll, detailContent, pos, wheel, page);
        ScrollBy(listScroll, listContent, pos, wheel, page);
    }

    internal static void ScrollBy(ScrollRect scroll, RectTransform content, Vector2 mouse, float wheel, int page)
    {
        if (scroll == null || content == null) return;
        var holder = scroll.GetComponent<RectTransform>();
        if (!RectTransformUtility.RectangleContainsScreenPoint(holder, mouse, null)) return;
        var max = Math.Max(0f, content.sizeDelta.y - holder.rect.height);
        var p = content.anchoredPosition;
        p.y = Mathf.Clamp(p.y - wheel * 80f + page * 500f * -1f, 0f, max);
        content.anchoredPosition = p;
    }

    // ------------------------------------------------------------ 绘制

    public static void Redraw()
    {
        if (canvas == null || Workshop.Snapshot == null) return;
        var snap = Workshop.Snapshot;
        builtFor = (File.Exists(Path.Combine(Plugin.StateDir, "report.json")) ? "r" : "-") + (Workshop.RuntimeError(out _) ?? "");
        SetText(summary, Workshop.IsZh ? snap.SummaryLine() : $"{snap.Total} mods, {snap.EnabledCount} enabled");
        fingerprintFull = snap.Fingerprint ?? "";
        SetText(fingerprint, Tr("指纹（联机一致性）  ", "Fingerprint  ") + (fingerprintFull.Length == 0 ? Tr("（无）", "(none)") : fingerprintFull.Substring(0, Math.Min(16, fingerprintFull.Length)) + Tr("…（点击复制完整值）", "... (click to copy)")));

        DrawList(snap);
        DrawDetail(snap);
        DrawFooter(snap);
        Workshop.Diag($"redraw rows={snap.Entries.Count} selected={Workshop.SelectedId} pending={snap.Pending.Count}");
    }

    static void DrawList(WorkshopSnapshot snap)
    {
        var keepY = listContent.anchoredPosition.y;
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

            // 行内布局（行宽 628，中心为 0）：启用勾选框 / 序号 / 名称 / 版本作者靠左固定，状态靠右固定，互不依赖对齐设置
            // 勾选框与 mod 自定义界面的 checkbox 是同一个实现（UiWidgets.Checkbox：原版 toggle_common 方框 + icon_checkmark 勾）；点它只切换启用（重启后生效），点行的其它地方是选中
            var check = UiWidgets.Checkbox(rt, "enabled", 8f, (RowH - 6 - 44f) / 2f, 44f, 44f, null, entry.UserEnabled, 24f, Text,
                                           v => { Workshop.SetEnabled(entry.Id, v); Workshop.SelectedId = entry.Id; Redraw(); });
            check.Enabled = entry.Info != null;
            if (!check.Enabled) check.Root.AddComponent<CanvasGroup>().alpha = 0.35f;
            L(rt, "order", entry.Index > 0 ? entry.Index.ToString() : "-", 22f, Dim, -256f, 0f, 30f, 36f);
            L(rt, "name", entry.Meta.DisplayName(Workshop.Lang()) + (entry.Info?.Csharp != null ? "  <color=#ff9a3c>[C#]</color>" : ""), 28f, Text, -222f, 14f, 360f, 40f, true, 76f);   // 带 C# 插件的醒目标记
            L(rt, "sub", $"v{entry.Meta.Version}   {entry.Meta.Author}".TrimEnd(), 22f, Dim, -222f, -32f, 360f, 28f);
            R(rt, "status", StatusText.Label(entry.Status, Workshop.IsZh) + (entry.PendingChange ? "*" : ""), 22f, StatusColor(entry.Status), 290f, 18f, 150f, 34f, true);
            if (entry.PendingChange)
                R(rt, "pending", entry.PendingWillLoad ? Tr("重启后启用", "on after restart") : Tr("重启后停用", "off after restart"), 19f, Warn, 290f, -20f, 150f, 28f);
        }

        listContent.anchoredPosition = new Vector2(0, firstListDraw ? 0f : Math.Min(keepY, Math.Max(0f, listContent.sizeDelta.y - 630f)));
        firstListDraw = false;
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

        var missing = ResMissDiag.PathsOf(e.Id);
        if (missing.Count > 0)
        {
            sb.Append($"\n<color={Hex(Warn)}>{Tr("本次运行中未找到的资源", "Resources not found this run")} ×{missing.Count}</color>\n");
            foreach (var m in missing.Take(20)) sb.Append($"  {Esc(m)}\n");
        }

        var cs = e.Info?.Csharp;
        var needConfirm = cs != null && !CsharpTrust.Trusted(e.Info, Workshop.NowTrusted);
        if (cs != null)
        {
            // 带 C# 插件：醒目说明它是可执行代码；没确认过的要使用者明确确认才会加载
            sb.Append($"\n<color=#ff9a3c>{Tr("C# 插件（可执行代码）", "C# plugins (executable code)")}</color>\n");
            sb.Append($"  {Tr("程序集", "assemblies")}  {Esc(string.Join(", ", cs.Assemblies))}\n");
            if (cs.Nodes.Count > 0) sb.Append($"  {Tr("自定义节点", "custom nodes")}  {Esc(string.Join(", ", cs.Nodes))}\n");
            sb.Append($"  <color={Hex(Dim)}>{Tr("C# 插件和 mod 的 Python 逻辑一样能在你的电脑上做任何事（读写文件、联网……）。只启用你信任的作者的 mod。", "C# plugins, like the mod's Python logic, can do anything on your computer (files, network...). Only enable mods from authors you trust.")}</color>\n");
            if (needConfirm) sb.Append($"  <color={Hex(Warn)}>{Tr("尚未确认：确认之前不会加载（程序集更新后要重新确认）。", "Not confirmed yet: it will not load until you confirm (re-confirm after the assemblies change).")}</color>\n");
            else sb.Append($"  <color={Hex(Good)}>{Tr("已确认信任（重启后生效）", "Trusted (applies after restart)")}</color>\n");
            var plugErr = PluginErrors.Of(e.Id);
            if (plugErr.Count > 0)
            {
                sb.Append($"  <color={Hex(Bad)}>{Tr("插件最近的错误", "Recent plugin errors")} ×{plugErr.Count}</color>\n");
                foreach (var pe in plugErr.Skip(Math.Max(0, plugErr.Count - 6))) sb.Append($"    {Esc(pe.Length > 200 ? pe.Substring(0, 200) + "…" : pe)}\n");
            }
        }

        if (e.Status == ModStatus.LoadError || e.Status == ModStatus.Conflict || e.Status == ModStatus.DependencyMissing || e.Status == ModStatus.DependencyDisabled)
        {
            sb.Append($"\n<color={Hex(Bad)}>{Tr("原因", "Reason")}</color>\n");
            sb.Append($"{Esc(e.Message)}\n");
        }

        var width = previewImage != null ? 560f : 980f;   // 内容超出时由 Wheel() 滚动
        var tmp = T(detailContent, "text", sb.ToString(), 28f, Text, new Vector2(width, 100), Vector2.zero, TextAlignmentOptions.TopLeft);
        tmp.enableWordWrapping = true;
        tmp.richText = true;
        var trt = tmp.rectTransform;
        trt.anchorMin = trt.anchorMax = new Vector2(0f, 1f);
        trt.pivot = new Vector2(0f, 1f);
        trt.anchoredPosition = new Vector2(20, -20);
        var textH = Math.Max(tmp.GetPreferredValues(tmp.text, width, 0f).y, 40f);
        trt.sizeDelta = new Vector2(width, textH);
        var y = 20 + textH + 60;
        if (previewImage != null) y = Math.Max(y, 20 + 230 + 24);

        if (e.Info != null)
        {
            // 启用勾选框（与列表行里的同一个实现）；"重启后生效"写在文字里，切换后底部还有醒目的提示条
            var id = e.Id;
            UiWidgets.Checkbox(detailContent, "toggle", 20f, y + 10f, 640f, 48f, Tr("启用此 mod（重启游戏后生效）", "Enable this mod (applies after restart)"), e.UserEnabled, 30f, Text,
                               v => { Workshop.SetEnabled(id, v); Redraw(); });
            y += 64 + 24;
            if (cs != null)
            {
                // 首次启用含 C# 插件的 mod：明确确认（写进 mods_enabled.json 的 csharp_trusted，按程序集哈希）
                var label = needConfirm ? Tr("我了解这是可执行代码，信任并启用它的 C# 插件", "I understand this is executable code: trust and enable its C# plugins")
                                        : Tr("撤销对它的 C# 插件的信任", "Revoke trust in its C# plugins");
                var go = MakeButton(detailContent, "csharp_trust", label, new Vector2(needConfirm ? 760 : 460, 58), Vector2.zero,
                                    () => { if (needConfirm) Workshop.ConfirmCsharp(id); else Workshop.RevokeCsharp(id); Redraw(); }, 24f);
                var brt = go.GetComponent<RectTransform>();
                brt.anchorMin = brt.anchorMax = new Vector2(0f, 1f);
                brt.pivot = new Vector2(0f, 0.5f);
                brt.anchoredPosition = new Vector2(20, -(y + 29));
                y += 58 + 24;
            }
        }

        detailContent.sizeDelta = new Vector2(0, y);
        detailContent.anchoredPosition = Vector2.zero;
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

        footer.richText = true;
        if (ResMissDiag.Entries.Count > 0)
            sb.Append($"      <color=#{ColorUtility.ToHtmlStringRGB(Warn)}>{Tr($"本次运行有 {ResMissDiag.Entries.Count} 个资源未找到（详见日志", $"{ResMissDiag.Entries.Count} resource(s) not found this run (see log")}{(ResMissDiag.UnrelatedCount > 0 ? Tr($"；{ResMissDiag.UnrelatedCount} 个与 mod 无关", $"; {ResMissDiag.UnrelatedCount} unrelated to mods") : "")}{Tr("）", ")")}</color>");
        SetText(footer, sb.ToString());
        SetText(banner, snap.Pending.Count > 0 ? $"{Tr("启用状态已修改（", "Changes saved (")}{snap.Pending.Count}{Tr(" 项）：重启游戏后生效", "): restart the game to apply")}" : "");
        SetText(hint, Tr("Esc 关闭", "Esc to close")
                    + (Workshop.DevConsoleOn ? Tr("    开发控制台已开启（F8）", "    dev console on (F8)") : ""));
    }

    // ------------------------------------------------------------ 小部件

    /// <summary>面板按钮：原版通用按钮底 btn_common2（九宫格）+ 我们自己的粗体 TMP 文字（克隆菜单按钮在这个尺寸下文字发虚，已弃用）。</summary>
    internal static GameObject MakeButton(Transform parent, string name, string label, Vector2 size, Vector2 pos, Action onClick, float fontSize)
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

    internal static void Line(Transform parent, string name, Vector2 size, Vector2 pos, Color color) =>
        UiKit.NewImage(parent, name, null, color, size, pos).raycastTarget = false;

    static void Diamond(Transform parent, string name, Vector2 pos) =>
        UiKit.NewImage(parent, name, null, Gold, new Vector2(12, 12), pos, 45f).raycastTarget = false;

    sealed class Bar { public Image Handle; public RectTransform Content, Track; public float ViewH; }
    static readonly List<Bar> Bars = new();

    /// <summary>右缘一条细滚动条（轨道 + 滑块），只显示位置；每帧由 UpdateBars 跟随内容位置。</summary>
    static void AddBar(Transform holder, RectTransform content, float viewH)
    {
        var track = UiKit.NewImage(holder, "bar_track", null, new Color(1f, 1f, 1f, 0.08f), new Vector2(6, viewH - 8), new Vector2(-4, 0));
        var rt = track.rectTransform;
        rt.anchorMin = rt.anchorMax = new Vector2(1f, 0.5f);
        rt.pivot = new Vector2(1f, 0.5f);
        rt.anchoredPosition = new Vector2(-4, 0);
        var handle = UiKit.NewImage(track.transform, "bar_handle", null, new Color(Gold.r, Gold.g, Gold.b, 0.75f), new Vector2(6, 40), Vector2.zero);
        var hrt = handle.rectTransform;
        hrt.anchorMin = hrt.anchorMax = new Vector2(0.5f, 1f);
        hrt.pivot = new Vector2(0.5f, 1f);
        Bars.Add(new Bar { Handle = handle, Content = content, Track = rt, ViewH = viewH });
    }

    internal static void UpdateBars()
    {
        for (var i = Bars.Count - 1; i >= 0; i--)
        {
            var b = Bars[i];
            if (b.Handle == null || b.Content == null) { Bars.RemoveAt(i); continue; }
            if (!b.Content.gameObject.activeInHierarchy) continue;
            var ch = b.Content.sizeDelta.y;
            var show = ch > b.ViewH + 1f;
            b.Track.gameObject.SetActive(show);
            if (!show) continue;
            var trackH = b.ViewH - 8f;
            var hh = Math.Max(30f, trackH * b.ViewH / ch);
            var t = Mathf.Clamp01(b.Content.anchoredPosition.y / Math.Max(1f, ch - b.ViewH));
            b.Handle.rectTransform.sizeDelta = new Vector2(6, hh);
            b.Handle.rectTransform.anchoredPosition = new Vector2(0, -(trackH - hh) * t);
        }
    }

    internal static ScrollRect MakeScroll(Transform parent, string name, Vector2 size, Vector2 pos, out RectTransform content)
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
        AddBar(holder.transform, c, size.y);
        return scroll;
    }

    internal static Color StatusColor(ModStatus s) => s switch
    {
        ModStatus.Enabled => Good,
        ModStatus.Disabled => Dim,
        ModStatus.DependencyDisabled => Warn,
        ModStatus.CsharpUnconfirmed => Warn,
        _ => Bad,
    };

    internal static void SetHint(string text) { if (hint != null) SetText(hint, text); }

    internal static string Esc(string s) => (s ?? "").Replace("<", "‹");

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
