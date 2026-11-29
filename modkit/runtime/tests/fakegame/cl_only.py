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

# 对象标志（真代码 cl_only.py:66-80）
PY_FLAG_NONE = 0
PY_FLAG_DIED = 1
PY_FLAG_DYING = 2
PY_FLAG_DEAD = PY_FLAG_DIED | PY_FLAG_DYING
PY_FLAG_EXCLUDEHATE = 16
PY_FLAG_EXCLUDEMONSTERHATE = 32
PY_FLAG_MONSTERTARGET = PY_FLAG_DEAD | PY_FLAG_EXCLUDEMONSTERHATE
