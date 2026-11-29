# 示例（文档性质，不属于平台 API）：给当前本地英雄授予 / 移除一个 @passive（不靠英雄声明测试被动效果）。
# 用法：改下面三个值，然后 gfmod run examples/dev_scripts/grant_passive.py --game <游戏目录>（要在对局里）。
# 走游戏自己的入口：授予 = CWarrior.AddPerform（建实例、启用：属性修正 / 事件监听 / 周期都由被动的启用函数登记），移除 = RemovePerform（停用撤销全部效果）。
PASSIVE_SID = 18602
LEVEL = 1
ACTION = 'grant'        # grant / revoke

import cl_framegame

import gfmod
from gfmod import _passive

lGames = cl_framegame.GetAllGame()
if not lGames:
    print('不在对局中：先进入关卡')
else:
    oGame = cl_framegame.GetGame(max(lGames))
    oHero = oGame.m_WarMgr.GetHeroByPlayer(sorted(oGame.GetRealPlayers())[0])
    print('之前: %s' % _passive.passives_of(oHero))
    if ACTION == 'grant':
        print('grant(%d, %d) -> %r' % (PASSIVE_SID, LEVEL, gfmod.grant(oHero, PASSIVE_SID, LEVEL)))
    else:
        print('revoke(%d) -> %r' % (PASSIVE_SID, gfmod.revoke(oHero, PASSIVE_SID)))
    print('之后: %s' % _passive.passives_of(oHero))
