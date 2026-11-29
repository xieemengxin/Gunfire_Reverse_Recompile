from cl_hero import CBaseHeroData


class CHeroData(CBaseHeroData):
    m_SID = 205
    m_HeroName = 'Rifleman'
    m_Shape = 1005
    m_Career = 102
    m_InitWeapon = 1202
    m_HeroPerform = {'Career': 1302, 'Throw': 1410}
    m_PerformList = (1302, 1410)
    m_BaseAttr = {'HPMax': 9000}
