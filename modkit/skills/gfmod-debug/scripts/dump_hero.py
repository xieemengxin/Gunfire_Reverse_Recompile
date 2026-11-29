# 示例（文档性质，不属于平台 API）：打印当前对局里本地英雄对象的属性。
# 运行：gfmod run modkit/skills/gfmod-debug/scripts/dump_hero.py --game <游戏目录>
import cl_framegame

games = cl_framegame.GetAllGame()
if not games:
    print("不在对局中：先进入关卡")
else:
    game = cl_framegame.GetGame(max(games))
    war = game.m_WarMgr
    pid = sorted(game.GetRealPlayers())[0]
    hero = war.GetHeroByPlayer(pid)
    print("hero", hero.m_ID, "player", pid)
    for name in sorted(vars(hero)):
        if name.startswith("m_"):
            print(" ", name, "=", repr(getattr(hero, name))[:100])
