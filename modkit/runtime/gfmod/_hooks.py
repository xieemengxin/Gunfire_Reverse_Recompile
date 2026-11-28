# 函数包装与每局钩子。
import importlib
import traceback

from . import _registry

MARK = '_gfmod_fn'
ORIG = '_gfmod_orig'

g_Wraps = []        # [(module_name, attr, fn)]
g_StartCbs = []
g_EndCbs = []
g_Errors = []


def wrap(module_name, attr):
    def deco(fn):
        for tEntry in g_Wraps:
            if tEntry[0] == module_name and tEntry[1] == attr and tEntry[2] is fn:
                return fn
        g_Wraps.append((module_name, attr, fn))
        return fn
    return deco


def _has_layer(func, fn):
    while func is not None:
        if getattr(func, MARK, None) is fn:
            return True
        func = getattr(func, ORIG, None)
    return False


def _make_wrapper(fn, orig):
    def wrapper(*args, **kwargs):
        return fn(orig, *args, **kwargs)
    wrapper.__name__ = getattr(orig, '__name__', 'wrapper')
    setattr(wrapper, MARK, fn)
    setattr(wrapper, ORIG, orig)
    return wrapper


def reinstall():
    for sModule, sAttr, fn in list(g_Wraps):
        oModule = importlib.import_module(sModule)
        oCur = getattr(oModule, sAttr)
        if _has_layer(oCur, fn):
            continue
        setattr(oModule, sAttr, _make_wrapper(fn, oCur))


def on_game_start(fn):
    if fn not in g_StartCbs:
        g_StartCbs.append(fn)
    return fn


def on_game_end(fn):
    if fn not in g_EndCbs:
        g_EndCbs.append(fn)
    return fn


def _record():
    g_Errors.append(traceback.format_exc())


def _fire(lCbs, arg):
    for fn in list(lCbs):
        try:
            fn(arg)
        except Exception:
            _record()


def _on_create(orig, *args, **kwargs):
    try:
        _registry.apply()
        reinstall()
    except Exception:
        _record()
    oGame = orig(*args, **kwargs)
    _fire(g_StartCbs, oGame)
    return oGame


def _on_release(orig, *args, **kwargs):
    iGameID = args[0] if args else kwargs.get('iGameID')
    _fire(g_EndCbs, iGameID)
    return orig(*args, **kwargs)


def install_game_hooks():
    wrap('cl_interface', 'CreateLogicGame')(_on_create)
    wrap('cl_interface', 'ReleaseLogicGame')(_on_release)
    reinstall()
