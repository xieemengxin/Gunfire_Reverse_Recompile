# @awaken：mod 英雄专属的觉醒（局内拿金杯时三选一的升级；逻辑层是 CTalent 技能，客户端是 talentdata 行）；
# @grade：从零英雄的英雄等级被动（1–5 级各一条，CHeroGradePassive，经 m_GradeInfo 在 InitHero 时加上；mod 英雄始终满级）。
# 见 modkit/docs/hero_from_scratch.md「觉醒」「英雄等级被动」。
#   * 从零生成觉醒模块（gfmods_gen.awaken.p<sid>，CTalent 子类），登记进 g_PerformModule / g_PerformPath、英雄 Career 的觉醒库与各玩法金杯的抽取权重。
#   * mods：对本英雄 @skill / @resource 参数的修正（_skillspec.check_mods / mod_totals / mod_value，客户端 AwakenMath 同一公式）。
#     节点参数在 _skill.node_values_of 里乘上；冷却 / 充能 / 间隔落到技能对象的属性上（随属性同步给客户端）；资源获取在 _resource._gain 里乘。
#   * 等级变化（获得 / 升级 / 降级 / 移除）时调用作者的 on_gain / on_lose(cls, hero, level)。客户端不另建同步通道：
#     游戏自己把觉醒等级发给所有玩家（talentcon.AddTalent -> GS2CAddTalent），加载器从 Talent.TalentManager 读本地英雄的等级，按同一公式算修正。
import traceback

from . import _log
from . import _registry
from . import _skillspec as S
from . import _tables

PKG = 'gfmods_gen.awaken'
GRADE_PKG = 'gfmods_gen.grade'
DIAG_MAX = 6
ATTR_KEY = 'gfmod-awaken'          # 技能属性（冷却 / 充能）上我们这一份修正的来源键
SKILL_ATTRS = {'cooldown': ('ColdTime', 100), 'charges': ('MaxCover', 1)}     # 落在逻辑层技能属性上的修正：参数 -> (属性, 换算倍数)
OURS = '_gfmod_awaken'

g_Specs = {}            # 觉醒 SID -> spec（本轮）
g_Grades = {}           # 等级被动 SID -> spec（本轮）
g_ByHero = {}           # mod 英雄 SID -> [觉醒 SID]
g_GradesByHero = {}     # mod 英雄 SID -> {等级: 等级被动 SID}
g_Diag = {}


def _game(name):
    import importlib
    return importlib.import_module(name)


def diag(key, text, limit=DIAG_MAX):
    n = g_Diag.get(key, 0)
    if n >= limit:
        return
    g_Diag[key] = n + 1
    _log.write('GFDIAG awaken ' + text)


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _skill_kinds(iSid):
    """@skill 的 {节点名: 原语种类}；不是 @skill 返回 None。"""
    from . import _skill
    d = _skill.find_decl(iSid)
    if d is None:
        return None
    spec = _skill.collect(d)
    return dict((n['name'], n['kind']) for n in spec['nodes'])


def collect(decl):
    if 'spec' in decl:
        return decl['spec']
    iSid = decl['sid']
    dMeta = decl['meta']
    sWhere = 'awaken %r' % (iSid,)
    if not isinstance(iSid, int) or isinstance(iSid, bool) or not S.AWAKEN_SID_MIN <= iSid <= S.AWAKEN_SID_MAX:
        raise ValueError('%s: sid must be an integer in [%d, %d] (passive range)' % (sWhere, S.AWAKEN_SID_MIN, S.AWAKEN_SID_MAX))
    iHero = dMeta.get('hero')
    iMax = dMeta.get('max_level', 1)
    if iMax not in S.AWAKEN_LEVELS or isinstance(iMax, bool):
        raise ValueError('%s: max_level must be %s (the client choose panel has 3 level slots)' % (sWhere, ' or '.join(str(x) for x in S.AWAKEN_LEVELS)))
    iWeight = dMeta.get('weight', 10)
    if not isinstance(iWeight, int) or isinstance(iWeight, bool) or not 1 <= iWeight <= 1000:
        raise ValueError('%s: weight must be an integer in [1, 1000]' % sWhere)
    iTree = dMeta.get('tree', 1)
    if iTree not in (1, 2, 3):
        raise ValueError('%s: tree must be 1, 2 or 3' % sWhere)
    decl['spec'] = dict(_body(decl, sWhere, iMax), sid=iSid, hero=iHero, max_level=iMax, weight=iWeight, tree=iTree, name=dMeta.get('name'))
    return decl['spec']


