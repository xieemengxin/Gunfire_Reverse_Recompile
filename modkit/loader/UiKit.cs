// 运行时用 UGUI 搭界面的小辅助（自绘进度条用；以后其它自绘 UI 复用）：建 RectTransform / Image / Text、拷贝版面、
// 找游戏已加载的字体与（只有名字时的）Sprite——知道图集的精灵走 UiSprites.Game。全部在主线程调用；没有的资源返回 null，由调用方决定退路。
using System;
using System.Collections.Generic;
using UnityEngine;
using TMPro;
using UnityEngine.UI;

namespace GFMod.Loader;

public static class UiKit
{
    static Font font;

    /// <summary>在 parent 下建一个带 RectTransform 的空物体，默认锚在中心、枢轴在中心、大小 size、位置 pos。</summary>
    public static RectTransform NewRect(Transform parent, string name, Vector2 size, Vector2 pos)
    {
        var go = new GameObject(name);
        var rt = go.AddComponent<RectTransform>();
        rt.SetParent(parent, false);
        go.layer = parent.gameObject.layer;
        rt.anchorMin = rt.anchorMax = rt.pivot = new Vector2(0.5f, 0.5f);
        rt.sizeDelta = size;
        rt.anchoredPosition = pos;
        return rt;
    }

    /// <summary>建一个 Image。sprite 为空时画纯色矩形（UGUI 对没有 sprite 的 Image 就是这样画的），可用来做连线。</summary>
    public static Image NewImage(Transform parent, string name, Sprite sprite, Color color, Vector2 size, Vector2 pos, float rotationZ = 0f)
    {
        var rt = NewRect(parent, name, size, pos);
        var img = rt.gameObject.AddComponent<Image>();
        img.sprite = sprite;
        img.color = color;
        img.raycastTarget = false;
        img.type = Image.Type.Simple;
        if (rotationZ != 0f) rt.localRotation = Quaternion.Euler(0, 0, rotationZ);
        return img;
    }

    /// <summary>建一个 Text（UGUI 旧版 Text，字体取游戏里已加载的，没有就用内置 Arial）。</summary>
    public static Text NewText(Transform parent, string name, string content, int fontSize, Color color, Vector2 size, Vector2 pos, TextAnchor anchor = TextAnchor.MiddleCenter)
    {
        var rt = NewRect(parent, name, size, pos);
        var text = rt.gameObject.AddComponent<Text>();
        text.font = FindFont();
        text.text = content;
        text.fontSize = fontSize;
        text.color = color;
        text.alignment = anchor;
        text.raycastTarget = false;
        text.horizontalOverflow = HorizontalWrapMode.Overflow;
        text.verticalOverflow = VerticalWrapMode.Overflow;
        return text;
    }

    /// <summary>把 from 的锚点 / 枢轴 / 位置 / 大小原样拷给 to（让自绘的东西落在原界面元素的位置上）。</summary>
    public static void CopyRect(RectTransform from, RectTransform to)
    {
        to.anchorMin = from.anchorMin;
        to.anchorMax = from.anchorMax;
        to.pivot = from.pivot;
        to.anchoredPosition = from.anchoredPosition;
        to.sizeDelta = from.sizeDelta;
    }

    /// <summary>按名字在已加载的 Sprite 里找——只给"只有名字、不在游戏精灵清单的图集里"的场合用（创意工坊面板精灵的配置名 Workshop.PanelSprite）。
    /// 知道图集的一律用 UiSprites.Game(图集路径, 名字)：同名精灵可能在多个图集里（清单里约 190 个名字重名），按名字取不保证是哪一张，
    /// 所以这里不缓存（以前按名字缓存，第一次取错之后一直错），同名的不止一张时记 GFDIAG ui sprite-ambiguous。找不到返回 null。</summary>
    public static Sprite FindSprite(string name)
    {
        Sprite first = null;
        var count = 0;
        foreach (var s in Resources.FindObjectsOfTypeAll<Sprite>())
        {
            if (s == null || s.name != name) continue;
            count++;
            first ??= s;
        }

        if (count > 1) UiDiag.Log("sprite-ambiguous-" + name, $"sprite-ambiguous name={name} loaded={count} (by-name lookup takes the first; use an atlas-qualified sprite instead)", 3);
        return first;
    }

    /// <summary>游戏里已加载的字体（Text 用的 Font，不是 TMP 字体）；没有就用内置 Arial。</summary>
    public static Font FindFont()
    {
        if (font != null) return font;
        foreach (var f in Resources.FindObjectsOfTypeAll<Font>())
            if (f != null) { font = f; return font; }

        font = Resources.GetBuiltinResource<Font>("Arial.ttf");
        return font;
    }

    /// <summary>删掉 parent 的所有子物体。</summary>
    public static void Clear(Transform parent)
    {
        for (var i = parent.childCount - 1; i >= 0; i--) UnityEngine.Object.Destroy(parent.GetChild(i).gameObject);
    }

    static TMP_FontAsset tmpFont;

    /// <summary>游戏里已加载的 TMP 字体资源（优先游戏正文用的 NotoSerifSC-Medium SDF，含中文）；没有返回 null。</summary>
    public static TMP_FontAsset FindTmpFont()
    {
        if (tmpFont != null) return tmpFont;
        TMP_FontAsset first = null;
        foreach (var f in Resources.FindObjectsOfTypeAll<TMP_FontAsset>())
        {
            if (f == null) continue;
            first ??= f;
            if (f.name.StartsWith("NotoSerifSC-Medium SDF")) { tmpFont = f; return f; }
        }

        tmpFont = first;
        return tmpFont;
    }

    /// <summary>建一个 TextMeshProUGUI（游戏自己的字体，能显示中文）。</summary>
    public static TextMeshProUGUI NewTmp(Transform parent, string name, string content, float fontSize, Color color, Vector2 size, Vector2 pos)
    {
        var rt = NewRect(parent, name, size, pos);
        var tmp = rt.gameObject.AddComponent<TextMeshProUGUI>();
        var f = FindTmpFont();
        if (f != null) tmp.font = f;
        tmp.text = content;
        tmp.fontSize = fontSize;
        tmp.color = color;
        tmp.alignment = TextAlignmentOptions.Center;
        tmp.enableWordWrapping = false;
        tmp.raycastTarget = false;
        return tmp;
    }

    /// <summary>建一个全屏覆盖层 Canvas（最上层，随屏幕缩放到 1920x1080 参考分辨率），常驻不随场景销毁。</summary>
    public static Canvas NewOverlayCanvas(string name, int sortingOrder)
    {
        var go = new GameObject(name);
        UnityEngine.Object.DontDestroyOnLoad(go);
        var canvas = go.AddComponent<Canvas>();
        canvas.renderMode = RenderMode.ScreenSpaceOverlay;
        canvas.sortingOrder = sortingOrder;
        var scaler = go.AddComponent<CanvasScaler>();
        scaler.uiScaleMode = CanvasScaler.ScaleMode.ScaleWithScreenSize;
        scaler.referenceResolution = new Vector2(1920, 1080);
        scaler.screenMatchMode = CanvasScaler.ScreenMatchMode.MatchWidthOrHeight;
        scaler.matchWidthOrHeight = 0.5f;
        return canvas;
    }
}
