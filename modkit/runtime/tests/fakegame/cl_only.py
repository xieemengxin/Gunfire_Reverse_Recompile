import types

g_IsStableRun = False


def ReadOnly(x):
    if g_IsStableRun:
        return x
    if isinstance(x, dict):
        return types.MappingProxyType(dict(x))
    if isinstance(x, list):
        return tuple(x)
    if isinstance(x, set):
        return frozenset(x)
    return x

GAME_FRAME = 25
