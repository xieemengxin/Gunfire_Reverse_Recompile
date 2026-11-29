# 示例（文档性质，不属于平台 API）：被动（@passive）与状态（@state）的自检。
# 运行：gfmod run modkit/skills/gfmod-effects/scripts/check_effects.py --game <游戏目录>
# 不在对局里也能跑（打印登记）：每个 @passive / @state 的模块、事件、周期、属性修正、号段登记（g_PerformModule / g_StateModule / g_State）。
# 在对局里再打印本地英雄持有的本平台被动（等级 / 是否生效）、身上的全部状态（含原生状态）与层数，以及附近怪物身上的状态。只读。
import cl_framegame

from gfmod import _cast, _passive, _registry, _state

for d in _registry.declarations('passive'):
    print('被动 %d: %s' % (d['sid'], _passive.inspect_passive(d['sid'])))
for d in _registry.declarations('state'):
    print('状态 %d: %s' % (d['sid'], _state.inspect_state(d['sid'])))

lGames = cl_framegame.GetAllGame()
if not lGames:
    print('不在对局中：进入关卡后再跑一次可以看英雄的被动与身上的状态')
else:
    oGame = cl_framegame.GetGame(max(lGames))
    lPlayers = sorted(oGame.GetRealPlayers())
    oHero = oGame.m_WarMgr.GetHeroByPlayer(lPlayers[0]) if lPlayers else None
    if oHero is None:
        print('没有本地英雄')
    else:
        print('本地英雄 id=%s sid=%s HP=%s/%s' % (oHero.m_ID, oHero.m_SID, oHero.HP(), oHero.QueryAttr('HPMax')))
        print('  本平台被动 {号: (等级, 生效)}: %s' % _passive.passives_of(oHero))
        print('  身上的状态 {号: 层数}: %s' % _state.states_of(oHero))
        for o in _cast.targets_in(oHero, 30.0):
            dSt = _state.states_of(o)
            if dSt:
                print('  怪物 id=%s sid=%s 状态: %s' % (o.m_ID, o.m_SID, dSt))
