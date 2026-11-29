// 觉醒树面板（选人界面"觉醒"、局内觉醒树、交换 / S4 禁用 / S4 重抽 / 大任务选择）对"每棵树正好 6 个觉醒"的假设。
// IDA：PCTalentTree_Logic.ShowInfo（0x180908390）等五个 ShowInfo 都是同一段——对树 i = 1..3：
//   list = TalentData.GetTalentsByType(Career, i)（非稀有、不在被动图里）；grid = m_talentGridTransDict[i]（GreatTask 是 talentTransDict）；
//   for j < list.Count：j < grid.childCount 时 GetChild(j).SetActive(true) + InitTalentView(list[j])。
// 预制体里每棵树的格子是 6 个（pc_panel_character：lay_talenttree/lay_grenre/<i>/talent，GridLayoutGroup 128×128、间距 40×20、宽 365 → 2 列 × 3 行），
// 原版每个英雄每棵树正好 6 个（talentdata 非稀有按 Career / Type 统计全是 6）。ShowInfo 从不关掉 j >= list.Count 的格子：
// 觉醒少于 6 个的树，剩下的格子保持预制体缺省（selfTalentSid = 0）或上一个英雄的觉醒。悬停 sid = 0 的格子：
//   PCPackageTalentItem_Logic.OnEnterItem -> PCCommonPopManager.ShowTalentInTree（先 new CollectionPop、ShowMessage 打开说明浮窗，成功后才 Popwindow.Add）
//   -> PCDescItemBase.ShowItemInfo -> SetSelfPos（0x180d84470）：TalentData.GetTalentData(0) 为 null -> 空引用（0x180d84892）；
//   浮窗已经打开却没进 Popwindow，OnExitItem -> HidePopupItem 只关 Popwindow 里的，于是关不掉（实机：拳师每棵树 4 个，第三行的两格）。
// 处理（与英雄无关的同一条规则）：ShowInfo 期间记下实际 InitTalentView 过的格子，结束后关掉格子容器里没被填的格子
// （原版英雄六格都填，不受影响；GridLayoutGroup 不排未激活的子节点，排版照旧 2 列）。另在 ShowTalentInTree 抛异常时把已打开的浮窗关掉（异常照旧抛出），
// 免得任何一处说明数据不全时浮窗卡在屏幕上。每棵树最多 6 个由 SDK 构建期检查（AWAKEN_TREE_MAX）。
// 诊断：GFDIAG awaken-panel <面板> hidden=… / GFDIAG awaken-panel pop-error sid=… …。
using System;
using System.Collections.Generic;
using System.Reflection;
using HarmonyLib;
using UnityEngine;

namespace GFMod.Loader;

static class AwakenPanels
{
    static int depth;
    static readonly HashSet<IntPtr> filled = new();
    static readonly Dictionary<string, int> diag = new(StringComparer.Ordinal);

    public static void Diag(string key, string text, int max = 4)
    {
        diag.TryGetValue(key, out var n);
        if (n >= max) return;
        diag[key] = n + 1;
        Plugin.L.LogMessage("GFDIAG awaken-panel " + text);
    }

    public static void Begin()
    {
        if (depth++ == 0) filled.Clear();
    }

    public static void Note(PCPackageTalentItem_Logic item)
    {
        if (depth > 0 && item != null) filled.Add(item.Pointer);
    }

    /// <summary>ShowInfo 结束：格子容器（树 0..5）里没被这次 ShowInfo 填过的觉醒格子关掉。</summary>
    public static void End(Il2CppSystem.Collections.Generic.Dictionary<int, Transform> grids, string where)
    {
        if (depth > 0) depth--;
        if (depth > 0 || grids == null) return;
        var hidden = 0;
        var kept = 0;
        for (var k = 0; k <= 5; k++)
        {
            if (!grids.ContainsKey(k)) continue;
            var grid = grids[k];
            if (grid == null) continue;
            for (var c = 0; c < grid.childCount; c++)
            {
                var child = grid.GetChild(c);
                var item = child != null ? child.GetComponent<PCPackageTalentItem_Logic>() : null;
                if (item == null) continue;
                if (filled.Contains(item.Pointer))
                {
                    kept++;
                    continue;
                }

                if (!child.gameObject.activeSelf) continue;
                child.gameObject.SetActive(false);
                hidden++;
            }
        }

        filled.Clear();
        if (hidden > 0) Diag("hidden-" + where, $"{where} filled={kept} hidden={hidden} (tree has fewer awakens than the panel's slots)");
    }

