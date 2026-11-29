# 怪物 AI 声明（作者接口 gfmod.ai）：@monster(skeleton=...) 的嵌套类 `class AI(ai.Brain)` 生成游戏自己的数据，不自建行为树驱动。
#   * 技能选择 = 原版 PFAI（cl_betree/pfai/mobject.py CBasePerformAI 的子类）：每个 ai.use 一组 m_PFGroup {组: {0: [技能, 次数下限, 次数上限, 0]}}；
#     m_ChoosePFInfo[MONSTER_PFAI_CATCH] 的区间行由距离断点切段生成：原版 ChoosePFGroup 取"第一个"满足
#     minDis <= d <= maxDis、lo < HP% <= hi、阶段 in (0, m_Phase) 的行（字典插入次序），所以距离轴在所有招式的端点处切开，
#     每个（段, 阶段）一行，行里是覆盖这一段的招式（基础招式 + 该阶段 add 的招式；不累加前面阶段的 add）；声明了阶段就不用阶段 0。
#     端点上 d 恰好等于断点时按前一段（原版同样的"第一个匹配"）。
#   * 登记：cl_betree.pfai.g_PFAIModule[id] = 带 CPerformAI 属性的模块（GetPerformAI 先查这个缓存，绕开 ValidPFAI 与 import，
#     cl_betree/pfai/__init__.py:22）；id = 390000 + (怪物 sid - 40000)，即 390010–399999（PFAI id 不上网；原版最大 300127）。经 _tables 写，
#     一轮出错整轮还原；begin_round 先撤掉上一轮登记的（日志从 begin_round 之前就开始记）。
#   * when：按招式（组）判断——原版的 m_CheckPFCanUse 按技能号、只认首招，同一技能的两个招式分不开，所以覆盖 UpdateGroupCanUse：
#     原版判完可用性后，对仍可用、带 when 的组调 when(怪物 Unit, 目标 Unit)，假 / 抛异常（GFDIAG mai when-error）就把这组标成不可用。
#   * 阶段：每个阶段一个原生被动（cl_platformdata/pc/passive/p4153.py 的结构）：启用时 CommonListenHPThreshold(下一阶段的血量%, HP_RADIO_SUB, 组 0)，
#     回调 EventCBSetPhase(下一阶段)；最后一个阶段也有被动（SetPhase 只启用 m_PhasePF 里存在的被动，并且只在那时发 MSG_WAR_SWITCH_PHASE，
#     cl_monster/mobject.py:261-279）。cooldown_scale：该阶段被动启用期间 CommonChangePerformAttr(技能, 'ColdTime', 万分比)（生命周期停用时游戏自己撤销）。
#     on_enter(怪物 Unit)：该阶段被动启用时调。m_DieDisable = 0（同 p4153）。
#   * 体型 scale：一个常驻被动（进 m_PerformList），照原版 s9monsterseal/p52806.py：监听 MSG_WAR_ENTERSCENE，回调 CommonSetMonsterModelSize(百分比, 1)
#     （InitMonster 在 InitPerform 之前把 Scale 设成 100、此时怪物还没进场景；SetModelScale 要在进场景后做，GS2CPropChange 下发给客户端）。
#   * 生成被动的号：35000–37999（全库 g_PerformPath 与 p<号>.py 在这一段都没有；与 @passive 18500–19999、怪物技能 46000–49999 不重叠），
#     每轮按怪物 sid 升序依次分配，跳过游戏 / 其它声明占用的号（_perform.check_perform_free）。网络里 perform 号 2 字节，在范围内。
#   * DODGE（躲避组）不生成：ChoosePFGroup(DODGE) 在 m_ChoosePFInfo 没有这一类时直接返回 {}。
# sense / keep_distance 写进 m_ExtraAIArgs（InitMonsterData 最后合并，resdata.py:118-120）：关卡线路的 CustomAI 几乎每一项都写了
# ViewR / ViewAngle / GuardDis / SearchDis（levelconf 29102 项里 29095 项），写在 m_AIConfig 里会被线路盖掉。代价：代码刷出的怪
# （房间挑战、障碍物变怪、召唤……走 GetAIConfParam(HATESEARCH) 的路径）原版靠线路字典里的 ViewR 99 / GuardDis 99 直接找人，
# 声明了 sense 的 mod 怪在这些场合也按 sense；想全图找人就不写 sense（或写大）。线路里写 AIMethod 不会换掉我们的树：
# m_BetreeMap = {'Default': {0: 树}, 'Common': {}}，GetMonsterBetree 总是返回 (0, 树)，于是 GetAITempParam(0) 只并入默认档位
# （游击 / 掩体参数，不含感知键），HATESEARCH 档位不会在 m_ExtraAIArgs 之后并入。
import re
import traceback
import types

