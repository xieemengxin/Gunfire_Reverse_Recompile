class CWeaponIllustration(object):
    def __init__(self):
        self.m_HeroItem = {}

    def UpdateWarData(self, dInfo):
        for iWeapon, dAna in dInfo['WeaponAna'].items():
            self.m_HeroItem.setdefault(dAna.get('HeroSID', 0), {})[iWeapon] = dAna

