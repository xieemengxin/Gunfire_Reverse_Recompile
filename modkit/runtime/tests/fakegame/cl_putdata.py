import cl_only
from cl_commondefines import PUT_HERO, PUT_WEAPON
from cl_hero import pc as hero_pc
from cl_platformdata import pc

g_PutInfo = cl_only.ReadOnly({PUT_HERO: hero_pc.g_PutHero, PUT_WEAPON: pc.g_WeaponPut})
g_InterTestInfo = cl_only.ReadOnly({PUT_HERO: hero_pc.g_InternalPutHero, PUT_WEAPON: pc.g_WeaponInternalPut})
g_AllPutWeapon = []
g_AllPutHero = []


def GetPutState(iType, iSID):
    if iType not in g_PutInfo or iSID not in g_PutInfo[iType]:
        return 0
    if iType == PUT_HERO and cl_only.g_IsStableRun and iSID not in hero_pc.g_FormalPutHero:
        return 0
    return g_PutInfo[iType][iSID]


def GetNewPutState(iType, iSID):
    if cl_only.g_IsStableRun:
        return bool(g_PutInfo[iType].get(iSID))
    return iSID in g_InterTestInfo.get(iType, ())


def Init():
    global g_AllPutWeapon, g_AllPutHero
    g_AllPutWeapon = [s for s in g_PutInfo[PUT_WEAPON] if GetNewPutState(PUT_WEAPON, s)]
    g_AllPutHero = [s for s in g_PutInfo[PUT_HERO] if GetPutState(PUT_HERO, s)]


def GetAllPutWeapon():
    return g_AllPutWeapon


def GetAllPutHero():
    return g_AllPutHero


Init()
