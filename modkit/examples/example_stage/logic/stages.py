from gfmod import game_map, level

# 新关卡：地图 1110103 上，用原版第一幕第 1 个关序池里的 1101177 导出（gfmod export level 1101177 -o ...）改出来。
# levels/9_1100001.json 里把"魔化左弩兵"的刷怪配置（CustomAI 里 BaseSID 2101 的 MonsterSID）从 21011 换成了新怪 40011。
# exclusive=False、weight=5：加进池里但不独占，权重比原版关（10）还小，只是偶尔出现；第一关主要给下面的新地图用。
# 想让第一关必定进它（测试用）可改成 exclusive=True，副作用见 README。
level(id=8100101, map=1110103,
      rooms=[(11, "levels/11_0009001.json"),
             (9, "levels/9_1100001.json")],
      layer=1, slot=1,
      weight=5, exclusive=False,
      like=1101177,
      info="levels/levelinfo.json",
      topology=[[11, 9]],
      name={"SimpleCN": "试作兵试炼", "English": "Prototype Trial"})


# 新地图：mod 自带的"试炼房间"（maps/room：28.8m x 28.8m、三个掩体、一个斜坡高台；网格碰撞 + 烘焙导航）。game_map 声明地图号与地图目录（目录里的 map.json 描述碰撞（盒子 + OBJ 网格）与导航方式；逻辑层文件是预构建的（logic/，重新生成见 tools/make_prebuilt.py）；
# client/ 下是 Unity 工具打出的场景包与资源包），格式见 modkit/docs/map_format.md。地图号取 8000000–8999999。
game_map(id=8000101, dir="maps/room")

# 放在新地图上的关卡：线路 levels/room.json 是手写的（出生点在西南角、两波"试作兵"刷在东侧（第二波有三只在东南角的 2m 高台上，要沿斜坡上去）、清完怪后传送门开启）。
# 地图是新的，所以 like 必须写成一个原版关（客户端表克隆它的行、存档里换成它的 id）；levelinfo 不写 info 时取 like 关记录里的数值（难度、怪物属性调整）。
# 第 1 幕第 1 个关序，权重 5000（原版关 10、上面的 8100101 为 5）：新开一局第一关几乎必定进这张图。
level(id=8100102, map=8000101,
      rooms=[(1, "levels/room.json")],
      layer=1, slot=1, weight=5000, like=1101177,
      name={"SimpleCN": "试炼房间", "English": "Trial Room"})
