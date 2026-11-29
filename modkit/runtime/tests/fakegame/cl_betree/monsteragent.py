g_Calls = []


def Struck(oOwner, sKey, iDelayFrame):
    g_Calls.append(('Struck', oOwner.m_ID, sKey, iDelayFrame))
    oOwner.struck.append((sKey, iDelayFrame))
    oOwner.events.append('struck')
