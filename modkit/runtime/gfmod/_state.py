# @state：从零定义的状态（游戏的 cl_state.CState 子类），可加在英雄或怪物身上；以及给任意目标加 / 删 / 查状态（也能用原生状态号，如燃烧 20026）。
#   * 模块 gfmods_gen.state.st<号>，经 _perform 登记：cl_state.g_StateModule[号] = 模块（GetStateClass 的缓存，cl_state/__init__.py:695），
#     号并进 cl_platformdata.pc.g_State（ValidState / GetAllState / LoadAll 按它）。号段 50000–65535（网络里状态号 2 字节；游戏用到 45225）。
#   * 类属性逐个写全（基类没有 m_EffType，ValidState / AddState 直接读它）：m_Type（buff HELP / debuff ABNORMAL / special SPECIAL；
#     ABNORMAL 会被"免疫负面"（FIGHT_KEY_IGNOREDEBUFF，无敌也带它）挡住）、m_EffType = STATE_EFF_NONE、m_AddType（按 stack）、
#     m_MaxCount / m_ShowStateCnt（层数）、m_SyncMax（independent）、m_DieRemove（缺省 1；基类缺省 0 = 死后残留）、m_IsShow（下发客户端）、
#     m_GameBroadcast（英雄身上的状态队友也看得到；基类缺省 0 = 只发给自己）。
#   * 进入 / 离开 / 层数变化 / 刷新 = m_Action / m_CountFunc / m_RefreshFunc（fn(目标, 生命周期)）；类体的 attrs / @on / @every 与 @passive 同一个编译器（_effect）。
#     游戏的 CLifeCycle.CallFunc 不接异常：抛出来会让生命周期永远停在"调用中"（之后的 Disable 全被推迟，属性不撤、离开不调），所以这里每个回调都兜住。
#   * 叠层（stack="refresh" 等单实例规则）= 计数：进入时 AddCount(本次层数)，再加同一状态走游戏的 REFRESH 分支（时长重置、调 Refresh），
#     Refresh 里 AddCount(本次层数)；Count 回调按层数重算属性（同一生命周期键覆盖）、调 on_stack。independent = SYNC：每次一个实例，各自计时。
#   * 加状态：cl_state.AddState(目标, 号, 时间类型, 帧, dState{AID, RS, arg}) 之后必须再 Enable（AddState 不调）；时长 0 / None = 永久（LIMIT 配 0 帧会在 Enable 里立刻到期）。
# 见 modkit/docs/passive_and_state.md。
import traceback

from . import _ctx
from . import _effect
from . import _events
from . import _log
from . import _perform
from . import _registry

PKG = 'gfmods_gen.state'
KIND = 'state'
SID_MIN, SID_MAX = 50000, 65535
MAX_STACKS = 999
MAX_DURATION = 3600.0
KINDS = {'buff': 'STATE_CLS_HELP', 'debuff': 'STATE_CLS_ABNORMAL', 'special': 'STATE_CLS_SPECIAL'}
STACKS = {'refresh': 'STATE_ADD_REFRESH', 'extend': 'STATE_ADD_OVERTIME', 'replace': 'STATE_ADD_REPLACE', 'keep': 'STATE_ADD_EXCLUDE',
          'independent': 'STATE_ADD_SYNC'}
CONST_DEFAULTS = {'STATE_CLS_HELP': 1, 'STATE_CLS_ABNORMAL': 2, 'STATE_CLS_SPECIAL': 4, 'STATE_ADD_REPLACE': 1, 'STATE_ADD_SYNC': 3,
                  'STATE_ADD_EXCLUDE': 5, 'STATE_ADD_OVERTIME': 7, 'STATE_ADD_REFRESH': 8, 'STATE_EFF_NONE': 32768,
                  'STATE_TIME_FOREVER': 1, 'STATE_TIME_LIMIT': 2}
HOOKS = ('on_enter', 'on_leave', 'on_stack')
STACK_ARG = '_gf_stacks'

g_Specs = {}            # 号 -> spec（本轮）


def diag(key, text, limit=_effect.DIAG_MAX):
    _effect.diag('state', key, text, limit)


