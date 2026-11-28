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
