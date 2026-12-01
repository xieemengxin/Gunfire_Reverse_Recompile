# @mode：英雄的形态（姿态）。逻辑层权威：
#   * 形态状态记在英雄对象上（_gfmod_mode）；进入 / 退出由形态的 enter 技能切换（客户端：形态外按 enter 键 = 进入，形态内按退出键 = 同一个技能，逻辑层按当前状态切换）。
#   * 形态内禁止的原版操作（forbid）用逻辑层自己的禁止机制：登记一条 mod 自己的禁止规则（cl_forbid.g_Rule2Forbid 新行），进入时 Forbid、退出时 UnForbid；
#     这些操作（开火、换枪、开镜……）的请求在逻辑层被拒。客户端另在输入入口拦截（加载器），不让原版先播动作。
#   * 只属于形态的技能（keys 里的技能）：CanUse 时英雄不在这个形态就失败。
#   * 死亡、离开场景（换关）时自动退出。
#   * 缺省形态（@hero(default_mode=)，常驻形态）：英雄进入场景后（cl_hero.CBaseHero.EnterScene，cl_hero/__init__.py:1391；每次 Goto 都调，
#     cl_world.py:366）与复活后（cl_hero.CBaseHero.OnRelife，cl_hero/__init__.py:1806；CWarrior.Relife 在解除死亡禁止后调它，cl_warrior.py:1603）自动进入；
#     死亡 / 离场照旧退出（Forbid 与 UnForbid 成对）。从别的形态用切换技能退出时回到缺省形态。
#   * 没有 enter 的形态没有切换技能，只能是挂它的英雄的缺省形态。
#   * 状态变化广播给场景里所有客户端：GS2CMonsterActionSM(英雄, 1, "gfmod:mode:<id>:<0|1>", 0)，加载器拦下这个 Trigger 名（与击飞同一条通道）。
import re

from . import _log
from . import _registry
from . import _skillspec as S
from . import _tables

ATTR = '_gfmod_mode'
MESSAGE = 'gfmod:mode:%s:%d'
RULE_BASE = 19000          # mod 形态的禁止规则号：19000 起，按形态 id 排序编号（不与原版规则号重叠）
ID_RE = r'^[a-z][a-z0-9_]{0,23}$'

g_Rules = {}               # 形态 id -> 禁止规则号（本轮登记的）
g_OwnRules = set()
g_SkillModes = {}          # 技能 SID -> 只能在这些形态内放
g_Enter = {}               # enter 技能 SID -> 形态 id


def _game(name):
    import importlib
    return importlib.import_module(name)


def collect(decl):
    if 'spec' in decl:
        return decl['spec']
    sId = decl['sid']
    dMeta = decl['meta']
    if not isinstance(sId, str) or not re.match(ID_RE, sId):
        raise ValueError('mode %r: id must be lower-case letters / digits / _ (1-24 chars, starting with a letter)' % (sId,))
    sWhere = 'mode %s' % sId
    iEnter = dMeta.get('enter')
    if iEnter is not None and (isinstance(iEnter, bool) or not isinstance(iEnter, int)):
        raise ValueError('%s: enter must be the SID of a @skill (the enter / exit toggle skill), or omitted for a default-only mode' % sWhere)
    sExit = dMeta.get('exit_key')
    if iEnter is None and sExit is not None:
        raise ValueError('%s: exit_key needs an enter skill (a mode without enter has no toggle skill to cast)' % sWhere)
    if sExit is not None and not S.key_ok(sExit, True):
        raise ValueError('%s: exit_key %r is not allowed' % (sWhere, sExit))
    try:
        lForbid = S.check_mode_forbid(sWhere, dMeta.get('forbid'))
        dKeys = {}
        for sKey, oVal in sorted((dMeta.get('keys') or {}).items()):
            dKeys[sKey] = S.check_key_binding(sWhere, sKey, oVal)
        dShow = S.check_show(sWhere, dMeta.get('show'), S.MODE_SHOW_EVENTS)
    except S.SpecError as e:
        raise ValueError(str(e))
    if not isinstance(dMeta.get('keys') or {}, dict):
        raise ValueError('%s: keys must be {key: skill sid or {"skill": sid, "fallback": ...}}' % sWhere)
    if sExit is not None and sExit in dKeys:
        raise ValueError('%s: exit_key %s is also bound in keys' % (sWhere, sExit))
    oCross = dMeta.get('crosshair')        # 形态准星只有客户端用（构建时已逐项校验）；逻辑层只认得它、不用它
    if oCross is not None and not isinstance(oCross, dict):
        raise ValueError('%s: crosshair must be a dict like {"style": "ring", "skill": SID}' % sWhere)
    oBase = S.crosshair_base(oCross)
    if isinstance(oBase, dict) and oBase.get('style') == 'pips':
        # pips 样式的参数表在规格里：与 SDK 构建时同一个校验函数（加载器读生成的 Spec.Crosshair），写错在这里同样报出
        try:
            S.check_crosshair_pips('%s 的 crosshair' % sWhere, oBase, [d['skill'] for d in dKeys.values()])
        except S.SpecError as e:
            raise ValueError(str(e))
    decl['spec'] = {'enter': iEnter, 'exit_key': sExit, 'forbid': lForbid, 'keys': dKeys, 'show': dShow}
    return decl['spec']


