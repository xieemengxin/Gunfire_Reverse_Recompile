g_Calls = []


def CallOtherLogic(iTarget, sFunc, lstArgs, resfunc, iTimeout=60):
    g_Calls.append((iTarget, sFunc, lstArgs))
