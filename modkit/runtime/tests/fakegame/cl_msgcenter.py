MSG_WAR_DEALTOTALDAM = 2051
MSG_WAR_KILL = 2010
g_Sent = []


def SendMsg(iMsg, oOwner, dInfo, *args, iSub=-1, oGame=None):
    g_Sent.append((iMsg, getattr(oOwner, 'm_ID', None)))
