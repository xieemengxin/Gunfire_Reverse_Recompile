g_Sent = []


def GS2CNotify(iRoleID, sMsg):
    g_Sent.append((iRoleID, sMsg))


def R_GS2CNotify(resfunc, iRoleID, sMsg):
    GS2CNotify(iRoleID, sMsg)
