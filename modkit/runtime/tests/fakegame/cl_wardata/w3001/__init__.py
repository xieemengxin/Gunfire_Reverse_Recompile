from cl_resmgr.resdata import CMonsterData as Base


class CMonsterData21013(Base):
    m_SID = 21013
    m_DataSID = 2101
    m_Name = 'Far Guard'
    m_BaseAttrInfo = {1: {'HPMax': 1000, 'MoveSpeed': 100}}
    m_Reward = {'Cash': 5}
    m_RunSpeedUpMul = 5000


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
