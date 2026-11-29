"""@monster(skeleton=...)：全新种类的怪物（自己的属性、技能、AI），只借骨架的模型 / 动画 / DataSID。
PFAI 用原版 CBasePerformAI（假游戏里是原样照抄的 cl_betree/pfai/mobject.py）跑 ChoosePFGroup；阶段被动走游戏的生命周期与 SetPhase。"""
import importlib

import pytest

from fakemonster import AIOwner, FakeMonster, install_monster_skills
from fakeworld import FakeGame
from test_boot import add_mods, session

SLAM, BOLT, OTHER = 21011, 21012, 21015


@pytest.fixture
def skills(game):
    install_monster_skills([SLAM, BOLT, OTHER])
    return game


def apply(game):
    return game.gfmod._registry.apply()


def W(game):
    return game.cl_wardata.CWarData


def M(game, sid=40031):
    return game.cl_wardata.CWarData().GetMonsterData(sid)       # GetMonsterData 每次先 InitBaseData（模板属性抄到实例类上）


def pfai_pkg():
    return importlib.import_module('cl_betree.pfai')


def D():
    return importlib.import_module('cl_commondefines')


def make_ai(game, moves=None, **body):
    ai = game.gfmod.ai
    d = {'moves': moves if moves is not None else [ai.use(SLAM, weight=10, dist=(0, 4)), ai.use(BOLT, weight=6, dist=(4, 20), repeat=(1, 3))]}
    d.update(body)
    return type('AI', (ai.Brain,), d)


def declare(game, sid=40031, skeleton=21013, ai_cls=None, mod='alpha', body=None, name='Brute', **kw):
    d = {'__module__': 'gfmods.%s.x' % mod, 'AI': ai_cls if ai_cls is not None else make_ai(game)}
    d.update(body or {})
    cls = type('Brute%d' % sid, (object,), d)
    return game.gfmod.monster(sid, skeleton=skeleton, name=name, **kw)(cls)


def brute_ai(game, on_enter=None):
    ai = game.gfmod.ai
    return make_ai(game, moves=[ai.use(SLAM, weight=10, dist=(0, 4)),
                                ai.use(BOLT, weight=6, dist=(4, 20), repeat=(1, 3)),
                                ai.use(BOLT, weight=2, dist=(0, 4), when=lambda m, t: m.hp_ratio < 0.5)],
                   phases=[ai.phase(hp_below=0.5, add=[ai.use(SLAM, weight=20, dist=(0, 6))], cooldown_scale=0.6, on_enter=on_enter),
                           ai.phase(hp_below=0.2)],
                   sense={'view': 30, 'angle': 90, 'guard': 25, 'search': 40}, keep_distance=(0, 12))


def snapshot(game):
    top = importlib.import_module('cl_platformdata')
    for ds in (2101, 2102):
        top.GetMonsterConfig(ds)
    tpl = top.GetMonsterConfig(2101)
    return {'monster_data': dict(W(game).m_MonsterData), 'pfai': dict(pfai_pkg().g_PFAIModule), 'perform': dict((k, v) for k, v in game.cl_perform.g_PerformModule.items() if getattr(v, '_gfmod', False)),      # 游戏的懒加载缓存不算
            'path': dict(importlib.import_module('cl_perform.load').g_PerformPath), 'tpl': dict(vars(tpl)), 'excl': dict(W(game).m_MonsterExcludePassive),
            'skel': dict(vars(W(game).m_MonsterData[21013]))}


