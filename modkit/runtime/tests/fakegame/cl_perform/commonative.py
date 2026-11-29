PF_TYPE_COMMON = 0x8009


class CPerform(object):
    m_SID = 0
    m_Name = ''
    m_PFType = PF_TYPE_COMMON
    m_ExtPerform = ()
    m_BaseAttrData = {}
    m_ExtSynAttr = {}
    m_CheckForbid = -1
    m_ForbidRule = 0
    m_PassRule = {}

    def CanUse(self, oWarrior, dInfo):
        return 1
