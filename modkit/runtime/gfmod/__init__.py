# gfmod：mod 作者的公开接口与引导入口。
import importlib
import sys
import traceback

from . import _apply
from . import _monster
from . import _hooks
from . import _log
from . import _netcheck
from . import _registry
from ._hooks import on_game_end, on_game_start, wrap

__all__ = ['weapon', 'patch_weapon', 'attack', 'monster', 'on_game_start', 'on_game_end', 'wrap']


def _mod_id_of(cls):
    lParts = cls.__module__.split('.')
    if len(lParts) < 2 or lParts[0] != 'gfmods':
        raise ValueError('gfmod: class %r is not inside a gfmods.<id> package (module %r)'
                         % (cls.__name__, cls.__module__))
    return lParts[1]


def weapon(sid, base, name, desc=None, skills=None, effects=None, model=None):
    # effects：命中特效沿用哪把武器的，只有客户端用，逻辑层忽略
    # model：模型目录（外观），声明了就使用自己的外形号（= sid）；目录内容只有客户端用
    def deco(cls):
        _registry.declare('weapon', _mod_id_of(cls), sid, base, cls,
                          {'name': name, 'desc': desc, 'skills': skills, 'model': model})
        return cls
    return deco


def patch_weapon(sid, name=None, desc=None, skills=None, effects=None):
    # 就地修改游戏原有的武器（不登记新 SID）；多个声明按顺序叠加。desc / effects 只有客户端用
    def deco(cls):
        _registry.declare('patch_weapon', _mod_id_of(cls), sid, None, cls,
                          {'name': name, 'desc': desc, 'skills': skills, 'effects': effects})
        return cls
    return deco


def attack(sid, base, name=None):
    def deco(cls):
        _registry.declare('attack', _mod_id_of(cls), sid, base, cls, {'name': name})
        return cls
    return deco


def monster(sid, base, name=None):
    # 新增怪物。sid 取 40010–49999，DataSID = sid // 10（各 mod 怪物不能共用）；类体覆盖实例层，嵌套类 Config 覆盖模板层
    def deco(cls):
        _registry.declare('monster', _mod_id_of(cls), sid, base, cls, {'name': name})
        return cls
    return deco


def _purge_mod_modules():
    for sName in list(sys.modules):
        if sName.startswith('gfmods.'):
            del sys.modules[sName]


def _result(session):
    dState = _registry.state()
    _log.write('boot ok=%s mods=%s weapons=%s attacks=%s monsters=%s%s' % (
        dState['ok'], dState['mods'], dState['weapons'], dState['attacks'], dState['monsters'],
        ('\n' + dState['error']) if dState['error'] else ''))
    dState['fingerprint'] = session.get('fingerprint')
    dState['hook_errors'] = list(_hooks.g_Errors)
    dState['wraps'] = ['%s.%s' % (t[0], t[1]) for t in _hooks.g_Wraps]
    dState['inspect'] = {}
    try:
        for iSID in dState['weapons']:
            dState['inspect'][str(iSID)] = _apply.inspect_weapon(iSID)
    except Exception:
        dState['inspect_error'] = traceback.format_exc()
    dState['inspect_patches'] = {}
    try:
        for iSID in dState['patches']:
            dState['inspect_patches'][str(iSID)] = _apply.inspect_patch(iSID)
    except Exception:
        dState['inspect_error'] = traceback.format_exc()
    dState['inspect_monsters'] = {}
    try:
        for iSID in dState['monsters']:
            dState['inspect_monsters'][str(iSID)] = _monster.inspect_monster(iSID)
    except Exception:
        dState['inspect_error'] = traceback.format_exc()
    dState['inspect_attacks'] = {}
    try:
        for iSID in dState['attacks']:
            dState['inspect_attacks'][str(iSID)] = _apply.inspect_attack(iSID)
    except Exception:
        dState['inspect_error'] = traceback.format_exc()
    return dState


def _boot(session):
    _log.configure(session.get('report_path'))
    _registry.clear()
    _registry.set_status(True, '')
    _purge_mod_modules()
    lLoaded = []
    try:
        for dMod in session['mods']:
            for sMod in dMod['modules']:
                importlib.import_module('gfmods.%s.%s' % (dMod['id'], sMod))
            lLoaded.append(dMod['id'])
    except Exception:
        sErr = traceback.format_exc()
        _registry.clear()
        _purge_mod_modules()
        _apply.begin_round()      # 整套不启用：上一次改过的原版内容也还原
        _registry.set_status(False, sErr)
        return _result(session)
    _registry.set_loaded_mods(lLoaded)
    _registry.set_mod_dirs(session['mods'])
    _netcheck.configure(session.get('fingerprint'), session['mods'])
    try:
        _registry.apply()
        _hooks.install_game_hooks()
    except Exception:
        sErr = traceback.format_exc()
        _apply.restore_patches()  # 整套不启用：本轮已经改到原版内容上的补丁撤回
        _registry.set_status(False, sErr)
    return _result(session)
