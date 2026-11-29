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
    const string ExtraName = "extra_weapon_section";     // 备用武器槽（lay_myth_weapon 下，运行时由 PC_Package_logic.LoadPanel 动态加载）
    const string PopupName = "extra_weapon_show";        // 备用武器槽的悬浮详情卡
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

    /// <summary>当前打开的背包面板（OnEnable 记下）；Tick 里反复核对版式，面板销毁后引用失效。</summary>
    static UIScript.PC_Package_logic current;
    static string lastState = "";

    public static void Opened(UIScript.PC_Package_logic panel)
    {
        current = panel;
        lastState = "";                                   // 每次打开都重新记一条日志
        Apply(panel);
        ShotService.Request(0.5f, "bag");                 // 每次打开 0.5 秒后截一张
    }

    /// <summary>每 0.25 秒由 BagUiTicker 调用：数据晚到（首次创建时第 3 位还没有武器）、脚本把位置改回去，都在这里补上。</summary>
    public static void Tick()
    {
        if (Plugin.BagMode == BagUiMode.Off || current == null) return;
        try
        {
            if (!current.gameObject.activeInHierarchy) return;
            Apply(current);
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"背包[三卡] 定时核对失败: {e.Message}");
            current = null;
        }
    }

    static Transform FindDeep(Transform t, string name, int depth = 0)
    {
        if (t.name == name) return t;
        if (depth > 6) return null;
        for (var i = 0; i < t.childCount; i++)
        {
            var r = FindDeep(t.GetChild(i), name, depth + 1);
            if (r != null) return r;
        }

        return null;
    }

    public static void Apply(UIScript.PC_Package_logic panel)
    {
        var mode = Plugin.BagMode;
        if (mode == BagUiMode.Off) return;
        var cards = ReadAll();
        var slot3 = cards.First(c => c.Pos == 3).Sid;
        var sids = InscribableSids();
        var use = BagUiPolicy.ShouldUse(mode, slot3, sids);
        var state = $"{mode}/{slot3}/{use}";
        if (state != lastState)
        {
            lastState = state;
            if (use || ShotService.Enabled || mode == BagUiMode.Always || slot3 == 0)
                Plugin.L.LogInfo($"背包[三卡] 模式={mode} 第3位 SID={slot3} 可带铭刻的基础武器={string.Join(",", sids)} -> {(use ? "用三卡版式" : "保持原版（数据到了会再判一次）")}；{BagCards.Describe(cards)}");
            if (use) ShotService.Request(0.5f, "bag");
        }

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
            if (state != warned)
            {
                warned = state;
                Plugin.L.LogWarning($"背包[三卡] 没找到二号位卡或旧式基础武器卡（second={(second != null)} base={(oldBase != null)}），保持原版。list_equip 子节点：{string.Join(",", Enumerable.Range(0, list.childCount).Select(i => list.GetChild(i).name))}");
            }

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
            var y = second.GetComponent<RectTransform>().anchoredPosition.y;
            PlaceCard(list.Find("1"), layout.CardX[0], y);
            PlaceCard(second, layout.CardX[1], y);
            PlaceCard(clone.transform, layout.CardX[2], y);
            Place(list.Find(ExchangePath), layout.ExchangeX, null);
            Place(list.Find("tips_1"), layout.CardX[0], null);
            Place(list.Find("tips_2"), layout.CardX[1], null);
            var note = PlaceBlocks(root);
            if (made) Plugin.L.LogInfo($"背包[三卡] 新建第 3 张卡；{layout.Describe()}；放得下={layout.Fits()}；{note}；旧式短卡已屏蔽");
            var miss = BagCards.Missing(ReadAll());
            if (made && miss.Count > 0) Plugin.L.LogWarning($"背包[三卡] 第 {string.Join(",", miss)} 位没有取到武器数据");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"背包[三卡] 改造失败，恢复原版面: {e}");
            try { if (clone != null) UnityEngine.Object.Destroy(clone); } catch { /* 已销毁 */ }
            clone = null;
            Restore(root, list);
            lastState = "failed";
            current = null;                                   // 出错后不再每 0.25 秒重试
        }
    }

    static string warned = "";

    /// <summary>弹药区放左下角、备用武器槽放右下角（缩小，见 BagBlocks）。每次都核对并改回（脚本刷新会改位置）。返回日志用的一句话。</summary>
    static string PlaceBlocks(Transform root)
    {
        var ammo = root.Find(AmmoPath);
        var extra = FindDeep(root, ExtraName);
        if (ammo == null && extra == null) return "弹药区与备用武器槽都没找到";
        var aSize = ammo != null ? ammo.GetComponent<RectTransform>().rect.size : new Vector2(513f, 233f);
        var eSize = extra != null ? extra.GetComponent<RectTransform>().rect.size : new Vector2(486f, 175f);
        if (aSize.x < 10f || aSize.y < 10f) aSize = new Vector2(513f, 233f);
        if (eSize.x < 10f || eSize.y < 10f) eSize = new Vector2(486f, 175f);
        var (pa, pe) = BagBlocks.Place(BagLayout.RefWidth, BagLayout.RefHeight,
            new BagBlock("ammo", aSize.x, aSize.y, ammo != null ? ammo.GetComponent<RectTransform>().pivot.x : 0f, ammo != null ? ammo.GetComponent<RectTransform>().pivot.y : 0f),
            new BagBlock("extra", eSize.x, eSize.y, extra != null ? extra.GetComponent<RectTransform>().pivot.x : 0.5f, extra != null ? extra.GetComponent<RectTransform>().pivot.y : 1f));
        Assert(ammo, pa);
        Assert(extra, pe);
        var popup = FindDeep(root, PopupName);
        if (popup != null)
        {
            var (px, py) = BagBlocks.Popup(pe, popup.GetComponent<RectTransform>().rect.width, BagLayout.RefWidth);
            Place(popup, px, py);
        }

        return $"弹药区{(ammo != null ? $"缩放 {pa.Scale:0.00} 贴左下角" : "没找到")}（{aSize.x:0}x{aSize.y:0}）、备用武器槽{(extra != null ? $"贴右下角" : "没找到")}（{eSize.x:0}x{eSize.y:0}）";
    }

    static void Assert(Transform t, BagBlockPlacement p)
    {
        if (t == null) return;
        var rt = t.GetComponent<RectTransform>();
        var scale = new Vector3(p.Scale, p.Scale, 1f);
        if ((t.localScale - scale).sqrMagnitude > 1e-6f) t.localScale = scale;
        var pos = new Vector2(p.X, p.Y);
        if ((rt.anchoredPosition - pos).sqrMagnitude > 0.25f) rt.anchoredPosition = pos;
    }

    static GameObject MakeThirdCard(Transform list, Transform second)
    {
        var holder = new GameObject("gfmod_bag_hold");
        try
        {
            holder.SetActive(false);
            holder.transform.SetParent(list, false);
            var copy = UnityEngine.Object.Instantiate(second.gameObject, holder.transform);
            copy.name = "3";                                   // Awake 取 int.Parse(名字) 当位置：必须在第一次激活前改好
            copy.transform.SetParent(list, false);             // 挂回 list_equip：此时才激活，Awake / OnEnable 才跑
            copy.SetActive(true);
            return copy;
        }
        finally
        {
            UnityEngine.Object.Destroy(holder);                // 出错也不留下未激活的空节点
        }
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
        var rt = card.GetComponent<RectTransform>();
        if ((rt.anchoredPosition - new Vector2(x, y)).sqrMagnitude > 0.25f) rt.anchoredPosition = new Vector2(x, y);
    }

    static void Place(Transform t, float x, float? y)
    {
        if (t == null) return;
        var rt = t.GetComponent<RectTransform>();
        var pos = new Vector2(x, y ?? rt.anchoredPosition.y);
        if ((rt.anchoredPosition - pos).sqrMagnitude > 0.25f) rt.anchoredPosition = pos;
    }

    /// <summary>撤销改造：去掉复制的卡、恢复旧式短卡、各块回到原预制体里的位置与大小。没改过就什么都不做。</summary>
    static void Restore(Transform root, Transform list)
    {
        var undone = false;
        for (var i = list.childCount - 1; i >= 0; i--)
        {
            var c = list.GetChild(i);
            if (c.name != "3") continue;
            if (c.GetComponent<UIScript.PCPackageBaseWeapon_Logic>() != null)
            {
                var g = c.GetComponent<CanvasGroup>();
                if (g != null && (g.alpha == 0f || !g.blocksRaycasts)) { Suppress(c, false); undone = true; }
            }
            else if (c.GetComponent<UIScript.PCPackageWeaponHead_Logic>() != null)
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
        RestoreBlock(root.Find(AmmoPath), Original.AmmoX, Original.AmmoY);
        RestoreBlock(FindDeep(root, ExtraName), Original.ExtraX, Original.ExtraY);
        var popup = FindDeep(root, PopupName);
        if (popup != null) Place(popup, Original.PopupX, Original.PopupY);
        Plugin.L.LogInfo("背包[三卡] 已恢复原版面");
    }

    static void RestoreBlock(Transform t, float x, float y)
    {
        if (t == null) return;
        t.localScale = Vector3.one;
        t.GetComponent<RectTransform>().anchoredPosition = new Vector2(x, y);
    }

    /// <summary>原预制体里的位置（pc_panel_package 与 lay_myth_weapon，离线读出）。</summary>
    static class Original
    {
        public const float Card1X = -592f, Card2X = 14f, ExchangeX = -291f, AmmoX = 337f, AmmoY = -351f, ExtraX = 591f, ExtraY = -352f, PopupX = 588f, PopupY = -331f;
    }
}

public class BagUiTicker : MonoBehaviour
{
    public BagUiTicker(IntPtr ptr) : base(ptr) { }

    float next;

    void Update()
    {
        if (Time.unscaledTime < next) return;
        next = Time.unscaledTime + 0.25f;
        BagUiView.Tick();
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
            BagUiView.Opened(__instance);
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"背包[三卡] 处理失败: {e}");
        }
    }
}
