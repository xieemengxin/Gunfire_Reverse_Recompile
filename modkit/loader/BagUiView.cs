// 背包（Tab）武器页：屏蔽原版武器区 / 弹药区 / 备用武器槽，自绘一张页（数据与版式在 BagUiModel.cs，依据见 modkit/docs/weapon_ui.md）。
// 数据入口（与原版脚本同一条路）：
//   * 装备位 -> 物品：Item.ItemManager.GetItemByPos(pos, heroID)（heroID 缺省 0 = HeroCtrlMgr.HeroID；位 1、2 主武器，3 初始武器，11101..11103 备用武器槽）；
//   * 物品 -> 属性：ItemPropCache.GetPropByItem(ItemID)（NewItemProp：Grade / Att / Trajectory / CrazyEff / DebuffProb / MaxBullet / CurBullet / AttSpeed / ElementType / Quality / Inscription / Enhance）；
//   * 名称与图标：ItemData.GetAvailableWeaponData(SID)（Name / IconID）-> PCWeaponInfoManager.GetSkinIconFromItemObject -> IconData.GetIconData(id).IconPath -> ItemUIFunction.SetImageSpriteByPath；
//   * 铭刻文本：inscriptionData.GetInscriptionData(SID)（Name / Desc / ItemType，种类对照 PCInscriptionDefine）；
//   * 弹药：ItemManager.GetBulletAmount(弹种 SID 4502/4503/4504, out 数量, out 上限)；当前手持位：HeroEquipWeapon.CurPos。
// 每次读数把三把武器的 SID / 等级 / 铭刻条数记一条 "GFDIAG bag-data"（只在内容变化时记）。
// 屏蔽原版：CanvasGroup alpha 0 且不挡射线（不销毁、不停用，原脚本照常跑）。出错一律还原并停手。
using System;
using System.Collections.Generic;
using System.Linq;
using HarmonyLib;
using UnityEngine;
using UnityEngine.UI;
using TMPro;

namespace GFMod.Loader;

static class BagData
{
    static readonly int[] BulletSids = { 4502, 4503, 4504 };
    /// <summary>客户端装备位：位 n（1/2/3）对应 10400 + n（PackageDefine.POS_WEAPON_MAIN_A/B/BAODI = 10401/10402/10403）；服务端 / 脚本节点名里的 1/2/3 是 CODE_POS，不是客户端位。</summary>
    public static int WeaponPos(int n) => 10400 + n;
    public const int SparePosBase = 11100;           // 备用（秘藏）武器槽：装备位 = 11100 + 槽号（PC_Package_MythWeapon_Logic.InitTransform）

    static List<int> HeroKeys()
    {
        var keys = new List<int> { 0 };
        try { var h = HeroCtrlMgr.GetHeroID(); if (h != 0 && !keys.Contains(h)) keys.Add(h); } catch { /* 局外没有 */ }
        return keys;
    }

    /// <summary>按装备位取物品；先用缺省（原版脚本的用法），取不到再试 HeroCtrlMgr.GetHeroID()。</summary>
    public static ItemObject FindItem(int pos, out int heroKey)
    {
        heroKey = 0;
        foreach (var k in HeroKeys())
        {
            try
            {
                var it = Item.ItemManager.GetItemByPos(pos, k);
                if (it != null) { heroKey = k; return it; }
            }
            catch { /* 下一个键 */ }
        }

        return null;
    }

    public static ItemObject FindItem(int pos) => FindItem(pos, out _);

    static string IconPathOf(ItemObject item, int sid)
    {
        try
        {
            var data = Singleton<DataHelper.ItemData>.Instance?.GetAvailableWeaponData(sid);
            if (data == null) return "";
            var icon = item != null ? PCWeaponInfoManager.GetSkinIconFromItemObject(item, data.IconID) : data.IconID;
            return Singleton<DataHelper.IconData>.Instance?.GetIconData(icon)?.IconPath ?? "";
        }
        catch { return ""; }
    }

    static string IconPathOfSid(int sid)
    {
        try
        {
            var data = Singleton<DataHelper.ItemData>.Instance?.GetItemData(sid);
            return data == null ? "" : Singleton<DataHelper.IconData>.Instance?.GetIconData(data.IconID)?.IconPath ?? "";
        }
        catch { return ""; }
    }

    static string NameOfSid(int sid)
    {
        try { return Singleton<DataHelper.ItemData>.Instance?.GetItemData(sid)?.Name ?? ""; }
        catch { return ""; }
    }

