# 示例（文档性质，不属于平台 API）：给当前本地英雄授予 / 移除一个 @passive（不靠英雄声明测试被动效果）。
# 用法（要在对局里）：gfmod run modkit/skills/gfmod-effects/scripts/grant_passive.py --game <游戏目录> -- [被动号] [level=等级] [action=grant|revoke]
# 走游戏自己的入口：授予 = CWarrior.AddPerform（建实例、启用：属性修正 / 事件监听 / 周期都由被动的启用函数登记），移除 = RemovePerform（停用撤销全部效果）。
PASSIVE_SID = arg(0, 18602)             # arg / ARGS 由开发控制台预置（gfmod run ... -- 参数）
LEVEL = arg('level', 1)
ACTION = arg('action', 'grant')         # grant / revoke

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
