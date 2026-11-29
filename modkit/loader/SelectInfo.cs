// 选人界面（UIScript.PCCharaterPanel_Logic）选中从零英雄时的信息区。SelectCallBack -> SelectHero(sid)：…SetHeroInfo(sid) -> CurSelectHeroSID = sid ->
// SetElementalLay -> 左上角名字（heroTranslateNameTxt = herodata.Name）。SetHeroInfo 里任何一步抛异常，后面的都不做，界面停在上一个英雄。
// SetHeroInfo（0x180c93a30）：HeroBrief -> SetLevelAni（下方五格 = 英雄专属升华，见 HeroScratch.InjectSublimeRows）-> E / Q 技能图标（careerpfdata / throwdata -> icondata）
// -> DataMgr.GetHeroSkillDesc（说明）-> SetSkillDesc(E, CoolingTime) -> SetSkillDesc(Q, MaxCnt) -> Q 说明。
// SetSkillDesc（0x180c948a0；背包技能页 PC_SkillInfo_Logic.SetSkillDesc 0x180ab3e60 逐行相同）：MaxCnt 这一支取 ItemData.GetItemData(CommonProp[0].BulletType).MaxCnt
// ——原版 Q 位是投掷物，BulletType = 它的弹药物品（throwdata 里都是 4508），数量来自那个物品；结果为 null 直接空引用（实机：选中 540 每次都在这里 NRE）。
// mod 的 @skill 没有弹药物品，数量就是它自己的充能格数（@skill charges = MaxCover）：我们补的行在 MaxCnt 这一支由这里写数量与名字，其它（冷却那一支、游戏自己的行）照旧。
// 诊断：GFDIAG hero-scratch select-info ok / exception=…（选中从零英雄后 SetHeroInfo 是否走完）。
using System;
using HarmonyLib;

namespace GFMod.Loader;

static class SelectInfo
{
    /// <summary>两个 SetSkillDesc 共用：是我们补的 @skill 行、且显示的是数量（MaxCnt）时，数量 = 充能格数、名字 = 行的 Name，返回 false 跳过原版。</summary>
    public static bool SkillDesc(DataHelper.attackdataclass attackData, int attrType, TMPro.TextMeshProUGUI skillName, TMPro.TextMeshProUGUI skillNum, string where)
    {
        try
        {
            var row = ModSkills.OwnSkill(attackData);
            if (row == null || attrType != HeroAttrDefine.MaxCnt) return true;
            if (skillNum != null) skillNum.text = row.Charges.ToString();
            if (skillName != null) skillName.text = attackData.Name;
            HeroScratch.Diag("skill-count-" + where, $"{where}.SetSkillDesc skill={row.Sid}: count = charges {row.Charges} (mod skill has no ammo item)", 2);
            return false;
        }
        catch (Exception e)
        {
            HeroScratch.Diag("skill-count-error", $"{where}.SetSkillDesc: {e.Message}", 3);
            return true;
        }
    }

    static string FirstLine(string s)
    {
        if (string.IsNullOrEmpty(s)) return "";
        var i = s.IndexOfAny(new[] { '\r', '\n' });
        s = i >= 0 ? s.Substring(0, i) : s;
        return s.Length > 200 ? s.Substring(0, 200) : s;
    }

    public static void InfoDone(int heroSid, Exception e)
    {
        if (HeroScratch.Find(heroSid) == null) return;
        HeroScratch.Diag("select-info", e == null ? $"ok hero={heroSid}" : $"exception={e.GetType().Name}: {FirstLine(e.Message)} hero={heroSid}", 12);
    }
}

[HarmonyPatch(typeof(UIScript.PCCharaterPanel_Logic), nameof(UIScript.PCCharaterPanel_Logic.SetSkillDesc))]
static class SelectSkillDescPatch
{
    static bool Prefix(DataHelper.attackdataclass attackData, int attrType, TMPro.TextMeshProUGUI skillName, TMPro.TextMeshProUGUI skillNum) =>
        SelectInfo.SkillDesc(attackData, attrType, skillName, skillNum, "PCCharaterPanel_Logic");
}

[HarmonyPatch(typeof(UIScript.PC_SkillInfo_Logic), nameof(UIScript.PC_SkillInfo_Logic.SetSkillDesc))]
static class BagSkillDescPatch
{
    static bool Prefix(DataHelper.attackdataclass attackData, int attrType, TMPro.TextMeshProUGUI skillName, TMPro.TextMeshProUGUI skillNum) =>
        SelectInfo.SkillDesc(attackData, attrType, skillName, skillNum, "PC_SkillInfo_Logic");
}

/// <summary>诊断：选中从零英雄后 SetHeroInfo 是否走完（不吞异常，只记）。</summary>
[HarmonyPatch(typeof(UIScript.PCCharaterPanel_Logic), nameof(UIScript.PCCharaterPanel_Logic.SetHeroInfo))]
static class SelectInfoDiagPatch
{
    static Exception Finalizer(Exception __exception, int heroSid)
    {
        try { SelectInfo.InfoDone(heroSid, __exception); }
        catch { }
        return __exception;
    }
}

