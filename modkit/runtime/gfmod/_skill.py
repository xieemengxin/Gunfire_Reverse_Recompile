# @skill：从零生成的主动技能（不克隆任何原版技能）。
# 逻辑层：按声明生成一个技能模块 gfmods_gen.skill.p<sid>（CPerform 基于 cl_perform.commonative，非生涯类型 PF_TYPE_COMMON，
# 客户端不会为它建任何原版输入对象），节点类基于引擎的通用节点原语（WinkPosCartoon / DirectPosCartoon / TimerCartoon），
# 节点号与创建次序由声明顺序决定（见 _skillspec.node_id）；登记进 g_PerformModule / g_PerformPath / sys.modules。
# 客户端（加载器）按 client.json 里同一份节点图建同号节点、做表现、负责按键与技能栏。
import sys
import traceback
import types

from . import _log
from . import _registry
from . import _skillspec as S
from . import _tables

SKILL_PKG = 'gfmods_gen.skill'
OURS = '_gfmod'
LOGIC_BASE = {'WinkPos': 'WinkPosCartoon', 'DirectPos': 'DirectPosCartoon', 'Timer': 'TimerCartoon'}
# 不许在技能类里覆盖的 CPerform 属性：类型、动作表由生成器决定
FIXED_ATTRS = ('m_SID', 'm_PFType', 'm_ActionInfo', 'm_HaltActionInfo', 'm_EndActionInfo', 'm_ExtPerform', 'm_Name')
SKIP_ATTRS = ('__dict__', '__weakref__', '__qualname__', '__module__', '__doc__')
CACHE_KEY = '_gfmod'
DIAG_MAX = 20

g_DiagCount = {}


def _game(name):
    import importlib
    return importlib.import_module(name)


def diag(key, text, limit=DIAG_MAX):
    n = g_DiagCount.get(key, 0)
    if n >= limit:
        return
    g_DiagCount[key] = n + 1
    _log.write('GFDIAG skill %s' % text)


# ---- 作者写声明用的节点原语（gfmod.node.WinkPos 等）----
class Primitive(object):
    _gf_kind = None


class WinkPos(Primitive):
    _gf_kind = 'WinkPos'


class DirectPos(Primitive):
    _gf_kind = 'DirectPos'


class Timer(Primitive):
    _gf_kind = 'Timer'


class JumpCrash(Primitive):      # 预留
    _gf_kind = 'JumpCrash'


class JumpAttack(Primitive):     # 预留
    _gf_kind = 'JumpAttack'


class NodeApi(object):
    """gfmod.node：既是 @attack 派生技能里"按节点号取另一个节点类"的函数 node(cls, number)，也提供 @skill 的节点原语 node.WinkPos 等。"""
    WinkPos = WinkPos
    DirectPos = DirectPos
    Timer = Timer
    JumpCrash = JumpCrash
    JumpAttack = JumpAttack

    def __call__(self, cls, number):
        from . import _apply
        return _apply.find_node(cls, number)


# ---- 声明的收集与校验（不写任何表）----
def _func_of(v):
    if isinstance(v, (classmethod, staticmethod)):
        return v.__func__, isinstance(v, staticmethod)
    if isinstance(v, types.FunctionType):
        return v, False
    return None, False


def _collect_node(sid, sName, oInner):
    sKind = oInner._gf_kind
    sWhere = 'skill %d node %s' % (sid, sName)
    if len(oInner.__bases__) != 1 or not issubclass(oInner.__bases__[0], Primitive):
        raise ValueError('%s: a node must derive from exactly one gfmod.node primitive' % sWhere)
    dParams, oCharge, oShow, dCallbacks, dHelpers = {}, None, None, {}, {}
    dSpec = S.PRIMITIVES.get(sKind, {})
    for k, v in oInner.__dict__.items():
        if k in SKIP_ATTRS or (k.startswith('__') and k.endswith('__')):
            continue
        if k == 'charge':
            oCharge = v
        elif k == 'show':
            oShow = v
        elif k in S.NODE_CALLBACKS:
            fn, bStatic = _func_of(v)
            if fn is None:
                raise ValueError('%s: %s must be a method (classmethod with (cls, skill))' % (sWhere, k))
            dCallbacks[k] = (fn, bStatic)
        elif k in dSpec:
            dParams[k] = v
        elif _func_of(v)[0] is not None or isinstance(v, property):
            dHelpers[k] = v
        else:
            raise ValueError('%s: unknown parameter %r (parameters of %s: %s)' % (sWhere, k, sKind, ', '.join(sorted(dSpec))))
    try:
        dFixed, dCharge = S.check_node(sWhere, sKind, dParams, oCharge)
        dShow = S.check_show(sWhere, oShow, S.SHOW_EVENTS_NODE)
    except S.SpecError as e:
        raise ValueError(str(e))
    return {'name': sName, 'kind': sKind, 'fixed': dFixed, 'charge': dCharge, 'show': dShow,
            'callbacks': dCallbacks, 'helpers': dHelpers}