    static string KindName(int itemType)
    {
        try
        {
            if (itemType == PCInscriptionDefine.DoubleIns) return "double";
            if (itemType == PCInscriptionDefine.Exclusive) return "exclusive";
            if (itemType == PCInscriptionDefine.Rare) return "rare";
        }
        catch { /* 静态字段读不到就当普通 */ }

        return "normal";
    }

    public static BagCardData ReadWeapon(int pos, bool zh, out int heroKey)
    {
        var card = new BagCardData { Pos = pos };
        heroKey = 0;
        try
        {
            var item = FindItem(WeaponPos(pos), out heroKey);
            if (item == null) return card;
            card.ItemId = item.ItemID;
            card.Sid = item.SID;
            var data = Singleton<DataHelper.ItemData>.Instance?.GetAvailableWeaponData(item.SID);
            card.Name = data?.Name ?? "";
            card.IconPath = IconPathOf(item, item.SID);
            var prop = ItemPropCache.GetPropByItem(item.ItemID);
            if (prop == null) return card;
            card.Grade = prop.Grade;
            card.Element = prop.ElementType;
            card.Quality = prop.Quality;
            card.Att = prop.Att;
            card.CurBullet = prop.CurBullet;
            card.MaxBullet = prop.MaxBullet;
            card.EnhanceCount = prop.Enhance?.Count ?? 0;
            var speed = 0;
            var spd = prop.AttSpeed;
            if (spd != null && spd.Count > 0) speed = spd[0];
            card.Stats = BagPage.StatRows(prop.Att, prop.Trajectory, prop.CrazyEff, prop.DebuffProb, prop.MaxBullet, speed, zh);
            var raw = new List<int>();
            var list = prop.Inscription;
            if (list != null)
                for (var i = 0; i < list.Count; i++) raw.Add(list[i]);
            card.Inscriptions = BagCards.RealInscriptions(raw);
            var etched = Math.Max(0, prop.AddInscriptionTimes);                // 蚀刻（额外铭刻）追加在末尾：按次数标最后几条（启发式，看图确认）
            for (var i = 0; i < card.Inscriptions.Count; i++)
            {
                var sid = card.Inscriptions[i];
                var line = new InsLine { Sid = sid };
                try
                {
                    var d = Singleton<DataHelper.inscriptionData>.Instance?.GetInscriptionData(sid);
                    if (d != null) { line.Name = d.Name ?? ""; line.Desc = d.Desc ?? ""; line.Kind = BagPage.KindOf(KindName(d.ItemType), i >= card.Inscriptions.Count - etched); }
                }
                catch { /* 没有文本就只显示 SID */ }

                card.Lines.Add(line);
            }
        }
        catch (Exception e)
        {
            Plugin.L.LogWarning($"背包[武器页] 读位 {pos} 的武器数据失败: {e.Message}");
        }

        return card;
    }

    public static BagPageData ReadPage(bool zh)
    {
        var page = new BagPageData();
        for (var pos = 1; pos <= 3; pos++)
        {
            page.Cards.Add(ReadWeapon(pos, zh, out var key));
            if (page.Cards[^1].Present) page.HeroKey = key;
        }

        foreach (var sid in BulletSids)
        {
            try
            {
                Item.ItemManager.GetBulletAmount(sid, out var amount, out var max, 0);
                if (amount > 0 || max > 0) page.Ammo.Add(new AmmoEntry { Sid = sid, Amount = amount, Max = max, IconPath = IconPathOfSid(sid), Name = NameOfSid(sid) });
            }
            catch { /* 局外没有 */ }
        }

        for (var slot = 1; slot <= 3; slot++)
        {
            var pos = SparePosBase + slot;
            var it = FindItem(pos);
            page.Spare.Add(new SpareSlot { Slot = slot, Pos = pos, Sid = it?.SID ?? 0, IconPath = it != null ? IconPathOf(it, it.SID) : "" });
        }

        try { var cp = HeroEquipWeapon.CurPos; page.CurrentPos = cp > 10400 ? cp - 10400 : cp; } catch { /* 局外 */ }
        return page;
    }
}

