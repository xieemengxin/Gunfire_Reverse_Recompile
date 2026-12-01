# @skill：从零生成的主动技能（不克隆任何原版技能）。
# 逻辑层：按声明生成一个技能模块 gfmods_gen.skill.p<sid>（CPerform 基于 cl_perform.commonative，非生涯类型 PF_TYPE_COMMON，
# 客户端不会为它建任何原版输入对象），节点类基于引擎的通用节点原语（WinkPosCartoon / DirectPosCartoon / TimerCartoon），
# 节点号与创建次序由声明顺序决定（见 _skillspec.node_id）；登记进 g_PerformModule / g_PerformPath / sys.modules。
# 客户端（加载器）按 client.json 里同一份节点图建同号节点、做表现、负责按键与技能栏。
# 武器技能（kind = shoot / charge / continuous，docs/weapon_fire.md）：CPerform 改用 cl_perform.attack 的 CPerform / CChargePerform / CContinuousPerform，
# 由原版射击方式类按武器槽的 HitSkillType 驱动（不绑键、不参与 @skill 之间的阻塞）；节点参数可绑定武器属性（W）、可按弹丸数分链（per_trajectory）。
# 怪物技能（host = monster，docs/skill_from_scratch.md「怪物技能」）：CPerform 基于 cl_perform.monsterpf（PF_TYPE_MONSTERACT），由怪物 AI 施放、服务器校验，
# 节点在 InitSuccess 里直接 EnableCtrl（-> 原语的 InitTraceServer），位置按节点的 at / toward / offset 取。
import sys
import traceback
import types

from . import _log
from . import _registry
from . import _skillspec as S
from . import _tables

SKILL_PKG = 'gfmods_gen.skill'
OURS = '_gfmod'
LOGIC_BASE = {'WinkPos': 'WinkPosCartoon', 'DirectPos': 'DirectPosCartoon', 'Timer': 'TimerCartoon', 'RayCast': 'RayCastCartoon',
              'JumpCrash': 'JumpCrashCartoon', 'JumpAttack': 'JumpAttackCartoon', 'Projectile': 'ThrowByPowerCartoon',
              'Charge': 'ChargeCartoon', 'Beam': 'CastingRayCartoon', 'MonsterDash': 'MonsterDashCartoon',
              'Custom': 'TimerCartoon'}        # node.Custom：载体是 Timer（两层同号同时长），C# 插件驱动客户端（_csharp.py）
# 不许在技能类里覆盖的 CPerform 属性：类型、动作表由生成器决定
FIXED_ATTRS = ('m_SID', 'm_PFType', 'm_ActionInfo', 'm_HaltActionInfo', 'm_EndActionInfo', 'm_ExtPerform', 'm_Name')
SKIP_ATTRS = ('__dict__', '__weakref__', '__qualname__', '__module__', '__doc__')
CACHE_KEY = '_gfmod'
JUMPATTACK_FINAL = S.JUMPATTACK_FINAL     # JumpAttack 的 finalSpeed：两层取同一个值；逻辑层把它当 UpSpeed（非零 -> 冲刺检查不限时长）
RAY_SPEED = S.RAY_HITSCAN     # 射线缺省速度（客户端用命中扫描 CRT_EXTCHECK_ONE_DISTANCE，一帧打完；两层取同一个值）
PROJECTILE_G = S.GAME_GRAVITY  # Projectile 的 gravity 换成逻辑层 vAccelerate 时用的场景重力：cl_only.GAME_GRAVITY = -18（原版 p7138 直飞写 (0, 18, 0)）；
                               # 英雄技能（客户端校验）逻辑层不模拟弹道、只记下，怪物技能（服务器校验）的刚体弹按它飞
DIAG_MAX = 20

g_DiagCount = {}
g_ModeHooks = {'enter': {}, 'required': {}}    # 由 _mode.prepare 填：enter 技能 -> 形态；技能 -> 只能在哪些形态内放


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


class RayCast(Primitive):
    _gf_kind = 'RayCast'


class JumpCrash(Primitive):
    _gf_kind = 'JumpCrash'


class JumpAttack(Primitive):
    _gf_kind = 'JumpAttack'


class Projectile(Primitive):
    _gf_kind = 'Projectile'


class Charge(Primitive):
    _gf_kind = 'Charge'


class Beam(Primitive):
    _gf_kind = 'Beam'


class PowerJump(Primitive):      # 预留
    _gf_kind = 'PowerJump'


class EventTrigger(Primitive):   # 预留
    _gf_kind = 'EventTrigger'


class MonsterDash(Primitive):    # 怪物冲锋（只用于 @skill(host="monster")）
    _gf_kind = 'MonsterDash'


class Custom(Primitive):         # mod 的 C# 插件实现的节点：node.Custom("名字", **参数) 返回它的子类（docs/csharp_plugins.md）
    _gf_kind = 'Custom'
    _gf_custom = None
    _gf_args = None


def custom_node(name, **args):
    """node.Custom("名字", **参数)：节点类继承它的返回值，class Orbit(node.Custom("orbit_shot", turns=2)): time = 2.5 …
    名字是 mod.json csharp.nodes 里登记、C# 插件 ctx.Nodes.Register 注册的；参数（JSON 字面量）两层同一份：客户端 INodeContext.Arg，逻辑层 cls.args(skill)。"""
    return type('Custom_%s' % (name,), (Custom,), {'_gf_custom': name, '_gf_args': dict(args)})


class NodeApi(object):
    """gfmod.node：@skill 的节点原语 node.WinkPos 等。"""
    WinkPos = WinkPos
    DirectPos = DirectPos
    Timer = Timer
    RayCast = RayCast
    JumpCrash = JumpCrash
    JumpAttack = JumpAttack
    Projectile = Projectile
    Charge = Charge
    Beam = Beam
    PowerJump = PowerJump
    EventTrigger = EventTrigger
    MonsterDash = MonsterDash
    Custom = staticmethod(custom_node)


class W(object):
    """gfmod.W("属性", scale=1, add=0, default=None)：武器技能的节点参数绑定到武器属性（逻辑层 skill.m_Cache，客户端 GetSkillItemAttr）。
    取值 = 属性 × scale + add，夹到参数范围；铭刻 / 秘卷改了武器属性，这个参数跟着变。觉醒修正在它之后再乘（同一条"基础值 -> 修正"）。"""

    def __init__(self, attr, scale=1.0, add=0.0, default=None):
        self._gf_w = {'w': attr, 'scale': scale, 'add': add}
        if default is not None:
            self._gf_w['default'] = default

    def __repr__(self):
        return 'W(%r)' % (self._gf_w,)


# ---- 声明的收集与校验（不写任何表）----
def _func_of(v):
    if isinstance(v, (classmethod, staticmethod)):
        return v.__func__, isinstance(v, staticmethod)
    if isinstance(v, types.FunctionType):
        return v, False
    return None, False


def _collect_node(sid, sName, oInner, sHost='hero', sSkillKind='active'):
    sKind = oInner._gf_kind
    sWhere = 'skill %d node %s' % (sid, sName)
    if len(oInner.__bases__) != 1 or not issubclass(oInner.__bases__[0], Primitive):
        raise ValueError('%s: a node must derive from exactly one gfmod.node primitive' % sWhere)
    dParams, oCharge, oShow, dCallbacks, dHelpers = {}, None, None, {}, {}
    try:
        dSpec = dict.fromkeys(S.node_param_names(sKind, sHost, sWhere))
    except S.SpecError as e:
        raise ValueError(str(e))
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
        dFixed, dCharge = S.check_node(sWhere, sKind, dParams, oCharge, sHost)
        dShow = S.check_show(sWhere, oShow, S.SHOW_EVENTS_NODE, sHost, sKind, sSkillKind)
        sCustom, dArgs = S.check_custom(sWhere, oInner._gf_custom, oInner._gf_args) if sKind == 'Custom' else (None, None)
    except S.SpecError as e:
        raise ValueError(str(e))
    if sKind != 'Custom' and 'CustomEvent' in dCallbacks:
        raise ValueError('%s: CustomEvent is only for node.Custom(...) nodes' % sWhere)
    return {'name': sName, 'kind': sKind, 'fixed': dFixed, 'charge': dCharge, 'show': dShow,
            'callbacks': dCallbacks, 'helpers': dHelpers, 'custom': sCustom, 'args': dArgs}


def collect(decl):
    """把声明整理成节点表与 CPerform 属性；有问题抛 ValueError。结果存 decl['spec']。"""
    if 'spec' in decl:
        return decl['spec']
    iSID = decl['sid']
    dMeta = decl['meta']
    try:
        sHost = S.check_host('skill %r' % (iSID,), dMeta.get('host', 'hero'))
    except S.SpecError as e:
        raise ValueError(str(e))
    bMonster = sHost == 'monster'
    iLo, iHi = (S.MONSTER_SKILL_SID_MIN, S.MONSTER_SKILL_SID_MAX) if bMonster else (S.SKILL_SID_MIN, S.SKILL_SID_MAX)
    if isinstance(iSID, bool) or not isinstance(iSID, int) or not iLo <= iSID <= iHi:
        raise ValueError('skill sid %r out of range %d-%d%s' % (iSID, iLo, iHi, ' (host="monster")' if bMonster else ''))
    if dMeta.get('name') is None:
        raise ValueError('skill %d: name is required' % iSID)
    try:
        dHostMeta = S.check_skill_host_meta('skill %d' % iSID, sHost, dMeta)
    except S.SpecError as e:
        raise ValueError(str(e))
    try:
        sKind = S.check_kind('skill %d' % iSID, dMeta.get('kind', 'active'))
    except S.SpecError as e:
        raise ValueError(str(e))
    bWeapon = sKind in S.WEAPON_KINDS
    try:
        S.check_category('skill %d' % iSID, dMeta.get('category', 'skill'), sKind)
    except S.SpecError as e:
        raise ValueError(str(e))
    if dMeta.get('key') is not None:
        check_key('skill %d' % iSID, dMeta.get('key'))
    fCool = dMeta.get('cooldown')
    if bWeapon and fCool is None:
        fCool = 0.01          # 武器技能没有自己的冷却（射速由武器 AttSpeed 与原版射击方式类决定）；下面的校验不适用
    elif isinstance(fCool, bool) or not isinstance(fCool, (int, float)) or not 0 < fCool <= 600:
        raise ValueError('skill %d: cooldown must be seconds in (0, 600], got %r' % (iSID, fCool))
    bHold = dMeta.get('hold', False)
    if not isinstance(bHold, bool):
        raise ValueError('skill %d: hold must be True or False' % iSID)
    iCharges = dMeta.get('charges', 1)
    if isinstance(iCharges, bool) or not isinstance(iCharges, int) or not 1 <= iCharges <= 20:
        raise ValueError('skill %d: charges must be an integer in [1, 20], got %r' % (iSID, iCharges))
    fInterval = dMeta.get('interval', 0.0)
    if isinstance(fInterval, bool) or not isinstance(fInterval, (int, float)) or not 0 <= fInterval <= 10:
        raise ValueError('skill %d: interval must be seconds in [0, 10], got %r' % (iSID, fInterval))
    from . import _resource
    dCost = _resource.check_cost('skill %d' % iSID, dMeta.get('cost'))
    fChargeTime = dMeta.get('charge_time', 1.0)
    if isinstance(fChargeTime, bool) or not isinstance(fChargeTime, (int, float)) or not 0.1 <= fChargeTime <= 10:
        raise ValueError('skill %d: charge_time must be seconds in [0.1, 10], got %r' % (iSID, fChargeTime))
    oCls = decl['cls']
    lNodes, dAttrs, dCallbacks, oShow, bPerTraj = [], {}, {}, None, False
    for k, v in oCls.__dict__.items():
        if k in SKIP_ATTRS or (k.startswith('__') and k.endswith('__')):
            continue
        if k == 'per_trajectory':
            bPerTraj = v
            continue
        if isinstance(v, type):
            if not issubclass(v, Primitive):
                raise ValueError('skill %d: inner class %s must derive from a node primitive (node.WinkPos / node.DirectPos / node.Timer)' % (iSID, k))
            lNodes.append(_collect_node(iSID, k, v, sHost, sKind))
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
    if lNodes[0]['fixed'].get('when') == 'after_hit':
        raise ValueError('skill %d: the first node cannot use when="after_hit"' % iSID)
    if lNodes[0]['fixed'].get('center') == 'prev_end':
        raise ValueError('skill %d: the first node cannot use center="prev_end"' % iSID)
    try:
        dAim = S.check_aim('skill %d' % iSID, dMeta.get('aim'))
        fBlock, lCancelBy = S.check_blocking('skill %d' % iSID, dMeta.get('blocking', True), dMeta.get('cancel_by'))
        fMoveScale = S.check_move_scale('skill %d' % iSID, dMeta.get('hold_move_scale', 1.0))
        bBounds = S.check_bounds_check('skill %d' % iSID, dMeta.get('bounds_check', False))
        dGauges = S.check_gauges('skill %d' % iSID, dMeta.get('gauges'))
        fTimeout = S.check_timeout('skill %d' % iSID, dMeta.get('timeout', 'auto'))
        sHoldEx = S.check_hold_exclusive('skill %d' % iSID, dMeta.get('hold_exclusive', 'refuse'), bool(bHold) or dAim is not None)
    except S.SpecError as e:
        raise ValueError(str(e))
    for i, dNode in enumerate(lNodes):
        if dNode['kind'] == 'JumpAttack' and dNode['fixed'].get('toward') == 'mark' and dAim is None and \
                not any(d['kind'] == 'Timer' and d['fixed'].get('mark', 0) > 0 for d in lNodes[:i]):
            raise ValueError('skill %d: node %s uses toward="mark" but the skill has no aim= and no earlier Timer node has mark > 0' % (iSID, dNode['name']))
    lPlain = [(d['name'], d['kind'], d['fixed'], d['charge']) for d in lNodes]
    try:
        if bWeapon:
            dMetaW = dict(dMeta)
            if dMetaW.get('cooldown') is None:
                dMetaW.pop('cooldown', None)
            S.check_weapon_skill('skill %d' % iSID, sKind, dMetaW, lPlain, bPerTraj)
        else:
            S.check_active_nodes('skill %d' % iSID, lPlain)
            if bPerTraj is not False:
                raise S.SpecError('skill %d: per_trajectory 只用于武器技能（kind="shoot" / "charge"）' % iSID)
    except S.SpecError as e:
        raise ValueError(str(e))
    if not bHold and not bWeapon:
        for dNode in lNodes:
            if dNode['charge']:
                raise ValueError('skill %d node %s: charge needs hold=True on @skill' % (iSID, dNode['name']))
    try:
        dShow = S.check_show('skill %d' % iSID, oShow, S.SHOW_EVENTS_SKILL, sHost, None, sKind)
        S.check_hold_show('skill %d' % iSID, dShow, bool(bHold) or dAim is not None, sHost)
        iRepeat = S.check_monster_nodes('skill %d' % iSID, [(d['name'], d['kind'], d['fixed']) for d in lNodes],
                                        dHostMeta['repeat_from']) if bMonster else None
        fMaxTime = S.skill_max_seconds(iSID, lPlain, dHostMeta['backswing'])      # 不含觉醒修正；含修正的见 max_time_of
        S.check_max_time('skill %d' % iSID, fMaxTime, fTimeout)
    except S.SpecError as e:
        raise ValueError(str(e))
    oBase = dAttrs.get('m_BaseAttrData', {})
    if not isinstance(oBase, dict):
        raise ValueError('skill %d: m_BaseAttrData must be a dict' % iSID)
    decl['spec'] = {'nodes': lNodes, 'attrs': dAttrs, 'callbacks': dCallbacks, 'show': dShow,
                    'cooldown': float(fCool), 'hold': bHold, 'charge_time': float(fChargeTime),
                    'charges': iCharges, 'interval': float(fInterval), 'cost': dCost, 'aim': dAim,
                    'blocking': fBlock, 'cancel_by': lCancelBy, 'hold_move_scale': fMoveScale,
                    'kind': sKind, 'per_trajectory': bool(bPerTraj),
                    'host': sHost, 'range': dHostMeta['range'], 'interruptible': dHostMeta['interruptible'],
                    'backswing': dHostMeta['backswing'], 'repeat_from': dHostMeta['repeat_from'], 'repeat_index': iRepeat,
                    'bounds_check': bBounds, 'gauges': dGauges or {},
                    'timeout': fTimeout, 'max_time': fMaxTime, 'hold_exclusive': sHoldEx}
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
    return dCache.setdefault(CACHE_KEY, {'charge': None, 'nodes': {}, 'hits': {}, 'geo': {}, 'dir': None, 'chain_hits': {}})


