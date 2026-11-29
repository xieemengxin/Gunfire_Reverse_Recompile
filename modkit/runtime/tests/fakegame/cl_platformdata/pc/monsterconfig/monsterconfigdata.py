# 假的模板基类：属性集合与真游戏 cl_platformdata/pc/monsterconfig/monsterconfigdata.py 相同——
# 没有 m_BanPF / m_SurvivorAttrPlus / m_SurvivorBanPF / m_ExtraAIArgs / m_AttackCost（真游戏每个 c<DataSID>.py 自己写）
class CMonsterData(object):
    m_DataSID = 0
    m_Shape = 0
    m_FightType = 134217728 | 4096 | 2
    m_AttPerform = 0
    m_PerformList = ()
    m_Betree = ''
    m_BetreeMap = {}
    m_DefaultPhase = 1
    m_PhasePF = {}
    m_PhaseHitPartToType = {}
    m_AttrPlusPF = ()
    m_DefendTrend = 1
    m_AIConfig = {}
    m_CombatForce = 0.0
    m_BornActionInfo = {}
    m_CreateDelayFrame = 0
    m_CreateEffect = 0
    m_AccuracyFactor = 1
    m_MissingDisType = {}
    m_DodgeCDTime = {}