def _const(name):
    return getattr(_perform.game('cl_commondefines'), name, CONST_DEFAULTS.get(name))


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def collect(decl):
    if 'spec' in decl:
        return decl['spec']
    iSid = decl['sid']
    m = decl['meta']
    w = 'state %r' % (iSid,)
    if isinstance(iSid, bool) or not isinstance(iSid, int) or not SID_MIN <= iSid <= SID_MAX:
        raise ValueError('%s: sid must be an integer in [%d, %d] (state ids are 2 bytes on the wire; the game uses up to 45225)' % (w, SID_MIN, SID_MAX))
    if m.get('name') is None:
        raise ValueError('%s: name is required' % w)
    sKind = m.get('kind', 'buff')
    if sKind not in KINDS:
        raise ValueError('%s: kind must be one of %s' % (w, ', '.join(sorted(KINDS))))
    fDur = m.get('duration')
    if fDur is not None and (not _num(fDur) or not 0 <= fDur <= MAX_DURATION):
        raise ValueError('%s: duration must be seconds in [0, %d] or None (permanent)' % (w, MAX_DURATION))
    sStack = m.get('stack', 'refresh')
    if sStack not in STACKS:
        raise ValueError('%s: stack must be one of %s' % (w, ', '.join(sorted(STACKS))))
    iMax = m.get('max_stacks', 1)
    if isinstance(iMax, bool) or not isinstance(iMax, int) or not 1 <= iMax <= MAX_STACKS:
        raise ValueError('%s: max_stacks must be an integer in [1, %d]' % (w, MAX_STACKS))
    for sFlag in ('show', 'die_remove', 'dying_remove', 'save', 'broadcast', 'attrs_per_stack'):
        if not isinstance(m.get(sFlag, True), bool):
            raise ValueError('%s: %s must be True or False' % (w, sFlag))
    if m.get('save') and fDur:
        raise ValueError('%s: save=True only works for permanent states (the game saves only STATE_TIME_FOREVER states)' % w)
    lTags = m.get('tags') or []
    if not isinstance(lTags, (list, tuple)) or any(not isinstance(t, str) or not t for t in lTags):
        raise ValueError('%s: tags must be a list of strings' % w)
    sEffect = m.get('effect')
    if sEffect is not None and (not isinstance(sEffect, str) or not sEffect.startswith('Res/')):
        raise ValueError('%s: effect must be a prefab path (an existing effect, e.g. "Res/Effects/...") or None' % w)
    body = _effect.collect_body(decl['cls'], w, 1, HOOKS, _events.check)
    decl['spec'] = dict(body, sid=iSid, name=m.get('name'), kind=sKind, duration=float(fDur) if fDur else None, stack=sStack, max_stacks=iMax,
                        show=m.get('show', True), die_remove=m.get('die_remove', True), dying_remove=m.get('dying_remove', False),
                        save=m.get('save', False), broadcast=m.get('broadcast', True), attrs_per_stack=m.get('attrs_per_stack', True),
                        tags=list(lTags), cls=decl['cls'], groups=_effect.groups_of(body))
    return decl['spec']


def counting(spec):
    """单实例的叠层规则用计数（m_CurCount）当层数；independent 用实例数。"""
    return spec['stack'] != 'independent'


# ---- 状态的门面 ----
class StateView(object):
    """ctx.state：这个状态实例。"""
    def __init__(self, oState, oTarget):
        self.raw = oState
        self._target = oTarget

    @property
    def sid(self):
        return getattr(self.raw, 'm_SID', None)

    @property
    def id(self):
        return getattr(self.raw, 'm_ID', None)

    @property
    def stacks(self):
        spec = g_Specs.get(self.sid)
        if spec is not None and not counting(spec):
            return 1
        try:
            return max(1, int(self.raw.GetCount()))
        except Exception:
            return 1

    @property
    def source(self):
        iAID = (getattr(self.raw, 'm_StateInfo', None) or {}).get('AID') or getattr(self.raw, 'm_Attacker', 0)
        oGame = getattr(self._target, 'm_Game', None)
        return _ctx.unit(_ctx.find(oGame, iAID), oGame) if iAID else None

    @property
    def remaining(self):
        """剩余秒数；永久状态为 None。"""
        if getattr(self.raw, 'm_TimeType', None) == _const('STATE_TIME_FOREVER'):
            return None
        try:
            return self.raw.GetRemainTime() * 4 / 100.0          # 帧 -> 秒（GAME_FRAME_TIME = 4 厘秒）
        except Exception:
            return None

    def arg(self, key, default=None):
        return (getattr(self.raw, 'm_StateInfo', None) or {}).get('arg', {}).get(key, default)