def hero_height(oSkill):
    """施放者离地高度（米）与脚下坐标：从脚下往上 GROUND_PROBE_UP 处竖直向下找地面（cl_action.GetGroundPos：Scene_GroundDistance，
    PXMASK_GROUNDBLK，最远 25 米，ac_pfative.py:7836），找不到按最远算（_skillspec.height_from_probe；客户端 ClientGauges 同一量法）。"""
    oHero = _hero_obj(oSkill)
    if oHero is None:
        return 0.0, None
    vPos = tuple(oHero.GetPos())
    vGround = _game('cl_action').GetGroundPos(oSkill, vPos)
    return S.height_from_probe(vPos[1] + S.GROUND_PROBE_UP - vGround[1]), vPos


def gauge_input(oSkill, sFrom):
    """仪表量的输入：height = 技能放出那一刻（Action，作者的 Start 之前）量下的离地高度（没量过——比如测试里直接调节点——就现在量）；charge = 蓄力比例。"""
    if sFrom == 'charge':
        return charge_of(oSkill)
    dIn = _cache(oSkill).setdefault('gauge_in', {})
    if sFrom not in dIn:
        dIn[sFrom] = hero_height(oSkill)[0]
    return dIn[sFrom]


def gauge(oSkill, sName, iSID=None):
    """技能的仪表量（@skill(gauges=)）在这次施放的值：输入按声明的曲线插值（两端封顶 / 保底）。客户端准星按同一条曲线显示。"""
    if iSID is None:
        iSID = (getattr(oSkill, 'm_Base', None) or {}).get('pfid')
    dDecl = find_decl(iSID)
    dGauges = ((dDecl or {}).get('spec') or {}).get('gauges') or {}
    if sName not in dGauges:
        raise ValueError('skill %r has no gauge %r (declared: %s)' % (iSID, sName, ', '.join(sorted(dGauges)) or 'none'))
    dG = dGauges[sName]
    x = gauge_input(oSkill, dG['from'])
    v = S.curve_value(dG['curve'], x)
    diag('gauge-%s-%s' % (iSID, sName), 'logic gauge sid=%s name=%s from=%s input=%.2f value=%.3f' % (iSID, sName, dG['from'], x, v), 40)
    return v


def _snapshot_gauges(oSkill, iSID, dGauges):
    """技能放出时（Action 开头）量下 height 输入：整次施放都用这个值（扑向落点、落地时人已在地面上）。"""
    if not any(g['from'] == 'height' for g in dGauges.values()):
        return
    try:
        fH, vPos = hero_height(oSkill)
    except Exception:
        _log.write('GFDIAG skill logic gauge-error sid=%d\n%s' % (iSID, traceback.format_exc()))
        return
    _cache(oSkill).setdefault('gauge_in', {})['height'] = fH
    diag('gauge-in-%d' % iSID, 'logic gauge-input sid=%d height=%.2f pos=%s values=%s' % (
        iSID, fH, None if vPos is None else '(%.1f, %.1f, %.1f)' % vPos,
        ' '.join('%s=%.3f' % (k, S.curve_value(g['curve'], fH)) for k, g in sorted(dGauges.items()) if g['from'] == 'height')), 200)


def charge_of(oSkill):
    """这次施放的蓄力比例（0..1）；客户端随节点数据报上来，没有则为 0。"""
    oVal = _cache(oSkill).get('charge')
    return 0.0 if oVal is None else oVal


def _read_charge(oSkill, dCartoon):
    dState = _cache(oSkill)
    if dState.get('charge_from') == 'node':
        return charge_of(oSkill)        # kind="charge"：Charge 节点结束时逻辑层自己按蓄力等级定下的比例（客户端报的是同一个量化值）
    try:
        dClient = getattr(oSkill, 'm_NetReceive', {}).get(dCartoon.get('ID'), {})
        dDict = dClient.get('Dict') or {}
        if S.CHARGE_KEY in dDict:
            dState['charge'] = S.charge_from_wire(dDict[S.CHARGE_KEY])
    except Exception:
        pass
    return charge_of(oSkill)


# 游戏各节点的 InitTraceClient 直接下标取的客户端节点数据键（cl_perform/cartoon/crt_*.py）；缺了会 KeyError
CLIENT_KEYS = {'WinkPos': ('End',), 'DirectPos': ('Start', 'End'), 'RayCast': ('Start', 'End'), 'JumpAttack': ('Direction',),
               'Projectile': ('Start', 'SpeedVector'), 'Beam': ('Start',)}


def missing_client_keys(oSkill, sKind, iNodeID):
    """客户端节点数据里缺的键（节点号整个不在时 = 全部）；不需要客户端数据的节点（Timer、JumpCrash）返回 []。"""
    tNeed = CLIENT_KEYS.get(sKind, ())
    if not tNeed:
        return []
    dClient = getattr(oSkill, 'm_NetReceive', {}).get(iNodeID)
    if not isinstance(dClient, dict):
        return list(tNeed)
    return [k for k in tNeed if k not in dClient]


def _read_air(oSkill, dCartoon):
    try:
        dClient = getattr(oSkill, 'm_NetReceive', {}).get(dCartoon.get('ID'), {})
        return bool((dClient.get('Dict') or {}).get(S.AIR_KEY))
    except Exception:
        return False


def _norm_flat(v):
    import math
    x, z = float(v[0]), float(v[2])
    n = math.sqrt(x * x + z * z)
    if n < 1e-6:
        return None
    return (x / n, 0.0, z / n)


def _remember_geo(oSkill, cls, dCartoon):
    # 节点的起点与水平方向（击退沿它）：WinkPos 取 攻击者位置 -> 客户端终点；DirectPos 取客户端的 Start -> End（客户端把 End 放在球心前方一米）
    try:
        dClient = getattr(oSkill, 'm_NetReceive', {}).get(dCartoon.get('ID'), {})
        vEnd = dClient.get('End')
        if cls._gf_kind == 'RayCast':
            vStart = dClient.get('Start')
        elif cls._gf_kind == 'WinkPos':
            oAttack = oSkill.GetAttack() if hasattr(oSkill, 'GetAttack') else None
            vStart = oAttack.GetPos() if oAttack is not None else None
        else:
            vStart = dClient.get('Start')
        if vStart is None or vEnd is None:
            return
        vDir = _norm_flat((vEnd[0] - vStart[0], 0, vEnd[2] - vStart[2]))
        dState = _cache(oSkill)
        dState['geo'][cls.m_SID] = (tuple(vStart), vDir)
        if cls._gf_kind == 'RayCast':
            dState.setdefault('ray', {})[cls.m_SID] = (tuple(vStart), tuple(vEnd))     # 霰弹在节点结束时用（那时节点数据可能已经不在了）
        if vDir is not None:
            dState['dir'] = vDir
    except Exception:
        pass


def _arc_skip(cls, oSkill, iVid):
    """DirectPos 的 arc / cone 形状在逻辑层的筛选（客户端按外接的扇形 / 球检测）：不算命中时返回原因，否则 None。
    arc：离中心比 inner 近的不算；cone：离中心 near 以内都算，否则要在 radius（长度）以内且在朝向的半角以内。
    霰弹（RayCast pellets > 1）：游戏自己的中心射线命中不算，只算我们逐发打的。"""
    dNow = _cache(oSkill)['nodes'].get(cls.m_SID) or cls._gf_fixed      # 这次施放的参数（含觉醒修正）
    if cls._gf_kind == 'RayCast' and dNow.get('pellets', 1) > 1 and not _cache(oSkill).get('pellet_on'):
        return 'pellet-mode(center ray ignored)'
    sShape = cls._gf_fixed.get('shape')
    if cls._gf_kind != 'DirectPos' or sShape not in ('arc', 'cone'):
        return None
    oGeo = _cache(oSkill)['geo'].get(cls.m_SID)
    if not oGeo or iVid is None:
        return None
    try:
        oVictim = oSkill.m_Game.GetObject(iVid)
        vPos = oVictim.GetPos()
    except Exception:
        return None
    vC = oGeo[0]
    fD = ((vPos[0] - vC[0]) ** 2 + (vPos[2] - vC[2]) ** 2) ** 0.5
    if sShape == 'arc':
        fInner = dNow.get('inner', 0.0)
        return 'inside-inner(%.2f<%.2f)' % (fD, fInner) if fInner > 0 and fD < fInner else None
    dVals = _cache(oSkill)['nodes'].get(cls.m_SID) or cls._gf_fixed
    vFace = oGeo[1] or (0.0, 0.0, 1.0)
    if S.cone_contains(vC, vFace, vPos, dVals.get('radius', 3.0), dVals.get('angle', 90.0), dVals.get('near', 1.5)):
        return None
    return 'outside-cone(dist=%.2f)' % fD


EYE_LIFT = 0.2       # 退路的射线起点：施放者身体中心再往上 0.2 米（lib_cartoon.CheckDataWinkPos 校验客户端数据时用的同一个参考点）