def prepare(decls):
    from . import _skill
    g_SkillModes.clear()
    g_Enter.clear()
    lModes = sorted((d for d in decls if d['kind'] == 'mode'), key=lambda d: d['sid'])
    dSkills = set(d['sid'] for d in decls if d['kind'] == 'skill')
    for dDecl in lModes:
        dSpec = collect(dDecl)
        sId = dDecl['sid']
        if dSpec['enter'] is None:
            # 没有切换技能：只能经缺省形态进入，所以必须是某个英雄的 default_mode（挂它的英雄逐个在 _hero.py 里查）
            if not any(d['kind'] == 'hero' and d['meta'].get('default_mode') == sId for d in decls):
                raise ValueError('mode %s: a mode without enter must be the default_mode of a hero' % sId)
        else:
            if dSpec['enter'] not in dSkills:
                raise ValueError('mode %s: enter skill %r must be declared with @skill' % (sId, dSpec['enter']))
            if dSpec['enter'] in g_Enter:
                raise ValueError('mode %s: enter skill %d is already the enter skill of mode %s' % (sId, dSpec['enter'], g_Enter[dSpec['enter']]))
            g_Enter[dSpec['enter']] = sId
        for sKey, dBind in dSpec['keys'].items():
            if dBind['skill'] not in dSkills:
                raise ValueError('mode %s: key %s skill %r must be declared with @skill' % (sId, sKey, dBind['skill']))
            if dBind['skill'] == dSpec['enter']:
                raise ValueError('mode %s: key %s is the enter skill; the exit key toggles it' % (sId, sKey))
            g_SkillModes.setdefault(dBind['skill'], set()).add(sId)
    _skill.g_ModeHooks['enter'] = g_Enter
    _skill.g_ModeHooks['required'] = g_SkillModes


def apply_mode(decl):
    dSpec = collect(decl)
    sId = decl['sid']
    lIds = sorted(d['sid'] for d in _registry.declarations('mode'))
    iRule = RULE_BASE + lIds.index(sId)
    oForbid = _game('cl_forbid')
    # g_OwnRules 记下我们自己登记过的规则号，整个进程内不清空：每局开始会重新 apply，
    # 那时 g_Rules 已被清空而表里还留着上一轮我们自己写的规则，不能把它当成“游戏已占用”（实机出过）。
    if iRule in oForbid.g_Rule2Forbid and sId not in g_Rules and iRule not in g_OwnRules:
        raise ValueError('mode %s: forbid rule %d is already used by the game' % (sId, iRule))
    dTypes = {}
    for sName in dSpec['forbid']:
        for iType in S.MODE_FORBID[sName]:
            dTypes[iType] = 1
    _tables.set_item(oForbid, 'g_Rule2Forbid', iRule, dTypes)
    g_Rules[sId] = iRule
    g_OwnRules.add(iRule)
    _log.write('GFDIAG mode register id=%s enter=%s rule=%d forbid=%s keys=%s'
               % (sId, '-' if dSpec['enter'] is None else dSpec['enter'], iRule, ','.join(dSpec['forbid']), ','.join('%s=%s' % (k, v['skill']) for k, v in sorted(dSpec['keys'].items()))))


def mode_of(oHero):
    return getattr(oHero, ATTR, None)


def _broadcast(oHero, sId, bOn):
    try:
        _game('cl_snetwar').GS2CMonsterActionSM(oHero, 1, MESSAGE % (sId, 1 if bOn else 0), 0.0)
    except Exception as e:
        _log.write('GFDIAG mode broadcast-error hero=%s: %s' % (getattr(oHero, 'm_ID', '?'), e))


