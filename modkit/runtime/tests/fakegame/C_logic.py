# 假的 C_logic：只模拟资源包表（整表替换）与 'map' 缓存。
g_Table = {}
CALLS = []


def SetResourcePackage(d):
    global g_Table
    g_Table = dict(d)
    CALLS.append(('set', dict(d)))


def ClearResourceCache(kind):
    CALLS.append(('clear', kind))
