g_Calls = []


def CommonHeroSwitchPerform(oTarget, oLifeCycle, sType, iPerform):
    g_Calls.append(('hero_switch', sType, iPerform))
    return iPerform


def CommonSetPerformForceAttr(oTarget, oLifeCycle, iPerform, sAttr, iValue):
    g_Calls.append(('force', iPerform, sAttr, iValue))
    return iPerform


class FakeAttackSkill(object):
    def __init__(self, oHero):
        self.m_Hero = oHero

    def GetAttack(self):
        return self.m_Hero


def GetAttackerPerformAttr(oSkill, iPerform, sAttr):
    return iPerform
