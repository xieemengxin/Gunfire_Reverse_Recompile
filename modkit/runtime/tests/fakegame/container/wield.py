# 假游戏的装备容器：位置 1、2 是主武器，3 是基础武器；取武器的方法与真代码（CWieldContainer）同形
from cl_item.defines import EQUIP_TYPE_MAINWEAPON, EQUIP_TYPE_FUNDAMENTALWEAPON


class CWieldContainer(object):
    m_Type2Pos = {EQUIP_TYPE_MAINWEAPON: (1, 2), EQUIP_TYPE_FUNDAMENTALWEAPON: (3,)}

    def __init__(self):
        self.m_Item = {}

    def AddItem(self, oItem, iPos):
        oItem.m_Pos = iPos
        oItem.m_Container = self
        self.m_Item[iPos] = oItem

    def GetItemByPos(self, iPos):
        return self.m_Item.get(iPos)

    def GetItemByID(self, iID):
        for oItem in self.m_Item.values():
            if oItem.m_ID == iID:
                return oItem
        return None

    def GetItemByType(self, iItemType):
        if iItemType not in self.m_Type2Pos:
            return None
        for iPos in self.m_Type2Pos[iItemType]:
            oItem = self.GetItemByPos(iPos)
            if oItem:
                return oItem
        return None

    def GetAllItemByType(self, iItemType):
        if iItemType not in self.m_Type2Pos:
            return []
        lstItem = []
        for iPos in self.m_Type2Pos[iItemType]:
            oItem = self.GetItemByPos(iPos)
            if oItem:
                lstItem.append(oItem)
        return lstItem
