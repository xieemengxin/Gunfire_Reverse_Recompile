// 运行时用 UGUI 搭界面的小辅助（自绘进度条用；以后其它自绘 UI 复用）：建 RectTransform / Image / Text、拷贝版面、
// 按名字找游戏已加载的 Sprite / 字体。全部在主线程调用；没有的资源返回 null，由调用方决定退路。
using System;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.UI;

namespace GFMod.Loader;

static class UiKit
{
    static readonly Dictionary<string, Sprite> Sprites = new();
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

    /// <summary>记下一个已加载的 Sprite（按名字），之后 FindSprite 优先从这里取——从原界面节点上拿到的引用最稳。</summary>
    public static void Remember(Sprite sprite)
    {
        if (sprite != null && !string.IsNullOrEmpty(sprite.name)) Sprites[sprite.name] = sprite;
    }

    /// <summary>按名字取 Sprite：先看记下的，再在已加载的所有 Sprite 里找。找不到返回 null。</summary>
    public static Sprite FindSprite(string name)
    {
        if (Sprites.TryGetValue(name, out var known) && known != null) return known;
        foreach (var s in Resources.FindObjectsOfTypeAll<Sprite>())
        {
            if (s == null || s.name != name) continue;
            Sprites[name] = s;
            return s;
        }

        return null;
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
}
