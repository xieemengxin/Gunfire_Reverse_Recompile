from gfmod import monster


# 新怪物"试作兵"：以魔化左弩兵（21013）为底，血量大幅提高、跑得明显更快，外观是自己的模型 assets/grunt：品红色的"大头"（头放大 2.5 倍），
# 一眼能和原版的蓝色左弩兵区分开。模型目录由 tools/make_grunt.py 从原版模型 2101（`gfmod export monster 2101`）改出来。
# 它是 base 的"变体"：实例层与模板的数值从 base 来，但种类号是自己的 40011（= sid），不算作魔化左弩兵那一种怪（成就 / 任务 / 图鉴都不会把它记成 2101）。
# 按种类的规则由平台按档位登记到 40011 下：tier="normal"（普通档：属性分类等取普通档的缺省；不写也是普通——随 base 的档位）。
# 破绽（处决者 218 的机制）要自己声明，不写就没有：这里照原版左弩兵（种类 2101）那一行，没写的项取普通档的缺省（与 2101 相同）；
# 原版的失衡概率是公式，平台要求写数字，取原版 18 个普通种类用的 3000（30%）。
# 声明了 model 就有自己的模型号（= sid + 10000 = 50011）；model.json 的 motion（2101）指明骨架、动画、碰撞胶囊沿用哪个原版模型。
# 类体里写的是"实例层"（cl_wardata.w3001 里的 CMonsterData<SID>）的属性，dict 与 base 递归合并，只写与 base 不同的部分；
# 嵌套类 Config（要改技能、行为树、AI 表时才写；模型号用 model，不要写 m_Shape）覆盖模板层（模板 = base 模板的子类，登记在 40011 下）。
@monster(sid=40011, base=21013, name={"SimpleCN": "试作兵", "English": "Prototype Grunt"}, model="assets/grunt",
         tier="normal", flaw={"size": 80, "unbalance_prob": 3000})
class ProtoGrunt:
    m_BaseAttrInfo = {1: {'HPMax': 120000, 'MoveSpeed': 240}}      # 原版 1 级约 10800 血、移速 100
    m_RunSpeedUpMul = 12000                                         # 原版 5000
    # base（魔化左弩兵 21013）本身不掉金币：它的奖励表里没有 101 这一项，普通左弩兵 21011 才有。
    # 这里按周目补上（只写要加的项，其余与 base 合并）：101 = 金币，(掉落概率万分比, 份数)。
    m_Reward = {1: {101: (10000, 3)}, 2: {101: (10000, 4)}, 3: {101: (10000, 5)}}
