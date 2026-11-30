# 函数包装与每局钩子。
import importlib
import traceback

from . import _log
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


def _owner(sModule, sAttr):
    # attr 可以带点（'CPlayer.GetFightData'），用来包类上的方法
    oOwner = importlib.import_module(sModule)
    lParts = sAttr.split('.')
    for sPart in lParts[:-1]:
        oOwner = getattr(oOwner, sPart)
    return oOwner, lParts[-1]


def reinstall():
    for sModule, sAttr, fn in list(g_Wraps):
        oOwner, sName = _owner(sModule, sAttr)
        # 类上的方法取类自己的那一项；继承来的（如原生基类 C_frgame.CFrameGame 的方法）取继承到的那个，包装装在这个类上
        oCur = oOwner.__dict__[sName] if isinstance(oOwner, type) and sName in oOwner.__dict__ else getattr(oOwner, sName)
        if _has_layer(oCur, fn):
            continue
        setattr(oOwner, sName, _make_wrapper(fn, oCur))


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
    _log.write('error:\n' + g_Errors[-1])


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
        _round.report(True)
    except Exception:
        # apply 已经整轮回滚到上一轮结束时的完整状态（_round）；这里要让失败醒目：runtime.log、round_status.json（客户端 [Error] + 局内提示）
        _record()
        _log.write('GFDIAG round apply-failed: the mods stay as they were after the previous round (all-or-nothing rollback)')
        _round.report(False, g_Errors[-1])
    # 握手不一致会抛 ModMismatch：必须让它传出去，这一局才不会被创建
    dData = args[2] if len(args) > 2 else kwargs.get('dData')
    try:
        _netcheck.before_create(dData)
    except _netcheck.ModMismatch as e:
        _log.write('refused: %s' % e)
        raise
    oGame = orig(*args, **kwargs)
    _log.write('game created id=%s players=%s' % (
        args[0] if args else kwargs.get('iGameID'), _netcheck.player_count(dData)))
    _fire(g_StartCbs, oGame)
    return oGame


def _on_release(orig, *args, **kwargs):
    iGameID = args[0] if args else kwargs.get('iGameID')
    _log.write('game released id=%s' % iGameID)
    _fire(g_EndCbs, iGameID)
    return orig(*args, **kwargs)


def install_game_hooks():
    _netcheck.install()
    _savefilter.install()
    _hero.install()
    _inscribe.install()
    _mode.install()
    _resource.install()
    _awaken.install()
    _movediag.install()
    _bounds.install()
    _category.install()
    _ui.install()
    _csharp.install()
    wrap('cl_interface', 'CreateLogicGame')(_on_create)
    wrap('cl_interface', 'ReleaseLogicGame')(_on_release)
    reinstall()


from . import _round  # noqa: E402
from . import _netcheck  # noqa: E402  放在末尾：_netcheck 反过来用到本模块的 wrap
from . import _savefilter  # noqa: E402
from . import _hero  # noqa: E402
from . import _inscribe  # noqa: E402
from . import _mode  # noqa: E402
from . import _resource  # noqa: E402
from . import _awaken  # noqa: E402
from . import _movediag  # noqa: E402
from . import _bounds  # noqa: E402
from . import _category  # noqa: E402
from . import _ui  # noqa: E402
from . import _csharp  # noqa: E402
