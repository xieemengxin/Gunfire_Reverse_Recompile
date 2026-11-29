class CPlayerInfo(object):
    m_DefaultHeroData = {'PT': 0, 'WP': {}}

    def __init__(self):
        self.m_WP = {}
        self.m_KBD = {}
        self.m_HeroData = {}

    def AddNewDataKey(self, dDefault, dData):
        for k, v in dDefault.items():
            dData[k] = dict(v) if isinstance(v, dict) else v

    def GetHeroData(self, iHero):
        if iHero not in self.m_HeroData:
            self.m_HeroData[iHero] = {}
            self.AddNewDataKey(self.m_DefaultHeroData, self.m_HeroData[iHero])
        return self.m_HeroData[iHero]

    def AddKillBossDetail(self, dData, dReport):
        for iSID, iCnt in dReport.get('KillBossDetail', {}).items():
            dData[iSID] = dData.get(iSID, 0) + iCnt

    def LevelReport(self, dInfo):
        for iWeapon, iValue in dInfo['Report']['Weapon'].items():
            self.m_WP[iWeapon] = self.m_WP.get(iWeapon, 0) + iValue


class CSingleWarInfo(object):
    def __init__(self):
        self.m_Data = {}

    def DealWarReport(self, dInfo):
        self.m_Data['HE'] = dInfo['Hero']
        self.m_Data['TM'] = dict((k, m.get('Hero')) for k, m in dInfo.get('Team', {}).items())

    def DealLevelReport(self, dInfo):
        self.m_Data['WP'] = dInfo['Weapon']
        self.m_Data['TM'] = dict((k, {'WP': m.get('Weapon', [])}) for k, m in dInfo.get('Team', {}).items())