# ---- 实例层与私有模板 ----
def test_skeleton_builds_instance_and_template(skills):
    game = skills
    declare(game, ai_cls=brute_ai(game), attrs={'HPMax': 380000, 'Att': 900, 'MoveSpeed': 260}, elite=True, exp=7)
    top = importlib.import_module('cl_platformdata')
    skel_tpl_before = dict(vars(top.GetMonsterConfig(2101)))
    assert apply(game) == [40031]
    cls = game.cl_wardata.CWarData().GetMonsterData(40031)
    skel = W(game).m_MonsterData[21013]
    res = importlib.import_module('cl_resmgr.resdata').CMonsterData
    assert cls.__mro__[1] is res and not issubclass(cls, skel)          # 不从骨架的实例类派生
    assert cls.m_SID == 40031 and cls.m_DataSID == 2101 and cls.m_Name == 'Brute'
    assert cls.m_ExtraPerform == {} and skel.m_ExtraPerform['Round'] == {(3, 9): (14046,)}
    first = cls.m_BaseAttrInfo[1]
    assert list(cls.m_BaseAttrInfo) == [1]
    assert first['HPMax'] == 380000 and first['Att'] == 900 and first['MoveSpeed'] == 260
    assert set(importlib.import_module('cl_formula').g_MonsterAttr) <= set(first) and first['Toughness'] == 0
    assert cls.m_EndlessAttr == {'HPMax': 380000, 'MoveSpeed': 260, 'Att': 900}
    assert cls.m_DemonAttr == {0: {'Toughness': 35}}                     # 声明的 attrs 是最终值，其余随骨架
    assert cls.m_Reward == {1: {201: (10000, 1), 101: (10000, 7)}, 2: {201: (10000, 1), 101: (10000, 7)}}
    assert skel.m_Reward[1][101] == (10000, 2)
    assert cls.m_RunSpeedUpMul == 5000 and cls.m_SprintSpeedUpMul == 26000 and cls.m_SpecialMHP == 2400
    # 模板（InitBaseData 抄到实例类上）
    from gfmod import _monster
    tpl_cls = [d for d in game.gfmod._registry.declarations('monster')][0]['built'][1]
    for a in _monster.TEMPLATE_ATTRS:
        assert a in tpl_cls.__dict__, a                                   # 基类 monsterconfigdata 缺 m_BanPF 等：全部显式给出
    assert tpl_cls.__mro__[1].__module__.endswith('monsterconfigdata')
    assert cls.m_AttPerform == SLAM and cls.m_PerformList == (BOLT,)
    ft = D().WARRIOR_MONSTER | 8192 | 3
    assert cls.m_FightType == ft                                            # 分类位（3 = 小型远程）保留，普通位换成精英位
    assert cls.m_Betree == 'MonsterFar.farFuzzyFsm' and cls.m_BetreeMap == {'Default': {0: 'MonsterFar.farFuzzyFsm'}, 'Common': {}}
    assert cls.GetMonsterBetree(2) == (0, 'MonsterFar.farFuzzyFsm')         # 线路的 AIMethod 换不掉树
    assert cls.m_AIConfig == {(0, 1): {'PFAI': 390031}, (0, 2): {'PFAI': 390031}}
    assert cls.m_ExtraAIArgs == {'FightMinDis': 0, 'FightMaxDis': 12, 'WaitPatrolRadius': 4, 'ViewR': 30, 'ViewAngle': 90, 'GuardDis': 25,
                                 'SearchDis': 40, 'PFAI': 390031}
    assert cls.m_DefaultPhase == 1 and sorted(cls.m_PhasePF) == [1, 2, 3]
    assert cls.m_BanPF == (14001,) and cls.m_AttrPlusPF == (6201, 6204) and cls.m_BornActionInfo == {'Born1': 1.5}
    assert cls.m_MissingDisType == {1: 1, 2: 2, 3: 3} and cls.m_PhaseHitPartToType == {} and cls.m_Shape == 2101
    # 骨架的实例类与模板都没动
    assert dict(vars(top.GetMonsterConfig(2101))) == skel_tpl_before
    assert skel.m_BaseAttrInfo == {1: {'HPMax': 1000, 'MoveSpeed': 100}}


def test_elite_false_and_none(skills):
    game = skills
    declare(game, sid=40031, elite=False)
    declare(game, sid=40032, mod='beta')
    apply(game)
    ft = importlib.import_module('cl_platformdata').GetMonsterConfig(2101).m_FightType
    assert M(game).m_FightType == ft                  # 骨架本来就是普通
    assert M(game, 40032).m_FightType == ft


def test_class_body_overrides_instance(skills):
    game = skills
    declare(game, body={'m_RunSpeedUpMul': 1, 'm_BaseAttrInfo': {1: {'HPMax': 5}}}, attrs={'HPMax': 900})
    apply(game)
    cls = M(game)
    assert cls.m_RunSpeedUpMul == 1 and cls.m_BaseAttrInfo[1]['HPMax'] == 5 and cls.m_BaseAttrInfo[1]['MoveSpeed'] == 100