def collect(decl):
    """把声明整理成节点表与 CPerform 属性；有问题抛 ValueError。结果存 decl['spec']。"""
    if 'spec' in decl:
        return decl['spec']
    iSID = decl['sid']
    dMeta = decl['meta']
    if isinstance(iSID, bool) or not isinstance(iSID, int) or not S.SKILL_SID_MIN <= iSID <= S.SKILL_SID_MAX:
        raise ValueError('skill sid %r out of range %d-%d' % (iSID, S.SKILL_SID_MIN, S.SKILL_SID_MAX))
    check_key('skill %d' % iSID, dMeta.get('key'))
    fCool = dMeta.get('cooldown')
    if isinstance(fCool, bool) or not isinstance(fCool, (int, float)) or not 0 < fCool <= 600:
        raise ValueError('skill %d: cooldown must be seconds in (0, 600], got %r' % (iSID, fCool))
    bHold = dMeta.get('hold', False)
    if not isinstance(bHold, bool):
        raise ValueError('skill %d: hold must be True or False' % iSID)
    fChargeTime = dMeta.get('charge_time', 1.0)
    if isinstance(fChargeTime, bool) or not isinstance(fChargeTime, (int, float)) or not 0.1 <= fChargeTime <= 10:
        raise ValueError('skill %d: charge_time must be seconds in [0.1, 10], got %r' % (iSID, fChargeTime))
    oCls = decl['cls']
    lNodes, dAttrs, dCallbacks, oShow = [], {}, {}, None
    for k, v in oCls.__dict__.items():
        if k in SKIP_ATTRS or (k.startswith('__') and k.endswith('__')):
            continue
        if isinstance(v, type):
            if not issubclass(v, Primitive):
                raise ValueError('skill %d: inner class %s must derive from a node primitive (node.WinkPos / node.DirectPos / node.Timer)' % (iSID, k))
            lNodes.append(_collect_node(iSID, k, v))
        elif k == 'show':
            oShow = v
        elif k in S.SKILL_CALLBACKS:
            fn, bStatic = _func_of(v)
            if fn is None:
                raise ValueError('skill %d: %s must be a method (classmethod with (cls, skill))' % (iSID, k))
            dCallbacks[k] = (fn, bStatic)
        elif k.startswith('m_'):
            if k in FIXED_ATTRS:
                raise ValueError('skill %d: %s is decided by @skill and cannot be set in the class body' % (iSID, k))
            dAttrs[k] = v
    if not lNodes:
        raise ValueError('skill %d: needs at least one node (an inner class deriving from node.WinkPos / node.DirectPos / node.Timer)' % iSID)
    if len(lNodes) > S.MAX_NODES:
        raise ValueError('skill %d: at most %d nodes' % (iSID, S.MAX_NODES))
    if not bHold:
        for dNode in lNodes:
            if dNode['charge']:
                raise ValueError('skill %d node %s: charge needs hold=True on @skill' % (iSID, dNode['name']))
    try:
        dShow = S.check_show('skill %d' % iSID, oShow, S.SHOW_EVENTS_SKILL)
    except S.SpecError as e:
        raise ValueError(str(e))
    oBase = dAttrs.get('m_BaseAttrData', {})
    if not isinstance(oBase, dict):
        raise ValueError('skill %d: m_BaseAttrData must be a dict' % iSID)
    decl['spec'] = {'nodes': lNodes, 'attrs': dAttrs, 'callbacks': dCallbacks, 'show': dShow,
                    'cooldown': float(fCool), 'hold': bHold, 'charge_time': float(fChargeTime)}
    return decl['spec']


def check_key(where, sKey):
    import re
    if not isinstance(sKey, str) or not re.match(S.KEY_RE, sKey) or sKey in S.KEY_RESERVED:
        raise ValueError('%s: key %r is not allowed (a letter other than %s, F1-F12, Mouse3-6, Keypad0-9, Alpha5-9)'
                         % (where, sKey, '/'.join(S.KEY_RESERVED)))


