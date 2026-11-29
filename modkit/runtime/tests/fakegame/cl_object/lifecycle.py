# 假的 CLifeCycle：照真游戏 cl_object/lifecycle.py 的语义精简（Enable / Disable 调登记的函数；Disable 时按 m_DisableType
# 注销消息监听（DISABLE_TYPE_MSG -> cl_msgcenter.DoneEvent）、移除定时器（DISABLE_TYPE_CALL -> Remove_Call_Out）、移除跟随状态
# （DISABLE_TYPE_STATE）、调登记的撤销函数，再按 m_Apply 清掉本生命周期的属性修正（AttrClear(属性, 键)）。
DISABLE_TYPE_STATE = 1
DISABLE_TYPE_MSG = 2
DISABLE_TYPE_CALL = 6


class CLifeCycle(object):
    def __init__(self):
        self.m_Enable = 0
        self.m_Owner = None
        self.m_Key = ''
        self.m_Func = {}
        self.m_DisableFuncList = []
        self.m_UniqueDisableFunc = {}
        self.m_Apply = {}
        self.m_DisableType = {}

    def Init(self, obj, enableFunc, disableFunc):
        self.m_Owner = obj
        self.m_Key = obj.Key()
        self.m_Func['Enable'] = enableFunc
        self.m_Func['Disable'] = disableFunc

    def RegisterFunc(self, sKey, cbFunc):
        self.m_Func[sKey] = cbFunc

    def CallFunc(self, sFunc, oWarrior):
        func = self.m_Func.get(sFunc)
        if func:
            func(oWarrior, self)

    def Enable(self, oWarrior):
        if self.m_Enable or not oWarrior:
            return None
        self.m_Enable = 1
        self.CallFunc('Enable', oWarrior)

    def Disable(self, oWarrior, iRefresh=1):
        if not self.m_Enable or not oWarrior:
            return None
        self.m_Enable = 0
        self.CallFunc('Disable', oWarrior)
        self._ClearApply(oWarrior)

    def _ClearApply(self, oWarrior):
        import cl_msgcenter
        for iMsg, sKey, iSub in self.m_DisableType.get(DISABLE_TYPE_MSG, {}):
            cl_msgcenter.DoneEvent(oWarrior, iMsg, sKey, iSub)
        for sKey in self.m_DisableType.get(DISABLE_TYPE_CALL, {}):
            oWarrior.Remove_Call_Out(sKey)
        for func in self.m_DisableFuncList:
            func(oWarrior, self)
        self.m_DisableFuncList = []
        for func in list(self.m_UniqueDisableFunc.values()):
            func(oWarrior, self)
        self.m_UniqueDisableFunc = {}
        oGame = oWarrior.m_Game
        for iObj, dState in self.m_DisableType.get(DISABLE_TYPE_STATE, {}).items():
            obj = oGame.GetObject(iObj)
            if obj is not None and getattr(obj, 'm_State', None) is not None:
                for iStateID in list(dState):
                    obj.m_State.RemoveItem(iStateID)
        self.m_DisableType = {}
        for sAttr in self.m_Apply:
            oWarrior.AttrClear(sAttr, self.m_Key)
        self.m_Apply = {}

    def AddDisableType(self, iType, *args):
        dData = self.m_DisableType.setdefault(iType, {})
        if iType == DISABLE_TYPE_STATE:
            for iObj, iStateID in args[0].items():
                dData.setdefault(iObj, {})[iStateID] = 1
        elif iType == DISABLE_TYPE_MSG:
            dData[args] = 1
        elif iType == DISABLE_TYPE_CALL:
            for sKey in args[0]:
                dData[sKey] = 1

    def AddDisableFunc(self, func):
        self.m_DisableFuncList.append(func)

    def AddUniqueDisableFunc(self, sKey, func, iCover):
        if sKey not in self.m_UniqueDisableFunc or iCover:
            self.m_UniqueDisableFunc[sKey] = func

    def GetObject(self):
        return self.m_Owner

    def Key(self):
        return self.m_Key

    def AttrCache(self):
        return self.m_Owner.AttrCache()