def test_variant_and_model_forms_unchanged(skills):
    game = skills
    cls = type('V', (object,), {'__module__': 'gfmods.alpha.x', 'm_RunSpeedUpMul': 8000})
    game.gfmod.monster(40011, 21013, 'Proto')(cls)
    apply(game)
    v = game.cl_wardata.CWarData().GetMonsterData(40011)
    assert issubclass(v, W(game).m_MonsterData[21013]) and v.m_PerformList == (38011, 38021) and 'InitBaseData' not in v.__dict__
    assert pfai_pkg().g_PFAIModule == {}


# ---- PFAI ----
def chooser(game, sid=40031):
    oCls = pfai_pkg().GetPerformAI(game.gfmod._ai.pfai_id(sid))
    assert oCls is not None
    return oCls


def choose(oCls, owner):
    ai = oCls(owner)
    d = ai.ChoosePFGroup(owner, D().MONSTER_PFAI_CATCH, {'Enemy': owner.target})
    return (ai.m_CurGroup if d else None), d


def test_pfai_registered_with_explicit_fields(skills):
    game = skills
    declare(game, ai_cls=brute_ai(game))
    apply(game)
    oMod = pfai_pkg().g_PFAIModule[390031]
    oCls = oMod.CPerformAI
    assert issubclass(oCls, importlib.import_module('cl_betree.pfai.mobject').CBasePerformAI)
    assert oCls.m_PFGroup == {1001: {0: [SLAM, 1, 1, 0]}, 1002: {0: [BOLT, 1, 3, 0]}, 1003: {0: [BOLT, 1, 1, 0]}, 1004: {0: [SLAM, 1, 1, 0]}}
    assert oCls.m_GroupOfPF == {SLAM: [1001, 1004], BOLT: [1002, 1003]}
    assert oCls.m_PFGroupCheck == dict((g, D().PF_GROUP_CHECK_FIRST) for g in (1001, 1002, 1003, 1004))
    assert oCls.m_FillBulletData == () and oCls.m_UseBulletPF == () and oCls.m_CheckPFCanUse == {}
    rows = oCls.m_ChoosePFInfo[D().MONSTER_PFAI_CATCH]
    assert D().MONSTER_PFAI_DODGE not in oCls.m_ChoosePFInfo
    assert list(rows) == [(0.0, 4.0, -1, 100, -1, 100, 1), (4.0, 6.0, -1, 100, -1, 100, 1), (6.0, 20.0, -1, 100, -1, 100, 1),
                          (0.0, 4.0, -1, 100, -1, 100, 2), (4.0, 6.0, -1, 100, -1, 100, 2), (6.0, 20.0, -1, 100, -1, 100, 2),
                          (0.0, 4.0, -1, 100, -1, 100, 3), (4.0, 6.0, -1, 100, -1, 100, 3), (6.0, 20.0, -1, 100, -1, 100, 3)]
    assert rows[(0.0, 4.0, -1, 100, -1, 100, 1)] == [{'choose': {1001: 10, 1003: 2}}]
    assert rows[(4.0, 6.0, -1, 100, -1, 100, 2)] == [{'choose': {1002: 6, 1004: 20}}]
    assert rows[(0.0, 4.0, -1, 100, -1, 100, 3)] == [{'choose': {1001: 10, 1003: 2}}]      # 阶段 3 不累加阶段 2 的 add
    assert all(k[6] != 0 for k in rows)                                                  # 声明了阶段就不用阶段 0
    assert pfai_pkg().NewPFAI(390031, AIOwner([SLAM, BOLT])).m_SID == 390031


