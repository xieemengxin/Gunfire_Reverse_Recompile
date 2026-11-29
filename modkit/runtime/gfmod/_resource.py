# @resource：英雄的资源条（怒气之类）。逻辑层权威：
#   * 数值记在英雄对象上（_gfmod_res = {id: float}）；造成伤害 / 击杀时按 gain 增长（cl_warrior 发出的 MSG_WAR_DEALTOTALDAM / MSG_WAR_KILL，
#     发送方是攻击者，伤害量 = cl_formula.CalDealTotalDam(消息) / 100，即飘字的数）；only_in_mode 时只在该形态内增长。
#   * decay：最后一次增长 decay_delay 秒后，每秒减少 decay；reset_on_death：死亡清零。
#   * 技能声明 cost={"rage": "full" | 数量}：CanUse 时不够就失败，Action 开头扣除（full = 扣到 0，要求满）。
#   * 数值（取整）变化时广播 GS2CMonsterActionSM(英雄, 1, "gfmod:res:<id>:<值>:<上限>", 0)，客户端技能栏画资源条（与形态、击飞同一条通道）。
#   * 哪些英雄有这个资源：英雄的形态里有 only_in_mode，或英雄的技能（额外技能 / 形态按键 / 按键覆盖）里有花费它的。
import re

from . import _log
from . import _registry

ATTR = '_gfmod_res'
MESSAGE = 'gfmod:res:%s:%d:%d'
ID_RE = r'^[a-z][a-z0-9_]{0,23}$'
GAIN_KEYS = ('damage', 'kill')
TICK = 0.5                 # 衰减的步长（秒）
FULL = 'full'

g_Specs = {}               # 资源 id -> spec（本轮）
g_Hero = {}                # mod 英雄 SID -> [资源 id]
g_Msg = {}                 # 'damage' / 'kill' -> 消息号（install 时从 cl_msgcenter 取）


def _game(name):
    import importlib
    return importlib.import_module(name)


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def collect(decl):
    if 'spec' in decl:
        return decl['spec']
    sId = decl['sid']
    dMeta = decl['meta']
    if not isinstance(sId, str) or not re.match(ID_RE, sId):
        raise ValueError('resource %r: id must be lower-case letters / digits / _ (1-24 chars, starting with a letter)' % (sId,))
    sWhere = 'resource %s' % sId
    iMax = dMeta.get('max')
    if isinstance(iMax, bool) or not isinstance(iMax, int) or not 1 <= iMax <= 100000:
        raise ValueError('%s: max must be an integer in [1, 100000]' % sWhere)
    dGain = dMeta.get('gain') or {}
    if not isinstance(dGain, dict) or any(k not in GAIN_KEYS for k in dGain) or any(not _num(v) or v < 0 for v in dGain.values()):
        raise ValueError('%s: gain must be {"damage": per damage point, "kill": per kill} with non-negative numbers' % sWhere)
    fDecay = dMeta.get('decay', 0.0)
    fDelay = dMeta.get('decay_delay', 3.0)
    if not _num(fDecay) or fDecay < 0 or not _num(fDelay) or fDelay < 0:
        raise ValueError('%s: decay / decay_delay must be non-negative numbers' % sWhere)
    sMode = dMeta.get('only_in_mode')
    if sMode is not None and not isinstance(sMode, str):
        raise ValueError('%s: only_in_mode must be a @mode id' % sWhere)
    bReset = dMeta.get('reset_on_death', True)
    if not isinstance(bReset, bool):
        raise ValueError('%s: reset_on_death must be True / False' % sWhere)
    decl['spec'] = {'max': iMax, 'gain': dict((k, float(v)) for k, v in dGain.items()), 'decay': float(fDecay), 'decay_delay': float(fDelay),
                    'only_in_mode': sMode, 'reset_on_death': bReset}
    return decl['spec']


def check_cost(where, oCost):
    """技能的 cost：{资源 id: "full" | 正数}；返回规范化的 {id: "full" | float}。资源是否存在在 prepare 里查。"""
    if oCost is None:
        return {}
    if not isinstance(oCost, dict) or not oCost:
        raise ValueError('%s: cost must be {resource id: "full" or a positive number}' % where)
    dOut = {}
    for sId, v in sorted(oCost.items()):
        if v == FULL:
            dOut[sId] = FULL
        elif _num(v) and v > 0:
            dOut[sId] = float(v)
        else:
            raise ValueError('%s: cost of %r must be "full" or a positive number, got %r' % (where, sId, v))
    return dOut


