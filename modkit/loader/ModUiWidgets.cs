// mod 自定义界面与平台自己的界面（创意工坊）共用的控件底层：取精灵（游戏图集精灵 / mod 图片）、原版风格的按钮与勾选框、文字。
// 游戏精灵只按"图集路径 + 名字"经 DYResourceManager.LoadSubSpriteInAtlas 取（IDA 0x181388580：取不到会 LoseResource 触发"资源缺失"提示），
// 所以这里只取两类名字：平台缺省皮肤（Defaults，均在游戏精灵清单里核对过）与 mod 在 client.json ui.sprites 里登记过的（SDK 构建期核对）。
// 不按名字在已加载的精灵里找、也不按名字缓存：清单里约 190 个名字在多个图集里重名，按名字会取到别的图集的图（UiSpriteKey）。
using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json.Nodes;
using Il2CppInterop.Runtime.InteropTypes.Arrays;
using TMPro;
using UnityEngine;
using UnityEngine.UI;

namespace GFMod.Loader;

static class UiDiag
{
    static readonly DiagLimiter limiter = new();

    public static void Log(string key, string text, int max = 20)
    {
        if (limiter.Allow(key, max)) Plugin.L.LogMessage($"GFDIAG ui {text}");
    }

    public static void Error(string where, Exception e) => Plugin.L.LogError($"GFDIAG ui {where} {e}");
}

static class UiSprites
{
    const string Common = "Res/Atlas/Common/Common";
    const string Setting = "Res/Atlas/PanelSetting/PanelSetting";

    /// <summary>平台缺省皮肤：名字 -> 图集（与 SDK ui.DEFAULT_SPRITES 同一组，名字都在 game_sprites.json 里）。</summary>
    public static readonly Dictionary<string, string> Defaults = new(StringComparer.Ordinal)
    {
        ["UIbase"] = Common, ["btn_common2"] = Common, ["btn_common2_selected"] = Common, ["btn_common_close"] = Common, ["toggle_common"] = Common,
        ["icon_checkmark"] = Common, ["bg_inframe_1"] = Common, ["bg_weaponitem_frame"] = Common, ["frame_selected"] = Common,
        ["img_itemframe_2px"] = Common, ["btn_dropdown"] = Common, ["btn_dropdown_arrow"] = Common, ["tab_selected"] = Common, ["bg_bar_common"] = Common,
        ["slider_bg_setting"] = Setting, ["slider_bar_setting"] = Setting, ["slider_btn_setting"] = Setting,
    };

    static readonly Dictionary<string, Sprite> cache = new(StringComparer.Ordinal);     // 键 "图集路径/名字"（UiSpriteKey）

    /// <summary>游戏图集精灵：只按"图集路径/名字"经游戏的图集入口精确取（与游戏自己的界面取图同一入口），结果按同一个串缓存。
    /// 不按名字在已加载的精灵里找：同名精灵在多个图集里（如 1001 在 pet / monster / weaponicon），按名字取会拿到别的图集的、而且之后一直错。</summary>
    public static Sprite Game(string atlas, string name)
    {
        var key = UiSpriteKey.Of(atlas, name);
        if (key == null)
        {
            UiDiag.Log("sprite-no-atlas-" + name, $"sprite-no-atlas name={name} (game sprites are taken by atlas path + name only)", 3);
            return null;
        }

        if (cache.TryGetValue(key, out var s) && s != null) return s;
        try
        {
            s = GameCoder.Engine.DYResourceManager.LoadSubSpriteInAtlas(key);
        }
        catch (Exception e)
        {
            UiDiag.Log("sprite-error-" + key, $"sprite-error {key} {e.GetType().Name}: {e.Message}", 3);
            s = null;
        }

        if (s != null) cache[key] = s;
        else UiDiag.Log("sprite-null-" + key, $"sprite-null {key}", 3);
        return s;
    }

    public static Sprite Default(string name) => Defaults.TryGetValue(name, out var atlas) ? Game(atlas, name) : null;

