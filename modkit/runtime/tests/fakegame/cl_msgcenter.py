MSG_WAR_DEALTOTALDAM = 2051
MSG_WAR_KILL = 2010
g_Sent = []

# 被动 / 状态测试用的其余消息号（值同游戏 cl_msgcenter/defines.py；上面两个是早先测试沿用的假值）
MSG_WAR_DIE = 100
MSG_WAR_DIE_BEFORE = 101
MSG_WAR_ATTACK = 104
MSG_WAR_PERFORM_START = 108
MSG_WAR_PERFORM = 109
MSG_WAR_PERFORM_END = 112
MSG_WAR_RECEIVEDAM = 113
MSG_WAR_RECEIVEDAMED = 114
MSG_WAR_DYING = 120
MSG_WAR_HP_CHANGE = 128
MSG_WAR_REVTOTALDAM = 136
MSG_WAR_ADDSTATE = 137
MSG_WAR_CHANGE_WEAPON = 142
MSG_WAR_PICK = 153
MSG_WAR_COSTBULLET = 154
MSG_WAR_RELIFE = 159
MSG_WAR_WEAPONFIRE = 172
MSG_WAR_ENTERSCENE = 173
MSG_WAR_BREAKSHIELD = 188
MSG_WAR_ASSISTKILL = 203
MSG_WAR_REVTOTALCURE = 213
MSG_WAR_PLAYERMAPLOADOK = 298
MSG_WARMGR_LEVELNODEGOALOK = 406
MSG_LEVEL_ROOMGOAL = 452

MSGSUBOFFSET = 10000
MSG_HASSUB_LIST = {MSG_WAR_ATTACK: 1, MSG_WAR_PERFORM_START: 1, MSG_WAR_PERFORM: 1, MSG_WAR_PERFORM_END: 1, MSG_WAR_RECEIVEDAM: 1, MSG_WAR_KILL: 1,
                   MSG_WAR_ASSISTKILL: 1, MSG_WAR_DEALTOTALDAM: 1, MSG_WAR_PICK: 1}
g_Sub_Msg_Key = dict((m, dict((i, (i * MSGSUBOFFSET + m, m)) for i in range(120))) for m in MSG_HASSUB_LIST)


def GetMsgKey(iMsg, iSub):
    if iSub < 0:
        iSub = 0
    return iSub * MSGSUBOFFSET + iMsg


class CEventControl(object):
    """照真游戏 cl_msgcenter/mobject.py CEventControl / CNewRegisterControl：每个消息键一张 {生命周期键: (只一次, 函数)}，同键覆盖。"""
    def __init__(self):
        self.m_RegisterEvent = {}

    def AddFunction(self, iMsg, func, sKey, iSub, iOnce, iPriority):
        self.m_RegisterEvent.setdefault(GetMsgKey(iMsg, iSub), {})[sKey] = (iOnce, func, iPriority)

    def DoneEvent(self, iMsg, sKey, iSub):
        self.m_RegisterEvent.get(GetMsgKey(iMsg, iSub), {}).pop(sKey, None)

    def DoEvent(self, iKey, oListener, dInfo):
        dFunc = self.m_RegisterEvent.get(iKey) or {}
        for sKey, (iOnce, func, _p) in sorted(dFunc.items(), key=lambda kv: -kv[1][2]):
            if 'Halt' in dInfo:
                break
            if iOnce:
                dFunc.pop(sKey, None)
            func(oListener, dInfo)

    def Count(self):
        return sum(len(d) for d in self.m_RegisterEvent.values())


def NewEventCtrl():
    return CEventControl()


def AddFunction(obj, iMsg, func, sKey, iSub=-1, iOnce=1, iPriority=0):
    obj.m_EvtCtrl.AddFunction(iMsg, func, sKey, iSub, iOnce, iPriority)


def DoneEvent(obj, iMsg, sKey, iSub=-1):
    if getattr(obj, 'm_EvtCtrl', None) is not None:
        obj.m_EvtCtrl.DoneEvent(iMsg, sKey, iSub)


def SendMsg(iMsg, oOwner, dInfo, *args, iSub=-1, oGame=None):
    g_Sent.append((iMsg, getattr(oOwner, 'm_ID', None)))
    lstKey = g_Sub_Msg_Key[iMsg][iSub] if iSub != -1 else (iMsg,)
    oCtrl = getattr(oOwner, 'm_EvtCtrl', None)
    if oCtrl is None:
        return
    for iKey in lstKey:
        oCtrl.DoEvent(iKey, oOwner, dInfo)
        if 'Halt' in dInfo:
            break