ATTR_NAMES = None


def _check_attrs(sWhere, attrs, iMax):
    """类体 attrs = [{"attr": 英雄属性, "add": …, "pct": …}]：每级给英雄属性加 add、乘 (1 + pct/100)（CommonChangeAttr，随这一级的生命周期撤销）。"""
    from . import _hero
    if attrs is None:
        return []
    if not isinstance(attrs, (list, tuple)):
        raise ValueError('%s: attrs must be a list of {"attr": name, "add": n, "pct": p}' % sWhere)
    out = []
    for i, a in enumerate(attrs):
        w = '%s attrs[%d]' % (sWhere, i)
        if not isinstance(a, dict) or a.get('attr') not in _hero.SCRATCH_BASE_ATTR or set(a) - set(['attr', 'add', 'pct']) or ('add' not in a and 'pct' not in a):
            raise ValueError('%s: must be {"attr": one of %s, "add": n and / or "pct": p}' % (w, ', '.join(sorted(_hero.SCRATCH_BASE_ATTR))))
        try:
            lAdd = S._mod_series(w, 'add', a.get('add'), iMax, 0.0)
            lPct = S._mod_series(w, 'pct', a.get('pct'), iMax, 0.0)
        except S.SpecError as e:
            raise ValueError(str(e))
        out.append({'attr': a['attr'], 'add': lAdd, 'pct': lPct})
    return out


def _body(decl, sWhere, iMax):
    oCls = decl['cls']
    from . import _resource
    try:
        lMods = S.check_mods(sWhere, getattr(oCls, 'mods', None), iMax, _skill_kinds, set(_resource.g_Specs) or None)
    except S.SpecError as e:
        raise ValueError(str(e))
    for sBad in sorted(k for k in oCls.__dict__ if k.startswith('m_')):
        raise ValueError('%s: %s cannot be set (the module is generated; use mods / attrs / on_gain)' % (sWhere, sBad))
    dFn = {}
    for sName in ('on_gain', 'on_lose'):
        fn = oCls.__dict__.get(sName)
        if fn is not None and not isinstance(fn, classmethod):
            raise ValueError('%s: %s must be a @classmethod (cls, hero, level)' % (sWhere, sName))
        dFn[sName] = (lambda h, l, _c=oCls, _n=sName: getattr(_c, _n)(h, l)) if fn is not None else None
    return {'mods': lMods, 'attrs': _check_attrs(sWhere, getattr(oCls, 'attrs', None), iMax), 'on_gain': dFn['on_gain'], 'on_lose': dFn['on_lose']}


def collect_grade(decl):
    if 'spec' in decl:
        return decl['spec']
    iSid = decl['sid']
    dMeta = decl['meta']
    sWhere = 'grade %r' % (iSid,)
    if not isinstance(iSid, int) or isinstance(iSid, bool) or not S.AWAKEN_SID_MIN <= iSid <= S.AWAKEN_SID_MAX:
        raise ValueError('%s: sid must be an integer in [%d, %d] (passive range)' % (sWhere, S.AWAKEN_SID_MIN, S.AWAKEN_SID_MAX))
    iLevel = dMeta.get('level')
    if iLevel not in (1, 2, 3, 4, 5):
        raise ValueError('%s: level must be 1-5' % sWhere)
    decl['spec'] = dict(_body(decl, sWhere, 1), sid=iSid, hero=dMeta.get('hero'), level=iLevel, max_level=1, name=dMeta.get('name'))
    return decl['spec']


# ---- 等级与修正 ----
def hero_of(who):
    """技能对象 -> 施放者；被动 / 状态里的 Unit（ctx.owner）-> 游戏对象；英雄对象原样返回。"""
    if who is None:
        return None
    from . import _ctx
    if isinstance(who, _ctx.Unit):
        return who.raw
    if hasattr(who, 'GetAttack') and not hasattr(who, 'm_HeroPerform'):
        try:
            return who.GetAttack()
        except Exception:
            return None
    return who


