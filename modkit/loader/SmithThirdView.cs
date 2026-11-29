// 工匠界面第 3 个枪位的自绘卡（数据模型在 SmithThirdModel.cs，依据见 modkit/docs/weapon_ui.md）。
// 原版面板只认 gun_1 / gun_2 两列，对第 3 个武器单元视而不见（InitPanel 里 Count==1 才走单枪分支，其余都按前两个处理），所以不改原版，
// 只在面板右缘叠一张窄卡：初始武器的名称与等级、铭刻名称列表、升级 / 蚀刻 / 洗练按钮。按钮发的请求与原版同一条：WarInscriptionManager.SendRequest(物品ID, 选项号)，
// 费用与灰显取自服务端给这把武器的选项（WarInscriptionManager.m_GsPropList 里 m_ObjectID 等于第 3 位武器物品 ID 的那个单元）。
// 刷新时机：面板 InitPanel / RefreshPanel / 物品属性变化 / 钱变化之后。出任何错都只记日志，卡片留着旧样子或隐藏，不影响原面板。
using System;
using System.Collections.Generic;
using System.Linq;
using HarmonyLib;
using TMPro;
using UnityEngine;
using UnityEngine.UI;

namespace GFMod.Loader;

static class SmithThirdView
{
    const string CardName = "gfmod_smith3";
    static readonly Color Back = new(0.07f, 0.09f, 0.11f, 0.94f);
    static readonly Color Edge = new(0.29f, 0.62f, 0.57f, 1f);
    static readonly Color BtnOn = new(0.20f, 0.45f, 0.42f, 1f);
    static readonly Color BtnOff = new(0.25f, 0.27f, 0.28f, 1f);
    static readonly Color TextOn = new(0.93f, 0.95f, 0.95f, 1f);
    static readonly Color TextOff = new(0.55f, 0.57f, 0.58f, 1f);

    static HashSet<int> InscribableSids()
    {
        var set = new HashSet<int>();
        if (!Plugin.Active) return set;
        foreach (var mod in Plugin.Scan.Mods)
            foreach (var w in mod.Weapons)
                if (w.Inscribable) set.Add(w.Sid);
        return set;
    }

    static bool Zh()
    {
        try { return (ClientTables.CurrentLanguageCode() ?? "").EndsWith("CN"); }
        catch { return true; }
    }

    static InscriptionUnit UnitOf(int itemId)
    {
        var list = WarInscriptionManager.ReturnCurInscriptionList();
        if (list == null) return null;
        for (var i = 0; i < list.Count; i++)
            if (list[i] != null && list[i].m_ObjectID == itemId) return list[i];
        return null;
    }

    public static void Refresh(UIScript.PCInscriptionShop_logic panel, string why)
    {
        var mode = Plugin.SmithMode;
        if (mode == BagUiMode.Off) return;
        var root = panel.transform;
        var existing = root.Find(CardName);
        var item = BagData.FindItem(BagData.WeaponPos(3));
        var sids = InscribableSids();
        var use = item != null && BagUiPolicy.ShouldUse(mode, item.SID, sids);
        var unit = use ? UnitOf(item.ItemID) : null;
        if (!use || unit == null)
        {
            if (existing != null) existing.gameObject.SetActive(false);
            if (use || ShotService.Enabled)
                Plugin.L.LogInfo($"工匠[第3位] {why} 模式={mode} 第3位={(item == null ? "无" : item.SID.ToString())} 服务端单元={(unit == null ? "没有" : "有")} -> 不画自绘卡");
            return;
        }

        var prop = ItemPropCache.GetPropByItem(item.ItemID);
        var zh = Zh();
        var opts = new List<(int, int, int, int)>();
        if (unit.m_Option != null)
            for (var i = 0; i < unit.m_Option.Count; i++)
            {
                var o = unit.m_Option[i];
                opts.Add((o.optionID, o.cashType, o.cost, o.optionStatus));
            }

        var buttons = SmithThird.Buttons(opts, zh);
        var names = new List<string>();
        var strings = WarInscriptionManager.GetInscriptionList(item.ItemID);
        if (strings != null)
            for (var i = 0; i < strings.Count; i++)
                if (strings[i] != null && !string.IsNullOrEmpty(strings[i].name)) names.Add(strings[i].name);

        var title = SmithThird.Title(ItemName(item.SID), prop?.Grade ?? 0, zh);
        var card = existing != null ? existing.GetComponent<RectTransform>() : UiKit.NewRect(root, CardName, new Vector2(SmithThird.PanelWidth, SmithThird.PanelHeight), Vector2.zero);
        card.gameObject.SetActive(true);
        card.anchoredPosition = new Vector2(SmithThird.PanelX(), 0f);
        card.SetAsLastSibling();
        UiKit.Clear(card);
        UiKit.NewImage(card, "edge", null, Edge, new Vector2(SmithThird.PanelWidth + 4f, SmithThird.PanelHeight + 4f), Vector2.zero);
        UiKit.NewImage(card, "back", null, Back, new Vector2(SmithThird.PanelWidth, SmithThird.PanelHeight), Vector2.zero);
        var head = UiKit.NewTmp(card, "title", title, 26f, TextOn, new Vector2(SmithThird.PanelWidth - 24f, 44f), new Vector2(0, SmithThird.PanelHeight / 2f - 34f));
        head.alignment = TextAlignmentOptions.Center;
        var top = SmithThird.PanelHeight / 2f - 90f;
        for (var i = 0; i < names.Count && i < 6; i++)
        {
            var line = UiKit.NewTmp(card, "ins" + i, names[i], 20f, TextOn, new Vector2(SmithThird.PanelWidth - 36f, 30f), new Vector2(0, top - i * 34f));
            line.alignment = TextAlignmentOptions.Left;
            line.enableWordWrapping = false;
            line.overflowMode = TextOverflowModes.Ellipsis;
        }

        if (names.Count == 0)
            UiKit.NewTmp(card, "ins_none", zh ? "（没有铭刻）" : "(no inscriptions)", 20f, TextOff, new Vector2(SmithThird.PanelWidth - 36f, 30f), new Vector2(0, top));

        for (var i = 0; i < buttons.Count; i++) DrawButton(card, buttons[i], item.ItemID, i, zh);
        Plugin.L.LogInfo($"工匠[第3位] {why} 画自绘卡：{SmithThird.Describe(item.ItemID, item.SID, prop?.Grade ?? 0, names, buttons)}；原面板单元数={WarInscriptionManager.ReturnCurInscriptionList()?.Count}");
        ShotService.Request(0.5f, "smith");
    }