def pellet_ray(oSkill, iSID):
    """霰弹的起点 / 准星终点：InitSuccess 时记下的客户端 Start / End（游戏 RayCast.InitTraceClient 读的就是这两个键）；
    节点数据此刻还在就用它；都没有时退到施放者身体中心 + 0.2 米、朝向 GetFacing()。返回 (起点, 终点, 来源)。"""
    tRay = _cache(oSkill).get('ray', {}).get(iSID)
    if tRay:
        return tRay[0], tRay[1], 'client-init'
    dClient = getattr(oSkill, 'm_NetReceive', {}).get(S.node_id(iSID), {})
    if isinstance(dClient, dict) and dClient.get('Start') is not None and dClient.get('End') is not None:
        return tuple(dClient['Start']), tuple(dClient['End']), 'client-end'
    try:
        oAttack = oSkill.GetAttack()
        vC = oAttack.GetCenterPosition()
        vF = oAttack.GetFacing()
        vStart = (vC[0], vC[1] + EYE_LIFT, vC[2])
        return vStart, (vStart[0] + vF[0], vStart[1] + vF[1], vStart[2] + vF[2]), 'attacker-facing'
    except Exception:
        return None, None, 'none'


def pellet_scale(oSkill):
    """当前这发弹丸的伤害倍数（距离衰减；不是霰弹时 1）。"""
    return _cache(oSkill).get('pellet_scale', 1.0)


WEAPON_CRAZY_EFF = 20000     # damage="weapon" 且没有当前武器时的弱点倍率兜底（原版霰弹 1202 的值；WeaponDamage 直接下标取 m_Cache['CrazyEff']）


def deal(cls, oSkill, att=None, explosion=None):
    """按本节点声明的 damage 结算这一击（受击者 = m_Update['CurVID']），att 是游戏内部的伤害数（与 PerformDamage 的 Att 同单位）。
    damage="skill"（缺省）：cl_action.PerformDamage —— 技能伤害（ReceivePerform，DAM_TYPE_PERFORM）。
    damage="weapon"：cl_action.WeaponDamage —— 武器伤害（ReceiveAttack，DAM_TYPE_WEAPON；先发 MSG_WAR_ATTACK / MSG_WAR_ATTACKED，
      武器向的铭刻 / 秘卷 / 天赋、幸运一击、隐藏门（秘境门）的破门判定（rewardpf/p6507 监听 MSG_WAR_ATTACK 写 CanBreakHideBuild）都认它）。
      做法同原版 p9516 / p1668：这一击的 Att 换进 m_Cache['Att'] 后 WeaponDamage(skill, {'Att': 100})（PF 增益照原版加在这 100% 上），完了换回；
      霰弹的同一轮里第一发之后带 SubTrajectory=1（MSG_WAR_MAIN_ATTACK 每轮一次，与原版霰弹相同）。返回 True 表示交给了游戏。
    声明式 damage（{"kind", "base", "scale", "fallback"} / W("DPS", scale=…)）：伤害数由平台按底数算（_wdamage.amount），att 是倍率（缺省 1）。
    explosion：None 跟节点的 explosion；True / False 这一击按 / 不按"爆炸"结算（武器伤害才有区别：WeaponDamage 的 sendPFMsg）。"""
    dVals = _cache(oSkill)['nodes'].get(cls.m_SID) or cls._gf_fixed
    dSpec = S.damage_spec(dVals.get('damage'))
    if dSpec is not None:
        from . import _wdamage
        return _wdamage.deal(cls, oSkill, dSpec, att, explosion)
    if att is None:
        diag('deal-noatt-%s' % cls.m_SID, 'logic deal-error sid=%s node=%s: damage=%r needs cls.deal(skill, att)' % (cls._gf_sid, cls.m_SID, dVals.get('damage')), 3)
        return False
    iAtt = int(round(att))
    if iAtt <= 0:
        return False
    if dVals.get('damage', 'skill') != 'weapon':
        _game('cl_action').PerformDamage(oSkill, {'Att': iAtt})
        return True
    return settle_weapon(oSkill, iAtt, bExplosion=bool(explosion))


def deal_to(cls, oSkill, victim, att=None, explosion=None):
    """deal 的同一结算，打给另一个受击者（对象或 ID）：结算期间 m_Update['CurVID'] 换成它、完了换回（同 fx.knockback 撞墙 / 撞人的追加伤害）。
    用于"命中时在它周围引爆"一类效果（周围的敌人用 fx.enemies_near 取）。受击者不存在 / 已死返回 False。"""
    iVid = getattr(victim, 'm_ID', victim)
    oV = oSkill.m_Game.GetObject(iVid) if iVid is not None else None
    if oV is None or oV.IsDead():
        return False
    diag('deal-to-%s-%s' % (cls._gf_sid, cls.m_SID), 'logic deal-to sid=%s node=%s victim=%s ratio=%s explosion=%s' % (cls._gf_sid, cls.m_SID, iVid, att, explosion))
    oOld = oSkill.m_Update.get('CurVID', _MISSING)
    oSkill.m_Update['CurVID'] = iVid
    try:
        return deal(cls, oSkill, att, explosion)
    finally:
        _restore(oSkill.m_Update, 'CurVID', oOld)


_MISSING = object()


def _swap(d, sKey, oNew):
    """d[sKey] 换成 oNew，返回还原用的旧值（_MISSING 表示原来没有）。"""
    oOld = d.get(sKey, _MISSING)
    d[sKey] = oNew
    return oOld


def _restore(d, sKey, oOld):
    if oOld is _MISSING:
        d.pop(sKey, None)
    else:
        d[sKey] = oOld


def settle_weapon(oSkill, iAtt, dSource=None, bExplosion=False):
    """武器伤害结算一击（deal 的 damage="weapon" 与声明式 kind="weapon" 共用）。dSource：这一击的输出来源武器（_wdamage 的快照，带 item / elem）——
    结算期间 m_Base['Weapon'] 设成它的物品号（"来自武器"的秘卷 / 状态按它认，同原版开枪；技能本来就带着武器号时不动），
    技能缓存的 ElementType 还是缺省的普通伤害时换成它的元素（commonative 的 AttrCache 写进的是 DAM_TYPE_NORMAL，会盖掉合并进来的武器元素；
    原版 p1668 用 m_ElementType = 0 避开）——元素伤害与元素异常累积（cl_abnormalconf.py:87 按 DamType + m_Cache['DebuffProb']）随武器；完了都还原。"""
    A = _game('cl_action')
    D = _game('cl_commondefines')
    oSkill.m_Update.setdefault('CurHitArea', getattr(D, 'MONSTER_PART_UNTAGGED', 1))      # 逻辑层自己打的射线没有命中部位：不算弱点
    dCache = oSkill.m_Cache
    dCache.setdefault('CrazyEff', WEAPON_CRAZY_EFF)
    dArgs = {}
    dState = _cache(oSkill)
    if dState.get('pellet_on'):
        if dState.get('volley_main'):
            dArgs['SubTrajectory'] = 1
        dState['volley_main'] = True
    dBase = oSkill.m_Base if isinstance(getattr(oSkill, 'm_Base', None), dict) else {}
    dSource = dSource or {}
    lUndo = [(dCache, 'Att', _swap(dCache, 'Att', iAtt))]
    if dSource.get('item') and not dBase.get('Weapon'):
        lUndo.append((dBase, 'Weapon', _swap(dBase, 'Weapon', dSource['item'])))
    iNormal = getattr(D, 'DAM_TYPE_NORMAL', 2048)
    if dSource.get('elem') and dSource['elem'] != iNormal and dCache.get('ElementType', iNormal) == iNormal:
        lUndo.append((dCache, 'ElementType', _swap(dCache, 'ElementType', dSource['elem'])))
    if dState.get('pellet_on') and dCache.get('MaxReducePercent'):
        # 霰弹逐发：武器的射程衰减（CalWeaponDamage 按 GetCurStackFlyCartoon 的 Start -> CurPos 算，cl_formula.py:146-156）此刻读到的是
        # 游戏自己那条中心射线的命中点，每一发都一样，与这一发的距离无关；逐发的距离衰减由节点的 falloff 管
        lUndo.append((dCache, 'MaxReducePercent', _swap(dCache, 'MaxReducePercent', 0)))
    try:
        A.WeaponDamage(oSkill, {'Att': 100}, dArgs, sendPFMsg=bool(bExplosion))      # 爆炸（DirectPos explosion=True）再发 MSG_WAR_ATTACKPF
    finally:
        for d, sKey, oOld in reversed(lUndo):
            _restore(d, sKey, oOld)
    return True


def uses_weapon_damage(dSpec):
    """有节点按武器伤害结算或按武器输出定量：技能缓存带上主武器（m_UseCurWeapon）。"""
    return any(S.damage_uses_weapon((n.get('fixed') or {}).get('damage')) for n in dSpec.get('nodes') or [])


def damage_from_weapon(dSpec):
    """有节点按主武器的输出定量（声明式 damage 的 base = att / shot / dps）：GetMyItem 返回输出来源那把（_wdamage）。"""
    return any(S.damage_from_weapon((n.get('fixed') or {}).get('damage')) for n in dSpec.get('nodes') or [])


def _pellet_target_ok(cls, oSkill, oVictim, iVid, sTarget):
    """霰弹逐发的受击者筛选：用游戏自己的 CheckVictimState（cl_perform/cartoon/mobject.py:223：死亡 / IsNeglectAttack / CheckTargetType）——
    与原版节点同一规则：怪、可破坏物（箱子、油桶、隐藏门）都按 target 的阵营规则进来；没有这个方法时（假游戏）退回"只要怪"。"""
    D = _game('cl_commondefines')
    fn = getattr(cls, 'CheckVictimState', None)
    if fn is not None:
        try:
            iType = D.OBJ_ENEMY if sTarget == 'enemy' else D.OBJ_ALL
            return fn(oSkill, {'TargetType': iType}, iVid) == getattr(D, 'VICTIM_STATE_VALID', 0)
        except Exception:
            diag('pellet-check-error', 'logic pellets victim-check-error\n%s' % traceback.format_exc(), 3)
    return bool(getattr(oVictim, 'm_FightType', 0) & D.WARRIOR_MONSTER) and not oVictim.IsDead()


def _fire_pellets(cls, oSkill, iSID):
    """霰弹：按客户端报的起点 / 准星方向，逻辑层逐发打射线（场景挡 + 活物），命中的敌人各调一次作者的 Hit。"""
    import math
    dVals = _cache(oSkill)['nodes'].get(cls.m_SID) or cls._gf_fixed
    iN = dVals.get('pellets', 1)
    vStart, vEnd, sFrom = pellet_ray(oSkill, cls.m_SID)
    if vStart is None:
        _log.write('GFDIAG skill logic pellets-skip sid=%d node=%d reason=no-start-and-no-attacker' % (iSID, cls.m_SID))
        return
    fDist = dVals.get('distance', 60.0)
    oGame = oSkill.m_Game
    P = _game('cl_pxlayer')
    iMask = P.PXMASK_SKILLBLK | P.PXMASK_LIVEOBJ
    D = _game('cl_commondefines')
    iAttack = _hero_id(oSkill)
    dState = _cache(oSkill)
    dState['volley_main'] = False
    lVictims = []
    for vDir in S.pellet_dirs((vEnd[0] - vStart[0], vEnd[1] - vStart[1], vEnd[2] - vStart[2]), iN, dVals.get('spread', 4.5)):
        vTo = (vStart[0] + vDir[0] * fDist, vStart[1] + vDir[1] * fDist, vStart[2] + vDir[2] * fDist)
        try:
            r = oGame.Scene_RaycastSingle(oSkill.m_Base['Scene'], vStart, vTo, iMask, {'Normal': 1, 'PassID': iAttack})
        except Exception:
            _log.write('GFDIAG skill logic pellets-error sid=%d\n%s' % (iSID, traceback.format_exc()))
            return
        # 返回 (受击者 ID, 命中点, 法线)（带 'Normal': 1 时，同 crt_lightningchain / crt_branch）：-1 = 没打中；<= 0 = 先打到场景（PXMASK_SKILLBLK）被挡住；
        # 否则是活物的对象 ID（PXMASK_LIVEOBJ：玩家 / 怪 / 箱子 / 隐藏门（PXLAYER_BOX）…，PassID 排除施放者自己），再按游戏的受击者规则筛
        if not r or r[0] is None or r[0] <= 0:
            continue
        oVictim = oGame.GetObject(r[0])
        if oVictim is None or not _pellet_target_ok(cls, oSkill, oVictim, r[0], dVals.get('target', 'enemy')):
            continue
        vHit = r[1]
        fD = math.sqrt(sum((vHit[k] - vStart[k]) ** 2 for k in range(3)))
        dState['pellet_scale'] = 1.0 - (1.0 - dVals.get('falloff', 1.0)) * min(1.0, fD / max(fDist, 1e-6))
        oSkill.m_Update['CurVID'] = r[0]
        oSkill.m_Update['CurHitPos'] = vHit
        dState['pellet_on'] = True
        try:
            cls.Hit(oSkill)
        finally:
            dState['pellet_on'] = False
        lVictims.append(r[0])
    dState['pellet_scale'] = 1.0
    _log.write('GFDIAG skill logic pellets sid=%d node=%d pellets=%d from=%s start=(%.1f, %.1f, %.1f) hits=%d victims=%s'
               % (iSID, cls.m_SID, iN, sFrom, vStart[0], vStart[1], vStart[2], len(lVictims), sorted(set(lVictims))))


