# mod 自带的新地图：把逻辑层原生数据（pxsc / 导航 / 掩体点）的 FLS 包登记进逻辑层的"资源包表"，并提供 mapinfo。
# 依据与实验结论见 modkit/docs/map_format.md：
#   - 逻辑层经 C_logic 的资源包表找地图文件；SetResourcePackage 是整表替换，所以要先按 lib_load.SetResourcePath 的做法
#     重建完整的原表（{'residx.txt': 'data0'} + residx 里的各项，键里 / 换成 .、json 换成 txt），再加上 mod 的条目，最后清 'map' 缓存。
#   - mod 的条目键 '<地图号>.pxsc' / '.map3dnavmesh' / '.hidepos'，值是相对 lib_load.g_ResourcePath 的包路径（不带 .fls）。
#   - 同名包会被进程缓存，所以包名里带内容指纹（打包时定的）。
#   - mapinfo / levelinfo / 线路不放进包，由本模块与 _level 直接提供给 cl_wardata.levelconf.load 的三个读取函数。
# 游戏模块都在函数里按需导入。
import copy
import importlib
import io
import json
import os

from . import _hooks
from . import _registry

MAP_ID_MIN = 8000000
MAP_ID_MAX = 8999999
LOAD = 'cl_wardata.levelconf.load'
UNIT = 'cl_wardata.levelconf.unitobj'
LIB_LOAD = 'cllib.lib_load'
EXTS = ('pxsc', 'map3dnavmesh', 'hidepos')

g_Maps = {}        # 地图号 -> 已建好的登记结果（build 的返回值），每轮 apply 重建
g_Installed = {}   # 最近一次写进资源包表的 mod 条目；空 = 表是游戏原样（或不知道，见 install_resources）


def _a():
    from . import _apply
    return _apply


def _mod(name):
    return importlib.import_module(name)


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def manifest_dir(mod_id, map_id):
    sDir = _registry.mod_dir(mod_id)
    if not sDir:
        raise ValueError('game_map: mod %r has no directory in the session' % (mod_id,))
    return os.path.join(sDir, 'maps', str(map_id))


def _read_json(sPath, what):
    try:
        with io.open(sPath, 'r', encoding='utf-8') as f:
            dData = json.loads(f.read())
    except (IOError, OSError) as e:
        raise ValueError('game_map: cannot read %s %r: %s' % (what, sPath, e))
    except ValueError as e:
        raise ValueError('game_map: %s %r is not valid JSON: %s' % (what, sPath, e))
    if not isinstance(dData, dict):
        raise ValueError('game_map: %s %r must be a JSON object' % (what, sPath))
    return dData


def _pack_rel(sPackAbs):
    # 相对 g_ResourcePath 的包路径，用 / 分隔（正反斜杠逻辑层都认；绝对路径与带后缀的都不行）
    sBase = os.path.abspath(getattr(_mod(LIB_LOAD), 'g_ResourcePath', '') or '.')
    try:
        sRel = os.path.relpath(os.path.abspath(sPackAbs), sBase)
    except ValueError:
        raise ValueError('game_map: mod directory and game resource directory are on different drives: %s / %s' % (sPackAbs, sBase))
    return sRel.replace('\\', '/')


def build(decl):
    # 读产物里的 maps/<地图号>/map.json（打包时生成的清单），校验后算出资源包表要加的条目
    iID = decl['sid']
    if not _is_int(iID) or not (MAP_ID_MIN <= iID <= MAP_ID_MAX):
        raise ValueError('game_map id %r out of range %d-%d' % (iID, MAP_ID_MIN, MAP_ID_MAX))
    oLoad = _mod(LOAD)
    if oLoad.g_Map2Level.get(iID):
        raise ValueError('game_map id %d is already used by the game' % iID)
    sDir = manifest_dir(decl['mod_id'], iID)
    dMan = _read_json(os.path.join(sDir, 'map.json'), 'map manifest')
    if dMan.get('id') != iID:
        raise ValueError('game_map %d: manifest says map id %r' % (iID, dMan.get('id')))
    sPack = dMan.get('pack')
    lEntries = dMan.get('entries')
    if not isinstance(sPack, str) or not sPack or '/' in sPack or '\\' in sPack or sPack.endswith('.fls'):
        raise ValueError('game_map %d: bad pack name %r in manifest' % (iID, sPack))
    if (not isinstance(lEntries, list) or sorted(lEntries) != sorted('%d.%s' % (iID, e) for e in EXTS)):
        raise ValueError('game_map %d: manifest entries must be the %s files of the map, got %r' % (iID, '/'.join(EXTS), lEntries))
    sPackAbs = os.path.join(sDir, sPack)
    if not os.path.isfile(sPackAbs + '.fls'):
        raise ValueError('game_map %d: pack file %s.fls does not exist' % (iID, sPackAbs))
    lAreas = dMan.get('areas')
    if not isinstance(lAreas, list) or not lAreas or not all(_is_int(a) and a > 0 for a in lAreas):
        raise ValueError('game_map %d: manifest areas must be a non-empty list of positive integers' % iID)
    dInfo = _read_json(os.path.join(sDir, dMan.get('mapinfo') or 'mapinfo.json'), 'mapinfo')
    sRel = _pack_rel(sPackAbs)
    return {'id': iID, 'mod_id': decl['mod_id'], 'dir': sDir, 'pack': sPack, 'pack_rel': sRel,
            'entries': {str(n): sRel for n in lEntries}, 'areas': list(lAreas), 'mapinfo': dInfo,
            'like': dMan.get('like'), 'name': dMan.get('name')}