def _state_ctx(spec, oTarget, oLifeCycle, event=None, msg=None, cb=None, why=None):
    oState = oLifeCycle.GetObject() if oLifeCycle is not None else None
    return _ctx.Ctx((KIND, spec['sid']), oTarget, oLifeCycle, level=1, event=event, msg=msg, cb=cb, state=StateView(oState, oTarget), why=why)


def _guard(spec, sWhat, fn):
    """游戏回调的外壳：任何异常都兜住（CallFunc 不接异常，见文件头）。"""
    def wrapper(oTarget, oLifeCycle):
        try:
            fn(oTarget, oLifeCycle)
        except Exception:
            _log.write('GFDIAG state logic-error sid=%d %s\n%s' % (spec['sid'], sWhat, traceback.format_exc()))
    return wrapper


def _apply_scaled(spec, oTarget, oLifeCycle, iStacks):
    fScale = float(iStacks) if spec['attrs_per_stack'] else 1.0
    _effect.apply_attrs('state', oTarget, oLifeCycle, spec['attrs'], 1, fScale)


def _enter(spec):
    def Enter(oTarget, oLifeCycle):
        oState = oLifeCycle.GetObject()
        iSid = spec['sid']
        iStacks = int((getattr(oState, 'm_StateInfo', None) or {}).get('arg', {}).get(STACK_ARG, 1) or 1)
        if counting(spec) and oState.GetCount() > 0:
            # 重新启用（离场 / 队友 AI 接管后回来：游戏的 m_CurCount 跨 Disable / Enable 保留）：层数还在，只重登记属性，不再加层
            _apply_scaled(spec, oTarget, oLifeCycle, int(oState.GetCount()))
        elif counting(spec):
            oState.AddCount(oTarget, iStacks)        # 'Count' 回调按层数登记属性
            if oState.GetCount() <= 0:
                _apply_scaled(spec, oTarget, oLifeCycle, 1)
        else:
            _apply_scaled(spec, oTarget, oLifeCycle, 1)
        _effect.listen(oTarget, oLifeCycle, spec['groups'], _events.resolve)

        def fire(ti):
            t = spec['timers'][ti]
            _effect.call_author('state', 'sid=%d every=%s' % (iSid, t['name']), t['fn'], spec['cls'], _state_ctx(spec, oTarget, oLifeCycle, event='every'))
        _effect.start_timers('state', oTarget, oLifeCycle, spec['timers'], fire)
        if 'on_enter' in spec['hooks']:
            _effect.call_author('state', 'sid=%d on_enter' % iSid, spec['hooks']['on_enter'], spec['cls'], _state_ctx(spec, oTarget, oLifeCycle, event='enter'))
        diag('enter-%d' % iSid, 'enter sid=%d id=%s target=%s stacks=%d time=%s source=%s'
             % (iSid, getattr(oState, 'm_ID', '?'), getattr(oTarget, 'm_ID', '?'), StateView(oState, oTarget).stacks,
                StateView(oState, oTarget).remaining, (getattr(oState, 'm_StateInfo', None) or {}).get('AID')), 30)
    return Enter


def why_left(oTarget, oState):
    """离开的原因（游戏不传）：died（目标死亡 / 倒地）、expire（限时到点）、removed（被移除 / 顶替）、disabled（暂时停用，如离场 / 队友 AI 接管）。"""
    try:
        if oTarget.IsDead():
            return 'died'
    except Exception:
        pass
    try:
        if oTarget.m_State.GetItem(oState.m_ID) is not None:
            return 'disabled'
    except Exception:
        return 'removed'
    try:
        if oState.m_TimeType == _const('STATE_TIME_LIMIT') and oState.GetRemainTime() <= 0:
            return 'expire'
    except Exception:
        pass
    return 'removed'


def _leave(spec):
    def Leave(oTarget, oLifeCycle):
        oState = oLifeCycle.GetObject()
        sWhy = why_left(oTarget, oState)
        if 'on_leave' in spec['hooks']:
            _effect.call_author('state', 'sid=%d on_leave' % spec['sid'], spec['hooks']['on_leave'], spec['cls'],
                                _state_ctx(spec, oTarget, oLifeCycle, event='leave', why=sWhy))
        diag('leave-%d-%s' % (spec['sid'], sWhy), 'leave sid=%d id=%s target=%s why=%s' % (spec['sid'], getattr(oState, 'm_ID', '?'), getattr(oTarget, 'm_ID', '?'), sWhy), 30)
    return Leave


