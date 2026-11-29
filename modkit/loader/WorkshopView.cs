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
        var bg = UiKit.NewImage(root, "bg", null, panelSprite != null ? Color.white : Ink, new Vector2(1740, 960), Vector2.zero);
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
        summary = T(inst, "summary", "", 30f, Text, new Vector2(420, 50), new Vector2(-240, 358), TextAlignmentOptions.Left, true);
        MakeButton(inst, "open_folder", Tr("打开 mods 文件夹", "Open mods folder"), new Vector2(300, 56), new Vector2(278, 358), OpenModsFolder, 28f);
        MakeButton(inst, "all_on", Tr("全部启用", "Enable all"), new Vector2(190, 56), new Vector2(580, 358), () => { Workshop.SetAll(true); Redraw(); }, 28f);
        var offBtn = MakeButton(inst, "all_off", Tr("全部禁用", "Disable all"), new Vector2(190, 56), new Vector2(784, 358), OnDisableAll, 28f);
        disableAllLabel = offBtn.transform.Find("label").GetComponent<TextMeshProUGUI>();

        // 指纹：单独一行小字（只显示前 16 位），点击复制完整值
        var fpHit = UiKit.NewImage(inst, "fingerprint_hit", null, new Color(1, 1, 1, 0.001f), new Vector2(1000, 36), new Vector2(-340, 303));
        fpHit.raycastTarget = true;
        fpHit.gameObject.AddComponent<Button>().onClick.AddListener((UnityEngine.Events.UnityAction)(() => CopyFingerprint()));
        fingerprint = T(fpHit.transform, "fingerprint", "", 22f, Dim, new Vector2(990, 34), Vector2.zero, TextAlignmentOptions.Left);
        fingerprint.raycastTarget = false;

        // 左：列表；右：详情（各自垫一层不透明的暗底）
        Box(inst, "list_bg", Panel2, new Vector2(640, 630), new Vector2(-530, -55));
        listScroll = MakeScroll(inst, "list", new Vector2(640, 630), new Vector2(-530, -55), out listContent);
        Box(inst, "detail_bg", Panel2, new Vector2(1040, 630), new Vector2(330, -55));
        detailScroll = MakeScroll(inst, "detail", new Vector2(1040, 630), new Vector2(330, -55), out detailContent);

        // "重启后生效"醒目条 + 状态条
        banner = T(root, "banner", "", 30f, Warn, new Vector2(1700, 44), new Vector2(0, -396), TextAlignmentOptions.Left, true);
        footer = T(root, "footer", "", 24f, Text, new Vector2(1700, 36), new Vector2(0, -434), TextAlignmentOptions.Left);
        footer.enableWordWrapping = false;
        footer.richText = true;
        hint = T(root, "hint", "", 20f, Dim, new Vector2(1700, 30), new Vector2(0, -462), TextAlignmentOptions.Left);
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
        fingerprint.text = Tr("已复制完整指纹（", "Copied full fingerprint (") + fingerprintFull.Length + Tr(" 位）", " chars)");
    }

    public static void Destroy()
    {
        if (canvas == null) return;
        UnityEngine.Object.Destroy(canvas.gameObject);
        canvas = null; root = null; listContent = null; detailContent = null; listScroll = null; detailScroll = null;
        previewImage = null; inst = null; tabInstalledImg = null; tabMarketImg = null;
        WorkshopMarketView.Destroy();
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
        summary.text = Workshop.IsZh ? snap.SummaryLine() : $"{snap.Total} mods, {snap.EnabledCount} enabled";
        fingerprintFull = snap.Fingerprint ?? "";
        fingerprint.text = Tr("指纹（联机一致性）  ", "Fingerprint  ") + (fingerprintFull.Length == 0 ? Tr("（无）", "(none)") : fingerprintFull.Substring(0, Math.Min(16, fingerprintFull.Length)) + Tr("…（点击复制完整值）", "... (click to copy)"));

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

            T(rt, "order", entry.Index > 0 ? entry.Index.ToString() : "-", 24f, Dim, new Vector2(34, 36), new Vector2(-292, 0), TextAlignmentOptions.Center);
            // 名称区域加宽到 410，允许两行；版本 / 作者一行小字在下；状态靠右留足边距
            var name = T(rt, "name", entry.Meta.DisplayName(Workshop.Lang()), 28f, Text, new Vector2(410, 76), new Vector2(-62, 12), TextAlignmentOptions.Left, true);
            name.enableWordWrapping = true;
            name.overflowMode = TextOverflowModes.Ellipsis;
            T(rt, "sub", $"v{entry.Meta.Version}   {entry.Meta.Author}".TrimEnd(), 22f, Dim, new Vector2(410, 28), new Vector2(-62, -34), TextAlignmentOptions.Left);
            var st = T(rt, "status", StatusText.Label(entry.Status, Workshop.IsZh) + (entry.PendingChange ? "*" : ""), 22f, StatusColor(entry.Status), new Vector2(150, 34), new Vector2(222, 18), TextAlignmentOptions.Right, true);
            st.enableWordWrapping = false;
            if (entry.PendingChange)
                T(rt, "pending", entry.PendingWillLoad ? Tr("重启后启用", "on after restart") : Tr("重启后停用", "off after restart"), 19f, Warn, new Vector2(150, 28), new Vector2(222, -22), TextAlignmentOptions.Right);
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

        footer.text = sb.ToString();
        banner.text = snap.Pending.Count > 0 ? $"{Tr("启用状态已修改（", "Changes saved (")}{snap.Pending.Count}{Tr(" 项）：重启游戏后生效", "): restart the game to apply")}" : "";
        hint.text = Tr("Esc 关闭", "Esc to close")
                    + (Workshop.DevConsoleOn ? Tr("    开发控制台已开启（F8）", "    dev console on (F8)") : "");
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
        return scroll;
    }

    internal static Color StatusColor(ModStatus s) => s switch
    {
        ModStatus.Enabled => Good,
        ModStatus.Disabled => Dim,
        ModStatus.DependencyDisabled => Warn,
        _ => Bad,
    };

    internal static void SetHint(string text) { if (hint != null) hint.text = text; }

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
