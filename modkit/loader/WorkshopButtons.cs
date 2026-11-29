// 创意工坊用到的"原版按钮克隆"：主界面入口按钮与面板里的按钮都克隆大厅左侧菜单的 Setting_button
// （预制体 res/uisteam/panel_prefabs/pc_panel_dialog_home，节点 right/Setting_button：M1Button + Animator + CanvasGroup；
// 子节点 Img_Inside = 烘着"设置"字样的精灵，index/Image = 黑色水墨笔触底（暂停菜单里每个菜单项底下的那条），img_new / img_tip / desc = 红点 / 箭头 / 悬停气泡）。
using System;
using System.Linq;
using TMPro;
using UnityEngine;
using UnityEngine.UI;

namespace GFMod.Loader;

static class WorkshopButtons
{
    public static readonly Color Cream = new(0.97f, 0.93f, 0.80f, 1f);

    /// <summary>
    ///     克隆一个菜单按钮。menu = true：放进原版菜单（布局组管位置，Animator 保留，悬停效果由原版动画做）；
    ///     menu = false：放进我们的面板（绝对定位，关 Animator，水墨笔触底常显）。文字用游戏字体 + 米白粗体（与原版菜单项观感一致）。
    /// </summary>
    public static GameObject Clone(M1Button source, Transform parent, string name, string label, Vector2 size, Vector2 pos, float fontSize, Action onClick, bool menu)
    {
        var go = UnityEngine.Object.Instantiate(source.gameObject, parent);
        try
        {
            go.name = name;
            var rt = go.GetComponent<RectTransform>();
            var button = go.GetComponent<M1Button>() ?? throw new InvalidOperationException("clone has no M1Button");
            button.onClick = new Button.ButtonClickedEvent();            // 清掉克隆来的持久回调（指向原按钮的目标）
            button.onClick.AddListener((UnityEngine.Events.UnityAction)(() =>
            {
                try { onClick(); }
                catch (Exception e) { Plugin.L.LogError($"GFDIAG workshop click-failed name={name} {e}"); }
            }));
            button.onEnter = null; button.onExit = null; button.onDown = null; button.onUp = null;

            var inside = go.transform.Find("Img_Inside");
            var natural = new Vector2(224, 51);
            if (inside != null)
            {
                var img = inside.GetComponent<Image>();
                var irt = inside.GetComponent<RectTransform>();
                if (irt != null && irt.sizeDelta.x > 1 && irt.sizeDelta.y > 1) natural = irt.sizeDelta;
                if (img != null) img.color = new Color(1, 1, 1, 0);        // 保留射线接收，字样隐藏
            }

            foreach (var hide in new[] { "img_new", "img_tip", "desc" })
            {
                var t = go.transform.Find(hide);
                if (t != null) t.gameObject.SetActive(false);
            }

            Transform host = go.transform;
            var labelPos = Vector2.zero;
            float scale = 1f;
            if (!menu)
            {
                rt.anchorMin = rt.anchorMax = rt.pivot = new Vector2(0.5f, 0.5f);
                rt.anchoredPosition = pos;
                scale = Math.Max(0.2f, size.x / natural.x);
                rt.localScale = new Vector3(scale, scale, 1f);
                var animator = go.GetComponent<Animator>();
                if (animator != null) animator.enabled = false;
                var index = go.transform.Find("index");
                if (index != null)
                {
                    index.gameObject.SetActive(true);
                    var brush = index.Find("Image");
                    var bimg = brush != null ? brush.GetComponent<Image>() : null;
                    if (bimg != null) { bimg.raycastTarget = true; bimg.color = new Color(1, 1, 1, 0.95f); }
                    if (brush != null) labelPos = brush.GetComponent<RectTransform>().anchoredPosition;
                }
            }
            else if (inside != null) host = inside;

            if (menu)
            {
                // 菜单项：文字做成根节点下的独立子节点（不放进 Img_Inside：它在布局组里，尺寸 / 动画都由原版管），忽略布局，居中；
                // 字体取配置 Workshop.EntryFont（缺省 Art_font SDF，原版标题 / 按钮用的），金色，下面垫一层偏移的黑字当阴影（TMP 描边会吃字形，不用）。
                var font = Workshop.FindFont(Workshop.EntryFontName) ?? Workshop.FindFont("NotoSerifSC-Black SDF") ?? UiKit.FindTmpFont();
                var gold = new Color(0.92f, 0.83f, 0.58f, 1f);
                foreach (var (suffix, color, off) in new[] { ("_shadow", new Color(0f, 0f, 0f, 0.85f), new Vector2(2.5f, -2.5f)), ("", gold, Vector2.zero) })
                {
                    var t = UiKit.NewTmp(go.transform, "gfmod_label" + suffix, label, fontSize, color, natural, off);
                    if (font != null) t.font = font;
                    t.alignment = TextAlignmentOptions.Center;
                    t.raycastTarget = suffix.Length == 0;      // 文字所在矩形（比 Img_Inside 的小图宽）也接收点击，事件冒泡到根上的 M1Button
                    var le = t.gameObject.AddComponent<LayoutElement>();
                    le.ignoreLayout = true;
                }
            }
            else
            {
                var area = new Vector2(size.x / scale, size.y / scale);
                var tmp = UiKit.NewTmp(host, "gfmod_label", label, fontSize / scale, Cream, area, labelPos);
                tmp.alignment = TextAlignmentOptions.Center;
                var black = Workshop.FindFont("NotoSerifSC-Black SDF");
                if (black != null) tmp.font = black;
            }

            go.SetActive(true);
            return go;
        }
        catch
        {
            UnityEngine.Object.Destroy(go);
            throw;
        }
    }