def prepare(decls):
    for dDecl in decls:
        if dDecl['kind'] != 'game_map':
            continue
        install_hooks()
        dDecl['built_now'] = build(dDecl)
        g_Maps[dDecl['sid']] = dDecl['built_now']


# ---- 资源包表 ----

def _base_table():
    # 与 lib_load.SetResourcePath 相同的做法重建游戏原来的整表
    oLL = _mod(LIB_LOAD)
    oC = _mod('C_logic')
    dTable = {'residx.txt': 'data0'}
    oC.SetResourcePackage(dict(dTable))
    dMap = oLL.LoadResource('', 'residx', 'json')
    for sKey, sVal in dMap.items():
        sFile = sKey.replace('/', '.')
        if 'json' in sFile:
            sFile = sFile.replace('json', 'txt')
        dTable[sFile] = sVal
    return dTable


def install_resources(bForce=False):
    # 让资源包表恰好等于"游戏原表 + 当前所有 mod 地图的条目"；没变化就什么都不做。幂等。
    global g_Installed
    dWant = {}
    for iID in sorted(g_Maps):
        dWant.update(g_Maps[iID]['entries'])
    if dWant == g_Installed and not bForce:
        return False
    oC = _mod('C_logic')
    dTable = _base_table()
    oC.SetResourcePackage(dict(dTable))        # 先还原成原表；下面出错也不会留下半截的表
    oC.ClearResourceCache('map')
    g_Installed = {}
    if dWant:
        for sKey in dWant:
            if sKey in dTable:
                raise ValueError('map resource %r already exists in the game resource table' % sKey)
        dTable.update(dWant)
        oC.SetResourcePackage(dTable)
        oC.ClearResourceCache('map')
        g_Installed = dict(dWant)
    return True


def restore_resources():
    # 整套不启用 / 出错还原时：把资源包表还原成游戏原样
    g_Maps.clear()
    if g_Installed:
        try:
            install_resources(True)
        except Exception:
            _hooks._record()


def apply_map(decl):
    g_Maps[decl['sid']] = decl.get('built_now') or build(decl)
    _registry.add_finalizer('gfmod.map.resources', install_resources)


def begin_round():
    # 上一轮登记过的地图：它们在 g_MapConfig 里的 mapinfo 单元要丢掉（下一轮需要时会按新的内容重读）
    try:
        dConf = _mod(LOAD).g_MapConfig
    except ImportError:
        dConf = {}
    for iID in g_Maps:
        dConf.pop(iID, None)
    g_Maps.clear()
    if g_Installed:
        _registry.add_finalizer('gfmod.map.resources', install_resources)    # 上一轮装过而这一轮没有地图：收尾时把表还原


def rollback_round():
    restore_resources()


# ---- 钩子 ----

def _w_load_map(orig, iMap, *args, **kwargs):
    dMap = g_Maps.get(iMap)
    if dMap is None:
        return orig(iMap, *args, **kwargs)
    dConf = _mod(LOAD).g_MapConfig.setdefault(iMap, {})
    if 'map' in dConf:
        return None
    dConf['map'] = _mod(UNIT).CMapJsonUnit(copy.deepcopy(dMap['mapinfo']))
    return None


def _w_set_resource_path(orig, *args, **kwargs):
    # 游戏（再次）调用 SetResourcePath 会整表重置资源包表：重置之后把 mod 的条目补回去
    global g_Installed
    oRet = orig(*args, **kwargs)
    g_Installed = {}
    try:
        install_resources()
    except Exception:
        _hooks._record()
    return oRet


def install_hooks():
    _hooks.wrap(LOAD, 'LoadMapResource')(_w_load_map)
    try:
        bHas = hasattr(_mod(LIB_LOAD), 'SetResourcePath')
    except ImportError:
        bHas = False
    if bHas:
        _hooks.wrap(LIB_LOAD, 'SetResourcePath')(_w_set_resource_path)


# ---- 查询 ----

def inspect_map(iID):
    dInfo = {'found': iID in g_Maps}
    if not dInfo['found']:
        return dInfo
    dMap = g_Maps[iID]
    dInfo['mod'] = dMap['mod_id']
    dInfo['pack'] = dMap['pack_rel']
    dInfo['areas'] = dMap['areas']
    dInfo['installed'] = all(g_Installed.get(k) == v for k, v in dMap['entries'].items())
    dInfo['levels'] = sorted(_mod(LOAD).g_Map2Level.get(iID, []))
    try:
        oF = _mod('C_frscene')
        dInfo['readable'] = {}
        for sExt in EXTS:
            try:
                dInfo['readable'][sExt] = len(oF.ReadFile('%d.%s' % (iID, sExt), str(iID)))
            except UnicodeDecodeError as e:          # 二进制文件按文本读会走这里，说明读到了
                dInfo['readable'][sExt] = len(e.args[1])
            except BaseException as e:
                dInfo['readable'][sExt] = 'FAIL %r' % (e,)
    except ImportError:
        pass
    return dInfo