def prepare(decls):
    g_Specs.clear()
    g_Hero.clear()
    lModes = set(d['sid'] for d in decls if d['kind'] == 'mode')
    for dDecl in sorted((d for d in decls if d['kind'] == 'resource'), key=lambda d: d['sid']):
        dSpec = collect(dDecl)
        if dSpec['only_in_mode'] is not None and dSpec['only_in_mode'] not in lModes:
            raise ValueError('resource %s: only_in_mode %r is not declared with @mode' % (dDecl['sid'], dSpec['only_in_mode']))
        g_Specs[dDecl['sid']] = dSpec
    for dDecl in decls:
        if dDecl['kind'] != 'skill':
            continue
        for sId in check_cost('skill %s' % dDecl['sid'], dDecl['meta'].get('cost')):
            if sId not in g_Specs:
                raise ValueError('skill %s: cost uses resource %r, which is not declared with @resource' % (dDecl['sid'], sId))


def _hero_skills(dHero):
    from . import _mode
    dMeta = dHero['meta']
    lSkills = []
    for oExtra in dMeta.get('extra_skills') or []:
        lSkills.append(oExtra.get('skill') if isinstance(oExtra, dict) else oExtra)
    for oBind in (dMeta.get('keys') or {}).values():
        lSkills.append(oBind.get('skill') if isinstance(oBind, dict) else oBind)
    for sMode in dMeta.get('modes') or []:
        for dDecl in _registry.declarations('mode'):
            if dDecl['sid'] == sMode:
                dSpec = _mode.collect(dDecl)
                lSkills.append(dSpec['enter'])
                lSkills.extend(b['skill'] for b in dSpec['keys'].values())
    return [s for s in lSkills if s is not None]


def apply_resource(decl):
    sId = decl['sid']
    dSpec = collect(decl)
    g_Specs[sId] = dSpec
    dCostOf = {}
    for dSkill in _registry.declarations('skill'):
        if sId in check_cost('skill %s' % dSkill['sid'], dSkill['meta'].get('cost')):
            dCostOf[dSkill['sid']] = True
    lHeroes = []
    for dHero in _registry.declarations('hero'):
        bHas = dSpec['only_in_mode'] is not None and dSpec['only_in_mode'] in (dHero['meta'].get('modes') or [])
        bHas = bHas or any(s in dCostOf for s in _hero_skills(dHero))
        if bHas:
            g_Hero.setdefault(dHero['sid'], [])
            if sId not in g_Hero[dHero['sid']]:
                g_Hero[dHero['sid']].append(sId)
            lHeroes.append(dHero['sid'])
    _log.write('GFDIAG res register id=%s max=%d gain=%s only_in_mode=%s decay=%s heroes=%s'
               % (sId, dSpec['max'], dSpec['gain'], dSpec['only_in_mode'], dSpec['decay'], lHeroes))


# ---- 局内 ----
def resources_of(oHero):
    return g_Hero.get(getattr(oHero, 'm_ModHero', 0), [])


def _store(oHero):
    dRes = getattr(oHero, ATTR, None)
    if not isinstance(dRes, dict):
        dRes = {}
        setattr(oHero, ATTR, dRes)
    return dRes


def value(oHero, sId):
    return _store(oHero).get(sId, {}).get('v', 0.0)


def _broadcast(oHero, sId, iValue, iMax):
    try:
        _game('cl_snetwar').GS2CMonsterActionSM(oHero, 1, MESSAGE % (sId, iValue, iMax), 0.0)
    except Exception as e:
        _log.write('GFDIAG res broadcast-error hero=%s: %s' % (getattr(oHero, 'm_ID', '?'), e))


def set_value(oHero, sId, fValue, sWhy):
    dSpec = g_Specs.get(sId)
    if dSpec is None:
        return None
    dState = _store(oHero).setdefault(sId, {'v': 0.0, 'idle': 0.0})
    fOld = dState['v']
    fNew = max(0.0, min(float(dSpec['max']), float(fValue)))
    dState['v'] = fNew
    if int(fNew) != int(fOld) or (fNew == 0) != (fOld == 0):
        _broadcast(oHero, sId, int(fNew), dSpec['max'])
    if fNew >= dSpec['max'] > fOld or (fNew == 0 and fOld > 0) or sWhy not in ('damage', 'kill', 'decay'):
        _log.write('GFDIAG res change hero=%s id=%s %.1f -> %.1f / %d why=%s' % (getattr(oHero, 'm_ID', '?'), sId, fOld, fNew, dSpec['max'], sWhy))
    return fNew


