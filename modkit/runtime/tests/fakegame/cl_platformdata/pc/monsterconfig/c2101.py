from . import monsterconfigdata


class CMonsterData(monsterconfigdata.CMonsterData):
    m_DataSID = 2101
    m_Shape = 2101
    m_FightType = 7
    m_AttPerform = 21011
    m_PerformList = (38011, 38021)
    m_AIConfig = {(0, 1): {'PFAI': 21011}, (0, 2): {'PFAI': 21012}}