from . import _ctx
from . import _effect
from . import _log
from . import _perform
from . import _registry
from . import _tables

KIND = 'mai'
PKG = 'gfmods_gen.mai'
OURS = '_gfmod'
PFAI_BASE = 390000
MONSTER_SID_BASE = 40000
GEN_SID_MIN, GEN_SID_MAX = 35000, 37999
GROUP_BASE = 1001
DIS_MAX = 99.0
MAX_PHASES = 8
SENSE_KEYS = {'view': 'ViewR', 'angle': 'ViewAngle', 'guard': 'GuardDis', 'search': 'SearchDis'}
TREE_RE = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)+$')
TREE_PKG = 'cl_betreedata'

g_PFAI = {}          # 本轮登记的 PFAI id -> 怪物 sid
g_Passives = {}      # 本轮登记的生成被动号 -> (怪物 sid, 'phase<N>' | 'scale')


def _game(name):
    return _perform.game(name)


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def diag(key, text, limit=_effect.DIAG_MAX):
    _effect.diag(KIND, key, text, limit)


# ---- 作者接口 ----
class Move(object):
    """ai.use(...) 的结果：一个招式 = PFAI 的一组。"""
    __slots__ = ('sid', 'weight', 'dist', 'repeat', 'when')

    def __init__(self, sid, weight, dist, repeat, when):
        self.sid, self.weight, self.dist, self.repeat, self.when = sid, weight, dist, repeat, when

    def __repr__(self):
        return 'ai.use(%r, weight=%r, dist=%r, repeat=%r%s)' % (self.sid, self.weight, self.dist, self.repeat, ', when=...' if self.when else '')


class Phase(object):
    """ai.phase(...) 的结果：血量降到 hp_below（0–1）以下进入的阶段。"""
    __slots__ = ('hp_below', 'add', 'cooldown_scale', 'on_enter')

    def __init__(self, hp_below, add, cooldown_scale, on_enter):
        self.hp_below, self.add, self.cooldown_scale, self.on_enter = hp_below, add, cooldown_scale, on_enter

    def __repr__(self):
        return 'ai.phase(hp_below=%r, add=%r, cooldown_scale=%r)' % (self.hp_below, self.add, self.cooldown_scale)


def use(sid, weight=10, dist=(0, DIS_MAX), repeat=(1, 1), when=None):
    # 招式：技能 sid（@skill(host="monster") 或原版怪物技能），weight 权重，dist=(近, 远) 与目标的水平距离（米），
    # repeat=(下限, 上限) 这次放几下（原版 Attack 随机取，作为 BallisticType 传给技能），when(怪物, 目标) -> bool 额外条件
    return Move(sid, weight, dist, repeat, when)


def phase(hp_below, add=(), cooldown_scale=None, on_enter=None):
    # 阶段：血量 <= hp_below 时进入；add：这一阶段追加的招式（在基础招式之外，不含前面阶段的）；
    # cooldown_scale：这一阶段技能冷却乘的倍数（0.6 = 冷却变成 60%）；on_enter(怪物)：进入时调
    return Phase(hp_below, add, cooldown_scale, on_enter)


class Brain(object):
    """class AI(ai.Brain)：sense / keep_distance / moves / phases / tree。"""
    sense = None              # {"view": 视野半径, "angle": 视角, "guard": 警戒距离, "search": 搜索距离} -> ViewR / ViewAngle / GuardDis / SearchDis
    keep_distance = None      # (近, 远) -> FightMinDis / FightMaxDis（缺省沿用骨架的）
    moves = ()                # [ai.use(...)]
    phases = ()               # [ai.phase(...)]，hp_below 严格递减
    tree = None               # 原版行为树名（cl_betreedata 下，如 "MonsterNear.SmallNearFsm"）；缺省沿用骨架的


