# 自定义幕：新增一整幕（一个新的层号），原版各幕顺延。依据与各表的取舍见 modkit/docs/act_tables.md。
# 做法：对 m_LevelCtrlConf 的层号重排（新幕占一个层号、之后的原版幕顺延），层号为键的配置表一并平移；
# 新幕的所有"按层配置"沿用 like 幕（游戏自带的 GetBaseLayer 钩子把实际层号换成配置层号，ChooseItem 等按它回退）。
# 每局的路线（route）：层号表是全局的，"能打到第几层"却是每局的（CWarManager.m_MaxLayer：缺省 3、有进度 4，CL mobject.py:838-852）。
# 原版层 o 在 o <= 最大层数时可玩；mod 幕在前一幕解锁时可玩（after=0 / "end" 总可玩；require_unlocked=False 也总可玩）。
# GetMaxLayer 返回路线的最后一层（实际层号），GetTransferInfo 从 Boss 关去下一层时跳过路线外的层——锁着的原版层（最大层数 3 时的第 4 幕、第 5 层）永远不进。
import copy

from . import _hooks
from . import _insert
from . import _log
from . import _registry
from . import _tables

WAR_CTRL = 'cl_wardata.wm3001'
ENDLESS_MAX = 999999  # CL mobject.py:37 ENDLESS_MAX_LAYER：无尽模式的最大层数
g_Acts = []         # 本轮登记的幕声明（声明顺序）
g_Layout = {}       # {'orig_to_new': {…}, 'new_to_orig': {…}, 'acts': {新层号: {'id','like','after','require_unlocked'}}, 'orig_sizes': {原层号: CtrlSize}}
g_Saved = {}        # 'conf' -> (新的 m_LevelCtrlConf, 旧的)；(类名, 属性) -> [类, 属性, 原值, 最新值]


def _a():
    from . import _apply
    return _apply


def _ctrl_class():
    return _a()._game(WAR_CTRL).CLevelCtrlElement


def to_orig_layer(iLayer):
    t = g_Layout
    if not t:
        return iLayer
    if iLayer in t['acts']:
        return t['acts'][iLayer]['like']
    return t['new_to_orig'].get(iLayer, iLayer)


def to_new_layer(iLayer):
    return g_Layout['orig_to_new'].get(iLayer, iLayer) if g_Layout else iLayer


def _playable(n, iMax):
    t = g_Layout
    if n in t['acts']:
        a = t['acts'][n]
        return a['after'] in ('end', 0) or not a.get('require_unlocked', True) or a['after'] <= iMax
    return t['new_to_orig'].get(n, n) <= iMax


def route(iMax):
    """最大层数为 iMax（原版编号：3 / 4）的一局能走的实际层号（升序）。没有幕声明时是 None（不管）。"""
    t = g_Layout
    if not t:
        return None
    return [n for n in sorted(set(t['new_to_orig']) | set(t['acts'])) if _playable(n, iMax)]


def _final_layer(oWarMgr):
    try:
        return bool(oWarMgr.IsFinalLayer())
    except Exception:
        return False


def _route_of(oWarMgr, iMax):
    """这一局的路线；无尽（最大层数 999999）或最终层模式（IsFinalLayer：m_MaxLayer 已由游戏按实际层号设好，npcaction.py:508-525）不管，返回 None。"""
    if not g_Layout or not isinstance(iMax, int) or iMax >= ENDLESS_MAX or _final_layer(oWarMgr):
        return None
    lRoute = route(iMax)
    if lRoute and getattr(oWarMgr, '_gfmod_act_route', None) != (iMax, lRoute):
        try:
            oWarMgr._gfmod_act_route = (iMax, lRoute)
            _log.write('GFDIAG act route max=%d layers=%s acts=%s' % (iMax, lRoute, [g_Layout['acts'][n]['id'] for n in lRoute if n in g_Layout['acts']]))
        except Exception:
            pass
    return lRoute or None


def is_mod_layer(iLayer):
    return bool(g_Layout) and iLayer in g_Layout['acts']


def save_layer(iLayer):
    """存档 / 战绩里写的层号：原版幕换回原版编号；mod 幕在原版里没有编号，返回 None（存档点 / 战绩里不写它）。"""
    if is_mod_layer(iLayer):
        return None
    return to_orig_layer(iLayer)


