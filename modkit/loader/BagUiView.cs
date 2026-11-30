// 背包（Tab）武器页：用原版控件重新排版（版式计算在 BagUiModel.cs，依据见 modkit/docs/weapon_ui.md）——
//   三张原版主武器卡（PCPackageWeaponHead_Logic）并排：位 1、2 用原版实例，位 3 用克隆的第三张（标题换成原版短卡上的"初始武器"）；
//   原版短卡 PCPackageBaseWeapon_Logic 用 CanvasGroup 屏蔽（不销毁）；弹药块与备用武器块原样缩小放到底部左右两角，中间留给"灵气连接"按钮。
//   全部由原脚本继续驱动，我们只改位置与缩放，并在每次刷新后重新核对。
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

    /// <summary>武器的图标路径（皮肤图标优先）与名字：形态内切枪的提示复用（ModCrosshair.ShowWeapon）。</summary>
    public static string WeaponIconPath(ItemObject item, int sid) => IconPathOf(item, sid);

    public static string WeaponName(int sid)
    {
        try { return Singleton<DataHelper.ItemData>.Instance?.GetAvailableWeaponData(sid)?.Name ?? NameOfSid(sid); }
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
    const string ListPath = "lay_package/lay_weapon/list_equip";
    const string AmmoPath = "lay_package/lay_weapon/bullet_section";
    const string TitlePath = "BackGround/title_info/img_title/txt";

    static UIScript.PC_Package_logic current;
    static GameObject clone;
    static GameObject cloneOwner;
    static string lastDiag = "";
    static string lastLayout = "";
    static bool failed;                      // 本次打开出过错：不再重试（面板重新打开时清除）
    static bool dirty;
    static float nextFind;
    static bool navDone;
    static readonly HashSet<string> skipLogged = new();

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

    /// <summary>被克隆的第 3 张卡（只有它走克隆卡专用的补丁分支：不能丢弃）。</summary>
    public static bool IsThirdClone(Component c) => c != null && c.gameObject.name == "3" && c.gameObject == clone;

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

    // ---- 入口 ----

    public static void Opened(UIScript.PC_Package_logic panel)
    {
        current = panel;
        failed = false;
        navDone = false;
        lastLayout = "";
        Refresh(panel, "opened");
    }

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
                current = found; failed = false; navDone = false; lastLayout = "";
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

    static void Refresh(UIScript.PC_Package_logic panel, string why)
    {
        if (failed) { Skip("failed-earlier-this-open"); return; }
        var root = panel.transform;
        var list = root.Find(ListPath);
        if (list == null)
        {
            Skip($"node-missing {ListPath} panel={PathOf(root)} children={string.Join(",", Enumerable.Range(0, root.childCount).Select(i => root.GetChild(i).name))}");
            failed = true;
            return;
        }

        var zh = Zh();
        var data = BagData.ReadPage(zh);
        var diag = data.Diag();
        if (diag != lastDiag)
        {
            lastDiag = diag;
            Plugin.L.LogMessage($"GFDIAG bag-data ({why}) {diag}");
        }

        var slot3 = data.Cards.First(c => c.Pos == 3).Sid;
        if (!BagUiPolicy.ShouldUse(Plugin.BagMode, slot3, InscribableSids()))
        {
            Skip($"policy mode={Plugin.BagMode} slot3={slot3} (auto needs an inscribable base weapon)");
            Restore(root, list);
            return;
        }

        Transform card1 = null, card2 = null, oldBase = null;
        for (var i = 0; i < list.childCount; i++)
        {
            var c = list.GetChild(i);
            if (c.name == "1" && c.GetComponent<UIScript.PCPackageWeaponHead_Logic>() != null) card1 = c;
            if (c.name == "2" && c.GetComponent<UIScript.PCPackageWeaponHead_Logic>() != null) card2 = c;
            if (c.name == "3" && c.GetComponent<UIScript.PCPackageBaseWeapon_Logic>() != null) oldBase = c;
        }

        if (card1 == null || card2 == null || oldBase == null)
        {
            Skip($"cards-missing card1={card1 != null} card2={card2 != null} oldBase={oldBase != null} list_children={string.Join(",", Enumerable.Range(0, list.childCount).Select(i => list.GetChild(i).name))}");
            failed = true;
            return;
        }

        try
        {
            var made = false;
            if (clone == null || cloneOwner != panel.gameObject || clone.transform.parent != list)
            {
                if (clone != null) UnityEngine.Object.Destroy(clone);
                clone = MakeThirdCard(list, card2);
                cloneOwner = panel.gameObject;
                navDone = false;
                made = true;
            }

            Suppress(oldBase, true);
            SetTitle(clone.transform, oldBase);
            HideAmmoLabel(clone.transform);
            var layoutText = Arrange(root, list, card1, card2, clone.transform, why, made);
            if (!navDone) { LinkNavigation(card1, card2, clone.transform); navDone = true; }
            if (layoutText != lastLayout)
            {
                lastLayout = layoutText;
                Plugin.L.LogMessage($"GFDIAG bag-page built cards=3 parent={PathOf(list)} why={why} {layoutText}");
                ShotService.Request(0.5f, "bag");
                ShotService.Request(1.5f, "bag");           // 页签有淡入动画，0.5 秒时可能还没显示完
            }
        }
        catch (Exception e)
        {
            Plugin.L.LogError($"背包[武器页] 排版失败，还原原版: {e}");
            failed = true;
            try { if (clone != null) UnityEngine.Object.Destroy(clone); } catch { /* 已销毁 */ }
            clone = null;
            Restore(root, list);
        }
    }

    // ---- 克隆第 3 张卡 ----

    /// <summary>
    /// PCPackageWeaponHead_Logic.Awake 用 int.Parse(节点名) 取位置：1/2/3 -> 装备位 10401/10402/10403（反编译确认，3 是明确支持的），
    /// 但位置为 3 时 Awake 不去取 m_WeaponInfo / m_NoInfo / m_Weaponlogo / m_WeaponName / btn（只给 1、2 取），setCurWeapon 里会对它们 SetActive / 设 enabled 而空引用。
    /// 所以：先放进未激活的临时父节点、改名 3、用反射把这几个字段补上，再挂回激活（此时 Awake / OnEnable 才跑）。
    /// </summary>
    static GameObject MakeThirdCard(Transform list, Transform card2)
    {
        var holder = new GameObject("gfmod_bag_hold");
        try
        {
            holder.SetActive(false);
            holder.transform.SetParent(list, false);
            var copy = UnityEngine.Object.Instantiate(card2.gameObject, holder.transform);
            copy.name = "3";
            var comp = copy.GetComponent<UIScript.PCPackageWeaponHead_Logic>();
            var t = copy.transform;
            var bg = t.Find("BackGround");
            var noInfo = t.Find("HasNull");
            var logo = t.Find("BackGround/base_info/bg_logo/icon_logo")?.GetComponent<Image>();
            var nameText = t.Find("BackGround/lay_packageinfo/txt_weaponname")?.GetComponent<TextMeshProUGUI>();
            var btn = copy.GetComponent<M1Button>();
            var problems = new List<string>();
            Set(comp, "m_WeaponInfo", bg != null ? bg.gameObject : null, problems);
            Set(comp, "m_NoInfo", noInfo != null ? noInfo.gameObject : null, problems);
            Set(comp, "m_Weaponlogo", logo, problems);
            Set(comp, "m_WeaponName", nameText, problems);
            Set(comp, "btn", btn, problems);
            if (problems.Count > 0) throw new InvalidOperationException("克隆卡字段补不上：" + string.Join("; ", problems));
            clone = copy;                                  // 先记下：激活时的 OnEnable -> RefreshInscription 的补丁要认得它
            copy.transform.SetParent(list, false);
            copy.SetActive(true);
            Plugin.L.LogInfo("背包[武器页] 新建第 3 张卡（克隆二号位卡，名 3 -> 装备位 10403；已补 m_WeaponInfo/m_NoInfo/m_Weaponlogo/m_WeaponName/btn）");
            return copy;
        }
        finally
        {
            UnityEngine.Object.Destroy(holder);
        }
    }

    static void Set(object target, string prop, object value, List<string> problems)
    {
        try
        {
            if (value == null) { problems.Add(prop + "=节点没找到"); return; }
            var p = target.GetType().GetProperty(prop, System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.Public | System.Reflection.BindingFlags.NonPublic);
            if (p == null) { problems.Add(prop + "=属性不存在"); return; }
            p.SetValue(target, value);
        }
        catch (Exception e) { problems.Add(prop + "=" + (e.InnerException?.Message ?? e.Message)); }
    }

    /// <summary>克隆卡的标题（"武器 II"）换成原版短卡上的"初始武器"（同字体同花纹，只换文字）；取不到就用固定文字。</summary>
    static void SetTitle(Transform cloneCard, Transform oldBase)
    {
        var t = cloneCard.Find(TitlePath)?.GetComponent<TextMeshProUGUI>();
        if (t == null) { Skip("clone-title-node-missing"); return; }
        var src = oldBase.Find(TitlePath)?.GetComponent<TextMeshProUGUI>();
        var text = src != null && !string.IsNullOrEmpty(src.text) ? src.text : (Zh() ? "初始武器" : "Starter");
        if (t.text != text) t.text = text;
    }

    /// <summary>手柄 / 键盘导航：DYSelect 有显式邻居（AutoSetLeft/Right），按 1 -> 2 -> 3 连起来。</summary>
    static void LinkNavigation(Transform c1, Transform c2, Transform c3)
    {
        var a = c1.GetComponent<DYControl.DYSelect>(); var b = c2.GetComponent<DYControl.DYSelect>(); var c = c3.GetComponent<DYControl.DYSelect>();
        if (a == null || b == null || c == null) { Skip($"nav-DYSelect-missing 1={a != null} 2={b != null} 3={c != null}"); return; }
        a.AutoSetRight(b); b.AutoSetLeft(a); b.AutoSetRight(c); c.AutoSetLeft(b);
        Plugin.L.LogInfo("背包[武器页] 导航已连接：1 <-> 2 <-> 3");
    }

    // ---- 补齐原脚本对位 3 跳过的刷新 ----

    /// <summary>初始武器备弹无限，原版短卡不显示弹种：隐藏克隆卡图标下方的弹种标签（Layer_iteminfo/Layer_bullettype，含弹种小图标与名称）。</summary>
    static void HideAmmoLabel(Transform card)
    {
        var l = card.Find("BackGround/base_info/Layer_iteminfo/Layer_bullettype");
        if (l == null) l = FindDeep(card, "Layer_bullettype");
        if (l != null && l.gameObject.activeSelf) l.gameObject.SetActive(false);
    }

    static bool filling;
    static string lastThird = "";

    /// <summary>
    /// 反编译 RefreshInscription：对所有位都调 ShowDetailedInfo（属性行），但只有 m_SelfPos != 3 才调 ShowInfo（名称 / 图标 / 序号徽标）、ShowInscription（铭刻列表）并写弹匣文字
    /// （位 3 原本由另一个类 PCPackageBaseWeapon_Logic 负责）。所以克隆卡在每次 RefreshInscription 之后由我们补这三步，参数与原版 1、2 位的调用一致：
    /// ShowInfo(SID, null, null, null, ItemID)；ShowInscription(ItemID, PCPopDefine.m_Package, false, false, false, "PCPackageWeaponHead_Logic")；弹匣 "当前-上限"。
    /// 铭刻行由原卡自己的铭刻条目模板实例化，样式与位 1 一致；"使用中"由原 SetCurUse 按 CurPos == 10403 显示，不用补。
    /// </summary>
    public static void FillThird(UIScript.PCPackageWeaponHead_Logic inst)
    {
        if (filling) return;
        filling = true;
        try
        {
            var item = BagData.FindItem(BagData.WeaponPos(3));
            if (item == null) return;
            inst.ShowInfo(item.SID, (WarShopObject)null, (NewItemProp)null, (MythWeaponObj)null, item.ItemID);
            inst.ShowInscription(item.ItemID, PCPopDefine.m_Package, false, false, false, "PCPackageWeaponHead_Logic");
            var prop = ItemPropCache.GetPropByItem(item.ItemID);
            var t = inst.transform;
            var bullet = t.Find("BackGround/title_info/bullet_type/txt_bulletnum")?.GetComponent<TextMeshProUGUI>();
            if (bullet != null && prop != null) bullet.text = $"{prop.CurBullet}-{prop.MaxBullet}";
            HideAmmoLabel(t);
            var badge = t.Find("BackGround/lay_packageinfo/bg_weaponnum/txt_weaponnum")?.GetComponent<TextMeshProUGUI>();
            if (badge != null && badge.text != "3") badge.text = "3";
            var name = inst.m_WeaponName != null ? inst.m_WeaponName.text : "<null>";
            var level = inst.m_Level != null ? inst.m_Level.text : "<null>";
            var ins = inst.m_InscriptionList != null ? inst.m_InscriptionList.childCount : -1;
            var icon = inst.m_Weaponlogo != null && inst.m_Weaponlogo.sprite != null ? inst.m_Weaponlogo.sprite.name : "<none>";
            var line = $"sid={item.SID} item={item.ItemID} name='{name}' badge='{badge?.text}' level='{level}' insChildren={ins} icon={icon} bullet='{bullet?.text}'";
            if (line != lastThird)
            {
                lastThird = line;
                Plugin.L.LogMessage($"GFDIAG bag-page third-card {line}");
            }
        }
        catch (Exception e) { Plugin.L.LogError($"背包[武器页] 补第 3 张卡失败: {e}"); }
        finally { filling = false; }
    }

    // ---- 屏蔽 / 排版 ----

    static void Suppress(Transform card, bool hide)
    {
        var group = card.GetComponent<CanvasGroup>();
        if (group == null)
        {
            if (!hide) return;
            group = card.gameObject.AddComponent<CanvasGroup>();
        }

        group.alpha = hide ? 0f : 1f;
        group.blocksRaycasts = !hide;                       // 不再写 interactable：CanvasGroup.set_interactable 在游戏里被裁掉了；blocksRaycasts 已挡住点击
    }

    static void SetPos(Transform t, float x, float y, float scale)
    {
        if (t == null) return;
        var rt = t.GetComponent<RectTransform>();
        var p = new Vector2(x, y);
        if ((rt.anchoredPosition - p).sqrMagnitude > 0.25f) rt.anchoredPosition = p;
        var sc = new Vector3(scale, scale, 1f);
        if ((t.localScale - sc).sqrMagnitude > 1e-6f) t.localScale = sc;
    }

    static string Arrange(Transform root, Transform list, Transform c1, Transform c2, Transform c3, string why, bool made)
    {
        var size = list.GetComponent<RectTransform>().rect.size;
        if (size.x < 400f || size.y < 300f) size = new Vector2(1920f, 1080f);
        var ammo = root.Find(AmmoPath);
        var spare = FindDeep(root, "extra_weapon_section");
        var popup = FindDeep(root, "extra_weapon_show");
        if (ammo == null) Skip("ammo-node-missing " + AmmoPath);
        if (spare == null) Skip("extra_weapon_section-missing");
        BagBlock Block(Transform t, string name, float w, float h, float extraTop)
        {
            if (t == null) return new BagBlock(name, w, h, 0f, 0f);
            var rt = t.GetComponent<RectTransform>();
            var r = rt.rect.size;
            if (r.x < 10f || r.y < 10f) r = new Vector2(w, h);
            return new BagBlock(name, r.x, r.y + extraTop, rt.pivot.x, rt.pivot.y);
        }

        // 弹药块的"弹药"标题骑在节点上沿外面（Img_title 中心在节点上沿内 4 处、高 35），可见范围向上多 25
        var lay = BagArrange.Compute(size.x, size.y, Block(ammo, "ammo", 513f, 233f, 25f), Block(spare, "spare", 486f, 175f, 0f));
        if (!lay.Valid()) Skip($"layout-invalid {lay.Describe()}");
        var cs = lay.CardScale;
        SetPos(c1, lay.CardX[0], lay.CardTop, cs);
        SetPos(c2, lay.CardX[1], lay.CardTop, cs);
        SetPos(c3, lay.CardX[2], lay.CardTop, cs);
        SetPos(list.Find("weapon_exchang"), lay.ExchangeX, lay.ExchangeY, cs);
        SetPos(list.Find("tips_1"), lay.CardX[0], lay.CardTop - 707f * cs, cs);
        SetPos(list.Find("tips_2"), lay.CardX[1], lay.CardTop - 707f * cs, cs);
        SetPos(ammo, lay.Ammo.X, lay.Ammo.Y, lay.Ammo.Scale);
        SetPos(spare, lay.Spare.X, lay.Spare.Y, lay.Spare.Scale);
        if (popup != null) PlacePopup(popup, lay);
        return lay.Describe();
    }

    static string lastMyth = "";

    /// <summary>
    /// 备用武器悬浮详情 extra_weapon_show 的显隐是原脚本用位置控制的（IDA 反编译：InitMythWeapon / OnExitMythWeapon 把它的 localPosition 设为 (10000, 10000, 0)，
    /// OnEnterMythWeapon 悬停时才移到槽旁；节点本身一直是激活的）。所以只有它被原脚本移进屏幕（|位置| < 5000）时才调整位置使其落在槽上方；
    /// 在屏幕外（隐藏）时一律不碰——上一版每 0.25 秒把它拉到槽上方，等于把隐藏的占位详情显示了出来。
    /// </summary>
    static void PlacePopup(Transform popup, BagArrange lay)
    {
        var pr = popup.GetComponent<RectTransform>();
        var cur = pr.anchoredPosition;
        var shown = Math.Abs(cur.x) < 5000f && Math.Abs(cur.y) < 5000f;
        var by = "orig";
        if (shown)
        {
            var pp = new Vector2(lay.Popup.X, lay.Popup.Y);
            if ((cur - pp).sqrMagnitude > 0.25f) { pr.anchoredPosition = pp; by = "gfmod-moved"; cur = pp; }
        }

        var state = $"{popup.gameObject.activeSelf}/{(shown ? "shown" : "hidden")}/{by}";
        if (state != lastMyth)
        {
            lastMyth = state;
            Plugin.L.LogMessage($"GFDIAG bag-page mythshow active={popup.gameObject.activeSelf} pos=({cur.x:0},{cur.y:0}) by={by}");
        }
    }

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
        var y = 315f;
        SetPos(list.Find("1"), -592f, y, 1f);
        SetPos(list.Find("2"), 14f, y, 1f);
        SetPos(list.Find("weapon_exchang"), -291f, 15f, 1f);
        SetPos(list.Find("tips_1"), -592f, -392f, 1f);
        SetPos(list.Find("tips_2"), 14f, -392f, 1f);
        SetPos(root.Find(AmmoPath), 337f, -351f, 1f);
        SetPos(FindDeep(root, "extra_weapon_section"), 591f, -352f, 1f);
        // 悬浮详情不动：它在原版里平时在 (10000, 10000)（屏幕外），悬停时由原脚本移进来
        lastLayout = "";
        Plugin.L.LogInfo("背包[武器页] 已恢复原版面");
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

// 原版脚本的刷新回调：数据变化时打标记，由 Ticker 重新核对版式
[HarmonyPatch(typeof(UIScript.PCPackageWeaponHead_Logic), "RefreshByItemData", new[] { typeof(Il2CppInterop.Runtime.InteropTypes.Arrays.Il2CppReferenceArray<Il2CppSystem.Object>) })]
static class BagUiWeaponEventPatch { static void Postfix() => BagUiView.MarkDirty(); }

[HarmonyPatch(typeof(UIScript.PackageBulletInfo_Logic), "RefreshByItemData", new[] { typeof(Il2CppInterop.Runtime.InteropTypes.Arrays.Il2CppReferenceArray<Il2CppSystem.Object>) })]
static class BagUiBulletEventPatch { static void Postfix() => BagUiView.MarkDirty(); }

[HarmonyPatch(typeof(UIScript.PC_Package_MythWeapon_Logic), "RefreshWeapon", new[] { typeof(Il2CppInterop.Runtime.InteropTypes.Arrays.Il2CppReferenceArray<Il2CppSystem.Object>) })]
static class BagUiMythEventPatch { static void Postfix() => BagUiView.MarkDirty(); }

[HarmonyPatch(typeof(UIScript.PCPackageWeaponHead_Logic), "RefreshInscription")]
static class BagUiThirdFill { static void Postfix(UIScript.PCPackageWeaponHead_Logic __instance) { if (BagUiView.IsThirdClone(__instance)) BagUiView.FillThird(__instance); } }

// 克隆的第 3 张卡（初始武器）不能丢弃：原版卡悬停时注册"长按丢弃"（OnEnterInfo -> SetRemoveState / DeleteItem），按下发 C2GSItemContainerOp。
// 初始武器不可丢（逻辑层 CFundamentalWeapon.ValidDrop 为 0），客户端这里直接不注册、不发包，也就不会出现丢弃提示。一、二号位卡不受影响。
[HarmonyPatch(typeof(UIScript.PCPackageWeaponHead_Logic), "OnEnterInfo")]
static class BagUiNoDiscardEnter { static bool Prefix(UIScript.PCPackageWeaponHead_Logic __instance) => !BagUiView.IsThirdClone(__instance); }

[HarmonyPatch(typeof(UIScript.PCPackageWeaponHead_Logic), "DeleteItem")]
static class BagUiNoDiscardItem { static bool Prefix(UIScript.PCPackageWeaponHead_Logic __instance) => !BagUiView.IsThirdClone(__instance); }

[HarmonyPatch(typeof(UIScript.PCPackageWeaponHead_Logic), "SetRemoveState")]
static class BagUiNoDiscardState { static bool Prefix(UIScript.PCPackageWeaponHead_Logic __instance) => !BagUiView.IsThirdClone(__instance); }
