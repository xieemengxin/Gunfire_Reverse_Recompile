# 示例（文档性质，不属于平台 API）：直接给当前本地英雄某个觉醒 N 级（不靠金杯运气测试觉醒效果）。
# 用法：改下面两个数，然后 gfmod run examples/dev_scripts/grant_awaken.py --game <游戏目录>（要在对局里）。
# 走游戏自己的入口 m_TalentCon.AddTalent（与金杯选中同一条路：生效、等级发给所有客户端）；等级超过 max_level 时游戏会截到上限。
AWAKEN_SID = 18501
LEVEL = 3

import cl_framegame

from gfmod import _awaken

lGames = cl_framegame.GetAllGame()
if not lGames:
    print('不在对局中：先进入关卡')
else:
    oGame = cl_framegame.GetGame(max(lGames))
    oHero = oGame.m_WarMgr.GetHeroByPlayer(sorted(oGame.GetRealPlayers())[0])
    print('之前: %s' % _awaken.levels_of(oHero))
    oRet = oHero.m_TalentCon.AddTalent(AWAKEN_SID, LEVEL, 'gfmod-dev-script')
    print('AddTalent(%d, %d) -> %r' % (AWAKEN_SID, LEVEL, oRet))
    print('之后: %s' % _awaken.levels_of(oHero))
