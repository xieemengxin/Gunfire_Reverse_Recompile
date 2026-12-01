def CheckInPointPerform(oListener, oEventCB, dPerform, iDirect=0, iFlow=0):
    return dict(dPerform)


def CheckFromPointPerform(oListener, oEventCB, iPointPerform, iDirect=0, iFlow=0):
    return iPointPerform


def CheckFromCareerPerform(oListener, oEventCB):
    # 真代码 cl_evcon/__init__.py:2996
    dMsgInfo = oEventCB.GetCBMsgInfo()
    iPerform = 0
    if 'Skill' in dMsgInfo:
        iPerform = dMsgInfo['Skill'].m_Base['pfid']
    elif 'pfid' in dMsgInfo:
        iPerform = dMsgInfo['pfid']
    return iPerform == oListener.GetCareerPerform().m_SID


def CheckPerformType(oListener, oEventCB, iPerformType, iFlow=0):
    # 真代码 cl_evcon/__init__.py:351（pfid -> 技能模块的 m_PFType；Skill -> m_Base['PFType']）
    import cl_perform
    dMsgInfo = oEventCB.GetCBMsgInfo()
    if 'pfid' in dMsgInfo:
        clsPerform = cl_perform.GetPerformModule(dMsgInfo['pfid'])
        if not clsPerform:
            return 0
        iType = clsPerform.m_PFType
    elif 'Skill' in dMsgInfo:
        iType = dMsgInfo['Skill'].m_Base['PFType']
    else:
        return 0
    return 1 if iType == iPerformType else 0


# 成就 / 赛季任务 / 新解锁进度 / 遗物与被动判断"目标是不是某种怪"：照抄真代码 cl_evcon/__init__.py:863-889（SendAlert 换成直接返回 0），
# 比较的是局内对象的 m_DataSID（建怪时取自实例类，cl_resmgr/resdata.py:112）
def CheckTargetPointBaseMonster(oListener, oEventCB, iMonsterSID):
    from cl_commondefines import WARRIOR_MONSTER
    dTrans = oEventCB.GetCBTransInfo()
    if 'TargetList' not in dTrans:
        return 0
    lstTar = dTrans['TargetList']
    if not lstTar:
        return 0
    iTarget = lstTar[0]
    oGame = oListener.m_Game
    oTarget = oGame.GetObject(iTarget)
    return oTarget and oTarget.m_FightType & WARRIOR_MONSTER == WARRIOR_MONSTER and oTarget.m_DataSID == iMonsterSID


def CheckTargetPointBaseMonsters(oListener, oEventCB, dMonsterSID):
    from cl_commondefines import WARRIOR_MONSTER
    dTrans = oEventCB.GetCBTransInfo()
    if 'TargetList' not in dTrans:
        return 0
    lstTar = dTrans['TargetList']
    if not lstTar:
        return 0
    iTarget = lstTar[0]
    oGame = oListener.m_Game
    oTarget = oGame.GetObject(iTarget)
    return oTarget and oTarget.m_FightType & WARRIOR_MONSTER == WARRIOR_MONSTER and oTarget.m_DataSID in dMonsterSID
