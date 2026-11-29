g_Added = []


class FakeState(object):
    def __init__(self, sid):
        self.m_SID = sid
        self.enabled = 0

    def Enable(self, oTarget):
        self.enabled += 1


def AddState(oTarget, iState, iTimeType, iTime, dState, bIsFollowState=False):
    g_Added.append((getattr(oTarget, "m_ID", None), iState, iTimeType, iTime, dict(dState)))
    return FakeState(iState)
