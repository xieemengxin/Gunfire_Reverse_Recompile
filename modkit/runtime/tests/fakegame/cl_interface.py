g_Calls = []


class CGame(object):
    def __init__(self, iGameID):
        self.m_GameID = iGameID


def CreateLogicGame(iGameID, iRandSeed, dData):
    g_Calls.append(('create', iGameID, iRandSeed, dData))
    return CGame(iGameID)


def ReleaseLogicGame(iGameID, sReason):
    g_Calls.append(('release', iGameID, sReason))
    return 'released'
