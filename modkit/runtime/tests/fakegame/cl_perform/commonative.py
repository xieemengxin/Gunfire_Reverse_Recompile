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

    def GetMyItem(self):
        # 真代码 cl_perform/mobject.py:235-246：物品技能取自己的物品；m_UseCurWeapon 时退回当前主武器
        oItem = None
        oWarrior = self.m_Game.GetObject(self.m_Owner)
        if not oWarrior:
            return oItem
        if getattr(self, 'm_Item', 0):
            oItem = oWarrior.m_WieldCon.GetItemByID(self.m_Item)
        if not oItem and getattr(self, 'm_UseCurWeapon', 0):
            oItem = oWarrior.m_WieldCon.GetCurWeapon()
        return oItem