def test_choose_by_distance_and_phase(skills):
    game = skills
    declare(game, ai_cls=brute_ai(game))
    apply(game)
    oCls = chooser(game)
    assert choose(oCls, AIOwner([SLAM, BOLT], dist=2.0))[0] == 1001          # 近：SLAM（BOLT 的 when 不满足）
    g, d = choose(oCls, AIOwner([SLAM, BOLT], dist=10.0))
    assert g == 1002 and d == {0: [BOLT, 1, 3, 0]}
    assert choose(oCls, AIOwner([SLAM, BOLT], dist=30.0))[0] is None         # 超出所有招式的距离
    # 阶段 2：4–6 米有 BOLT(6) 与阶段追加的 SLAM(20)；Random(26) 落在前 6 选 BOLT，之后选 SLAM
    assert choose(oCls, AIOwner([SLAM, BOLT], dist=5.0, hp_ratio=0.4, phase=2, rolls=[5]))[0] == 1002
    owner = AIOwner([SLAM, BOLT], dist=5.0, hp_ratio=0.4, phase=2, rolls=[6])
    assert choose(oCls, owner)[0] == 1004 and owner.m_Game.asked == [26]
    assert choose(oCls, AIOwner([SLAM, BOLT], dist=5.0, phase=1))[0] == 1002            # 阶段 1 没有 1004
    assert choose(oCls, AIOwner([SLAM, BOLT], dist=2.0, cooling=[SLAM]))[0] is None      # 冷却中的首招不可用（原版 HasCover）


def test_when_gates_per_group(skills, tmp_path):
    game = skills
    declare(game, ai_cls=brute_ai(game))
    apply(game)
    oCls = chooser(game)
    # 血量 40%（阶段仍是 1）：1003 的 when 通过，与 1001 同在 0–4 米；SLAM 冷却时只剩 1003（同一技能 BOLT 的另一组 1002 不受影响）
    assert choose(oCls, AIOwner([SLAM, BOLT], dist=2.0, hp_ratio=0.4, cooling=[SLAM]))[0] == 1003
    assert choose(oCls, AIOwner([SLAM, BOLT], dist=2.0, hp_ratio=0.9, cooling=[SLAM]))[0] is None
    owner = AIOwner([SLAM, BOLT], dist=2.0, hp_ratio=0.4, rolls=[11])
    assert choose(oCls, owner)[0] == 1003 and owner.m_Game.asked == [12]


def test_when_receives_units_and_errors_exclude_group(skills, tmp_path):
    game = skills
    ai = game.gfmod.ai
    seen = []

    def when(m, t):
        seen.append((type(m).__name__, m.raw.m_ID, t.raw.m_ID))
        raise RuntimeError('author bug')
    declare(game, ai_cls=make_ai(game, moves=[ai.use(SLAM, dist=(0, 4), when=when), ai.use(BOLT, dist=(0, 4))]))
    apply(game)
    log = importlib.import_module('gfmod._log')
    log.g_Path = str(tmp_path / 'runtime.log')
    oCls = chooser(game)
    assert choose(oCls, AIOwner([SLAM, BOLT], dist=1.0))[0] == 1002
    assert seen == [('Unit', 7, 8)]
    text = (tmp_path / 'runtime.log').read_text()
    assert 'GFDIAG mai when-error pfai=390031 monster=40031 group=1001 skill=%d' % SLAM in text and 'author bug' in text
    assert 'GFDIAG mai choose pfai=390031 monster=40031 owner=7 type=1 phase=1 group=1002 skill=%d' % BOLT in text


def test_no_phases_uses_phase_zero_rows(skills):
    game = skills
    declare(game)
    apply(game)
    rows = chooser(game).m_ChoosePFInfo[D().MONSTER_PFAI_CATCH]
    assert list(rows) == [(0.0, 4.0, -1, 100, -1, 100, 0), (4.0, 20.0, -1, 100, -1, 100, 0)]
    cls = M(game)
    assert cls.m_PhasePF == {} and cls.m_DefaultPhase == 1
    assert choose(chooser(game), AIOwner([SLAM, BOLT], dist=3.0, phase=1))[0] == 1001


def test_tree_override_and_keep_skeleton_extra_args(skills):
    game = skills
    declare(game, ai_cls=make_ai(game, tree='MonsterNear.SmallNearFsm'))
    apply(game)
    cls = M(game)
    assert cls.m_Betree == 'MonsterNear.SmallNearFsm' and cls.m_BetreeMap['Default'] == {0: 'MonsterNear.SmallNearFsm'}
    assert cls.m_ExtraAIArgs == {'FightMinDis': 4, 'FightMaxDis': 20, 'WaitPatrolRadius': 4, 'PFAI': 390031}


# ---- 阶段被动 ----
def spawn(game, sid=40031, hp=10000):
    w = FakeGame()
    cls = game.cl_wardata.CWarData().GetMonsterData(sid)
    mob = FakeMonster(w, 5, cls, hp=hp)
    return w, mob


