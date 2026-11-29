# 照真游戏 c2101.py（左弩兵）精简
from . import monsterconfigdata


class CMonsterData(monsterconfigdata.CMonsterData):
    m_DataSID = 2101
    m_Shape = 2101
    m_FightType = 134217728 | 4096 | 3          # WARRIOR_NORSMAFAR（普通 + 小型远程分类）
    m_AttPerform = 21011
    m_PerformList = (38011, 38021)
    m_Betree = 'MonsterFar.farFuzzyFsm'
    m_BetreeMap = {'Default': {0: 'MonsterFar.farFuzzyFsm'}, 'Common': {1: 'MonsterFar.farGuerrillaFsm', 2: 'MonsterFar.farAreamoveFsm'}}
    m_PhasePF = {}
    m_AttrPlusPF = (6201, 6204)
    m_DefendTrend = 2
    m_AIConfig = {(0, 1): {'PFAI': 21011}, (0, 2): {'PFAI': 21012}}
    m_CombatForce = 0.75
    m_BornActionInfo = {'Born1': 1.5}
    m_AccuracyFactor = 1.2
    m_MissingDisType = {1: 1, 2: 2, 3: 3}
    m_DodgeCDTime = {1: 3}
    m_BanPF = (14001,)
    m_SurvivorAttrPlus = ()
    m_SurvivorBanPF = ()
    m_AttackCost = 1
    m_ExtraAIArgs = {'FightMinDis': 4, 'FightMaxDis': 20, 'WaitPatrolRadius': 4}
