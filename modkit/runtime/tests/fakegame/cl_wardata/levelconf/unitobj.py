class CBaseJsonUnit(dict):
    m_TransferKeys = ()

    def __init__(self, data):
        super(CBaseJsonUnit, self).__init__({})
        self.AddConfigData(data)

    def __setitem__(self, key, val):
        if key in self:
            return None
        dict.__setitem__(self, key, val)

    def AddConfigData(self, data):
        for key, val in data.items():
            if key in self.m_TransferKeys:
                dict.__setitem__(self, key, self.TransferConfig(key, val))
            else:
                dict.__setitem__(self, key, val)


class CLevelJsonUnit(CBaseJsonUnit):
    m_TransferKeys = 'SpawnRule'

    def TransferConfig(self, key, val):
        for dSpawn in val:                     # 与真实代码一样原地改 param：同一份 JSON 转两次会出错
            for dAction in dSpawn['Action']:
                assert not isinstance(dAction['param'], tuple), 'transferred twice'
                dAction['param'] = tuple(dAction['param'])
        return val


class CMapJsonUnit(CBaseJsonUnit):
    pass


class CLineJsonUnit(CBaseJsonUnit):
    m_TransferKeys = ('SpawnRule',)

    def TransferConfig(self, key, val):
        return val