def prepare(decls):
    seen = set()
    for d in decls:
        if d['kind'] != 'act':
            continue
        m = d['meta']
        if d['sid'] in seen:
            raise ValueError('duplicate act id %r' % (d['sid'],))
        seen.add(d['sid'])
        if not isinstance(d['sid'], str) or not d['sid']:
            raise ValueError('act id must be a non-empty string, got %r' % (d['sid'],))
        if m['after'] != 'end' and (isinstance(m['after'], bool) or not isinstance(m['after'], int) or m['after'] < 0):
            raise ValueError('act %s: after must be 0 (before the first act), an original act number (>= 1) or "end"' % d['sid'])
        if not isinstance(m.get('require_unlocked', True), bool):
            raise ValueError('act %s: require_unlocked must be True / False' % d['sid'])
        if not m['slots']:
            raise ValueError('act %s: slots must have at least one fight slot' % d['sid'])
    oCtrl = _ctrl_class()
    for d in decls:
        if d['kind'] != 'act':
            continue
        m = d['meta']
        conf = oCtrl.m_LevelCtrlConf
        if m['like'] not in conf:
            raise ValueError('act %s: like layer %r does not exist (layers %r)' % (d['sid'], m['like'], sorted(conf)))
        if m['after'] not in ('end', 0) and m['after'] not in conf:
            raise ValueError('act %s: after layer %r does not exist (layers %r)' % (d['sid'], m['after'], sorted(conf)))
    from . import _level
    _level.install_insert_hooks()        # 读档时把存档里的原版层号 / 关序换成这一局的
    _hooks.wrap('cl_warmgr.mobject', 'CWarManager.GetBaseLayer')(_w_base_layer)
    _hooks.wrap('cl_warmgr.mobject', 'CWarManager.GetMaxLayer')(_w_max_layer)
    _hooks.wrap('cl_warmgr.levelctrl', 'CLevelCtrlElement.GetTransferInfo')(_w_transfer)
    _hooks.wrap('cl_warmgr.levelctrl', 'CLayerRandomChoose.OnLayerStart')(_w_layer_start)


def _w_base_layer(orig, self, iLayerNum, *a, **k):
    return to_orig_layer(orig(self, iLayerNum, *a, **k))


def _w_layer_start(orig, self, *a, **k):
    # 一幕里没有任何关序能出某类附加内容（挑战 / 隐藏关 / 卷轴）时，游戏不建那一类的抽取器，抽取结果是 None，
    # 之后按关序查数量的地方（GetMainLevelChallengeCnt 等）会因 "in None" 抛错、进不了下一关。
    # 原版各幕总有可选的关序，遇不到；mod 幕的关可能都不支持。空结果统一成"各关序都是 0"。
    res = orig(self, *a, **k)
    d = getattr(self, 'm_LayerComonChoose', None)
    if isinstance(d, dict):
        for sFlag in list(d):
            if d[sFlag] is None:
                d[sFlag] = {}
    return res


def _w_max_layer(orig, self, *a, **k):
    # 最大层数（原版编号）-> 这一局路线的最后一层（实际层号）。CLevelCtrlElement.GetMaxLayer = min(它, 层数)（levelctrl.py:776-783），
    # 通关判定 CheckFinishWar（:739-748）= 到了这一层的 Boss 关。只把落在这名玩家可玩范围里的 mod 幕算进来，锁着的原版层不会因为 mod 幕而解锁。
    iMax = orig(self, *a, **k)
    lRoute = _route_of(self, iMax)
    return lRoute[-1] if lRoute else iMax