class Api(object):
    """gfmod.ai"""
    Brain = Brain
    Move = Move
    Phase = Phase
    use = staticmethod(use)
    phase = staticmethod(phase)


# ---- 技能引用 ----
def check_skill(iSkill, sWhere):
    """招式的技能必须是怪物技能：本轮的 @skill(host="monster")、由原版怪物技能派生的 @attack，或游戏自己的怪物技能（m_PFType == PF_TYPE_MONSTERACT，
    怪物 Attack 只放这一类，cl_betree/monsteragent.py:4219）。返回 'skill' / 'attack' / 'game'。"""
    if not _is_int(iSkill) or iSkill <= 0:
        raise ValueError('%s: skill must be a skill sid, got %r' % (sWhere, iSkill))
    for d in _registry.declarations('skill'):
        if d['sid'] == iSkill:
            if (d['meta'] or {}).get('host') != 'monster':
                raise ValueError('%s: skill %d is a @skill without host="monster" (a hero skill); monster moves need @skill(host="monster")'
                                 % (sWhere, iSkill))
            return 'skill'
    oPerform = _game('cl_perform')
    iType = getattr(_game('cl_commondefines'), 'PF_TYPE_MONSTERACT', None)
    for d in _registry.declarations('attack'):
        if d['sid'] == iSkill:
            oBase = oPerform.GetPerformModule(d['base'])
            if oBase is None or (iType is not None and getattr(oBase, 'm_PFType', None) != iType):
                raise ValueError('%s: skill %d is an @attack whose base %r is not a game monster skill' % (sWhere, iSkill, d['base']))
            return 'attack'
    oCls = oPerform.GetPerformModule(iSkill)
    if oCls is None:
        raise ValueError('%s: skill %d not found (needs @skill(host="monster") in a loaded mod, or a game monster skill)' % (sWhere, iSkill))
    oMod = oPerform.g_PerformModule.get(iSkill)
    if oMod is not None and _perform.is_ours(oMod):
        raise ValueError('%s: skill %d was generated by a mod that is not loaded this round' % (sWhere, iSkill))
    if iType is not None and getattr(oCls, 'm_PFType', None) != iType:
        raise ValueError('%s: skill %d is not a monster skill (m_PFType %r, monsters only cast PF_TYPE_MONSTERACT)'
                         % (sWhere, iSkill, getattr(oCls, 'm_PFType', None)))
    return 'game'


# ---- 校验与规范化 ----
def _pair(v, sWhat, sWhere, ints=False):
    if not isinstance(v, (list, tuple)) or len(v) != 2 or not all((_is_int(x) if ints else _num(x)) for x in v):
        raise ValueError('%s: %s must be a pair (low, high) of %s, got %r' % (sWhere, sWhat, 'integers' if ints else 'numbers', v))
    return v[0], v[1]


def _move(m, sWhere):
    if not isinstance(m, Move):
        raise ValueError('%s: moves / add must contain ai.use(...), got %r' % (sWhere, m))
    sWhere = '%s skill %r' % (sWhere, m.sid)
    check_skill(m.sid, sWhere)
    if not _is_int(m.weight) or m.weight <= 0:
        raise ValueError('%s: weight must be a positive integer, got %r' % (sWhere, m.weight))
    lo, hi = _pair(m.dist, 'dist', sWhere)
    if not 0 <= lo < hi:
        raise ValueError('%s: dist must be 0 <= near < far, got %r' % (sWhere, m.dist))
    rlo, rhi = _pair(m.repeat, 'repeat', sWhere, ints=True)
    if not 1 <= rlo <= rhi:
        raise ValueError('%s: repeat must be 1 <= low <= high, got %r' % (sWhere, m.repeat))
    if m.when is not None and not callable(m.when):
        raise ValueError('%s: when must be callable(monster, target) or None' % sWhere)
    return {'sid': m.sid, 'weight': m.weight, 'lo': float(lo), 'hi': float(hi), 'rep': (rlo, rhi), 'when': m.when}


