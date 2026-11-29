# 现有地图上的新关卡：关卡表（g_LevelConfig / g_Map2Level）、地图里的 levelinfo 单元与线路单元（g_MapConfig[map]）、
# 以及指定幕与关序的关卡池（wm3001.CLevelCtrlElement.m_LevelCtrlConf）。依据与各表的取舍见 modkit/docs/level_tables.md。
# 游戏模块都在函数里按需导入。
import copy
import io
import json
import os
import re

from . import _hooks
from . import _insert
from . import _map
from . import _registry
from . import _tables

# 游戏现有关 id 首位只有 1、7、9；第 2 位是幕号，百位是游戏类型（1 = 歼灭，主线关卡池按它加权）。mod 关用首位 8。
LEVEL_ID_MIN = 8000000
LEVEL_ID_MAX = 8999999
LOAD = 'cl_wardata.levelconf.load'
UNIT = 'cl_wardata.levelconf.unitobj'
WAR_CTRL = 'cl_wardata.wm3001'
LINE_PREFIX = 'gfmod_'

g_Own = {}         # 关 id -> 已登记的结果（build 的返回值）
g_Lines = {}       # (地图号, 线路名) -> 线路 JSON（解析后的 dict）
g_OwnPools = {}    # id(新池) -> (新池, 原池)
g_PoolKeys = set() # 动过的 (幕, 关序)
g_RoundPools = {}  # 本轮已经建好的池：(幕, 关序) -> 新池
g_Inserts = {}     # 幕 -> [(插在原第 k 关之前, 声明顺序, 关 id, 权重)]
g_InsertLayers = {}  # 幕 -> (平移后的层配置, 平移前的层配置)
g_Restore = {}     # (类名, 属性名) -> [类, 属性名, 原值, 最新的值]：层配置之外被平移过的表


def _a():
    from . import _apply
    return _apply


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _load():
    return _a()._game(LOAD)


def _ctrl_class():
    return _a()._game(WAR_CTRL).CLevelCtrlElement


def line_name(mod_id, rel):
    # 线路名在同一张地图里必须唯一，且不能与原版重名：mod id + 相对路径
    sStem = re.sub(r'[^0-9A-Za-z]+', '_', os.path.splitext(rel)[0]).strip('_')
    return '%s%s_%s' % (LINE_PREFIX, mod_id, sStem)


def _read_json(mod_id, rel, what):
    sDir = _registry.mod_dir(mod_id)
    if not sDir:
        raise ValueError('level: mod %r has no directory in the session, cannot read %s' % (mod_id, rel))
    if not isinstance(rel, str) or not rel or os.path.isabs(rel):
        raise ValueError('level: %s path must be a relative path, got %r' % (what, rel))
    sNorm = os.path.normpath(rel)
    if sNorm == '..' or sNorm.startswith('..' + os.sep) or sNorm == '.':
        raise ValueError('level: %s path escapes the mod directory: %r' % (what, rel))
    sFull = os.path.join(sDir, sNorm)
    try:
        with io.open(sFull, 'r', encoding='utf-8') as f:
            dData = json.loads(f.read())
    except (IOError, OSError) as e:
        raise ValueError('level: cannot read %s %r: %s' % (what, rel, e))
    except ValueError as e:
        raise ValueError('level: %s %r is not valid JSON: %s' % (what, rel, e))
    if not isinstance(dData, dict):
        raise ValueError('level: %s %r must be a JSON object' % (what, rel))
    return dData


def _files(decl):
    # 读进并缓存线路与 levelinfo 的 JSON（文件在进程内不会变）
    if 'json' in decl:
        return decl['json']
    dMeta = decl['meta']
    dRooms = []
    for iArea, dLines in dMeta['rooms']:
        dOut = {}
        for sFile, iWeight in dLines.items():
            dLine = _read_json(decl['mod_id'], sFile, 'line file')
            if 'area' in dLine and dLine['area'] != iArea:
                raise ValueError('level %d: line %r has area %r but is placed in room area %r'
                                 % (decl['sid'], sFile, dLine['area'], iArea))
            dOut[sFile] = dLine
        dRooms.append((iArea, dOut))
    dInfo = _read_json(decl['mod_id'], dMeta['info'], 'info file') if dMeta.get('info') else None
    decl['json'] = (dRooms, dInfo)
    return decl['json']


