# 被动 / 状态回调拿到的 ctx 与对象门面（Unit）。门面只读游戏对象现成的字段，效果走游戏自己的函数：
#   治疗 CWarrior.ReceiveCure（cl_warrior.py:2091；不用 cl_evact.EventTargetCure：它在 CurVID 是受治疗者时调 list.extent，必抛 AttributeError）
#   护盾 HPDirectModify('Shield', …)（与 fx.shield 同一做法，夹到 ShieldMax）
#   伤害 CWarrior.ReceiveDamage（cl_warrior.py:2048；CPerformReason 带 DamType / ShowTips，走伤害系数、抗性、飘字、击杀归属）；
#        状态里（ctx.state 存在）走 cl_action.StateReceiveDam（持续伤害类型、来源状态号、来源 = 状态的 AID）
#   冷却 英雄技能容器 m_Perform.ModifyColdTime（帧，负数减少，同步给客户端）
#   状态 _state.add / remove（cl_state.AddState + Enable + 层数）
# 数值单位：damage / heal / shield / hp 是面板上的数（飘字的数；游戏内部是它的 100 倍，CalDealTotalDam、GS2CPropChange 的 TYPE_LONGD100）。
import traceback

from . import _log


def _game(name):
    import importlib
    return importlib.import_module(name)


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


SCALE = 100            # 面板数 -> 游戏内部数
ELEMENTS = {'normal': 'DAM_TYPE_NORMAL', 'fire': 'DAM_TYPE_FIRE', 'corrosion': 'DAM_TYPE_CORRISION', 'thunder': 'DAM_TYPE_THUNDER', 'true': 'DAM_TYPE_TRUE'}


def raw_of(who):
    """Unit / 游戏对象 / 对象 ID -> 游戏对象（ID 需要能找到游戏）。"""
    if isinstance(who, Unit):
        return who.raw
    return who


def unit(obj, oGame=None):
    if obj is None:
        return None
    if isinstance(obj, Unit):
        return obj
    if isinstance(obj, int) and not isinstance(obj, bool):
        if oGame is None:
            return None
        obj = find(oGame, obj)
        if obj is None:
            return None
    return Unit(obj)


def find(oGame, iID):
    """按 ID 取对象，死亡 / 濒死的也取（PY_FLAG_DEAD）。"""
    if iID is None or oGame is None:
        return None
    try:
        iFlag = getattr(_game('cl_only'), 'PY_FLAG_DEAD', None)
        return oGame.GetObject(iID, iFlag) if iFlag is not None else oGame.GetObject(iID)
    except TypeError:
        return oGame.GetObject(iID)
    except Exception:
        return None


def _flag(name, default=0):
    return getattr(_game('cl_commondefines'), name, default)


def _reason(pfid, oAttack, dExtra):
    R = _game('cl_object.reason')
    try:
        return R.CPerformReason(pfid, oAttack.m_ID, getattr(oAttack, 'm_SID', 0), getattr(oAttack, 'm_FightType', 0), None, dExtra)
    except TypeError:
        return R.CPerformReason(pfid, oAttack.m_ID, getattr(oAttack, 'm_SID', 0), getattr(oAttack, 'm_FightType', 0))


def element_bits(element):
    if element is None:
        return _flag('DAM_TYPE_NORMAL', 2048)
    if element not in ELEMENTS:
        raise ValueError('element must be one of %s, got %r' % (', '.join(sorted(ELEMENTS)), element))
    return _flag(ELEMENTS[element])


def heal(oTarget, amount=None, ratio=None, source=None, pfid=0, tips=True):
    """回血（面板数 amount，或上限的比例 ratio）；返回游戏实际回的面板数。死亡 / 濒死不回。"""
    oTarget = raw_of(oTarget)
    if oTarget is None or oTarget.IsDead():
        return 0
    iVal = 0
    if ratio is not None:
        if not _num(ratio) or ratio <= 0:
            raise ValueError('heal: ratio must be a positive fraction of HPMax, got %r' % (ratio,))
        iVal += int(oTarget.QueryAttr('HPMax') * ratio)
    if amount is not None:
        if not _num(amount) or amount <= 0:
            raise ValueError('heal: amount must be positive, got %r' % (amount,))
        iVal += int(round(amount * SCALE))
    if iVal <= 0:
        return 0
    oSource = raw_of(source) or oTarget
    oRS = _reason(pfid, oSource, {'DamType': _flag('CURE_TYPE_PERFORM', 268435456) | _flag('DAM_USE_HP', 8192), 'ShowTips': 1 if tips else 0})
    iDone = oTarget.ReceiveCure(oSource.m_ID, {'MainCure': [[iVal, oRS]], 'FlowCure': [], 'RS': oRS})
    return (iDone or 0) / float(SCALE)


