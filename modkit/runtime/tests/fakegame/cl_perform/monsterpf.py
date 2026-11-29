# 假的 cl_perform.monsterpf：怪物技能的基类（字段照真游戏 cl_perform/monsterpf.py）
PF_TYPE_MONSTERACT = 32768 | 6
FORBID_MONSTERPF = 1018


class CPerform(object):
    m_SID = 0
    m_Name = ''
    m_PFType = PF_TYPE_MONSTERACT
    m_CheckForbid = FORBID_MONSTERPF
    m_ElementType = 2048
    m_UseHeight = 0
    m_SkillShotType = 0
    m_AttackType = 1
    m_CacheAttr = []
    m_ExtPerform = ()
    m_BaseAttrData = {}
    m_ForbidRule = 0

    def CanUse(self, oWarrior, dInfo):
        return 1

    # 实例接口（真游戏 cl_perform/mobject.CPerform：怪物 InitPerform 逐个 AddPerform(技能, 等级) 建实例并启用）；与 fakemonster.FakeMonsterSkill 相同
    def __init__(self, oOwner, iLevel):
        self.m_Owner = oOwner.m_ID
        self.m_Level = iLevel
        self.m_Enable = 0
        self.m_Item = 0

    def Enable(self, oWarrior, iNotify=0):
        self.m_Enable = 1

    def Disable(self, oWarrior, iNotify=1, iReleaseFlag=0):
        self.m_Enable = 0

    def SetLevel(self, oWarrior, iLevel):
        self.m_Level = iLevel

    def Release(self):
        pass

    def GetAttDistance(self):
        return self.m_BaseAttrData.get('AttDistance', 0)
