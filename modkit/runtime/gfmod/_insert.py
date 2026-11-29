# 在一幕的指定位置插入关序：把 m_LevelCtrlConf[层] 以及所有"以关序为键"的配置表整体平移。
# 依据与逐项处理见 modkit/docs/level_insert.md。纯函数 + 一点状态（供存档换算用），游戏模块都在函数里按需导入。
import copy

WAR_CTRL = 'cl_wardata.wm3001'
# 层配置里以"关序"为键、需要按关序平移的整张表（{周目: {关类型: 值}}，值是 dict 且键全是整数时才是"按关序"的）
SLOT_NESTED = ('BaseGrade', 'MonsterAttAdjust', 'EliteAttAdjust')
# CLayerRandomChoose 的"每个关序抽多少个"配置里，随机类型 -> (期望, 方差, 最小, 最大, {关序: 权重}, {关序: 上限})
LAYER_CHOOSE_NEW_VALUE = 0         # 插入的关序：权重与上限都是 0，即不额外出现隐藏关 / 挑战 / NPC

g_Shift = {}        # 层 -> {'to_new': {原关序: 新关序}, 'to_orig': {新关序: 原关序}, 'inserted': {新关序: 沿用的原关序}, 'orig_size': int}


def _a():
    from . import _apply
    return _apply


def plan(inserts, ctrl_size):
    """inserts: [(k, 声明顺序)]，k 是"插在原第 k 关之前"。返回 (原关序 -> 新关序（含 0 与 Boss 位）, [(新关序, k)] 按新关序升序)。"""
    lOrder = sorted(inserts)
    dMap = {0: 0}
    for iSlot in range(1, ctrl_size + 2):          # ctrl_size + 1 是 Boss
        dMap[iSlot] = iSlot + sum(1 for k, _ in lOrder if k <= iSlot)
    lInserted = [(k + j, k) for j, (k, _) in enumerate(lOrder)]
    return dMap, lInserted


def _int_keys(d):
    return isinstance(d, dict) and d and all(isinstance(k, int) and not isinstance(k, bool) for k in d)


def remap_slots(d, dMap, lInserted, fill=None):
    """{关序: 值} -> 新的 {关序: 值}。插入的关序取沿用的原关序的值（深拷贝）；fill 不是 None 时取 fill。"""
    dNew = {}
    for k, v in d.items():
        dNew[dMap.get(k, k)] = v
    for iNew, iSrc in lInserted:
        if fill is not None:
            dNew[iNew] = fill
        elif iSrc in d:
            dNew[iNew] = copy.deepcopy(d[iSrc])
    return dict(sorted(dNew.items()))


def remap_pairs(d, iLayer, dMap, lInserted, copy_inserted=True, key_len=2):
    """键是 (…, 层, 关序) 的 dict：本层的键平移；插入的关序沿用 src 的值（copy_inserted 为真时）。"""
    dNew = {}
    for k, v in d.items():
        if isinstance(k, tuple) and len(k) == key_len and k[-2] == iLayer:
            dNew[k[:-1] + (dMap.get(k[-1], k[-1]),)] = v
        else:
            dNew[k] = v
    if copy_inserted:
        for k, v in d.items():
            if isinstance(k, tuple) and len(k) == key_len and k[-2] == iLayer:
                for iNew, iSrc in lInserted:
                    if k[-1] == iSrc:
                        dNew[k[:-1] + (iNew,)] = copy.deepcopy(v)
    return dNew


