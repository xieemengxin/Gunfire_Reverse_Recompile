from cl_hero import CBaseHeroData


class CHeroData(CBaseHeroData):
    m_SID = 220
    m_HeroName = 'Fist'
    m_Shape = 1018
    m_Career = 118
    m_InitGrade = 0
    m_MaxGrade = 5
    m_InitWeapon = 1202
    m_PerformList = (1334, 1435, 1329, 1434, 1330, 1332, 1331)
    m_HeroPerform = {'Career': 1329, 'Throw': 1434, 'Left': 1330, 'Space': 1332, 'Reload': 1331, '': 1334}
    m_BaseAttr = {'HPMax': 9000, 'ShieldMax': 5000, 'Nested': {'A': 1, 'B': 2}}
    m_StateUseTransFactor = (33766, 33604)
