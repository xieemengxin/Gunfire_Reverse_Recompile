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
    static readonly Color Ink = new(0.035f, 0.045f, 0.075f, 0.90f);     // 半透明深蓝黑底（原版面板的深色调），拿到九宫格精灵清单前用它
    static readonly Color Panel2 = new(0.07f, 0.08f, 0.12f, 0.80f);
    static readonly Color Gold = new(0.93f, 0.79f, 0.46f, 1f);
    static readonly Color Text = new(0.96f, 0.93f, 0.82f, 1f);
    static readonly Color Dim = new(0.62f, 0.64f, 0.68f, 1f);
    static readonly Color Good = new(0.45f, 0.85f, 0.55f, 1f);
    static readonly Color Bad = new(0.95f, 0.45f, 0.40f, 1f);
    static readonly Color Warn = new(0.95f, 0.78f, 0.35f, 1f);

    const float RowH = 68f;

    static Sprite borrowedBg, borrowedHighlight;
    static string borrowLog = "";

    static Canvas canvas;
    static RectTransform root, listContent, detailContent;
    static TextMeshProUGUI summary, fingerprint, footer, hint;
    static ScrollRect listScroll, detailScroll;
    static Image previewImage;
    static RectTransform previewHolder;
    static readonly Dictionary<string, Sprite> Previews = new(StringComparer.Ordinal);
    static string builtFor;

    /// <summary>入口按钮克隆时顺手记下原版菜单按钮上的精灵，供面板借用（找不到就保持 null）。</summary>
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

    public static void Build()
    {
        if (canvas != null) { canvas.gameObject.SetActive(true); return; }
        canvas = UiKit.NewOverlayCanvas("gfmod_workshop", 250);
        canvas.gameObject.AddComponent<GraphicRaycaster>();
        var font = UiKit.FindTmpFont();
        Workshop.Diag($"build font={(font != null ? font.name : "null")} {borrowLog}");

        // 遮罩：挡住下面的原版界面点击
        var dim = UiKit.NewImage(canvas.transform, "dim", null, new Color(0, 0, 0, 0.62f), new Vector2(4000, 2400), Vector2.zero);
        dim.raycastTarget = true;

        root = UiKit.NewRect(canvas.transform, "panel", new Vector2(1640, 900), Vector2.zero);
        var bg = UiKit.NewImage(root, "bg", null, Ink, new Vector2(1640, 900), Vector2.zero);
        bg.raycastTarget = true;
        var edge = new Color(Gold.r, Gold.g, Gold.b, 0.75f);
        Line(root, "edge_t", new Vector2(1640, 2), new Vector2(0, 449), edge);
        Line(root, "edge_b", new Vector2(1640, 2), new Vector2(0, -449), edge);
        Line(root, "edge_l", new Vector2(2, 900), new Vector2(-819, 0), edge);
        Line(root, "edge_r", new Vector2(2, 900), new Vector2(819, 0), edge);

        // 标题：金色书法字（游戏字体 + 黑描边），两侧细金线收在小菱形上，仿原版面板标题（如"游戏暂停"）
        var title = UiKit.NewTmp(root, "title", Tr("创意工坊", "Workshop"), 54f, Gold, new Vector2(360, 70), new Vector2(0, 402));
        title.outlineWidth = 0.2f;
        title.outlineColor = new Color32(20, 12, 4, 255);
        Line(root, "title_l", new Vector2(520, 2), new Vector2(-480, 402), edge);
        Line(root, "title_r", new Vector2(520, 2), new Vector2(480, 402), edge);
        Diamond(root, "dia_l", new Vector2(-212, 402));
        Diamond(root, "dia_r", new Vector2(212, 402));
        MakeButton(root, "close", "×", new Vector2(70, 50), new Vector2(775, 405), () => Workshop.Close("button"), Panel2, 40f);

        // 汇总行
        summary = UiKit.NewTmp(root, "summary", "", 26f, Text, new Vector2(360, 40), new Vector2(-620, 350));
        summary.alignment = TextAlignmentOptions.Left;
        fingerprint = UiKit.NewTmp(root, "fingerprint", "", 20f, Dim, new Vector2(640, 40), new Vector2(-70, 350));
        fingerprint.alignment = TextAlignmentOptions.Left;
        MakeButton(root, "open_folder", Tr("打开 mods 文件夹", "Open mods folder"), new Vector2(250, 50), new Vector2(420, 350), OpenModsFolder, Panel2, 24f);
        MakeButton(root, "all_on", Tr("全部启用", "Enable all"), new Vector2(150, 50), new Vector2(595, 350), () => { Workshop.SetAll(true); Redraw(); }, Panel2, 24f);
        MakeButton(root, "all_off", Tr("全部禁用", "Disable all"), new Vector2(150, 50), new Vector2(750, 350), () => { Workshop.SetAll(false); Redraw(); }, Panel2, 24f);

        // 左：列表；右：详情
        var listBg = UiKit.NewImage(root, "list_bg", null, Panel2, new Vector2(560, 650), new Vector2(-530, -5));
        listBg.raycastTarget = false;
        listScroll = MakeScroll(root, "list", new Vector2(560, 650), new Vector2(-530, -5), out listContent);
        var detailBg = UiKit.NewImage(root, "detail_bg", null, Panel2, new Vector2(1040, 650), new Vector2(285, -5));
        detailBg.raycastTarget = false;
        detailScroll = MakeScroll(root, "detail", new Vector2(1040, 650), new Vector2(285, -5), out detailContent);

        // 状态条
        footer = UiKit.NewTmp(root, "footer", "", 22f, Text, new Vector2(1560, 36), new Vector2(0, -378));
        footer.alignment = TextAlignmentOptions.Left;
        footer.enableWordWrapping = false;
        hint = UiKit.NewTmp(root, "hint", "", 18f, Dim, new Vector2(1560, 26), new Vector2(0, -415));
        hint.alignment = TextAlignmentOptions.Left;
        builtFor = null;
    }

    public static void Destroy()
    {
        if (canvas == null) return;
        UnityEngine.Object.Destroy(canvas.gameObject);
        canvas = null; root = null; listContent = null; detailContent = null; listScroll = null; detailScroll = null;
        previewImage = null; previewHolder = null;
    }

    public static void Tick()
    {
        // 面板打开期间配置可能被别处改（例如开发控制台）；这里只在快照的"逻辑层回报"出现时刷新一次状态条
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
        summary.text = snap.SummaryLine();
        if (!Workshop.IsZh) summary.text = $"{snap.Total} mods, {snap.EnabledCount} enabled";
        fingerprint.text = Tr("指纹（联机一致性）：", "Fingerprint: ") + (string.IsNullOrEmpty(snap.Fingerprint) ? Tr("（无）", "(none)") : snap.Fingerprint.Substring(0, Math.Min(32, snap.Fingerprint.Length)) + "…");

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
            var row = UiKit.NewImage(listContent, "row_" + entry.Id, selected && borrowedHighlight != null ? borrowedHighlight : null, selected ? new Color(0.24f, 0.22f, 0.15f, 1f) : new Color(0.14f, 0.15f, 0.18f, 1f), new Vector2(548, RowH - 4), Vector2.zero);
            row.raycastTarget = true;
            var rt = row.rectTransform;
            rt.anchorMin = rt.anchorMax = new Vector2(0.5f, 1f);
            rt.anchoredPosition = new Vector2(0, -(y + RowH / 2f));
            y += RowH;
            var click = row.gameObject.AddComponent<Button>();
            click.onClick.AddListener((UnityEngine.Events.UnityAction)(() => { Workshop.SelectedId = entry.Id; Redraw(); }));

            if (selected) Line(rt, "bar", new Vector2(4, RowH - 12), new Vector2(-272, 0), Gold);
            var order = UiKit.NewTmp(rt, "order", entry.Index > 0 ? entry.Index.ToString() : "-", 22f, Dim, new Vector2(40, 30), new Vector2(-250, 0));
            var name = UiKit.NewTmp(rt, "name", entry.Meta.DisplayName(Workshop.Lang()), 26f, Text, new Vector2(300, 32), new Vector2(-70, 14));
            name.alignment = TextAlignmentOptions.Left;
            name.overflowMode = TextOverflowModes.Ellipsis;
            var sub = UiKit.NewTmp(rt, "sub", $"v{entry.Meta.Version}  {entry.Meta.Author}".TrimEnd(), 18f, Dim, new Vector2(300, 24), new Vector2(-70, -16));
            sub.alignment = TextAlignmentOptions.Left;
            var status = UiKit.NewTmp(rt, "status", StatusText.Label(entry.Status, Workshop.IsZh) + (entry.PendingChange ? (Workshop.IsZh ? "*" : "*") : ""), 20f, StatusColor(entry.Status), new Vector2(180, 30), new Vector2(165, 14));
            status.alignment = TextAlignmentOptions.Right;
            if (entry.PendingChange)
            {
                var p = UiKit.NewTmp(rt, "pending", entry.PendingWillLoad ? Tr("重启后启用", "on after restart") : Tr("重启后停用", "off after restart"), 16f, Warn, new Vector2(180, 22), new Vector2(165, -14));
                p.alignment = TextAlignmentOptions.Right;
            }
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
            var empty = UiKit.NewTmp(detailContent, "empty", Tr("没有安装任何 mod。把 mod 文件夹放进 BepInEx/mods 后重启游戏。", "No mods installed. Put mod folders into BepInEx/mods and restart."), 24f, Dim, new Vector2(900, 60), new Vector2(0, -80));
            detailContent.sizeDelta = new Vector2(0, 160);
            return;
        }

        var lang = Workshop.Lang();
        var sb = new StringBuilder();
        var y = 0f;
        var top = 0f;

        // 预览图（mod 目录里的 preview.png / mod.json 的 preview；没有就不显示）
        var sprite = e.Info != null ? LoadPreview(e) : null;
        if (sprite != null)
        {
            var h = 220f;
            var w = Math.Min(380f, h * sprite.rect.width / Math.Max(1f, sprite.rect.height));
            previewImage = UiKit.NewImage(detailContent, "preview", sprite, Color.white, new Vector2(w, h), Vector2.zero);
            var prt = previewImage.rectTransform;
            prt.anchorMin = prt.anchorMax = new Vector2(1f, 1f);
            prt.pivot = new Vector2(1f, 1f);
            prt.anchoredPosition = new Vector2(-20, -20);
            top = 0f;
        }

        string Hex(Color c) => "#" + ColorUtility.ToHtmlStringRGB(c);
        sb.Append($"<size=34><color={Hex(Gold)}>{Esc(e.Meta.DisplayName(lang))}</color></size>\n");
        sb.Append($"<color={Hex(Dim)}>id  </color>{Esc(e.Id)}    <color={Hex(Dim)}>{Tr("版本", "version")}  </color>{Esc(e.Meta.Version)}\n");
        if (!string.IsNullOrEmpty(e.Meta.Author)) sb.Append($"<color={Hex(Dim)}>{Tr("作者", "author")}  </color>{Esc(e.Meta.Author)}\n");
        if (!string.IsNullOrEmpty(e.Meta.Homepage)) sb.Append($"<color={Hex(Dim)}>{Tr("主页", "homepage")}  </color>{Esc(e.Meta.Homepage)}\n");
        sb.Append($"<color={Hex(Dim)}>{Tr("状态", "status")}  </color><color={Hex(StatusColor(e.Status))}>{StatusText.Label(e.Status, Workshop.IsZh)}</color>");
        if (e.PendingChange) sb.Append($"   <color={Hex(Warn)}>{(e.PendingWillLoad ? Tr("重启后将加载", "will load after restart") : Tr("重启后将不再加载", "will not load after restart"))}</color>");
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
            sb.Append($"<color={Hex(Text)}>{Esc(e.Message)}</color>\n");
        }

        // 文字块（给右上角预览图让出位置：有预览图时文字宽度缩一点并不贴上沿）
        var width = previewImage != null ? 580f : 980f;
        var tmp = UiKit.NewTmp(detailContent, "text", sb.ToString(), 24f, Text, new Vector2(width, 100), Vector2.zero);
        tmp.alignment = TextAlignmentOptions.TopLeft;
        tmp.enableWordWrapping = true;
        tmp.richText = true;
        var trt = tmp.rectTransform;
        trt.anchorMin = trt.anchorMax = new Vector2(0f, 1f);
        trt.pivot = new Vector2(0f, 1f);
        trt.anchoredPosition = new Vector2(20, -20 - top);
        var textH = Math.Max(tmp.GetPreferredValues(tmp.text, width, 0f).y, 40f);
        trt.sizeDelta = new Vector2(width, textH);
        y = 20 + textH + 20;
        if (previewImage != null) y = Math.Max(y, 20 + 220 + 20);

        // 启用 / 禁用开关（按钮放在文字块下面）
        if (e.Info != null)
        {
            var label = e.UserEnabled ? Tr("禁用此 mod（重启后生效）", "Disable (after restart)") : Tr("启用此 mod（重启后生效）", "Enable (after restart)");
            var id = e.Id;
            var enable = !e.UserEnabled;
            var btn = MakeButton(detailContent, "toggle", label, new Vector2(400, 54), Vector2.zero, () => { Workshop.SetEnabled(id, enable); Redraw(); }, Panel2, 26f);
            var brt = btn.GetComponent<RectTransform>();
            brt.anchorMin = brt.anchorMax = new Vector2(0f, 1f);
            brt.pivot = new Vector2(0.5f, 0.5f);
            brt.anchoredPosition = new Vector2(20 + 200, -(y + 27));
            y += 54 + 20;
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
            if (first.Length > 120) first = first.Substring(0, 120) + "…";
            sb.Append($"<color=#{ColorUtility.ToHtmlStringRGB(Bad)}>{Tr("本次启动：mod 未生效（任一 mod 出错整套不启用）", "This session: mods NOT active (any error disables all)")}  {Esc(first)}</color>");
        }

        if (snap.Pending.Count > 0)
            sb.Append($"     <color=#{ColorUtility.ToHtmlStringRGB(Warn)}>{snap.Pending.Count} {Tr("项变更将在重启游戏后生效", "change(s) apply after restarting the game")}</color>");
        footer.text = sb.ToString();
        footer.richText = true;
        hint.text = Tr("Esc / 热键 关闭", "Esc / hotkey to close") + $" ({Workshop.Hotkey})"
                    + (Workshop.InWar ? Tr("    局内打开：启用 / 禁用同样只写配置，重启后生效", "    opened in a run: toggles are saved, applied after restart") : "")
                    + (Workshop.DevConsoleOn ? Tr("    开发控制台已开启（F8）", "    dev console on (F8)") : "");
    }

    // ------------------------------------------------------------ 小部件

    /// <summary>面板里的按钮：优先克隆原版菜单按钮 Setting_button（M1Button + 水墨笔触底 + 游戏字体）；克隆不了（比如局内没有大厅菜单）退回自绘，笔触精灵取过就用。</summary>
    static GameObject MakeButton(Transform parent, string name, string label, Vector2 size, Vector2 pos, Action onClick, Color color, float fontSize)
    {
        var src = WorkshopButtons.FindSource();
        if (src != null)
        {
            try
            {
                return WorkshopButtons.Clone(src, parent, "gfmod_btn_" + name, label, size, pos, fontSize, onClick, false);
            }
            catch (Exception e)
            {
                Workshop.Diag($"button-clone-failed name={name} {e.GetType().Name}: {e.Message}");
            }
        }

        var img = UiKit.NewImage(parent, name, borrowedHighlight, borrowedHighlight != null ? Color.white : color, size, pos);
        img.raycastTarget = true;
        var b = img.gameObject.AddComponent<Button>();
        b.onClick.AddListener((UnityEngine.Events.UnityAction)(() =>
        {
            try { onClick(); }
            catch (Exception e) { Plugin.L.LogError($"GFDIAG workshop click-failed name={name} {e}"); }
        }));
        var t = UiKit.NewTmp(img.transform, "label", label, fontSize, Text, size, Vector2.zero);
        t.raycastTarget = false;
        t.outlineWidth = 0.22f;
        t.outlineColor = new Color32(0, 0, 0, 255);
        return img.gameObject;
    }

    static void Line(Transform parent, string name, Vector2 size, Vector2 pos, Color color) =>
        UiKit.NewImage(parent, name, null, color, size, pos).raycastTarget = false;

    static void Diamond(Transform parent, string name, Vector2 pos) =>
        UiKit.NewImage(parent, name, null, Gold, new Vector2(10, 10), pos, 45f).raycastTarget = false;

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
