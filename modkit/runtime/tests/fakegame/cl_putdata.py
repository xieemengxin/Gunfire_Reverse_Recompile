import cl_only
from cl_commondefines import PUT_WEAPON
from cl_platformdata import pc

g_PutInfo = cl_only.ReadOnly({PUT_WEAPON: pc.g_WeaponPut})
g_InterTestInfo = cl_only.ReadOnly({PUT_WEAPON: pc.g_WeaponInternalPut})
g_AllPutWeapon = []


def GetNewPutState(iType, iSID):
    if cl_only.g_IsStableRun:
        return bool(g_PutInfo[iType].get(iSID))
    return iSID in g_InterTestInfo.get(iType, ())


def Init():
    global g_AllPutWeapon
    g_AllPutWeapon = [s for s in g_PutInfo[PUT_WEAPON] if GetNewPutState(PUT_WEAPON, s)]


def GetAllPutWeapon():
    return g_AllPutWeapon


Init()
