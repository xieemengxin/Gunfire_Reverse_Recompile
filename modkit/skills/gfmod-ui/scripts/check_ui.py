# 自检：本轮登记的 mod 界面（@ui.screen）与各玩家英雄身上打开着的界面；可选地给第一个玩家打开 / 关闭一个界面（不靠游戏流程测试界面）。
# 用法（要在对局里）：gfmod run modkit/skills/gfmod-ui/scripts/check_ui.py --game <游戏目录> -- [界面] [data=<JSON>] [action=list|open|close]
#   gfmod run modkit/skills/gfmod-ui/scripts/check_ui.py -- example_boons.hud action=open data='{"boons": []}'
#   gfmod run modkit/skills/gfmod-ui/scripts/check_ui.py -- action=close            # 关掉第一个玩家的全部界面
# 客户端日志看 GFDIAG ui open / send / close / render-error，逻辑层 runtime.log 看 GFDIAG ui register / open / event。
SCREEN = arg(0, '')                    # arg / ARGS 由开发控制台预置（gfmod run ... -- 参数）
DATA = arg('data', '{}')
ACTION = arg('action', 'list' if not SCREEN else 'open')

import json

import cl_framegame

from gfmod import _ui, ui

print('登记的界面：')
for sFull, dSpec in sorted(_ui.g_Screens.items()):
    print('  %-32s modal=%s esc_close=%s close_on_death=%s hash=%s events=%s' % (sFull, dSpec['modal'], dSpec['esc_close'], dSpec['close_on_death'],
                                                                               dSpec['hash'], ', '.join(sorted(_ui.U.events(dSpec['layout'])))))
lGames = cl_framegame.GetAllGame()
if not lGames:
    print('不在对局中：先进入关卡')
else:
    oGame = cl_framegame.GetGame(max(lGames))
    lPlayers = sorted(oGame.GetRealPlayers())
    for iPlayer in lPlayers:
        oHero = oGame.m_WarMgr.GetHeroByPlayer(iPlayer)
        dOpen = getattr(oHero, _ui.ATTR, None) or {}
        print('玩家 %s 英雄 %s 打开着：%s' % (iPlayer, getattr(oHero, 'm_ID', '?'),
                                         ', '.join('%s(token=%d keys=%s)' % (k, v['token'], sorted(v['data'])) for k, v in sorted(dOpen.items())) or '-'))
    oFirst = oGame.m_WarMgr.GetHeroByPlayer(lPlayers[0])
    if ACTION == 'open':
        print('open -> token %s' % ui.open(oFirst, SCREEN, json.loads(DATA)))
    elif ACTION == 'close':
        ui.close(oFirst, SCREEN or None, why='console')
        print('closed %s' % (SCREEN or 'all'))
    print('最近下发：%s' % _ui.g_Sent[-5:])