# ---- 技能之间的阻塞与打断（@skill(blocking=, cancel_by=)），两层同一规则 ----
g_Active = {}      # 英雄 ID -> {id(技能对象): (技能 SID, 开始帧, 技能对象)}：本平台 @skill 正在放的
# 超过技能的收尾秒数（timeout_of：@skill(timeout=) 或 max(最长时长 + 2, 20)，客户端同一个数）还没收到 End / Halt 的记录当作已失效
# （技能对象被游戏直接回收的情形）；不超时的技能（None）只按技能对象的状态判断


def max_time_of(iSID):
    """技能最长多久（秒）：与 SDK 写进 client.json 的 max_time 同一函数、同一组修正（本 mod 的 @awaken / @grade，往变长的方向全算上）。
    None = 时长由按住决定（不超时）。按技能缓存（声明在一轮里不变）。"""
    dDecl = find_decl(iSID)
    if dDecl is None:
        return S.SKILL_TIMEOUT_FLOOR
    dSpec = collect(dDecl)
    if 'max_time_mods' not in dSpec:
        from . import _awaken
        lMods = []
        for sKind, fn in (('awaken', _awaken.collect), ('grade', _awaken.collect_grade)):
            for d in _registry.declarations(sKind):
                if d.get('mod_id') != dDecl.get('mod_id'):
                    continue
                try:
                    lMods += fn(d).get('mods') or []
                except Exception:
                    continue
        dSpec['max_time_mods'] = S.skill_max_seconds(iSID, [(d['name'], d['kind'], d['fixed'], d['charge']) for d in dSpec['nodes']],
                                                     dSpec.get('backswing') or 0.0, lMods)
    return dSpec['max_time_mods']


def timeout_of(iSID):
    """两层的收尾秒数（S.skill_timeout）：None = 不超时。"""
    dDecl = find_decl(iSID)
    if dDecl is None:
        return S.SKILL_TIMEOUT_FLOOR
    return S.skill_timeout(max_time_of(iSID), collect(dDecl).get('timeout'))


def _hero_id(oSkill):
    dBase = getattr(oSkill, 'm_Base', None)
    if isinstance(dBase, dict) and dBase.get('AID') is not None:
        return dBase['AID']
    oAttack = oSkill.GetAttack() if hasattr(oSkill, 'GetAttack') else None
    return getattr(oAttack, 'm_ID', None)


def _frame(oGame):
    try:
        return oGame.GetFrameNum()
    except Exception:
        return 0


def block_window_frames(fBlock):
    """blocking 秒数 -> 帧数；-1（直到结束）返回 None。"""
    if fBlock < 0:
        return None
    from . import _fx
    return 0 if fBlock == 0 else _fx._frames(fBlock)


def blocked_by(iHero, iNewSID, iNow, dSpecOf):
    """新技能 iNewSID 此刻是否被英雄正在放的某个技能阻塞：返回 (阻塞它的 SID, 原因) 或 None。
    规则：旧技能在 blocking 窗口内、且新技能不在旧技能的 cancel_by 里 -> 阻塞；同一个充能技能自己连发不算。"""
    dMine = g_Active.get(iHero) or {}
    for iKey, (iOld, iStart, oOld) in sorted(dMine.items()):
        if _stale(oOld, iStart, iNow, iOld):
            dMine.pop(iKey, None)
            continue
        dOld = dSpecOf(iOld)
        if dOld is None:
            continue
        if iOld == iNewSID and dOld.get('charges', 1) > 1:
            continue
        if iNewSID in dOld.get('cancel_by', []):
            continue
        iWin = block_window_frames(dOld.get('blocking', -1.0))
        if iWin is None or iNow - iStart < iWin:
            return iOld, 'blocked-by sid=%d elapsed=%d window=%s' % (iOld, iNow - iStart, 'end' if iWin is None else iWin)
    return None


def _stale(oOld, iStart, iNow, iSID=None):
    from . import _fx
    if getattr(oOld, 'm_HaltRS', None) or not getattr(oOld, 'm_Base', True):
        return True
    fTimeout = timeout_of(iSID) if iSID is not None else S.SKILL_TIMEOUT_FLOOR
    return fTimeout is not None and iNow - iStart > _fx._frames(fTimeout)


def _spec_of(iSID):
    dDecl = find_decl(iSID)
    return dDecl.get('spec') if dDecl else None


def _register_active(oSkill, iSID):
    iHero = _hero_id(oSkill)
    if iHero is None:
        return
    g_Active.setdefault(iHero, {})[id(oSkill)] = (iSID, _frame(oSkill.m_Game), oSkill)


def _unregister_active(oSkill):
    iHero = _hero_id(oSkill)
    dMine = g_Active.get(iHero)
    if dMine is not None:
        dMine.pop(id(oSkill), None)
        if not dMine:
            g_Active.pop(iHero, None)


def _interrupt_others(oSkill, iSID):
    """新技能开始：英雄正在放的其它 @skill 走 Halt 收尾（客户端一般已先 Halt；这里保证逻辑层一致，不再结算旧技能后续的命中）。"""
    iHero = _hero_id(oSkill)
    for iKey, (iOld, _s, oOld) in sorted((g_Active.get(iHero) or {}).items()):
        if oOld is oSkill:
            continue
        dOld = _spec_of(iOld) or {}
        if iOld == iSID and dOld.get('charges', 1) > 1:
            continue
        _log.write('GFDIAG skill logic interrupt hero=%s old=%d by=%d' % (iHero, iOld, iSID))
        g_Active.get(iHero, {}).pop(iKey, None)
        try:
            if not getattr(oOld, 'm_HaltRS', None):
                oOld.Halt('gfmod-interrupt')
        except Exception:
            _log.write('GFDIAG skill logic interrupt-error old=%d\n%s' % (iOld, traceback.format_exc()))


def direction_of(oSkill):
    """这次施放最近一个节点的水平方向（冲刺 / 出拳的方向），没有则为 None。"""
    return _cache(oSkill).get('dir')


def _weapon_attr(oSkill, sAttr):
    """W("属性") 的取值：skill.m_Cache 里施放时的武器属性（原版 cl_action.GetWeaponAttDis / m_Cache['Pierce'] 的同一来源）。"""
    dCache = getattr(oSkill, 'm_Cache', None)
    if not isinstance(dCache, dict) or sAttr not in dCache:
        return None
    return dCache[sAttr]


def _weapon_value(cls, oSkill, sName):
    """节点回调里读这次施放的主武器输出（_wdamage.value）：Att / Trajectory / ShotDamage / ShotsPerSecond / DPS；没有可用的主武器时 None。"""
    from . import _wdamage
    return _wdamage.value(oSkill, sName, cls._gf_sid, cls._gf_weapon)


def node_values_of(cls, oSkill, fCharge):
    """节点在这次施放下的全部参数：声明值按蓄力插值、W(...) 换成武器属性，再乘上施放者觉醒的修正（客户端 SkillMath.Value + AwakenMath 同一公式）。"""
    dVals = S.resolve_w(S.node_values(cls._gf_fixed, cls._gf_charge, fCharge), lambda a: _weapon_attr(oSkill, a))
    if getattr(cls, '_gf_host', 'hero') == 'monster':
        return dVals         # 怪物技能没有觉醒修正
    try:
        from . import _awaken
        oHero = oSkill.GetAttack() if hasattr(oSkill, 'GetAttack') else None
        dVals = _awaken.adjust_node(oHero, cls._gf_sid, cls._gf_name, dVals)
    except Exception:
        _log.write('GFDIAG awaken node-adjust-error sid=%s node=%s\n%s' % (getattr(cls, '_gf_sid', '?'), cls._gf_name, traceback.format_exc()))
    return dVals


def _logic_args(sKind, dVals):
    D = _game('cl_commondefines')
    iTarget = D.OBJ_ENEMY if dVals.get('target') == 'enemy' else D.OBJ_ALL
    if sKind == 'WinkPos':
        lArgs = [dVals['radius']] if dVals['shape'] == 'sphere' else []
        iShape = D.ATT_SHAPE_SPHERE if dVals['shape'] == 'sphere' else D.ATT_SHAPE_LINE
        return (0, dVals['speed'], lArgs, []), {'dashshape': iShape, 'acceleration': dVals['acceleration'], 'decrease': dVals['decrease'],
                                                 'targettype': iTarget, 'hitOver': dVals['stop_on_hit'], 'bWaitOverTime': False,
                                                 'upSpeed': dVals['up_speed']}
    if sKind == 'DirectPos':
        if dVals.get('shape') in ('sector', 'arc'):          # arc 按扇形检测，内半径以内的受击者在 Hit 里筛掉
            lArgs, iShape = [dVals['radius'], dVals['height'], dVals['angle']], D.ATT_SHAPE_SECTOR      # 两层都是 [半径, 高度, 全角]
        else:
            lArgs, iShape = [dVals['radius']], D.ATT_SHAPE_SPHERE
        dKw = {'attshape': iShape, 'targettype': iTarget, 'pierceStatic': dVals['pierce_static'],
               'explosion': bool(dVals.get('explosion', False)), 'multipleExplode': bool(dVals.get('multiple_explode', False))}
        if dKw['multipleExplode']:
            dKw['explosionDelay'] = 10        # 原版爆炸弹（p9205 / p9512）同值；客户端 EnableCtrl 同一个数
        return (lArgs,), dKw
    if sKind == 'RayCast':
        return (dVals['pierce'], dVals['distance'], dVals.get('speed', RAY_SPEED)), {'targettype': iTarget, 'effect': 0, 'radius': dVals['radius'],
                                                                                      'flyover': 0.0, 'passid': 0}
    if sKind == 'Projectile':
        # (碰撞半径, 加速度, (水平, 竖直)反弹, 引信 1/100 秒, 碰敌即止, 碰景物即止)；客户端校验时逻辑层不模拟弹道（原版 ThrowByPowerCartoon.Trace 直接返回），
        # 只按客户端报的 Start / SpeedVector / Ray / Over 结算
        fB = dVals['bounce']
        return (dVals['radius'], (0.0, PROJECTILE_G - dVals['gravity'], 0.0), (fB, fB), int(round(dVals['fuse'] * 100)),
                bool(dVals['hit_over']), dVals['bounces'] == 0), {'innerRadius': dVals['inner_radius'], 'pierce': dVals['pierce'],
                                                                  'ignoreMonster': False, 'hitUnitBounciness': (0, 0), 'targettype': iTarget}
    if sKind == 'Charge':
        return (int(round(dVals['interval'] * 100)), dVals['max_level'], dVals['per_bullet_cost'], bool(dVals['auto_end']),
                bool(dVals['advance_end'])), {}
    if sKind == 'Beam':
        return (dVals['pierce'], dVals['distance']), {'targettype': iTarget, 'isCostBullet': bool(dVals['cost_bullet']),
                                                     'CanWheel': False, 'UseLineRender': True, 'issecondaryskill': False}
    if sKind == 'JumpAttack':
        # (加速, 减速, 总时长, 最短时长, 最大速度, finalSpeed)，时间单位 1/100 秒；不停在命中上时最短时长 = 总时长
        iTotal = int(round(dVals['time'] * 100))
        iMin = min(5, iTotal) if dVals['stop_on_hit'] else iTotal
        return (0, 0, iTotal, iMin, dVals['speed'], JUMPATTACK_FINAL), {}
    if sKind == 'JumpCrash':
        # 逻辑层只记下速度、登记冲刺检查（UpSpeed 非零 -> 不限冲刺时长）；落点由客户端物理决定，Over 时结束
        return (dVals['h_speed'], dVals['up_speed'], dVals['down_speed']), {}
    if sKind == 'Custom':
        return (int(round(dVals['time'] * 100)), 1), {}        # 载体 Timer：一次，时长 time；客户端（插件 Finish）报 Over 时提前结束
    return (int(round(dVals['time'] * 100)), dVals['times']), {}


g_CurNode = []      # 正在跑作者回调的节点类（栈）：fx 打英雄时按它的 bounds_check 决定放不放过场景边界


