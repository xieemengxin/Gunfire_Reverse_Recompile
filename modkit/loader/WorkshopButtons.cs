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

            var area = menu ? natural : new Vector2(size.x / scale, size.y / scale);
            var tmp = UiKit.NewTmp(host, "gfmod_label", label, fontSize / scale, Cream, area, labelPos);
            tmp.alignment = menu ? TextAlignmentOptions.Left : TextAlignmentOptions.Center;
            var black = Resources.FindObjectsOfTypeAll<TMP_FontAsset>().FirstOrDefault(f => f != null && f.name == "NotoSerifSC-Black SDF");
            if (black != null) tmp.font = black;      // 粗体、不加描边（描边会吃字形）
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

    public static void Ensure()
    {
        var source = WorkshopButtons.FindSource();
        if (source == null) { BuiltAt = 0; Workshop.EntryFailure("no-live-Setting_button"); return; }
        var parent = source.transform.parent;
        if (parent.Find(CloneName) != null) { if (BuiltAt <= 0) BuiltAt = Time.unscaledTime; return; }
        try
        {
            WorkshopView.Borrow(source.transform);
            var go = WorkshopButtons.Clone(source, parent, CloneName, Workshop.IsZh ? "创意工坊" : "Workshop", new Vector2(224, 51), Vector2.zero, 34f, () => Workshop.Toggle(), true);
            go.transform.SetSiblingIndex(source.transform.GetSiblingIndex() + 1);
            var comps = go.GetComponents<Component>();
            var names = string.Join(",", Enumerable.Range(0, comps.Length).Select(i => comps[i].GetIl2CppType().Name));
            BuiltAt = Time.unscaledTime;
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