def levels_of(oHero):
    """这个英雄身上本平台觉醒的等级 {觉醒 SID: 等级}（没有的不列）。"""
    out = {}
    iMod = getattr(oHero, 'm_ModHero', 0) if oHero is not None else 0
    for iSid in g_ByHero.get(iMod, ()):
        iLvl = talent_level(oHero, iSid)
        if iLvl > 0:
            out[iSid] = iLvl
    return out


def level_of(who, iSid):
    oHero = hero_of(who)
    if oHero is None or iSid not in g_Specs:
        return 0
    return talent_level(oHero, iSid)


def grade_of(oHero):
    """英雄等级（mod 英雄始终满级：_hero._init_hero 把传入的等级换成 m_MaxGrade）。"""
    return getattr(oHero, 'm_Grade', 0) or 0


def totals_of(oHero):
    """这个英雄当前全部修正（觉醒按等级 + 已达到的英雄等级被动）：{(target, id, param): [add, mul, type, min, max]}。"""
    lEntries = []
    dLv = levels_of(oHero)
    for iSid in sorted(dLv):
        lEntries += [(m, dLv[iSid]) for m in g_Specs[iSid]['mods']]
    iMod = getattr(oHero, 'm_ModHero', 0) if oHero is not None else 0
    iGrade = grade_of(oHero)
    for iLevel, iSid in sorted(g_GradesByHero.get(iMod, {}).items()):
        if iLevel <= iGrade:
            lEntries += [(m, 1) for m in g_Grades[iSid]['mods']]
    return S.mod_totals(lEntries) if lEntries else {}


def adjust_node(oHero, iSkill, sNode, dVals):
    dT = totals_of(oHero) if oHero is not None else {}
    if not dT:
        return dVals
    dOut = dict(dVals)
    for sName in dVals:
        t = dT.get(('skill', iSkill, '%s.%s' % (sNode, sName)))
        if t is not None:
            dOut[sName] = S.mod_value(dVals[sName], t)
    return dOut


def resource_gain_mul(oHero, sId):
    t = totals_of(oHero).get(('resource', sId, 'gain'))
    return S.mod_value(1.0, t) if t is not None else 1.0


def talent_level(oHero, iSid):
    """英雄觉醒容器里这个觉醒的等级（oHero.m_TalentCon.GetPerform(sid).m_Level；cl_action.CommonGetTalentLevel 同一读法）。"""
    oCon = getattr(oHero, 'm_TalentCon', None)
    if oCon is None:
        return 0
    try:
        oPf = oCon.GetPerform(iSid)
    except Exception:
        return 0
    return getattr(oPf, 'm_Level', 0) or 0 if oPf is not None else 0


# ---- 技能属性（冷却 / 充能）：按当前修正重算，落在技能对象的属性上（随属性 / 冷却包同步给客户端） ----
def _skill_sids_of(oHero):
    from . import _skill
    return sorted(d['sid'] for d in _registry.declarations('skill'))


def refresh_perform_attrs(oHero):
    dT = totals_of(oHero)
    for iSkill in _skill_sids_of(oHero):
        try:
            oPf = oHero.GetPerform(iSkill)
        except Exception:
            oPf = None
        if oPf is None:
            continue
        dBase = getattr(oPf, 'm_BaseAttrData', None) or {}        # 声明值（类属性）；属性修正都叠在它上面
        for sParam, (sAttr, iScale) in sorted(SKILL_ATTRS.items()):
            t = dT.get(('skill', iSkill, sParam))
            try:
                oPf.AttrClear(sAttr, ATTR_KEY)
            except Exception:
                pass
            if t is None or sAttr not in dBase:
                continue
            fBase = dBase[sAttr] / float(iScale)
            iDelta = int(round((S.mod_value(fBase, t) - fBase) * iScale))
            if iDelta:
                oPf.AttrChange(sAttr, ATTR_KEY, 0, iDelta)
                diag('attr-%d-%s-%d' % (iSkill, sAttr, iDelta), 'attr hero=%s skill=%d %s base=%s delta=%+d'
                     % (getattr(oHero, 'm_ID', '?'), iSkill, sAttr, dBase[sAttr], iDelta), 3)