def _count(spec):
    def Count(oTarget, oLifeCycle):
        oState = oLifeCycle.GetObject()
        iNow = max(1, int(oState.GetCount()))
        iOld = getattr(oState, '_gfmod_stacks', 0)
        oState._gfmod_stacks = iNow
        _apply_scaled(spec, oTarget, oLifeCycle, iNow)
        if iOld and 'on_stack' in spec['hooks']:
            ctx = _state_ctx(spec, oTarget, oLifeCycle, event='stack')
            ctx.old_stacks = iOld
            _effect.call_author('state', 'sid=%d on_stack' % spec['sid'], spec['hooks']['on_stack'], spec['cls'], ctx)
        diag('count-%d' % spec['sid'], 'stacks sid=%d id=%s target=%s %d -> %d' % (spec['sid'], getattr(oState, 'm_ID', '?'), getattr(oTarget, 'm_ID', '?'), iOld, iNow), 30)
    return Count


def _refresh(spec):
    def Refresh(oTarget, oLifeCycle):
        oState = oLifeCycle.GetObject()
        iAdd = int((getattr(oState, 'm_StateInfo', None) or {}).get('arg', {}).get(STACK_ARG, 1) or 1)
        diag('refresh-%d' % spec['sid'], 'refresh sid=%d id=%s target=%s add_stacks=%d' % (spec['sid'], getattr(oState, 'm_ID', '?'), getattr(oTarget, 'm_ID', '?'), iAdd), 30)
        if oState.m_Enable:
            oState.AddCount(oTarget, iAdd)
    return Refresh


def _fire_group(spec, gi, oEventCB, oTarget):
    g = spec['groups'][gi]
    try:
        oLife = (oEventCB.GetCBEventInfo() or {}).get('LifeCycle')
        dMsg = oEventCB.GetCBMsgInfo()
    except Exception:
        return
    iNow = _effect.frame_of(oTarget)
    oState = oLife.GetObject() if oLife is not None else None
    for hi in g['handlers']:
        h = spec['handlers'][hi]
        ctx = _state_ctx(spec, oTarget, oLife, event=h['event'], msg=dMsg, cb=oEventCB)
        if not _events.accept(ctx, h):
            continue
        sWhere = 'sid=%d handler=%s event=%s' % (spec['sid'], h['name'], h['event'])
        if not _effect.gate('state', sWhere, h, oState if oState is not None else oTarget, ctx, iNow):
            continue
        diag('fire-%d-%s' % (spec['sid'], h['name']), 'fire sid=%d event=%s handler=%s target=%s' % (spec['sid'], h['event'], h['name'], getattr(oTarget, 'm_ID', '?')))
        _effect.call_author('state', sWhere, h['fn'], spec['cls'], ctx)


def build(decl):
    if 'built' in decl:
        return decl['built']
    spec = collect(decl)
    iSid = spec['sid']
    _perform.check_state_free(iSid, KIND)
    oMod = _perform.new_module(PKG, 'st%d' % iSid, KIND)
    dCb = dict((gi, (lambda n: lambda oEventCB, oTarget: _fire_group(spec, n, oEventCB, oTarget))(gi)) for gi in range(len(spec['groups'])))
    from . import _apply
    bCount = counting(spec)
    dBody = {
        'm_SID': iSid,
        'm_Name': _apply._pick_name(spec['name']) or ('state%d' % iSid),
        'm_Type': _const(KINDS[spec['kind']]),
        'm_EffType': _const('STATE_EFF_NONE'),
        'm_AddType': _const(STACKS[spec['stack']]),
        'm_Action': (_guard(spec, 'enter', _enter(spec)), _guard(spec, 'leave', _leave(spec))),
        'm_DelayAction': {},
        'm_CountFunc': {'action': _guard(spec, 'count', _count(spec))} if bCount else {},
        'm_RefreshFunc': {'action': _guard(spec, 'refresh', _refresh(spec))} if spec['stack'] == 'refresh' else {},
        'm_MinCount': 0,
        'm_MaxCount': spec['max_stacks'] if bCount else 0,
        'm_StartCount': 0,
        'm_PerCountTime': 0,
        'm_SyncMax': spec['max_stacks'] if spec['stack'] == 'independent' else 0,
        'm_DieRemove': 1 if spec['die_remove'] else 0,
        'm_DyingRemove': 1 if spec['dying_remove'] else 0,
        'm_IsShow': 1 if spec['show'] else 0,
        'm_SaveToRecord': 1 if spec['save'] else 0,
        'm_GameBroadcast': 1 if spec['broadcast'] else 0,
        'm_ShowStateCnt': 1 if bCount and spec['max_stacks'] > 1 else 0,
        'm_OnlyShowTarget': (),
        'm_ClientData': {},
        'm_Desc': '0',
        'm_CBFuncAction': dCb,
    }
    oMod.CState = _perform.make_class('CState', _perform.game('cl_state').CState, oMod.__name__, dBody)
    decl['built'] = oMod
    return oMod


