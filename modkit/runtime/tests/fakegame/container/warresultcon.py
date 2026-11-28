class CPlayerInfo(object):
    def __init__(self):
        self.m_WP = {}

    def LevelReport(self, dInfo):
        for iWeapon, iValue in dInfo['Report']['Weapon'].items():
            self.m_WP[iWeapon] = self.m_WP.get(iWeapon, 0) + iValue


class CSingleWarInfo(object):
    def __init__(self):
        self.m_Data = {}

    def DealLevelReport(self, dInfo):
        self.m_Data['WP'] = dInfo['Weapon']
        self.m_Data['TM'] = dict((k, {'WP': m.get('Weapon', [])}) for k, m in dInfo.get('Team', {}).items())
