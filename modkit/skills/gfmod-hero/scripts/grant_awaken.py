# 示例（文档性质，不属于平台 API）：直接给当前本地英雄某个觉醒 N 级（不靠金杯运气测试觉醒效果）。
# 用法（要在对局里）：gfmod run modkit/skills/gfmod-hero/scripts/grant_awaken.py --game <游戏目录> -- [觉醒号] [level=等级]   例：-- 18515 level=3
# 走游戏自己的入口 m_TalentCon.AddTalent（与金杯选中同一条路：生效、等级发给所有客户端）；等级超过 max_level 时游戏会截到上限。
# 示例拳师（example_brawler）的 18 个觉醒（A 一级新机制 / B 三级、满级质变 / C 三级纯数值；满级效果给 3 级）：
#   树 1 拳劲：18513 借力打力(A)  18514 回身拳(A)  18501 崩山步(B)  18515 连环劲(B)  18502 一息蓄劲(C)  18504 裂地(C)
#   树 2 炮火：18516 引爆(A)  18517 余弹回填(A)  18505 扩容弹仓(B)  18518 枪炮同源(B)  18506 速装(C)  18507 密集弹幕(C)
#   树 3 怒意：18519 金钟罩(A)  18511 余烬(A)  18520 铁布衫(B)  18509 怒火中烧(B)  18510 天崩(C)  18512 满溢(C)
#   （18503 / 18508 已停用；18521–18525 是等级被动、18531 / 18532 是自带被动，不是觉醒）
AWAKEN_SID = arg(0, 18501)              # arg / ARGS 由开发控制台预置（gfmod run ... -- 参数）
LEVEL = arg('level', 3)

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