    /// <summary>"game:…" / "mod:…" 引用：只取这个 mod 在 client.json 里登记过的；border（左 下 右 上）给 mod 图片做九宫格。</summary>
    public static Sprite Ref(UiScreenDef def, string reference, JsonNode border = null)
    {
        if (string.IsNullOrEmpty(reference)) return null;
        if (reference.StartsWith("game:", StringComparison.Ordinal))
        {
            if (def != null && def.Sprites.TryGetValue(reference, out var e))
                return Game(UiJson.Str(e["atlas"]), UiJson.Str(e["name"]));
            var bare = reference.Substring(5);
            if (Defaults.ContainsKey(bare)) return Default(bare);
            UiDiag.Log("sprite-unknown-" + reference, $"sprite-unknown ref={reference} screen={def?.Full} (not in client.json ui.sprites; write it as a literal in the mod code so the SDK checks it)", 3);
            return null;
        }

        if (reference.StartsWith("mod:", StringComparison.Ordinal))
        {
            if (def == null || !def.Images.TryGetValue(reference, out var im))
            {
                UiDiag.Log("image-unknown-" + reference, $"image-unknown ref={reference} screen={def?.Full}", 3);
                return null;
            }

            var file = Path.Combine(def.ModDir, UiJson.Str(im["path"]) ?? "");
            var b = border is JsonArray a && a.Count == 4 ? new Vector4((float)UiJson.Num(a[0], 0), (float)UiJson.Num(a[1], 0), (float)UiJson.Num(a[2], 0), (float)UiJson.Num(a[3], 0)) : Vector4.zero;
            var key = file + "|" + b;
            if (cache.TryGetValue(key, out var s) && s != null) return s;
            try
            {
                var tex = new Texture2D(2, 2, TextureFormat.RGBA32, false, false);
                if (!ImageConversion.LoadImage(tex, (Il2CppStructArray<byte>)File.ReadAllBytes(file)))
                {
                    UiDiag.Log("image-bad-" + file, $"image-bad {file}", 3);
                    return null;
                }

                tex.hideFlags = HideFlags.DontUnloadUnusedAsset;
                tex.wrapMode = TextureWrapMode.Clamp;
                s = Sprite.Create(tex, new Rect(0, 0, tex.width, tex.height), new Vector2(0.5f, 0.5f), 100f, 0, SpriteMeshType.FullRect, b);
                s.name = "gfmodui_" + Path.GetFileNameWithoutExtension(file);
                s.hideFlags = HideFlags.DontUnloadUnusedAsset;
                cache[key] = s;
                return s;
            }
            catch (Exception e)
            {
                UiDiag.Log("image-error-" + file, $"image-error {file} {e.Message}", 3);
                return null;
            }
        }

        return null;
    }
}

static class UiWidgets
{
    public static readonly Color Cream = new(0.98f, 0.95f, 0.86f, 1f);
    public static readonly Color Gold = new(0.95f, 0.80f, 0.46f, 1f);
    public static readonly Color Dim = new(0.80f, 0.82f, 0.86f, 1f);

    static TMP_FontAsset bold;

    public static TMP_FontAsset Bold() => bold != null ? bold : bold = Workshop.FindFont("NotoSerifSC-Black SDF") ?? UiKit.FindTmpFont();

    public static Color ToColor(string s, Color dflt) => UiColor.Parse(s) is { } c ? new Color(c.R, c.G, c.B, c.A) : dflt;

    /// <summary>左上角定位（y 向下）的矩形：与 UiLayout 的坐标一致。</summary>
    public static RectTransform Rect(Transform parent, string name, float x, float y, float w, float h)
    {
        var go = new GameObject(name);
        var rt = go.AddComponent<RectTransform>();
        rt.SetParent(parent, false);
        go.layer = parent.gameObject.layer;
        rt.anchorMin = rt.anchorMax = rt.pivot = new Vector2(0f, 1f);
        rt.anchoredPosition = new Vector2(x, -y);
        rt.sizeDelta = new Vector2(w, h);
        return rt;
    }

    public static RectTransform Fill(Transform parent, string name, float inset = 0f)
    {
        var rt = Rect(parent, name, 0, 0, 0, 0);
        rt.anchorMin = Vector2.zero;
        rt.anchorMax = Vector2.one;
        rt.pivot = new Vector2(0.5f, 0.5f);
        rt.offsetMin = new Vector2(inset, inset);
        rt.offsetMax = new Vector2(-inset, -inset);
        return rt;
    }

    public static Image Img(Transform parent, string name, Sprite sprite, Color color, bool raycast = false)
    {
        var img = Fill(parent, name).gameObject.AddComponent<Image>();
        Apply(img, sprite, color);
        img.raycastTarget = raycast;
        return img;
    }

    public static void Apply(Image img, Sprite sprite, Color color)
    {
        img.sprite = sprite;
        img.color = color;
        img.type = sprite != null && sprite.border.sqrMagnitude > 0 ? Image.Type.Sliced : Image.Type.Simple;
    }

    public static TextMeshProUGUI Tmp(Transform parent, string name, string text, float size, Color color, TextAlignmentOptions align, bool isBold = false, bool wrap = false)
    {
        var frt = Fill(parent, name);
        var t = frt.gameObject.AddComponent<TextMeshProUGUI>();
        // 加 TMP 组件时它会把 RectTransform 的 sizeDelta 设成缺省文本框尺寸（拉伸锚点下 = 比父矩形左右各宽出一截），
        // 文字左缘跑到父矩形左边之外（实机：工坊详情"启用此 mod"的文字从勾选框左边开始、被勾选框压住）：加完组件再把边距归零
        frt.offsetMin = Vector2.zero;
        frt.offsetMax = Vector2.zero;
        var f = isBold ? Bold() : UiKit.FindTmpFont();
        if (f != null) t.font = f;
        t.text = text ?? "";
        t.fontSize = size;
        t.color = color;
        t.alignment = align;
        t.enableWordWrapping = wrap;
        t.overflowMode = TextOverflowModes.Ellipsis;
        t.raycastTarget = false;
        return t;
    }