def _w_transfer(orig, self, *a, **k):
    # Boss 关之后去下一层的准备关：游戏取"层号 + 1"（levelctrl.py:444-453）。下一层不在这一局的路线上（锁着的原版层）时改去路线上的下一层；
    # 已经是路线的最后一层就照原样（之后由 CheckFinishWar 结束，与原版在最后一层时一样）。
    dTransfers = orig(self, *a, **k)
    if not g_Layout or not isinstance(dTransfers, dict) or not dTransfers:
        return dTransfers
    try:
        oWarMgr = self.m_Game.m_WarMgr
        iLayer = self.m_LayerNum
        lRoute = _route_of(oWarMgr, getattr(oWarMgr, 'm_MaxLayer', None))      # 原版编号的最大层数（mobject.py:854-855 GetMaxLayer 就是它）
        if not lRoute or not all(isinstance(v, dict) and v.get('LayerNum') == iLayer + 1 and v.get('LevelNum') == 0 for v in dTransfers.values()):
            return dTransfers
        lNext = [n for n in lRoute if n > iLayer]
        if not lNext or lNext[0] == iLayer + 1:
            return dTransfers
        iNext = lNext[0]
        iHall = self.m_LevelCtrlConf[iNext]['HallInfo']
        _log.write('GFDIAG act skip from=%d to=%d skipped=%s (locked original layers %s, max layer %s)'
                   % (iLayer, iNext, list(range(iLayer + 1, iNext)), [to_orig_layer(n) for n in range(iLayer + 1, iNext)], oWarMgr.m_MaxLayer))
        return {iHall: {'LevelID': iHall, 'LayerNum': iNext, 'LevelNum': 0}}
    except Exception as e:
        _log.write('GFDIAG act skip-error %s' % e)
        return dTransfers


def apply_act(decl):
    g_Acts.append(decl)
    _registry.add_finalizer('act.build', finalize_acts)


def _retarget(d, iSize, likeSize):
    # {关序: 值}：新幕第 j 个关序取 like 幕第 min(j, likeSize) 个关序的值
    return {j: copy.deepcopy(d[min(j, likeSize)]) for j in range(1, iSize + 1) if min(j, likeSize) in d}


def _grade_shift(v, iOffset):
    if iOffset and isinstance(v, tuple) and v and isinstance(v[0], (int, float)):
        return (v[0] + iOffset,) + v[1:]
    return v


def _pool_for(oTemplate, lIds, dWeights, oLoad):
    oPool = dict(oTemplate)
    oPool['NormalStore'] = tuple(lIds)
    oPool['MediumStore'] = ()
    oPool['HardStore'] = ()
    oPool['NormalFilter'] = {i: {'PlayerCnt': 0, 'RoundInfo': {}, 'UnSpawnRuleInfo': [], 'ChooseAction': None} for i in lIds}
    oPool['LevelChooseWeight'] = dict(dWeights)
    return oPool


def _norm_slot(entry):
    # 关序：[id, ...] 或 [(id, 权重), ...] 或 {id: 权重}
    if isinstance(entry, dict):
        return list(entry.items())
    return [(e, 10) if isinstance(e, int) else tuple(e) for e in entry]


def build_layer(d, dLike, oLoad):
    m = d['meta']
    lSlots = [_norm_slot(s) for s in m['slots']]
    iSize = len(lSlots)
    iLikeSize = dLike['CtrlSize']
    dLayer = dict(dLike)
    dLayer['CtrlSize'] = iSize
    for sId in [m['hall'], m['boss']] + [i for s in lSlots for i, _ in s]:
        if sId not in oLoad.g_LevelConfig:
            raise ValueError('act %s: level %r is neither a game level nor declared by a mod' % (d['sid'], sId))
    dLayer['HallInfo'] = m['hall']
    dCtrl = {}
    for j, lEntry in enumerate(lSlots, 1):
        oT = dLike['CtrlInfo'][min(j, iLikeSize)]
        for sId, _ in lEntry:
            iType = sId // 100 % 10
            if iType not in oT.get('NormalWeight', {}):
                raise ValueError('act %s slot %d: level %d has game type %d, not in the slot pool NormalWeight %r'
                                 % (d['sid'], j, sId, iType, sorted(oT.get('NormalWeight', {}))))
        dCtrl[j] = _pool_for(oT, [i for i, _ in lEntry], dict(lEntry), oLoad)
    dLayer['CtrlInfo'] = dCtrl
    dBoss = dict(dLike['BossInfo'])
    dBoss['BossStore'] = {m['boss']: 10}
    dBoss['BossExtra'] = {m['boss']: (None, None)}
    dBoss['UnSpawnRuleInfo'] = {m['boss']: []}
    dEnh = dLike['BossInfo'].get('AIBosslevelEnhance', {})
    dBoss['AIBosslevelEnhance'] = {m['boss']: (list(dEnh.values()) or [0])[0]}
    dLayer['BossInfo'] = dBoss
    iOff = m.get('grade_offset', 0)
    for sKey in _insert.SLOT_NESTED:
        dTable = dLike.get(sKey)
        if not isinstance(dTable, dict):
            continue
        dOut = {}
        for iCycle, dByType in dTable.items():
            dOut[iCycle] = {}
            for t, v in dByType.items():
                if _insert._int_keys(v):
                    v = _retarget(v, iSize, iLikeSize)
                    if sKey == 'BaseGrade':
                        v = {j: _grade_shift(g, iOff) for j, g in v.items()}
                elif sKey == 'BaseGrade':
                    v = _grade_shift(v, iOff)
                dOut[iCycle][t] = v
        dLayer[sKey] = dOut
    dChoose = dLike.get('LayerChoose')
    if isinstance(dChoose, dict):
        dLayer['LayerChoose'] = {r: {t: tuple(_retarget(x, iSize, iLikeSize) if i in (4, 5) and _insert._int_keys(x) else x
                                              for i, x in enumerate(tup)) for t, tup in bt.items()} for r, bt in dChoose.items()}
    return dLayer


