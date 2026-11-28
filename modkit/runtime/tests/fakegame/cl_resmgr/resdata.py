class CMonsterData(object):
    m_SID = 0
    m_DataSID = 0
    m_Name = ''
    m_Shape = 0
    m_BaseAttrInfo = {}
    m_Reward = {}
    m_RunSpeedUpMul = 0

    @classmethod
    def InitBaseData(cls):
        import cl_platformdata
        clsData = cl_platformdata.GetMonsterConfig(cls.m_DataSID)
        cls.m_Shape = clsData.m_Shape
        cls.m_PerformList = clsData.m_PerformList
        cls.m_FightType = clsData.m_FightType