def _call_author(iSID, sNode, sWhat, oEntry, oCls, oSkill):
    if oEntry is None:
        return None
    fn, bStatic = oEntry
    bNode = isinstance(getattr(oCls, '_gf_fixed', None), dict)
    if bNode:
        g_CurNode.append(oCls)
    try:
        return fn(oSkill) if bStatic else fn(oCls, oSkill)
    except Exception:
        _log.write('GFDIAG skill logic-error sid=%d node=%s callback=%s\n%s' % (iSID, sNode, sWhat, traceback.format_exc()))
        return None
    finally:
        if bNode:
            g_CurNode.pop()


def bounds_check_of(oSkill):
    """fx.launch / knockback 打英雄时：这次施放的技能级 bounds_check，或正在跑回调的节点的 bounds_check（觉醒修正后的值）。
    返回 (bounds_check, 技能 SID, 节点号)。"""
    oCls = g_CurNode[-1] if g_CurNode else None
    iSID = getattr(oCls, '_gf_sid', None)
    if iSID is None:
        dBase = getattr(oSkill, 'm_Base', None)
        iSID = dBase.get('pfid') if isinstance(dBase, dict) else None
    dSpec = _spec_of(iSID) if iSID is not None else None
    bCheck = bool(dSpec and dSpec.get('bounds_check'))
    if oCls is not None and not bCheck:
        dVals = _cache(oSkill)['nodes'].get(oCls.m_SID) or oCls._gf_fixed
        bCheck = bool(dVals.get('bounds_check'))
    return bCheck, iSID, getattr(oCls, 'm_SID', None)


def _hero_obj(oSkill):
    if hasattr(oSkill, 'GetAttack'):
        return oSkill.GetAttack()
    iHero = _hero_id(oSkill)
    oGame = getattr(oSkill, 'm_Game', None)
    return oGame.GetObject(iHero) if oGame is not None and iHero is not None else None


def _cur_loop(oSkill):
    """当前节点（游戏在 Update / DelayInit 里设好的）的 LoopID = 链号（per_trajectory 的第几条，其余为 0）。"""
    try:
        dCur = oSkill.GetCurCartoon()
        return int(dCur.get('LoopID', 0) or 0) if isinstance(dCur, dict) else 0
    except Exception:
        return 0


def fire_diag(key, text, limit=DIAG_MAX):
    n = g_DiagCount.get('fire-' + key, 0)
    if n >= limit:
        return
    g_DiagCount['fire-' + key] = n + 1
    _log.write('GFDIAG fire %s' % text)


# ---- 怪物技能（host="monster"）：服务器校验的节点 ----
def mdiag(key, text, limit=DIAG_MAX):
    n = g_DiagCount.get('mskill-' + key, 0)
    if n >= limit:
        return
    g_DiagCount['mskill-' + key] = n + 1
    _log.write('GFDIAG mskill %s' % text)


def _fmt(v):
    try:
        return '(%.2f, %.2f, %.2f)' % (float(v[0]), float(v[1]), float(v[2]))
    except Exception:
        return '-'


def _same_flat(a, b):
    return a is None or b is None or ((a[0] - b[0]) ** 2 + (a[2] - b[2]) ** 2) < 1e-6


def _attacker_facing(oSkill):
    try:
        v = oSkill.GetAttack().GetFacing()
        if _norm_flat(v) is not None:
            return _norm_flat(v)
    except Exception:
        pass
    return (0.0, 0.0, -1.0)


def _cur_cartoon(oSkill, cls):
    """正在跑的这个节点的节点数据（游戏在 Update / DelayInit 里设好当前节点）；对不上时按节点类在 m_Cartoon 里找最近的一个。"""
    try:
        d = oSkill.GetCurCartoon()
    except Exception:
        d = None
    if isinstance(d, dict) and d and (d.get('cls') is cls or (isinstance(d.get('ID'), int) and d['ID'] >> 8 == cls.m_SID)):
        return d
    for d in reversed(list((getattr(oSkill, 'm_Cartoon', None) or {}).values())):
        if isinstance(d, dict) and d.get('cls') is cls:
            return d
    return None


def _prev_end(oSkill, oPrev):
    """at / toward = "prev_end"：上一个节点的终点。下一个节点在上一个的 End 里建（那时上一个还在节点栈里），游戏的 GetEndPositionInCrt 读它的 Final / CurPos；
    Timer 与 MonsterDash 的节点数据里没有这两个键（会 KeyError）：Timer 取它自己 at / toward 定下的点，MonsterDash 取怪物冲完后此刻的位置。返回 (位置, 来源)。"""
    A = _game('cl_action')
    if oPrev is None:
        return tuple(A.CrtArgSelfPos(oSkill)), 'self(no-prev)'
    if oPrev._gf_kind == 'MonsterDash':
        return tuple(A.CrtArgSelfPos(oSkill)), 'self-after-dash'
    vMine = _cache(oSkill).setdefault('ends', {}).get(oPrev.m_SID)
    if oPrev._gf_kind == 'Timer':
        if vMine is not None:
            return tuple(vMine), 'timer-point'
        return tuple(A.CrtArgSelfPos(oSkill)), 'self(timer-without-point)'
    try:
        return tuple(A.GetEndPositionInCrt(oSkill, oPrev.m_SID)), 'game'
    except Exception:
        if vMine is not None:
            return tuple(vMine), 'node-init'
        return tuple(A.CrtArgSelfPos(oSkill)), 'self(no-end)'


def resolve_position(oSkill, sToken, dCartoon=None, offset=None, oPrev=None):
    """怪物技能的位置词 -> 世界坐标（cl_action 的 CrtArg*，与原版怪物技能同一组取法）。front / muzzle 的 offset 是 (右, 上, 前) 米。"""
    A = _game('cl_action')
    if sToken == 'self':
        return tuple(A.CrtArgSelfPos(oSkill))
    if sToken == 'target':
        return tuple(A.CrtArgTargetPos(oSkill))
    if sToken == 'aim':
        return tuple(A.CrtArgMissingPos(oSkill, 0))
    if sToken == 'cast_target':
        return tuple(A.CrtArgSkillEndPos(oSkill))
    if sToken == 'target_ground':
        return tuple(A.CrtArgTargetGroundPos(oSkill))
    if sToken in S.OFFSET_POSITIONS:
        lOff = offset if offset is not None else S.MONSTER_DEFAULT_OFFSET[sToken]
        return tuple(A.CrtArgMonsterMuzzlePos(oSkill, dCartoon if dCartoon is not None else {}, S.monster_offset(lOff)))
    if sToken == 'prev_end':
        return _prev_end(oSkill, oPrev)[0]
    raise ValueError('unknown position %r (one of %s)' % (sToken, ', '.join(S.POSITIONS)))


def _dash_end(vStart, vToward, dVals, vFacing):
    """MonsterDash 的终点（水平，高度取起点）：distance > 0 沿方向冲这么远；否则冲到 toward 点再冲过 overshoot；都夹到 max_distance。"""
    vDir = _norm_flat((vToward[0] - vStart[0], 0.0, vToward[2] - vStart[2])) or vFacing
    if dVals['distance'] > 0:
        fLen = dVals['distance']
    else:
        fLen = ((vToward[0] - vStart[0]) ** 2 + (vToward[2] - vStart[2]) ** 2) ** 0.5 + dVals['overshoot']
    fLen = min(fLen, dVals['max_distance'])
    return (vStart[0] + vDir[0] * fLen, vStart[1], vStart[2] + vDir[2] * fLen), fLen


def _monster_server_init(cls, oSkill, dCartoon, dVals):
    """怪物技能节点的服务器分支：按 at / toward 取位置，调 EnableCtrl（-> 原语的 InitTraceServer；时间 1/100 秒、速度 米/秒、角度 整度）。"""
    iSID, sKind, iID = cls._gf_sid, cls._gf_kind, dCartoon.get('ID')
    oPrev = cls._gf_prev
    dState = _cache(oSkill)

    def pos(sToken):
        return None if sToken is None else resolve_position(oSkill, sToken, dCartoon, dVals.get('offset'), oPrev)

    vAt, vTo = pos(dVals.get('at')), pos(dVals.get('toward'))
    sExtra = ''
    if sKind == 'Timer':
        tArgs, dKw = _logic_args(sKind, dVals)
        if vAt is not None or vTo is not None:
            dSend = {}
            if vAt is not None:
                dSend['Start'] = vAt
            if vTo is not None:
                dSend['End'] = vTo
            oSkill.Send(iID, dSend)          # 只用节点数据协议里有的键（netdata.g_Proto）：客户端的 telegraph 按它定位
            dState.setdefault('ends', {})[cls.m_SID] = vTo if vTo is not None else vAt
            mdiag('telegraph-%d-%d' % (iSID, cls.m_SID), 'telegraph-send sid=%d node=%d id=%s start=%s end=%s' % (iSID, cls.m_SID, iID, _fmt(vAt), _fmt(vTo)))
        cls.EnableCtrl(oSkill, *tArgs, **dKw)
    elif sKind == 'DirectPos':
        tArgs, dKw = _logic_args(sKind, dVals)
        vEnd = vTo
        if dVals.get('shape') in S.SECTOR_SHAPES and _same_flat(vAt, vTo):
            # 扇形的方向是 End - Start；两点重合时游戏直接 Over（crt_directpos.py:163）：退到怪物朝向
            vF = _attacker_facing(oSkill)
            vEnd = (vAt[0] + vF[0], vAt[1], vAt[2] + vF[2])
            sExtra = ' facing-fallback=1'
        dState['geo'][cls.m_SID] = (tuple(vAt), _norm_flat((vEnd[0] - vAt[0], 0, vEnd[2] - vAt[2])))
        if dState['geo'][cls.m_SID][1] is not None:
            dState['dir'] = dState['geo'][cls.m_SID][1]
        dState.setdefault('ends', {})[cls.m_SID] = vAt
        cls.EnableCtrl(oSkill, vAt, vEnd, *tArgs, **dKw)
    elif sKind == 'RayCast':
        tArgs, dKw = _logic_args(sKind, dVals)
        dState['geo'][cls.m_SID] = (tuple(vAt), _norm_flat((vTo[0] - vAt[0], 0, vTo[2] - vAt[2])))
        dState.setdefault('ends', {})[cls.m_SID] = vTo
        cls.EnableCtrl(oSkill, vAt, vAt, vTo, *tArgs, **dKw)     # (Start, ShowStart, End, pierce, distance, speed)：ShowStart = 出手点（= MuzzlePos 时不另发 Start，客户端收 CheckStart）
    elif sKind == 'Projectile':
        tArgs, dKw = _logic_args(sKind, dVals)
        vDir = (vTo[0] - vAt[0], vTo[1] - vAt[1], vTo[2] - vAt[2])
        if abs(vDir[0]) + abs(vDir[1]) + abs(vDir[2]) < 1e-6:
            vDir = _attacker_facing(oSkill)
        if dVals.get('lob'):
            # 抛物线：水平速度 speed、竖直加速度 = -gravity，落在 toward（原版 p7107 的 CrtArgSetParabolaSpeed，它把 SpeedVector 写进节点数据，InitTraceServer 直接用）
            vDir = tuple(_game('cl_action').CrtArgSetParabolaSpeed(oSkill, dCartoon, vAt, vTo, dVals['speed'], -dVals['gravity']))
        vAccel = S.monster_accel(dVals['gravity'])
        dKw['ignoreMonster'] = True       # 与别的怪物的接触是 INVALID（只反弹），刚体层用 PXLAYER_RBULLET_NOMONS 不碰怪物
        dState.setdefault('ends', {})[cls.m_SID] = vTo
        sExtra = ' speed=%.1f accel=%s bounces=%d fuse=%d lob=%s' % (dVals['speed'], _fmt(vAccel), dVals['bounces'], tArgs[3], bool(dVals.get('lob')))
        mdiag('proj-create-%d-%d' % (iSID, cls.m_SID), 'projectile create sid=%d node=%d id=%s start=%s dir=%s%s'
              % (iSID, cls.m_SID, iID, _fmt(vAt), _fmt(vDir), sExtra))
        cls.EnableCtrl(oSkill, vAt, vDir, dVals['speed'], tArgs[0], vAccel, *tArgs[2:], **dKw)
    elif sKind == 'MonsterDash':
        D = _game('cl_commondefines')
        oAttack = oSkill.GetAttack()
        vStart = tuple(oAttack.GetPos()) if oAttack is not None else vAt
        vEnd, fLen = _dash_end(vStart, vTo, dVals, _attacker_facing(oSkill))
        # 时长与速度二选一（另一个给 0 由 InitTraceServer 推出）：time > 0 -> (时长, 0)，否则 (0, speed)
        iTotal, fSpeed = (int(round(dVals['time'] * 100)), 0.0) if dVals['time'] > 0 else (0, dVals['speed'])
        iTarget = D.OBJ_ENEMY if dVals.get('target') == 'enemy' else D.OBJ_ALL
        oSkill.Send(iID, {'Start': vStart, 'End': vEnd})
        dState.setdefault('ends', {})[cls.m_SID] = vEnd
        dState['geo'][cls.m_SID] = (vStart, _norm_flat((vEnd[0] - vStart[0], 0, vEnd[2] - vStart[2])))
        if dState['geo'][cls.m_SID][1] is not None:
            dState['dir'] = dState['geo'][cls.m_SID][1]
        sExtra = ' len=%.2f total=%d speed=%.1f' % (fLen, iTotal, fSpeed)
        # Collision=True：总是挂路径检测体（否则不停在英雄身上时不报命中），同一个英雄每个节点只算一次（Hit 里去重）
        cls.EnableCtrl(oSkill, vEnd, iTotal, int(round(dVals['slide'] * 100)), fSpeed, bool(dVals['push']), Herobreak=bool(dVals['stop_on_hit']),
                       bWaitOverTime=bool(dVals['full_time']), start=vStart, staticbreak=bool(dVals['stop_on_wall']), targettype=iTarget, Collision=True)
        vAt, vTo = vStart, vEnd
    mdiag('init-%d-%d' % (iSID, cls.m_SID), 'init sid=%d node=%d kind=%s id=%s at=%s:%s toward=%s:%s%s'
          % (iSID, cls.m_SID, sKind, iID, dVals.get('at'), _fmt(vAt), dVals.get('toward'), _fmt(vTo), sExtra))