def find_decl(iSID):
    for dDecl in _registry.declarations('skill'):
        if dDecl['sid'] == iSID:
            return dDecl
    return None


# ---- 生成逻辑层模块 ----
def _cache(oSkill):
    dCache = getattr(oSkill, 'm_Cache', None)
    if not isinstance(dCache, dict):
        dCache = {}
        try:
            oSkill.m_Cache = dCache
        except Exception:
            pass
    return dCache.setdefault(CACHE_KEY, {'charge': None, 'nodes': {}})


def charge_of(oSkill):
    """这次施放的蓄力比例（0..1）；客户端随节点数据报上来，没有则为 0。"""
    oVal = _cache(oSkill).get('charge')
    return 0.0 if oVal is None else oVal


def _read_charge(oSkill, dCartoon):
    dState = _cache(oSkill)
    try:
        dClient = getattr(oSkill, 'm_NetReceive', {}).get(dCartoon.get('ID'), {})
        dDict = dClient.get('Dict') or {}
        if S.CHARGE_KEY in dDict:
            dState['charge'] = S.charge_from_wire(dDict[S.CHARGE_KEY])
    except Exception:
        pass
    return charge_of(oSkill)


def _logic_args(sKind, dVals):
    D = _game('cl_commondefines')
    iTarget = D.OBJ_ENEMY if dVals.get('target') == 'enemy' else D.OBJ_ALL
    if sKind == 'WinkPos':
        lArgs = [dVals['radius']] if dVals['shape'] == 'sphere' else []
        iShape = D.ATT_SHAPE_SPHERE if dVals['shape'] == 'sphere' else D.ATT_SHAPE_LINE
        return (0, dVals['speed'], lArgs, []), {'dashshape': iShape, 'acceleration': dVals['acceleration'], 'decrease': dVals['decrease'],
                                                 'targettype': iTarget, 'hitOver': dVals['hit_over'], 'bWaitOverTime': False,
                                                 'upSpeed': dVals['up_speed']}
    if sKind == 'DirectPos':
        return ([dVals['radius']],), {'attshape': D.ATT_SHAPE_SPHERE, 'targettype': iTarget, 'pierceStatic': dVals['pierce_static'],
                                      'explosion': False, 'multipleExplode': False}
    return (int(round(dVals['time'] * 100)), dVals['times']), {}


def _call_author(iSID, sNode, sWhat, oEntry, oCls, oSkill):
    if oEntry is None:
        return None
    fn, bStatic = oEntry
    try:
        return fn(oSkill) if bStatic else fn(oCls, oSkill)
    except Exception:
        _log.write('GFDIAG skill logic-error sid=%d node=%s callback=%s\n%s' % (iSID, sNode, sWhat, traceback.format_exc()))
        return None


