GAMETYPE_DESTROY = 1


def _pool(store, weight=None):
    return {'Ratio': (100, 0, 0), 'NormalStore': tuple(store), 'MediumStore': (), 'HardStore': (),
            'NormalFilter': dict((s, {'PlayerCnt': 0, 'RoundInfo': {}, 'UnSpawnRuleInfo': [], 'ChooseAction': None}) for s in store),
            'NormalWeight': {GAMETYPE_DESTROY: 100}, 'MediumWeight': {}, 'HardWeight': {},
            'LevelChooseWeight': dict((s, 10) for s in store)}


class CLevelCtrlElement(object):
    m_LevelCtrlConf = {
        1: {'CtrlSize': 2, 'HallInfo': 1100001, 'BossInfo': {'BossStore': {1101009: 10}},
            'CtrlInfo': {1: _pool([1101177, 1101178]), 2: _pool([1101178])}},
        2: {'CtrlSize': 1, 'HallInfo': 1200001, 'BossInfo': {'BossStore': {}},
            'CtrlInfo': {1: _pool([1201001])}},
    }
