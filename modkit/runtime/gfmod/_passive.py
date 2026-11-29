# @passive：从零生成的被动（原生被动 perform：cl_perform.passive.CPerform 的子类），挂在英雄上（@hero(passives=)）或由代码授予 / 移除。
#   * 模块 gfmods_gen.passive.p<号>，经 _perform 登记进 g_PerformModule / g_PerformPath（每局重登记、出错整轮回滚）。
#   * 每级一个生命周期（游戏的被动基类按 m_EnableActionInfo / m_DisableActionInfo 建）；启用函数 = _effect：attrs（CommonChangeAttr）、
#     @on（CommonListenMsgCallBack，组号 -> m_CBFuncAction）、@every（Call_Out + DISABLE_TYPE_CALL）、on_gain(cls, hero, level)；
#     停用时游戏自己撤销属性 / 监听 / 定时器，再调 on_lose(cls, hero, level)。与 @awaken 的 attrs / on_gain / on_lose 同一套写法。
#   * 宿主：英雄 m_PerformList（CWarrior.InitPerform 逐个 AddPerform 并 Enable），代码 grant / revoke（CWarrior.AddPerform / RemovePerform）。
#     死亡：m_DieDisable = 1（缺省；DieDisablePassive 在死亡 / 濒死时停用，RelifeEnablePassive 复活时重开）；active_while_dead=True 时为 0。
#   * 客户端：不需要表行（OCPlayerBase.AddPerform 对被动类型只记 Sid2Id，不查表）。name / desc / icon 留给以后在界面里显示被动的宿主（秘卷 / 祝福…）。
# 见 modkit/docs/passive_and_state.md。
import traceback

from . import _ctx
from . import _effect
from . import _events
from . import _log
from . import _perform
from . import _registry

PKG = 'gfmods_gen.passive'
KIND = 'passive'
SID_MIN, SID_MAX = 18500, 19999          # 被动号段（与 @awaken / @grade 共用；PLATFORM_DESIGN §11.3），网络里 perform 号 2 字节
MAX_LEVELS = 5
HOOKS = ('on_gain', 'on_lose')

g_Specs = {}             # 号 -> spec（本轮）


def diag(key, text, limit=_effect.DIAG_MAX):
    _effect.diag('passive', key, text, limit)


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def collect(decl):
    if 'spec' in decl:
        return decl['spec']
    iSid = decl['sid']
    dMeta = decl['meta']
    sWhere = 'passive %r' % (iSid,)
    if isinstance(iSid, bool) or not isinstance(iSid, int) or not SID_MIN <= iSid <= SID_MAX:
        raise ValueError('%s: sid must be an integer in [%d, %d] (passive range, shared with @awaken / @grade)' % (sWhere, SID_MIN, SID_MAX))
    iMax = dMeta.get('max_level', 1)
    if isinstance(iMax, bool) or not isinstance(iMax, int) or not 1 <= iMax <= MAX_LEVELS:
        raise ValueError('%s: max_level must be an integer in [1, %d]' % (sWhere, MAX_LEVELS))
    bDead = dMeta.get('active_while_dead', False)
    if not isinstance(bDead, bool):
        raise ValueError('%s: active_while_dead must be True or False' % sWhere)
    body = _effect.collect_body(decl['cls'], sWhere, iMax, HOOKS, _events.check)
    decl['spec'] = dict(body, sid=iSid, name=dMeta.get('name'), max_level=iMax, active_while_dead=bDead, cls=decl['cls'],
                        groups=_effect.groups_of(body))
    return decl['spec']


def find_decl(iSid):
    for d in _registry.declarations(KIND):
        if d['sid'] == iSid:
            return d
    return None


# ---- 生成模块 ----
def _fire_group(spec, gi, oEventCB, oWarrior):
    """消息到了：组里的处理器逐个过滤、调作者的函数。"""
    g = spec['groups'][gi]
    try:
        dEvent = oEventCB.GetCBEventInfo() or {}
        oLife = dEvent.get('LifeCycle')
        oPf = oLife.GetObject() if oLife is not None else None
        dMsg = oEventCB.GetCBMsgInfo()
        oOwner = oWarrior                 # 被动只监听拥有者自己的消息：收到消息的对象就是拥有者
        iLevel = dEvent.get('PFLV', getattr(oPf, 'm_Level', 1))
    except Exception:
        diag('dispatch-error-%d' % spec['sid'], 'dispatch-error sid=%d group=%d\n%s' % (spec['sid'], gi, traceback.format_exc()), 5)
        return
    iNow = _effect.frame_of(oWarrior)
    for hi in g['handlers']:
        h = spec['handlers'][hi]
        ctx = _ctx.Ctx((KIND, spec['sid']), oOwner, oLife, level=iLevel, event=h['event'], msg=dMsg, cb=oEventCB)
        if not _events.accept(ctx, h):
            continue
        sWhere = 'sid=%d handler=%s event=%s' % (spec['sid'], h['name'], h['event'])
        if not _effect.gate('passive', sWhere, h, oPf if oPf is not None else oOwner, ctx, iNow):
            continue
        diag('fire-%d-%s' % (spec['sid'], h['name']), 'fire sid=%d event=%s handler=%s owner=%s' % (spec['sid'], h['event'], h['name'], getattr(oOwner, 'm_ID', '?')))
        _effect.call_author('passive', sWhere, h['fn'], spec['cls'], ctx)