def shield(oTarget, amount=None, ratio=None):
    """回护盾（面板数或上限比例），夹到 ShieldMax；返回实际回的面板数。"""
    oTarget = raw_of(oTarget)
    if oTarget is None or oTarget.IsDead():
        return 0
    iMax = int(oTarget.QueryAttr('ShieldMax'))
    iVal = int(iMax * ratio) if ratio else 0
    iVal += int(round((amount or 0) * SCALE))
    iAdd = min(max(0, iMax - int(oTarget.Shield())), iVal)
    if iAdd <= 0:
        return 0
    oTarget.HPDirectModify('Shield', oTarget.m_ID, iAdd, _game('cl_object.reason').CStrReason('gfmod.shield'))
    return iAdd / float(SCALE)


OVERSHIELD_ATTR = '_gfmod_overshield'     # 英雄身上本平台给的临时护盾：[{amount 内部数, key 定时器键, source, until 到期帧, seq, on_expire, on_break, broken}, ...]
OVERSHIELD_WATCH = '_gfmod_overshield_watch'   # 受伤监听（on_break 用）是否挂着
OVERSHIELD_BREAK_KEY = 'gfmod-overshield-break'
OVERSHIELD_TIME = (0.1, 600.0)
g_OverKey = [0]


def overshield(oTarget, amount, time, source=None, on_expire=None, on_break=None):
    """临时护盾：游戏的"过量护盾"（ExcessShield，cl_warrior.py:664-711 TrueModifyExcessAttr）——护盾上限与当前护盾同时 +amount，
    受伤时先扣它（TrueModify 的 iCalExcess，cl_warrior.py:813），客户端照原版显示（ExcessShield / ShieldMax 同步）。
    原版"陆吾遗物回盾"（st33473）同一做法：加时 CommonAddExcessAttr(+)，到期 CommonAddExcessAttr(-剩余)。
    time 秒后收回这一次给的、还没被打掉的部分（多次叠加时被打掉的量优先算在先到期的那份上，见 overshield_split）。
    总过量受游戏的 m_MaxExcessAttr 限制（缺省 100000 = 面板 1000）。amount 是面板数；返回实际加上的面板数。
    source：来源标签（任意可哈希的值；overshield_left 按它查剩余）。同一来源、同一帧到期的几份合成一份（一个定时器、到期回调一次，回调取最新给的）。
    on_expire(英雄, 剩余面板数)：到期时调（收回之前；剩余可能是 0）。
    on_break(英雄)：这一来源的临时护盾被伤害打光时调一次（同一来源有多份时按合计；到期收回不算；source=None 时每份各算各的）。
      做法：有带 on_break 的份时给英雄挂一个 MSG_WAR_REVTOTALDAM 监听（HPModifyDam 每次结算都发，伤害全被护盾吃掉也发，cl_warrior.py:1088-1090），
      收到后按 overshield_split 重算各份剩余；没有这样的份了就撤掉监听。"""
    if not _num(amount) or amount <= 0:
        raise ValueError('overshield: amount must be a positive panel number, got %r' % (amount,))
    if not _num(time) or not OVERSHIELD_TIME[0] <= time <= OVERSHIELD_TIME[1]:
        raise ValueError('overshield: time must be seconds in [%g, %g], got %r' % (OVERSHIELD_TIME + (time,)))
    for sName, fn in (('on_expire', on_expire), ('on_break', on_break)):
        if fn is not None and not callable(fn):
            raise ValueError('overshield: %s must be a function, got %r' % (sName, fn))
    oTarget = raw_of(oTarget)
    if oTarget is None or oTarget.IsDead():
        return 0
    iBefore = int(oTarget.ExcessShield())
    oTarget.TrueModifyExcessAttr('Shield', int(round(amount * SCALE)), 1)
    iGot = int(oTarget.ExcessShield()) - iBefore
    if iGot <= 0:
        return 0
    from . import _fx
    iFrames = _fx._frames(time)
    iUntil = _fx._now(getattr(oTarget, 'm_Game', None)) + iFrames
    lGrants = getattr(oTarget, OVERSHIELD_ATTR, None)
    if lGrants is None:
        lGrants = []
        setattr(oTarget, OVERSHIELD_ATTR, lGrants)
    g_OverKey[0] += 1
    oSame = None
    if source is not None:
        for g in lGrants:
            if g['source'] == source and g['until'] == iUntil and not g['broken']:
                oSame = g
                break
    if oSame is not None:
        oSame['amount'] += iGot
        oSame['seq'] = g_OverKey[0]
        oSame['on_expire'] = on_expire if on_expire is not None else oSame['on_expire']
        oSame['on_break'] = on_break if on_break is not None else oSame['on_break']
        sKey = oSame['key']
    else:
        sKey = 'gfmod-overshield-%d' % g_OverKey[0]
        lGrants.append({'amount': iGot, 'key': sKey, 'source': source, 'until': iUntil, 'seq': g_OverKey[0],
                        'on_expire': on_expire, 'on_break': on_break, 'broken': False})
        oTarget.Call_Out(lambda: expire_overshield(oTarget, sKey), iFrames, sKey)
    _watch(oTarget)
    _log.write('GFDIAG fx overshield target=%s add=%d time=%.2f source=%s merged=%d excess=%d'
               % (getattr(oTarget, 'm_ID', '?'), iGot, time, source, 1 if oSame is not None else 0, int(oTarget.ExcessShield())))
    return iGot / float(SCALE)


