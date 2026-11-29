class CWarrior(object):
    def __init__(self, iID=1):
        self.m_ID = iID
        self.m_ForbidRuleInfo = {}
        self.died = 0

    def Die(self, iAttack, oReason):
        self.died += 1

    def LeaveScene(self, iNewScene):
        return iNewScene

    def Forbid(self, iRule, sReason):
        self.m_ForbidRuleInfo.setdefault(iRule, {})[sReason] = 1

    def UnForbid(self, iRule, sReason):
        dRule = self.m_ForbidRuleInfo.get(iRule, {})
        dRule.pop(sReason, None)
        if not dRule:
            self.m_ForbidRuleInfo.pop(iRule, None)
