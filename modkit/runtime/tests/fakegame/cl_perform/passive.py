# 假的被动基类：照真游戏 cl_perform/passive.py + cl_perform/mobject.py(CBasePerform) + cl_msgcenter/eventcbobj.py(CEventCB) 精简。
# 每级一个生命周期（m_EnableActionInfo / m_DisableActionInfo 按级取），Enable 时 m_LifeCycle = 当前级的那个并 Enable；
# m_EventCB 是这个被动实例的回调对象：消息来了 CBFuncAction(目标, 组号, 事件信息, 消息) -> m_CBFuncAction[组号](回调对象, 目标)。
import cl_object.lifecycle

PF_TYPE_PASSIVE = 0x4000
g_NextID = [1000]


class CEventCB(object):
    def __init__(self, cbFunc, sKey):
        self.m_CBFuncAction = cbFunc
        self.m_Key = sKey
        self.m_Stack = []

    def CBFuncAction(self, oTarget, iGroup, dEvent, dMsgInfo):
        if iGroup not in self.m_CBFuncAction:
            return None
        self.m_Stack.append({'TransInfo': {}, 'EventInfo': dEvent, 'MsgInfo': dMsgInfo})
        try:
            self.m_CBFuncAction[iGroup](self, oTarget)
        finally:
            self.m_Stack.pop()

    def GetCBMsgInfo(self):
        return self.m_Stack[-1]['MsgInfo'] if self.m_Stack else None

    def GetCBEventInfo(self):
        return self.m_Stack[-1]['EventInfo'] if self.m_Stack else None

    def GetCBTransInfo(self):
        return self.m_Stack[-1]['TransInfo'] if self.m_Stack else None

    def GetCBLifeCycle(self):
        return self.GetCBEventInfo()['LifeCycle']


class CPerform(object):
    m_SID = 0
    m_Name = '被动技能'
    m_PFType = PF_TYPE_PASSIVE
    m_MaxLevel = 1
    m_MaxStack = 1
    m_ExtPerform = ()
    m_EnableActionInfo = {}
    m_DisableActionInfo = {}
    m_ColdDownCBActionInfo = {}
    m_CBFuncAction = {}
    m_BaseArgData = {}
    m_DieDisable = 0

    def __init__(self, oOwner, iLevel):
        g_NextID[0] += 1
        self.m_ID = g_NextID[0]
        self.m_Key = 'PF%d-%d' % (self.m_SID, self.m_ID)
        self.m_EventCB = CEventCB(self.m_CBFuncAction, self.m_Key)
        self.m_Owner = oOwner.m_ID
        self.m_Game = oOwner.m_Game
        self.m_Enable = 0
        self.m_Level = iLevel
        self.m_Item = 0
        self.m_ArgData = {}
        self.m_Container = None
        self.m_LifeCycle = None
        self.m_LifeCycleLevel = {}
        for idx in range(1, self.m_MaxLevel + 1):
            oLife = cl_object.lifecycle.CLifeCycle()
            oLife.Init(self, self.m_EnableActionInfo.get(idx), self.m_DisableActionInfo.get(idx))
            self.m_LifeCycleLevel[idx] = oLife

    def Key(self):
        return self.m_Key

    def GetOwner(self):
        return self.m_Game.GetObject(self.m_Owner)

    def GetMyItem(self):
        return None

    def GetLifeCycleLevel(self):
        return self.m_Level

    def AttrCache(self):
        return {'pfid': self.m_SID, 'PFLV': self.m_Level, 'PFKey': self.Key(), 'AID': self.m_Owner, 'ArgData': dict(self.m_ArgData), 'ItemID': 0}

    def Enable(self, oWarrior, iNotify=0):
        if self.m_Enable or self.m_Level not in self.m_LifeCycleLevel:
            return None
        self.m_Enable = 1
        self.m_LifeCycle = self.m_LifeCycleLevel[self.m_Level]
        self.m_LifeCycle.Enable(oWarrior)

    def Disable(self, oWarrior, iNotify=1, iReleaseFlag=0):
        if not self.m_Enable:
            return None
        self.m_LifeCycle.Disable(oWarrior)
        self.m_LifeCycle = None
        self.m_Enable = 0

    def SetLevel(self, oWarrior, iLevel):
        if self.m_Enable:
            self.Disable(oWarrior)
            self.m_Level = iLevel
            self.Enable(oWarrior)
        else:
            self.m_Level = iLevel

    def Release(self):
        self.m_LifeCycleLevel = {}
