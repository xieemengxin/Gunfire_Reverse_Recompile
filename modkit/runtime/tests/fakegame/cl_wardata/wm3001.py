GAMETYPE_DESTROY = 1


def _pool(store, weight=None):
    return {'Ratio': (100, 0, 0), 'NormalStore': tuple(store), 'MediumStore': (), 'HardStore': (),
            'NormalFilter': dict((s, {'PlayerCnt': 0, 'RoundInfo': {}, 'UnSpawnRuleInfo': [], 'ChooseAction': None}) for s in store),
            'NormalWeight': {GAMETYPE_DESTROY: 100}, 'MediumWeight': {}, 'HardWeight': {},
            'LevelChooseWeight': dict((s, 10) for s in store)}


FIGHT, HIDE, HALL, BOSS = 3, 4, 1, 2


def _layer(size, hall, boss, pools):
    return {
        'CtrlSize': size, 'HallInfo': hall, 'BossInfo': {'BossStore': boss}, 'CtrlInfo': pools, 'NpcInfo': {'shop': {1005: 10}},
        'LayerChoose': {1: {10: (2.0, 1.0, 0, 99, dict((s, 10 * s) for s in pools), dict((s, 1) for s in pools)),
                            11: (1.0, 0.0, 0, 99, {}, {})}},
        'BaseGrade': {0: {HALL: (0, 0), BOSS: (10, 0), FIGHT: dict((s, (s * 2 - 1, 0)) for s in pools),
                          HIDE: dict((s, (s * 2, 0)) for s in pools)}},
        'MonsterAttAdjust': {0: {HALL: ['h'], BOSS: ['b'], FIGHT: dict((s, ['f%d' % s]) for s in pools)}},
        'EliteAttAdjust': {0: {FIGHT: dict((s, ['e%d' % s]) for s in pools)}},
        'ItemChoose': 1001,
    }


class CLevelCtrlElement(object):
    m_LevelCtrlConf = {
        1: _layer(2, 1100001, {1101009: 10}, {1: _pool([1101177, 1101178]), 2: _pool([1101178])}),
        2: _layer(1, 1200001, {}, {1: _pool([1201001])}),
    }
    m_ChooseItem = {1001: {(1, 1): {'W': 'a'}, (1, 2): {'W': 'b'}}, 1002: {(2, 1): {'W': 'c'}}}
    m_LayerAndLevelMap = {}


class CMonsterSuperElement(object):
    m_SuperConfig = {'Default': {FIGHT: {1: {'ChooseRatio': 1, 'LevelConfig': {1: {'L': 'one'}, 2: {'L': 'two'}}},
                                         2: {'ChooseRatio': 1, 'LevelConfig': {1: {'L': 'x'}}}}}}


class CMonsterRelicElement(object):
    m_Config = {'LevelDropLimit': {(1, 2): 2, (2, 1): 3}, 'Other': 1}


class CConquerElement(object):
    m_Config = {'PlusLevel': {(1, 2): 1, (2, 1): 1}, 'EndlessLevel': {(1, 1): 1}, 'LevelMonster': {(0, 1, 2): [1], (0, 2, 1): [2]}}


class CRegroupRelicElement(object):
    m_Config = {'ExtLotteryNpc': [(1, 2), (2, 1)]}


class CBackpackElement(object):
    m_Config = {'ExtraS7ShopNpc': {1: {2: 1}, 2: {1: 1}}}


class CDiceElement(object):
    m_Config = {'ExtraDiceShop': {1: {1: 1}, 2: {1: 1}}}