    static string ItemName(int sid)
    {
        try { return Singleton<DataHelper.ItemData>.Instance?.GetItemData(sid)?.Name; }
        catch { return null; }
    }

    static void DrawButton(RectTransform card, SmithButton b, int itemId, int index, bool zh)
    {
        var y = SmithThird.ButtonY(index);
        var size = new Vector2(SmithThird.PanelWidth - 36f, SmithThird.ButtonHeight);
        var img = UiKit.NewImage(card, "btn_" + b.Option, null, b.Enabled ? BtnOn : BtnOff, size, new Vector2(0, y));
        img.raycastTarget = true;
        var text = $"{b.Label}   {(b.Cost != 0 ? b.Cost.ToString() : (zh ? "免费" : "Free"))}";
        var label = UiKit.NewTmp(img.transform, "label", text, 24f, b.Enabled ? TextOn : TextOff, size, Vector2.zero);
        label.raycastTarget = false;
        if (!b.Enabled) return;
        var button = img.gameObject.AddComponent<Button>();
        var option = (int)b.Option;
        button.onClick.AddListener((UnityEngine.Events.UnityAction)(() =>
        {
            try
            {
                Plugin.L.LogInfo($"工匠[第3位] 点击 {b.Label}（物品 {itemId} 选项 {option} 费用 {b.Cost}）");
                WarInscriptionManager.SendRequest(itemId, option);
            }
            catch (Exception e)
            {
                Plugin.L.LogError($"工匠[第3位] 发请求失败: {e}");
            }
        }));
    }

    public static void Hide(UIScript.PCInscriptionShop_logic panel)
    {
        var card = panel.transform.Find(CardName);
        if (card != null) card.gameObject.SetActive(false);
    }
}

static class SmithThirdPatches
{
    public static void Safe(UIScript.PCInscriptionShop_logic panel, string why)
    {
        if (Plugin.SmithMode == BagUiMode.Off) return;
        if (why == "InitPanel") ShotService.Request(0.5f, "smith");        // 每次打开工匠面板都截一张（无论画没画自绘卡）
        try { SmithThirdView.Refresh(panel, why); }
        catch (Exception e) { Plugin.L.LogError($"工匠[第3位] {why} 处理失败: {e}"); }
    }
}

[HarmonyPatch(typeof(UIScript.PCInscriptionShop_logic), "InitPanel")]
static class SmithInitPatch { static void Postfix(UIScript.PCInscriptionShop_logic __instance) => SmithThirdPatches.Safe(__instance, "InitPanel"); }

[HarmonyPatch(typeof(UIScript.PCInscriptionShop_logic), "RefreshPanel")]
static class SmithRefreshPatch { static void Postfix(UIScript.PCInscriptionShop_logic __instance) => SmithThirdPatches.Safe(__instance, "RefreshPanel"); }

[HarmonyPatch(typeof(UIScript.PCInscriptionShop_logic), "ItemPropChange", new[] { typeof(Il2CppInterop.Runtime.InteropTypes.Arrays.Il2CppReferenceArray<Il2CppSystem.Object>) })]   // 有重载，必须写参数类型，否则 PatchAll 抛“Ambiguous match”
static class SmithItemPropPatch { static void Postfix(UIScript.PCInscriptionShop_logic __instance) => SmithThirdPatches.Safe(__instance, "ItemPropChange"); }

[HarmonyPatch(typeof(UIScript.PCInscriptionShop_logic), "OnDisable")]
static class SmithHidePatch
{
    static void Postfix(UIScript.PCInscriptionShop_logic __instance)
    {
        try { SmithThirdView.Hide(__instance); }
        catch (Exception e) { Plugin.L.LogError($"工匠[第3位] 隐藏失败: {e.Message}"); }
    }
}
