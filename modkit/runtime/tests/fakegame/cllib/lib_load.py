# 假的资源读取：数据放在 DATA 里（真游戏从资源包读 JSON）
import copy

DATA = {}


def LoadResource(sResource, sFile, sSuffix):
    key = (sResource, sFile)
    if key not in DATA:
        raise Exception('resourcefail %s %s' % key)
    return copy.deepcopy(DATA[key])


def Reset():
    DATA.clear()
    DATA[('', 'levelconf')] = {
        '1100001': {'map': 1110001, 'arealine': {'1': {'h_1': 100}}, 'topology': [[1]]},
        '1101177': {'map': 1110103, 'arealine': {'11': {'11_a': 100, '11_b': 0}, '9': {'9_a': 100}, '99': {}},
                    'topology': [[11, 9]], 'roundfilter': {'Round1': 0}},
        '1101178': {'map': 1110103, 'arealine': {'2': {'2_a': 100}, '99': {}}, 'topology': [[2]]},
        '1201001': {'map': 1120101, 'arealine': {'1': {'x_a': 100}}, 'topology': [[1]]},
    }
    DATA[('1110103', 'levelinfo')] = {
        '1101177': {'Difficult': 1, 'MonsterAttrAdj': [['Att', 0, 0]],
                    'SpawnRule': [{'Action': [{'func': 12, 'param': [1, 2]}], 'Cond': {}}]},
    }
    DATA[('', 'residx')] = {'1110103/mapinfo.json': 'data10', '1110103/levelinfo.json': 'data10', '1110103.pxsc': 'data10', 'levelconf.json': 'data1'}
    DATA[('1110103', 'mapinfo')] = {'newconfig': 1}
    DATA[('1120101', 'levelinfo')] = {}
    DATA[('1120101', 'mapinfo')] = {'newconfig': 1}
    DATA[('1110001', 'levelinfo')] = {}
    DATA[('1110001', 'mapinfo')] = {'newconfig': 1}
    for name in ('11_a', '11_b', '9_a', '2_a'):
        DATA[('1110103', name)] = {'area': int(name.split('_')[0]), 'monsterspawn': {}, 'SpawnRule': []}
    DATA[('1120101', 'x_a')] = {'area': 1, 'monsterspawn': {}, 'SpawnRule': []}
    DATA[('1110001', 'h_1')] = {'area': 1, 'monsterspawn': {}, 'SpawnRule': []}


Reset()


# ---- 资源包表（C_logic.SetResourcePackage 整表替换）----
g_ResourcePath = './Gunfire Reborn_Data/StreamingAssets/game'
SET_RESOURCE_PATH_CALLS = []


def SetResourcePath(sPath):
    # 与真实 lib_load.SetResourcePath 相同的流程：先放 residx，读 residx，再放整表
    global g_ResourcePath
    import C_logic
    g_ResourcePath = sPath
    SET_RESOURCE_PATH_CALLS.append(sPath)
    d = {'residx.txt': 'data0'}
    C_logic.SetResourcePackage(d)
    for k, v in LoadResource('', 'residx', 'json').items():
        fk = k.replace('/', '.')
        if 'json' in fk:
            fk = fk.replace('json', 'txt')
        d[fk] = v
    C_logic.SetResourcePackage(d)
