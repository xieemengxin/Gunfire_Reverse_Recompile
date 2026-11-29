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