def _projectile_static(cls, oSkill):
    """怪物物理弹打到景物：服务器不数反弹次数（HitStaticOver 只有"第一次就结束"一种），在这里数；第 bounces + 1 次时按引信到点处理（Trigger + Over），
    与客户端校验的弹体同一规则（docs/weapon_fire.md）。bounces = 0 由游戏自己结束（hitStaticOver），-1 一直弹到引信。"""
    dVals = _cache(oSkill)['nodes'].get(cls.m_SID) or cls._gf_fixed
    dCartoon = _cur_cartoon(oSkill, cls)
    iKey = dCartoon.get('ID') if dCartoon else cls.m_SID
    dCount = _cache(oSkill).setdefault('bounce', {})
    n = dCount[iKey] = dCount.get(iKey, 0) + 1
    iBounces = dVals.get('bounces', 0)
    mdiag('proj-bounce-%d-%d' % (cls._gf_sid, cls.m_SID), 'projectile bounce sid=%d node=%d id=%s n=%d bounces=%d'
          % (cls._gf_sid, cls.m_SID, iKey, n, iBounces), 60)
    if iBounces == 0:
        _cache(oSkill).setdefault('proj_end', {})[iKey] = 'static'
        return
    if iBounces > 0 and n > iBounces and dCartoon is not None and 'Over' not in dCartoon:
        _cache(oSkill).setdefault('proj_end', {})[iKey] = 'bounces'
        cls.Trigger(oSkill)
        dCartoon['Over'] = 1             # ThrowByPowerCartoon.IsOver 认节点数据里的 Over（同 HitStaticOver / 直接命中的写法）
        oSkill.Send(iKey, {'Trigger': 1})
        mdiag('proj-detonate-%d-%d' % (cls._gf_sid, cls.m_SID), 'projectile detonate sid=%d node=%d id=%s reason=bounces n=%d' % (cls._gf_sid, cls.m_SID, iKey, n))


