# 效果层底座：@passive / @state（以后 @inscription / @scroll / @blessing / @awaken …）共用的"类体 -> 生命周期函数"编译器。
# 类体里能写的：
#   attrs = [A.add("HPMax", 800), A.pct("MoveSpeed", 10), {"attr": "RShield", "add": [5, 10, 15]}, A.dealt(15)]   与 @awaken 的 attrs 同一种写法
#   @on("kill", when=lambda ctx: ctx.victim.is_elite, cooldown=1.0, chance=0.5)   监听游戏消息（事件词表见 _events.EVENTS）
#   def heal(cls, ctx): ...
#   @every(2.0, first=None)                                                    周期回调（秒）
#   def tick(cls, ctx): ...
#   生命周期钩子（classmethod）：被动 on_gain / on_lose(cls, hero, level)（与 @awaken 同名同签名），状态 on_enter / on_leave / on_stack(cls, ctx)。
# 落到游戏的什么上（全部是游戏自己的生命周期机制，宿主停用时游戏自己撤销）：
#   * attrs -> cl_action.CommonChangeAttr(目标, 生命周期, 属性, 万分比, 加值)（键 = 生命周期键，停用时 _ClearApply 按 m_Apply 清）；
#     damage_dealt / damage_taken -> CommonChangeBaseDamRatio / CommonChangeBaseReceiveDamageRatio（停用时 UniqueDisableFunc 清）。
#   * @on -> cl_action.CommonListenMsgCallBack(目标, 生命周期, 消息, 子消息, 组号, 0, 优先级)；同一 (消息, 子消息) 的多个 @on 合成一组
#     （游戏的事件控制器按"生命周期键"存回调，同一个生命周期对同一个消息键只能挂一个，后挂的会顶掉前面的）；组号 = m_CBFuncAction 的键。
#   * @every -> 目标.Call_Out(函数, 帧, 键) + 生命周期.AddDisableType(DISABLE_TYPE_CALL, {键})（cl_evact.EventCBTargetUsePerform 同一做法；
#     停用时游戏 Remove_Call_Out），回调里重排下一次。一个宿主可以有多个 @every（原生被动的 SetCycleTime 每个被动只有一个）。
# 作者代码的异常一律记 GFDIAG <宿主> logic-error，不抛给游戏。
import random
import traceback
import types

from . import _log

ATTR_KINDS = ('add', 'pct')
# 能改的属性：英雄身上只建了 g_HeroGradeAttr（cl_formula.py:407）与几个固定附加的（cl_warrior.py:133、cl_hero/__init__.py:212）；
# Att / AttSpeed / CrazyEff / LuckyHit 是武器的属性，英雄身上没有（AttrChange 直接下标取会 KeyError）。怪物是 g_MonsterAttr（cl_formula.py:415）。
# 生效时再按目标 HasAttr 过滤（状态可能加在英雄或怪物身上）。SDK 的 gfmod_sdk.effects 同值（测试核对）。
HERO_ATTRS = ('HPMax', 'RHP', 'ArmorMax', 'ShieldMax', 'RShield', 'ShieldRecoverTime', 'EnergyMax', 'REnergy', 'MoveSpeed', 'Toughness', 'AdsorbDis',
              'SaveTime', 'MaxDeviceEnergy', 'RDeviceEnergy', 'DebuffFactor', 'FireAbnormalFactor', 'ThunderAbnormalFactor', 'CorrisionAbnormalFactor',
              'ChargeSpeed', 'JumpHeight', 'BurstCount', 'ChargeLevelMul', 'BurstIntervalProb')
MONSTER_ATTRS = ('HPMax', 'RHP', 'ArmorMax', 'ShieldMax', 'RShield', 'ShieldRecoverTime', 'CrazyEff', 'Att', 'MoveSpeed', 'AttSpeed', 'Toughness', 'TurnSpeed',
                 'StruckIgnoreFrame', 'AccuracyProb', 'DefThump', 'ThumpFrame', 'DefKnockBack', 'KnockBackFrame', 'HardEff', 'TurnThresholdAngle',
                 'TurnInterval', 'DodgeProb', 'IntervalTime', 'EnergyMax', 'REnergy', 'SpecialMHPWeight')
DAMAGE_ATTRS = ('damage_dealt', 'damage_taken')     # 伪属性：造成 / 受到伤害的百分比（游戏的伤害系数，见 cl_formula.CalDamage）
KNOWN_ATTRS = tuple(sorted(set(HERO_ATTRS) | set(MONSTER_ATTRS) | set(DAMAGE_ATTRS)))
MAX_EVERY = 0.04                                    # 周期下限（秒）= 1 帧
DIAG_MAX = 12