def prepare(decls):
    for d in decls:
        if d['kind'] == KIND:
            build(d)


def begin_round():
    g_Specs.clear()


def apply_state(decl):
    oMod = build(decl)
    spec = collect(decl)
    _perform.register_state(oMod, PKG, spec['sid'], KIND)
    g_Specs[spec['sid']] = spec
    c = oMod.CState
    diag('register-%d' % spec['sid'], 'register sid=%d module=%s kind=%s add_type=%d max_count=%d sync_max=%d duration=%s show=%d die_remove=%d events=%d timers=%d'
         % (spec['sid'], oMod.__name__, spec['kind'], c.m_AddType, c.m_MaxCount, c.m_SyncMax, spec['duration'], c.m_IsShow, c.m_DieRemove,
            len(spec['groups']), len(spec['timers'])), 20)


def find_decl(iSid):
    for d in _registry.declarations(KIND):
        if d['sid'] == iSid:
            return d
    return None


# ---- 加 / 删 / 查（任意目标；号可以是 @state 或游戏自己的状态） ----
def _frames(seconds):
    from . import _fx
    return max(1, _fx._frames(seconds))


def _sid_of(state):
    if isinstance(state, type) and find_decl_by_cls(state) is not None:
        return find_decl_by_cls(state)['sid']
    return state


def find_decl_by_cls(cls):
    for d in _registry.declarations(KIND):
        if d['cls'] is cls:
            return d
    return None


def add(oTarget, state, time=None, stacks=1, source=None, args=None, pfid=0):
    """给 oTarget 加状态（state = 号或 @state 的类）。time：秒（None = @state 的 duration，原生状态 None = 永久；0 = 永久）；
    stacks：这次加几层（单实例规则）；source：来源对象（伤害 / 击杀归它，缺省 = 目标自己）；args：状态参数（GetArgValue 读）。
    返回状态实例（叠到已有实例上时返回那个实例），没加上返回 None（死亡目标、免疫、keep 规则已有、独立层数已满）。"""
    oTarget = _ctx.raw_of(oTarget)
    iSid = _sid_of(state)
    if isinstance(iSid, bool) or not isinstance(iSid, int):
        raise ValueError('state must be a state sid or a @state class, got %r' % (state,))
    if not isinstance(stacks, int) or isinstance(stacks, bool) or stacks < 1:
        raise ValueError('stacks must be a positive integer, got %r' % (stacks,))
    if oTarget is None:
        return None
    try:
        if oTarget.IsDead():
            diag('add-dead-%d' % iSid, 'add-skip sid=%d target=%s reason=dead' % (iSid, getattr(oTarget, 'm_ID', '?')), 5)
            return None
    except Exception:
        pass
    spec = g_Specs.get(iSid)
    if time is None and spec is not None:
        time = spec['duration']
    if time is not None and (not _num(time) or time < 0):
        raise ValueError('time must be seconds >= 0 or None, got %r' % (time,))
    oSource = _ctx.raw_of(source) or oTarget
    dArg = dict(args or {})
    dArg[STACK_ARG] = stacks
    R = _perform.game('cl_object.reason')
    oRS = _ctx._reason(pfid, oSource, {'ActNum': 0}) if pfid else R.CStrReason('gfmod.state')
    dState = {'AID': getattr(oSource, 'm_ID', 0), 'RS': oRS, 'arg': dArg}      # 每次新建：游戏把这个字典直接当实例的 m_StateInfo
    if pfid:
        dState['pfid'] = pfid
    if time:
        iType, iFrames = _const('STATE_TIME_LIMIT'), _frames(time)
    else:
        iType, iFrames = _const('STATE_TIME_FOREVER'), 0
    oState = _perform.game('cl_state').AddState(oTarget, iSid, iType, iFrames, dState)
    if oState is not None:
        oState.Enable(oTarget)
        diag('add-%d' % iSid, 'add sid=%d id=%s target=%s source=%s time=%s stacks=%d' % (iSid, getattr(oState, 'm_ID', '?'), getattr(oTarget, 'm_ID', '?'),
                                                                                       getattr(oSource, 'm_ID', '?'), time, stacks), 30)
        return oState
    try:
        oOld = oTarget.m_State.GetItemBySID(iSid)
    except Exception:
        oOld = None
    diag('add-merged-%d' % iSid, 'add sid=%d target=%s merged=%s (refresh / extend / keep / full)' % (iSid, getattr(oTarget, 'm_ID', '?'), oOld is not None), 30)
    return oOld


