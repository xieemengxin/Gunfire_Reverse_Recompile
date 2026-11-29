# 公共的 perform 生成器：从零生成一个游戏对象模块（perform / 状态）并登记进游戏，供各种声明复用。
#   * 模块：gfmods_gen.<种类>.p<号>（状态 st<号>），types.ModuleType 建出、挂进 sys.modules 与父包；带 OURS（平台生成）与 KIND（哪种声明生成的）标记。
#   * perform 登记：cl_perform.g_PerformModule[号] = 模块、cl_perform.load.g_PerformPath[号] = 包名（GetPerformModule 按这两张表找，cl_perform/__init__.py:36）。
#   * 状态登记：cl_state.g_StateModule[号] = 模块（GetStateClass 的缓存）、号并进 cl_platformdata.pc.g_State（ValidState / GetAllState 按它）。
#   * 全部经 _tables 写：一轮 apply 中途出错时随日志回滚（_round 的全有或全无）；每局开始（_registry.apply）重新登记，同值写入是空操作。
#   * 占用检查：号被游戏自己的模块 / 路径表 / 状态表占着就报错；进程级认领 g_Claims：模块对象跨轮复用，同一个号在本进程里只归一种声明，
#     另一种声明（这一轮仍声明着它）要用同号时报错，而不是静默顶掉。
# 本轮由 @passive / @state 使用；@skill / @awaken 改用它的要点见 modkit/docs/passive_and_state.md「公共 perform 生成器」。
import importlib
import sys
import types

from . import _registry
from . import _tables

ROOT = 'gfmods_gen'
OURS = '_gfmod'              # 与 _skill.OURS / _apply.OURS 同名：平台生成的模块（这些模块的占用检查都认它）
KIND = '_gfmod_kind'         # 生成它的声明种类（passive / state …）

g_Claims = {}                # (命名空间 'perform' | 'state', 号) -> 声明种类；进程级，跨轮保留（模块对象也跨轮保留）


def game(name):
    return importlib.import_module(name)


def ensure_pkg(name):
    oPkg = sys.modules.get(name)
    if oPkg is None:
        oPkg = types.ModuleType(name)
        oPkg.__path__ = []
        sys.modules[name] = oPkg
        if '.' in name:
            sParent, sChild = name.rsplit('.', 1)
            setattr(ensure_pkg(sParent), sChild, oPkg)
    return oPkg


def new_module(pkg, leaf, kind):
    """建一个空模块 <pkg>.<leaf>，带平台标记。"""
    oMod = types.ModuleType('%s.%s' % (pkg, leaf))
    setattr(oMod, OURS, True)
    setattr(oMod, KIND, kind)
    return oMod


def is_ours(oMod):
    return bool(getattr(oMod, OURS, False)) or any(k.startswith('_gfmod') and getattr(oMod, k, False) is True for k in dir(oMod))


def _platform():
    oData = game('cl_platformdata')
    return game('cl_platformdata.' + ('pc' if oData.IsRunPCData() else 'mobile'))


def _claimed_by_other(space, sid, kind):
    sOther = g_Claims.get((space, sid))
    if sOther is None or sOther == kind:
        return None
    for d in _registry.declarations(sOther):
        if d['sid'] == sid:
            return sOther          # 另一种声明这一轮仍在用这个号
    return None


def check_perform_free(sid, kind, pkg):
    """perform 号能不能由 kind 声明使用：被游戏占用、或本进程里被另一种仍在声明的内容认领，抛 ValueError。"""
    oMod = game('cl_perform').g_PerformModule.get(sid)
    if oMod is not None and not is_ours(oMod):
        raise ValueError('%s sid %d is already used by the game' % (kind, sid))
    sPkg = game('cl_perform.load').g_PerformPath.get(sid)
    if sPkg is not None and not sPkg.startswith(ROOT + '.'):
        raise ValueError('%s sid %d is already used by the game' % (kind, sid))
    if _platform().GetPerformPath(sid):
        raise ValueError('%s sid %d is already used by the game' % (kind, sid))
    sOther = _claimed_by_other('perform', sid, kind)
    if sOther is not None:
        raise ValueError('%s sid %d is already used by @%s' % (kind, sid, sOther))


def register_perform(oMod, pkg, sid, kind):
    ensure_pkg(pkg)
    sys.modules[oMod.__name__] = oMod
    setattr(sys.modules[pkg], oMod.__name__.rsplit('.', 1)[1], oMod)
    _tables.set_item(game('cl_perform'), 'g_PerformModule', sid, oMod)
    _tables.set_item(game('cl_perform.load'), 'g_PerformPath', sid, pkg)
    g_Claims[('perform', sid)] = kind


def check_state_free(sid, kind):
    oMod = game('cl_state').g_StateModule.get(sid)
    if oMod is not None and not is_ours(oMod):
        raise ValueError('%s sid %d is already used by the game' % (kind, sid))
    P = _platform()
    if oMod is None and sid in getattr(P, 'g_State', ()):
        raise ValueError('%s sid %d is already used by the game (cl_platformdata g_State)' % (kind, sid))
    sOther = _claimed_by_other('state', sid, kind)
    if sOther is not None:
        raise ValueError('%s sid %d is already used by @%s' % (kind, sid, sOther))


def register_state(oMod, pkg, sid, kind):
    ensure_pkg(pkg)
    sys.modules[oMod.__name__] = oMod
    setattr(sys.modules[pkg], oMod.__name__.rsplit('.', 1)[1], oMod)
    _tables.set_item(game('cl_state'), 'g_StateModule', sid, oMod)
    _tables.add_member(_platform(), 'g_State', sid)
    g_Claims[('state', sid)] = kind


def make_class(name, base, module_name, body):
    dBody = dict(body)
    dBody['__module__'] = module_name
    return type(name, (base,), dBody)
