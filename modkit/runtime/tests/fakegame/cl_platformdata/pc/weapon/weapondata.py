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