def test_phase_passives_switch_at_thresholds(skills, tmp_path):
    game = skills
    entered = []
    declare(game, ai_cls=brute_ai(game, on_enter=lambda m: entered.append((m.raw.m_ID, round(m.hp_ratio, 2)))))
    apply(game)
    log = importlib.import_module('gfmod._log')
    log.g_Path = str(tmp_path / 'runtime.log')
    A_ = importlib.import_module('cl_action')
    A_.g_PerformAttr[:] = []
    w, mob = spawn(game)
    pf = M(game).m_PhasePF
    assert all(mob.GetPerform(s) is not None and not mob.GetPerform(s).m_Enable for s in pf.values())    # InitPhasePerform：加上但不启用
    mob.enter_scene()
    assert mob.m_Phase == 1 and mob.GetPerform(pf[1]).m_Enable
    w.tick(2)
    mob.set_hp(6000)
    assert mob.m_Phase == 1
    mob.set_hp(5000)                                   # <= 50%：进入阶段 2
    assert mob.m_Phase == 2 and mob.switches == [(0, 1), (1, 2)] and entered == [(5, 0.5)]
    assert not mob.GetPerform(pf[1]).m_Enable and mob.GetPerform(pf[2]).m_Enable
    sets = [c for c in A_.g_PerformAttr if c[0] == 'set']
    assert sorted((c[2], c[3], c[4]) for c in sets) == sorted([(SLAM, 'ColdTime', -4000), (BOLT, 'ColdTime', -4000)])
    w.tick(2)                                          # 阶段 2 的阈值下一帧补判：此时 50% > 20%，不动
    assert mob.m_Phase == 2
    mob.set_hp(1500)
    assert mob.m_Phase == 3 and mob.switches == [(0, 1), (1, 2), (2, 3)]
    assert sorted((c[2], c[3]) for c in A_.g_PerformAttr if c[0] == 'clear') == sorted([(BOLT, 'ColdTime'), (SLAM, 'ColdTime')])     # 离开阶段 2：冷却倍率撤销
    import cl_msgcenter
    assert (235, 5) in cl_msgcenter.g_Sent
    text = (tmp_path / 'runtime.log').read_text()
    assert 'GFDIAG mai phase monster=40031 owner=5 phase=2/3 hp=50% next_at=20% cooldown_ratio=-4000' in text


def test_phase_cascade_when_hp_drops_past_two_thresholds(skills):
    game = skills
    declare(game, ai_cls=brute_ai(game))
    apply(game)
    w, mob = spawn(game)
    mob.enter_scene()
    mob.set_hp(1000)                                   # 一下掉到 10%：先进阶段 2，阶段 2 的阈值下一帧按"原来 100%"补判，再进阶段 3
    assert mob.m_Phase == 2
    w.tick(1)
    assert mob.m_Phase == 3


def test_scale_passive_sets_model_size_on_enter_scene(skills):
    game = skills
    declare(game, scale=1.5)
    apply(game)
    cls = M(game)
    gen = [s for s in cls.m_PerformList if 35000 <= s <= 37999]
    assert len(gen) == 1
    w, mob = spawn(game)
    assert mob.scales == []                            # 建怪时还没进场景
    mob.enter_scene()
    assert mob.scales == [150] and mob.Query('Scale') == 150


def test_scale_one_needs_no_passive(skills):
    game = skills
    declare(game, scale=1.0)
    apply(game)
    assert M(game).m_PerformList == (BOLT,)


def test_generated_sids_sequential_and_skip_occupied(skills):
    game = skills
    import cl_platformdata.pc as P
    dPath = dict(P.g_PerformPath)
    dPath[35001] = 'passive'                           # 游戏占用了 35001
    P.g_PerformPath = dPath
    declare(game, sid=40032, ai_cls=brute_ai(game))
    declare(game, sid=40031, scale=2.0, mod='beta')
    apply(game)
    assert [s for s in M(game).m_PerformList if s >= 35000] == [35000]
    assert sorted(M(game, 40032).m_PhasePF.values()) == [35002, 35003, 35004]
    perf = game.cl_perform.g_PerformModule
    assert all(getattr(perf[s], '_gfmod', False) for s in (35000, 35002, 35003, 35004))
    assert importlib.import_module('cl_perform.load').g_PerformPath[35002] == 'gfmods_gen.mai'


