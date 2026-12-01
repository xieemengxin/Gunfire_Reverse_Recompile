# 示例（文档性质，不属于平台 API）：一只 mod 怪物（@monster）的自检。只读，不改任何东西。
# 用法：gfmod run modkit/skills/gfmod-monster/scripts/check_monster.py --game <游戏目录> -- [怪物号]
# 不在对局里也能跑：打印登记（实例类、自己的种类号与种类表、骨架、技能的 CPerform 字段、PFAI 的组与距离行、阶段被动、m_ExtraAIArgs）；
# 在对局里再打印本机英雄所在场景里这种怪的每一只：血量、阶段、与英雄的距离、每个技能的冷却（基础 / 当前倍率后 / 剩余）。
MONSTER_SID = arg(0, 40101)     # arg / ARGS 由开发控制台预置（gfmod run ... -- 参数）

import cl_framegame
import cl_perform

from gfmod import _monster

FPS = 25.0                  # 逻辑层 25 帧/秒；技能冷却在 m_BaseAttrData 里是 1/100 秒


def show_registration(sid):
    info = _monster.inspect_monster(sid)
    if not info.get('found'):
        print('怪物 %d 没有登记（mod 没加载？SID 写错？）' % sid)
        return None
    print('怪物 %d %s：%s  种类号 DataSID %s（应 = sid）  模型 %s（cl_modeldefine 里%s）' % (
        sid, info.get('name'), info.get('class'), info.get('data_sid'), info.get('shape'), '有' if info.get('model_defined') else '没有'))
    kind = info.get('kind') or {}
    print('  种类：模板登记在缓存=%s  档位 %s  属性分类 %s  破绽 %s  范围 %s  弱点 %s  共享 %s  免处决 %s' % (
        kind.get('registered'), kind.get('tier'), kind.get('attr_class'), kind.get('flaw') if kind.get('flaw') is not None else '不登记',
        kind.get('flaw_range'), kind.get('weakness'), kind.get('share'), kind.get('execute_immune')))
    print('  体型 cl_modeldefine[%s] = %s' % (info.get('shape'), info.get('model_define')))
    print('  进原版随机刷怪池 m_BaseMonsterMap：%s（应为 False）' % info.get('in_base_monster_map'))
    print('  m_PerformList = %s' % info.get('perform_list'))
    if 'skeleton' not in info:
        print('  （base 变体：技能与 AI 沿用 base 的模板）')
        return info
    print('  骨架 %s  首招 m_AttPerform %s  技能 %s  行为树 %s  FightType 0x%X' % (
        info['skeleton'], info['att_perform'], info['skills'], info['tree'], info['fight_type']))
    print('  阶段被动 m_PhasePF = %s' % info['phases'])
    print('  m_ExtraAIArgs = %s' % info['extra_ai_args'])
    ai = info.get('ai') or {}
    print('  PFAI %s 登记=%s' % (ai.get('pfai'), ai.get('registered')))
    for g, v in sorted((ai.get('groups') or {}).items()):
        print('    组 %s：技能 %s 连发 %s–%s' % (g, v[0], v[1], v[2]))
    for row in ai.get('rows') or ():
        print('    距离 %5.1f–%5.1f 米 阶段 %s：%s' % (row['dist'][0], row['dist'][1], row['phase'], row['choose']))
    if ai.get('when_groups'):
        print('    带 when 的组：%s' % ai['when_groups'])
    print('    生成被动：%s' % ai.get('passives'))
    for s in info['skills']:
        oCls = cl_perform.GetPerformModule(s)
        if oCls is None:
            print('  技能 %d：找不到 CPerform' % s)
            continue
        d = getattr(oCls, 'm_BaseAttrData', {}) or {}
        print('  技能 %d %s：冷却 %.2f 秒 AttDistance %s 最近 %s m_PFType %s' % (
            s, getattr(oCls, 'm_Name', ''), d.get('ColdTime', 0) / 100.0, d.get('AttDistance'), getattr(oCls, '_gf_range', ('?',))[0], getattr(oCls, 'm_PFType', '?')))
    return info


def show_live(sid, info):
    lGames = cl_framegame.GetAllGame()
    if not lGames:
        print('不在对局中：只打印登记')
        return
    oGame = cl_framegame.GetGame(max(lGames))
    lPlayers = sorted(oGame.GetRealPlayers())
    oHero = oGame.m_WarMgr.GetHeroByPlayer(lPlayers[0]) if lPlayers else None
    if oHero is None:
        print('没有本机英雄')
        return
    hx, hy, hz = oHero.GetPos()
    oScene = oGame.m_SceneMgr.GetScene(oHero.m_Scene)
    iNow = oGame.GetFrameNum()
    n = 0
    for mid in oScene.GetObjectsByType('Monster'):
        m = oGame.GetObject(mid)
        if m is None or m.IsDead() or getattr(m, 'm_SID', None) != sid:
            continue
        n += 1
        mx, my, mz = m.GetPos()
        iMax = m.QueryAttr('HPMax') or 1
        print('实例 %d：血量 %d/%d（%d%%）阶段 %s 距英雄 %.1f 米 体型 %s' % (
            m.m_ID, m.HP(), iMax, m.HP() * 100 // iMax, getattr(m, 'm_Phase', '?'), ((mx - hx) ** 2 + (mz - hz) ** 2) ** 0.5, m.Query('Scale')))
        oCon = m.m_Perform
        for s in (info or {}).get('skills', ()):
            oPf = oCon.GetPerform(s)
            if oPf is None:
                print('  技能 %d：不在技能容器里' % s)
                continue
            try:
                iCD = oPf.GetCDTime(m)                  # 帧；CalAttr 之后（阶段的 cooldown_scale 在这里体现）
            except Exception as e:
                iCD = None
                print('  技能 %d：GetCDTime 出错 %r' % (s, e))
            iEnd = (getattr(oCon, 'm_ColdTime', {}) or {}).get(oCon.GetCDPerform(s) if hasattr(oCon, 'GetCDPerform') else s)
            fLeft = max(0, iEnd - iNow) / FPS if iEnd else 0.0
            fBase = (getattr(oPf, 'm_BaseAttrData', {}) or {}).get('ColdTime', 0) / 100.0
            print('  技能 %d：冷却中=%s 剩余 %.2f 秒 当前冷却 %s 秒（基础 %.2f 秒）可用格 %s' % (
                s, bool(oPf.InColdTime()), fLeft, '%.2f' % (iCD / FPS) if iCD is not None else '?', fBase, oPf.HasCover()))
    print('场景里活着的 %d：%d 只' % (sid, n))


show_live(MONSTER_SID, show_registration(MONSTER_SID))
