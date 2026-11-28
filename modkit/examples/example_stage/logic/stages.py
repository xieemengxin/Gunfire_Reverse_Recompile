from gfmod import level

# 新关卡：地图 1110103 上，用原版第一幕第 1 个关序池里的 1101177 导出（gfmod export level 1101177 -o ...）改出来。
# levels/9_1100001.json 里把"魔化左弩兵"的刷怪配置（CustomAI 里 BaseSID 2101 的 MonsterSID）从 21011 换成了新怪 40011。
# exclusive=True：第一幕第 1 个关序的池里只剩这一关，所以新开一局的第一关必定进它。
level(id=8100101, map=1110103,
      rooms=[(11, "levels/11_0009001.json"),
             (9, "levels/9_1100001.json")],
      layer=1, slot=1,
      weight=100, exclusive=True,
      like=1101177,
      info="levels/levelinfo.json",
      topology=[[11, 9]],
      name={"SimpleCN": "试作兵试炼", "English": "Prototype Trial"})