# ---- passives= ----
def declare_passive(game, sid=18601):
    cls = type('P%d' % sid, (object,), {'__module__': 'gfmods.alpha.p'})
    return game.gfmod.passive(sid, name='p')(cls)


def test_passives_on_skeleton_and_variant(skills):
    game = skills
    declare_passive(game, 18601)
    declare(game, passives=[18601])
    cls = type('V', (object,), {'__module__': 'gfmods.alpha.x'})
    game.gfmod.monster(40011, 21013, 'Proto', passives=[18601])(cls)
    apply(game)
    assert M(game).m_PerformList == (BOLT, 18601)
    v = game.cl_wardata.CWarData().GetMonsterData(40011)
    assert v.m_PerformList == (38011, 38021, 18601) and 'InitBaseData' in v.__dict__
    assert importlib.import_module('cl_platformdata').GetMonsterConfig(2101).m_PerformList == (38011, 38021)


def test_passives_must_be_declared_passives(skills):
    game = skills
    cls = type('V', (object,), {'__module__': 'gfmods.alpha.x'})
    game.gfmod.monster(40011, 21013, 'Proto', passives=[38011])(cls)
    with pytest.raises(ValueError, match='not declared with @passive'):
        apply(game)


# ---- 回滚与每轮 ----
def test_failed_round_rolls_back_pfai_and_passives(skills):
    game = skills
    declare(game, ai_cls=brute_ai(game), scale=1.2)
    snap = snapshot(game)
    import gfmod._apply as A
    handler = A.HANDLERS['monster']

    def failing(decl):
        handler(decl)
        raise RuntimeError('boom')
    A.HANDLERS['monster'] = failing
    try:
        with pytest.raises(RuntimeError):
            apply(game)
    finally:
        A.HANDLERS['monster'] = handler
    assert snapshot(game) == snap and 390031 not in pfai_pkg().g_PFAIModule
    assert game.gfmod._ai.g_PFAI == {} and game.gfmod._ai.g_Passives == {}
    apply(game)
    assert 390031 in pfai_pkg().g_PFAIModule and game.gfmod._ai.g_PFAI == {390031: 40031}


def test_failed_later_round_keeps_previous_round(skills):
    game = skills
    declare(game)
    apply(game)
    before = dict(pfai_pkg().g_PFAIModule)
    import gfmod._apply as A
    handler = A.HANDLERS['monster']
    A.HANDLERS['monster'] = lambda d: (_ for _ in ()).throw(RuntimeError('boom'))
    try:
        with pytest.raises(RuntimeError):
            apply(game)
    finally:
        A.HANDLERS['monster'] = handler
    assert pfai_pkg().g_PFAIModule == before and game.gfmod._ai.g_PFAI == {390031: 40031}


def test_apply_twice_stable_and_dropped_monster_unregistered(skills):
    game = skills
    declare(game, ai_cls=brute_ai(game))
    apply(game)
    first = M(game)
    mod = pfai_pkg().g_PFAIModule[390031]
    apply(game)
    assert M(game) is first and pfai_pkg().g_PFAIModule[390031] is mod
    reg = game.gfmod._registry
    reg.g_Decls[:] = [d for d in reg.g_Decls if d['sid'] != 40031]
    apply(game)
    assert 390031 not in pfai_pkg().g_PFAIModule


def test_inspect_skeleton(skills):
    game = skills
    declare(game, ai_cls=brute_ai(game), scale=1.5)
    apply(game)
    info = game.gfmod._monster.inspect_monster(40031)
    assert info['skeleton'] == 21013 and info['skills'] == [SLAM, BOLT] and info['att_perform'] == SLAM
    assert info['tree'] == 'MonsterFar.farFuzzyFsm' and info['phases'] == {'1': 35000, '2': 35001, '3': 35002}
    a = info['ai']
    assert a['pfai'] == 390031 and a['registered'] and a['groups']['1002'] == [BOLT, 1, 3] and a['when_groups'] == [1003]
    assert len(a['rows']) == 9 and a['rows'][0] == {'dist': [0.0, 4.0], 'phase': 1, 'choose': {'1001': 10, '1003': 2}}
    assert a['passives'] == {'35000': 'phase1', '35001': 'phase2', '35002': 'phase3', '35003': 'scale'}
    import json
    json.dumps(info)


