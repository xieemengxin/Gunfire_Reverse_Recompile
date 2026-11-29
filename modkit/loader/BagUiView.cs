// 背包界面（Tab）三武器版式的改造部分（数据模型与排布在 BagUiModel.cs，结构与依据见 modkit/docs/weapon_ui.md）。
// 入口：PC_Package_logic.OnEnable 之后调用 BagUiView.Apply(panel)（背包每次打开都走到，幂等）。
// 做法（复用原版卡片）：
//   1) 在 lay_package/lay_weapon/list_equip 下找二号位卡（节点名 "2"，PCPackageWeaponHead_Logic）与旧式基础武器卡（节点名 "3"，PCPackageBaseWeapon_Logic）；
//   2) 把二号位卡复制一份：先放进一个未激活的临时父节点、改名成 "3"、再挂回 list_equip——它的 Awake 用 int.Parse(节点名) 取位置，
//      所以必须在改名之后才第一次激活；之后它自己按位置 3 向 ItemManager 取武器并显示名称、等级、元素、基础属性与铭刻列表（和一、二号位同一套脚本）；
//   3) 屏蔽旧式短卡（CanvasGroup alpha 0 且不挡射线，不销毁、不停用，原脚本照常跑）；
//   4) 三张卡并排（BagLayout），"换枪"按钮移到一、二号位之间，弹药区（bullet_section）缩小后放到底部右侧。
// 任何一步出错都撤销已做的改动（恢复原版面）并写日志；日志里记下各卡取到的数据，截图诊断（ShotService）在刷新后抓一张。
using System;
using System.Collections.Generic;
using System.Linq;
using HarmonyLib;
using UnityEngine;

namespace GFMod.Loader;

static class BagUiView
{
    const string ListPath = "lay_package/lay_weapon/list_equip";
    const string AmmoPath = "lay_package/lay_weapon/bullet_section";
    const string ExchangePath = "weapon_exchang";

    /// <summary>当前这个背包面板上我们复制出来的第 3 张卡；面板被销毁重建后引用失效，下次重新做。</summary>
    static GameObject clone;
    static GameObject cloneOwner;

    /// <summary>mod 声明了可带铭刻的基础武器的 SID。</summary>
    static HashSet<int> InscribableSids()
    {
        var set = new HashSet<int>();
        if (!Plugin.Active) return set;
        foreach (var mod in Plugin.Scan.Mods)
            foreach (var w in mod.Weapons)
                if (w.Inscribable) set.Add(w.Sid);
        return set;
    }

    // ---- 取数据（客户端缓存：ItemManager 按位置给 ItemObject，ItemPropCache 按物品 ID 给 NewItemProp）----

    public static BagCardData Read(int pos)
    {
        var card = new BagCardData { Pos = pos };
        try
        {
            var item = Item.ItemManager.GetItemByPos(pos, 0);
            if (item == null) return card;
            card.ItemId = item.ItemID;
            card.Sid = item.SID;
            var prop = ItemPropCache.GetPropByItem(item.ItemID);
            if (prop == null) return card;
            card.Grade = prop.Grade;
            card.Element = prop.ElementType;
            card.Att = prop.Att;
            card.CurBullet = prop.CurBullet;
            card.MaxBullet = prop.MaxBullet;
            var raw = new List<int>();
            var list = prop.Inscription;
            if (list != null)
                for (var i = 0; i < list.Count; i++) raw.Add(list[i]);
            card.Inscriptions = BagCards.RealInscriptions(raw);
            card.EnhanceCount = prop.Enhance?.Count ?? 0;
        }
        catch (Exception e)
        {
            Plugin.L.LogWarning($"背包[三卡] 读位 {pos} 的武器数据失败: {e.Message}");
        }

        return card;
    }

    public static List<BagCardData> ReadAll() => new List<BagCardData> { Read(1), Read(2), Read(3) };

    // ---- 入口 ----

