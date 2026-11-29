# 示例（文档性质，不属于平台 API）：列出当前对局里英雄所在场景的活着的怪（实例号 / 种类号 / 血量）。
# 运行：gfmod run modkit/skills/gfmod-monster/scripts/list_monsters.py --game <游戏目录>
import cl_framegame

games = cl_framegame.GetAllGame()
if not games:
    print("不在对局中：先进入关卡")
else:
    game = cl_framegame.GetGame(max(games))
    pid = sorted(game.GetRealPlayers())[0]
    hero = game.m_WarMgr.GetHeroByPlayer(pid)
    scene = game.m_SceneMgr.GetScene(hero.m_Scene)
    n = 0
    for mid in scene.GetObjectsByType("Monster"):
        monster = game.GetObject(mid)
        if monster is None or monster.IsDead():
            continue
        n += 1
        print(mid, "sid", monster.m_SID, "hp", monster.m_HP)
    print("共", n, "只")