static class BagUiView
{
    const string PageName = "gfmod_bagpage";
    const string ListPath = "lay_package/lay_weapon/list_equip";
    const string AmmoPath = "lay_package/lay_weapon/bullet_section";
    static readonly Color CardBack = new(0.07f, 0.09f, 0.11f, 0.93f);
    static readonly Color Teal = new(0.85f, 0.72f, 0.45f, 1f);            // 原版选中态的金色边框
    static readonly Color RowBack = new(0.13f, 0.14f, 0.15f, 1f);
    static readonly Color HeadBand = new(0.16f, 0.15f, 0.13f, 1f);
    static readonly Color Dim = new(0.68f, 0.66f, 0.60f, 1f);
    static readonly Color Bright = new(0.93f, 0.95f, 0.95f, 1f);

    static UIScript.PC_Package_logic current;
    static string lastSig = "";
    static string lastDiag = "";
    static bool failed;                      // 本次打开出过错：不再重试（面板重新打开时清除）
    static bool dirty;
    static float nextFind;
    static readonly List<(Transform T, string Why)> hidden = new();

    static bool Zh()
    {
        try { return (ClientTables.CurrentLanguageCode() ?? "").EndsWith("CN"); }
        catch { return true; }
    }

    static HashSet<int> InscribableSids()
    {
        var set = new HashSet<int>();
        if (!Plugin.Active) return set;
        foreach (var mod in Plugin.Scan.Mods)
            foreach (var w in mod.Weapons)
                if (w.Inscribable) set.Add(w.Sid);
        return set;
    }

    // ---- 入口 ----

    public static void Opened(UIScript.PC_Package_logic panel)
    {
        current = panel;
        failed = false;
        lastSig = "";
        Refresh(panel, "opened");
    }

    /// <summary>原版脚本的刷新回调之后调用：只打标记，下一次 Tick 重画（此时原版的数据已更新）。</summary>
    public static void MarkDirty() => dirty = true;

    public static void Tick()
    {
        if (Plugin.BagMode == BagUiMode.Off) return;
        try
        {
            if (current == null || !current.gameObject.activeInHierarchy)
            {
                current = null;
                if (Time.unscaledTime < nextFind) return;
                nextFind = Time.unscaledTime + 1f;          // 兜底：错过 OnEnable 时去找活着的背包面板
                var found = UnityEngine.Object.FindObjectOfType<UIScript.PC_Package_logic>();
                if (found == null) return;
                current = found; failed = false; lastSig = "";
            }

            Refresh(current, dirty ? "event" : "poll");
            dirty = false;
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"背包[武器页] 定时刷新失败: {e}");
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

    static readonly HashSet<string> skipLogged = new();

    /// <summary>所有提前返回都走这里：同一原因只记一次。</summary>
    static void Skip(string reason)
    {
        if (skipLogged.Add(reason)) Plugin.L.LogMessage($"GFDIAG bag-page skip reason={reason}");
    }

    static string PathOf(Transform t)
    {
        var p = t.name;
        for (var x = t.parent; x != null; x = x.parent) p = x.name + "/" + p;
        return p;
    }

    static void Refresh(UIScript.PC_Package_logic panel, string why)
    {
        if (failed) { Skip("failed-earlier-this-open"); return; }
        var root = panel.transform;
        var list = root.Find(ListPath);
        if (list == null) { Skip($"node-missing {ListPath} panel={PathOf(root)} children={string.Join(",", Enumerable.Range(0, root.childCount).Select(i => root.GetChild(i).name))}"); Plugin.L.LogWarning($"背包[武器页] 找不到 {ListPath}，保持原版"); failed = true; return; }
        var zh = Zh();
        var data = BagData.ReadPage(zh);
        var sig = data.Signature();
        var diag = data.Diag();
        if (diag != lastDiag)
        {
            lastDiag = diag;
            Plugin.L.LogMessage($"GFDIAG bag-data ({why}) {diag}");
        }

        var use = BagUiPolicy.ShouldUse(Plugin.BagMode, data.Cards.First(c => c.Pos == 3).Sid, InscribableSids());
        var existing = list.parent.Find(PageName);
        if (!use)
        {
            Skip($"policy mode={Plugin.BagMode} slot3={data.Cards.First(c => c.Pos == 3).Sid} (auto needs an inscribable base weapon)");
            if (existing != null) Teardown(list.parent);
            return;
        }

        if (existing != null && sig == lastSig) return;                       // 内容没变，不重画
        try
        {
            Hide(list, root);
            Draw(list.parent, data, zh);
            lastSig = sig;
            var built = list.parent.Find(PageName);
            var br = built != null ? built.GetComponent<RectTransform>().rect.size : Vector2.zero;
            Plugin.L.LogMessage($"GFDIAG bag-page built cards=3 parent={PathOf(list.parent)} size={br.x:0}x{br.y:0} why={why}");
            if (why != "poll") Plugin.L.LogInfo($"背包[武器页] 重画（{why}）：{BagCards.Describe(data.Cards)}");
            ShotService.Request(0.5f, "bag");
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"背包[武器页] 绘制失败，还原原版: {e}");
            failed = true;
            Teardown(list.parent);
        }
    }

