class CWarManager(object):
    m_MaxLayer = 3            # CL mobject.py:838-852 InitMaxLayer：缺省 3，有进度（周目 / 轮回 > 1 或到过第 3 层）是 4
    m_IsFinalLayer = False    # CL mobject.py:896-905：无尽的最终层（NpcSetEndlessFinalLayer 把 m_MaxLayer 设成"当前层 + 1"）

    def GetBaseLayer(self, iLayerNum):
        return iLayerNum

    def GetMaxLayer(self):
        return self.m_MaxLayer

    def IsFinalLayer(self):
        return self.m_IsFinalLayer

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
        # 队伍表：键是英雄对象号，每项的 Hero 是 oTeamHero.m_SID（CL mobject.py:1907-1916）
        dTeam = dict((100 + p, {'Hero': o.m_SID, 'pid': p, 'Name': ''}) for p, o in self.m_Heroes.items())
        return {'Hero': self.GetHeroByPlayer(pid).m_SID, 'WeaponAna': {}, 'Team': dTeam}

    def HandleRecordReport(self, pid, dReport):
        self.g_Records.append((pid, dReport))
        return 'saved'
