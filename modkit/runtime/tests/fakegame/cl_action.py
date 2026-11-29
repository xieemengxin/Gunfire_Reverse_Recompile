g_Calls = []


def CommonHeroSwitchPerform(oTarget, oLifeCycle, sType, iPerform):
    g_Calls.append(('hero_switch', sType, iPerform))
    return iPerform


def CommonSetPerformForceAttr(oTarget, oLifeCycle, iPerform, sAttr, iValue):
    g_Calls.append(('force', iPerform, sAttr, iValue))
    return iPerform


class FakeAttackSkill(object):
    def __init__(self, oHero):
        self.m_Hero = oHero

    def GetAttack(self):
        return self.m_Hero


def GetAttackerPerformAttr(oSkill, iPerform, sAttr):
    return iPerform


def PerformDamage(oSkill, dPerformArgs, dArgs=None):
    g_Calls.append(('PerformDamage', oSkill.m_Update.get('CurVID'), dict(dPerformArgs)))


def PushMoveVictim(oSkill, vStart, fSpeed, fMaxDis, *args, **kw):
    g_Calls.append(('PushMoveVictim', oSkill.m_Update.get('CurVID'), fSpeed, fMaxDis))


def PerformThumpMonster(oSkill, iProp, iTime, iClient, *args):
    g_Calls.append(('PerformThumpMonster', oSkill.m_Update.get('CurVID'), iProp, iTime))


def AttackerAddState(oSkill, iState, iTime, iWithPF, dArgs):
    g_Calls.append(('AttackerAddState', iState, iTime, iWithPF))


g_AttrChanges = []      # 测试读：[(英雄, 属性, 万分比, 加值, 生命周期键)]


def CommonChangeAttr(oTarget, oLifeCycle, sAttr, iMul, iAdd, iPreExclude=0):
    g_AttrChanges.append((oTarget, sAttr, iMul, iAdd, oLifeCycle.Key() if hasattr(oLifeCycle, 'Key') else oLifeCycle))
    if hasattr(oTarget, 'm_FakeAttr') and hasattr(oLifeCycle, 'm_Apply'):     # 被动 / 状态测试的假单位：真的改属性，生命周期停用时清
        oLifeCycle.m_Apply[sAttr] = 1
        oTarget.AttrChange(sAttr, iMul, iAdd, oLifeCycle.Key())


# ---- 被动 / 状态用到的游戏函数（照真游戏 cl_action/__init__.py:73 / 501 / 521 / 667 / 1286、ac_state.py:47 精简） ----
g_Listens = []         # 测试读：[(目标 ID, 消息, 子消息, 组号, 监听对象)]


def CommonListenMsgCallBack(oTarget, oLifeCycle, iMsg, iSub, iGroup, iOnce, iPriority):
    import cl_msgcenter
    dEvent = oLifeCycle.AttrCache()
    dEvent['LifeCycle'] = oLifeCycle
    sKey = oLifeCycle.Key()
    oCB = oLifeCycle.GetObject().m_EventCB
    cl_msgcenter.AddFunction(oTarget, iMsg, lambda oListener, dMsg: oCB.CBFuncAction(oListener, iGroup, dEvent, dMsg), sKey, iSub, iOnce, iPriority)
    oLifeCycle.AddDisableType(2, iMsg, sKey, iSub)      # DISABLE_TYPE_MSG
    g_Listens.append((oTarget.m_ID, iMsg, iSub, iGroup, 'self'))


def _listen_other(sWhat, oOther, oTarget, oLifeCycle, iMsg, iSub, iGroup):
    import cl_msgcenter
    dEvent = oLifeCycle.AttrCache()
    dEvent['LifeCycle'] = oLifeCycle
    sKey = oLifeCycle.Key()
    oCB = oLifeCycle.GetObject().m_EventCB
    cl_msgcenter.AddFunction(oOther, iMsg, lambda oListener, dMsg: oCB.CBFuncAction(oTarget, iGroup, dEvent, dMsg), sKey, iSub, 0, 0)
    oLifeCycle.AddDisableFunc(lambda w, lc: cl_msgcenter.DoneEvent(oOther, iMsg, sKey, iSub))
    g_Listens.append((oTarget.m_ID, iMsg, iSub, iGroup, sWhat))


def CommonListenLevelCtrlMsgCallBack(oTarget, oLifeCycle, iMsg, iSub, iGroup):
    _listen_other('levelctrl', oTarget.m_Game.m_LevelCtrl, oTarget, oLifeCycle, iMsg, iSub, iGroup)


def CommonListenWarMgrMsgCallBack(oTarget, oLifeCycle, iMsg, iSub, iGroup):
    _listen_other('warmgr', oTarget.m_Game.m_WarMgr, oTarget, oLifeCycle, iMsg, iSub, iGroup)


def CommonChangeBaseDamRatio(oTarget, oLifeCycle, iMul, iAdd, iMask, iCloseRemove=1):
    sKey = oLifeCycle.Key()
    oTarget.ChangeBaseDamRatio(sKey, iAdd, iMul, iMask)
    oLifeCycle.AddUniqueDisableFunc('CommonChangeBaseDamRatio', lambda w, lc: w.ClearBaseDamRatioByKey(sKey), 0)


def CommonChangeBaseReceiveDamageRatio(oTarget, oLifeCycle, iAdd, iMul):
    sKey = oLifeCycle.Key()
    oTarget.ChangeBaseRecvDamRatio(sKey, iAdd, iMul)
    oLifeCycle.AddUniqueDisableFunc(sKey, lambda w, lc: w.ClearBaseRecvDamRatioByKey(sKey), 0)


