# 假的实例层基类：照真游戏 cl_resmgr/resdata.py:44-90（类属性缺省值）与 InitBaseData（:194-217，把模板的 23 个属性抄到实例类上）
WARRIOR_MONSTER = 134217728


class CBaseData(object):
    m_SID = 0


class CMonsterData(CBaseData):
    m_DataSID = 0
    m_SID = 2000
    m_Name = ''
    m_Shape = 0
    m_FightType = WARRIOR_MONSTER
    m_Side = 0
    m_AttPerform = 0
    m_PerformList = ()
    m_BaseAttrInfo = {}
    m_EndlessAttr = {}
    m_DemonAttr = {}
    m_TransElite = 0
    m_Betree = ''
    m_BetreeMap = {}
    m_Reward = {}
    m_AIConfig = {}
    m_DefaultPhase = 1
    m_PhasePF = {}
    m_PhaseHitPartToType = {}
    m_AttrPlusPF = ()
    m_DefendTrend = 0
    m_CombatForce = 0
    m_RunSpeedUpMul = 0
    m_SprintSpeedUpMul = 0
    m_BornActionInfo = {}
    m_CreateDelayFrame = 0
    m_CreateEffect = 0
    m_AccuracyFactor = 0
    m_MissingDisType = {}
    m_DodgeCDTime = {}
    m_BanPF = ()
    m_SurvivorAttrPlus = ()
    m_SurvivorBanPF = ()
    m_SurvivorGSCash = 0
    m_NormalMonster = 0
    m_ExtraAIArgs = {}
    m_ExtraPerform = {}
    m_SpecialMHP = 0
    m_DeviceEnergyPoint = {}

    @classmethod
    def InitBaseData(cls):
        import cl_platformdata
        clsData = cl_platformdata.GetMonsterConfig(cls.m_DataSID)
        cls.m_Shape = clsData.m_Shape
        cls.m_FightType = clsData.m_FightType
        cls.m_AttPerform = clsData.m_AttPerform
        cls.m_PerformList = clsData.m_PerformList
        cls.m_Betree = clsData.m_Betree
        cls.m_BetreeMap = clsData.m_BetreeMap
        cls.m_DefaultPhase = clsData.m_DefaultPhase
        cls.m_PhasePF = clsData.m_PhasePF
        cls.m_PhaseHitPartToType = clsData.m_PhaseHitPartToType
        cls.m_AttrPlusPF = clsData.m_AttrPlusPF
        cls.m_DefendTrend = clsData.m_DefendTrend
        cls.m_AIConfig = clsData.m_AIConfig
        cls.m_CombatForce = clsData.m_CombatForce
        cls.m_BornActionInfo = clsData.m_BornActionInfo
        cls.m_AccuracyFactor = clsData.m_AccuracyFactor
        cls.m_MissingDisType = clsData.m_MissingDisType
        cls.m_CreateDelayFrame = clsData.m_CreateDelayFrame
        cls.m_CreateEffect = clsData.m_CreateEffect
        cls.m_DodgeCDTime = clsData.m_DodgeCDTime
        cls.m_BanPF = clsData.m_BanPF
        cls.m_SurvivorAttrPlus = clsData.m_SurvivorAttrPlus
        cls.m_SurvivorBanPF = clsData.m_SurvivorBanPF
        cls.m_ExtraAIArgs = clsData.m_ExtraAIArgs

    @classmethod
    def GetMonsterBetree(cls, iAIType):
        # 真代码 resdata.py:229-237：直接下标取 ['Common'] 与 ['Default']
        dCommon = cls.m_BetreeMap['Common']
        if iAIType in dCommon:
            return (iAIType, dCommon[iAIType])
        dDefault = cls.m_BetreeMap['Default']
        for iGroup, sBetree in dDefault.items():
            if iGroup & iAIType == iGroup:
                return (iGroup, sBetree)
        return (iAIType, '')

    @classmethod
    def GetCreateDelayFrame(cls):
        import cl_platformdata
        return cl_platformdata.GetMonsterConfig(cls.m_DataSID).m_CreateDelayFrame

    @classmethod
    def GetCreateEffect(cls):
        import cl_platformdata
        return cl_platformdata.GetMonsterConfig(cls.m_DataSID).m_CreateEffect
