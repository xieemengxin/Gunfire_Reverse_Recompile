# 示例：控制台的命名空间跨次保留。先 gfmod run modkit/skills/gfmod-debug/scripts/repl_style.py --game <游戏目录>，再 gfmod run -c "latest_hero()" 就能直接用这里定义的函数；reset() 清空。
import cl_framegame


def latest_hero():
    games = cl_framegame.GetAllGame()
    game = cl_framegame.GetGame(max(games))
    return game.m_WarMgr.GetHeroByPlayer(sorted(game.GetRealPlayers())[0])