def StateReceiveDam(oTarget, oLifeCycle, iDamVal, iElementType, iShowTips, iIgnoreShield=0, iIgnoreArmor=0, iPlaySound=1, iExShowTipsType=0, dExtReason=None):
    oState = oLifeCycle.GetObject()
    g_Calls.append(('StateReceiveDam', oTarget.m_ID, oState.m_StateInfo['AID'], iDamVal, iElementType, oState.m_SID))
    oTarget.ReceiveState(oState.m_StateInfo['AID'], {'MainDam': [[iDamVal, oState.Reason()]], 'SourceState': oState.m_SID, 'Element': iElementType})


g_WeaponHits = []      # [(受击者, 调用时 m_Cache['Att'], dArgs, CurHitArea, CrazyEff)]


def WeaponDamage(oSkill, dWeaponArgs, dArgs, sendPFMsg=False):
    g_Calls.append(('WeaponDamage', oSkill.m_Update.get('CurVID'), dict(dWeaponArgs), sendPFMsg))
    # 真代码 ac_pfative.py:84 / cl_formula.py:145：直接下标取 m_Cache['CrazyEff'] 与 m_Update['CurHitArea']
    g_WeaponHits.append((oSkill.m_Update.get('CurVID'), oSkill.m_Cache.get('Att'), dict(dArgs), oSkill.m_Update['CurHitArea'], oSkill.m_Cache['CrazyEff']))


# ---- 职业技能（真代码 cl_action/__init__.py:974-998、2291；ac_pfative.py:8002） ----
def ChangePerformAttr(oTarget, oLifeCycle, sAttr, iMul, iAdd, iPerform):
    oPf = oTarget.GetPerform(iPerform)
    if not oPf:
        return None
    oPf.AttrChange(sAttr, oLifeCycle.Key(), iMul, iAdd)


def CommonChangeCareerPerformAttr(oTarget, oLifeCycle, sAttr, iMul, iAdd, iAllCareer=0):
    if iAllCareer:
        import cl_hero.pc            # 真代码 cl_hero.load.GetHero2HeroCareer() -> cl_hero.pc.g_Hero2HeroCareer
        for iCareer in cl_hero.pc.g_Hero2HeroCareer[oTarget.m_SID]:
            ChangePerformAttr(oTarget, oLifeCycle, sAttr, iMul, iAdd, iCareer)
    else:
        ChangePerformAttr(oTarget, oLifeCycle, sAttr, iMul, iAdd, oTarget.GetCareerPerformID())


def CommonSubCareerPerformColdTime(oTarget, oLifeCycle, iTime, iPercent):
    pfobj = oTarget.GetCareerPerform()
    if not pfobj:
        return None
    oTarget.m_Perform.ModifyColdTime(pfobj.m_SID, -iTime)


def SendUseCareerPFMsg(oSkill):
    g_Calls.append(('SendUseCareerPFMsg', getattr(oSkill, 'm_SID', None)))


# ---- 怪物阶段 / 体型（真代码 cl_action/__init__.py:430 CommonListenHPThreshold、1068 CommonChangePerformAttr、6546 CommonSetMonsterModelSize） ----
def CommonListenHPThreshold(oTarget, oLifeCycle, iThreshold, iDirect, iGroup):
    import cl_formula
    dEvent = oLifeCycle.AttrCache()
    dEvent['LifeCycle'] = oLifeCycle
    iThreshold = cl_formula.GetResultByData(oTarget, iThreshold, dEvent)
    sKey = oLifeCycle.Key()
    oCB = oLifeCycle.GetObject().m_EventCB
    oTarget.AddHPThreshold(iThreshold, iDirect, sKey, lambda oWho, dMsg: oCB.CBFuncAction(oWho, iGroup, dEvent, dMsg))
    oLifeCycle.AddDisableFunc(lambda w, lc: w.ClearHPThreshold(iThreshold, iDirect, sKey))


g_PerformAttr = []     # 测试读：[('set' | 'clear', 目标 ID, 技能号, 属性, 万分比, 加值, 生命周期键)]


def CommonChangePerformAttr(oTarget, oLifeCycle, iPerform, sAttr, iRatio, iAdd):
    oChangePerform = oTarget.GetPerform(iPerform)
    if not oChangePerform:
        return None
    sKey = oLifeCycle.Key()
    g_PerformAttr.append(('set', oTarget.m_ID, iPerform, sAttr, iRatio, iAdd, sKey))
    # 真代码：oLifeCycle.m_PerformApply[...] = 1，生命周期停用时 AttrClear（cl_object/lifecycle.py:268）
    oLifeCycle.AddDisableFunc(lambda w, lc: g_PerformAttr.append(('clear', oTarget.m_ID, iPerform, sAttr, iRatio, iAdd, sKey)))


def CommonSetMonsterModelSize(oTarget, oLifeCycle, iScale, iChangeClientMode):
    import cl_commondefines as D
    import cl_formula
    if not oTarget.m_FightType & D.WARRIOR_MONSTER:
        return None
    iScale = cl_formula.GetResultByData(oTarget, iScale, {'LifeCycle': oLifeCycle})
    oTarget.SetModelScale(iScale, iChangeClientMode)
    oLifeCycle.AddDisableFunc(lambda w, lc: w.SetModelScale(100, iChangeClientMode))


def GetTrajectory(oSkill):
    # 真游戏：m_Cache['Trajectory'] // 100 + min(1, 客户端缓存的额外弹丸)
    if 'Trajectory' not in oSkill.m_Cache:
        return 0
    return oSkill.m_Cache['Trajectory'] // 100 + min(1, getattr(oSkill, 'm_ExtraTrajectory', 0))
