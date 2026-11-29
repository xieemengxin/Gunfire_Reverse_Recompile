from cl_only import ReadOnly

g_ItemPath = ReadOnly({1002: 'weapon', 1003: 'weapon', 1004: 'weapon', 1202: 'weapon', 4502: 'bullet'})
g_WeaponUnlock = ReadOnly((1002, 1003, 1202))
g_WeaponLock = ReadOnly((1004,))
g_WeaponPut = ReadOnly({1002: 1, 1003: 1, 1004: 1, 1202: 1})
g_WeaponInternalPut = ReadOnly([1002, 1003, 1202])
g_WeaponTypeBySID = ReadOnly({1002: 1, 1003: 1, 1004: 2, 1202: 4})
g_WeaponSIDByType = ReadOnly({1: [1002, 1003], 2: [1004], 4: [1202]})
g_WeaponClassifyTag = ReadOnly({10: [1002, 1003], 11: [1002]})

g_TalentLibrary = ReadOnly({101: {2025: 10, 2026: 10}})

g_State = ReadOnly((1002, 1003, 20026))        # 状态号表（真游戏 pc/__init__.py:4633 的元组）


def GetTalentLibrary():
    return g_TalentLibrary


g_PerformPath = ReadOnly({9002: 'attack', 9404: 'attack', 1329: 'careerpf', 1331: 'careerpf', 1332: 'careerpf', 1330: 'careerpf', 1334: 'careerpf', 1434: 'throw', 1435: 'throw', 13801: 'weaponenhance', 13802: 'weaponenhance', 13803: 'weaponenhance'})


def GetItemPath(sid):
    return g_ItemPath.get(sid)


def GetWeaponPut():
    return g_WeaponPut


def GetWeaponInternalPut():
    return g_WeaponInternalPut


def GetUnlockWeapon():
    return g_WeaponUnlock


def GetPerformPath(sid):
    return g_PerformPath.get(sid)


g_MonsterConfigModule = ReadOnly([2101, 2102, 2182])
g_MonsterAttrClassify = ReadOnly({2101: 3})
g_MonsterFlaw = {}
g_MonsterFlawRange = {45: [2101, 2102], 30: [2102]}
g_WeaknessFlawMonster = [2101]
g_ShareFlawCountMonster = []
g_ImmuneExecuteMonster = [2102]


def ValidMonsterConfig(iDataSID):
    return iDataSID in g_MonsterConfigModule


def GetMonsterAttrClassify():
    return g_MonsterAttrClassify


def GetMonsterFlaw():
    global g_MonsterFlaw
    if not g_MonsterFlaw:
        g_MonsterFlaw = {2101: {'KillLine': 5000, 'Coldtime': lambda *a: 300}}
    return g_MonsterFlaw
