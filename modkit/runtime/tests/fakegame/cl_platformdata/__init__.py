def IsRunPCData():
    return True


from . import pc


g_MonsterConfigModule = {}


def GetMonsterConfig(iDataSID):
    if iDataSID not in g_MonsterConfigModule:
        if not pc.ValidMonsterConfig(iDataSID):
            return None
        import importlib
        g_MonsterConfigModule[iDataSID] = importlib.import_module('cl_platformdata.pc.monsterconfig.c%d' % iDataSID)
    return g_MonsterConfigModule[iDataSID].CMonsterData