def shift_layer(dLayer, dMap, lInserted, dPools):
    """返回平移后的层配置（新对象，不改原来的）。dPools: {新关序: 插入关序的池}。"""
    dNew = dict(dLayer)
    dNew['CtrlSize'] = dLayer['CtrlSize'] + len(lInserted)
    dCtrl = {dMap.get(k, k): p for k, p in dLayer['CtrlInfo'].items()}
    dCtrl.update(dPools)
    dNew['CtrlInfo'] = dict(sorted(dCtrl.items()))
    for sKey in SLOT_NESTED:
        dTable = dLayer.get(sKey)
        if not isinstance(dTable, dict):
            continue
        dOut = {}
        for iCycle, dByType in dTable.items():
            if not isinstance(dByType, dict):
                dOut[iCycle] = dByType
                continue
            dOut[iCycle] = {t: (remap_slots(v, dMap, lInserted) if _int_keys(v) else v) for t, v in dByType.items()}
        dNew[sKey] = dOut
    dChoose = dLayer.get('LayerChoose')
    if isinstance(dChoose, dict):
        dOut = {}
        for iRound, dByType in dChoose.items():
            dOut[iRound] = {}
            for t, tup in dByType.items():
                lst = list(tup)
                for i in (4, 5):
                    if i < len(lst) and _int_keys(lst[i]):
                        lst[i] = remap_slots(lst[i], dMap, lInserted, fill=LAYER_CHOOSE_NEW_VALUE)
                dOut[iRound][t] = tuple(lst)
        dNew['LayerChoose'] = dOut
    return dNew


# ---- 层配置之外、按关序（或 (层, 关序)）为键的其它表 ----

def _super_config(d, iLayer, dMap, lInserted):
    dOut = {}
    for k, v in d.items():
        if isinstance(v, dict) and k == iLayer and isinstance(v.get('LevelConfig'), dict):
            v = dict(v)
            v['LevelConfig'] = remap_slots(v['LevelConfig'], dMap, lInserted)
        elif isinstance(v, dict):
            v = _super_config(v, iLayer, dMap, lInserted)
        dOut[k] = v
    return dOut


def extras(iLayer, dMap, lInserted):
    """[(类名, 属性名, 平移函数)]：平移函数接收旧值，返回新值（新对象）。"""
    def choose_item(d):
        return {item: remap_pairs(v, iLayer, dMap, lInserted) if isinstance(v, dict) else v for item, v in d.items()}

    def cfg_pairs(sKey, bCopy, iKeyLen=2):
        def fn(d):
            if not isinstance(d, dict) or not isinstance(d.get(sKey), dict):
                return d
            dNew = dict(d)
            dNew[sKey] = remap_pairs(d[sKey], iLayer, dMap, lInserted, bCopy, iKeyLen)
            return dNew
        return fn

    def cfg_layer_slots(sKey):
        def fn(d):
            if not isinstance(d, dict) or not isinstance(d.get(sKey), dict) or not isinstance(d[sKey].get(iLayer), dict):
                return d
            dNew = dict(d)
            dNew[sKey] = dict(d[sKey])
            dNew[sKey][iLayer] = {dMap.get(k, k): v for k, v in d[sKey][iLayer].items()}
            return dNew
        return fn

    def lottery(d):
        if not isinstance(d, dict) or not isinstance(d.get('ExtLotteryNpc'), (list, tuple)):
            return d
        dNew = dict(d)
        dNew['ExtLotteryNpc'] = type(d['ExtLotteryNpc'])(
            (k[0], dMap.get(k[1], k[1])) if isinstance(k, tuple) and k[0] == iLayer else k for k in d['ExtLotteryNpc'])
        return dNew

    def level_monster(d):
        return cfg_pairs('LevelMonster', True, 3)(d)

    def conquer(d):
        d = cfg_pairs('PlusLevel', False)(d)
        d = cfg_pairs('EndlessLevel', False)(d)
        return level_monster(d)

    return [
        ('CLevelCtrlElement', 'm_ChooseItem', choose_item),
        ('CMonsterSuperElement', 'm_SuperConfig', lambda d: _super_config(d, iLayer, dMap, lInserted)),
        ('CMonsterRelicElement', 'm_Config', cfg_pairs('LevelDropLimit', True)),
        ('CConquerElement', 'm_Config', conquer),
        ('CRegroupRelicElement', 'm_Config', lottery),
        ('CBackpackElement', 'm_Config', cfg_layer_slots('ExtraS7ShopNpc')),
        ('CDiceElement', 'm_Config', cfg_layer_slots('ExtraDiceShop')),
    ]