    public static void Apply(UIScript.PC_Package_logic panel)
    {
        var mode = Plugin.BagMode;
        if (mode == BagUiMode.Off) return;
        var cards = ReadAll();
        var slot3 = cards.First(c => c.Pos == 3).Sid;
        var sids = InscribableSids();
        var use = BagUiPolicy.ShouldUse(mode, slot3, sids);
        var verbose = use || ShotService.Enabled || mode == BagUiMode.Always;
        if (verbose)
            Plugin.L.LogInfo($"背包[三卡] 模式={mode} 第3位 SID={slot3} 可带铭刻的基础武器={string.Join(",", sids)} -> {(use ? "用三卡版式" : "保持原版")}；{BagCards.Describe(cards)}");
        var root = panel.transform;
        var list = root.Find(ListPath);
        if (!use)
        {
            if (list != null) Restore(root, list);
            return;
        }

        if (list == null)
        {
            Plugin.L.LogWarning($"背包[三卡] 找不到 {ListPath}，保持原版");
            return;
        }

        Transform second = null, oldBase = null;
        for (var i = 0; i < list.childCount; i++)
        {
            var c = list.GetChild(i);
            if (second == null && c.name == "2" && c.GetComponent<UIScript.PCPackageWeaponHead_Logic>() != null) second = c;
            if (oldBase == null && c.name == "3" && c.GetComponent<UIScript.PCPackageBaseWeapon_Logic>() != null) oldBase = c;
        }

        if (second == null || oldBase == null)
        {
            Plugin.L.LogWarning($"背包[三卡] 没找到二号位卡或旧式基础武器卡（second={(second != null)} base={(oldBase != null)}），保持原版。list_equip 子节点：{string.Join(",", Enumerable.Range(0, list.childCount).Select(i => list.GetChild(i).name))}");
            return;
        }

        var made = false;
        try
        {
            if (clone == null || cloneOwner != panel.gameObject || clone.transform.parent != list)
            {
                if (clone != null) UnityEngine.Object.Destroy(clone);
                clone = MakeThirdCard(list, second);
                cloneOwner = panel.gameObject;
                made = true;
            }

            Suppress(oldBase, true);
            var layout = BagLayout.Compute(3);
            var secondRt = second.GetComponent<RectTransform>();
            var y = secondRt.anchoredPosition.y;
            PlaceCard(list.Find("1"), layout.CardX[0], y);
            PlaceCard(second, layout.CardX[1], y);
            PlaceCard(clone.transform, layout.CardX[2], y);
            Place(list.Find(ExchangePath), layout.ExchangeX, null);
            Place(list.Find("tips_1"), layout.CardX[0], null);
            Place(list.Find("tips_2"), layout.CardX[1], null);
            var ammo = root.Find(AmmoPath);
            if (ammo != null)
            {
                ammo.localScale = new Vector3(layout.AmmoScaleUsed, layout.AmmoScaleUsed, 1f);
                ammo.GetComponent<RectTransform>().anchoredPosition = new Vector2(layout.AmmoX, layout.AmmoY);
            }

            Plugin.L.LogInfo($"背包[三卡] {(made ? "新建第 3 张卡" : "沿用已有的第 3 张卡")}；{layout.Describe()}；放得下={layout.Fits()}；弹药区={(ammo != null ? "已缩小挪位" : "没找到")}；旧式短卡已屏蔽");
            var miss = BagCards.Missing(ReadAll());
            if (miss.Count > 0) Plugin.L.LogWarning($"背包[三卡] 第 {string.Join(",", miss)} 位没有取到武器数据");
            ShotService.Request(0.8f, "bag");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"背包[三卡] 改造失败，恢复原版面: {e}");
            try { if (clone != null) UnityEngine.Object.Destroy(clone); } catch { /* 已销毁 */ }
            clone = null;
            Restore(root, list);
        }
    }

    static GameObject MakeThirdCard(Transform list, Transform second)
    {
        var holder = new GameObject("gfmod_bag_hold");
        holder.SetActive(false);
        holder.transform.SetParent(list, false);
        var copy = UnityEngine.Object.Instantiate(second.gameObject, holder.transform);
        copy.name = "3";                                       // Awake 取 int.Parse(名字) 当位置：必须在第一次激活前改好
        copy.transform.SetParent(list, false);                 // 挂回 list_equip：此时才激活，Awake / OnEnable 才跑
        UnityEngine.Object.Destroy(holder);
        copy.SetActive(true);
        return copy;
    }

    /// <summary>屏蔽 / 还原旧式短卡：不销毁、不停用，只让它看不见也点不到。</summary>
    static void Suppress(Transform card, bool hide)
    {
        var group = card.GetComponent<CanvasGroup>();
        if (group == null)
        {
            if (!hide) return;
            group = card.gameObject.AddComponent<CanvasGroup>();
        }

        group.alpha = hide ? 0f : 1f;
        group.blocksRaycasts = !hide;
        group.interactable = !hide;
    }

    static void PlaceCard(Transform card, float x, float y)
    {
        if (card == null) return;
        card.GetComponent<RectTransform>().anchoredPosition = new Vector2(x, y);
    }

    static void Place(Transform t, float x, float? y)
    {
        if (t == null) return;
        var rt = t.GetComponent<RectTransform>();
        rt.anchoredPosition = new Vector2(x, y ?? rt.anchoredPosition.y);
    }

    /// <summary>撤销改造：去掉复制的卡、恢复旧式短卡、一二号位与弹药区回到原预制体里的位置。</summary>
    static void Restore(Transform root, Transform list)
    {
        var undone = false;
        for (var i = list.childCount - 1; i >= 0; i--)
        {
            var c = list.GetChild(i);
            if (c.name == "3" && c.GetComponent<UIScript.PCPackageBaseWeapon_Logic>() != null)
            {
                if (c.GetComponent<CanvasGroup>() != null && c.GetComponent<CanvasGroup>().alpha == 0f) { Suppress(c, false); undone = true; }
            }
            else if (c.name == "3" && c.GetComponent<UIScript.PCPackageWeaponHead_Logic>() != null)
            {
                UnityEngine.Object.Destroy(c.gameObject);
                undone = true;
            }
        }

        if (!undone) return;
        clone = null;
        PlaceCard(list.Find("1"), Original.Card1X, list.Find("1")?.GetComponent<RectTransform>().anchoredPosition.y ?? 0f);
        PlaceCard(list.Find("2"), Original.Card2X, list.Find("2")?.GetComponent<RectTransform>().anchoredPosition.y ?? 0f);
        Place(list.Find(ExchangePath), Original.ExchangeX, null);
        Place(list.Find("tips_1"), Original.Card1X, null);
        Place(list.Find("tips_2"), Original.Card2X, null);
        var ammo = root.Find(AmmoPath);
        if (ammo != null)
        {
            ammo.localScale = Vector3.one;
            ammo.GetComponent<RectTransform>().anchoredPosition = new Vector2(Original.AmmoX, Original.AmmoY);
        }

        Plugin.L.LogInfo("背包[三卡] 已恢复原版面");
    }

    /// <summary>原预制体里的位置（pc_panel_package，2018 版资源离线读出）。</summary>
    static class Original
    {
        public const float Card1X = -592f, Card2X = 14f, ExchangeX = -291f, AmmoX = 337f, AmmoY = -351f;
    }
}

[HarmonyPatch(typeof(UIScript.PC_Package_logic), "OnEnable")]
static class BagUiPatch
{
    static void Postfix(UIScript.PC_Package_logic __instance)
    {
        if (Plugin.BagMode == BagUiMode.Off) return;
        try
        {
            BagUiView.Apply(__instance);
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"背包[三卡] 处理失败: {e}");
        }
    }
}
