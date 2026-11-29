# 只模拟击杀解锁进度按 DataSID 认目标（CL cl_progressunlock/trigger.py:44-70）


class CKillTrigger(object):
    def __init__(self, oParent, lTargets):
        self.m_Parent = oParent                     # 原版：m_Parent 是 CProgressUnlock，带 m_Game / m_Owner
        self.m_AllTarget = dict((t, [t]) for t in lTargets)
        self.m_Hits = []

    def OnKill(self, dMsgInfo):
        oTarget = self.m_Parent.m_Game.GetObject(dMsgInfo['VID'])
        if not oTarget:
            return None
        iBase = oTarget.m_DataSID
        if iBase not in self.m_AllTarget:
            return None
        self.m_Hits.append(iBase)