def layer_and_level_map(iLayer, dMap, lInserted, dOld):
    """配置位置映射：游戏里读配置的公式 / 武器等级等通过它把"实际的 (层, 关序)"换成配置里的位置（levelctrl.py:892）。"""
    dNew = dict(dOld)
    for iOrig, iNew in dMap.items():
        if iOrig and iNew != iOrig:
            dNew[(iLayer, iNew)] = (iLayer, iOrig)
    for iNew, iSrc in lInserted:
        dNew[(iLayer, iNew)] = (iLayer, iSrc)
    return dNew


# ---- 存档：存档里永远写原版的关序；插入的关序在原版里没有位置，存档点落在它上面就不写 ----

SAVE_COUNT_KEYS = ('layerhide', 'layerele', 'layerchallenge', 'layereventnpc', 'layershop', 'layercraftman', 'layergscashshop',
                   'layertask', 'petshop', 'regrouprelic', 'reliclottery', 'wandshop', 'diceshop', 's7shop', 's8shop', 's8task',
                   's9shop')


def set_state(iLayer, dMap, lInserted, iOrigSize):
    g_Shift[iLayer] = {'to_new': dict(dMap), 'to_orig': {v: k for k, v in dMap.items()},
                       'inserted': dict(lInserted), 'orig_size': iOrigSize}


def clear_state():
    g_Shift.clear()


def report():
    """给客户端加载器的回报：每个插过关序的幕的关数与"新关序 -> 原关序"（键与值都是整数转成的字符串，JSON 里键只能是字符串）。
    客户端的关卡进度界面按它把节点补到实际关数；没有插入时是空字典。"""
    dOut = {}
    for iLayer, t in sorted(g_Shift.items()):
        iSize = t['orig_size'] + len(t['inserted'])
        dOut[str(iLayer)] = {'orig_size': t['orig_size'], 'size': iSize, 'inserted': sorted(t['inserted']),
                             'to_orig': {str(n): slot_template(iLayer, n) for n in range(0, iSize + 2)}}
    return dOut


def slot_template(iLayer, iSlot):
    """这一局的关序取配置 / 显示时照抄的原关序：插入的关序照抄它沿用的原第 k 关（只用于表与显示，不写进存档）。"""
    t = g_Shift.get(iLayer)
    if t is not None and iSlot in t['inserted']:
        return t['inserted'][iSlot]
    return level_to_orig(iLayer, iSlot)


def level_to_orig(iLayer, iSlot):
    """这一局的关序 -> 原版里的同一个位置。插入的关序在原版里没有位置：返回 None（存档里不写它）。"""
    t = g_Shift.get(iLayer)
    if t is None:
        return iSlot
    if iSlot in t['inserted']:
        return None
    return t['to_orig'].get(iSlot, iSlot)


def level_to_new(iLayer, iSlot):
    t = g_Shift.get(iLayer)
    return iSlot if t is None else t['to_new'].get(iSlot, iSlot)


def _map_counts(dCounts, fn, iLayer):
    t = g_Shift.get(iLayer)
    if not isinstance(dCounts, dict) or t is None:
        return dCounts
    dOut = {}
    for k, v in dCounts.items():
        iNew = fn(iLayer, k)
        if iNew is None:
            continue                      # 插入的关序没有原版位置：不写进存档
        dOut[iNew] = v
    return dOut


def convert_level_dict(dLevel, fn):
    """存档点里的 Level 字典（LayerNum / LevelNum / 各类每关序数量）整体换算；返回新字典（没有要换的就是原对象）。
    存档点本身落在插入的关序上（换成原版时没有对应位置）返回 None：调用方不写这个存档点。"""
    if not isinstance(dLevel, dict) or dLevel.get('LayerNum') not in g_Shift:
        return dLevel
    iLayer = dLevel['LayerNum']
    dNew = dict(dLevel)
    if isinstance(dLevel.get('LevelNum'), int):
        dNew['LevelNum'] = fn(iLayer, dLevel['LevelNum'])
        if dNew['LevelNum'] is None:
            return None
    for sKey in SAVE_COUNT_KEYS:
        if sKey in dNew:
            dNew[sKey] = _map_counts(dNew[sKey], fn, iLayer)
    return dNew
