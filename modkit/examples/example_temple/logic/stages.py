from gfmod import game_map, level

# 新地图：古寺庭院（60m x 80m，maps/temple）。入口广场 -> 拱桥（壕沟只有这一条路）-> 中庭（佛塔、缸、碑作掩体，两侧偏院各一座偏殿可绕行一圈）
# -> 3.5m 高的大殿台基（正面 14 级台阶 + 两侧窄坡道）。地图由 tools/ 里的脚本从布局表 layout.py 生成（素材转换 -> build_scene.py -> make_prebuilt.py -> Unity 打包），见 README.md。
game_map(id=8000201, dir="maps/temple")

# 关卡：线路 levels/temple.json 由 tools/make_level.py 生成（四波：中庭 + 偏院 -> 广场（玩家背后）-> 台基 -> 精英 + 近战）。
# 怪物混用 example_stage 的"试作兵"（40011，所以 mod.json 里 requires example_stage）与第 1 幕原版的近战 / 远程 / 精英。
# 关 id 8100103：8 开头，第 2 位 = 幕（1），百位 = 游戏类型（1 = 歼灭）。like 用第 1 幕第 1 个关序的原版关 1101177。
# insert_before=1：在第 1 幕原第 1 关之前插入一个只含这一关的新关序。example_stage 的试炼房间（8100102）也是 insert_before=1，
# 本 mod 依赖它、加载在后，所以顺序是：试炼房间 -> 古寺庭院 -> 原版第 1 关……（同一个 k 按声明 / 加载顺序紧挨着排）。
level(id=8100103, map=8000201,
      rooms=[(1, "levels/temple.json")],
      layer=1, insert_before=1, weight=100, like=1101177,
      name={"SimpleCN": "古寺庭院", "English": "Temple Courtyard"})
