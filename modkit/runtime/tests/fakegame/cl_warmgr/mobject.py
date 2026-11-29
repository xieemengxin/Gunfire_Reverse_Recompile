class CWarManager(object):
    m_MaxLayer = 3

    def GetBaseLayer(self, iLayerNum):
        return iLayerNum

    def GetMaxLayer(self):
        return self.m_MaxLayer

    m_Heroes = {}      # pid -> 英雄对象（测试里填）
    g_Records = []

    def GetHeroByPlayer(self, pid):
        return self.m_Heroes.get(pid)

    def CreateWarEndReport(self, pid, iType, bGiveUpRecord):
        oHero = self.GetHeroByPlayer(pid)
        return {'Hero': oHero.m_SID, 'Type': iType, 'WeaponAna': {1002: {'HeroSID': oHero.m_SID, 'UT': 3}}}

    def CreatePhaseEndReport(self, pid, iType, iLeaveType=0):
        return {'Hero': self.GetHeroByPlayer(pid).m_SID}

    def CreateLevelEndReport(self, pid, iType, iLeaveType=0):
        return {'Hero': self.GetHeroByPlayer(pid).m_SID, 'WeaponAna': {}}

    def HandleRecordReport(self, pid, dReport):
        self.g_Records.append((pid, dReport))
        return 'saved'
