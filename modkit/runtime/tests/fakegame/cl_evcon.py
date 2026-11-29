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
