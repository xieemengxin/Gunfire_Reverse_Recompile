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


class CWarData(object):
    m_MonsterData = {21013: CMonsterData21013, 21021: CMonsterData21021}
    m_BaseMonsterMap = {2101: [21013], 2102: [21021]}
    m_MonsterExcludePassive = {21013: {(3, 10): (5323,)}}

    def GetMonsterData(self, iSID):
        cls = self.m_MonsterData.get(iSID)
        if cls is not None:
            cls.InitBaseData()
        return cls
