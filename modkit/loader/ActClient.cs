// 自定义幕的客户端：把实际层号换成"客户端按它取资源 / 取表的原版层号"（数据入口别名），mod 幕用自绘文字横幅代替原版横幅。
// 依据：客户端读层号的地方（WarCache.LevelInfo.CurLayer / CurResLayer / CurTotalLayer）几乎都是"按层选资源"（光照探针、材质、相机、加载背景、
// 进关横幅、音效 / 受击特效变体 ……），见 modkit/docs/act_tables.md "客户端"。所以不逐处补丁：进关包进 WarLevelInfo 的时候（startLoad）一次性把这三个字段换掉，
// 被顺延的原版幕就和没装 mod 时一模一样，mod 幕借用 like 幕。真实层号另存（RealLayerOf），自绘的进度条 / 横幅用它。
using System;
using System.Collections.Generic;
using HarmonyLib;
using UnityEngine;

namespace GFMod.Loader;

static class ActClient
{
    const int MainWarNo = 3001;                       // 自定义幕只作用于主线（wm3001）
    static readonly Dictionary<IntPtr, int> Real = new();
    static readonly Queue<IntPtr> Order = new();

    /// <summary>这个 WarLevelInfo 在进关包里的实际层号；没换过就是字段本身。</summary>
    public static int RealLayerOf(WarLevelInfo info)
    {
        if (info == null) return 0;
        return Real.TryGetValue(info.Pointer, out var real) ? real : info.CurLayer;
    }

    public static bool CurrentIsMod()
    {
        var info = WarCache.LevelInfo;
        return info != null && ActLayers.IsMod(RealLayerOf(info));
    }

    public static void Alias(OneSeverLoadSceneData data)
    {
        if (!ActLayers.Any || data == null) return;
        var info = data.levelInfo;
        if (info == null || data.warno != MainWarNo || Real.ContainsKey(info.Pointer)) return;
        var real = info.CurLayer;
        var (layer, res, total) = ActLayers.AliasFields(real, info.CurLayer, info.CurResLayer, info.CurTotalLayer);
        Real[info.Pointer] = real;
        Order.Enqueue(info.Pointer);
        while (Order.Count > 16) Real.Remove(Order.Dequeue());
        if (layer == info.CurLayer && res == info.CurResLayer && total == info.CurTotalLayer)
        {
            Plugin.L.LogInfo($"幕别名：实际第 {real} 层，字段不用换（CurLayer={info.CurLayer} CurResLayer={info.CurResLayer} CurTotalLayer={info.CurTotalLayer}）{(ActLayers.IsMod(real) ? "" : "")}");
            return;
        }

        Plugin.L.LogInfo($"幕别名：实际第 {real} 层{(ActLayers.IsMod(real) ? $"（mod 幕 {ActLayers.IdOf(real)}）" : "")} 按原版第 {ActLayers.Alias(real)} 层取资源：CurLayer {info.CurLayer}→{layer}，CurResLayer {info.CurResLayer}→{res}，CurTotalLayer {info.CurTotalLayer}→{total}");
        info.CurLayer = layer;
        info.CurResLayer = res;
        info.CurTotalLayer = total;
    }
}

[HarmonyPatch(typeof(SeverLoadSceneManager), nameof(SeverLoadSceneManager.startLoad))]
static class ActAliasPatch
{
    static void Prefix(OneSeverLoadSceneData info)
    {
        try
        {
            ActClient.Alias(info);
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"幕别名失败: {e}");
        }
    }
}

/// <summary>mod 幕的进关横幅：原版横幅按"幕 + 关"取美术（Img_leveltips_&lt;幕&gt;_&lt;关&gt;），mod 幕借用 like 幕会显示错的"第 X-Y 关"，所以把原版的拿掉，改显示文字横幅。</summary>
[HarmonyPatch(typeof(PCScenePerformanceManager), nameof(PCScenePerformanceManager.AddInStageTitle))]
static class ActBannerPatch
{
    static void Postfix()
    {
        try
        {
            var info = WarCache.LevelInfo;
            if (info == null) return;
            var real = ActClient.RealLayerOf(info);
            if (!ActLayers.IsMod(real)) return;
            var text = ActLayers.BannerText(ActLayers.NameOf(real, ClientTables.CurrentLanguageCode()), info.CurLevel, info.MaxLevelCnt, info.LevelType, ClientTables.CurrentLanguageCode());
            Plugin.L.LogInfo($"mod 幕文字横幅：幕={real} 关={info.CurLevel}/{info.MaxLevelCnt} 类型={info.LevelType} 文本={text ?? "（不出横幅）"}");
            if (text != null) TextBanner.Show(text);
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"mod 幕横幅失败: {e.Message}");
        }
    }
}

public class BannerTicker : MonoBehaviour
{
    public BannerTicker(IntPtr ptr) : base(ptr) { }

    void Update() => TextBanner.Tick();
}

/// <summary>自绘文字横幅：屏幕上方居中，渐入 0.4 秒、停留 2.2 秒、渐出 0.8 秒。</summary>
static class TextBanner
{
    static Canvas canvas;
    static CanvasGroup group;
    static float start = -1f;
    public static void Show(string text)
    {
        if (canvas == null)
        {
            canvas = UiKit.NewOverlayCanvas("gfmod_banner", 200);
            group = canvas.gameObject.AddComponent<CanvasGroup>();
            group.blocksRaycasts = false;
        }

        UiKit.Clear(canvas.transform);
        UiKit.NewTmp(canvas.transform, "text", text, 64f, new Color(1f, 0.93f, 0.78f, 1f), new Vector2(1400, 120), new Vector2(0, 300));
        start = Time.unscaledTime;
        group.alpha = 0f;
        canvas.gameObject.SetActive(true);
    }

    public static void Tick()
    {
        if (canvas == null || start < 0f) return;
        var t = Time.unscaledTime - start;
        group.alpha = ActLayers.BannerAlpha(t);
        if (t > ActLayers.FadeIn + ActLayers.Hold + ActLayers.FadeOut)
        {
            start = -1f;
            canvas.gameObject.SetActive(false);
        }
    }
}
