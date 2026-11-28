from gfmod import monster


# 新怪物"试作兵"：以魔化左弩兵（21013）为底，血量大幅提高、跑得更快，外观沿用 base。
# 类体里写的是"实例层"（cl_wardata.w3001 里的 CMonsterData<SID>）的属性，dict 与 base 递归合并，只写与 base 不同的部分；
# 嵌套类 Config 覆盖"模板层"（monsterconfig 的 CMonsterData：技能、行为树、AI 表……），这里不需要改，留空即沿用 base 的。
@monster(sid=40011, base=21013, name={"SimpleCN": "试作兵", "English": "Prototype Grunt"})
class ProtoGrunt:
    m_BaseAttrInfo = {1: {'HPMax': 120000, 'MoveSpeed': 150}}      # 原版 1 级约 10800 血、移速 100
    m_RunSpeedUpMul = 8000                                          # 原版 5000