    public static M1Button FindSource()
    {
        var all = Resources.FindObjectsOfTypeAll<M1Button>();
        for (var i = 0; i < all.Length; i++)
        {
            var b = all[i];
            if (b != null && b.gameObject.name == "Setting_button" && b.gameObject.activeInHierarchy && b.transform.parent != null) return b;
        }

        return null;
    }
}

/// <summary>主界面入口：克隆 Setting_button 紧挨在它后面插入（菜单是布局组管位置的竖排，自动排进去，不遮挡原版元素）。</summary>
static class WorkshopEntryButton
{
    public const string CloneName = "gfmod_workshop_button";
    /// <summary>入口按钮建成（或发现已在）的时间（unscaledTime），没建成为 0。</summary>
    public static float BuiltAt;
    static bool diagDone;
    static M1Button srcCached;
    static GameObject cloneCached;
    static CanvasGroup srcGroup, cloneGroup;
    static float lastSyncLog;

    /// <summary>
    ///     每帧让克隆体的显隐 / alpha / 可交互跟随原件 Setting_button（实机：克隆体根上的 CanvasGroup.alpha = 0，位置占了文字不显示——
    ///     原版菜单项的入场动画把原件带到 1，克隆体建得晚、Animator 停在 alpha 0 的状态）。之后每次回到主界面 / 菜单整体淡入淡出，克隆体都与"设置"一致。
    /// </summary>
    public static void Sync()
    {
        if (cloneCached == null || srcCached == null) return;
        try
        {
            srcGroup ??= srcCached.GetComponent<CanvasGroup>();
            cloneGroup ??= cloneCached.GetComponent<CanvasGroup>();
            var active = srcCached.gameObject.activeSelf;
            if (cloneCached.activeSelf != active) cloneCached.SetActive(active);
            if (srcGroup == null || cloneGroup == null) return;
            if (!Mathf.Approximately(cloneGroup.alpha, srcGroup.alpha))
            {
                if (cloneGroup.alpha == 0f && srcGroup.alpha > 0f && Time.unscaledTime - lastSyncLog > 5f) { lastSyncLog = Time.unscaledTime; Workshop.Diag($"entry-alpha-sync clone=0 -> src={srcGroup.alpha:0.##}"); }
                cloneGroup.alpha = srcGroup.alpha;
            }

            cloneGroup.blocksRaycasts = srcGroup.blocksRaycasts;
        }
        catch (Exception e)
        {
            Workshop.Diag($"entry-sync-failed {e.GetType().Name}: {e.Message}");
            cloneCached = null;
        }
    }

    /// <summary>手柄 / 键盘菜单导航：原版菜单项的 DYSelect 用 upSel / downSel 串成一条链；把克隆体插到"设置"与它原来的下一项之间。</summary>
    static void WireSelect(M1Button source, GameObject clone)
    {
        try
        {
            var src = source.GetComponent<DYControl.DYSelect>();
            var sel = clone.GetComponent<DYControl.DYSelect>();
            if (src == null || sel == null) { Workshop.Diag($"dyselect skip src={(src != null)} clone={(sel != null)}"); return; }
            var down = src.downSel;
            sel.upSel = src;
            sel.downSel = down;
            src.downSel = sel;
            if (down != null) down.upSel = sel;
            Workshop.Diag($"dyselect wired up={source.gameObject.name} down={(down != null ? down.gameObject.name : "null")}");
        }
        catch (Exception e)
        {
            Workshop.Diag($"dyselect-failed {e.GetType().Name}: {e.Message}");
        }
    }