    // ---- 屏蔽 / 还原原版 ----

    static void Hide(Transform list, Transform root)
    {
        if (hidden.Count > 0 && hidden.All(h => h.T != null)) return;
        hidden.Clear();
        foreach (var t in new[] { list, root.Find(AmmoPath), FindDeep(root, "extra_weapon_section"), FindDeep(root, "extra_weapon_show") })
        {
            if (t == null) continue;
            var g = t.GetComponent<CanvasGroup>() ?? t.gameObject.AddComponent<CanvasGroup>();
            g.alpha = 0f; g.blocksRaycasts = false; g.interactable = false;
            hidden.Add((t, t.name));
        }

        Plugin.L.LogInfo($"背包[武器页] 已屏蔽原版：{string.Join(",", hidden.Select(h => h.Why))}");
    }

    static void Teardown(Transform parent)
    {
        foreach (var (t, _) in hidden)
        {
            if (t == null) continue;
            var g = t.GetComponent<CanvasGroup>();
            if (g != null) { g.alpha = 1f; g.blocksRaycasts = true; g.interactable = true; }
        }

        hidden.Clear();
        var page = parent != null ? parent.Find(PageName) : null;
        if (page != null) UnityEngine.Object.Destroy(page.gameObject);
        lastSig = "";
    }

    // ---- 绘制 ----

    static string Hex(Color c) => $"{(int)(c.r * 255):X2}{(int)(c.g * 255):X2}{(int)(c.b * 255):X2}";
    static Color C((float R, float G, float B) c) => new(c.R, c.G, c.B, 1f);

    static Vector2 Pos(R r) => new(r.X, r.Y);
    static Vector2 Size(R r) => new(r.W, r.H);

    static TextMeshProUGUI Text(Transform parent, string name, string text, float size, Color color, R r, TextAlignmentOptions align, bool auto = false, float min = 8f)
    {
        var t = UiKit.NewTmp(parent, name, text, size, color, Size(r), Pos(r));
        t.alignment = align;
        t.raycastTarget = false;
        if (auto) { t.enableAutoSizing = true; t.fontSizeMin = min; t.fontSizeMax = size; t.enableWordWrapping = true; t.overflowMode = TextOverflowModes.Truncate; }
        return t;
    }

    static void Draw(Transform weaponLay, BagPageData data, bool zh)
    {
        var old = weaponLay.Find(PageName);
        if (old != null) UnityEngine.Object.DestroyImmediate(old.gameObject);
        var rt = UiKit.NewRect(weaponLay, PageName, new Vector2(100, 100), Vector2.zero);
        rt.anchorMin = Vector2.zero; rt.anchorMax = Vector2.one; rt.offsetMin = Vector2.zero; rt.offsetMax = Vector2.zero;
        rt.SetAsLastSibling();
        var size = rt.rect.size;
        if (size.x < 400f || size.y < 300f) size = new Vector2(1920f, 1080f);
        var lay = PageLayout.Compute(size.x, size.y);
        if (!lay.Valid()) Plugin.L.LogWarning($"背包[武器页] 版式校验未通过：{lay.Describe()}");
        var s = lay.Scale;
        var missing = new List<string>();
        for (var i = 0; i < 3; i++) DrawCard(rt, lay, lay.Cards[i], data.Cards[i], data.CurrentPos == data.Cards[i].Pos, zh, s, missing);
        DrawFooter(rt, lay, data, zh, s, missing);
        Plugin.L.LogInfo($"背包[武器页] 版式 {lay.Describe()}；缺的图标：{(missing.Count == 0 ? "无" : string.Join(",", missing.Distinct()))}");
    }

