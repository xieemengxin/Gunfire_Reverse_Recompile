from gfmod import level

# 放"酸蚀重甲"的关卡：地图 1110103 上、按原版关 1101177（第 1 幕第 1 关序池里的一关）改的线路（tools/make_line.py 生成）：
# 第 9 号房间的第一波改成必刷 1 只酸蚀重甲（40101），其余与原版相同。
# 线路里的写法（与 example_stage 的"试作兵"同一个机制，见 modkit/docs/monster_from_scratch.md「放进关卡」）：
#   刷怪区 AssignSID = {分类: [BaseSID]}、CustomAI[BaseSID] = {..., "MonsterSID": 40101, "DefCnt": 1}；BaseSID 要在该周目 / 幕的刷怪池里
#   （荒漠泰坦 2182 只在第 2、5 幕的池里，所以第 1 幕借"马头锐士" 2123 的位置），真正创建的是 MonsterSID。
# exclusive=False、weight=10：和原版关一样随机抽到；只想测它时改成 exclusive=True（第 1 关序只剩这一关）。
level(id=8100111, map=1110103,
      rooms=[(11, "levels/11_0009001.json"),
             (9, "levels/9_brute.json")],
      layer=1, slot=1,
      weight=10, exclusive=False,
      like=1101177,
      info="levels/levelinfo.json",
      topology=[[11, 9]],
      name={"SimpleCN": "酸蚀重甲的伏击", "English": "Juggernaut Ambush"})
