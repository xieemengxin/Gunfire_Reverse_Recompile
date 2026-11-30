// 原版右键此刻是开镜还是武器技能：形态的 forbid 里 aim / weapon_skill 分开查（ModeLogic.VanillaAllowed）。
// 判定与原版右键入口同一处数据：WeaponShotBaseLogic.OnSecondarySkillDown（0x18140a3a0）取当前武器 ItemData.ItemSkillInfo[0].SecondaryHitSkill，
// 等于 HeroAttackCtrl.SightSkillSID（9999）/ IronSightSkillSID（9997）时开镜，否则是武器技能（归类规则在 SkillModel.cs 的 ModeLogic.SecondaryOf，离线可测）。
using System;

namespace GFMod.Loader;

static class SecondaryKind
{
    /// <summary>本地英雄当前武器的右键："aim"（开镜 / 机瞄）、"weapon_skill"（武器技能）；没有右键技能或读不到为 null（调用方按两项都查）。</summary>
    public static string Current()
    {
        try
        {
            var p = HeroCtrlMgr.HeroObj?.PlayerCom;
            if (p == null) return null;
            var info = Singleton<DataHelper.ItemData>.Instance?.GetItemData(p.CurWeaponSID)?.ItemSkillInfo;
            if (info == null || !info.ContainsKey(0)) return null;
            var sub = info[0];
            return sub == null ? null : ModeLogic.SecondaryOf(sub.SecondaryHitSkill);
        }
        catch (Exception e)
        {
            SkillDiag.Error("secondary kind", e);
            return null;
        }
    }
}