def add(oHero, sId, fAmount, sWhy='add'):
    fNew = set_value(oHero, sId, value(oHero, sId) + fAmount, sWhy)
    if fNew is not None and fAmount > 0:
        _store(oHero)[sId]['idle'] = 0.0
        _schedule_decay(oHero, sId)
    return fNew


def _decay_key(sId):
    return 'gfmod_res_decay_' + sId


def _schedule_decay(oHero, sId):
    dSpec = g_Specs.get(sId)
    if not dSpec or dSpec['decay'] <= 0 or value(oHero, sId) <= 0:
        return
    if not hasattr(oHero, 'Call_Out'):
        return
    from . import _fx

    def Tick():
        dState = _store(oHero).get(sId)
        if dState is None or dState['v'] <= 0:
            return
        dState['idle'] += TICK
        if dState['idle'] >= dSpec['decay_delay']:
            set_value(oHero, sId, dState['v'] - dSpec['decay'] * TICK, 'decay')
        if _store(oHero)[sId]['v'] > 0:
            oHero.Call_Out(Tick, _fx._frames(TICK), _decay_key(sId))

    try:
        oHero.Remove_Call_Out(_decay_key(sId))
        oHero.Call_Out(Tick, _fx._frames(TICK), _decay_key(sId))
    except Exception as e:
        _log.write('GFDIAG res decay-error id=%s: %s' % (sId, e))


def _need(sId, oCost):
    dSpec = g_Specs[sId]
    return float(dSpec['max']) if oCost == FULL else float(oCost)


def can_pay(oHero, dCost):
    """不够时返回原因，够了返回 None。"""
    for sId, oCost in sorted(dCost.items()):
        if sId not in g_Specs:
            return 'resource %s unknown' % sId
        fHave = value(oHero, sId)
        if fHave + 1e-6 < _need(sId, oCost):
            return 'resource %s %.1f < %.1f' % (sId, fHave, _need(sId, oCost))
    return None


def pay(oHero, dCost):
    for sId, oCost in sorted(dCost.items()):
        if sId in g_Specs:
            set_value(oHero, sId, 0.0 if oCost == FULL else value(oHero, sId) - _need(sId, oCost), 'cost')


def _gain(sKind, oOwner, dInfo):
    lRes = resources_of(oOwner)
    if not lRes:
        return
    from . import _mode
    for sId in lRes:
        dSpec = g_Specs.get(sId)
        fRate = dSpec['gain'].get(sKind, 0.0) if dSpec else 0.0
        if fRate <= 0:
            continue
        if dSpec['only_in_mode'] is not None and _mode.mode_of(oOwner) != dSpec['only_in_mode']:
            continue
        if sKind == 'damage':
            fAmount = _game('cl_formula').CalDealTotalDam(dInfo) / 100.0 * fRate
        else:
            fAmount = fRate
        from . import _awaken
        fAmount *= _awaken.resource_gain_mul(oOwner, sId)      # 觉醒对资源获取的修正（mods 的 {"resource": id, "param": "gain"}）
        if fAmount > 0:
            add(oOwner, sId, fAmount, sKind)


def _on_msg(orig, iMsg, oOwner, dInfo, *args, **kwargs):
    oRet = orig(iMsg, oOwner, dInfo, *args, **kwargs)
    if g_Hero:
        for sKind, iId in g_Msg.items():
            if iMsg == iId:
                try:
                    _gain(sKind, oOwner, dInfo)
                except Exception as e:
                    _log.write('GFDIAG res gain-error kind=%s: %s' % (sKind, e))
                break
    return oRet


def _on_die(orig, self, *args, **kwargs):
    oRet = orig(self, *args, **kwargs)
    for sId in resources_of(self):
        dSpec = g_Specs.get(sId)
        if dSpec and dSpec['reset_on_death'] and value(self, sId) > 0:
            set_value(self, sId, 0.0, 'die')
    return oRet


def install():
    from . import _hooks
    oCenter = _game('cl_msgcenter')
    g_Msg.clear()
    for sKind, sName in (('damage', 'MSG_WAR_DEALTOTALDAM'), ('kill', 'MSG_WAR_KILL')):
        if hasattr(oCenter, sName):
            g_Msg[sKind] = getattr(oCenter, sName)
    _hooks.wrap('cl_msgcenter', 'SendMsg')(_on_msg)
    _hooks.wrap('cl_warrior', 'CWarrior.Die')(_on_die)


def begin_round():
    g_Specs.clear()
    g_Hero.clear()


def inspect_resource(sId):
    dSpec = g_Specs.get(sId)
    if dSpec is None:
        return {'found': False}
    dOut = dict(dSpec)
    dOut['heroes'] = sorted(h for h, l in g_Hero.items() if sId in l)
    return dOut
