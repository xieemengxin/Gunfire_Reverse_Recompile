# 示例（文档性质，不属于平台 API）：给"准星目标"或自己加一个状态（不靠概率触发测试状态：图标、层数、周期伤害、到期）。
# 用法：改下面的值，然后 gfmod run examples/dev_scripts/add_state.py --game <游戏目录>（要在对局里）。
# 准星目标：逻辑层不知道客户端的准星，这里沿英雄朝向打一条场景射线取第一个活物（与 @skill 霰弹的退路同一个参考点），
# 打不到时取 30 米内最近的怪物。STATE_SID 可以是 @state 的号，也可以是原生状态号（如燃烧 20026、减速 1003）。
STATE_SID = 51001
TARGET = 'aim'          # aim（准星方向）/ self（自己）
TIME = None             # 秒；None = @state 的 duration（原生状态 None = 永久）
STACKS = 2

import math

import cl_framegame
import cl_pxlayer

from gfmod import _cast, _state


def aim_target(oHero):
    oGame = oHero.m_Game
    vC = oHero.GetCenterPosition()
    vF = oHero.GetFacing()
    vStart = (vC[0], vC[1] + 0.2, vC[2])
    vTo = (vStart[0] + vF[0] * 60, vStart[1] + vF[1] * 60, vStart[2] + vF[2] * 60)
    r = oGame.Scene_RaycastSingle(oHero.m_Scene, vStart, vTo, cl_pxlayer.PXMASK_SKILLBLK | cl_pxlayer.PXMASK_LIVEOBJ, {'Normal': 1, 'PassID': oHero.m_ID})
    if r and r[0] and r[0] > 0:
        o = oGame.GetObject(r[0])
        if o is not None:
            return o, 'ray'
    lNear = _cast.targets_in(oHero, 30.0)
    if not lNear:
        return None, 'none'
    vP = oHero.GetPos()
    lNear.sort(key=lambda o: math.sqrt(sum((o.GetPos()[k] - vP[k]) ** 2 for k in range(3))))
    return lNear[0], 'nearest'


lGames = cl_framegame.GetAllGame()
if not lGames:
    print('不在对局中：先进入关卡')
else:
    oGame = cl_framegame.GetGame(max(lGames))
    oHero = oGame.m_WarMgr.GetHeroByPlayer(sorted(oGame.GetRealPlayers())[0])
    oTarget, sHow = (oHero, 'self') if TARGET == 'self' else aim_target(oHero)
    if oTarget is None:
        print('前方 / 附近没有目标')
    else:
        oSt = _state.add(oTarget, STATE_SID, time=TIME, stacks=STACKS, source=oHero)
        print('目标 id=%s sid=%s（%s）加状态 %d -> %r，层数 %d' % (oTarget.m_ID, oTarget.m_SID, sHow, STATE_SID, oSt, _state.stacks(oTarget, STATE_SID)))
        print('目标身上的状态: %s' % _state.states_of(oTarget))
