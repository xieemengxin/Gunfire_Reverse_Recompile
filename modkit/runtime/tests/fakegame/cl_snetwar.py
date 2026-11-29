g_Sent = []


def GS2CMonsterActionSM(oVictim, iType, sArgsName, fArgsValue):
    g_Sent.append(('ActionSM', oVictim.m_ID, iType, sArgsName, fArgsValue))


def GS2CStruckMonster(oVictim, iType, iPart):
    g_Sent.append(('Struck', oVictim.m_ID, iType, iPart))
