# 照真游戏 c2182.py（荒漠泰坦）精简
from . import monsterconfigdata


class CMonsterData(monsterconfigdata.CMonsterData):
    m_DataSID = 2182
    m_Shape = 2182
    m_FightType = 134217728 | 4096 | 6          # WARRIOR_NORHEVNEAR（普通 + 重型近战分类）
    m_AttPerform = 21821
    m_PerformList = (21822,)
    m_Betree = 'MonsterHugeNear.HugeTankNearFsm'
    m_BetreeMap = {'Default': {0: 'MonsterHugeNear.HugeTankNearFsm'}, 'Common': {}}
    m_DefaultPhase = 1
    m_PhasePF = {}
    m_PhaseHitPartToType = {}
    m_AttrPlusPF = (6202, 6203)
    m_DefendTrend = 2
    m_AIConfig = {(0, 1): {'PFAI': 21821}, (0, 2): {'PFAI': 21822}, (1, 1): {'PFAI': 21821}, (0, 3): {'PFAI': 21822}, (1, 2): {'PFAI': 21822},
                  (1, 3): {'PFAI': 21823}}
    m_CombatForce = 1.5
    m_BornActionInfo = {}
    m_CreateDelayFrame = 0
    m_CreateEffect = 0
    m_AccuracyFactor = 1
    m_MissingDisType = {1: 2, 2: 3, 3: 3}
    m_DodgeCDTime = {}
    m_BanPF = ()
    m_SurvivorAttrPlus = (6252, 6253)
    m_SurvivorBanPF = ()
    m_AttackCost = 3
    m_ExtraAIArgs = {'FightMinDis': 4, 'FightMaxDis': 10, 'WaitPatrolRadius': 4}