def enter(oHero, sId, sWhy='skill'):
    sCur = mode_of(oHero)
    if sCur == sId:
        return False
    if sCur is not None:
        leave(oHero, 'switch')
    setattr(oHero, ATTR, sId)
    iRule = g_Rules.get(sId)
    if iRule is not None:
        oHero.Forbid(iRule, 'gfmod_mode_' + sId)
    _broadcast(oHero, sId, True)
    _log.write('GFDIAG mode enter hero=%s id=%s why=%s rule=%s' % (getattr(oHero, 'm_ID', '?'), sId, sWhy, iRule))
    _fire(oHero, sId, True)
    return True


def leave(oHero, sWhy='skill'):
    sCur = mode_of(oHero)
    if sCur is None:
        return False
    setattr(oHero, ATTR, None)
    iRule = g_Rules.get(sCur)
    if iRule is not None:
        try:
            oHero.UnForbid(iRule, 'gfmod_mode_' + sCur)
        except Exception as e:
            _log.write('GFDIAG mode unforbid-error hero=%s: %s' % (getattr(oHero, 'm_ID', '?'), e))
    _broadcast(oHero, sCur, False)
    _log.write('GFDIAG mode exit hero=%s id=%s why=%s' % (getattr(oHero, 'm_ID', '?'), sCur, sWhy))
    _fire(oHero, sCur, False)
    return True


g_Listeners = []           # fn(oHero, mode_id, entered)：资源条等跟随形态的机制挂在这里


def _fire(oHero, sId, bOn):
    for fn in list(g_Listeners):
        try:
            fn(oHero, sId, bOn)
        except Exception as e:
            _log.write('GFDIAG mode listener-error: %s' % e)


def default_of(oHero):
    """英雄的缺省形态 id（@hero(default_mode=)，声明时已校验在它的 modes 里）；不是 mod 英雄 / 没写为 None。"""
    from . import _hero
    dDecl = _hero.decl_of(getattr(oHero, 'm_SID', None))
    return dDecl['meta'].get('default_mode') if dDecl is not None else None


def enter_default(oHero, sWhy):
    sId = default_of(oHero)
    if sId is None:
        return False
    return enter(oHero, sId, sWhy)


def toggle(oSkill, iSID):
    """enter 技能的 Action：不在形态里就进入，在就退出（退出的不是缺省形态时回到缺省形态）。"""
    sId = g_Enter.get(iSID)
    if sId is None:
        return None
    oHero = oSkill.GetAttack() if hasattr(oSkill, 'GetAttack') else None
    if oHero is None:
        return None
    if mode_of(oHero) == sId:
        leave(oHero, 'toggle')
        if default_of(oHero) != sId:
            enter_default(oHero, 'default')
        return False
    enter(oHero, sId, 'toggle')
    return True


def allowed(oHero, iSID):
    """形态技能只能在形态内放：返回 None 表示允许，否则是原因。"""
    lModes = g_SkillModes.get(iSID)
    if not lModes:
        return None
    sCur = mode_of(oHero)
    if sCur in lModes:
        return None
    return 'not-in-mode(%s, current=%s)' % ('/'.join(sorted(lModes)), sCur)


def _on_die(orig, self, *args, **kwargs):
    oRet = orig(self, *args, **kwargs)
    if mode_of(self) is not None:
        leave(self, 'die')
    return oRet


def _on_leave_scene(orig, self, *args, **kwargs):
    if mode_of(self) is not None:
        leave(self, 'leave-scene')
    return orig(self, *args, **kwargs)


def _on_enter_scene(orig, self, *args, **kwargs):
    oRet = orig(self, *args, **kwargs)
    # 死着进场（换关时还没复活）不进入：复活时由 _on_relife 进入，"死亡期间不在形态里"与 _on_die 一致
    if not self.IsDead():
        enter_default(self, 'enter-scene')
    return oRet


def _on_relife(orig, self, *args, **kwargs):
    oRet = orig(self, *args, **kwargs)
    enter_default(self, 'relife')
    return oRet


def install():
    from . import _hooks
    _hooks.wrap('cl_warrior', 'CWarrior.Die')(_on_die)
    _hooks.wrap('cl_warrior', 'CWarrior.LeaveScene')(_on_leave_scene)
    _hooks.wrap('cl_hero', 'CBaseHero.EnterScene')(_on_enter_scene)
    _hooks.wrap('cl_hero', 'CBaseHero.OnRelife')(_on_relife)


def begin_round():
    g_Rules.clear()


def inspect_mode(sId):
    for dDecl in _registry.declarations('mode'):
        if dDecl['sid'] == sId:
            dSpec = collect(dDecl)
            return {'enter': dSpec['enter'], 'rule': g_Rules.get(sId), 'forbid': list(dSpec['forbid']),
                    'keys': dict((k, v['skill']) for k, v in dSpec['keys'].items())}
    return {'found': False}