def on_hero_init(oHero):
    """从零英雄 InitHero 之后：按已有的等级被动（与觉醒）重算技能属性。"""
    if g_ByHero.get(getattr(oHero, 'm_ModHero', 0)) or g_GradesByHero.get(getattr(oHero, 'm_ModHero', 0)):
        refresh_perform_attrs(oHero)


# ---- 生成模块 ----
def _apply_attrs(oHero, oLifeCycle, lAttrs, iLevel):
    for a in lAttrs:
        k = min(iLevel, len(a['add'])) - 1
        iAdd, iPct = int(round(a['add'][k])), int(round(a['pct'][k] * 100))      # 加值；百分比 -> 万分比
        if iAdd or iPct:
            _game('cl_action').CommonChangeAttr(oHero, oLifeCycle, a['attr'], iPct, iAdd)


def _on_enable(spec, sKind, oHero, oLifeCycle, iLevel):
    iSid = spec['sid']
    try:
        _apply_attrs(oHero, oLifeCycle, spec['attrs'], iLevel)
        refresh_perform_attrs(oHero)
    except Exception:
        _log.write('GFDIAG awaken enable-error %s=%d level=%d\n%s' % (sKind, iSid, iLevel, traceback.format_exc()))
    if spec['on_gain'] is not None:
        try:
            spec['on_gain'](oHero, iLevel)
        except Exception:
            _log.write('GFDIAG awaken logic-error %s=%d on_gain level=%d\n%s' % (sKind, iSid, iLevel, traceback.format_exc()))
    _log.write('GFDIAG awaken gain %s=%d level=%d hero=%s mod_hero=%s' % (sKind, iSid, iLevel, getattr(oHero, 'm_ID', '?'), getattr(oHero, 'm_ModHero', 0)))


def _on_disable(spec, sKind, oHero, iLevel):
    # 升级 / 降级时先关旧级再开新级（开新级时会重算）；整个被移除时（交换、降级换升级等）在下一帧重算并重发等级。
    # attrs 随这一级的生命周期自动撤销；on_lose 与 on_gain 对称（自由代码自己撤销自己加的东西）
    if spec['on_lose'] is not None:
        try:
            spec['on_lose'](oHero, iLevel)
        except Exception:
            _log.write('GFDIAG awaken logic-error %s=%d on_lose level=%d\n%s' % (sKind, spec['sid'], iLevel, traceback.format_exc()))
    try:
        oHero.Call_Out(lambda: refresh_perform_attrs(oHero), 1, 'gfmod_awaken_refresh')
    except Exception:
        pass


def _module(spec, sKind, oBase, dExtra):
    import types
    iSid = spec['sid']
    sPkg = PKG if sKind == 'awaken' else GRADE_PKG
    oMod = types.ModuleType('%s.p%d' % (sPkg, iSid))

    def enable(n):
        return lambda oHero, oLifeCycle: _on_enable(spec, sKind, oHero, oLifeCycle, n)

    def disable(n):
        return lambda oHero, oLifeCycle: _on_disable(spec, sKind, oHero, n)

    dBody = {
        '__module__': oMod.__name__,
        'm_SID': iSid,
        'm_Name': _pick(spec['name']) or ('%s%d' % (sKind, iSid)),
        'm_MaxLevel': spec['max_level'],
        'm_MaxStack': 1,
        'm_ExtPerform': (),
        'm_EnableActionInfo': dict((n, enable(n)) for n in range(1, spec['max_level'] + 1)),
        'm_DisableActionInfo': dict((n, disable(n)) for n in range(1, spec['max_level'] + 1)),
        'm_ColdDownCBActionInfo': {},
        'm_CBFuncAction': {},
        'm_BaseArgData': {},
        'm_DieDisable': 0,              # 死亡不丢（英雄死亡时按它决定是否关掉）
    }
    dBody.update(dExtra)
    oMod.CPerform = type('CPerform', (oBase,), dBody)
    setattr(oMod, OURS, True)
    return oMod