def _moves(lMoves, sWhere, bAllowEmpty):
    if not isinstance(lMoves, (list, tuple)):
        raise ValueError('%s must be a list of ai.use(...)' % sWhere)
    if not lMoves and not bAllowEmpty:
        raise ValueError('%s: at least one ai.use(...) is required' % sWhere)
    return [_move(m, sWhere) for m in lMoves]


def _sense(dSense, sWhere):
    if dSense is None:
        return {}
    if not isinstance(dSense, dict):
        raise ValueError('%s: sense must be a dict like {"view": 30, "angle": 90, "guard": 30, "search": 30}' % sWhere)
    dOut = {}
    for k, v in dSense.items():
        if k not in SENSE_KEYS:
            raise ValueError('%s: sense has no key %r (keys: %s)' % (sWhere, k, ', '.join(sorted(SENSE_KEYS))))
        if not _num(v) or v <= 0 or (k == 'angle' and v > 360):
            raise ValueError('%s: sense[%r] must be a positive number%s, got %r' % (sWhere, k, ' <= 360' if k == 'angle' else '', v))
        dOut[SENSE_KEYS[k]] = v
    return dOut


def check_tree(sTree, sWhere):
    """原版行为树名：cl_betreedata.<名> 能导入且有 data 字典，不是本平台生成的模块。"""
    if not isinstance(sTree, str) or not TREE_RE.match(sTree):
        raise ValueError('%s: tree must be a game behavior tree name like "MonsterNear.SmallNearFsm", got %r' % (sWhere, sTree))
    try:
        oMod = _game('%s.%s' % (TREE_PKG, sTree))
    except ImportError:
        raise ValueError('%s: behavior tree %r not found under %s' % (sWhere, sTree, TREE_PKG))
    if not isinstance(getattr(oMod, 'data', None), dict) or _perform.is_ours(oMod):
        raise ValueError('%s: %r is not a game behavior tree (needs a module with a data dict)' % (sWhere, sTree))
    return sTree


def collect(iMonster, oAI):
    """校验 class AI 并规范化成 spec（不写表）。"""
    sWhere = 'monster %d AI' % iMonster
    if not isinstance(oAI, type):
        raise ValueError('%s: AI must be a class (class AI(ai.Brain))' % sWhere)
    lBase = _moves(getattr(oAI, 'moves', ()), '%s moves' % sWhere, False)
    lPhases = getattr(oAI, 'phases', ()) or ()
    if not isinstance(lPhases, (list, tuple)) or len(lPhases) > MAX_PHASES:
        raise ValueError('%s: phases must be a list of at most %d ai.phase(...)' % (sWhere, MAX_PHASES))
    lOut = []
    iLast = 100
    for i, p in enumerate(lPhases):
        sP = '%s phase %d' % (sWhere, i + 2)
        if not isinstance(p, Phase):
            raise ValueError('%s: phases must contain ai.phase(...), got %r' % (sWhere, p))
        if not _num(p.hp_below) or not 0 < p.hp_below < 1:
            raise ValueError('%s: hp_below must be a number between 0 and 1, got %r' % (sP, p.hp_below))
        iPct = int(round(p.hp_below * 100))
        if not 1 <= iPct < iLast:
            raise ValueError('%s: hp_below must be strictly decreasing across phases (whole percents), got %r' % (sP, p.hp_below))
        iLast = iPct
        if p.cooldown_scale is not None and (not _num(p.cooldown_scale) or p.cooldown_scale <= 0):
            raise ValueError('%s: cooldown_scale must be a positive number or None, got %r' % (sP, p.cooldown_scale))
        if p.on_enter is not None and not callable(p.on_enter):
            raise ValueError('%s: on_enter must be callable(monster) or None' % sP)
        iRatio = 0 if p.cooldown_scale is None else int(round((p.cooldown_scale - 1) * 10000))
        lOut.append({'pct': iPct, 'moves': _moves(p.add, '%s add' % sP, True), 'cd_ratio': iRatio, 'on_enter': p.on_enter})
    keep = getattr(oAI, 'keep_distance', None)
    if keep is not None:
        lo, hi = _pair(keep, 'keep_distance', sWhere)
        if not 0 <= lo <= hi:
            raise ValueError('%s: keep_distance must be 0 <= near <= far, got %r' % (sWhere, keep))
        keep = (lo, hi)
    sTree = getattr(oAI, 'tree', None)
    if sTree is not None:
        check_tree(sTree, sWhere)
    iGroup = GROUP_BASE
    for m in lBase + [m for p in lOut for m in p['moves']]:
        m['group'] = iGroup
        iGroup += 1
    lSkills = []
    for m in lBase + [m for p in lOut for m in p['moves']]:
        if m['sid'] not in lSkills:
            lSkills.append(m['sid'])
    return {'moves': lBase, 'phases': lOut, 'sense': _sense(getattr(oAI, 'sense', None), sWhere), 'keep': keep, 'tree': sTree,
            'skills': lSkills}


