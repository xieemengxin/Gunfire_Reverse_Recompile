class CWeaponData(object):
    m_SID = 0
    m_Name = ''
    m_Type = 0
    m_ClassifyTag = ()
    m_bCanSell = True
    m_Shape = (1, 1)
    m_ItemAttr = {}
    m_ComponentAttr = {}

    @classmethod
    def GetBulletType(cls):
        return cls.m_ComponentAttr.get('Bullet', {}).get('BulletType')