g_Rng = random.Random()          # 概率判定；测试可以换种子
g_Diag = {}


def _game(name):
    import importlib
    return importlib.import_module(name)


def diag(host, key, text, limit=DIAG_MAX):
    n = g_Diag.get(key, 0)
    if n >= limit:
        return
    g_Diag[key] = n + 1
    _log.write('GFDIAG %s %s' % (host, text))


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


# ---- 作者用的标记 ----
class On(object):
    """@on(event, ...) 的结果：类体里的一个事件处理器。"""
    def __init__(self, fn, event, when, cooldown, chance, priority, msg, sub, cooldown_group=None):
        self.fn = fn
        self.cooldown_group = cooldown_group
        self.event = event
        self.when = when
        self.cooldown = cooldown
        self.chance = chance
        self.priority = priority
        self.msg = msg
        self.sub = sub


class Every(object):
    def __init__(self, fn, seconds, first):
        self.fn = fn
        self.seconds = seconds
        self.first = first


def on(event=None, when=None, cooldown=0.0, chance=1.0, priority=0, msg=None, sub=-1, cooldown_group=None):
    """事件处理器：@on("kill", when=lambda ctx: ..., cooldown=秒, chance=0..1)。不在词表里的消息用 @on(msg="MSG_WAR_XXX", sub=子消息)。
    cooldown_group：同一宿主里写了同一个组名的处理器共用一份内置冷却（如"受伤或命中时，每 4 秒最多一次"）。"""
    def deco(fn):
        return On(fn, event, when, cooldown, chance, priority, msg, sub, cooldown_group)
    return deco


def every(seconds, first=None):
    """周期回调：每 seconds 秒一次；first = 第一次的延迟（缺省 = seconds）。"""
    def deco(fn):
        return Every(fn, seconds, first)
    return deco


class _Attr(object):
    """gfmod.A：属性修正项的写法（结果就是 @awaken attrs 的字典）。"""
    @staticmethod
    def add(attr, value):
        return {'attr': attr, 'add': value}

    @staticmethod
    def pct(attr, value):
        return {'attr': attr, 'pct': value}

    @staticmethod
    def mul(attr, factor):
        if _num(factor):
            return {'attr': attr, 'pct': (factor - 1.0) * 100.0}
        return {'attr': attr, 'pct': [(f - 1.0) * 100.0 for f in factor]}

    @staticmethod
    def dealt(pct):
        return {'attr': 'damage_dealt', 'pct': pct}

    @staticmethod
    def taken(pct):
        return {'attr': 'damage_taken', 'pct': pct}


A = _Attr()


# ---- 类体的收集与校验 ----
def _func(v):
    if isinstance(v, (classmethod, staticmethod)):
        return v.__func__
    return v if isinstance(v, types.FunctionType) else None


def _series(where, name, v, n):
    if v is None:
        return [0.0] * n
    if _num(v):
        return [float(v)] * n
    if isinstance(v, (list, tuple)) and len(v) == n and all(_num(x) for x in v):
        return [float(x) for x in v]
    raise ValueError('%s: %s must be a number or %d numbers (one per level), got %r' % (where, name, n, v))


def check_attrs(where, attrs, levels):
    """attrs = [{"attr": 名, "add": 数 | [每级], "pct": 百分比 | [每级]}]；返回规范化的列表（每级的值）。属性在不在目标身上，到生效时再查（HasAttr）。"""
    if attrs is None:
        return []
    if not isinstance(attrs, (list, tuple)):
        raise ValueError('%s: attrs must be a list of A.add(...) / A.pct(...) / {"attr": name, "add": n, "pct": p}' % where)
    out = []
    for i, a in enumerate(attrs):
        w = '%s attrs[%d]' % (where, i)
        if not isinstance(a, dict) or not isinstance(a.get('attr'), str) or not a['attr'] or set(a) - set(['attr', 'add', 'pct']) or \
                ('add' not in a and 'pct' not in a):
            raise ValueError('%s: must be {"attr": attribute name, "add": n and / or "pct": p}, got %r' % (w, a))
        if a['attr'] not in KNOWN_ATTRS:
            raise ValueError('%s: unknown attribute %r (hero: %s; monster also: %s; damage: %s)' % (
                w, a['attr'], ', '.join(HERO_ATTRS), ', '.join(sorted(set(MONSTER_ATTRS) - set(HERO_ATTRS))), ', '.join(DAMAGE_ATTRS)))
        if a['attr'] in DAMAGE_ATTRS and a.get('add'):
            raise ValueError('%s: %s takes "pct" only (percent of damage)' % (w, a['attr']))
        lPct = _series(w, 'pct', a.get('pct'), levels)
        if any(p <= -100 for p in lPct):
            raise ValueError('%s: pct must be above -100' % w)
        out.append({'attr': a['attr'], 'add': _series(w, 'add', a.get('add'), levels), 'pct': lPct})
    return out