def _pick(dName):
    from . import _apply
    return _apply._pick_name(dName) if dName else None


def check_free(iSid):
    oMod = _game('cl_perform').g_PerformModule.get(iSid)
    if oMod is not None and not getattr(oMod, OURS, False):
        raise ValueError('sid %d is already used by the game or another declaration' % iSid)
    sPkg = _game('cl_perform.load').g_PerformPath.get(iSid)
    if sPkg is not None and sPkg not in (PKG, GRADE_PKG):
        raise ValueError('sid %d is already used by the game or another declaration' % iSid)
    from . import _apply
    if _apply._platform().GetPerformPath(iSid):
        raise ValueError('sid %d is already used by the game' % iSid)


def _hero_decl(iHero):
    from . import _hero
    for d in _registry.declarations('hero'):
        if d['sid'] == iHero:
            return d if _hero.is_scratch_decl(d) else None
    return None


def prepare(decls):
    """全部 @awaken / @grade 先校验（英雄是没有 base 的 mod 英雄、号不与 @skill / @attack / 游戏撞、等级被动每级只有一个）。"""
    lSkill = set(d['sid'] for d in decls if d['kind'] in ('skill', 'attack'))
    dSeen = {}
    dGradeLv = {}
    for d in decls:
        if d['kind'] not in ('awaken', 'grade'):
            continue
        spec = collect(d) if d['kind'] == 'awaken' else collect_grade(d)
        sWhere = '%s %d' % (d['kind'], d['sid'])
        if _hero_decl(spec['hero']) is None:
            raise ValueError('%s: hero %r must be a @hero without base (awakens and grade passives belong to its own Career)' % (sWhere, spec['hero']))
        if d['sid'] in lSkill or d['sid'] in dSeen:
            raise ValueError('%s: sid is also declared by another @skill / @attack / @awaken / @grade' % sWhere)
        dSeen[d['sid']] = True
        check_free(d['sid'])
        if d['kind'] == 'grade':
            key = (spec['hero'], spec['level'])
            if key in dGradeLv:
                raise ValueError('%s: hero %d already has a grade passive for level %d (%d)' % (sWhere, spec['hero'], spec['level'], dGradeLv[key]))
            dGradeLv[key] = d['sid']


def begin_round():
    g_Specs.clear()
    g_Grades.clear()
    g_ByHero.clear()
    g_GradesByHero.clear()


def _register_module(oMod, sPkg, iSid):
    import sys
    from . import _apply
    _apply._ensure_pkg('gfmods_gen')
    _apply._ensure_pkg(sPkg)
    sys.modules[oMod.__name__] = oMod
    setattr(sys.modules[sPkg], 'p%d' % iSid, oMod)
    _tables.set_item(_game('cl_perform'), 'g_PerformModule', iSid, oMod)
    _tables.set_item(_game('cl_perform.load'), 'g_PerformPath', iSid, sPkg)


def apply_awaken(decl):
    from . import _hero
    spec = collect(decl)
    iSid = spec['sid']
    dHero = _hero_decl(spec['hero'])
    iCareer = _hero.career_of(dHero)
    oBase = _game('cl_platformdata.pc.talent').CTalent
    oMod = _module(spec, 'awaken', oBase, {
        'm_Career': iCareer,
        'm_MaxUpgradeTimes': spec['max_level'] - 1,   # 金杯排除满级 / "全满"判定用 GetMaxUpgradeLevel() = m_MaxUpgradeTimes + 1
        'm_TalentType': spec['tree'],
        'm_IsRareTalent': 0,
    })
    _register_module(oMod, PKG, iSid)
    # 觉醒库（"全满"判定、按权重随机发觉醒、AI 队友）：g_TalentLibrary[Career] = {觉醒: 权重}，只读表整体重绑
    oPc = _game('cl_platformdata.pc')
    dOld = oPc.g_TalentLibrary.get(iCareer)
    dNew = dict(dOld or {})
    dNew[iSid] = spec['weight']
    _tables.set_item(oPc, 'g_TalentLibrary', iCareer, dNew)
    g_Specs[iSid] = spec
    g_ByHero.setdefault(spec['hero'], []).append(iSid)
    diag('register-%d' % iSid, 'register sid=%d hero=%d career=%d tree=%d max_level=%d weight=%d mods=%d attrs=%d'
         % (iSid, spec['hero'], iCareer, spec['tree'], spec['max_level'], spec['weight'], len(spec['mods']), len(spec['attrs'])), 20)


