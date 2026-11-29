# 假的 cl_perform.attack：武器技能（@skill(kind="shoot" / "charge" / "continuous")）的三个基类，字段照真游戏
PF_TYPE_ATTACK = 8192
PF_TYPE_SHOOT = PF_TYPE_ATTACK | 1
PF_TYPE_CONSHOOT = PF_TYPE_ATTACK | 3
PF_TYPE_CHARGE = PF_TYPE_ATTACK | 4
g_Calls = []


class CPerform(object):
    m_SID = 0
    m_Name = '射击'
    m_PFType = PF_TYPE_SHOOT
    m_BulletUse = 1
    m_ExtPerform = ()
    m_BaseAttrData = {}
    m_CheckForbid = 1001
    m_ForbidRule = 0
    m_PassRule = {}

    def CanUse(self, oWarrior, dData):
        return 1

    def TrueUsePerform(self, oWarrior, oSkill):
        g_Calls.append(('TrueUsePerform', self.m_SID))


class CContinuousPerform(CPerform):
    m_Name = '持续射击'
    m_PFType = PF_TYPE_CONSHOOT


class CChargePerform(CPerform):
    m_Name = '蓄力射击'
    m_PFType = PF_TYPE_CHARGE