def all_moves(spec):
    return spec['moves'] + [m for p in spec['phases'] for m in p['moves']]


def phase_count(spec):
    """阶段总数（基础阶段 1 + 声明的阶段）；没有声明阶段为 0（不生成阶段被动，区间行用阶段 0）。"""
    return len(spec['phases']) + 1 if spec['phases'] else 0


def choose_rows(spec):
    """m_ChoosePFInfo[MONSTER_PFAI_CATCH]：{(近, 远, -1, 100, -1, 100, 阶段): [{'choose': {组: 权重}}]}，次序 = 阶段、距离段升序。"""
    lAll = all_moves(spec)
    lBreaks = sorted(set([m['lo'] for m in lAll] + [m['hi'] for m in lAll]))
    lSegs = list(zip(lBreaks, lBreaks[1:]))
    if spec['phases']:
        lSets = [(1, spec['moves'])] + [(i + 2, spec['moves'] + p['moves']) for i, p in enumerate(spec['phases'])]
    else:
        lSets = [(0, spec['moves'])]
    dRows = {}
    for iPhase, lMoves in lSets:
        for a, b in lSegs:
            dChoose = {}
            for m in lMoves:
                if m['lo'] <= a and b <= m['hi']:
                    dChoose[m['group']] = m['weight']
            if dChoose:
                dRows[(a, b, -1, 100, -1, 100, iPhase)] = [{'choose': dChoose}]
    return dRows


# ---- 生成 PFAI ----
def pfai_id(iMonster):
    return PFAI_BASE + iMonster - MONSTER_SID_BASE


def _pfai_pkg():
    return _game('cl_betree.pfai')


def check_pfai_free(iPfai, iMonster):
    oMod = _pfai_pkg().g_PFAIModule.get(iPfai)
    if oMod is not None and not getattr(oMod, OURS, False):
        raise ValueError('monster %d: PFAI id %d is already used by the game' % (iMonster, iPfai))
    P = _perform._platform()
    oValid = getattr(P, 'ValidPFAI', None)
    if oValid is not None and oValid(iPfai):
        raise ValueError('monster %d: PFAI id %d is already used by the game (ValidPFAI)' % (iMonster, iPfai))


def gate_when(oAI, oOwner, dPFGroup, dExtraInfo):
    """原版 UpdateGroupCanUse 之后：带 when 的组按 when(怪物, 目标) 再筛一遍（只对原版判为可用的组调作者函数）。"""
    dWhen = oAI.m_GfWhen
    oMe = oTarget = None
    for iGroup in dPFGroup:
        fn = dWhen.get(iGroup)
        if fn is None or not oAI.m_CanUsePF.get(iGroup):
            continue
        if oMe is None:
            oMe, oTarget = _ctx.unit(oOwner), _ctx.unit(dExtraInfo.get('Enemy'))
        try:
            bOk = bool(fn(oMe, oTarget))
        except Exception:
            bOk = False
            diag('when-error-%d-%d' % (oAI.m_SID, iGroup), 'when-error pfai=%d monster=%d group=%d skill=%d owner=%s\n%s'
                 % (oAI.m_SID, oAI.m_GfMonster, iGroup, oAI.m_PFGroup[iGroup][0][0], getattr(oOwner, 'm_ID', '?'), traceback.format_exc()), 20)
        if not bOk:
            oAI.m_CanUsePF[iGroup] = {}


