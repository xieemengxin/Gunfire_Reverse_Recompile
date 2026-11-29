# 假的状态系统：照真游戏 cl_state/__init__.py（CState、GetStateClass、AddState 的叠加规则）与 cl_container/statecon.py（容器）精简。
# 没登记进 g_StateModule 的号（早先的测试：原版禁锢之类）仍按旧的假实现返回 FakeState，只记一笔。
import cl_object.lifecycle

g_Added = []
g_StateModule = {}


class FakeState(object):
    def __init__(self, sid):
        self.m_SID = sid
        self.enabled = 0

    def Enable(self, oTarget):
        self.enabled += 1


def _D():
    import cl_commondefines
    return cl_commondefines


class CState(object):
    m_SID = 0
    m_Name = '状态'
    m_Type = 1
    m_AddType = 1
    m_Action = (None, None)
    m_DelayAction = {}
    m_CountFunc = {}
    m_RefreshFunc = {}
    m_MinCount = 0
    m_MaxCount = 0
    m_StartCount = 0
    m_PerCountTime = 0
    m_SyncMax = 0
    m_DieRemove = 0
    m_DyingRemove = 0
    m_IsShow = 0
    m_SaveToRecord = 0
    m_GameBroadcast = 0
    m_CBFuncAction = {}
    m_ShowStateCnt = 0

    def __init__(self, oGame):
        from cl_perform.passive import CEventCB
        self.m_Game = oGame
        self.m_ID = oGame.NewStateID()
        self.m_Key = 'ST%d-%d' % (self.m_SID, self.m_ID)
        self.m_EventCB = CEventCB(self.m_CBFuncAction, self.m_Key)
        self.m_StateInfo = {}
        self.m_Owner = 0
        self.m_Attacker = 0
        self.m_Enable = 0
        self.m_Time = 0
        self.m_TimeType = _D().STATE_TIME_LIMIT
        self.m_StartFrame = 0
        self.m_CurCount = self.m_StartCount
        self.m_Reason = None
        self.m_LifeCycle = cl_object.lifecycle.CLifeCycle()
        self.m_LifeCycle.Init(self, self.m_Action[0], self.m_Action[1])
        if 'action' in self.m_CountFunc:
            self.m_LifeCycle.RegisterFunc('Count', self.m_CountFunc['action'])
        if 'action' in self.m_RefreshFunc:
            self.m_LifeCycle.RegisterFunc('Refresh', self.m_RefreshFunc['action'])

    def Key(self):
        return self.m_Key

    def AttrCache(self):
        return {'StateInfo': self.m_StateInfo, 'StateKey': self.m_Key, 'StateID': self.m_ID, 'StateSID': self.m_SID, 'AID': self.m_Attacker,
                'RS': self.m_Reason}

    def Reason(self):
        return self.m_Reason

    def GetArgValue(self, sKey, default=0):
        return self.m_StateInfo.get('arg', {}).get(sKey, default)

    def GetCount(self):
        return self.m_CurCount

    def AddCount(self, oTarget, iCnt, iFrame=0):
        iNew = max(self.m_MinCount, self.m_CurCount + iCnt)
        if self.m_MaxCount:
            iNew = min(iNew, self.m_MaxCount)
        if iNew == self.m_CurCount:
            return
        self.m_CurCount = iNew
        self.m_LifeCycle.CallFunc('Count', oTarget)

    def GetRemainTime(self):
        if self.m_TimeType == _D().STATE_TIME_FOREVER:
            return 0
        return max(0, self.m_StartFrame + self.m_Time - self.m_Game.GetFrameNum())

    def _arm(self, oTarget):
        sFlag = 'state-expire-%d' % self.m_ID
        self.m_Game.RemoveTimerCall(oTarget.m_ID, sFlag)
        if self.m_TimeType == _D().STATE_TIME_LIMIT:
            self.m_Game.TimerCall(oTarget.m_ID, lambda: oTarget.m_State.RemoveItem(self.m_ID), max(1, self.GetRemainTime()), sFlag)

    def Enable(self, oTarget):
        if self.m_Enable:
            return None
        self.m_Enable = 1
        self.m_LifeCycle.Enable(oTarget)
        if self.m_Enable:
            self._arm(oTarget)

    def Disable(self, oTarget, iRefresh=1, iReleaseFlag=0):
        if not self.m_Enable:
            return None
        self.m_Enable = 0
        self.m_Game.RemoveTimerCall(oTarget.m_ID, 'state-expire-%d' % self.m_ID)
        self.m_LifeCycle.Disable(oTarget)

    def AddTime(self, oTarget, iTime, iMaxTime):
        self.m_Time = min(iTime + self.GetRemainTime(), iMaxTime)
        self.m_StartFrame = self.m_Game.GetFrameNum()
        self._arm(oTarget)


