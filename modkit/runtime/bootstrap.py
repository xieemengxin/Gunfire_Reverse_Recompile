# 引导代码：由插件经游戏自带的 exec 通道送入，只执行一次。
# 它跑在一个函数体内的 exec 里，所以写成平铺的语句，不定义互相引用的函数。
# 插件事先写好 <游戏目录>/BepInEx/gfmod/session.json：
#   {"runtime_dir": ..., "mods": [{"id","version","dir"}], "fingerprint": ..., "report_path": ..., "loader_version": ..., "runtime_hash": ...}
import json as _json
import marshal as _marshal
import os as _os
import sys as _sys
import traceback as _traceback

_session = None
_report = {'ok': False, 'stage': 'locate', 'error': ''}
try:
    _roots = [_os.getcwd()]
    for _p in _sys.path:
        # sys.path 里是 <游戏目录>/<X>_Data/StreamingAssets/game/dataN.fls[/sub]
        _q = _p.replace('\\', '/')
        _i = _q.lower().find('/streamingassets/')
        if _i > 0:
            _roots.append(_os.path.dirname(_q[:_i]))
    for _root in _roots:
        _f = _os.path.join(_root, 'BepInEx', 'gfmod', 'session.json')
        if _os.path.isfile(_f):
            with open(_f, 'r', encoding='utf-8') as _fh:
                _session = _json.loads(_fh.read())
            break
    if _session is None:
        raise RuntimeError('session.json not found under %r' % (_roots,))

    _report['stage'] = 'finder'
    _name = 'gfmod._finder'
    if _name not in _sys.modules:
        with open(_os.path.join(_session['runtime_dir'], 'gfmod', '_finder.pyc'), 'rb') as _fh:
            _data = _fh.read()
        _mod = type(_sys)(_name)
        exec(_marshal.loads(_data[12:]), _mod.__dict__)
        _sys.modules[_name] = _mod
    _sys.modules[_name].install(_session['runtime_dir'], _session['mods'])

    _report['stage'] = 'boot'
    import gfmod
    _report = gfmod._boot(_session)
except Exception:
    _report['error'] = _traceback.format_exc()

if _session is not None and _session.get('report_path'):
    try:
        with open(_session['report_path'], 'w', encoding='utf-8') as _fh:
            _fh.write(_json.dumps(_report))
    except Exception:
        pass