    static void SetIcon(Transform parent, string name, string path, R r, List<string> missing)
    {
        var img = UiKit.NewImage(parent, name, null, new Color(1, 1, 1, path.Length > 0 ? 1f : 0.15f), Size(r), Pos(r));
        if (path.Length == 0) { missing.Add(name); return; }
        try { UIFunction.ItemUIFunction.SetImageSpriteByPath(img, path); }
        catch (Exception) { missing.Add(name); }
    }

    static void DrawCard(Transform page, PageLayout lay, CardRects cr, BagCardData c, bool held, bool zh, float s, List<string> missing)
    {
        var card = UiKit.NewRect(page, "card" + c.Pos, new Vector2(cr.Card.W, cr.Card.H), Pos(cr.Card));
        UiKit.NewImage(card, "edge", null, held ? Teal : new Color(0.2f, 0.24f, 0.26f, 1f), new Vector2(cr.Card.W + 4f, cr.Card.H + 4f), Vector2.zero);
        UiKit.NewImage(card, "back", null, CardBack, new Vector2(cr.Card.W, cr.Card.H), Vector2.zero);
        var rel = new Func<R, R>(r => new R(r.X - cr.Card.X, r.Y - cr.Card.Y, r.W, r.H));
        UiKit.NewImage(card, "band", null, HeadBand, new Vector2(cr.Card.W, cr.Head.H + 14f * s), new Vector2(0, cr.Card.Top - cr.Card.Y - (cr.Head.H + 14f * s) / 2f));
        Text(card, "head", $"{c.Pos}  {BagPage.SlotName(c.Pos, zh)}" + (held ? (zh ? "   [手持]" : "   [held]") : ""), 22f * s, held ? Teal : Dim, rel(cr.Head), TextAlignmentOptions.Left);
        if (!c.Present)
        {
            Text(card, "empty", zh ? "空" : "Empty", 40f * s, Dim, rel(cr.Card), TextAlignmentOptions.Center);
            return;
        }

        SetIcon(card, "icon", c.IconPath, rel(cr.Icon), missing);
        var q = C(BagPage.QualityColor(c.Quality));
        var el = BagPage.ElementOf(c.Element);
        var title = rel(cr.Title);
        Text(card, "name", string.IsNullOrEmpty(c.Name) ? $"#{c.Sid}" : c.Name, 28f * s, q, new R(title.X, title.Y + title.H * 0.28f, title.W, title.H * 0.42f), TextAlignmentOptions.Left, true, 12f * s);
        var grade = (zh ? "等级 " : "Lv.") + c.Grade + (c.EnhanceCount > 0 ? (zh ? $"  强化×{c.EnhanceCount}" : $"  +{c.EnhanceCount}") : "");
        Text(card, "grade", $"{grade}    <color=#{Hex(C(BagPage.ElementColor(el)))}>{BagPage.ElementName(el, zh)}</color>", 22f * s, Bright, new R(title.X, title.Y - title.H * 0.22f, title.W, title.H * 0.4f), TextAlignmentOptions.Left);
        var st = rel(cr.Stats);
        var rowH = st.H / 5f;
        for (var i = 0; i < c.Stats.Count && i < 5; i++)
        {
            var y = st.Top - rowH * (i + 0.5f);
            UiKit.NewImage(card, "srow" + i, null, RowBack, new Vector2(st.W, rowH - 4f * s), new Vector2(st.X, y));
            Text(card, "sl" + i, c.Stats[i].Label, 20f * s, Dim, new R(st.Left + st.W * 0.27f, y, st.W * 0.5f, rowH), TextAlignmentOptions.Left);
            Text(card, "sv" + i, c.Stats[i].Value, 20f * s, Bright, new R(st.Right - st.W * 0.27f, y, st.W * 0.5f, rowH), TextAlignmentOptions.Right);
        }

        var area = rel(cr.Inscriptions);
        if (c.Lines.Count == 0)
        {
            Text(card, "ins_none", zh ? "（没有铭刻）" : "(no inscriptions)", 20f * s, Dim, new R(area.X, area.Top - 20f * s, area.W, 36f * s), TextAlignmentOptions.Center);
            return;
        }

        var (rowHeight, fontMax, shown) = lay.InscriptionRows(c.Lines.Count, area.H);
        for (var i = 0; i < shown; i++)
        {
            var l = c.Lines[i];
            var y = area.Top - rowHeight * (i + 0.5f);
            var col = C(BagPage.KindColor(l.Kind));
            UiKit.NewImage(card, "bar" + i, null, col, new Vector2(8f * s, 8f * s), new Vector2(area.Left + 6f * s, area.Top - rowHeight * i - 14f * s), 45f);
            var name = l.Name.Length > 0 ? l.Name : $"#{l.Sid}";
            var tag = l.Kind == InsKind.Gemini ? (zh ? " [双子]" : " [Twin]") : l.Kind == InsKind.Etch ? (zh ? " [蚀刻]" : " [Etched]") : "";
            var desc = l.Desc.Length > 0 ? $"\n<color=#{Hex(Dim)}>{l.Desc}</color>" : "";
            Text(card, "ins" + i, $"<color=#{Hex(col)}>{name}{tag}</color>{desc}", fontMax, Bright, new R(area.X + 12f * s, y, area.W - 24f * s, rowHeight - 4f * s), TextAlignmentOptions.TopLeft, true, 8f * s);
        }

        if (shown < c.Lines.Count)
            Text(card, "more", $"+{c.Lines.Count - shown}", 18f * s, Dim, new R(area.Right - 24f * s, area.Bottom + 12f * s, 48f * s, 24f * s), TextAlignmentOptions.Right);
        if (c.Pos <= 2) DrawSwap(card, rel(cr.Head), s, zh);
    }

