g_Calls = []


def WarLevelReport(iServerIdx, iGameID, iSdkID, dInfo):
    g_Calls.append(('level', dInfo))


def WarEndReport(iServerIdx, iGameID, iSdkID, dInfo):
    g_Calls.append(('end', dInfo))