def remove(oTarget, state):
    """移除目标身上这个号的全部实例；返回移除了几个。"""
    oTarget = _ctx.raw_of(oTarget)
    iSid = _sid_of(state)
    try:
        n = oTarget.m_State.GetStateNum(iSid)
    except Exception:
        n = 0
    if n:
        oTarget.m_State.RemoveAllItemBySID(iSid)       # 遍历副本（游戏的 StateCBRemoveState 边遍历活列表边删，会漏掉一半）
        diag('remove-%d' % iSid, 'remove sid=%d target=%s count=%d' % (iSid, getattr(oTarget, 'm_ID', '?'), n), 30)
    return n


def stacks(oTarget, state):
    """层数：没有为 0；单实例规则是计数，independent 是实例数，原生状态取实例数与计数的较大者。"""
    oTarget = _ctx.raw_of(oTarget)
    iSid = _sid_of(state)
    try:
        oCon = oTarget.m_State
        n = oCon.GetStateNum(iSid)
    except Exception:
        return 0
    if not n:
        return 0
    spec = g_Specs.get(iSid)
    if spec is not None and not counting(spec):
        return n
    try:
        iCnt = int(oCon.GetItemBySID(iSid).GetCount())
    except Exception:
        iCnt = 0
    return max(n, iCnt) if spec is None else max(1, iCnt)


def dispel(oTarget, tag):
    """按平台标签移除（@state(tags=[...])）：返回移除了几个实例。原生状态没有标签。"""
    n = 0
    for iSid, spec in sorted(g_Specs.items()):
        if tag in spec['tags']:
            n += remove(oTarget, iSid)
    return n


def states_of(oTarget):
    """目标身上的全部状态 {号: 层数}（含原生状态）。"""
    oTarget = _ctx.raw_of(oTarget)
    out = {}
    try:
        for oState in oTarget.m_State.Values():
            out[oState.m_SID] = stacks(oTarget, oState.m_SID)
    except Exception:
        pass
    return out


def state_damage(ctx, target, amount, element=None):
    """状态回调里的伤害：目标是状态的承受者时走 cl_action.StateReceiveDam（持续伤害、来源状态号、伤害 / 击杀归加状态的人）；否则来源 = 加状态的人。"""
    oTarget = _ctx.raw_of(target) or ctx._owner
    if not _num(amount) or amount <= 0:
        raise ValueError('damage: amount must be positive, got %r' % (amount,))
    oState = ctx.state.raw if ctx.state is not None else None
    if oTarget is ctx._owner and oState is not None and (getattr(oState, 'm_StateInfo', None) or {}).get('AID') and getattr(oState, 'm_Reason', None) is not None:
        if oTarget.IsDead():
            return False
        _perform.game('cl_action').StateReceiveDam(oTarget, ctx._life, int(round(amount * _ctx.SCALE)), _ctx.element_bits(element), 1)
        return True
    oSrc = ctx.state.source.raw if ctx.state is not None and ctx.state.source is not None else ctx._owner
    return _ctx.damage(oSrc, oTarget, amount, element)


def inspect_state(iSid):
    oMod = _perform.game('cl_state').g_StateModule.get(iSid)
    dInfo = {'found': oMod is not None, 'ours': bool(oMod is not None and getattr(oMod, _perform.KIND, None) == KIND)}
    if oMod is None:
        return dInfo
    c = oMod.CState
    spec = g_Specs.get(iSid) or {}
    dInfo.update({'module': oMod.__name__, 'name': c.m_Name, 'type': c.m_Type, 'add_type': c.m_AddType, 'max_count': c.m_MaxCount, 'sync_max': c.m_SyncMax,
                  'show': c.m_IsShow, 'die_remove': c.m_DieRemove, 'duration': spec.get('duration'), 'stack': spec.get('stack'), 'tags': spec.get('tags'),
                  'in_g_State': iSid in getattr(_perform._platform(), 'g_State', ())})
    return dInfo
