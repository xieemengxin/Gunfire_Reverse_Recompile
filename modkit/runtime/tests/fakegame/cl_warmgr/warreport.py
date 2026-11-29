# 只模拟击杀记账（CL cl_warmgr/warreport.py:466-551、:960-990）：OnKill 对每个英雄记总击杀、按 DataSID 记 KillMonster、
# Boss 按 SID 记 KillBossDetail，再由击杀者 RecordKillMonsterInfo 按 DataSID 记 UnlockMonster


class CWarReportData(object):
    def __init__(self):
        self.m_PlayerData = {}

    def SummaryLevelInfo(self, iLevel, pid, sAttr, *tArgs, **kwargs):
        dPlayer = self.m_PlayerData.setdefault(pid, {})
        if len(tArgs) == 1:
            dPlayer[sAttr] = dPlayer.get(sAttr, 0) + tArgs[0]
        else:
            (key, val) = tArgs
            dPlayer.setdefault(sAttr, {})
            dPlayer[sAttr][key] = dPlayer[sAttr].get(key, 0) + val


class CWarReportElement(object):
    def __init__(self, oGame, lPids):
        self.m_Game = oGame
        self.m_WarReportData = CWarReportData()
        self.m_Pids = list(lPids)
        self.m_UnlockMonster = {}

    def OnKill(self, oWarMgr, oKiller, dInfo):
        oTarget = self.m_Game.GetObject(dInfo['VID'])
        if not oTarget:
            return None
        for pid in self.m_Pids:
            self.m_WarReportData.SummaryLevelInfo(1, pid, 'Kill', 1)
            self.m_WarReportData.SummaryLevelInfo(1, pid, 'KillMonster', oTarget.m_DataSID, 1)
            if getattr(oTarget, 'm_Boss', 0):
                self.m_WarReportData.SummaryLevelInfo(1, pid, 'KillBoss', 1)
                self.m_WarReportData.SummaryLevelInfo(1, pid, 'KillBossDetail', oTarget.m_SID, 1)
        self.RecordKillMonsterInfo(1, oKiller, oTarget, dInfo)

    def RecordKillMonsterInfo(self, iLevel, oHero, oMonster, dMsgInfo):
        self.m_UnlockMonster[oMonster.m_DataSID] = self.m_UnlockMonster.get(oMonster.m_DataSID, 0) + 1