    /// <summary>一、二号位卡头上的"换位"小按钮：透传给原版的换枪按钮（list_equip/weapon_exchang）。</summary>
    static void DrawSwap(Transform card, R head, float s, bool zh)
    {
        var size = new Vector2(78f * s, 28f * s);
        var img = UiKit.NewImage(card, "swap", null, new Color(0.2f, 0.45f, 0.42f, 1f), size, new Vector2(head.Right - size.x / 2f, head.Y));
        img.raycastTarget = true;
        var label = UiKit.NewTmp(img.transform, "label", zh ? "换位 1↔2" : "Swap", 16f * s, Bright, size, Vector2.zero);
        label.raycastTarget = false;
        var b = img.gameObject.AddComponent<Button>();
        b.onClick.AddListener((UnityEngine.Events.UnityAction)(() => InvokeOriginal("weapon_exchang")));
    }

    static void InvokeOriginal(string nodeName)
    {
        try
        {
            if (current == null) return;
            var node = FindDeep(current.transform, nodeName);
            var btn = node != null ? node.GetComponent<Button>() : null;
            Plugin.L.LogInfo($"背包[武器页] 透传原版按钮 {nodeName}：{(btn != null ? "已触发 onClick" : "没找到按钮")}");
            btn?.onClick.Invoke();
            dirty = true;
        }
        catch (Exception e) { Plugin.L.LogError($"背包[武器页] 透传 {nodeName} 失败: {e.Message}"); }
    }

    static Color AmmoColor(int sid) => sid == 4502 ? new Color(0.45f, 1f, 0.45f) : sid == 4503 ? new Color(0.3f, 0.85f, 1f) : new Color(0.95f, 0.8f, 0.25f);

