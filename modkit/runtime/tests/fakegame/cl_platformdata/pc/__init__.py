from cl_only import ReadOnly

g_ItemPath = ReadOnly({1002: 'weapon', 1003: 'weapon', 1004: 'weapon', 4502: 'bullet'})
g_WeaponUnlock = ReadOnly((1002, 1003))
g_WeaponLock = ReadOnly((1004,))
g_WeaponPut = ReadOnly({1002: 1, 1003: 1, 1004: 1})
g_WeaponInternalPut = ReadOnly([1002, 1003])
g_WeaponTypeBySID = ReadOnly({1002: 1, 1003: 1, 1004: 2})
g_WeaponSIDByType = ReadOnly({1: [1002, 1003], 2: [1004]})
g_WeaponClassifyTag = ReadOnly({10: [1002, 1003], 11: [1002]})

g_PerformPath = ReadOnly({9002: 'attack', 9404: 'attack'})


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