def overshield_split(oTarget):
    """本平台各份临时护盾此刻还剩多少：[(份, 剩余内部数)]，按到期先后排。还剩的总量 = min(当前过量, 各份之和)（原版别的来源给的过量不算在内），
    被打掉的量（各份之和 - 还剩的总量）依次算在先到期的份上——与到期收回的规则一致。"""
    lGrants = getattr(raw_of(oTarget), OVERSHIELD_ATTR, None) or []
    if not lGrants:
        return []
    iSum = sum(g['amount'] for g in lGrants)
    iPool = max(0, min(int(raw_of(oTarget).ExcessShield()), iSum))
    iGone = iSum - iPool
    lOut = []
    for g in sorted(lGrants, key=lambda g: (g['until'], g['seq'])):
        iEat = min(g['amount'], iGone)
        iGone -= iEat
        lOut.append((g, g['amount'] - iEat))
    return lOut


def overshield_left(oTarget, source=None):
    """本平台给的临时护盾还剩多少（面板数）；source 给了时只算这个来源的。"""
    oTarget = raw_of(oTarget)
    if oTarget is None:
        return 0
    return sum(iLeft for g, iLeft in overshield_split(oTarget) if source is None or g['source'] == source) / float(SCALE)


def _group(g):
    return ('source', g['source']) if g['source'] is not None else ('key', g['key'])


def _watch(oTarget):
    """有还没打光的、带 on_break 的份时挂受伤监听，没有就撤掉。"""
    bNeed = any(g['on_break'] is not None and not g['broken'] for g in getattr(oTarget, OVERSHIELD_ATTR, None) or [])
    bHave = bool(getattr(oTarget, OVERSHIELD_WATCH, False))
    if bNeed == bHave:
        return
    try:
        M = _game('cl_msgcenter')
        if bNeed:
            M.AddFunction(oTarget, M.MSG_WAR_REVTOTALDAM, lambda oListener, dInfo: _on_hurt(oTarget), OVERSHIELD_BREAK_KEY, -1, 0, 0)
        else:
            M.DoneEvent(oTarget, M.MSG_WAR_REVTOTALDAM, OVERSHIELD_BREAK_KEY)
        setattr(oTarget, OVERSHIELD_WATCH, bNeed)
    except Exception:
        _log.write('GFDIAG fx overshield-watch-error\n%s' % traceback.format_exc())


