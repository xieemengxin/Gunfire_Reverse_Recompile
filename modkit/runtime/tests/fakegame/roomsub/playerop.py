g_Calls = []
g_EndSinks = []     # 结束战报里依次调用的写入点（测试里放 CRecentWarContainer.WarReport 等，模拟 ParserReport 走到的地方）


def WarLevelReport(iServerIdx, iGameID, iSdkID, dInfo):
    g_Calls.append(('level', dInfo))


def WarEndReport(iServerIdx, iGameID, iSdkID, dInfo):
    g_Calls.append(('end', dInfo))
    for fn in g_EndSinks:
        fn(dInfo)