class CStateContainer(object):
    def __init__(self, oOwner):
        self.m_Owner = oOwner
        self.m_Item = {}
        self.m_BySid = {}
        self.m_ReleaseFlag = 0

    def AddItem(self, oState):
        if oState.m_AddType == _D().STATE_ADD_REPLACE:
            for oOld in list(self.m_BySid.get(oState.m_SID, [])):
                self.RemoveItem(oOld.m_ID)
        self.m_Item[oState.m_ID] = oState
        self.m_BySid.setdefault(oState.m_SID, []).append(oState)
        oState.m_StartFrame = oState.m_Game.GetFrameNum()
        return oState

    def RemoveItem(self, iItem):
        oState = self.m_Item.pop(iItem, None)
        if oState is None:
            return
        self.m_BySid.get(oState.m_SID, []).remove(oState)
        if oState.m_Enable:
            oState.Disable(self.m_Owner, 1)

    def GetItem(self, iItem):
        return self.m_Item.get(iItem)

    def GetItems(self, iSid):
        return self.m_BySid.get(iSid, [])

    def GetItemBySID(self, iSid):
        lst = self.m_BySid.get(iSid)
        return lst[0] if lst else None

    def GetStateNum(self, iSid):
        return len(self.m_BySid.get(iSid, []))

    def HasState(self, iSid):
        return bool(self.m_BySid.get(iSid))

    def RemoveAllItemBySID(self, iSid):
        for oState in list(self.m_BySid.get(iSid, [])):
            self.RemoveItem(oState.m_ID)

    def Values(self):
        return list(self.m_Item.values())


def GetStateClass(iState):
    oMod = g_StateModule.get(iState)
    return oMod.CState if oMod is not None else None


def AddState(oTarget, iState, iTimeType, iTime, dState, bIsFollowState=False):
    g_Added.append((getattr(oTarget, "m_ID", None), iState, iTimeType, iTime, dict(dState)))
    cls = GetStateClass(iState)
    if cls is None:
        return FakeState(iState)
    D = _D()
    if cls.m_Type & D.STATE_CLS_ABNORMAL and getattr(oTarget, 'immune_debuff', False):     # FIGHT_KEY_IGNOREDEBUFF
        return None
    oCon = oTarget.m_State
    if cls.m_AddType == D.STATE_ADD_EXCLUDE and oCon.HasState(iState):
        return None
    if cls.m_SyncMax and cls.m_SyncMax <= oCon.GetStateNum(iState):
        return None
    if cls.m_AddType in (D.STATE_ADD_OVERTIME, D.STATE_ADD_REFRESH):
        lst = oCon.GetItems(iState)
        if lst:
            oOld = lst[0]
            if cls.m_AddType == D.STATE_ADD_REFRESH:
                iTime = iTime - oOld.GetRemainTime()
                oOld.m_StateInfo.update(dState)
                oOld.m_LifeCycle.CallFunc('Refresh', oTarget)
            if oOld.m_TimeType != D.STATE_TIME_FOREVER and iTime != 0 and oOld.m_Enable:
                oOld.AddTime(oTarget, iTime, 180 * 25)
            return None
    oState = cls(oTarget.m_Game)
    oState.m_Owner = oTarget.m_ID
    oState.m_TimeType = iTimeType
    oState.m_Time = iTime
    oState.m_Attacker = dState['AID']
    oState.m_Reason = dState['RS']
    oState.m_StateInfo = dState
    return oCon.AddItem(oState)


def RemoveState(oTarget, iState):
    oState = oTarget.m_State.GetItemBySID(iState)
    if oState is not None:
        oTarget.m_State.RemoveItem(oState.m_ID)
