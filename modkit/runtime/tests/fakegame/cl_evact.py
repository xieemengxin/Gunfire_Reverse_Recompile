# 假的 cl_evact：被动回调里用到的几个（照真游戏 cl_evact/__init__.py 精简）
g_Calls = []


def EventChangeDamFactor(oListener, oEventCB, iType, iAdd, iMul, iMask, sSuffix=''):
    dEvent = oEventCB.GetCBEventInfo()
    sKey = dEvent.get('StateKey') or dEvent.get('PFKey') or dEvent.get('ItemKey') or ''
    oEventCB.GetCBMsgInfo()['DamFactor'][iType][sKey + sSuffix] = (iAdd, iMul, iMask)


def PassiveFillBullet(oWarrior, oEventCB, iFillValue, iClientBehavior):
    g_Calls.append(('PassiveFillBullet', oWarrior.m_ID, iFillValue))


def EventCBSetPhase(oListener, oEventCB, iPhase):
    # 真代码 cl_evact/__init__.py:1422
    import cl_commondefines as D
    import cl_formula
    if oListener.m_FightType & D.WARRIOR_MONSTER != D.WARRIOR_MONSTER:
        return None
    iPhase = cl_formula.GetResultByData(oListener, iPhase, oEventCB.GetCBEventInfo())
    oListener.SetPhase(iPhase)


def EventCBSubCareerPerformColdTime(oListener, oEventCB, iAdd, iMul):
    # 真代码 cl_evact/__init__.py:1490：只认 GetCareerPerform()
    pfobj = oListener.GetCareerPerform()
    if not pfobj:
        return None
    oListener.m_Perform.ModifyColdTime(pfobj.m_SID, -iAdd)
