class CWeaponData(object):
    m_SID = 0
    m_Name = ''
    m_Type = 0
    m_ClassifyTag = ()
    m_bCanSell = True
    m_Shape = (1, 1)
    m_ItemAttr = {}
    m_ComponentAttr = {}
    m_Rarity = 1   # 只在基类上：继承来的默认属性

    @classmethod
    def GetBulletType(cls):
        return cls.m_ComponentAttr.get('Bullet', {}).get('BulletType')

    @classmethod
    def InitItemData(cls, oItem):
        oItem.m_SID = cls.m_SID
        oItem.m_ComponentAttr = cls.m_ComponentAttr
        oItem.m_ClassifyTag = cls.m_ClassifyTag

    @classmethod
    def Create(cls, oGame, iTemp=0, iGrade=1, iPointID=0, dTmp=None):
        import cl_item.weapon as itemweapon
        from cl_item.defines import EQUIP_TYPE_MAINWEAPON, EQUIP_TYPE_FUNDAMENTALWEAPON
        if cls.m_Type & EQUIP_TYPE_MAINWEAPON == EQUIP_TYPE_MAINWEAPON:
            clsItem = itemweapon.CGun
        elif cls.m_Type & EQUIP_TYPE_FUNDAMENTALWEAPON == EQUIP_TYPE_FUNDAMENTALWEAPON:
            clsItem = itemweapon.CFundamentalWeapon
        else:
            clsItem = itemweapon.CWeapon
        oItem = clsItem(oGame, iTemp, iPointID, dTmp)
        cls.InitItemData(oItem)
        oItem.Init(iGrade)
        return oItem