    public static Il2CppSystem.Collections.Generic.Dictionary<int, Transform> Grids(object panel) => panel switch
    {
        UIScript.PCTalentTree_Logic p => p.m_talentGridTransDict,
        UIScript.PCTalentExchange_Logic p => p.m_talentGridTransDict,
        UIScript.PC_S4DisableTalentTree p => p.m_talentGridTransDict,
        UIScript.PC_S4RollTalentTree p => p.m_talentGridTransDict,
        UIScript.GreatTaskTalentChoose_logic p => p.talentTransDict,
        _ => null
    };
}

/// <summary>五个觉醒树面板的 ShowInfo：期间记下填过的格子，结束（含异常）后关掉没填的。</summary>
[HarmonyPatch]
static class AwakenPanelFillPatch
{
    static IEnumerable<MethodBase> TargetMethods()
    {
        // 逐个写 typeof（loader.tests 的类初始化检查按源码里的 AccessTools.Method(typeof(X) 认补丁目标）
        var list = new List<MethodBase>();
        void Add(Func<MethodBase> get, string what)
        {
            try
            {
                var m = get();
                if (m != null) list.Add(m);
                else Plugin.L.LogError($"GFDIAG awaken-panel target {what} not found");
            }
            catch (Exception e)
            {
                Plugin.L.LogError($"GFDIAG awaken-panel target {what}: {e.Message}");
            }
        }

        Add(() => AccessTools.Method(typeof(UIScript.PCTalentTree_Logic), "ShowInfo", Type.EmptyTypes), "PCTalentTree_Logic.ShowInfo");
        Add(() => AccessTools.Method(typeof(UIScript.PCTalentExchange_Logic), "ShowInfo", Type.EmptyTypes), "PCTalentExchange_Logic.ShowInfo");
        Add(() => AccessTools.Method(typeof(UIScript.PC_S4DisableTalentTree), "ShowInfo", Type.EmptyTypes), "PC_S4DisableTalentTree.ShowInfo");
        Add(() => AccessTools.Method(typeof(UIScript.PC_S4RollTalentTree), "ShowInfo", Type.EmptyTypes), "PC_S4RollTalentTree.ShowInfo");
        Add(() => AccessTools.Method(typeof(UIScript.GreatTaskTalentChoose_logic), "ShowInfo", Type.EmptyTypes), "GreatTaskTalentChoose_logic.ShowInfo");
        return list;
    }

    static void Prefix() => AwakenPanels.Begin();

    static Exception Finalizer(Exception __exception, object __instance, MethodBase __originalMethod)
    {
        try { AwakenPanels.End(AwakenPanels.Grids(__instance), __originalMethod.DeclaringType?.Name ?? "?"); }
        catch (Exception e) { AwakenPanels.Diag("end-error", $"end-error {e.Message}"); }
        return __exception;
    }
}

[HarmonyPatch(typeof(PCPackageTalentItem_Logic), nameof(PCPackageTalentItem_Logic.InitTalentView))]
static class AwakenItemFillPatch
{
    static void Prefix(PCPackageTalentItem_Logic __instance) => AwakenPanels.Note(__instance);
}

/// <summary>ShowTalentInTree 中途抛异常：说明浮窗已打开却没进 Popwindow（HidePopupItem 关不掉）——关掉它，异常照旧抛出。</summary>
[HarmonyPatch(typeof(PCCommonPopManager), nameof(PCCommonPopManager.ShowTalentInTree))]
static class AwakenPopGuardPatch
{
    const string PopUi = "Desc_prototype_Item";     // ShowTalentInTree 里 new CollectionPop(-1, type, "Desc_prototype_Item") 的 UI 名

    static Exception Finalizer(Exception __exception, int sid, string type)
    {
        if (__exception == null) return null;
        try
        {
            new CollectionPop(-1, type, PopUi).HideWeaponMessage();
            AwakenPanels.Diag("pop-error", $"pop-error sid={sid} type={type}: {__exception.GetType().Name} (popup closed)", 6);
        }
        catch (Exception e)
        {
            AwakenPanels.Diag("pop-guard-error", $"pop-guard-error sid={sid}: {e.Message}");
        }

        return __exception;
    }
}
