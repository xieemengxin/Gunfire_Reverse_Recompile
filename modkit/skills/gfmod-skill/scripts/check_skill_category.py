# 示例（文档性质，不属于平台 API）：技能归类（@skill(category=)）、节点 damage、英雄防御效果的自检。
# 运行：gfmod run modkit/skills/gfmod-skill/scripts/check_skill_category.py --game <游戏目录>
# 不在对局里也能跑（打印登记）：每个 mod 英雄的职业技能集合（g_Hero2HeroCareer / g_Hero2SpecialCareer），每个 @skill 的 category、
# m_SubMsg、m_UseCurWeapon、各节点的 damage。在对局里再打印本地英雄：集合里每个技能此刻的 MaxCover / ColdTime（含秘卷 / 觉醒修正）、
# 过量护盾（ExcessShield，fx.overshield）、不可命中的份数（fx.untargetable）。只读。
import cl_framegame
import cl_hero.load

from gfmod import _category, _fx, _registry, _skill


def local_hero():
    lGames = cl_framegame.GetAllGame()
    if not lGames:
        return None
    oGame = cl_framegame.GetGame(max(lGames))
    lPlayers = sorted(oGame.GetRealPlayers())
    return oGame.m_WarMgr.GetHeroByPlayer(lPlayers[0]) if lPlayers else None


print('职业技能集合（_category.g_CareerSet）：%r' % (dict(_category.g_CareerSet),))
for iHero in sorted(_category.g_CareerSet):
    print('  英雄 %d：g_Hero2HeroCareer=%r g_Hero2SpecialCareer=%r' % (
        iHero, list(cl_hero.load.GetHero2HeroCareer().get(iHero, [])), list(cl_hero.load.GetHero2SpecialCareer().get(iHero, []))))
for dDecl in _registry.declarations('skill'):
    iSID = dDecl['sid']
    oMod = _skill.build(dDecl)
    oPf = oMod.CPerform
    lDamage = [(n['name'], (n.get('fixed') or {}).get('damage')) for n in _skill.collect(dDecl)['nodes']]
    print('技能 %d category=%s m_SubMsg=%s m_UseCurWeapon=%s 节点 damage=%r' % (
        iSID, dDecl['meta'].get('category', 'skill'), getattr(oPf, 'm_SubMsg', None), getattr(oPf, 'm_UseCurWeapon', 0), lDamage))

oHero = local_hero()
if oHero is None:
    print('不在对局里：跳过英雄部分')
else:
    print('本地英雄 %s sid=%s Career 槽=%s' % (oHero.m_ID, oHero.m_SID, oHero.GetCareerPerformID()))
    for iSID in _category.career_set(oHero) or [oHero.GetCareerPerformID()]:
        oPf = oHero.GetPerform(iSID)
        if oPf is None:
            print('  技能 %d：英雄身上没有' % iSID)
            continue
        print('  技能 %d MaxCover=%s ColdTime=%s' % (iSID, oPf.CalAttr('MaxCover'), oPf.CalAttr('ColdTime')))
    print('过量护盾 ExcessShield=%s ShieldMax=%s Shield=%s；不可命中=%s' % (
        oHero.ExcessShield(), oHero.QueryAttr('ShieldMax'), oHero.Shield(), _fx.is_untargetable(oHero)))