# ---- 技能引用 ----
def test_check_skill_kinds(skills):
    game = skills
    from gfmod import _ai
    assert _ai.check_skill(SLAM, 'w') == 'game'
    install_monster_skills([22222], pf_type=D().PF_TYPE_CAREERPF)
    with pytest.raises(ValueError, match='not a monster skill'):
        _ai.check_skill(22222, 'w')
    with pytest.raises(ValueError, match='not found'):
        _ai.check_skill(46999, 'w')
    reg = game.gfmod._registry
    reg.g_Decls.append({'kind': 'skill', 'mod_id': 'alpha', 'sid': 46001, 'base': None, 'cls': object, 'meta': {'host': 'monster'}})
    reg.g_Decls.append({'kind': 'skill', 'mod_id': 'alpha', 'sid': 9081, 'base': None, 'cls': object, 'meta': {'host': None}})
    reg.g_Decls.append({'kind': 'attack', 'mod_id': 'alpha', 'sid': 9301, 'base': SLAM, 'cls': object, 'meta': {}})
    reg.g_Decls.append({'kind': 'attack', 'mod_id': 'alpha', 'sid': 9302, 'base': 9002, 'cls': object, 'meta': {}})
    assert _ai.check_skill(46001, 'w') == 'skill' and _ai.check_skill(9301, 'w') == 'attack'
    with pytest.raises(ValueError, match='host="monster"'):
        _ai.check_skill(9081, 'w')
    with pytest.raises(ValueError, match='not a game monster skill'):
        _ai.check_skill(9302, 'w')


# ---- 校验 ----
def _ai_with(game, **body):
    return make_ai(game, **body)


@pytest.mark.parametrize('case, msg', [
    ('base_and_skeleton', 'base and skeleton'),
    ('no_ai', 'needs a nested class AI'),
    ('config', 'Config is for base='),
    ('skeleton_missing', 'skeleton monster 99999 not found'),
    ('skill_missing', 'not found'),
    ('not_monster_skill', 'not a monster skill'),
    ('weight', 'weight'),
    ('dist', 'dist'),
    ('repeat', 'repeat'),
    ('when', 'when must be callable'),
    ('no_moves', 'at least one'),
    ('phase_order', 'strictly decreasing'),
    ('phase_range', 'hp_below'),
    ('cooldown', 'cooldown_scale'),
    ('sense_key', 'sense has no key'),
    ('keep', 'keep_distance'),
    ('tree', 'behavior tree'),
    ('attr', 'no monster attribute'),
    ('elite', 'elite must be'),
    ('scale', 'scale must be'),
    ('exp', 'exp must be'),
    ('passive', 'not declared with @passive'),
])
def test_invalid_skeleton_declarations_touch_nothing(skills, case, msg):
    game = skills
    ai = game.gfmod.ai
    snap = snapshot(game)
    kw = {}
    ai_cls = None
    body = None
    if case == 'base_and_skeleton':
        cls = type('X', (object,), {'__module__': 'gfmods.alpha.x', 'AI': make_ai(game)})
        game.gfmod.monster(40031, 21013, 'X', skeleton=21013)(cls)
    else:
        if case == 'no_ai':
            cls = type('X', (object,), {'__module__': 'gfmods.alpha.x'})
            game.gfmod.monster(40031, skeleton=21013)(cls)
        else:
            if case == 'config':
                body = {'Config': type('Config', (), {'m_Shape': 3})}
            elif case == 'skeleton_missing':
                kw['skeleton'] = 99999
            elif case == 'skill_missing':
                ai_cls = make_ai(game, moves=[ai.use(46999)])
            elif case == 'not_monster_skill':
                ai_cls = make_ai(game, moves=[ai.use(9002)])
            elif case == 'weight':
                ai_cls = make_ai(game, moves=[ai.use(SLAM, weight=0)])
            elif case == 'dist':
                ai_cls = make_ai(game, moves=[ai.use(SLAM, dist=(5, 2))])
            elif case == 'repeat':
                ai_cls = make_ai(game, moves=[ai.use(SLAM, repeat=(0, 2))])
            elif case == 'when':
                ai_cls = make_ai(game, moves=[ai.use(SLAM, when=3)])
            elif case == 'no_moves':
                ai_cls = make_ai(game, moves=[])
            elif case == 'phase_order':
                ai_cls = make_ai(game, phases=[ai.phase(hp_below=0.3), ai.phase(hp_below=0.5)])
            elif case == 'phase_range':
                ai_cls = make_ai(game, phases=[ai.phase(hp_below=1.5)])
            elif case == 'cooldown':
                ai_cls = make_ai(game, phases=[ai.phase(hp_below=0.5, cooldown_scale=0)])
            elif case == 'sense_key':
                ai_cls = make_ai(game, sense={'hear': 3})
            elif case == 'keep':
                ai_cls = make_ai(game, keep_distance=(5, 1))
            elif case == 'tree':
                ai_cls = make_ai(game, tree='MonsterNear.NoSuchFsm')
            elif case == 'attr':
                kw['attrs'] = {'Luck': 3}
            elif case == 'elite':
                kw['elite'] = 1
            elif case == 'scale':
                kw['scale'] = 20
            elif case == 'exp':
                kw['exp'] = -1
            elif case == 'passive':
                kw['passives'] = [18999]
            declare(game, ai_cls=ai_cls, body=body, **kw)
    with pytest.raises(ValueError) as e:
        apply(game)
    assert msg in str(e.value), str(e.value)
    assert snapshot(game) == snap