def _enable(spec, iLevel):
    def Enable(oWarrior, oLifeCycle):
        iSid = spec['sid']
        try:
            _effect.apply_attrs('passive', oWarrior, oLifeCycle, spec['attrs'], iLevel)
            _effect.listen(oWarrior, oLifeCycle, spec['groups'], _events.resolve)

            def fire(ti):
                t = spec['timers'][ti]
                ctx = _ctx.Ctx((KIND, iSid), oWarrior, oLifeCycle, level=iLevel, event='every')
                _effect.call_author('passive', 'sid=%d every=%s' % (iSid, t['name']), t['fn'], spec['cls'], ctx)
            _effect.start_timers('passive', oWarrior, oLifeCycle, spec['timers'], fire)
        except Exception:
            _log.write('GFDIAG passive enable-error sid=%d level=%d\n%s' % (iSid, iLevel, traceback.format_exc()))
        if 'on_gain' in spec['hooks']:
            _effect.call_author('passive', 'sid=%d on_gain' % iSid, spec['hooks']['on_gain'], spec['cls'], oWarrior, iLevel)
        diag('enable-%d' % iSid, 'enable sid=%d level=%d owner=%s attrs=%d events=%d timers=%d'
             % (iSid, iLevel, getattr(oWarrior, 'm_ID', '?'), len(spec['attrs']), len(spec['groups']), len(spec['timers'])), 20)
    return Enable


def _disable(spec, iLevel):
    def Disable(oWarrior, oLifeCycle):
        if 'on_lose' in spec['hooks']:
            _effect.call_author('passive', 'sid=%d on_lose' % spec['sid'], spec['hooks']['on_lose'], spec['cls'], oWarrior, iLevel)
        diag('disable-%d' % spec['sid'], 'disable sid=%d level=%d owner=%s' % (spec['sid'], iLevel, getattr(oWarrior, 'm_ID', '?')), 20)
    return Disable


def build(decl):
    if 'built' in decl:
        return decl['built']
    spec = collect(decl)
    iSid = spec['sid']
    _perform.check_perform_free(iSid, KIND, PKG)
    oMod = _perform.new_module(PKG, 'p%d' % iSid, KIND)
    dCb = {}
    for gi in range(len(spec['groups'])):
        dCb[gi] = (lambda n: lambda oEventCB, oWarrior: _fire_group(spec, n, oEventCB, oWarrior))(gi)
    from . import _apply
    oBase = _perform.game('cl_perform.passive').CPerform
    oMod.CPerform = _perform.make_class('CPerform', oBase, oMod.__name__, {
        'm_SID': iSid,
        'm_Name': _apply._pick_name(spec['name']) or ('passive%d' % iSid),
        'm_MaxLevel': spec['max_level'],
        'm_MaxStack': 1,
        'm_ExtPerform': (),
        'm_EnableActionInfo': dict((n, _enable(spec, n)) for n in range(1, spec['max_level'] + 1)),
        'm_DisableActionInfo': dict((n, _disable(spec, n)) for n in range(1, spec['max_level'] + 1)),
        'm_ColdDownCBActionInfo': {},
        'm_CBFuncAction': dCb,
        'm_BaseArgData': {},
        'm_RefreshFunc': {},
        'm_DieDisable': 0 if spec['active_while_dead'] else 1,
    })
    decl['built'] = oMod
    return oMod


def prepare(decls):
    """全部 @passive 先校验并建好模块（不写表）：号段、与 @skill / @attack / @awaken / @grade 不重号、不被游戏占用。"""
    lOther = set(d['sid'] for d in decls if d['kind'] in ('skill', 'attack', 'awaken', 'grade'))
    for d in decls:
        if d['kind'] != KIND:
            continue
        if d['sid'] in lOther:
            raise ValueError('passive %d: sid is also declared by @skill / @attack / @awaken / @grade' % d['sid'])
        build(d)


