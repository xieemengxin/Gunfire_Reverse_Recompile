# 示例（文档性质，不属于平台 API）：从零英雄（@hero 不写 base）的自检。
# 运行：gfmod run modkit/skills/gfmod-hero/scripts/check_scratch_hero.py --game <游戏目录>
# 不在对局里也能跑：先打印每个无 base 的 mod 英雄在逻辑层的登记是否齐全（六张英雄表、模型定义、数据类缺省值）；
# 在对局里再打印本地英雄对象的技能表、形态与资源状态。只读，不改任何东西。
import importlib

import cl_framegame
import cl_modeldefine

from gfmod import _hero, _mode, _registry, _resource

P = importlib.import_module('cl_hero.pc')
oHeroMod = importlib.import_module('cl_hero')


def check_registration(sid):
    lBad = []
    for sTable in ('g_Hero', 'g_PutHero', 'g_FormalPutHero', 'g_Hero2HeroCareer', 'g_Hero2HeroThrow'):
        if sid not in getattr(P, sTable):
            lBad.append('%s 缺 %d' % (sTable, sid))
    if sid not in P.g_InternalPutHero:
        lBad.append('g_InternalPutHero 缺 %d' % sid)
    oData = oHeroMod.GetHeroData(sid)
    if oData is None:
        return lBad + ['GetHeroData(%d) 是 None' % sid]
    if sid not in P.g_HeroCareer2Hero.get(oData.m_Career, []):
        lBad.append('g_HeroCareer2Hero[%d] 里没有 %d' % (oData.m_Career, sid))
    if oData.m_Shape not in cl_modeldefine.g_ModelDefine:
        lBad.append('cl_modeldefine.g_ModelDefine 缺模型号 %d' % oData.m_Shape)
    for sAttr in ('m_InitWeapon', 'm_StateUseTransFactor'):
        if sAttr not in type(oData).__dict__:
            lBad.append('数据类没有自己的 %s' % sAttr)
    for iSkill in _hero.SCRATCH_PERFORMS:
        if iSkill not in oData.m_PerformList:
            lBad.append('m_PerformList 缺 %d' % iSkill)
    if 'Career' not in oData.m_HeroPerform:
        lBad.append("m_HeroPerform 没有 'Career'")
    print('  数据类: career=%s shape=%s init_weapon=%s grade=%s..%s perform_list=%s hero_perform=%s' % (
        oData.m_Career, oData.m_Shape, oData.m_InitWeapon, oData.m_InitGrade, oData.m_MaxGrade, list(oData.m_PerformList), oData.m_HeroPerform))
    print('  表: career_list=%s throw_list=%s special=%s' % (
        P.g_Hero2HeroCareer.get(sid), P.g_Hero2HeroThrow.get(sid), P.g_Hero2SpecialCareer.get(sid)))
    return lBad


def local_hero():
    lGames = cl_framegame.GetAllGame()
    if not lGames:
        return None
    oGame = cl_framegame.GetGame(max(lGames))
    lPlayers = sorted(oGame.GetRealPlayers())
    return oGame.m_WarMgr.GetHeroByPlayer(lPlayers[0]) if lPlayers else None


def dump_war_hero(oHero):
    iMod = getattr(oHero, 'm_ModHero', 0)
    print('本地英雄 id=%s m_SID=%s m_ModHero=%s career=%s shape=%s grade=%s' % (
        oHero.m_ID, oHero.m_SID, iMod, getattr(oHero, 'm_Career', None), getattr(oHero, 'm_Shape', None), getattr(oHero, 'm_Grade', None)))
    print('  m_HeroPerform=%s' % getattr(oHero, 'm_HeroPerform', None))
    print('  m_PerformList=%s' % list(getattr(oHero, 'm_PerformList', ())))
    try:
        fn = getattr(oHero, 'GetCareerPerform', None)
        oCareer = fn() if fn else None
        fn = getattr(oHero, 'GetThrowPerform', None)
        oThrow = fn() if fn else None
        print('  GetCareerPerform -> %s   GetThrowPerform -> %s' % (getattr(oCareer, 'm_SID', oCareer), getattr(oThrow, 'm_SID', oThrow)))
    except Exception as e:
        print('  读 Career / Throw 技能出错: %r' % e)
    oPerform = getattr(oHero, 'm_Perform', None)
    if oPerform is not None and hasattr(oPerform, 'GetAllPerformSID'):
        lSids = sorted(oPerform.GetAllPerformSID())
        print('  技能容器: %s' % lSids)
        lMissing = [x for x in getattr(oHero, 'm_PerformList', ()) if x not in lSids]
        if lMissing:
            print('  注意：m_PerformList 里这些技能不在技能容器里: %s' % lMissing)
        for iSid in lSids:
            try:
                print('    %d 冷却中=%s' % (iSid, oPerform.InColdTime(iSid)))
            except Exception:
                pass
    print('  形态: %s' % _mode.mode_of(oHero))
    lRes = _resource.resources_of(oHero)
    print('  资源: %s' % ', '.join('%s=%s' % (r, _resource.value(oHero, r)) for r in lRes) if lRes else '  资源: （无）')


lScratch = [d['sid'] for d in _registry.declarations('hero') if _hero.is_scratch_decl(d)]
print('无 base 的 mod 英雄: %s' % lScratch)
for iSid in lScratch:
    print('英雄 %d:' % iSid)
    lProblems = check_registration(iSid)
    print('  登记: %s' % ('齐全' if not lProblems else '；'.join(lProblems)))
    print('  inspect_hero: %s' % _hero.inspect_hero(iSid))

oLocal = local_hero()
if oLocal is None:
    print('不在对局中：进入关卡后再跑一次可以看本地英雄的技能表与形态 / 资源状态')
else:
    dump_war_hero(oLocal)