def _make_node_class(iSID, iIndex, dNode, sModName):
    oBase = getattr(_game('cl_perform.cartoon.defines'), LOGIC_BASE[dNode['kind']])
    dCb = dNode['callbacks']
    sNode = dNode['name']

    def InitSuccess(cls, oSkill, index, dCartoon):
        try:
            bMonster = cls._gf_host == 'monster'
            fCharge = 0.0 if bMonster else _read_charge(oSkill, dCartoon)
            dVals = node_values_of(cls, oSkill, fCharge)
            if cls._gf_kind in ('WinkPos', 'JumpAttack') and _read_air(oSkill, dCartoon) and 'speed' in dVals:
                dVals['speed'] *= dVals.get('air_speed_scale', 1.0)       # 客户端报"空中释放"：两层同一个速度
                diag('air-%d-%d' % (iSID, cls.m_SID), 'logic air-dash sid=%d node=%d speed=%.1f' % (iSID, cls.m_SID, dVals['speed']))
            _cache(oSkill)['nodes'][cls.m_SID] = dVals
            iCheck = getattr(oSkill, 'm_CheckType', 0)
            diag('init-%d-%d' % (iSID, cls.m_SID), 'logic InitSuccess sid=%d node=%d kind=%s check=%s charge=%.3f'
                 % (iSID, cls.m_SID, cls._gf_kind, iCheck, fCharge))
            if not bMonster and not cls._gf_weapon:
                from . import _bounds
                _bounds.node_start(_hero_id(oSkill), id(oSkill), iSID, cls.m_SID, cls._gf_kind, bool(dVals.get('bounds_check')))
            D = _game('cl_commondefines')
            if bMonster and not iCheck & D.CRT_CHECK_CLIENT and iCheck & D.CRT_CHECK_SERVER:
                # 怪物 AI 施放（没有客户端节点数据 -> 服务器校验）：按 at / toward 取位置，直接 EnableCtrl（原版 monsterpf 同一写法）
                _monster_server_init(cls, oSkill, dCartoon, dVals)
                return
            if cls._gf_kind == 'MonsterDash':
                _log.write('GFDIAG mskill no-server sid=%d node=%d check=%s: MonsterDash only runs server-checked, halting' % (iSID, cls.m_SID, iCheck))
                oSkill.Halt('gfmod-no-server')
                return
            tArgs, dKw = _logic_args(cls._gf_kind, dVals)
            if iCheck & D.CRT_CHECK_CLIENT:
                lMissing = missing_client_keys(oSkill, cls._gf_kind, dCartoon.get('ID'))
                if lMissing:
                    # 客户端节点没启用（加载器那边在 InitSuccess 里出错、没调 EnableCtrl）：节点数据缺键，游戏的 InitTraceClient 会 KeyError。
                    # 不交给游戏，记一条、干净地结束这次施放
                    dClient = getattr(oSkill, 'm_NetReceive', {}).get(dCartoon.get('ID'))
                    _log.write('GFDIAG skill logic node-nodata sid=%d node=%d kind=%s missing=%s have=%s: client node did not start, halting'
                               % (iSID, cls.m_SID, cls._gf_kind, lMissing, sorted(dClient) if isinstance(dClient, dict) else None))
                    oSkill.Halt('gfmod-nodata')
                    return
                _remember_geo(oSkill, cls, dCartoon)
                cls.EnableShow(oSkill, *tArgs, **dKw)
                if cls._gf_kind == 'Custom':
                    from . import _csharp
                    _csharp.node_started(cls, oSkill)      # 之后客户端（C# 插件）上报的命中按这个实例核对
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
        iVid = getattr(oSkill, 'm_Update', {}).get('CurVID')
        sSkip = _arc_skip(cls, oSkill, iVid)
        if sSkip:
            diag('arc-skip-%d-%d' % (iSID, cls.m_SID), 'logic Hit-skip sid=%d node=%d victim=%s reason=%s' % (iSID, cls.m_SID, iVid, sSkip))
            return
        if cls._gf_kind == 'MonsterDash':
            # 冲锋的路径检测体每帧都可能报同一个英雄：每个节点（这一次冲锋）每个受击者只算一次
            dCur = _cur_cartoon(oSkill, cls)
            seen = _cache(oSkill).setdefault('dash_seen', {}).setdefault(dCur.get('ID') if dCur else cls.m_SID, set())
            if iVid in seen:
                return
            seen.add(iVid)
        dHits = _cache(oSkill)['hits']
        dHits[cls.m_SID] = dHits.get(cls.m_SID, 0) + 1
        dChain = _cache(oSkill)['chain_hits']
        tKey = (cls.m_SID, _cur_loop(oSkill))
        dChain[tKey] = dChain.get(tKey, 0) + 1
        diag('hit-%d-%d' % (iSID, cls.m_SID), 'logic Hit sid=%d node=%d victim=%s' % (iSID, cls.m_SID, iVid))
        if dCb.get('Hit') is None and S.damage_spec(cls._gf_fixed.get('damage')) is not None:
            try:
                deal(cls, oSkill)         # 声明式 damage、没写 Hit：平台按声明结算每次命中
            except Exception:
                _log.write('GFDIAG skill logic-error sid=%d node=%s default-deal\n%s' % (iSID, sNode, traceback.format_exc()))
            return
        _call_author(iSID, sNode, 'Hit', dCb.get('Hit'), cls, oSkill)

    def Trigger(cls, oSkill):
        diag('trigger-%d-%d' % (iSID, cls.m_SID), 'logic Trigger sid=%d node=%d' % (iSID, cls.m_SID))
        if cls._gf_host == 'monster':
            _cache(oSkill).setdefault('triggered', set()).add(cls.m_SID)
        _call_author(iSID, sNode, 'Trigger', dCb.get('Trigger'), cls, oSkill)

    def HitStatic(cls, oSkill):
        # 打到景物（游戏在 Update 里按 m_Update['HitStatic'] 调；物理弹出生点在墙里时 InitTraceServer 当场调）
        _call_author(iSID, sNode, 'HitStatic', dCb.get('HitStatic'), cls, oSkill)
        if cls._gf_host == 'monster' and cls._gf_kind == 'Projectile' and getattr(oSkill, 'm_CheckType', 0) & _game('cl_commondefines').CRT_CHECK_SERVER:
            _projectile_static(cls, oSkill)

    def Active(cls, oSkill):
        _call_author(iSID, sNode, 'Active', dCb.get('Active'), cls, oSkill)

    def End(cls, oSkill):
        if cls._gf_kind == 'Custom':
            from . import _csharp
            _csharp.node_ended(cls, oSkill)
        dNow = _cache(oSkill)['nodes'].get(cls.m_SID) or cls._gf_fixed
        if cls._gf_kind == 'RayCast' and dNow.get('pellets', 1) > 1:
            _fire_pellets(cls, oSkill, iSID)
        iChain = _cur_loop(oSkill)
        iHits = _cache(oSkill)['chain_hits'].get((cls.m_SID, iChain), 0) if cls._gf_weapon else _cache(oSkill)['hits'].get(cls.m_SID, 0)
        _log.write('GFDIAG skill logic node-end sid=%d node=%d kind=%s chain=%d hits=%d' % (iSID, cls.m_SID, cls._gf_kind, iChain, iHits))
        if cls._gf_host == 'monster' and cls._gf_kind == 'Projectile':
            dCur = _cur_cartoon(oSkill, cls)
            iKey = dCur.get('ID') if dCur else cls.m_SID
            sWhy = _cache(oSkill).get('proj_end', {}).get(iKey) or ('fuse' if cls.m_SID in _cache(oSkill).get('triggered', ()) else
                                                                      'hit' if iHits else 'static-or-timeout')
            mdiag('proj-end-%d-%d' % (iSID, cls.m_SID), 'projectile end sid=%d node=%d id=%s reason=%s hits=%d final=%s'
                  % (iSID, cls.m_SID, iKey, sWhy, iHits, _fmt((dCur or {}).get('Final', (dCur or {}).get('CurPos')))))
        _call_author(iSID, sNode, 'End', dCb.get('End'), cls, oSkill)
        oNext = cls._gf_next
        if getattr(oSkill, 'm_HaltRS', None):
            return
        if oNext is None:
            if cls._gf_chain_end is not None:
                cls._gf_chain_end(oSkill)
            return
        if oNext._gf_fixed.get('when') == 'after_hit' and iHits == 0:
            # 客户端同一条规则：上一个节点没命中就不建，技能到此结束
            _log.write('GFDIAG skill logic chain-stop sid=%d after node=%d chain=%d (no hit)' % (iSID, cls.m_SID, iChain))
            if cls._gf_chain_end is not None:
                cls._gf_chain_end(oSkill)
            return
        if cls._gf_kind == 'Charge' and _cache(oSkill).get('charge_level', 0) <= 0:
            # 原版 ChargeCartoon.OnArrive：蓄力等级为 0（按下立刻松开）不触发，箭不射出；客户端同一条规则
            fire_diag('charge-zero-%d' % iSID, 'logic charge-zero sid=%d: released at level 0, nothing fired' % iSID)
            return
        cls._gf_spawn(oSkill, oNext.m_SID, iChain)     # 下一个节点在上一个结束时建（客户端同样在 m_EndAct 里建）

    def param(cls, oSkill, sName):
        dVals = _cache(oSkill)['nodes'].get(cls.m_SID)
        if dVals is None:
            dVals = node_values_of(cls, oSkill, charge_of(oSkill))
        return dVals[sName]

    def charge(cls, oSkill):
        return charge_of(oSkill)

    def origin(cls, oSkill):
        # 本节点的起点（DirectPos 是球心；WinkPos 是冲刺起点），没有客户端数据时为 None
        oGeo = _cache(oSkill)['geo'].get(cls.m_SID)
        return oGeo[0] if oGeo else None

    def direction(cls, oSkill):
        # 本节点的水平方向（单位向量 (x, 0, z)），没有时退回这次施放最近的方向
        oGeo = _cache(oSkill)['geo'].get(cls.m_SID)
        return (oGeo[1] if oGeo and oGeo[1] else None) or direction_of(oSkill)

    def hits(cls, oSkill):
        return _cache(oSkill)['hits'].get(cls.m_SID, 0)

    def OnArrive(cls, oSkill, dCartoon):
        # 只给 Charge 节点：原版 ChargeCartoon.OnArrive（扣弹、TrueUsePerform、WeaponFire、等级 > 0 时 Trigger）之后记下蓄力比例，
        # 后面节点的 charge 插值用它（客户端同一个量化值：SkillMath.FromWire(ToWire(等级 / 最大等级))）
        oSuper = getattr(oBase, 'OnArrive', None)
        if oSuper is not None:
            oSuper.__func__(cls, oSkill, dCartoon)
        try:
            iLevel = int(dCartoon.get('ChargeLevel', 0) or 0)
            iMax = int(dCartoon.get('MaxChargeLevel', 0) or 0) or max(1, cls._gf_fixed.get('max_level', 1))
            dState = _cache(oSkill)
            dState['charge_level'] = iLevel
            dState['charge'] = S.charge_from_wire(S.charge_to_wire(float(iLevel) / iMax))
            dState['charge_from'] = 'node'
            fire_diag('charge-%d' % iSID, 'logic charge sid=%d level=%d/%d ratio=%.3f' % (iSID, iLevel, iMax, dState['charge']))
        except Exception:
            _log.write('GFDIAG fire logic charge-error sid=%d\n%s' % (iSID, traceback.format_exc()))

    dBody = dict(dNode['helpers'])
    dBody.update({
        '__module__': sModName,
        'm_SID': iIndex,
        '_gf_kind': dNode['kind'],
        '_gf_sid': iSID,
        '_gf_name': sNode,
        '_gf_fixed': dict(dNode['fixed']),
        '_gf_charge': dict(dNode['charge']),
        '_gf_next': None,
        'InitSuccess': classmethod(InitSuccess),
        'Hit': classmethod(Hit),
        'Trigger': classmethod(Trigger),
        'HitStatic': classmethod(HitStatic),
        'Active': classmethod(Active),
        'End': classmethod(End),
        'param': classmethod(param),
        'charge': classmethod(charge),
        'origin': classmethod(origin),
        'direction': classmethod(direction),
        'hits': classmethod(hits),
        'pellet_scale': classmethod(lambda cls, oSkill: pellet_scale(oSkill)),   # 霰弹：当前这发的距离衰减倍数
        'deal': classmethod(deal),                                               # 按节点的 damage（skill / weapon / 声明式）结算这一击
        'deal_to': classmethod(deal_to),                                         # 同一结算打给另一个受击者（周围引爆之类）
        'weapon_value': classmethod(lambda cls, oSkill, sName: _weapon_value(cls, oSkill, sName)),   # 这次施放的主武器输出（Att / ShotDamage / DPS…）
        'gauge': classmethod(lambda cls, oSkill, sName: gauge(oSkill, sName, cls._gf_sid)),          # 技能的仪表量（@skill(gauges=)）
        'chain': classmethod(lambda cls, oSkill: _cur_loop(oSkill)),             # per_trajectory：当前是第几条链（第几发弹丸）
        '_gf_weapon': False,
        '_gf_spawn': None,
        '_gf_host': 'hero',
        '_gf_prev': None,
        '_gf_chain_end': None,          # 怪物技能：节点链走完（最后一个节点结束 / after_hit 没命中而停）时调：repeat_from、后摇
        '_gf_custom': dNode.get('custom'),                                        # node.Custom 的名字（不带 mod 前缀）
        '_gf_args': dict(dNode.get('args') or {}),
        '_gf_mod': None,
        '_gf_custom_event': dCb.get('CustomEvent'),
        'args': classmethod(lambda cls, oSkill=None: dict(cls._gf_args)),       # node.Custom 的参数（客户端 INodeContext.Arg 同一份）
    })
    if dNode['kind'] == 'Charge':
        dBody['OnArrive'] = classmethod(OnArrive)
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
        lClasses[i + 1]._gf_prev = lClasses[i]
    sHost = dSpec.get('host', 'hero')
    bMonster = sHost == 'monster'
    oAuthor = decl['cls']
    dCb = dSpec['callbacks']
    oRoot = lClasses[0]
    sKind = dSpec.get('kind', 'active')
    bWeapon = sKind in S.WEAPON_KINDS
    bPerTraj = dSpec.get('per_trajectory', False)
    iFan = S.fan_index(sKind)

    def spawn(oSkill, iIndex, iChain):
        """建第 iIndex 个节点：per_trajectory 的分叉节点按游戏的弹丸数（cl_action.GetTrajectory，与客户端 CArgBase.GetTrajectory 同源）建多条链，
        链号 = Init 的 index（= LoopID）；其余节点沿用上一个节点的链号。casting 按 _skillspec.node_casting（两层同值）。"""
        oNode = lClasses[iIndex]
        iCasting = S.node_casting(sKind, iIndex, sHost, oNode._gf_fixed.get('casting'))
        if bPerTraj and iIndex == iFan:
            try:
                iRaw = _game('cl_action').GetTrajectory(oSkill)
            except Exception:
                iRaw = 1
                _log.write('GFDIAG fire logic trajectory-error sid=%d\n%s' % (iSID, traceback.format_exc()))
            iN = S.trajectory_count(iRaw)
            fire_diag('fan-%d' % iSID, 'logic fan sid=%d node=%d trajectory=%s chains=%d' % (iSID, iIndex, iRaw, iN))
            for k in range(iN):
                oNode.Init(oSkill, {}, iCasting, k)
            return
        oNode.Init(oSkill, {}, iCasting, iChain)

    def chain_end(oSkill):
        """怪物技能的节点链走完：repeat_from 时按 AI 给的连发次数（技能缓存 BallisticType，CAgent.Attack 的 Custom）从那个节点再来一遍；
        都走完了才进后摇（cl_action.StartBackSwing，1/100 秒；原版 p21211 在最后一个节点的 End 里调）。"""
        A = _game('cl_action')
        dState = _cache(oSkill)
        iRepeat = dSpec.get('repeat_index')
        if iRepeat is not None:
            try:
                iTimes = int(A.GetSkillCacheData(oSkill, getattr(_game('cl_commondefines'), 'SKILLCACHE_BALLISTICTYPE', 12)) or 1)
            except Exception:
                iTimes = 1
            iDone = dState.get('repeat_done', 1)
            if iDone < iTimes:
                dState['repeat_done'] = iDone + 1
                for k in range(iRepeat, len(lClasses)):
                    dState['hits'].pop(k, None)          # after_hit 按这一遍的命中算
                mdiag('repeat-%d' % iSID, 'repeat sid=%d from=%d pass=%d/%d' % (iSID, iRepeat, iDone + 1, iTimes))
                spawn(oSkill, iRepeat, 0)
                return
        if dSpec.get('backswing', 0) > 0:
            iTime = int(round(dSpec['backswing'] * 100))
            try:
                A.StartBackSwing(oSkill, iTime)
                mdiag('backswing-%d' % iSID, 'backswing sid=%d time=%d' % (iSID, iTime))
            except Exception:
                _log.write('GFDIAG mskill backswing-error sid=%d\n%s' % (iSID, traceback.format_exc()))

    for oNode in lClasses:
        oNode._gf_weapon = bWeapon
        oNode._gf_spawn = spawn
        oNode._gf_host = sHost
        oNode._gf_chain_end = chain_end if bMonster else None
        oNode._gf_mod = decl.get('mod_id')

    bCareer = decl['meta'].get('category', 'skill') == 'career'
    bWOut = damage_from_weapon(dSpec)

    bSteady = not dSpec.get('interruptible', True)
    # 受控位移窗口（_bounds）：英雄技能里有没写 bounds_check=True 的位移节点、技能级也没写时，施放开始就登记（窗口在第一个位移节点开始时才放过），
    # 技能结束 / 打断时注销；同一英雄的窗口没有来源了才收尾（不在盒内就拉回）
    bBounds = not bMonster and not bWeapon and not dSpec.get('bounds_check') and any(
        d['kind'] in S.DISPLACEMENT_KINDS and not d['fixed'].get('bounds_check') for d in dSpec['nodes'])

    def _bounds_join(oSkill):
        if not bBounds:
            return
        from . import _bounds
        try:
            _bounds.join(_hero_obj(oSkill), id(oSkill), iSID, timeout_of(iSID) or S.SKILL_MAX_SECONDS)
        except Exception:
            _log.write('GFDIAG move bounds-error join sid=%d\n%s' % (iSID, traceback.format_exc()))

    def _bounds_leave(oSkill, sWhy):
        if not bBounds:
            return
        from . import _bounds
        try:
            _bounds.leave(_hero_id(oSkill), id(oSkill), sWhy)
        except Exception:
            _log.write('GFDIAG move bounds-error leave sid=%d\n%s' % (iSID, traceback.format_exc()))

    def _steady(oSkill, bOn):
        # interruptible=False：施放期间免重击 / 免眩晕（原版 p21821：Action 里 AddLogicKey，节点结束 RemoveLogicKey；AddLogicKey 自带技能结束时清）
        D = _game('cl_commondefines')
        A = _game('cl_action')
        try:
            for iKey in (D.FIGHT3_KEY_IGNORETHUMP, D.FIGHT3_KEY_IGNOREVERTIGO):
                (A.AddLogicKey if bOn else A.RemoveLogicKey)(oSkill, iLogickey=iKey)
        except Exception:
            _log.write('GFDIAG mskill steady-error sid=%d on=%s\n%s' % (iSID, bOn, traceback.format_exc()))

    def Action(oSkill):
        diag('action-%d' % iSID, 'logic Action sid=%d' % iSID)
        if bMonster:
            # 怪物技能：怪物 AI 施放（CAgent.Attack -> cl_war.UsePerform），冷却 / 距离由 monsterpf.CPerform 与 AI 管；没有形态、资源、技能之间的阻塞
            mdiag('action-%d' % iSID, 'action sid=%d check=%s vid=%s interruptible=%s' % (
                iSID, getattr(oSkill, 'm_CheckType', None), (getattr(oSkill, 'm_Base', None) or {}).get('VID'), not bSteady))
            if bSteady:
                _steady(oSkill, True)
            _call_author(iSID, '-', 'Start', dCb.get('Start'), oAuthor, oSkill)
            spawn(oSkill, 0, 0)
            return
        if bWOut:
            try:
                from . import _wdamage
                _wdamage.snapshot(oSkill, iSID, bWeapon)       # 施放时定下主武器的输出（与技能缓存合并 GetMyItem 同一时刻）
            except Exception:
                _log.write('GFDIAG wdamage snapshot-error sid=%d\n%s' % (iSID, traceback.format_exc()))
        if bWeapon:
            # 武器技能：原版射击方式类每发调一次 InitSkill；不参与 @skill 之间的阻塞 / 打断，也没有形态 / 资源（冷却、弹药由 attack.CPerform 管）
            fire_diag('action-%d' % iSID, 'logic action sid=%d kind=%s per_trajectory=%s' % (iSID, sKind, bPerTraj), 10)
            _call_author(iSID, '-', 'Start', dCb.get('Start'), oAuthor, oSkill)
            spawn(oSkill, 0, 0)
            return
        if iSID in g_ModeHooks['enter']:
            from . import _mode
            try:
                _mode.toggle(oSkill, iSID)          # 形态的 enter 技能：进入 / 退出
            except Exception:
                _log.write('GFDIAG mode toggle-error sid=%d\n%s' % (iSID, traceback.format_exc()))
        if dSpec['cost']:
            from . import _resource
            try:
                _resource.pay(oSkill.GetAttack(), dSpec['cost'])      # 花费资源（CanUse 已查过够不够）
            except Exception:
                _log.write('GFDIAG res pay-error sid=%d\n%s' % (iSID, traceback.format_exc()))
        if bCareer:
            try:
                _game('cl_action').SendUseCareerPFMsg(oSkill)      # 原版职业技能的 Action 同样发（p1301）："使用主要技能时"的秘卷 / 祝福听它
            except Exception:
                _log.write('GFDIAG skill use-career-msg-error sid=%d\n%s' % (iSID, traceback.format_exc()))
        if dSpec.get('gauges'):
            _snapshot_gauges(oSkill, iSID, dSpec['gauges'])     # 放出那一刻的离地高度（之后的起跳 / 突进不算）
        _call_author(iSID, '-', 'Start', dCb.get('Start'), oAuthor, oSkill)
        _bounds_join(oSkill)                # 先登记再收掉旧技能：旧技能的位移窗口由这次接着用（空中衔接不被拉回）
        _interrupt_others(oSkill, iSID)
        _register_active(oSkill, iSID)
        spawn(oSkill, 0, 0)

    def End(oSkill):
        diag('skill-end-%d' % iSID, 'logic skill-end sid=%d' % iSID)
        if bMonster and bSteady:
            _steady(oSkill, False)
        if not bMonster:
            _unregister_active(oSkill)
        _bounds_leave(oSkill, 'end')
        _call_author(iSID, '-', 'End', dCb.get('End'), oAuthor, oSkill)

    def Halt(oSkill):
        oWhy = getattr(oSkill, 'm_HaltRS', None)
        diag('skill-halt-%d' % iSID, 'logic skill-halt sid=%d why=%s' % (iSID, oWhy))    # 原因：ServerStop（位移状态被切掉）/ Die / gfmod-interrupt …
        if bMonster and bSteady:
            _steady(oSkill, False)
        if not bMonster:
            _unregister_active(oSkill)
        _bounds_leave(oSkill, 'halt:%s' % (oWhy,))
        _call_author(iSID, '-', 'Halt', dCb.get('Halt'), oAuthor, oSkill)

    lCacheIndex = [getattr(_game('cl_commondefines'), 'SKILLCACHE_EXTRATRAJECTORY', 14)] if bPerTraj else []
    if bMonster:
        # 同原版 p21011：AI 的连发次数（Custom['BallisticType']）进技能缓存，下发给客户端；repeat_from 读它
        lCacheIndex = [getattr(_game('cl_commondefines'), 'SKILLCACHE_BALLISTICTYPE', 12)]

    def GetSkillCacheIndex():
        # per_trajectory：同原版 p9002，客户端在技能缓存里报"额外弹丸"（Trajectory 的小数部分掷出来的那一发），两层 GetTrajectory 因此同数
        return list(lCacheIndex)

    oMod.Action, oMod.End, oMod.Halt, oMod.GetSkillCacheIndex = Action, End, Halt, GetSkillCacheIndex
    D = _game('cl_commondefines')
    if bWeapon or bMonster:
        oMod.CPerform = (_monster_perform if bMonster else _weapon_perform)(decl, dSpec, sModName, Action, Halt, End)
        setattr(oMod, OURS, True)
        decl['built'] = oMod
        return oMod
    oPerformBase = _game('cl_perform.commonative').CPerform
    dAttrs = dict(dSpec['attrs'])
    # 充能：MaxCover 格，每格冷却 ColdTime（一格冷却完接着下一格），两次使用最少间隔 UseInterval（都是 1/100 秒）
    dBaseAttr = {'ColdTime': int(round(dSpec['cooldown'] * 100)), 'MaxCover': dSpec['charges'], 'UseInterval': int(round(dSpec['interval'] * 100)),
                 'MinUseEnergy': 0}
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
    bModeOnly = iSID in g_ModeHooks['required']
    dCost = dSpec['cost']
    if True:        # 所有 @skill：形态、资源、技能之间的阻塞
        def CanUse(self, oWarrior, dInfo, *args, **kwargs):
            from . import _mode, _resource
            sWhy = _mode.allowed(oWarrior, iSID) if bModeOnly else None
            if sWhy is None and dCost:
                sWhy = _resource.can_pay(oWarrior, dCost)
            if sWhy is None:
                tBlock = blocked_by(getattr(oWarrior, 'm_ID', None), iSID, _frame(getattr(oWarrior, 'm_Game', None)), _spec_of)
                if tBlock is not None:
                    sWhy = tBlock[1]
            if sWhy is not None:
                diag('refuse-%d-%s' % (iSID, sWhy.split(' ')[0]), 'logic refuse sid=%d reason=%s' % (iSID, sWhy))
                return getattr(D, 'SKILLRET_FAIL', 0)
            return oPerformBase.CanUse(self, oWarrior, dInfo, *args, **kwargs)
        dBody['CanUse'] = CanUse
    if bCareer:
        # 职业技能：PERFORM_START 的子消息（原版 careerpf.CPerform 的 m_SubMsg）；m_PFType 不改（客户端按 32769 建原版职业技能输入对象，见 _category）
        dBody['m_SubMsg'] = getattr(D, 'PF_SUBMSG_CAREERPF', 2)
    if uses_weapon_damage(dSpec):
        # 有 damage="weapon" 的节点：技能缓存带上当前武器（原版"爆破子弹" commonative/p1668 同一写法：GetMyItem 退回当前武器，
        # m_Cache 合并武器的 CrazyEff / LuckyHit / DebuffProb，m_Event 合并武器的事件——武器向的铭刻在这些命中上生效）。Att 仍是技能自己的；
        # ElementType 被技能自己的 AttrCache（DAM_TYPE_NORMAL）盖掉，声明式 damage 结算时换回来源武器的（settle_weapon）
        dBody['m_UseCurWeapon'] = 1
    if damage_from_weapon(dSpec):
        # 按主武器输出定量：GetMyItem 返回输出来源那把（施放那一刻手持的主武器，形态内也是；见 _wdamage），缓存 / 事件 / 理由的 Item 都跟它
        from . import _wdamage
        dBody['GetMyItem'] = _wdamage.make_get_my_item(oPerformBase)
        dBody['_gf_wdamage'] = True
    dBody.update(dAttrs)
    oMod.CPerform = type('CPerform', (oPerformBase,), dBody)
    setattr(oMod, OURS, True)
    decl['built'] = oMod
    return oMod