def _on_hurt(oTarget):
    """受伤结算后：某个来源（带 on_break、还没打光过）的各份合计剩 0 -> 都记成已打光，调最近给的那份的 on_break 一次。"""
    try:
        dLeft, dGrants = {}, {}
        for g, iLeft in overshield_split(oTarget):
            k = _group(g)
            dLeft[k] = dLeft.get(k, 0) + iLeft
            dGrants.setdefault(k, []).append(g)
        lFire = []
        for k, lG in sorted(dGrants.items(), key=lambda kv: str(kv[0])):
            lLive = [g for g in lG if g['on_break'] is not None and not g['broken']]
            if not lLive or dLeft[k] > 0:
                continue
            for g in lG:
                g['broken'] = True
            lFire.append((k, max(lLive, key=lambda g: g['seq'])['on_break']))
        _watch(oTarget)
        for k, fn in lFire:
            _log.write('GFDIAG fx overshield-break target=%s group=%s' % (getattr(oTarget, 'm_ID', '?'), k[1]))
            _callback('on_break', fn, oTarget)
    except Exception:
        _log.write('GFDIAG fx overshield-hurt-error\n%s' % traceback.format_exc())


def _callback(sName, fn, *args):
    try:
        fn(*args)
    except Exception:
        _log.write('GFDIAG fx overshield-callback-error %s\n%s' % (sName, traceback.format_exc()))


def expire_overshield(oTarget, sKey):
    """到期：这一份还剩多少按 overshield_split 算（被打掉的先算在先到期的份上；其它还没到期的份优先保留），回调 on_expire 后收回剩下的。"""
    lGrants = getattr(oTarget, OVERSHIELD_ATTR, None) or []
    lMine = [(g, iLeft) for g, iLeft in overshield_split(oTarget) if g['key'] == sKey]
    if not lMine:
        return 0
    g, iTake = lMine[0]
    lGrants.remove(g)
    try:
        if g['on_expire'] is not None:
            _callback('on_expire', g['on_expire'], oTarget, iTake / float(SCALE))
        iTake = min(iTake, int(oTarget.ExcessShield()))
        if iTake > 0:
            oTarget.TrueModifyExcessAttr('Shield', -iTake, 0)
        _log.write('GFDIAG fx overshield-expire target=%s source=%s take=%d excess=%d'
                   % (getattr(oTarget, 'm_ID', '?'), g['source'], iTake, int(oTarget.ExcessShield())))
        return iTake
    except Exception:
        _log.write('GFDIAG fx overshield-expire-error\n%s' % traceback.format_exc())
        return 0
    finally:
        _watch(oTarget)


def damage(oAttack, oVictim, amount, element=None, pfid=0, tips=True):
    """attacker 对 victim 造成 amount（面板数）技能伤害：经伤害系数 / 抗性、飘字、击杀归 attacker。返回 True 表示交给了游戏。"""
    oAttack, oVictim = raw_of(oAttack), raw_of(oVictim)
    if oVictim is None or oAttack is None or oVictim.IsDead():
        return False
    if not _num(amount) or amount <= 0:
        raise ValueError('damage: amount must be positive, got %r' % (amount,))
    D = _game('cl_commondefines')
    iType = _flag('DAM_TYPE_PERFORM', 4194304) | _flag('DAM_USE_ALL', 57344) | element_bits(element)
    oRS = _reason(pfid, oAttack, {'DamType': iType, 'ShowTips': 1 if tips else 0, 'ActNum': 0})
    dDam = {'MainDam': [[int(round(amount * SCALE)), oRS]], 'FlowDam': [], 'RS': oRS,
            'DamFactor': {D.OBJ_ATTACK if hasattr(D, 'OBJ_ATTACK') else 1: {}, getattr(D, 'OBJ_VICTIM', 2): {}}}
    oVictim.ReceiveDamage(oAttack.m_ID, dDam, 1)
    return True


def refund_cooldown(oHero, sid, seconds):
    """技能 sid 剩余冷却减少 seconds 秒（不在冷却时游戏什么都不做）。"""
    from . import _fx
    oHero = raw_of(oHero)
    oHero.m_Perform.ModifyColdTime(sid, -_fx._frames(seconds))
    return True