def _pool_of(iLayer, iSlot):
    dConf = _ctrl_class().m_LevelCtrlConf
    if iLayer not in dConf:
        raise ValueError('layer %r does not exist in the level pools (layers: %r)' % (iLayer, sorted(dConf)))
    dLayer = dConf[iLayer]
    if iSlot not in dLayer['CtrlInfo']:
        raise ValueError('layer %r has no slot %r (slots: %r)' % (iLayer, iSlot, sorted(dLayer['CtrlInfo'])))
    return dLayer['CtrlInfo'][iSlot]


def _orig_pool(cur):
    t = g_OwnPools.get(id(cur))
    return t[1] if t is not None and t[0] is cur else cur


def _pick_like(oLoad, iMap, lAreas, iLike):
    dLevelConf = oLoad.g_LevelConfig
    if iLike is not None:
        if iLike not in dLevelConf or dLevelConf[iLike].get('map') != iMap:
            raise ValueError('like level %r is not a game level on map %r' % (iLike, iMap))
        return iLike
    lAll = sorted(l for l in oLoad.g_Map2Level.get(iMap, []) if l in dLevelConf and l not in g_Own)
    if not lAll:
        raise ValueError('map %r has no game level to copy settings from' % (iMap,))
    for iLevel in lAll:
        if set(lAreas) <= set(dLevelConf[iLevel]['arealine']):
            return iLevel
    return lAll[0]


def _pick_like_for_mod_map(oLoad, iID, iLike):
    # mod 地图上的新关：like 必须是一个原版关（客户端表克隆它的行、存档里换成它的 id），不要求在同一张地图上
    dLevelConf = oLoad.g_LevelConfig
    if iLike is None:
        raise ValueError('level %d: a level on a mod map needs like=<a game level id>' % iID)
    if iLike not in dLevelConf or iLike in g_Own:
        raise ValueError('level %d: like level %r is not a game level' % (iID, iLike))
    return iLike