    static void DrawFooter(Transform page, PageLayout lay, BagPageData data, bool zh, float s, List<string> missing)
    {
        var cell = Math.Min(lay.Footer.H - 14f * s, 56f * s);
        // 左：弹药（紧凑一行）；中间留空给原版的"灵气连接"按钮；右：备用武器槽
        var a = lay.Ammo;
        var ammoBar = UiKit.NewRect(page, "ammo", new Vector2(a.W, a.H), Pos(a));
        UiKit.NewImage(ammoBar, "back", null, CardBack, new Vector2(a.W, a.H), Vector2.zero);
        var x = -a.W / 2f + 10f * s;
        Text(ammoBar, "ammo_t", zh ? "弹药" : "Ammo", 20f * s, Dim, new R(x + 24f * s, 0, 48f * s, a.H), TextAlignmentOptions.Left);
        x += 54f * s;
        var perW = (a.W - (x + a.W / 2f) - 6f * s) / Math.Max(1, data.Ammo.Count);
        foreach (var am in data.Ammo)
        {
            var col = AmmoColor(am.Sid);
            SetIcon(ammoBar, "ammo_i" + am.Sid, am.IconPath, new R(x + cell / 2f, 0, cell * 0.8f, cell * 0.8f), missing);
            Text(ammoBar, "ammo_name" + am.Sid, am.Name.Length > 0 ? am.Name : $"#{am.Sid}", 15f * s, col, new R(x + cell + (perW - cell) / 2f, a.H * 0.2f, perW - cell, a.H * 0.4f), TextAlignmentOptions.Left, true, 8f * s);
            Text(ammoBar, "ammo_n" + am.Sid, $"{am.Amount}/{am.Max}", 20f * s, Bright, new R(x + cell + (perW - cell) / 2f, -a.H * 0.2f, perW - cell, a.H * 0.4f), TextAlignmentOptions.Left, true, 8f * s);
            x += perW;
        }

        var sp = lay.Spare;
        var spBar = UiKit.NewRect(page, "spare", new Vector2(sp.W, sp.H), Pos(sp));
        UiKit.NewImage(spBar, "back", null, CardBack, new Vector2(sp.W, sp.H), Vector2.zero);
        Text(spBar, "spare_t", zh ? "备用武器" : "Spare", 20f * s, Dim, new R(-sp.W / 2f + 60f * s, 0, 110f * s, sp.H), TextAlignmentOptions.Left);
        var sx = -sp.W / 2f + 130f * s;
        foreach (var sl in data.Spare)
        {
            var r = new R(sx + cell / 2f, 0, cell, cell);
            UiKit.NewImage(spBar, "spare_edge" + sl.Slot, null, Teal, new Vector2(cell + 3f * s, cell + 3f * s), Pos(r));
            UiKit.NewImage(spBar, "spare_bg" + sl.Slot, null, new Color(0.08f, 0.09f, 0.1f, 1f), Size(r), Pos(r));
            if (sl.Present) SetIcon(spBar, "spare_i" + sl.Slot, sl.IconPath, new R(r.X, r.Y, cell * 0.9f, cell * 0.9f), missing);
            var btnImg = UiKit.NewImage(spBar, "spare_b" + sl.Slot, null, new Color(1, 1, 1, 0.001f), Size(r), Pos(r));
            if (sl.Present)
            {
                btnImg.raycastTarget = true;
                var slot = sl.Slot;
                btnImg.gameObject.AddComponent<Button>().onClick.AddListener((UnityEngine.Events.UnityAction)(() => ClickSpare(slot)));
            }

            sx += cell + 12f * s;
        }
    }

    /// <summary>点备用武器槽 = 与原版同一个操作（交换到手持位）：透传给原版槽位按钮 extra_weapon_section/槽号。</summary>
    static void ClickSpare(int slot)
    {
        try
        {
            if (current == null) return;
            var section = FindDeep(current.transform, "extra_weapon_section");
            var node = section != null ? section.Find(slot.ToString()) : null;
            var btn = node != null ? node.GetComponent<Button>() : null;
            Plugin.L.LogInfo($"背包[武器页] 透传备用武器槽 {slot}：{(btn != null ? "已触发 onClick" : "没找到按钮")}");
            btn?.onClick.Invoke();
            dirty = true;
        }
        catch (Exception e) { Plugin.L.LogError($"背包[武器页] 透传备用槽失败: {e.Message}"); }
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
        try { BagUiView.Opened(__instance); }
        catch (Exception e) { Plugin.L.LogError($"背包[武器页] 处理失败: {e}"); }
    }
}

// 原版脚本的刷新回调：数据变化（换枪、捡枪、铭刻、弹药、备用槽）时打标记，由 Ticker 在下一帧重画。
[HarmonyPatch(typeof(UIScript.PCPackageWeaponHead_Logic), "RefreshByItemData", new[] { typeof(Il2CppInterop.Runtime.InteropTypes.Arrays.Il2CppReferenceArray<Il2CppSystem.Object>) })]   // 有重载，必须写参数类型
static class BagUiWeaponEventPatch { static void Postfix() => BagUiView.MarkDirty(); }

[HarmonyPatch(typeof(UIScript.PackageBulletInfo_Logic), "RefreshByItemData", new[] { typeof(Il2CppInterop.Runtime.InteropTypes.Arrays.Il2CppReferenceArray<Il2CppSystem.Object>) })]   // 有重载，必须写参数类型
static class BagUiBulletEventPatch { static void Postfix() => BagUiView.MarkDirty(); }

[HarmonyPatch(typeof(UIScript.PC_Package_MythWeapon_Logic), "RefreshWeapon", new[] { typeof(Il2CppInterop.Runtime.InteropTypes.Arrays.Il2CppReferenceArray<Il2CppSystem.Object>) })]   // 有重载，必须写参数类型
static class BagUiMythEventPatch { static void Postfix() => BagUiView.MarkDirty(); }
