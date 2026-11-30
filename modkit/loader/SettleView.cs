// 结算界面显示 mod 幕名（用户决定：按 mod 定义的幕名称结算）。写进存档 / 战报的层仍是 (1, 0)——这里只改显示。
// 依据（IDA 反汇编，GameAssembly.dll）：结算面板 WarEndPanel_logic（预制体 res/uisteam/panel_prefabs/warend/pc_panel_warend，包 data1331）里和"幕 / 关"有关的显示只有两处：
//  1. 页一的"最终关卡"标签 Finalgroud_name：ShowPageOne（0x180BC54F0）取 levelconfigdata[战报.LevelID].Name，格式 "{名}[{周目名}]"。LevelID 是战报的 CurLv，不是层号。
//  2. 进度条 panel_schedule（脚本 ScenePro_logic，0x180B9F170 LoadScene）：按 WarCache.LevelInfo 的 CurLayer / CurLevel 与 levelchoosedata_3001 各层关数累加出落点，战报里的 Layer / LayerLv 不参与。
//  结算页没有"到达第 N 幕"的文字（页一只有 CommonnotifyData 1319 解锁周目、9450 / 9452 无尽、7054 / 7055 回合）。
// 所以：结束在 mod 幕时（本局最后一个 WarLevelInfo 的真实层号是 mod 幕，ActClient 记着）——① 标签改成 "幕名 · 第 k 关"；② 原版进度条按 like 幕的整局进度画，落点没意义，屏蔽并改画本幕自己的进度条 + 幕名。
// 结束在原版幕（含顺延后的原版幕）时什么都不改。诊断：GFDIAG act-settle …
using System;
using System.Collections.Generic;
using System.Linq;
using HarmonyLib;
using TMPro;
using UnityEngine;

namespace GFMod.Loader;

static class SettleView
{
    static void Diag(string text) => Plugin.L.LogMessage("GFDIAG act-settle " + text);

    /// <summary>本局最后所在的 mod 幕的真实层号；最后不在 mod 幕里返回 0。</summary>
    public static int EndLayer()
    {
        var info = WarCache.LevelInfo;
        if (info == null || !ActLayers.Any) return 0;
        var real = ActClient.RealLayerOf(info);
        return ActLayers.IsMod(real) ? real : 0;
    }

    public static void Label(UIScript.WarEndPanel_logic panel)
    {
        var real = EndLayer();
        if (real == 0) return;
        var info = WarCache.LevelInfo;
        var lang = ClientTables.CurrentLanguageCode();
        var holder = panel.pageOne;
        var label = holder?.transform.Find("Finalgroud_name")?.GetComponent<TMP_Text>();
        if (label == null)
        {
            Diag($"label=missing layer={real} act={ActLayers.IdOf(real)} (pageOne/Finalgroud_name not found)");
            return;
        }

        var original = label.text;
        var text = ActLayers.SettleText(ActLayers.NameOf(real, lang), info.CurLevel, info.MaxLevelCnt, info.LevelType, lang, original);
        if (text == null) return;
        label.text = text;
        Diag($"label layer={real} act={ActLayers.IdOf(real)} level={info.CurLevel}/{info.MaxLevelCnt} type={info.LevelType} source=act_layers.name replaced=\"{original}\" with=\"{text}\"");
    }

    public static void Schedule(UIScript.ScenePro_logic panel)
    {
        var root = panel.transform;
        var schedules = new List<Transform>();
        for (var i = 0; i < root.childCount; i++)
        {
            var c = root.GetChild(i);
            if (c.name != LevelBarView.BarName && c.Find("bar/point") != null) schedules.Add(c);
        }

        var existing = root.Find(LevelBarView.BarName);
        var real = EndLayer();
        if (real == 0 || !WarCache.AtReport)
        {
            // 结束在原版幕（或不是结算）：不改；若这个界面对象之前被我们屏蔽过就恢复
            foreach (var s in schedules) LevelBarView.Suppress(s, false);
            if (existing != null) existing.gameObject.SetActive(false);
            return;
        }

        var info = WarCache.LevelInfo;
        var active = schedules.FirstOrDefault(s => s.name == "point_schedule2") ?? schedules.FirstOrDefault();
        foreach (var s in schedules) { LevelBarView.Harvest(s); LevelBarView.Suppress(s, true); }
        var rect = active?.GetComponent<RectTransform>();
        var width = rect != null && rect.rect.width > 100f ? rect.rect.width : 928f;
        var model = BarModel.Build(info.MaxLevelCnt - 1, true, info.CurLevel, Array.Empty<int>(), width);
        var bar = existing != null ? existing.GetComponent<RectTransform>() : UiKit.NewRect(root, LevelBarView.BarName, new Vector2(width, 60f), Vector2.zero);
        if (rect != null) UiKit.CopyRect(rect, bar);
        else bar.sizeDelta = new Vector2(width, 60f);
        bar.gameObject.SetActive(true);
        bar.SetAsLastSibling();
        UiKit.Clear(bar);
        var missing = LevelBarView.Draw(bar, model, width);
        var name = ActLayers.NameOf(real, ClientTables.CurrentLanguageCode());
        if (!string.IsNullOrEmpty(name)) UiKit.NewTmp(bar, "act_name", name, 26f, LevelBarView.ModLit, new Vector2(600, 40), new Vector2(0, 48));
        Diag($"schedule layer={real} act={ActLayers.IdOf(real)} source=WarCache.LevelInfo original-hidden={string.Join("/", schedules.Select(s => s.name))} {model.Describe()}{(missing.Count > 0 ? " sprites-missing=" + string.Join(",", missing) : "")}");
        ShotService.Request(0.5f, "act-settle");
    }
}

[HarmonyPatch(typeof(UIScript.WarEndPanel_logic), nameof(UIScript.WarEndPanel_logic.ShowPageOne))]
static class SettleLabelPatch
{
    static void Postfix(UIScript.WarEndPanel_logic __instance)
    {
        try { SettleView.Label(__instance); }
        catch (Exception e) { Plugin.L.LogError($"GFDIAG act-settle label error: {e.Message}"); }
    }
}

[HarmonyPatch(typeof(UIScript.ScenePro_logic), nameof(UIScript.ScenePro_logic.LoadScene))]
static class SettleScheduleLoadPatch
{
    static void Postfix(UIScript.ScenePro_logic __instance)
    {
        try { SettleView.Schedule(__instance); }
        catch (Exception e) { Plugin.L.LogError($"GFDIAG act-settle schedule error: {e.Message}"); }
    }
}