class Unit(object):
    """游戏对象（英雄 / 怪物）的门面。raw 是游戏对象本身。"""
    __slots__ = ('raw',)

    def __init__(self, raw):
        self.raw = raw

    def __eq__(self, other):
        return isinstance(other, Unit) and other.raw is self.raw

    def __ne__(self, other):
        return not self.__eq__(other)

    def __hash__(self):
        return id(self.raw)

    def __repr__(self):
        return 'Unit(id=%s sid=%s)' % (self.id, getattr(self.raw, 'm_SID', None))

    @property
    def id(self):
        return getattr(self.raw, 'm_ID', None)

    @property
    def sid(self):
        return getattr(self.raw, 'm_SID', None)

    def _is(self, name):
        iFlag = _flag(name, None)
        if iFlag is None:
            return False
        return getattr(self.raw, 'm_FightType', 0) & iFlag == iFlag

    @property
    def is_hero(self):
        return self._is('WARRIOR_HERO')

    @property
    def is_monster(self):
        return self._is('WARRIOR_MONSTER')

    @property
    def is_elite(self):
        """精英（WARRIOR_ELITE）或首领（WARRIOR_BOSS）都算。"""
        return self._is('WARRIOR_ELITE') or self._is('WARRIOR_BOSS')

    @property
    def is_boss(self):
        return self._is('WARRIOR_BOSS')

    @property
    def dead(self):
        try:
            return bool(self.raw.IsDead())
        except Exception:
            return False

    @property
    def hp(self):
        return self.raw.HP() / float(SCALE)

    @property
    def hp_max(self):
        return self.raw.QueryAttr('HPMax') / float(SCALE)

    @property
    def hp_ratio(self):
        iMax = self.raw.QueryAttr('HPMax')
        return self.raw.HP() / float(iMax) if iMax else 0.0

    @property
    def shield_value(self):
        return self.raw.Shield() / float(SCALE)

    @property
    def controlled(self):
        """本平台的控制（fx.launch / fx.knockback / fx.stun）此刻在这个目标身上：'launch' / 'knockback' / 'stun'，没有为 None。"""
        from . import _fx
        return _fx.is_controlled(self.raw)

    @property
    def pos(self):
        try:
            return tuple(self.raw.GetPos())
        except Exception:
            return None

    def attr(self, name):
        return self.raw.QueryAttr(name)

    def heal(self, amount=None, ratio=None, source=None):
        return heal(self.raw, amount, ratio, source)

    def shield(self, amount=None, ratio=None):
        return shield(self.raw, amount, ratio)

    def overshield(self, amount, time, source=None, on_expire=None, on_break=None):
        return overshield(self.raw, amount, time, source, on_expire, on_break)

    def overshield_left(self, source=None):
        return overshield_left(self.raw, source)

    def damage(self, amount, source=None, element=None):
        return damage(raw_of(source) or self.raw, self.raw, amount, element)

    def add_state(self, sid, time=None, stacks=1, source=None, args=None):
        from . import _state
        return _state.add(self.raw, sid, time=time, stacks=stacks, source=raw_of(source), args=args)

    def remove_state(self, sid):
        from . import _state
        return _state.remove(self.raw, sid)

    def has_state(self, sid):
        from . import _state
        return _state.stacks(self.raw, sid) > 0

    def state_stacks(self, sid):
        from . import _state
        return _state.stacks(self.raw, sid)

    def grant(self, sid, level=1):
        from . import _passive
        return _passive.grant(self.raw, sid, level)

    def revoke(self, sid):
        from . import _passive
        return _passive.revoke(self.raw, sid)

    def passives(self):
        from . import _passive
        return _passive.passives_of(self.raw)

    def refund_cooldown(self, seconds, sid):
        return refund_cooldown(self.raw, sid, seconds)

    def resource_add(self, id, amount):
        from . import _resource
        return _resource.add(self.raw, id, amount, 'passive')