def collect_body(cls, where, levels, hooks, check_event):
    """类体 -> {'attrs', 'handlers', 'timers', 'hooks'}。hooks：这种宿主允许的生命周期钩子名；check_event(where, 处理器) -> 规范化的 (消息名, 子消息, 监听对象)。"""
    lHandlers, lTimers, dHooks = [], [], {}
    for k, v in cls.__dict__.items():
        if k.startswith('__') and k.endswith('__'):
            continue
        if isinstance(v, On):
            fn = _func(v.fn)
            if fn is None:
                raise ValueError('%s: @on handler %s must be a function (cls, ctx)' % (where, k))
            if v.when is not None and not callable(v.when):
                raise ValueError('%s: @on %s: when must be a function (ctx) -> bool' % (where, k))
            if not _num(v.cooldown) or v.cooldown < 0 or v.cooldown > 3600:
                raise ValueError('%s: @on %s: cooldown must be seconds in [0, 3600]' % (where, k))
            if not _num(v.chance) or not 0 < v.chance <= 1:
                raise ValueError('%s: @on %s: chance must be in (0, 1]' % (where, k))
            if isinstance(v.priority, bool) or not isinstance(v.priority, int):
                raise ValueError('%s: @on %s: priority must be an integer' % (where, k))
            sGroup = getattr(v, 'cooldown_group', None)
            if sGroup is not None and (not isinstance(sGroup, str) or not sGroup):
                raise ValueError('%s: @on %s: cooldown_group must be a non-empty string' % (where, k))
            tKey = check_event('%s @on %s' % (where, k), v)
            lHandlers.append({'name': k, 'event': v.event or v.msg, 'key': tKey, 'fn': fn, 'when': v.when,
                              'cooldown': float(v.cooldown), 'chance': float(v.chance), 'priority': v.priority,
                              'cd_key': ('group:' + sGroup) if sGroup else k})
        elif isinstance(v, Every):
            fn = _func(v.fn)
            if fn is None:
                raise ValueError('%s: @every %s must be a function (cls, ctx)' % (where, k))
            if not _num(v.seconds) or not MAX_EVERY <= v.seconds <= 3600:
                raise ValueError('%s: @every %s: seconds must be in [%.2f, 3600]' % (where, k, MAX_EVERY))
            if v.first is not None and (not _num(v.first) or not 0 <= v.first <= 3600):
                raise ValueError('%s: @every %s: first must be seconds in [0, 3600]' % (where, k))
            lTimers.append({'name': k, 'fn': fn, 'seconds': float(v.seconds), 'first': float(v.seconds if v.first is None else v.first)})
        elif k in hooks:
            if not isinstance(v, classmethod):
                raise ValueError('%s: %s must be a @classmethod' % (where, k))
            dHooks[k] = v.__func__
        elif k.startswith('m_'):
            raise ValueError('%s: %s cannot be set (the module is generated; use attrs / @on / @every)' % (where, k))
    return {'attrs': check_attrs(where, cls.__dict__.get('attrs'), levels), 'handlers': lHandlers, 'timers': lTimers, 'hooks': dHooks}


def groups_of(body):
    """同一 (消息, 子消息, 监听对象) 的处理器合成一组：[{'key', 'priority', 'handlers': [序号…]}]，组号 = 下标。"""
    lGroups, dIndex = [], {}
    for i, h in enumerate(body['handlers']):
        if h['key'] not in dIndex:
            dIndex[h['key']] = len(lGroups)
            lGroups.append({'key': h['key'], 'priority': h['priority'], 'handlers': []})
        g = lGroups[dIndex[h['key']]]
        g['handlers'].append(i)
        g['priority'] = max(g['priority'], h['priority'])
    return lGroups


# ---- 生效 ----
def _frames(seconds):
    from . import _fx
    return max(1, _fx._frames(seconds))