def _note_choose(oAI, oOwner, iType):
    iGroup = oAI.m_CurGroup
    lFirst = oAI.m_PFGroup.get(iGroup, {}).get(0) or [None]
    diag('choose-%d' % oAI.m_SID, 'choose pfai=%d monster=%d owner=%s type=%s phase=%s group=%s skill=%s'
         % (oAI.m_SID, oAI.m_GfMonster, getattr(oOwner, 'm_ID', '?'), iType, getattr(oOwner, 'm_Phase', '?'), iGroup, lFirst[0]), 30)


def build_pfai(spec, iMonster, iPfai):
    """生成 CPerformAI（原版 CBasePerformAI 的子类）与装它的模块对象。"""
    D = _game('cl_commondefines')
    oBase = _game('cl_betree.pfai.mobject').CBasePerformAI
    dGroup, dOf, dCheck, dWhen = {}, {}, {}, {}
    for m in all_moves(spec):
        g = m['group']
        dGroup[g] = {0: [m['sid'], m['rep'][0], m['rep'][1], 0]}
        dOf.setdefault(m['sid'], []).append(g)
        dCheck[g] = D.PF_GROUP_CHECK_FIRST
        if m['when'] is not None:
            dWhen[g] = m['when']

    def UpdateGroupCanUse(self, oOwner, dPFGroup, dExtraInfo):
        oBase.UpdateGroupCanUse(self, oOwner, dPFGroup, dExtraInfo)
        if self.m_GfWhen:
            gate_when(self, oOwner, dPFGroup, dExtraInfo)

    def ChoosePFGroup(self, oOwner, iType, dExtraInfo):
        dChosen = oBase.ChoosePFGroup(self, oOwner, iType, dExtraInfo)
        if dChosen:
            _note_choose(self, oOwner, iType)
        return dChosen

    sName = '%s.pfai%d' % (PKG, iPfai)
    oCls = type('CPerformAI', (oBase,), {
        '__module__': sName,
        'm_SID': iPfai,
        'm_Name': 'gfmod monster %d' % iMonster,
        'm_PFGroup': dGroup,
        'm_GroupOfPF': dOf,                       # cl_action / cl_condition 直接读（cl_action/__init__.py:1990、cl_condition/__init__.py:811）
        'm_ChoosePFInfo': {D.MONSTER_PFAI_CATCH: choose_rows(spec)},
        'm_CheckPFCanUse': {},
        'm_CheckPFCanUseByDifficulty': {},
        'm_UseBulletPF': (),
        'm_FillBulletData': (),                   # 基类缺省 (7136, 15, 3) 会让怪物凭空放 7136（KeepBulletFill）
        'm_PFGroupCheck': dCheck,                 # 每一组都要有（UpdateGroupCanUse 直接下标取）
        'm_GfMonster': iMonster,
        'm_GfWhen': dWhen,
        'UpdateGroupCanUse': UpdateGroupCanUse,
        'ChoosePFGroup': ChoosePFGroup,
        OURS: True,
    })
    oMod = types.ModuleType(sName)
    oMod.CPerformAI = oCls
    setattr(oMod, OURS, True)
    return oMod


# ---- 生成的被动（阶段 / 体型） ----
def _free(iSid):
    try:
        _perform.check_perform_free(iSid, KIND, PKG)
    except ValueError:
        return False
    return True


def allocate(decls):
    """给本轮每只 skeleton 怪物分配生成被动的号：阶段被动（声明了阶段时每个阶段一个）+ 体型被动（scale != 1）。按怪物 sid 升序、从 35000 起依次取空号。"""
    iNext = GEN_SID_MIN
    for d in sorted((d for d in decls if d['kind'] == 'monster' and d['meta'].get('skeleton') is not None), key=lambda d: d['sid']):
        iCount = d.get('mai_need', 0)
        lSids = []
        while len(lSids) < iCount:
            if iNext > GEN_SID_MAX:
                raise ValueError('monster %d: no free generated passive sid left in %d-%d' % (d['sid'], GEN_SID_MIN, GEN_SID_MAX))
            if _free(iNext):
                lSids.append(iNext)
            iNext += 1
        d['mai_sids'] = lSids


