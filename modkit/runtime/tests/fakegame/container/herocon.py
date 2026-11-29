class CHeroContainer(object):
    def __init__(self):
        self.m_Item = {}
        self.m_Added = []

    def AddDefaultHero(self):
        if 205 not in self.m_Item:
            self.AddHero(205, {}, 'default')

    def AddHero(self, iHero, dData, sReason):
        self.m_Added.append((iHero, dict(dData), sReason))
        self.m_Item[iHero] = dict(dData)

    def Save(self):
        return {'Item': dict((k, dict(v)) for k, v in self.m_Item.items()), 'Hero': 205}