def begin_round():
    g_Specs.clear()


def apply_passive(decl):
    oMod = build(decl)
    spec = collect(decl)
    _perform.register_perform(oMod, PKG, spec['sid'], KIND)
    g_Specs[spec['sid']] = spec
    diag('register-%d' % spec['sid'], 'register sid=%d module=%s levels=%d attrs=%d events=%s timers=%d die_disable=%d'
         % (spec['sid'], oMod.__name__, spec['max_level'], len(spec['attrs']), ','.join(sorted(set(str(h['event']) for h in spec['handlers']))) or '-',
            len(spec['timers']), oMod.CPerform.m_DieDisable), 20)


# ---- 宿主：英雄（@hero(passives=)） ----
def hero_list(iHero, lList, lPassives):
    """英雄数据类的 m_PerformList 加上 @hero(passives=) 的被动（只能是 @passive）。返回新列表（类型与原来相同）。"""
    if not isinstance(lPassives, (list, tuple)):
        raise ValueError('hero %d: passives must be a list of @passive sids' % iHero)
    lOut = list(lList)
    for iSid in lPassives:
        if isinstance(iSid, bool) or not isinstance(iSid, int) or find_decl(iSid) is None:
            raise ValueError('hero %d: passive %r is not declared with @passive' % (iHero, iSid))
        if iSid not in lOut:
            lOut.append(iSid)
    return tuple(lOut) if isinstance(lList, tuple) else lOut


def heroes_with(iSid):
    return sorted(d['sid'] for d in _registry.declarations('hero') if iSid in (d['meta'].get('passives') or []))


# ---- 宿主：代码授予 / 移除（gfmod.grant / revoke） ----
def _check_ours(iSid):
    if iSid not in g_Specs:
        raise ValueError('%r is not a @passive registered this round' % (iSid,))


def grant(oWarrior, iSid, level=1):
    """给英雄 / 怪物加一个 @passive（已有则改成 level 级）。走游戏的 AddPerform（建实例、下发、Enable）。返回被动实例，失败 None。"""
    oWarrior = _ctx.raw_of(oWarrior)
    _check_ours(iSid)
    spec = g_Specs[iSid]
    if isinstance(level, bool) or not isinstance(level, int) or not 1 <= level <= spec['max_level']:
        raise ValueError('passive %d: level must be 1..%d' % (iSid, spec['max_level']))
    oPf = oWarrior.AddPerform(iSid, level)
    _log.write('GFDIAG passive grant sid=%d level=%d owner=%s ok=%s enabled=%s' % (iSid, level, getattr(oWarrior, 'm_ID', '?'), oPf is not None,
                                                                                getattr(oPf, 'm_Enable', None)))
    return oPf


def revoke(oWarrior, iSid):
    """移除授予的被动（RemovePerform：Disable 撤销全部效果、Release）。返回 True 表示原来有。"""
    oWarrior = _ctx.raw_of(oWarrior)
    _check_ours(iSid)
    bHad = oWarrior.GetPerform(iSid) is not None
    if bHad:
        oWarrior.RemovePerform(iSid)
    _log.write('GFDIAG passive revoke sid=%d owner=%s had=%s' % (iSid, getattr(oWarrior, 'm_ID', '?'), bHad))
    return bHad


def passives_of(oWarrior):
    """这个对象身上本平台的被动：{号: (等级, 是否生效)}。"""
    oWarrior = _ctx.raw_of(oWarrior)
    out = {}
    for iSid in sorted(g_Specs):
        try:
            oPf = oWarrior.GetPerform(iSid)
        except Exception:
            oPf = None
        if oPf is not None:
            out[iSid] = (getattr(oPf, 'm_Level', 1), bool(getattr(oPf, 'm_Enable', 0)))
    return out


def inspect_passive(iSid):
    oMod = _perform.game('cl_perform').g_PerformModule.get(iSid)
    dInfo = {'found': oMod is not None, 'ours': bool(oMod is not None and getattr(oMod, _perform.KIND, None) == KIND)}
    if oMod is None:
        return dInfo
    oCls = oMod.CPerform
    spec = g_Specs.get(iSid) or {}
    dInfo.update({'module': oMod.__name__, 'name': oCls.m_Name, 'max_level': oCls.m_MaxLevel, 'die_disable': oCls.m_DieDisable,
                  'events': [h['event'] for h in spec.get('handlers', [])], 'groups': len(oCls.m_CBFuncAction),
                  'timers': [t['seconds'] for t in spec.get('timers', [])], 'attrs': [a['attr'] for a in spec.get('attrs', [])],
                  'heroes': heroes_with(iSid)})
    return dInfo
