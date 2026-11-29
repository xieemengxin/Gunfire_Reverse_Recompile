# 假游戏的工匠：RefreshOption 的取武器方式与真代码相同（容器的 GetAllItemByType(EQUIP_TYPE_MAINWEAPON)），选项状态只算 Can*
from cl_item.defines import EQUIP_TYPE_MAINWEAPON


class CSmithNpc(object):
    def __init__(self):
        self.m_Shown = {}

    def RefreshOption(self, oHero):
        oCon = oHero.m_WieldCon
        lstWeapon = oCon.GetAllItemByType(EQUIP_TYPE_MAINWEAPON)
        dItem = {}
        for oWeapon in lstWeapon:
            dItem[oWeapon.m_ID] = {0: oWeapon.CanUpgrade(), 1: oWeapon.CanRecastGemini(), 2: oWeapon.CanExtraInscription(), 3: oWeapon.CanRecast()}
        self.m_Shown = dItem
        return dItem

    def ItemInteract(self, oHero, iItem, iOption):
        oWeapon = oHero.m_WieldCon.GetItemByID(iItem)
        if not oWeapon:
            return 0
        if iOption == 0 and oWeapon.CanUpgrade():
            oWeapon.Upgrade(1)
            return 1
        if iOption == 2 and oWeapon.CanExtraInscription():
            oWeapon.ExtraInscription()
            return 1
        return 0