def apply_grade(decl):
    spec = collect_grade(decl)
    iSid = spec['sid']
    oBase = _game('cl_platformdata.pc.herogradepf').CHeroGradePassive
    oMod = _module(spec, 'grade', oBase, {})
    _register_module(oMod, GRADE_PKG, iSid)
    g_Grades[iSid] = spec
    g_GradesByHero.setdefault(spec['hero'], {})[spec['level']] = iSid
    diag('register-grade-%d' % iSid, 'register grade sid=%d hero=%d level=%d mods=%d attrs=%d'
         % (iSid, spec['hero'], spec['level'], len(spec['mods']), len(spec['attrs'])), 20)


def grade_info(iHero):
    """英雄数据类的 m_GradeInfo（1–5 级各一条被动，Cost / NeedPlayerGrade 为 0）与 m_MaxGrade；没有 @grade 时 ({}, 0)。"""
    dOut = {}
    for d in _registry.declarations('grade'):
        spec = collect_grade(d)
        if spec['hero'] == iHero:
            dOut[spec['level']] = {'Perform': spec['sid'], 'Cost': 0, 'NeedPlayerGrade': 0}
    return dOut, (max(dOut) if dOut else 0)


# ---- 金杯三选一的抽取表：各玩法觉醒小游戏实例的 m_ChooseWeight[Career] = {树: {觉醒: 权重}} ----
def choose_weights(iCareer):
    from . import _hero
    dOut = {}
    for iSid, spec in sorted(g_Specs.items()):
        dHero = _hero_decl(spec['hero'])
        if dHero is not None and _hero.career_of(dHero) == iCareer:
            dOut.setdefault(spec['tree'], {})[iSid] = spec['weight']
    return dOut


def _choose_on_init(orig, self, *args, **kwargs):
    try:
        oPlayer = self.m_Game.GetObject(self.m_Player)
        iCareer = getattr(oPlayer, 'm_Career', None)
        dWeights = choose_weights(iCareer) if iCareer is not None else {}
        dCur = getattr(self, 'm_ChooseWeight', None)
        if dWeights and isinstance(dCur, dict) and iCareer not in dCur:
            dCur[iCareer] = dWeights            # 实例上的是类表的深拷贝（InitMiniGame），只改这一局
            diag('choose-%d' % iCareer, 'choose-weights career=%d game=%s trees=%s' % (iCareer, type(self).__name__,
                 dict((k, sorted(v)) for k, v in dWeights.items())), 10)
    except Exception:
        _log.write('GFDIAG awaken choose-error\n%s' % traceback.format_exc())
    return orig(self, *args, **kwargs)


def install():
    from . import _hooks
    _hooks.wrap('cl_minigame.mg_talent', 'CRewardChooseTalentGame.OnInit')(_choose_on_init)


def inspect_awaken(iSid):
    oMod = _game('cl_perform').g_PerformModule.get(iSid)
    dInfo = {'found': oMod is not None, 'ours': bool(getattr(oMod, OURS, False))}
    if oMod is None:
        return dInfo
    oCls = oMod.CPerform
    dInfo.update({'module': oMod.__name__, 'career': getattr(oCls, 'm_Career', None), 'max_level': oCls.m_MaxLevel,
                  'max_upgrade_times': getattr(oCls, 'm_MaxUpgradeTimes', None), 'tree': getattr(oCls, 'm_TalentType', None)})
    iCareer = dInfo['career']
    if iCareer is not None:
        dInfo['library_weight'] = (_game('cl_platformdata.pc').g_TalentLibrary.get(iCareer) or {}).get(iSid)
        dInfo['choose_weights'] = choose_weights(iCareer)
    return dInfo