@pytest.mark.parametrize('kw, msg', [({'attrs': {'HPMax': 1}}, 'only for skeleton'), ({'scale': 2.0}, 'only for skeleton'),
                                     ({'elite': True}, 'only for skeleton'), ({'exp': 3}, 'only for skeleton')])
def test_skeleton_only_params_rejected_on_variant(skills, kw, msg):
    game = skills
    cls = type('V', (object,), {'__module__': 'gfmods.alpha.x'})
    game.gfmod.monster(40011, 21013, 'Proto', **kw)(cls)
    with pytest.raises(ValueError, match=msg):
        apply(game)


def test_ai_class_rejected_on_variant(skills):
    game = skills
    cls = type('V', (object,), {'__module__': 'gfmods.alpha.x', 'AI': make_ai(game)})
    game.gfmod.monster(40011, 21013, 'Proto')(cls)
    with pytest.raises(ValueError, match='class AI is only for skeleton'):
        apply(game)


def test_neither_base_nor_skeleton(skills):
    game = skills
    cls = type('V', (object,), {'__module__': 'gfmods.alpha.x'})
    game.gfmod.monster(40011)(cls)
    with pytest.raises(ValueError, match='needs base='):
        apply(game)


def test_pfai_id_used_by_game(skills):
    game = skills
    pfai_pkg().g_PFAIModule[390031] = object()
    declare(game)
    with pytest.raises(ValueError, match='PFAI id 390031 is already used by the game'):
        apply(game)


# ---- 从源码引导 ----
SRC = '''
from gfmod import monster, ai

@monster(sid=40031, skeleton=21013, name={'SimpleCN': '酸蚀重甲'}, attrs={'HPMax': 380000}, elite=True, scale=1.2)
class AcidBrute(object):
    class AI(ai.Brain):
        sense = {'view': 30, 'angle': 90}
        keep_distance = (0, 12)
        moves = [ai.use(%d, weight=10, dist=(0, 4)), ai.use(%d, weight=6, dist=(4, 20), repeat=(1, 3))]
        phases = [ai.phase(hp_below=0.5, add=[ai.use(%d, weight=20, dist=(0, 6))], cooldown_scale=0.6)]
''' % (SLAM, BOLT, SLAM)


def test_boot_from_source(skills, finder_mod, tmp_path):
    game = skills
    mods = add_mods(tmp_path, finder_mod, [('alpha', {'mons.py': SRC})])
    st = game.gfmod._boot(session(mods))
    assert st['ok'], st['error']
    assert st['monsters'] == [40031]
    info = st['inspect_monsters']['40031']
    assert info['name'] == '酸蚀重甲' and info['ai']['registered'] and info['phases'] == {'1': 35000, '2': 35001}
    assert info['perform_list'] == [BOLT, 35002]
