class CWarrior(object):
    def __init__(self, iID=1):
        self.m_ID = iID
        self.m_ForbidRuleInfo = {}
        self.died = 0
        self.m_ModHero = 0
        self.calls = {}

    def Call_Out(self, func, iDelay, sFlag):
        self.calls[sFlag] = (func, iDelay)

    def Remove_Call_Out(self, sFlag):
        self.calls.pop(sFlag, None)

    def run_call(self, sFlag):
        func, _ = self.calls.pop(sFlag)
        func()

    def Die(self, iAttack, oReason):
        self.died += 1
        self.m_Dead = 1

    def IsDead(self):
        return bool(getattr(self, 'm_Dead', 0))

    def LeaveScene(self, iNewScene):
        return iNewScene

    def Forbid(self, iRule, sReason):
        self.m_ForbidRuleInfo.setdefault(iRule, {})[sReason] = 1

    def UnForbid(self, iRule, sReason):
        dRule = self.m_ForbidRuleInfo.get(iRule, {})
        dRule.pop(sReason, None)
        if not dRule:
            self.m_ForbidRuleInfo.pop(iRule, None)