def _make_node_class(iSID, iIndex, dNode, sModName):
    oBase = getattr(_game('cl_perform.cartoon.defines'), LOGIC_BASE[dNode['kind']])
    dCb = dNode['callbacks']
    sNode = dNode['name']

    def InitSuccess(cls, oSkill, index, dCartoon):
        try:
            fCharge = _read_charge(oSkill, dCartoon)
            dVals = S.node_values(cls._gf_fixed, cls._gf_charge, fCharge)
            _cache(oSkill)['nodes'][cls.m_SID] = dVals
            iCheck = getattr(oSkill, 'm_CheckType', 0)
            diag('init-%d-%d' % (iSID, cls.m_SID), 'logic InitSuccess sid=%d node=%d kind=%s check=%s charge=%.3f'
                 % (iSID, cls.m_SID, cls._gf_kind, iCheck, fCharge))
            tArgs, dKw = _logic_args(cls._gf_kind, dVals)
            if iCheck & _game('cl_commondefines').CRT_CHECK_CLIENT:
                cls.EnableShow(oSkill, *tArgs, **dKw)
            elif cls._gf_kind == 'Timer':
                cls.EnableCtrl(oSkill, *tArgs, **dKw)
            else:
                # 玩家施放的技能都是客户端校验；没有客户端数据说明不是从客户端发起的，节点没法独自运行
                _log.write('GFDIAG skill logic-no-client sid=%d node=%d: server-checked cast is not supported, halting' % (iSID, cls.m_SID))
                oSkill.Halt('gfmod-no-client')
        except Exception:
            _log.write('GFDIAG skill logic-error sid=%d node=%d InitSuccess\n%s' % (iSID, cls.m_SID, traceback.format_exc()))
            try:
                oSkill.Halt('gfmod-error')
            except Exception:
                pass

    def Hit(cls, oSkill):
        diag('hit-%d-%d' % (iSID, cls.m_SID), 'logic Hit sid=%d node=%d victim=%s'
             % (iSID, cls.m_SID, getattr(oSkill, 'm_Update', {}).get('CurVID')))
        _call_author(iSID, sNode, 'Hit', dCb.get('Hit'), cls, oSkill)

    def Trigger(cls, oSkill):
        diag('trigger-%d-%d' % (iSID, cls.m_SID), 'logic Trigger sid=%d node=%d' % (iSID, cls.m_SID))
        _call_author(iSID, sNode, 'Trigger', dCb.get('Trigger'), cls, oSkill)

    def Active(cls, oSkill):
        _call_author(iSID, sNode, 'Active', dCb.get('Active'), cls, oSkill)

    def End(cls, oSkill):
        diag('end-%d-%d' % (iSID, cls.m_SID), 'logic End sid=%d node=%d' % (iSID, cls.m_SID))
        _call_author(iSID, sNode, 'End', dCb.get('End'), cls, oSkill)
        oNext = cls._gf_next
        if oNext is not None and not getattr(oSkill, 'm_HaltRS', None):
            oNext.Init(oSkill, {}, 1, 0)       # 下一个节点在上一个结束时建（客户端同样在 m_EndAct 里建）

    def param(cls, oSkill, sName):
        dVals = _cache(oSkill)['nodes'].get(cls.m_SID)
        if dVals is None:
            dVals = S.node_values(cls._gf_fixed, cls._gf_charge, charge_of(oSkill))
        return dVals[sName]

    def charge(cls, oSkill):
        return charge_of(oSkill)

    dBody = dict(dNode['helpers'])
    dBody.update({
        '__module__': sModName,
        'm_SID': iIndex,
        '_gf_kind': dNode['kind'],
        '_gf_name': sNode,
        '_gf_fixed': dict(dNode['fixed']),
        '_gf_charge': dict(dNode['charge']),
        '_gf_next': None,
        'InitSuccess': classmethod(InitSuccess),
        'Hit': classmethod(Hit),
        'Trigger': classmethod(Trigger),
        'Active': classmethod(Active),
        'End': classmethod(End),
        'param': classmethod(param),
        'charge': classmethod(charge),
    })
    return type('CCartoon%d' % iIndex, (oBase,), dBody)


def build(decl):
    if 'built' in decl:
        return decl['built']
    dSpec = collect(decl)
    iSID = decl['sid']
    check_free(iSID)
    sModName = '%s.p%d' % (SKILL_PKG, iSID)
    oMod = types.ModuleType(sModName)
    lClasses = []
    for i, dNode in enumerate(dSpec['nodes']):
        oNode = _make_node_class(iSID, i, dNode, sModName)
        lClasses.append(oNode)
        setattr(oMod, 'CCartoon%d' % i, oNode)
    for i in range(len(lClasses) - 1):
        lClasses[i]._gf_next = lClasses[i + 1]
    oAuthor = decl['cls']
    dCb = dSpec['callbacks']
    oRoot = lClasses[0]

    def Action(oSkill):
        diag('action-%d' % iSID, 'logic Action sid=%d' % iSID)
        _call_author(iSID, '-', 'Start', dCb.get('Start'), oAuthor, oSkill)
        oRoot.Init(oSkill, {}, 1, 0)

    def End(oSkill):
        diag('skill-end-%d' % iSID, 'logic skill-end sid=%d' % iSID)
        _call_author(iSID, '-', 'End', dCb.get('End'), oAuthor, oSkill)

    def Halt(oSkill):
        diag('skill-halt-%d' % iSID, 'logic skill-halt sid=%d' % iSID)
        _call_author(iSID, '-', 'Halt', dCb.get('Halt'), oAuthor, oSkill)

    def GetSkillCacheIndex():
        return []

    oMod.Action, oMod.End, oMod.Halt, oMod.GetSkillCacheIndex = Action, End, Halt, GetSkillCacheIndex
    D = _game('cl_commondefines')
    oPerformBase = _game('cl_perform.commonative').CPerform
    dAttrs = dict(dSpec['attrs'])
    dBaseAttr = {'ColdTime': int(round(dSpec['cooldown'] * 100)), 'MaxCover': 1, 'UseInterval': 0, 'MinUseEnergy': 0}
    dBaseAttr.update(dAttrs.pop('m_BaseAttrData', {}))
    dExtSyn = dict(getattr(oPerformBase, 'm_ExtSynAttr', {}) or {})
    dExtSyn.update(dAttrs.pop('m_ExtSynAttr', {}) or {})
    dExtSyn.update({'ColdTime': 1, 'MaxCover': 1})      # 非生涯类型默认只同步 SID / Enable；冷却数值要客户端也有
    from . import _apply
    dBody = {
        '__module__': sModName,
        'm_SID': iSID,
        'm_Name': _apply._pick_name(decl['meta'].get('name')) or ('skill%d' % iSID),
        'm_ExtPerform': (),
        'm_ActionInfo': {1: Action},
        'm_HaltActionInfo': {1: Halt},
        'm_EndActionInfo': {1: End},
        'm_BaseAttrData': dBaseAttr,
        'm_ForbidRule': S.DEFAULT_FORBID_RULE,
        'm_CheckForbid': getattr(D, 'FORBID_USECAREERPF', S.DEFAULT_CHECK_FORBID),
        'm_PassRule': {},
        'm_ExtSynAttr': dExtSyn,
    }
    dBody.update(dAttrs)
    oMod.CPerform = type('CPerform', (oPerformBase,), dBody)
    setattr(oMod, OURS, True)
    decl['built'] = oMod
    return oMod


