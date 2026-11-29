# 示例（文档性质，不属于平台 API）：在本地英雄脚下掉一把武器（测 mod 武器用）。只在对局里有效。
# 运行：gfmod run examples/dev_scripts/drop_weapon.py --game <游戏目录>   （改下面的 WEAPON）
# 照原版 customaction.DropWeapon 的做法：cl_item.CreateEquip 建物品，ResMgr.CreateDrop 掉在英雄位置。
import cl_framegame
import cl_item
from cl_commondefines import NWARRIOR_DROP_EQUIP

WEAPON = 1952        # 示例 example_ricochet 的回弹炮；1952 = 三连发射线枪
GRADE = 1

lGames = cl_framegame.GetAllGame()
if not lGames:
    print('不在对局中')
else:
    oGame = cl_framegame.GetGame(max(lGames))
    lPlayers = sorted(oGame.GetRealPlayers())
    oHero = oGame.m_WarMgr.GetHeroByPlayer(lPlayers[0]) if lPlayers else None
    if oHero is None:
        print('没有本地英雄')
    else:
        oWeapon = cl_item.CreateEquip(oGame, WEAPON, GRADE, oOwner=oHero)
        if oWeapon is None:
            print('建不出武器 %d（没登记？看 GFDIAG / 启动回报）' % WEAPON)
        else:
            oGame.GetResMgr().CreateDrop(oHero.m_Scene, NWARRIOR_DROP_EQUIP, oHero.GetPos(), [oWeapon], {'Abandoner': oHero.m_ID},
                                         {'DropSource': oHero.m_PlayerID}, oHero.m_ID)
            print('已在英雄脚下掉落武器 %d（物品 id %s）' % (WEAPON, oWeapon.m_ID))
