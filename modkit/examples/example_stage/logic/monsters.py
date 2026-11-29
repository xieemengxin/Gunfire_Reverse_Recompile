from gfmod import monster


# 新怪物"试作兵"：以魔化左弩兵（21013）为底，血量大幅提高、跑得明显更快，外观是自己的模型 assets/grunt：品红色的"大头"（头放大 2.5 倍），
# 一眼能和原版的蓝色左弩兵区分开。模型目录由 tools/make_grunt.py 从原版模型 2101（`gfmod export monster 2101`）改出来。
# 没写 Config，所以它是 base 的"变体"：沿用 base 的种类编号（DataSID），遗物 / 词条、属性分类、破绽等按种类的规则都与 base 一致。
# 声明了 model 就有自己的模型号（= sid + 10000 = 50011）；model.json 的 motion（2101）指明骨架、动画、碰撞胶囊沿用哪个原版模型。
# 类体里写的是"实例层"（cl_wardata.w3001 里的 CMonsterData<SID>）的属性，dict 与 base 递归合并，只写与 base 不同的部分；
# 嵌套类 Config（要改技能、行为树、AI 表时才写；模型号用 model，不要写 m_Shape）会让它带一份自己的模板，种类编号仍沿用 base 的。
@monster(sid=40011, base=21013, name={"SimpleCN": "试作兵", "English": "Prototype Grunt"}, model="assets/grunt")
class ProtoGrunt:
    m_BaseAttrInfo = {1: {'HPMax': 120000, 'MoveSpeed': 240}}      # 原版 1 级约 10800 血、移速 100
    m_RunSpeedUpMul = 12000                                         # 原版 5000
    # base（魔化左弩兵 21013）本身不掉金币：它的奖励表里没有 101 这一项，普通左弩兵 21011 才有。
    # 这里按周目补上（只写要加的项，其余与 base 合并）：101 = 金币，(掉落概率万分比, 份数)。
    m_Reward = {1: {101: (10000, 3)}, 2: {101: (10000, 4)}, 3: {101: (10000, 5)}}
