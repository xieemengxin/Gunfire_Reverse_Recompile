# 示例（文档性质，不属于平台 API）：在本机英雄正前方刷几只怪（测新怪物不用找关卡；原版怪物也行）。
# 用法（要在对局里、英雄所在的场景）：gfmod run modkit/skills/gfmod-monster/scripts/spawn_monster.py --game <游戏目录> -- [怪物号] [count=只数] [dist=米] [spacing=米] [grade=额外等级]
#   例：-- 40101 count=3 dist=10
# 走游戏自己的入口 g.m_ResMgr.CreateMonster（与房间挑战的召唤同一写法，cl_roomchallenge/mobject.py:602-608）：
#   AI = {'AIParamLv': PARAM_LEVEL_MEDIUM_HIGH, 'AIMethod': MONSTERAI_TYPE_DEFAULT} 并上 GetAIConfParam(HATESEARCH, MEDIUM_HIGH)（ViewR / GuardDis 99：直接找人）。
#   只有 CreateMonster 会给 dAddInfo 填 AddGrade / Grade（InitMonsterData 要用），不要直接调 GetMonsterData(sid).Create。
#   @monster(skeleton=) 的怪在 m_ExtraAIArgs 里写了 sense（视野 / 警戒 / 搜索）时，它们最后合并、盖掉这里的 99（见 modkit/docs/monster_from_scratch.md）。
# 刷出来的怪不属于任何线路（tLineIdx=None）：不算进波次 / 清怪目标，杀掉也不开门；离开场景时随场景回收。
MONSTER_SID = arg(0, 40101)         # 要刷的怪物 SID（mod 怪物 40010–49999，或原版的，如 21821 荒漠泰坦）；arg / ARGS 由开发控制台预置
COUNT = arg('count', 1)             # 刷几只
DISTANCE = arg('dist', 8.0)         # 刷在英雄正前方多远（米）
SPACING = arg('spacing', 3.0)       # 多只时左右间隔（米）
GRADE = arg('grade', 0)             # 额外等级（CreateMonster 的 iGrade：加在本关的怪物基础等级上）

import cl_framegame
import cl_commondefines as D
from cl_resmgr import aitempparam


def local_hero():
    lGames = cl_framegame.GetAllGame()
    if not lGames:
        return None, None
    oGame = cl_framegame.GetGame(max(lGames))
    lPlayers = sorted(oGame.GetRealPlayers())
    return oGame, (oGame.m_WarMgr.GetHeroByPlayer(lPlayers[0]) if lPlayers else None)


def flat_facing(oHero):
    try:
        fx, _, fz = oHero.GetFacing()
    except Exception:
        fx, fz = 0.0, 1.0
    n = (fx * fx + fz * fz) ** 0.5
    return (0.0, 1.0) if n < 1e-6 else (fx / n, fz / n)


g, h = local_hero()
if h is None:
    print('不在对局中：先进入关卡')
elif g.m_ResMgr.m_WarData.GetMonsterData(MONSTER_SID) is None:          # CreateMonster 查的同一张表（cl_resmgr/__init__.py:171）
    print('战场里没有怪物 %d（mod 没加载？SID 写错？）' % MONSTER_SID)
else:
    dAI = {'AIParamLv': D.PARAM_LEVEL_MEDIUM_HIGH, 'AIMethod': D.MONSTERAI_TYPE_DEFAULT}
    dAI.update(aitempparam.GetAIConfParam(D.MONSTERAI_TYPE_HATESEARCH, D.PARAM_LEVEL_MEDIUM_HIGH))
    px, py, pz = h.GetPos()
    fx, fz = flat_facing(h)
    rx, rz = fz, -fx                                   # 水平面上的右手方向（只用来左右排开）
    face = (-fx, 0.0, -fz)                             # 面朝英雄
    for i in range(COUNT):
        k = (i - (COUNT - 1) / 2.0) * SPACING
        pos = (px + fx * DISTANCE + rx * k, py, pz + fz * DISTANCE + rz * k)
        m = g.m_ResMgr.CreateMonster(h.m_Scene, MONSTER_SID, pos, face, D.SIDE_TYPE_MONSTER, GRADE, dict(dAI), None, {})
        if m is None:
            print('CreateMonster(%d) 返回 None（看 BepInEx 日志 / runtime.log 里的告警）' % MONSTER_SID)
            continue
        print('刷出 %d：实例 %d 位置 (%.1f, %.1f, %.1f) 血量 %d/%d 等级 %s' % (MONSTER_SID, m.m_ID, pos[0], pos[1], pos[2], m.HP(), m.QueryAttr('HPMax'),
                                                                     getattr(m, 'm_Grade', '?')))