def _bind_attr(oCls, sAttr, oNew):
    tKey = (oCls.__name__, sAttr)
    if tKey in g_Saved:
        g_Saved[tKey][3] = oNew
    else:
        g_Saved[tKey] = [oCls, sAttr, getattr(oCls, sAttr), oNew]
    _tables._bind(oCls, sAttr, oNew)


def _remap_layer_keys(d, lmap):
    # 键是 (…, 层, 关序) 的 dict、或键是层号的 dict
    out = {}
    for k, v in d.items():
        if isinstance(k, tuple) and len(k) >= 2 and isinstance(k[-2], int) and k[-2] in lmap:
            out[k[:-2] + (lmap[k[-2]], k[-1])] = v
        elif isinstance(k, int) and k in lmap:
            out[lmap[k]] = v
        else:
            out[k] = v
    return out


def finalize_acts():
    A = _a()
    oLoad = A._game('cl_wardata.levelconf.load')
    oCtrl = _ctrl_class()
    dConf = oCtrl.m_LevelCtrlConf
    lOrig = sorted(dConf)
    dAfter = {}
    for d in g_Acts:
        dAfter.setdefault(d['meta']['after'], []).append(d)
    lSeq = []
    for d in dAfter.get(0, []):          # after=0：排在原版第 1 幕之前，开局的准备关就是它的 hall
        lSeq.append(('act', d))
    for iL in lOrig:
        lSeq.append(('orig', iL))
        for d in dAfter.get(iL, []):
            lSeq.append(('act', d))
    for d in dAfter.get('end', []):     # 层号表里排在原版全部层（含第 5 层）之后；每局的路线跳过锁着的原版层，所以玩起来是"玩家可达的最后一幕之后"
        lSeq.append(('act', d))
    dNewConf, dO2N, dActs = {}, {}, {}
    for n, (kind, v) in enumerate(lSeq, 1):
        if kind == 'orig':
            dO2N[v] = n
            dNewConf[n] = dConf[v]
        else:
            dNewConf[n] = build_layer(v, dConf[v['meta']['like']], oLoad)
            dActs[n] = {'id': v['sid'], 'like': v['meta']['like'], 'after': v['meta']['after'],
                        'require_unlocked': v['meta'].get('require_unlocked', True)}
    g_Layout.update({'orig_to_new': dO2N, 'new_to_orig': {n: o for o, n in dO2N.items()}, 'acts': dActs,
                     'orig_sizes': {l: dConf[l]['CtrlSize'] for l in lOrig}})
    g_Saved['conf'] = (dNewConf, dConf)
    _tables._bind(oCtrl, 'm_LevelCtrlConf', dNewConf)
    if dO2N == {l: l for l in lOrig}:
        return
    lmap = dO2N
    oW = A._game(WAR_CTRL)
    for sCls, sAttr, fn in _layer_extras(lmap):
        oCls = getattr(oW, sCls, None)
        if oCls is not None and hasattr(oCls, sAttr):
            oOld = getattr(oCls, sAttr)
            oNew = fn(oOld)
            if oNew is not oOld:
                _bind_attr(oCls, sAttr, oNew)