    /// <summary>建成 1 秒后输出入口各子节点的状态（是否激活、尺寸、CanvasGroup.alpha、TMP 文字 / 字号 / 颜色 / 宽度），定位"位置占了文字没显示"。</summary>
    static void DumpDiag(Transform root)
    {
        try
        {
            var groups = root.GetComponentsInParent<CanvasGroup>();
            for (var i = 0; i < groups.Length; i++)
                Workshop.Diag($"entry-diag canvasgroup on={PathOf(groups[i].transform)} alpha={groups[i].alpha:0.##}");
            Walk(root, root);
        }
        catch (Exception e)
        {
            Workshop.Diag($"entry-diag-failed {e.Message}");
        }
    }

    static void Walk(Transform t, Transform root)
    {
        var rt = t.GetComponent<RectTransform>();
        var line = $"entry-diag node={(t == root ? "(root)" : PathOf(t).Substring(PathOf(root).Length))} active={t.gameObject.activeInHierarchy} self={t.gameObject.activeSelf}";
        if (rt != null) line += $" rect={rt.rect.width:0}x{rt.rect.height:0} pos=({rt.anchoredPosition.x:0},{rt.anchoredPosition.y:0}) scale={t.lossyScale.x:0.##}";
        var cg = t.GetComponent<CanvasGroup>();
        if (cg != null) line += $" cgAlpha={cg.alpha:0.##}";
        var img = t.GetComponent<Image>();
        if (img != null) line += $" image(enabled={img.enabled} sprite={(img.sprite != null ? img.sprite.name : "null")} a={img.color.a:0.##})";
        var tmp = t.GetComponent<TextMeshProUGUI>();
        if (tmp != null) line += $" tmp(text='{tmp.text}' size={tmp.fontSize:0} color=({tmp.color.r:0.##},{tmp.color.g:0.##},{tmp.color.b:0.##},{tmp.color.a:0.##}) preferredW={tmp.preferredWidth:0} font={(tmp.font != null ? tmp.font.name : "null")} enabled={tmp.enabled})";
        Workshop.Diag(line);
        for (var i = 0; i < t.childCount; i++) Walk(t.GetChild(i), root);
    }

    public static void Ensure()
    {
        var source = WorkshopButtons.FindSource();
        if (source == null) { BuiltAt = 0; cloneCached = null; srcCached = null; Workshop.EntryFailure("no-live-Setting_button"); return; }
        var parent = source.transform.parent;
        var existing = parent.Find(CloneName);
        if (existing != null)
        {
            if (BuiltAt <= 0) BuiltAt = Time.unscaledTime;
            if (cloneCached != existing.gameObject) { cloneCached = existing.gameObject; srcCached = source; srcGroup = null; cloneGroup = null; }
            if (!diagDone && Time.unscaledTime - BuiltAt >= 1f) { diagDone = true; DumpDiag(existing); }
            return;
        }

        try
        {
            WorkshopView.Borrow(source.transform);
            var go = WorkshopButtons.Clone(source, parent, CloneName, Workshop.IsZh ? "创意工坊" : "Workshop", new Vector2(224, 51), Vector2.zero, 44f, () => Workshop.Toggle(), true);
            go.transform.SetSiblingIndex(source.transform.GetSiblingIndex() + 1);
            WireSelect(source, go);
            var comps = go.GetComponents<Component>();
            var names = string.Join(",", Enumerable.Range(0, comps.Length).Select(i => comps[i].GetIl2CppType().Name));
            BuiltAt = Time.unscaledTime;
            diagDone = false;
            cloneCached = go; srcCached = source; srcGroup = null; cloneGroup = null;
            Sync();
            Workshop.Diag($"entry-built path={PathOf(go.transform)} clonedFrom={PathOf(source.transform)} font={(UiKit.FindTmpFont() != null ? UiKit.FindTmpFont().name : "null")} comps=[{names}]");
        }
        catch (Exception e)
        {
            Workshop.EntryFailure("exception " + e.GetType().Name);
            Plugin.L.LogError($"GFDIAG workshop entry-failed {e}");
        }
    }

    public static string PathOf(Transform t)
    {
        var s = t.name;
        for (var p = t.parent; p != null; p = p.parent) s = p.name + "/" + s;
        return s;
    }
}