def _weapon_perform(decl, dSpec, sModName, Action, Halt, End):
    """武器技能的 CPerform：基类按 kind 取 cl_perform.attack 的 CPerform / CChargePerform / CContinuousPerform（m_PFType 随之是
    PF_TYPE_SHOOT / CHARGE / CONSHOOT，与客户端 attackdata.PerformType 一致）；字段照原版 p9002 / p9505 / p9402。"""
    from . import _apply
    iSID = decl['sid']
    sKind = dSpec['kind']
    oBase = getattr(_game('cl_perform.attack'), S.KIND_BASE[sKind])
    dAttrs = dict(dSpec['attrs'])
    dBaseAttr = {'ColdTime': 0, 'AttDistance': 0, 'ChargeTime': 0}
    dBaseAttr.update(dAttrs.pop('m_BaseAttrData', {}))
    dBody = {
        '__module__': sModName,
        'm_SID': iSID,
        'm_Name': _apply._pick_name(decl['meta'].get('name')) or ('skill%d' % iSID),
        'm_ExtPerform': (),
        'm_HaltInfo': {},
        'm_IgnoreHalt': {},
        'm_ActionInfo': {1: Action},
        'm_HaltActionInfo': {1: Halt},
        'm_EndActionInfo': {1: End},
        'm_BaseAttrData': dBaseAttr,
        'm_BulletUse': 1,
        'm_ForbidRule': S.WEAPON_FORBID_RULE,
        'm_CheckForbid': getattr(_game('cl_commondefines'), 'FORBID_ATTACK', S.WEAPON_CHECK_FORBID),
        'm_PassRule': {},
    }
    dBody.update(dAttrs)
    return type('CPerform', (oBase,), dBody)


def _monster_perform(decl, dSpec, sModName, Action, Halt, End):
    """怪物技能的 CPerform：基于 cl_perform.monsterpf.CPerform（m_PFType = PF_TYPE_MONSTERACT、m_CheckForbid = FORBID_MONSTERPF；
    CAgent.Attack 只放这种类型）。m_BaseAttrData 照原版怪物技能的五个键：AI 与行为树按 AttDistance 选技能（CalAttr 直接下标取），
    ColdTime（1/100 秒）/ MaxCover 是冷却与充能，ChargeTime / DebuffProb 为 0（m_CacheAttr 里的键必须在这里）。不装英雄技能的 CanUse（形态 / 资源 / 阻塞）。"""
    from . import _apply
    iSID = decl['sid']
    oBase = _game('cl_perform.monsterpf').CPerform
    dAttrs = dict(dSpec['attrs'])
    fMin, fMax = dSpec['range']
    dBaseAttr = {'ColdTime': int(round(dSpec['cooldown'] * 100)), 'AttDistance': fMax, 'ChargeTime': 0, 'DebuffProb': 0,
                 'MaxCover': dSpec['charges']}
    dBaseAttr.update(dAttrs.pop('m_BaseAttrData', {}))
    dBody = {
        '__module__': sModName,
        'm_SID': iSID,
        'm_Name': _apply._pick_name(decl['meta'].get('name')) or ('skill%d' % iSID),
        'm_ExtPerform': (),
        'm_HaltInfo': {},
        'm_IgnoreHalt': {},
        'm_ActionInfo': {1: Action},
        'm_HaltActionInfo': {1: Halt},
        'm_EndActionInfo': {1: End},
        'm_BaseAttrData': dBaseAttr,
        'm_ForbidRule': S.MONSTER_FORBID_RULE,
        'm_CacheAttr': list(S.MONSTER_CACHE_ATTR),
        '_gf_host': 'monster',
        '_gf_range': (fMin, fMax),        # 最近 / 最远施放距离（米）：@monster 的 PFAI 读它（AttDistance = 最远）
    }
    dBody.update(dAttrs)
    for sKey in dBody['m_CacheAttr']:
        if sKey not in dBody['m_BaseAttrData']:
            raise ValueError('skill %d: m_CacheAttr key %r must be in m_BaseAttrData (monsterpf.AttrCache reads it with CalAttr)' % (iSID, sKey))
    return type('CPerform', (oBase,), dBody)


def host_of(iSID):
    """平台 @skill 的 host（hero / monster；不是 @skill 返回 None）。"""
    dDecl = find_decl(iSID)
    if dDecl is None:
        return None
    return dDecl['meta'].get('host') or 'hero'


def reject_monster_skill(where, iSID):
    """英雄 / 形态引用的技能不能是怪物技能（它由怪物 AI 施放、服务器校验；SDK 构建期同一条规则）。"""
    if host_of(iSID) == 'monster':
        raise ValueError('%s: skill %d is a monster skill (@skill(host="monster")); heroes and modes cannot use it' % (where, iSID))


def kind_of(iSID):
    """平台 @skill 的 kind（不是 @skill 返回 None）。"""
    dDecl = find_decl(iSID)
    if dDecl is None:
        return None
    return (dDecl['meta'].get('kind') or 'active')


def check_free(iSID):
    oPerform = _game('cl_perform')
    oMod = oPerform.g_PerformModule.get(iSID)
    if oMod is not None and not getattr(oMod, OURS, False):
        raise ValueError('skill sid %d is already used by the game' % iSID)
    from . import _apply
    sPkg = _game('cl_perform.load').g_PerformPath.get(iSID)
    if sPkg is not None and sPkg != SKILL_PKG:
        raise ValueError('skill sid %d is already used by the game' % iSID)
    if _apply._platform().GetPerformPath(iSID):
        raise ValueError('skill sid %d is already used by the game' % iSID)


def prepare(decls):
    # 全部 @skill 先校验并建好模块（不写表）
    from . import _category
    _category.begin_round(d['sid'] for d in decls if d['kind'] == 'skill' and d['meta'].get('category') == 'career')
    for dDecl in decls:
        if dDecl['kind'] != 'skill':
            continue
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
    dInfo['charges'] = oCls.m_BaseAttrData.get('MaxCover')
    dInfo['interval'] = oCls.m_BaseAttrData.get('UseInterval')
    dInfo['nodes'] = [{'sid': c.m_SID, 'id': S.node_id(c.m_SID), 'kind': c._gf_kind, 'name': c._gf_name} for c in node_classes(oMod)]
    dInfo['kind'] = 'active'
    for dDecl in _registry.declarations('skill'):
        if dDecl['sid'] == sid and 'spec' in dDecl:
            dInfo['kind'] = dDecl['spec'].get('kind', 'active')
            dInfo['per_trajectory'] = dDecl['spec'].get('per_trajectory', False)
            if dDecl['spec'].get('host') == 'monster':
                dInfo['host'] = 'monster'
                dInfo['range'] = list(dDecl['spec']['range'])
                dInfo['att_distance'] = oCls.m_BaseAttrData.get('AttDistance')
                dInfo['cache_index'] = oMod.GetSkillCacheIndex()
    if dInfo['kind'] in S.WEAPON_KINDS:
        dInfo['bullet_use'] = getattr(oCls, 'm_BulletUse', None)
        dInfo['check_forbid'] = getattr(oCls, 'm_CheckForbid', None)
        dInfo['cache_index'] = oMod.GetSkillCacheIndex()
    return dInfo
