class CUnlockProgressContainer(object):
    def __init__(self):
        self.m_AllKillMonsterInfo = {}

    def LevelReport2(self, who, dAddAllKillMonsterInfo):
        for iMonsterSID, dInfo in dAddAllKillMonsterInfo.items():
            self.m_AllKillMonsterInfo[iMonsterSID] = dInfo