def _layer_extras(lmap):
    def pairs(sKey):
        def fn(d):
            if not isinstance(d, dict) or not isinstance(d.get(sKey), dict):
                return d
            dNew = dict(d)
            dNew[sKey] = _remap_layer_keys(d[sKey], lmap)
            return dNew
        return fn

    def lottery(d):
        if not isinstance(d, dict) or not isinstance(d.get('ExtLotteryNpc'), (list, tuple)):
            return d
        dNew = dict(d)
        dNew['ExtLotteryNpc'] = type(d['ExtLotteryNpc'])(
            (lmap.get(k[0], k[0]), k[1]) if isinstance(k, tuple) else k for k in d['ExtLotteryNpc'])
        return dNew

    def conquer(d):
        for s in ('PlusLevel', 'EndlessLevel', 'LevelMonster'):
            d = pairs(s)(d)
        return d

    def super_cfg(d):
        def walk(x):
            return {(lmap.get(k, k) if isinstance(k, int) and isinstance(v, dict) and 'LevelConfig' in v else k):
                    (walk(v) if isinstance(v, dict) and 'LevelConfig' not in v else v) for k, v in x.items()}
        return walk(d)

    return [
        ('CLevelCtrlElement', 'm_ChooseItem', lambda d: {i: _remap_layer_keys(v, lmap) if isinstance(v, dict) else v for i, v in d.items()}),
        ('CMonsterSuperElement', 'm_SuperConfig', super_cfg),
        ('CMonsterRelicElement', 'm_Config', pairs('LevelDropLimit')),
        ('CConquerElement', 'm_Config', conquer),
        ('CRegroupRelicElement', 'm_Config', lottery),
        ('CBackpackElement', 'm_Config', pairs('ExtraS7ShopNpc')),
        ('CDiceElement', 'm_Config', pairs('ExtraDiceShop')),
    ]


def begin_round():
    for k in [k for k in g_Saved if k != 'conf']:
        oCls, sAttr, oOld, oNew = g_Saved.pop(k)
        if getattr(oCls, sAttr) is oNew:
            _tables._bind(oCls, sAttr, oOld)
    if 'conf' in g_Saved:
        dNew, dOld = g_Saved.pop('conf')
        oCtrl = _ctrl_class()
        if oCtrl.m_LevelCtrlConf is dNew:
            _tables._bind(oCtrl, 'm_LevelCtrlConf', dOld)
    g_Acts[:] = []
    g_Layout.clear()


def rollback_round():
    g_Saved.clear()
    g_Acts[:] = []
    g_Layout.clear()


def inspect_act(sId):
    for n, a in sorted(g_Layout.get('acts', {}).items()):
        if a['id'] == sId:
            c = _ctrl_class().m_LevelCtrlConf[n]
            return {'found': True, 'layer': n, 'like': a['like'], 'after': a['after'], 'require_unlocked': a['require_unlocked'],
                    'ctrl_size': c['CtrlSize'], 'hall': c['HallInfo'], 'boss': sorted(c['BossInfo']['BossStore']),
                    'layers': sorted(_ctrl_class().m_LevelCtrlConf), 'routes': {str(m): route(m) for m in (3, 4)}}
    return {'found': False}


def report():
    """给客户端加载器的回报：实际层号 -> {是否 mod 幕、幕标识、名字、像哪个原版层 / 对应的原版层}，以及总层数。没有幕声明时是空字典。
    orig：显示用的原版层——mod 幕取 like，被顺延的原版幕取它原来的层号（客户端按层号取资源 / 表时把实际层号换成它）。"""
    dActs = g_Layout.get('acts') if g_Layout else None
    if not dActs:
        return {}
    dNames = {d['sid']: d['meta'].get('name') for d in g_Acts}
    iCount = len(g_Layout['orig_to_new']) + len(dActs)
    dLayers = {}
    for n in range(1, iCount + 1):
        if n in dActs:
            a = dActs[n]
            dLayers[str(n)] = {'mod': True, 'id': a['id'], 'name': dNames.get(a['id']), 'like': a['like'], 'orig': a['like'], 'after': a['after']}
        else:
            dLayers[str(n)] = {'mod': False, 'orig': to_orig_layer(n)}
    return {'layer_count': iCount, 'layers': dLayers}
