from . import monsterconfigdata


class CMonsterData(monsterconfigdata.CMonsterData):
    m_DataSID = 2102
    m_Shape = 2102
    m_FightType = 3
    m_PerformList = (38011,)
    m_Betree = 'MonsterNear.SmallNearFsm'
    m_BetreeMap = {'Default': {0: 'MonsterNear.SmallNearFsm'}, 'Common': {}}
    m_AIConfig = {(0, 1): {'PFAI': 21021}}
    m_BanPF = ()
    m_SurvivorAttrPlus = ()
    m_SurvivorBanPF = ()
    m_AttackCost = 1
    m_ExtraAIArgs = {'FightMinDis': 0, 'FightMaxDis': 3, 'WaitPatrolRadius': 4}
