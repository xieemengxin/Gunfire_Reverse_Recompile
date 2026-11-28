class CWeaponIllustration(object):
    def __init__(self):
        self.m_HeroItem = {}

    def UpdateWarData(self, dInfo):
        for iWeapon, dAna in dInfo['WeaponAna'].items():
            self.m_HeroItem.setdefault(dAna.get('HeroSID', 0), {})[iWeapon] = dAna


class CMonsterIllustration(object):
    def __init__(self):
        self.m_Killed = {}

    def UpdateWarBackData(self, dKilled):
        for iMonster, iCnt in dKilled.items():
            self.m_Killed[iMonster] = self.m_Killed.get(iMonster, 0) + iCnt
        return list(dKilled)
