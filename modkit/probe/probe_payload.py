# 探针 payload：平铺语句（跑在函数体内的 exec 里）。把逻辑层的事实写到 BepInEx/gfmod/probe_report.json。
import json as _json
import marshal as _marshal
import os as _os
import sys as _sys
import traceback as _traceback

_r = {'errors': []}
_root = None
for _p in [_os.getcwd()] + list(_sys.path):
    _q = _p.replace('\\', '/')
    _i = _q.lower().find('/streamingassets/')
    _c = _os.path.dirname(_q[:_i]) if _i > 0 else _q
    if _os.path.isdir(_os.path.join(_c, 'BepInEx', 'gfmod')):
        _root = _c
        break
_r['root'] = _root
_r['cwd'] = _os.getcwd()
_r['sys_path'] = list(_sys.path)
_r['meta_path'] = [repr(_x) for _x in _sys.meta_path]
_r['path_hooks'] = [repr(_x) for _x in _sys.path_hooks]
_r['version'] = _sys.version
try:
    import cllib.lib_flag as _flag
    _r['flags'] = {}
    for _k in dir(_flag):
        if _k.startswith('g_') and isinstance(getattr(_flag, _k), (int, str)):
            _r['flags'][_k] = getattr(_flag, _k)
except Exception:
    _r['errors'].append(_traceback.format_exc())
try:
    import cl_platformdata as _pd
    import cl_putdata as _put
    import cl_item as _item
    _plat = _pd.pc if _pd.IsRunPCData() else _pd.mobile
    _r['is_pc_data'] = bool(_pd.IsRunPCData())
    _r['table_types'] = {}
    for _n in ('g_ItemPath', 'g_WeaponUnlock', 'g_WeaponLock', 'g_WeaponPut', 'g_WeaponInternalPut',
               'g_WeaponTypeBySID', 'g_WeaponSIDByType', 'g_WeaponClassifyTag'):
        _r['table_types'][_n] = type(getattr(_plat, _n)).__name__
    _r['putinfo_types'] = {}
    for _k, _v in _put.g_PutInfo.items():
        _r['putinfo_types'][str(_k)] = type(_v).__name__
    _r['intertest_types'] = {}
    for _k, _v in _put.g_InterTestInfo.items():
        _r['intertest_types'][str(_k)] = type(_v).__name__
    _r['putinfo_container'] = type(_put.g_PutInfo).__name__
    _r['all_put_weapon'] = len(_put.GetAllPutWeapon())
    _r['item_module_cached'] = len(_item.g_ItemModule)
    _r['i1002'] = repr(_item.GetItemCls(1002))
except Exception:
    _r['errors'].append(_traceback.format_exc())
try:
    _dir = _os.path.join(_root, 'BepInEx', 'gfmod', 'probe_rt')
    with open(_os.path.join(_dir, 'gfmod', '_finder.pyc'), 'rb') as _fh:
        _data = _fh.read()
    _mod = type(_sys)('gfmod._finder')
    exec(_marshal.loads(_data[12:]), _mod.__dict__)
    _mod.install(_dir, [{'id': 'probe', 'version': '0', 'dir': _os.path.join(_dir, 'probemod')}])
    import gfmods.probe.hello as _hello
    _r['finder_import'] = _hello.Hello(21)
    _r['finder_file'] = _hello.__file__
    _r['meta_path_after'] = [repr(_x) for _x in _sys.meta_path]
    for _x in list(_sys.meta_path):
        if type(_x).__name__ == 'ModFinder':
            _sys.meta_path.remove(_x)
except Exception:
    _r['errors'].append(_traceback.format_exc())
try:
    with open(_os.path.join(_root, 'BepInEx', 'gfmod', 'probe_report.json'), 'w') as _fh:
        _fh.write(_json.dumps(_r, indent=1, default=repr))
except Exception:
    pass
