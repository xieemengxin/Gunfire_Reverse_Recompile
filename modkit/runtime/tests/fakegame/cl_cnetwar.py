# 假的 cl_cnetwar：只有 C2GSClientEvent（原版只处理类型 1 / 2）。
g_Calls = []


def C2GSClientEvent(who, iType, lstClientKey):
    g_Calls.append((getattr(who, 'm_ID', None), iType, list(lstClientKey)))
