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
    # 与 SC warresultcon.py:1455-1548 同样的必填字段：Hero / Report['CurLv'] / 队友的 Hero 直接取
    def __init__(self):
        self.m_Data = {}

    def DealWarReport(self, dInfo):
        self.m_Data['FN'] = 1
        self.m_Data['HE'] = dInfo['Hero']
        if 'Report' in dInfo:
            dReport = dInfo['Report']
            self.m_Data['LA'] = dReport.get('Layer', 1)
            self.m_Data['LV'] = dReport.get('Level', 0)
            self.m_Data['CL'] = dReport['CurLv']

    def DealLevelReport(self, dInfo):
        self.m_Data['WP'] = dInfo['Weapon']
        if 'Team' in dInfo:
            self.m_Data['TM'] = dict((k, {'HE': m['Hero'], 'WP': m.get('Weapon', [])}) for k, m in dInfo['Team'].items())


class CRecentWarContainer(object):
    # warresultcon.py:1193-1284：LevelReport / WarReport 遇到新的 FightIndex 时建一条（未完成，FN=0）
    def __init__(self):
        self.m_Wars = {}
        self.m_Removed = []

    def RemoveWarByIndex(self, idx, sReason):
        if idx not in self.m_Wars:
            return None
        self.m_Removed.append((idx, sReason))
        self.m_Wars.pop(idx)

    def AddNewWar(self, iIdx):
        oNew = CSingleWarInfo()
        oNew.m_Data = {'FN': 0, 'HE': 0, 'CL': 0}
        self.m_Wars[iIdx] = oNew
        return oNew

    def LevelReport(self, dData):
        iIdx = dData['FightIndex']
        if not iIdx:
            return None
        oSingle = self.m_Wars[iIdx] if iIdx in self.m_Wars else self.AddNewWar(iIdx)
        oSingle.DealLevelReport(dData)

    def WarReport(self, dData):
        iIdx = dData['FightIndex']
        if not iIdx:
            return None
        oSingle = self.m_Wars[iIdx] if iIdx in self.m_Wars else self.AddNewWar(iIdx)
        oSingle.DealWarReport(dData)


class CWarResultContainer(object):
    # 已玩关卡（warresultcon.py:307-331）与最远到达（:383-416）
    def __init__(self):
        self.m_LevelRecord = []
        self.m_MainLevelRecord = {}
        self.m_VisitInfo = None

    def RecordHistoryLevel(self, dInfo):
        iLevelID = dInfo['Report']['LevelID']
        if iLevelID not in self.m_LevelRecord:
            self.m_LevelRecord.append(iLevelID)
        (iBaseLayer, iLevelNum) = dInfo['LayerLv']
        if 'BaseLayer' in dInfo:
            iBaseLayer = dInfo['BaseLayer']
        self.m_MainLevelRecord.setdefault(iBaseLayer, {})[iLevelNum] = iLevelID

    def UpdateVisit(self, dLevelReport):
        (iLayer, iLevelNum) = dLevelReport['LayerLv']
        self.m_VisitInfo = (iLayer, iLevelNum, dLevelReport['Report']['LevelID'])