/// <summary>
///     左上角的英雄名是一张书法字图：lay_HeroInfo/img_heroname 的 Image.sprite，由 lay_HeroInfo 上的 Animator（控制器 Hero_BaseInfo，
///     PCCharaterPanel_Logic.heroAniState）按参数 type == 英雄号 从 AnyState 切到那个英雄的状态（片段只有一条 sprite 曲线）；
///     没有对应状态的英雄号不切换，停在上一个英雄的字图上（实机：选 540 显示苍玦）。heroTranslateNameTxt 只在非中文时显示 herodata.Name。
///     从零英雄没有字图：关掉 img_heroname 的 Image（Animator 只写 sprite，不写 enabled），在它的子节点 text_name（预制体里预留、缺省隐藏的 TMP）显示名字，
///     翻译名置空（不重复）；选回原版英雄时恢复。技能区的 Animator（lay_mainpage，character_heroskill_tip）对 type &gt; 223 本来就切到 normal，不用管。
/// </summary>
[HarmonyPatch(typeof(UIScript.PCCharaterPanel_Logic), nameof(UIScript.PCCharaterPanel_Logic.SelectHero))]
static class SelectNamePatch
{
    static bool swapped;

    static void Postfix(UIScript.PCCharaterPanel_Logic __instance, int heroSid)
    {
        try
        {
            var h = HeroScratch.Find(heroSid);
            if (h == null && !swapped) return;
            var art = __instance.heroAniState != null ? __instance.heroAniState.transform.Find("img_heroname") : null;
            var img = art != null ? art.GetComponent<UnityEngine.UI.Image>() : null;
            var text = art != null ? art.Find("text_name")?.GetComponent<TMPro.TextMeshProUGUI>() : null;
            if (img == null || text == null)
            {
                HeroScratch.Diag("select-name-missing", $"SelectHero {heroSid}: lay_HeroInfo/img_heroname{(art == null ? "" : "/text_name")} not found", 2);
                return;
            }

            if (h != null)
            {
                var name = ModSkills.Text(h.Name, ClientTables.CurrentLanguageCode()) ?? ("hero" + h.Sid);
                img.enabled = false;
                text.gameObject.SetActive(true);
                text.text = name;
                if (__instance.heroTranslateNameTxt != null) __instance.heroTranslateNameTxt.text = "";
                swapped = true;
                HeroScratch.Diag("select-name", $"hero={heroSid} name art off, text_name='{name}'", 3);
            }
            else
            {
                img.enabled = true;
                text.gameObject.SetActive(false);
                swapped = false;
            }
        }
        catch (Exception e)
        {
            HeroScratch.Diag("select-name-error", $"SelectHero {heroSid}: {e.Message}", 3);
        }
    }
}

/// <summary>
///     下方五格：SetLevelAni 只处理这个英雄有行的格子，没有行的格子保留上一个英雄的图标 / 点亮状态 / 悬停回调。
///     规则：第 k 格显示 = 这个英雄有 @grade 第 k 级（原版英雄五格都有行，一律显示；从零英雄藏起来的格子在选回原版英雄时恢复）。
/// </summary>
[HarmonyPatch(typeof(UIScript.PCCharaterPanel_Logic), nameof(UIScript.PCCharaterPanel_Logic.SetLevelAni))]
static class SelectLevelSlotsPatch
{
    static bool hidden;

    static void Postfix(UIScript.PCCharaterPanel_Logic __instance, int heroSid)
    {
        try
        {
            var h = HeroScratch.Find(heroSid);
            if (h == null && !hidden) return;
            var dict = __instance.levelIconDict;
            if (dict == null) return;
            hidden = false;
            for (var k = 1; k <= 5; k++)
            {
                if (!dict.ContainsKey(k)) continue;
                var t = dict[k];
                if (t == null) continue;
                var show = h == null || HeroScratch.GradeOf(h, k) != null;
                if (!show) hidden = true;
                if (t.gameObject.activeSelf != show) t.gameObject.SetActive(show);
            }
        }
        catch (Exception e)
        {
            HeroScratch.Diag("level-slots-error", $"SetLevelAni slots hero={heroSid}: {e.Message}", 3);
        }
    }
}

/// <summary>从零英雄等级被动那几格始终"已拥有"（逻辑层 @grade 满级生效）：SublimeDict 里没有、键是我们的行时交出 1 级的对象。</summary>
[HarmonyPatch(typeof(SublimeManager), nameof(SublimeManager.GetSublime))]
static class SublimeOwnPatch
{
    static void Postfix(int sid, ref SublimeObject __result)
    {
        if (__result != null || sid < HeroScratch.GradeRowBase) return;
        try
        {
            var o = HeroScratch.OwnedSublime(sid);
            if (o != null) __result = o;
        }
        catch (Exception e)
        {
            HeroScratch.Diag("sublime-own-error", $"GetSublime {sid}: {e.Message}", 3);
        }
    }
}

[HarmonyPatch(typeof(SublimeManager), nameof(SublimeManager.HasSublime))]
static class SublimeHasPatch
{
    static void Postfix(int sid, ref bool __result)
    {
        if (!__result && sid >= HeroScratch.GradeRowBase && HeroScratch.IsGradeSublime(sid)) __result = true;
    }
}
