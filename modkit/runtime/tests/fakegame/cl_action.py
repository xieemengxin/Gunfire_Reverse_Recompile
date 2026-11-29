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


def PerformDamage(oSkill, dPerformArgs, dArgs=None):
    g_Calls.append(('PerformDamage', oSkill.m_Update.get('CurVID'), dict(dPerformArgs)))


def PushMoveVictim(oSkill, vStart, fSpeed, fMaxDis, *args, **kw):
    g_Calls.append(('PushMoveVictim', oSkill.m_Update.get('CurVID'), fSpeed, fMaxDis))


def PerformThumpMonster(oSkill, iProp, iTime, iClient, *args):
    g_Calls.append(('PerformThumpMonster', oSkill.m_Update.get('CurVID'), iProp, iTime))


def AttackerAddState(oSkill, iState, iTime, iWithPF, dArgs):
    g_Calls.append(('AttackerAddState', iState, iTime, iWithPF))


g_AttrChanges = []      # 测试读：[(英雄, 属性, 万分比, 加值, 生命周期键)]


def CommonChangeAttr(oTarget, oLifeCycle, sAttr, iMul, iAdd, iPreExclude=0):
    g_AttrChanges.append((oTarget, sAttr, iMul, iAdd, oLifeCycle.Key() if hasattr(oLifeCycle, 'Key') else oLifeCycle))
