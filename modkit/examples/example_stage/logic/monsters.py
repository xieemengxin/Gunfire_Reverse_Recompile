from gfmod import monster


# 新怪物"试作兵"：以魔化左弩兵（21013）为底，血量大幅提高、跑得明显更快，外观沿用 base（实例层没有体型 / 缩放类的字段，差异只有名字和数值）。
# 没写 Config，所以它是 base 的"变体"：沿用 base 的种类编号（DataSID），遗物 / 词条、属性分类、破绽等按种类的规则都与 base 一致。
# 类体里写的是"实例层"（cl_wardata.w3001 里的 CMonsterData<SID>）的属性，dict 与 base 递归合并，只写与 base 不同的部分；
# 嵌套类 Config（要改技能、行为树、AI 表、模型号时才写）会让它带一份自己的模板，种类编号仍沿用 base 的。
@monster(sid=40011, base=21013, name={"SimpleCN": "试作兵", "English": "Prototype Grunt"})
class ProtoGrunt:
    m_BaseAttrInfo = {1: {'HPMax': 120000, 'MoveSpeed': 240}}      # 原版 1 级约 10800 血、移速 100
    m_RunSpeedUpMul = 12000                                         # 原版 5000