def check_free(iSID):
    oPerform = _game('cl_perform')
    oMod = oPerform.g_PerformModule.get(iSID)
    if oMod is not None and not getattr(oMod, OURS, False):
        raise ValueError('skill sid %d is already used by the game' % iSID)
    from . import _apply
    sPkg = _game('cl_perform.load').g_PerformPath.get(iSID)
    if sPkg is not None and sPkg not in (SKILL_PKG, _apply.ATTACK_PKG):
        raise ValueError('skill sid %d is already used by the game' % iSID)
    if _apply._platform().GetPerformPath(iSID):
        raise ValueError('skill sid %d is already used by the game' % iSID)


def prepare(decls):
    # 全部 @skill 先校验并建好模块（不写表）；与 @attack 共用技能号：两边不能重号
    lAttack = set(d['sid'] for d in decls if d['kind'] == 'attack')
    for dDecl in decls:
        if dDecl['kind'] != 'skill':
            continue
        if dDecl['sid'] in lAttack:
            raise ValueError('skill sid %d is also declared by @attack' % dDecl['sid'])
        build(dDecl)


def apply_skill(decl):
    from . import _apply
    oMod = build(decl)
    iSID = decl['sid']
    _apply._ensure_pkg('gfmods_gen')
    _apply._ensure_pkg(SKILL_PKG)
    sys.modules[oMod.__name__] = oMod
    setattr(sys.modules[SKILL_PKG], 'p%d' % iSID, oMod)
    _tables.set_item(_game('cl_perform'), 'g_PerformModule', iSID, oMod)
    _tables.set_item(_game('cl_perform.load'), 'g_PerformPath', iSID, SKILL_PKG)
    diag('register-%d' % iSID, 'logic register sid=%d module=%s nodes=%s' % (
        iSID, oMod.__name__, ','.join('%d:%s' % (c.m_SID, c._gf_kind) for c in node_classes(oMod))), 3)


def node_classes(oMod):
    lOut = []
    i = 0
    while hasattr(oMod, 'CCartoon%d' % i):
        lOut.append(getattr(oMod, 'CCartoon%d' % i))
        i += 1
    return lOut


def inspect_skill(sid):
    oCls = _game('cl_perform').GetPerformModule(sid)
    dInfo = {'found': oCls is not None}
    if oCls is None:
        return dInfo
    oMod = _game('cl_perform').g_PerformModule[sid]
    dInfo['module'] = oMod.__name__
    dInfo['name'] = oCls.m_Name
    dInfo['pf_type'] = getattr(oCls, 'm_PFType', None)
    dInfo['cold_time'] = oCls.m_BaseAttrData.get('ColdTime')
    dInfo['nodes'] = [{'sid': c.m_SID, 'id': S.node_id(c.m_SID), 'kind': c._gf_kind, 'name': c._gf_name} for c in node_classes(oMod)]
    return dInfo