def apply_attrs(host, oTarget, oLifeCycle, attrs, level, scale=1.0):
    """按等级（与层数倍率 scale）登记属性修正；同一生命周期再调一次 = 覆盖成新值（游戏按键覆盖）。目标没有这个属性时跳过并记一条。"""
    A_ = _game('cl_action')
    for a in attrs:
        k = min(level, len(a['pct'])) - 1
        iPct = int(round(a['pct'][k] * 100 * scale))      # 百分比 -> 万分比
        iAdd = int(round(a['add'][k] * scale))
        if a['attr'] == 'damage_dealt':
            A_.CommonChangeBaseDamRatio(oTarget, oLifeCycle, iPct, 0, 0)
            continue
        if a['attr'] == 'damage_taken':
            A_.CommonChangeBaseReceiveDamageRatio(oTarget, oLifeCycle, 0, iPct)
            continue
        if hasattr(oTarget, 'HasAttr') and not oTarget.HasAttr(a['attr']):
            diag(host, 'attr-missing-%s-%s' % (host, a['attr']), 'attr-missing attr=%s target=%s (this object has no such attribute; skipped)'
                 % (a['attr'], getattr(oTarget, 'm_ID', '?')), 3)
            continue
        if iPct or iAdd:
            A_.CommonChangeAttr(oTarget, oLifeCycle, a['attr'], iPct, iAdd)


def listen(oTarget, oLifeCycle, groups, resolve):
    """登记全部事件组。resolve(key) -> (消息号, 子消息, 监听对象) 或 None（这个版本的游戏没有这条消息：跳过）。
    self：目标自己的事件控制器（CommonListenMsgCallBack）；levelctrl / warmgr：关注关卡控制器 / 战场管理器发的消息
    （CommonListenLevelCtrlMsgCallBack / CommonListenWarMgrMsgCallBack，清场 / 过关类消息的发送者不是英雄）。停用时游戏注销（DISABLE_TYPE_MSG / WARMSG）。"""
    A_ = _game('cl_action')
    for gi, g in enumerate(groups):
        t = resolve(g['key'])
        if t is None:
            continue
        iMsg, iSub, sListen = t
        if sListen == 'levelctrl':
            A_.CommonListenLevelCtrlMsgCallBack(oTarget, oLifeCycle, iMsg, iSub, gi)
        elif sListen == 'warmgr':
            A_.CommonListenWarMgrMsgCallBack(oTarget, oLifeCycle, iMsg, iSub, gi)
        else:
            A_.CommonListenMsgCallBack(oTarget, oLifeCycle, iMsg, iSub, gi, 0, g['priority'])


def start_timers(host, oTarget, oLifeCycle, timers, fire):
    """每个 @every 一个游戏定时器（键带生命周期键，生命周期停用时游戏移除它）。fire(序号) 调作者的函数。"""
    if not timers:
        return
    D = _game('cl_commondefines')
    dKeys = {}
    for ti, t in enumerate(timers):
        sKey = '%s-gfmod-every%d' % (oLifeCycle.Key(), ti)
        dKeys[sKey] = 1
        _schedule(oTarget, oLifeCycle, sKey, _frames(t['first']), _frames(t['seconds']), ti, fire)
    oLifeCycle.AddDisableType(getattr(D, 'DISABLE_TYPE_CALL', 6), dKeys)


def _schedule(oTarget, oLifeCycle, sKey, iDelay, iEvery, ti, fire):
    def Tick():
        if not getattr(oLifeCycle, 'm_Enable', 0):
            return
        fire(ti)
        if getattr(oLifeCycle, 'm_Enable', 0):
            oTarget.Call_Out(Tick, iEvery, sKey)
    oTarget.Remove_Call_Out(sKey)
    oTarget.Call_Out(Tick, iDelay, sKey)


def call_author(host, where, fn, *args):
    try:
        return fn(*args)
    except Exception:
        diag(host, 'logic-error-%s' % where, 'logic-error %s\n%s' % (where, traceback.format_exc()), 20)
        return None


def frame_of(oObj):
    try:
        return oObj.m_Game.GetFrameNum()
    except Exception:
        return 0


def gate(host, where, h, oCdOwner, ctx, iNow):
    """处理器的过滤：内置冷却（按宿主实例记）、条件、概率。返回 True 表示要调作者的函数。"""
    dCd = getattr(oCdOwner, '_gfmod_cd', None)
    if dCd is None:
        dCd = {}
        try:
            setattr(oCdOwner, '_gfmod_cd', dCd)
        except Exception:
            pass
    sCd = h.get('cd_key', h['name'])
    if h['cooldown'] > 0 and dCd.get(sCd, -1) > iNow:
        return False
    if h['when'] is not None:
        try:
            if not h['when'](ctx):
                return False
        except Exception:
            diag(host, 'when-error-%s' % where, 'logic-error %s when\n%s' % (where, traceback.format_exc()), 20)
            return False
    if h['chance'] < 1 and g_Rng.random() >= h['chance']:
        return False
    if h['cooldown'] > 0:
        dCd[sCd] = iNow + _frames(h['cooldown'])
    return True
