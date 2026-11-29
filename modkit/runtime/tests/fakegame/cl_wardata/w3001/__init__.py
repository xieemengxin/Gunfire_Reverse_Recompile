from cl_resmgr.resdata import CMonsterData as Base


class CMonsterData21013(Base):
    m_SID = 21013
    m_DataSID = 2101
    m_Name = 'Far Guard'
    m_BaseAttrInfo = {1: {'HPMax': 1000, 'MoveSpeed': 100}}
    # 以下照真游戏 w3001/monster.py:1919-1947 的结构（周目 -> {物品: (概率, 数量)}；无尽 / 妖化属性；按周目的额外被动）
    m_EndlessAttr = {'HPMax': 2600, 'MoveSpeed': 100, 'Att': 50}
    m_DemonAttr = {0: {'HPMax': 3000, 'Toughness': 35}}
    m_Reward = {1: {201: (10000, 1), 101: (10000, 2)}, 2: {201: (10000, 1)}}
    m_RunSpeedUpMul = 5000
    m_SprintSpeedUpMul = 26000
    m_SpecialMHP = 2400
    m_ExtraPerform = {'Round': {(3, 9): (14046,)}, 'Mode': {}}


class CMonsterData21021(Base):
    m_SID = 21021
    m_DataSID = 2102
    m_Name = 'Plain'
    m_BaseAttrInfo = {1: {'HPMax': 800}}


class CMonsterData21821(Base):
    # 照真游戏 w3001/monster.py:3389-3420（荒漠泰坦）精简：血量 / 攻击是按等级的公式（这里取 1 级的数），移速 80
    m_SID = 21821
    m_DataSID = 2182
    m_Name = '荒漠泰坦'
    m_BaseAttrInfo = {1: {'HPMax': 306000, 'Att': 2500, 'MoveSpeed': 80, 'Toughness': 20, 'AccuracyProb': 95}}
    m_EndlessAttr = {'HPMax': 150780, 'Att': 1880, 'MoveSpeed': 150, 'Toughness': 20}
    m_DemonAttr = {0: {'HPMax': 1170000, 'Att': 1880, 'Toughness': 35, 'MoveSpeed': 150}}
    m_Reward = {1: {201: (6000, 1), 101: (10000, 3)}, 2: {201: (6000, 1), 101: (10000, 4)}}
    m_RunSpeedUpMul = 0
    m_SprintSpeedUpMul = 50000
    m_SpecialMHP = 14400
    m_ExtraPerform = {'Round': {(3, 9): (14019,)}, 'Mode': {}}


class CWarData(object):
    m_MonsterData = {21013: CMonsterData21013, 21021: CMonsterData21021, 21821: CMonsterData21821}
    m_BaseMonsterMap = {2101: [21013], 2102: [21021], 2182: [21821]}
    m_MonsterExcludePassive = {21013: {(3, 10): (5323,)}}

    def GetMonsterData(self, iSID):
        cls = self.m_MonsterData.get(iSID)
        if cls is not None:
            cls.InitBaseData()
        return cls
