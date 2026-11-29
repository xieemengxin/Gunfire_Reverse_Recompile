# 假的 cl_modeldefine：按模型号取碰撞胶囊 / 寻路半径等（真游戏里是 655 项的写死字典）
g_ModelDefine = {
    1001: {'Physx': (0.4, 1.8), 'NavMesh': (0.6, 1.8), 'Jump': (12.0, 1.0, (0, 0, 0)), 'Thump': (0.0, 0.0), 'Dodge': (10, 40, 50), 'FixedTopHeight': 1.5},
    2101: {'Physx': (0.3, 0.7), 'NavMesh': (0.3, 0.7), 'Jump': (12.0, 0.4, (19, 26, 0)), 'Thump': (0.23, 1.0), 'Dodge': (11, 44, 69), 'FixedTopHeight': 1.5},
    2102: {'Physx': (0.4, 1.0), 'NavMesh': (0.4, 1.0), 'Jump': (10.0, 1.0, (0, 0, 0)), 'Thump': (0.0, 0.0), 'Dodge': (10, 40, 50), 'FixedTopHeight': 1.0},
    3083: {'Physx': (0.9, 1.9), 'NavMesh': (0.9, 1.9), 'Jump': (10.0, 1.0, (0, 0, 0)), 'Thump': (0.0, 0.0), 'Dodge': (10, 40, 50), 'FixedTopHeight': 0.6},
}


def GetModelDefine(iSID, sKey):
    if iSID not in g_ModelDefine:
        return None
    if sKey not in g_ModelDefine[iSID]:
        return None
    return g_ModelDefine[iSID][sKey]


def IsValidModelShape(iSID):
    return iSID in g_ModelDefine