class Ctx(object):
    """回调参数。宿主：owner（被动的拥有者 / 状态的承受者）、level、state（状态宿主时）；事件：event、msg（原始消息字典）与词表里的字段。"""

    def __init__(self, host, owner, lifecycle, level=1, event=None, msg=None, cb=None, state=None, why=None):
        self._host = host                # (宿主种类, 号)
        self._owner = owner
        self._life = lifecycle
        self.level = level
        self.event = event
        self.msg = msg
        self._cb = cb
        self.state = state
        self.why = why
        self._cache = {}

    def __repr__(self):
        return 'Ctx(%s %s event=%s owner=%s)' % (self._host[0], self._host[1], self.event, getattr(self._owner, 'm_ID', None))

    def __getattr__(self, name):
        if name.startswith('_'):
            raise AttributeError(name)
        from . import _events
        return _events.field(self, name)

    @property
    def owner(self):
        return Unit(self._owner)

    @property
    def game(self):
        return getattr(self._owner, 'm_Game', None)

    @property
    def sid(self):
        return self._host[1]

    def unit(self, who):
        return unit(who, self.game)

    # ---- 效果 ----
    def heal(self, target=None, amount=None, ratio=None):
        return heal(raw_of(target) or self._owner, amount, ratio, self._owner, self._pfid())

    def shield(self, target=None, amount=None, ratio=None):
        return shield(raw_of(target) or self._owner, amount, ratio)

    def overshield(self, amount, time, target=None, source=None, on_expire=None, on_break=None):
        """临时护盾（面板数，time 秒后收回没被打掉的部分；见 overshield）。缺省给 owner。"""
        return overshield(raw_of(target) or self._owner, amount, time, source, on_expire, on_break)

    def damage(self, target, amount, element=None):
        """对 target 造成伤害（来源 = owner；状态里来源 = 加状态的人，类型是持续伤害）。"""
        if self.state is not None:
            from . import _state
            return _state.state_damage(self, target, amount, element)
        return damage(self._owner, target, amount, element, self._pfid())

    def add_state(self, target, sid, time=None, stacks=1, args=None):
        from . import _state
        return _state.add(raw_of(target) or self._owner, sid, time=time, stacks=stacks, source=self._owner, args=args, pfid=self._pfid())

    def remove_state(self, target, sid):
        from . import _state
        return _state.remove(raw_of(target) or self._owner, sid)

    def refund_cooldown(self, seconds, sid):
        return refund_cooldown(self._owner, sid, seconds)

    def resource_add(self, id, amount):
        from . import _resource
        return _resource.add(self._owner, id, amount, 'passive')

    def damage_factor(self, pct=0, add=0, side='attack'):
        """改这一次伤害（只在 deal_damage / take_damage 事件里有意义）：pct 百分比（乘区）、add 万分比（加区），side = attack / victim。
        = cl_evact.EventChangeDamFactor(owner, 回调对象, OBJ_ATTACK | OBJ_VICTIM, add, pct*100, 0)。"""
        if self._cb is None or not isinstance(self.msg, dict) or 'DamFactor' not in self.msg:
            return False
        D = _game('cl_commondefines')
        iType = getattr(D, 'OBJ_ATTACK', 1) if side == 'attack' else getattr(D, 'OBJ_VICTIM', 2)
        _game('cl_evact').EventChangeDamFactor(self._owner, self._cb, iType, int(add), int(round(pct * 100)), 0, '')
        return True

    def cancel(self):
        """截断这条消息（后面的监听者不再收到；游戏按 dInfo['Halt'] 判断，只对可截断的消息有意义，如 before_die）。"""
        if isinstance(self.msg, dict):
            self.msg['Halt'] = 1

    def raw(self, name, *args):
        """逃生口：调游戏的 cl_evact / cl_evcon 函数（按名字找，先 cl_evact 后 cl_evcon），自动补前两个参数 (owner, 回调对象)。"""
        for sMod in ('cl_evact', 'cl_evcon'):
            fn = getattr(_game(sMod), name, None)
            if fn is not None:
                return fn(self._owner, self._cb, *args)
        raise AttributeError('neither cl_evact nor cl_evcon has %r' % name)

    def _pfid(self):
        return self._host[1] if self._host[0] == 'passive' else 0


def safe(fn, *args):
    try:
        return fn(*args)
    except Exception:
        _log.write('GFDIAG passive helper-error\n%s' % traceback.format_exc())
        return None
