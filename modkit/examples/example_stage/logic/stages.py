from gfmod import game_map, level

# 新关卡：地图 1110103 上，用原版第一幕第 1 个关序池里的 1101177 导出（gfmod export level 1101177 -o ...）改出来。
# levels/9_1100001.json 里把"魔化左弩兵"的刷怪配置（CustomAI 里 BaseSID 2101 的 MonsterSID）从 21011 换成了新怪 40011。
# exclusive=False、weight=10：加进第 1 关序的候选池里，权重与原版关相同，和原版关一样随机抽到；下面的试炼房间是另外插在它前面的一关。
level(id=8100101, map=1110103,
      rooms=[(11, "levels/11_0009001.json"),
             (9, "levels/9_1100001.json")],
      layer=1, slot=1,
      weight=10, exclusive=False,
      like=1101177,
      info="levels/levelinfo.json",
      topology=[[11, 9]],
      name={"SimpleCN": "试作兵试炼", "English": "Prototype Trial"})


# 新地图：mod 自带的"试炼房间"（maps/room：28.8m x 28.8m、三个掩体、一个斜坡高台；网格碰撞 + 烘焙导航）。game_map 声明地图号与地图目录（目录里的 map.json 描述碰撞（盒子 + OBJ 网格）与导航方式；逻辑层文件是预构建的（logic/，重新生成见 tools/make_prebuilt.py）；
# client/ 下是 Unity 工具打出的场景包与资源包），格式见 modkit/docs/map_format.md。地图号取 8000000–8999999。
game_map(id=8000101, dir="maps/room")

# 放在新地图上的关卡：线路 levels/room.json 是手写的（出生点在西南角、两波"试作兵"刷在东侧（第二波有三只在东南角的 2m 高台上，要沿斜坡上去）、清完怪后传送门开启）。
# 地图是新的，所以 like 必须写成一个原版关（客户端表克隆它的行、存档里换成它的 id）；levelinfo 不写 info 时取 like 关记录里的数值（难度、怪物属性调整）。
# 第 1 幕：insert_before=1 在原第 1 关之前插入一个只含这一关的新关序——原版流程完整保留，前面多出这一关（试炼房间）。
# 插入后该幕的关序整体后移一位（战斗关 4 -> 5 关），按关序的配置（怪物成长、精英数量、NPC 出现、奖励、Boss）随之平移，
# 原版每一关的体验不变，见 modkit/docs/level_insert.md。
level(id=8100102, map=8000101,
      rooms=[(1, "levels/room.json")],
      layer=1, insert_before=1, weight=100, like=1101177,
      name={"SimpleCN": "试炼房间", "English": "Trial Room"})