    public static Button Clickable(GameObject go, Graphic target, Action onClick, string what)
    {
        var b = go.GetComponent<Button>() ?? go.AddComponent<Button>();
        b.targetGraphic = target;
        b.onClick.AddListener((UnityEngine.Events.UnityAction)(() =>
        {
            try { onClick(); }
            catch (Exception e) { UiDiag.Error("click-failed " + what, e); }
        }));
        return b;
    }

    /// <summary>原版风格按钮：btn_common2 九宫格底，悬停 / 按下换 btn_common2_selected，米白粗体字。</summary>
    public static Button GameButton(Transform parent, string name, float x, float y, float w, float h, string label, float fontSize, Action onClick)
    {
        var rt = Rect(parent, name, x, y, w, h);
        var bg = Img(rt, "bg", UiSprites.Default("btn_common2"), Color.white, true);
        if (bg.sprite == null) bg.color = new Color(0.30f, 0.24f, 0.10f, 1f);
        var b = Clickable(rt.gameObject, bg, onClick, name);
        var hover = UiSprites.Default("btn_common2_selected");
        if (hover != null && bg.sprite != null)
        {
            b.transition = Selectable.Transition.SpriteSwap;
            var st = b.spriteState;          // 游戏里 SpriteState 的构造函数被裁剪：取现成的值改字段
            st.highlightedSprite = hover;
            st.pressedSprite = hover;
            st.disabledSprite = bg.sprite;
            b.spriteState = st;
        }

        Tmp(rt, "label", label, fontSize, Cream, TextAlignmentOptions.Center, true);
        return b;
    }

    public sealed class Check
    {
        public GameObject Root;
        public Image Mark;
        public TextMeshProUGUI Label;
        public bool Value;
        public bool Enabled = true;
        public Action<bool> Changed;

        public void Set(bool v)
        {
            Value = v;
            if (Mark != null) Mark.enabled = v;
        }
    }

    /// <summary>
    ///     勾选框：原版 toggle_common（金色方框）+ icon_checkmark（勾，略大于框，向右上探出，与原版设置页一致的观感）+ 文字。
    ///     点整行切换；changed(新值) 在切换后调用。mod 界面的 checkbox 与创意工坊的启用勾选都用它。
    /// </summary>
    public static Check Checkbox(Transform parent, string name, float x, float y, float w, float h, string label, bool value, float fontSize, Color textColor, Action<bool> changed)
    {
        var c = new Check { Changed = changed };
        var rt = Rect(parent, name, x, y, w, h);
        c.Root = rt.gameObject;
        var hit = rt.gameObject.AddComponent<Image>();
        hit.color = new Color(1, 1, 1, 0.001f);
        hit.raycastTarget = true;
        var box = Math.Min(32f, h - 6f);
        var boxRt = Rect(rt, "box", 4, (h - box) / 2, box, box);
        var boxImg = boxRt.gameObject.AddComponent<Image>();
        Apply(boxImg, UiSprites.Default("toggle_common"), Color.white);
        boxImg.raycastTarget = false;
        if (boxImg.sprite == null) boxImg.color = new Color(0.85f, 0.72f, 0.45f, 1f);
        var markRt = Rect(rt, "mark", 4 - box * 0.05f, (h - box) / 2 - box * 0.35f, box * 1.35f, box * 1.35f);
        c.Mark = markRt.gameObject.AddComponent<Image>();
        Apply(c.Mark, UiSprites.Default("icon_checkmark"), Color.white);
        c.Mark.preserveAspect = true;
        c.Mark.raycastTarget = false;
        if (c.Mark.sprite == null) c.Mark.color = Gold;
        if (!string.IsNullOrEmpty(label))
        {
            var lrt = Rect(rt, "label_area", box + 16, 0, Math.Max(0, w - box - 20), h);
            c.Label = Tmp(lrt, "label", label, fontSize, textColor, TextAlignmentOptions.MidlineLeft);
            // 实机上 TMP 的左对齐不生效（文字在矩形里居中，WorkshopView.L 的注释同一现象）：文字区宽度收成文字的实际宽度，
            // 左缘固定在勾选框右侧 box + 16 处，居中与左对齐结果相同（实机：工坊详情的"启用此 mod"被勾选框压住）
            var pw = c.Label.preferredWidth + 4f;
            if (pw > 4f && pw < lrt.sizeDelta.x) lrt.sizeDelta = new Vector2(pw, h);
        }

        c.Set(value);
        Clickable(rt.gameObject, hit, () =>
        {
            if (!c.Enabled) return;
            c.Set(!c.Value);
            c.Changed?.Invoke(c.Value);
        }, name);
        return c;
    }
}