def _passive_body(iSid, sName, dEnable, dCb):
    return {
        'm_SID': iSid, 'm_Name': sName, 'm_MaxLevel': 1, 'm_MaxStack': 1, 'm_ExtPerform': (),
        'm_EnableActionInfo': dEnable, 'm_DisableActionInfo': {}, 'm_ColdDownCBActionInfo': {},
        'm_CBFuncAction': dCb, 'm_BaseArgData': {}, 'm_RefreshFunc': {}, 'm_DieDisable': 0,
    }


def _new_passive(iSid, sName, dEnable, dCb):
    oMod = _perform.new_module(PKG, 'p%d' % iSid, KIND)
    oBase = _game('cl_perform.passive').CPerform
    oMod.CPerform = _perform.make_class('CPerform', oBase, oMod.__name__, _passive_body(iSid, sName, dEnable, dCb))
    return oMod


def _phase_passive(spec, iMonster, iPhase, iSid):
    nPhases = phase_count(spec)
    dNext = spec['phases'][iPhase - 1] if iPhase < nPhases else None      # 进入下一阶段的条件（spec['phases'][k] 是阶段 k + 2）
    dThis = spec['phases'][iPhase - 2] if iPhase >= 2 else None
    lSkills = list(spec['skills'])

    def Enable(oWarrior, oLifeCycle):
        A_ = _game('cl_action')
        try:
            if dNext is not None:
                A_.CommonListenHPThreshold(oWarrior, oLifeCycle, dNext['pct'], _game('cl_commondefines').HP_RADIO_SUB, 0)
            if dThis is not None and dThis['cd_ratio']:
                for iSkill in lSkills:
                    A_.CommonChangePerformAttr(oWarrior, oLifeCycle, iSkill, 'ColdTime', dThis['cd_ratio'], 0)
        except Exception:
            _log.write('GFDIAG mai phase-enable-error monster=%d phase=%d\n%s' % (iMonster, iPhase, traceback.format_exc()))
        try:
            iMax = oWarrior.QueryAttr('HPMax')
            sHp = '%d%%' % (oWarrior.HP() * 100 // iMax) if iMax else '?'
        except Exception:
            sHp = '?'
        diag('phase-%d-%d' % (iMonster, iPhase), 'phase monster=%d owner=%s phase=%d/%d hp=%s next_at=%s cooldown_ratio=%s'
             % (iMonster, getattr(oWarrior, 'm_ID', '?'), iPhase, nPhases, sHp, '%d%%' % dNext['pct'] if dNext else '-',
                dThis['cd_ratio'] if dThis else 0), 20)
        if dThis is not None and dThis['on_enter'] is not None:
            _effect.call_author(KIND, 'monster=%d phase=%d on_enter' % (iMonster, iPhase), dThis['on_enter'], _ctx.unit(oWarrior))

    dCb = {}
    if dNext is not None:
        def ToNext(oEventCB, oWarrior):
            _game('cl_evact').EventCBSetPhase(oWarrior, oEventCB, iPhase + 1)
        dCb[0] = ToNext
    return _new_passive(iSid, 'gfmod monster %d phase %d' % (iMonster, iPhase), {1: Enable}, dCb)


def _scale_passive(iMonster, iSid, iScale):
    def Enable(oWarrior, oLifeCycle):
        _game('cl_action').CommonListenMsgCallBack(oWarrior, oLifeCycle, _game('cl_msgcenter').MSG_WAR_ENTERSCENE, -1, 0, 0, 0)

    def OnEnterScene(oEventCB, oWarrior):
        try:
            _game('cl_action').CommonSetMonsterModelSize(oWarrior, oEventCB.GetCBLifeCycle(), iScale, 1)
        except Exception:
            _log.write('GFDIAG mai scale-error monster=%d scale=%d\n%s' % (iMonster, iScale, traceback.format_exc()))
            return
        diag('scale-%d' % iMonster, 'scale monster=%d owner=%s scale=%d%%' % (iMonster, getattr(oWarrior, 'm_ID', '?'), iScale), 20)
    return _new_passive(iSid, 'gfmod monster %d scale' % iMonster, {1: Enable}, {0: OnEnterScene})


def passives_needed(spec, iScale):
    return phase_count(spec) + (1 if iScale != 100 else 0)


def build_passives(spec, iMonster, lSids, iScale):
    """[(号, 模块, 用途)]：阶段被动在前（阶段 1..N），体型被动最后。"""
    lOut = []
    nPhases = phase_count(spec)
    for i in range(nPhases):
        lOut.append((lSids[i], _phase_passive(spec, iMonster, i + 1, lSids[i]), 'phase%d' % (i + 1)))
    if iScale != 100:
        iSid = lSids[nPhases]
        lOut.append((iSid, _scale_passive(iMonster, iSid, iScale), 'scale'))
    return lOut


# ---- 每轮 ----
def begin_round():
    """撤掉上一轮登记的 PFAI（本轮仍声明的会在写表阶段重新登记；经 _tables 写，失败的一轮随日志还原）。"""
    import sys
    oPkg = sys.modules.get('cl_betree.pfai')
    if oPkg is not None:
        dCur = getattr(oPkg, 'g_PFAIModule', None) or {}
        lOurs = [k for k, v in dCur.items() if getattr(v, OURS, False)]
        if lOurs:
            _tables.set_attr(oPkg, 'g_PFAIModule', dict((k, v) for k, v in dCur.items() if k not in lOurs))
    g_PFAI.clear()
    g_Passives.clear()


def register(iMonster, built):
    """写表阶段：生成被动进 g_PerformModule / g_PerformPath，PFAI 进 g_PFAIModule。"""
    iPfai, oPfaiMod = built['pfai']
    for iSid, oMod, sRole in built['passives']:
        _perform.register_perform(oMod, PKG, iSid, KIND)
        g_Passives[iSid] = (iMonster, sRole)
    _tables.set_item(_pfai_pkg(), 'g_PFAIModule', iPfai, oPfaiMod)
    g_PFAI[iPfai] = iMonster
    oCls = oPfaiMod.CPerformAI
    spec = built['spec']
    diag('register-%d' % iMonster, 'register monster=%d pfai=%d tree=%s groups=%s rows=%d when=%s phases=%s passives=%s'
         % (iMonster, iPfai, built['tree'], ','.join('%d:%d' % (g, v[0][0]) for g, v in sorted(oCls.m_PFGroup.items())),
            len(oCls.m_ChoosePFInfo[_game('cl_commondefines').MONSTER_PFAI_CATCH]), ','.join(str(g) for g in sorted(oCls.m_GfWhen)) or '-',
            phase_count(spec), ','.join('%d:%s' % (s, r) for s, _, r in built['passives']) or '-'), 20)


def inspect(iMonster):
    iPfai = pfai_id(iMonster)
    oMod = _pfai_pkg().g_PFAIModule.get(iPfai)
    dInfo = {'pfai': iPfai, 'registered': bool(oMod is not None and getattr(oMod, OURS, False))}
    if not dInfo['registered']:
        return dInfo
    oCls = oMod.CPerformAI
    iCatch = _game('cl_commondefines').MONSTER_PFAI_CATCH
    dInfo['groups'] = dict((str(g), list(v[0][:3])) for g, v in sorted(oCls.m_PFGroup.items()))
    dInfo['rows'] = [{'dist': [k[0], k[1]], 'phase': k[6], 'choose': dict((str(g), w) for g, w in v[0]['choose'].items())}
                     for k, v in oCls.m_ChoosePFInfo[iCatch].items()]
    dInfo['when_groups'] = sorted(oCls.m_GfWhen)
    dInfo['passives'] = dict((str(s), r) for s, (m, r) in sorted(g_Passives.items()) if m == iMonster)
    return dInfo