def build(decl):
    A = _a()
    iID = decl['sid']
    dMeta = decl['meta']
    if not _is_int(iID) or not (LEVEL_ID_MIN <= iID <= LEVEL_ID_MAX):
        raise ValueError('level id %r out of range %d-%d' % (iID, LEVEL_ID_MIN, LEVEL_ID_MAX))
    iLayer, iMap = dMeta['layer'], dMeta['map']
    bFree = iLayer is None                      # 不放进任何池，由自定义幕（act）的 slots 引用
    bInsert = dMeta.get('insert_before') is not None
    iSlot = dMeta['insert_before'] if bInsert else dMeta['slot']      # 插入时：被它挤到后面的原关序，池的结构以它为模板
    if bFree:
        if not 1 <= iID // 100000 % 10 <= 9:
            raise ValueError('level %d: 2nd digit of the id must be 1-9 (the monster pool layer)' % iID)
    elif iID // 100000 % 10 != iLayer:
        raise ValueError('level %d: the 2nd digit of the id (%d) must equal layer %r'
                         % (iID, iID // 100000 % 10, iLayer))
    oLoad = _load()
    if iID in oLoad.g_LevelConfig and iID not in g_Own:
        raise ValueError('level id %d is already used by the game' % iID)
    bModMap = iMap in _map.g_Maps
    if iMap not in oLoad.g_Map2Level and not bModMap:
        raise ValueError('level %d: map %r does not exist' % (iID, iMap))
    dRooms, dInfoJson = _files(decl)
    lAreas = [a for a, _ in dRooms]
    if len(set(lAreas)) != len(lAreas):
        raise ValueError('level %d: an area appears twice in rooms: %r' % (iID, lAreas))
    if bModMap:
        iLike = _pick_like_for_mod_map(oLoad, iID, dMeta.get('like'))
    else:
        iLike = _pick_like(oLoad, iMap, lAreas, dMeta.get('like'))
    dLike = oLoad.g_LevelConfig[iLike]
    lMapAreas = _map.g_Maps[iMap]['areas'] if bModMap else ()
    for iArea in lAreas:
        if bModMap and iArea not in lMapAreas:
            raise ValueError('level %d: room area %r is not an area of map %d (areas %r)' % (iID, iArea, iMap, lMapAreas))
    dArea, dLines = {}, {}
    for (iArea, dFiles), (_, dWeights) in zip(dRooms, dMeta['rooms']):
        dArea[iArea] = {}
        for sFile, dLine in dFiles.items():
            sName = line_name(decl['mod_id'], sFile)
            dArea[iArea][sName] = dWeights[sFile]
            dLines[sName] = dLine
    if bModMap:
        for iArea in lMapAreas:
            dArea.setdefault(iArea, {})        # 地图声明的区域里没有线路的占位区域（如 99）：场景要按它加载，必须在 arealine 里
    else:
        for iArea, dOld in dLike['arealine'].items():
            if iArea not in dArea and not dOld:
                dArea[iArea] = {}          # 原版关里没有线路的占位区域（如 99）保留
    lTopology = dMeta.get('topology')
    if lTopology is None:
        lTopology = [lAreas]
    else:
        lTopology = copy.deepcopy(lTopology)
        for iArea in (lTopology[0] if lTopology else []):
            if iArea not in dArea or not dArea[iArea]:
                raise ValueError('level %d: topology refers to area %r which has no lines' % (iID, iArea))
    dConf = {'map': iMap, 'arealine': dArea, 'topology': lTopology}   # 不带 roundfilter：任何周目都可选
    dPool = {'NormalWeight': {iID // 100 % 10: 1}, 'Ratio': (1,)} if bFree else _pool_of(iLayer, iSlot)
    iType = iID // 100 % 10
    if iType not in dPool.get('NormalWeight', {}):
        raise ValueError('level %d: game type %d (hundreds digit of the id) is not in the NormalWeight of layer %r slot %r (%r)'
                         % (iID, iType, iLayer, iSlot, sorted(dPool.get('NormalWeight', {}))))
    if not bInsert and not dMeta.get('exclusive') and dPool.get('Ratio', (0,))[0] <= 0:
        raise ValueError('level %d: layer %r slot %r never picks normal levels (Ratio %r); use exclusive=True'
                         % (iID, iLayer, iSlot, dPool.get('Ratio')))
    if dInfoJson is not None:
        dInfo = dInfoJson
    else:
        tKey = (iMap, iLike)
        if decl.get('raw_info_key') != tKey:
            try:
                dRaw = A._game('cllib.lib_load').LoadResource(str(oLoad.g_LevelConfig[iLike]['map'] if bModMap else iMap), 'levelinfo', 'json')
            except Exception:
                dRaw = {}
            dRec = dRaw.get(str(iLike))
            if bModMap:
                # like 关在别的地图上：它 levelinfo 里的数值（难度、怪物属性调整）可以沿用，位置类数据（触发点、路点、目标点）不属于这张地图
                dRec = {k: v for k, v in (dRec or {}).items() if k not in ('TriEvt', 'WayPt', 'goalpos')}
                dRec['SpawnRule'] = []
            decl['raw_info'] = dRec
            decl['raw_info_key'] = tKey
        dInfo = decl['raw_info']
    return {'conf': dConf, 'info': copy.deepcopy(dInfo) if dInfo is not None else None, 'lines': dLines,
            'like': iLike, 'map': iMap, 'layer': iLayer, 'slot': iSlot, 'insert': bInsert, 'free': bFree}


def prepare(decls):
    dExcl = {}
    for dDecl in decls:
        if dDecl['kind'] != 'level':
            continue
        install_hooks()
        if dDecl['meta'].get('insert_before') is not None:
            install_insert_hooks()
        dMeta = dDecl['meta']
        dDecl['built_now'] = build(dDecl)
        if not dDecl['built_now']['insert'] and not dDecl['built_now']['free']:
            dExcl.setdefault((dMeta['layer'], dMeta['slot']), set()).add(bool(dMeta.get('exclusive')))
    for tKey, sKinds in dExcl.items():
        if len(sKinds) > 1:
            raise ValueError('layer %r slot %r has both exclusive and non-exclusive mod levels; use one kind per pool' % tKey)


# ---- 写表 ----

def _remove_key(module, name, key):
    oCur = getattr(module, name)
    if key in oCur:
        oNew = _tables._thaw(oCur)
        del oNew[key]
        _tables._bind(module, name, _tables._refreeze(oCur, oNew))


def _register(built, iID):
    oLoad = _load()
    _tables.set_item(oLoad, 'g_LevelConfig', iID, copy.deepcopy(built['conf']))
    _tables.add_to_group(oLoad, 'g_Map2Level', built['map'], iID)
    for sName, dLine in built['lines'].items():
        g_Lines[(built['map'], sName)] = dLine


def register_all():
    # load.Init() / ReloadMap() 重建了表之后重新补上
    for iID, built in list(g_Own.items()):
        _register(built, iID)


def inject_units(iMap):
    # 地图里已经有 levelinfo 单元字典时，补上 mod 关的单元（没有 levelinfo 记录的关走 GetLevelConfData 的后备路径）
    oLoad = _load()
    dMapConf = oLoad.g_MapConfig.get(iMap)
    if not dMapConf or 'level' not in dMapConf:
        return
    oUnit = _a()._game(UNIT)
    for iID, built in g_Own.items():
        if built['map'] == iMap and built['info'] is not None and iID not in dMapConf['level']:
            dMapConf['level'][iID] = oUnit.CLevelJsonUnit(copy.deepcopy(built['info']))


def _w_load_base(orig, *args, **kwargs):
    oRet = orig(*args, **kwargs)
    register_all()
    return oRet


def _w_load_level(orig, iMap, *args, **kwargs):
    if iMap in _map.g_Maps:
        # mod 地图没有 levelinfo 资源：单元全部由 level 的登记提供
        _load().g_MapConfig.setdefault(iMap, {}).setdefault('level', {})
        inject_units(iMap)
        return None
    oRet = orig(iMap, *args, **kwargs)
    inject_units(iMap)
    return oRet


def _w_load_line(orig, iMap, sLineName, *args, **kwargs):
    dLine = g_Lines.get((iMap, sLineName))
    if dLine is None:
        return orig(iMap, sLineName, *args, **kwargs)
    oLoad = _load()
    dLineInfo = oLoad.g_MapConfig.setdefault(iMap, {}).setdefault('line', {})
    if sLineName in dLineInfo:
        return None
    dLineInfo[sLineName] = _a()._game(UNIT).CLineJsonUnit(copy.deepcopy(dLine))
    return None


def install_hooks():
    _hooks.wrap(LOAD, 'LoadBaseResource')(_w_load_base)
    _hooks.wrap(LOAD, 'LoadLevelResource')(_w_load_level)
    _hooks.wrap(LOAD, 'LoadLineResource')(_w_load_line)


def install_insert_hooks():
    _hooks.wrap('cl_warmgr.levelctrl', 'CLevelCtrlElement.Load')(_w_ctrl_load)


def _rebind_pool(iLayer, iSlot, oPool):
    oCtrl = _ctrl_class()
    dLayer = oCtrl.m_LevelCtrlConf[iLayer]
    dCtrlInfo = dict(dLayer['CtrlInfo'])
    dCtrlInfo[iSlot] = oPool
    dNewLayer = dict(dLayer)
    dNewLayer['CtrlInfo'] = dCtrlInfo
    _tables.set_item(oCtrl, 'm_LevelCtrlConf', iLayer, dNewLayer)


def _pool_entry():
    return {'PlayerCnt': 0, 'RoundInfo': {}, 'UnSpawnRuleInfo': [], 'ChooseAction': None}


def _apply_pool(decl, built):
    iID = decl['sid']
    iLayer, iSlot = built['layer'], built['slot']
    tKey = (iLayer, iSlot)
    dMeta = decl['meta']
    oCur = _pool_of(iLayer, iSlot)
    oOrig = _orig_pool(oCur)
    oBase = g_RoundPools.get(tKey)
    if oBase is None:
        oBase = oOrig
        lStore = ()
        lMed, lHard = oOrig.get('MediumStore', ()), oOrig.get('HardStore', ())
        if dMeta.get('exclusive'):
            lMed, lHard = (), ()
        else:
            lStore = tuple(oOrig.get('NormalStore', ()))
    else:
        lStore = tuple(oBase.get('NormalStore', ()))
        lMed, lHard = oBase.get('MediumStore', ()), oBase.get('HardStore', ())
    if iID not in lStore:
        lStore = lStore + (iID,)
    oNew = dict(oBase)
    oNew['NormalStore'] = lStore
    oNew['MediumStore'] = lMed
    oNew['HardStore'] = lHard
    dFilter = dict(oBase.get('NormalFilter', {}))
    dFilter[iID] = _pool_entry()
    oNew['NormalFilter'] = dFilter
    dWeight = dict(oBase.get('LevelChooseWeight', {}))
    dWeight[iID] = dMeta['weight']
    oNew['LevelChooseWeight'] = dWeight
    g_OwnPools[id(oNew)] = (oNew, oOrig)
    g_RoundPools[tKey] = oNew
    g_PoolKeys.add(tKey)
    _rebind_pool(iLayer, iSlot, oNew)


def _apply_extra(sCls, sAttr, fn):
    oCls = getattr(_a()._game(WAR_CTRL), sCls, None)
    if oCls is None or not hasattr(oCls, sAttr):
        return
    oOld = getattr(oCls, sAttr)
    oNew = fn(oOld)
    if oNew is oOld:
        return
    tKey = (sCls, sAttr)
    if tKey in g_Restore:
        g_Restore[tKey][3] = oNew
    else:
        g_Restore[tKey] = [oCls, sAttr, oOld, oNew]
    _tables._bind(oCls, sAttr, oNew)


def _insert_pool(oTemplate, iID, iWeight):
    oPool = dict(oTemplate)
    oPool['NormalStore'] = (iID,)
    oPool['MediumStore'] = ()
    oPool['HardStore'] = ()
    oPool['NormalFilter'] = {iID: _pool_entry()}
    oPool['LevelChooseWeight'] = {iID: iWeight}
    return oPool


def finalize_inserts():
    # 在所有按 slot 的池都改好之后，对每一幕做一次"关序重排"：插入新关序，其后的关序与所有按关序的表一起后移
    oCtrl = _ctrl_class()
    for iLayer, lIns in sorted(g_Inserts.items()):
        dLayer = oCtrl.m_LevelCtrlConf[iLayer]
        iSize = dLayer['CtrlSize']
        dMap, lInserted = _insert.plan([(k, o) for k, o, _, _ in lIns], iSize)
        lSorted = sorted(lIns, key=lambda x: (x[0], x[1]))
        dPools = {}
        for (iNew, k), (_, _, iID, iWeight) in zip(lInserted, lSorted):
            dPools[iNew] = _insert_pool(dLayer['CtrlInfo'][k], iID, iWeight)
        dNew = _insert.shift_layer(dLayer, dMap, lInserted, dPools)
        g_InsertLayers[iLayer] = (dNew, dLayer)
        _tables.set_item(oCtrl, 'm_LevelCtrlConf', iLayer, dNew)
        for sCls, sAttr, fn in _insert.extras(iLayer, dMap, lInserted):
            _apply_extra(sCls, sAttr, fn)
        _apply_extra('CLevelCtrlElement', 'm_LayerAndLevelMap',
                     lambda d, i=iLayer, m=dMap, li=lInserted: _insert.layer_and_level_map(i, m, li, d))
        _insert.set_state(iLayer, dMap, lInserted, iSize)


def _w_ctrl_load(orig, self, dData, *args, **kwargs):
    # 读档：存档里是原版的关序，换成这一局（插了关序之后）的关序
    from . import _act
    dData = _insert.convert_level_dict(dData, _insert.level_to_new)
    if isinstance(dData, dict) and isinstance(dData.get('LayerNum'), int) and _act.g_Layout:
        dData = dict(dData)
        dData['LayerNum'] = _act.to_new_layer(dData['LayerNum'])
    return orig(self, dData, *args, **kwargs)


def apply_level(decl):
    built = decl.get('built_now') or build(decl)
    iID = decl['sid']
    g_Own[iID] = built
    _register(built, iID)
    if built['free']:
        pass
    elif built['insert']:
        g_Inserts.setdefault(built['layer'], []).append(
            (built['slot'], len(g_Inserts.get(built['layer'], [])), iID, decl['meta']['weight']))
        _registry.add_finalizer('level.insert', finalize_inserts)
    else:
        _apply_pool(decl, built)
    inject_units(built['map'])


def _undo_inserts():
    for oCls, sAttr, oOld, oNew in list(g_Restore.values()):
        if getattr(oCls, sAttr) is oNew:
            _tables._bind(oCls, sAttr, oOld)
    g_Restore.clear()
    if g_InsertLayers:
        oCtrl = _ctrl_class()
        for iLayer, (dNew, dOld) in list(g_InsertLayers.items()):
            if oCtrl.m_LevelCtrlConf.get(iLayer) is dNew:
                _tables.set_item(oCtrl, 'm_LevelCtrlConf', iLayer, dOld)
    g_InsertLayers.clear()
    g_Inserts.clear()
    _insert.clear_state()


def begin_round():
    # 每轮 apply 开始：撤销上一轮登记的关卡与池子改动，之后重新登记
    oLoad = None
    try:
        oLoad = _load()
    except ImportError:
        pass
    _undo_inserts()
    for tKey in list(g_PoolKeys):
        try:
            oCur = _pool_of(*tKey)
        except (KeyError, ValueError, ImportError):
            continue
        t = g_OwnPools.get(id(oCur))
        if t is not None and t[0] is oCur:
            _rebind_pool(tKey[0], tKey[1], t[1])
    g_PoolKeys.clear()
    g_RoundPools.clear()
    g_OwnPools.clear()
    if oLoad is not None:
        for iID, built in list(g_Own.items()):
            _remove_key(oLoad, 'g_LevelConfig', iID)
            lGroup = oLoad.g_Map2Level.get(built['map'])
            if lGroup is not None and iID in lGroup:
                oNew = [x for x in lGroup if x != iID]
                if oNew:
                    _tables.set_item(oLoad, 'g_Map2Level', built['map'], oNew)
                else:
                    _remove_key(oLoad, 'g_Map2Level', built['map'])      # mod 地图上只有我们的关：整个键去掉
            dMapConf = oLoad.g_MapConfig.get(built['map'])
            if dMapConf:
                dMapConf.get('level', {}).pop(iID, None)
                for sName in built['lines']:
                    dMapConf.get('line', {}).pop(sName, None)
    g_Own.clear()
    g_Lines.clear()


def rollback_round():
    # apply 中途出错、_tables 已经把表还原之后：清掉本模块的记录（begin_round 已经撤销过上一轮的登记）
    g_PoolKeys.clear()
    g_RoundPools.clear()
    g_OwnPools.clear()
    g_Own.clear()
    g_Lines.clear()
    g_Inserts.clear()
    g_InsertLayers.clear()
    g_Restore.clear()
    _insert.clear_state()


def inspect_level(iID):
    A = _a()
    dInfo = {'found': False}
    oLoad = _load()
    dConf = oLoad.g_LevelConfig.get(iID)
    if dConf is None:
        return dInfo
    dInfo['found'] = True
    iMap = dConf['map']
    dInfo['map'] = iMap
    dInfo['arealine'] = {str(k): sorted(v) for k, v in dConf['arealine'].items()}
    dInfo['topology'] = dConf['topology']
    dInfo['in_map2level'] = iID in oLoad.g_Map2Level.get(iMap, [])
    dInfo['own'] = iID in g_Own
    if iID in g_Own:
        built = g_Own[iID]
        dInfo['like'] = built['like']
        dInfo['has_info'] = built['info'] is not None
        iLayer, iSlot = built['layer'], built['slot']
        dInfo['layer'] = iLayer
        if built['free']:
            dInfo['in_pool'] = False
            oPool = {'NormalStore': ()}
        elif built['insert']:
            dState = _insert.g_Shift.get(iLayer, {})
            dInfo['insert_before'] = iSlot
            dInfo['inserted_slot'] = next((n for n, s in sorted(dState.get('inserted', {}).items()) if n and
                                           iID in _pool_of(iLayer, n)['NormalStore']), None)
            dInfo['ctrl_size'] = _ctrl_class().m_LevelCtrlConf[iLayer]['CtrlSize']
            dInfo['in_pool'] = dInfo['inserted_slot'] is not None
            oPool = _pool_of(iLayer, dInfo['inserted_slot']) if dInfo['in_pool'] else {'NormalStore': ()}
        else:
            oPool = _pool_of(iLayer, iSlot)
            dInfo['slot'] = iSlot
            dInfo['in_pool'] = iID in oPool['NormalStore']
        dInfo['weight'] = oPool.get('LevelChooseWeight', {}).get(iID)
        dInfo['pool_normal_store'] = list(oPool['NormalStore'])
    dMapConf = oLoad.g_MapConfig.get(iMap, {})
    dInfo['unit_loaded'] = iID in dMapConf.get('level', {})
    dInfo['lines_loaded'] = sorted(n for n in dMapConf.get('line', {}) if (iMap, n) in g_Lines)
    return dInfo
