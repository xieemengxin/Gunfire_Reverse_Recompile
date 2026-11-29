# 示例（文档性质，不属于平台 API）：觉醒（@awaken）与英雄等级被动（@grade）的自检。
# 运行：gfmod run modkit/skills/gfmod-hero/scripts/check_awakens.py --game <游戏目录>
# 不在对局里也能跑（打印登记）：每个从零英雄的觉醒库（g_TalentLibrary[Career]）、金杯三选一会注入的抽取表（按树）、
# 各玩法金杯小游戏类原本的抽取表里有没有这个 Career（没有是正常的：平台在每局小游戏实例 OnInit 时注入）、等级被动（m_GradeInfo）。
# 在对局里再打印本地英雄已获得的觉醒与等级、英雄等级，以及每个 @skill 参数的基础值与修正后的值（与客户端同一公式；布尔参数按 0 / 1 修正后的真假），
# 各技能可用的充能格数、本平台临时护盾的每一份（来源 / 剩余 / 到期帧 / 是否已打光）与内置冷却（fx.internal_cooldown 的到期帧）。只读。
import importlib
import pkgutil

import cl_framegame

from gfmod import _awaken, _hero, _registry, _skill
from gfmod import _skillspec as S

P = importlib.import_module('cl_platformdata.pc')
H = importlib.import_module('cl_hero')


def world_pools(iCareer):
    """各玩法（cl_wardata.w*.minigame）的金杯小游戏数据类：类表里有没有这个 Career。"""
    out = []
    oPkg = importlib.import_module('cl_wardata')
    for oInfo in pkgutil.iter_modules(oPkg.__path__):
        if not oInfo.name.startswith('w'):
            continue
        try:
            oMod = importlib.import_module('cl_wardata.%s.minigame' % oInfo.name)
        except Exception:
            continue
        for sName in dir(oMod):
            oCls = getattr(oMod, sName)
            dW = getattr(oCls, 'm_ChooseWeight', None) if isinstance(oCls, type) else None
            if isinstance(dW, dict) and dW:
                out.append('%s.%s:%s' % (oInfo.name, sName, 'has' if iCareer in dW else 'inject-at-runtime'))
    return out


def local_hero():
    lGames = cl_framegame.GetAllGame()
    if not lGames:
        return None
    oGame = cl_framegame.GetGame(max(lGames))
    lPlayers = sorted(oGame.GetRealPlayers())
    return oGame.m_WarMgr.GetHeroByPlayer(lPlayers[0]) if lPlayers else None


for dHero in _registry.declarations('hero'):
    if not _hero.is_scratch_decl(dHero):
        continue
    iSid = dHero['sid']
    iCareer = _hero.career_of(dHero)
    oData = H.GetHeroData(iSid)
    print('英雄 %d（Career %d）' % (iSid, iCareer))
    print('  觉醒库 g_TalentLibrary[%d] = %s' % (iCareer, dict(P.g_TalentLibrary.get(iCareer) or {})))
    print('  金杯注入的抽取表（树 -> {觉醒: 权重}）= %s' % _awaken.choose_weights(iCareer))
    for iAw in sorted(_awaken.g_ByHero.get(iSid, [])):
        print('    觉醒 %d: %s' % (iAw, _awaken.inspect_awaken(iAw)))
    print('  各玩法金杯类：%s' % ', '.join(world_pools(iCareer)))
    print('  等级被动：m_MaxGrade=%s m_GradeInfo=%s' % (getattr(oData, 'm_MaxGrade', None), getattr(oData, 'm_GradeInfo', None)))

oLocal = local_hero()
if oLocal is None:
    print('不在对局中：进入关卡后再跑一次可以看已获得的觉醒与参数修正')
else:
    print('本地英雄 id=%s mod=%s 英雄等级=%s' % (oLocal.m_ID, getattr(oLocal, 'm_ModHero', 0), _awaken.grade_of(oLocal)))
    print('  已获得觉醒（本平台的）: %s' % _awaken.levels_of(oLocal))
    dT = _awaken.totals_of(oLocal)
    for (sTarget, oId, sParam), t in sorted(dT.items(), key=lambda kv: str(kv[0])):
        print('  修正 %s %s %s: x%.3f %+.3f（范围 %s–%s）' % (sTarget, oId, sParam, t[1], t[0], t[3], t[4]))
    for d in _registry.declarations('skill'):
        spec = _skill.collect(d)
        lOut = []
        for sParam in ('cooldown', 'charges'):
            fBase = spec['cooldown'] if sParam == 'cooldown' else spec['charges']
            t = dT.get(('skill', d['sid'], sParam))
            if t is not None:
                lOut.append('%s %s -> %s' % (sParam, fBase, S.mod_value(fBase, t)))
        for n in spec['nodes']:
            for sName, v in sorted(dict(n['fixed'], **dict((k, tuple(r)) for k, r in n['charge'].items())).items()):
                t = dT.get(('skill', d['sid'], '%s.%s' % (n['name'], sName)))
                if t is None:
                    continue
                vNew = tuple(S.mod_value(x, t) for x in v) if isinstance(v, tuple) else S.mod_value(v, t)
                lOut.append('%s.%s %s -> %s' % (n['name'], sName, v, vNew))
        if lOut:
            print('  技能 %d: %s' % (d['sid'], '；'.join(lOut)))
        oPf = oLocal.GetPerform(d['sid']) if hasattr(oLocal, 'GetPerform') else None
        if oPf is not None and lOut:
            try:
                print('    逻辑层属性 ColdTime=%s MaxCover=%s' % (oPf.CalAttr('ColdTime'), oPf.CalAttr('MaxCover')))
            except Exception as e:
                print('    读属性出错: %r' % e)
    from gfmod import _ctx, fx
    print('  可用充能: %s' % dict((d['sid'], fx.charges_left(oLocal, d['sid'])) for d in _registry.declarations('skill')))
    print('  临时护盾（本平台，source / 剩余面板数 / 到期帧 / 已打光）: %s' % [(g['source'], iLeft / 100.0, g['until'], g['broken'])
                                                                    for g, iLeft in _ctx.overshield_split(oLocal)])
    print('  内置冷却（到期帧）: %s；当前帧 %s' % (dict(getattr(oLocal, fx.ICD_ATTR, None) or {}), oLocal.m_Game.GetFrameNum()))
