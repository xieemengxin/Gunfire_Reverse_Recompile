import importlib

import pytest

from test_hero import declare_hero, install
from test_skill import FakeSkill, apply, declare_skill, module


def declare_mode(game, mid='fist', mod='alpha', enter=9090, keys=None, exit_key='F', forbid=None, show=None, crosshair=None):
    cls = type('Mode_%s' % mid, (object,), {'__module__': 'gfmods.%s.x' % mod})
    game.gfmod._registry.declare('mode', mod, mid, None, cls,
                                 {'enter': enter, 'keys': keys if keys is not None else {'Mouse1': 9081, 'LeftShift': {'skill': 9083, 'fallback': 'vanilla'}},
                                  'exit_key': exit_key, 'forbid': forbid if forbid is not None else ['fire', 'aim', 'switch_weapon'], 'show': show,
                                  'crosshair': crosshair})
    return cls


def setup_fist(game, hero_keys=None):
    declare_skill(game, sid=9090, key='X', cooldown=0.5, nodes=[('Wait', 'Timer', {'time': 0.2})])
    declare_skill(game, sid=9081, key='Z')
    declare_skill(game, sid=9083, key='V')
    declare_mode(game)
    declare_hero(game, sid=540)
    game.gfmod._registry.g_Decls[-1]['meta'].update({'modes': ['fist'], 'keys': hero_keys if hero_keys is not None else {'E': 9090, 'Q': None}})


def hero_obj(iID=7):
    return importlib.import_module('cl_warrior').CWarrior(iID)


def cast(game, sid, oHero, end=True):
    # end=True：放完（技能结束）——否则它一直算"正在放"，按 blocking 缺省值会阻塞之后的技能
    skill = FakeSkill()
    skill.GetAttack = lambda: oHero
    skill.m_Base = {'AID': oHero.m_ID}
    oMod = module(game, sid)
    oMod.Action(skill)
    if end:
        oMod.End(skill)
    return skill


def test_mode_registered_rule_and_hero_skills(game):
    setup_fist(game)
    apply(game)
    forbid = importlib.import_module('cl_forbid')
    assert dict(forbid.g_Rule2Forbid[19000]) == {1001: 1, 1034: 1, 1007: 1, 1004: 1, 1023: 1}
    hero = game.cl_hero.GetHeroData(540)
    assert set([9090, 9081, 9083]) <= set(hero.m_PerformList)
    decl = importlib.import_module('gfmod._hero').decl_of(540)
    assert decl['modes_resolved'] == ['fist']
    assert decl['keys_resolved'] == {'E': {'skill': 9090, 'fallback': 'swallow'}, 'Q': {'skill': None, 'fallback': 'swallow'}}
    st = game.gfmod._registry.state()
    assert st['modes'] == ['fist']


def test_mode_forbid_covers_what_vanilla_checks(game):
    # 冲刺 1310 查 1022（careerpf/p1310.py:471）、位移状态查 1033；右键武器技能查 1019（attack/p9198.py:337）、p9094 查 1014；开镜只查 1007
    declare_skill(game, sid=9090, key='X', cooldown=0.5, nodes=[('Wait', 'Timer', {'time': 0.2})])
    declare_skill(game, sid=9081, key='Z')
    declare_skill(game, sid=9083, key='V')
    declare_mode(game, forbid=['dash', 'weapon_skill', 'aim'])
    apply(game)
    assert dict(importlib.import_module('cl_forbid').g_Rule2Forbid[19000]) == {1022: 1, 1033: 1, 1014: 1, 1019: 1, 1007: 1}


def test_toggle_enter_exit_forbid_and_broadcast(game):
    setup_fist(game)
    apply(game)
    snet = importlib.import_module('cl_snetwar')
    del snet.g_Sent[:]
    oHero = hero_obj()
    cast(game, 9090, oHero)
    M = importlib.import_module('gfmod._mode')
    assert M.mode_of(oHero) == 'fist' and oHero.m_ForbidRuleInfo == {19000: {'gfmod_mode_fist': 1}}
    assert snet.g_Sent == [('ActionSM', 7, 1, 'gfmod:mode:fist:1', 0.0)]
    cast(game, 9090, oHero)
    assert M.mode_of(oHero) is None and oHero.m_ForbidRuleInfo == {}
    assert snet.g_Sent[-1] == ('ActionSM', 7, 1, 'gfmod:mode:fist:0', 0.0)


def test_mode_skills_only_in_mode(game):
    setup_fist(game)
    apply(game)
    oHero = hero_obj()
    fist = game.cl_perform.GetPerformModule(9081)
    enter = game.cl_perform.GetPerformModule(9090)
    assert fist().CanUse(oHero, {}) == 0                 # 不在形态里：形态技能放不出
    assert enter().CanUse(oHero, {}) == 1                # enter 技能任何时候都能放
    cast(game, 9090, oHero)
    assert fist().CanUse(oHero, {}) == 1


def test_die_and_leave_scene_exit_mode(game):
    setup_fist(game)
    apply(game)
    install(game)
    M = importlib.import_module('gfmod._mode')
    oHero = hero_obj()
    cast(game, 9090, oHero)
    oHero.Die(1, None)
    assert oHero.died == 1 and M.mode_of(oHero) is None and oHero.m_ForbidRuleInfo == {}
    cast(game, 9090, oHero)
    assert oHero.LeaveScene(5) == 5 and M.mode_of(oHero) is None


@pytest.mark.parametrize('kw,msg', [
    ({'mid': 'Fist'}, 'id must be'),
    ({'enter': 1302}, 'must be declared with @skill'),
    ({'enter': '9090'}, 'enter must be'),
    ({'keys': {'Mouse1': 9999}}, 'must be declared with @skill'),
    ({'keys': {'Space': 9081}}, '不可用'),
    ({'keys': {'Mouse1': {'skill': 9081, 'fallback': 'maybe'}}}, 'fallback'),
    ({'keys': {'Mouse1': 9090}}, 'enter skill'),
    ({'keys': {'F': 9081}}, 'also bound'),
    ({'forbid': ['fire', 'fly']}, '未知项'),
    ({'exit_key': 'Space'}, 'exit_key'),
    ({'crosshair': 'ring'}, 'crosshair must be a dict'),
    # pips 样式：逻辑层用规格里同一个校验函数（_skillspec.check_crosshair_pips，SDK 构建时调的也是它）
    ({'crosshair': {'style': 'pips', 'skill': 9081, 'pips': {'shape': 'star'}}}, 'pips.shape'),
    ({'crosshair': {'style': 'pips', 'skill': 9081, 'bar': {'length': 300}}}, 'bar.length'),
    ({'crosshair': {'style': 'pips', 'skill': 9081, 'segments': 9}}, 'segments'),
    ({'crosshair': {'style': 'pips', 'skill': 9090}}, 'keys'),
    ({'crosshair': {'style': 'pips', 'skill': 9081, 'size': 22}}, "没有参数 'size'"),
    ({'crosshair': {'default': {'style': 'pips', 'skill': 9081, 'dot': {'color': 'blue'}}, 'while': {}}}, 'dot.color'),
])
def test_mode_invalid(game, kw, msg):
    declare_skill(game, sid=9090, key='X', cooldown=0.5, nodes=[('Wait', 'Timer', {'time': 0.2})])
    declare_skill(game, sid=9081, key='Z')
    declare_mode(game, **kw)
    with pytest.raises(ValueError, match=msg):
        apply(game)
    assert 19000 not in importlib.import_module('cl_forbid').g_Rule2Forbid


@pytest.mark.parametrize('meta,msg', [
    ({'modes': ['nope']}, 'not declared with @mode'),
    ({'modes': 'fist'}, 'modes must be a list'),
    ({'keys': {'E': 1302}}, 'must be declared with @skill'),
    ({'keys': {'Space': None}}, '不可用'),
    ({'keys': {'Z': 9090}, 'extra_skills': [9081]}, 'both extra_skills and keys'),
])
def test_hero_mode_keys_invalid(game, meta, msg):
    setup_fist(game)
    game.gfmod._registry.g_Decls[-1]['meta'].update(meta)
    with pytest.raises(ValueError, match=msg):
        apply(game)


def test_reapply_does_not_mistake_own_forbid_rule_for_the_games(game):
    # 实机：每局开始重新 apply 时报 "forbid rule 19000 is already used by the game"——
    # 表里留着上一轮我们自己写的规则，而本轮的登记表已清空。此后形态没有规则号、资源也没登记。
    setup_fist(game)
    apply(game)
    mode = importlib.import_module('gfmod._mode')
    forbid = importlib.import_module('cl_forbid')
    rule = mode.g_Rules['fist']
    kept = dict(forbid.g_Rule2Forbid[rule])
    mode.g_Rules.clear()
    if rule not in forbid.g_Rule2Forbid:           # 上一轮写的规则还在表里
        importlib.import_module('gfmod._tables').set_item(forbid, 'g_Rule2Forbid', rule, kept)
    decl = [d for d in game.gfmod._registry.declarations('mode')][0]
    mode.apply_mode(decl)
    assert mode.g_Rules['fist'] == rule


def test_mode_crosshair_is_client_only(game):
    # 形态准星只有客户端用：装饰器收下（构建时已校验），逻辑层的形态规则、按键、技能都不受影响
    cls = type('FistX', (object,), {'__module__': 'gfmods.alpha.x'})
    game.gfmod.mode(id='fist', enter=9090, keys={'Mouse1': 9081}, crosshair={'style': 'ring', 'skill': 9081, 'segments': 'charges'})(cls)
    decl = [d for d in game.gfmod._registry.g_Decls if d['kind'] == 'mode'][-1]
    assert decl['meta']['crosshair'] == {'style': 'ring', 'skill': 9081, 'segments': 'charges'}
    declare_skill(game, sid=9090, key='X', cooldown=0.5, nodes=[('Wait', 'Timer', {'time': 0.2})])
    declare_skill(game, sid=9081, key='Z')
    apply(game)
    M = importlib.import_module('gfmod._mode')
    assert M.g_Rules['fist'] == 19000 and 'crosshair' not in decl['spec']


def test_mode_crosshair_states_are_client_only(game):
    # 分状态的写法（default + while）同样只是收下：按住哪个技能换哪个准星全在客户端
    cls = type('FistY', (object,), {'__module__': 'gfmods.alpha.x'})
    xh = {'default': {'style': 'ring', 'skill': 9081}, 'while': {'9081:charge': {'style': 'progress'}}}
    game.gfmod.mode(id='fist', enter=9090, keys={'Mouse1': 9081}, crosshair=xh)(cls)
    declare_skill(game, sid=9090, key='X', cooldown=0.5, nodes=[('Wait', 'Timer', {'time': 0.2})])
    declare_skill(game, sid=9081, key='Z', hold=True)
    apply(game)
    decl = [d for d in game.gfmod._registry.g_Decls if d['kind'] == 'mode'][-1]
    assert decl['meta']['crosshair'] == xh and 'crosshair' not in decl['spec']


@pytest.mark.parametrize('xh', [
    {'style': 'pips', 'skill': 9081, 'segments': 'charges', 'bar': {'length': 260, 'offset': 70}, 'pips': {'shape': 'chevron', 'lit': 'auto'}},
    {'default': {'style': 'pips', 'skill': 9081, 'segments': 4}, 'while': {'9081:charge': {'style': 'progress'}}},
])
def test_mode_crosshair_pips_checked_then_client_only(game, xh):
    # pips 样式在逻辑层也按规格校验一遍（与 SDK 同一个函数），合法的照样只是收下、不进逻辑层的形态规格
    cls = type('FistP', (object,), {'__module__': 'gfmods.alpha.x'})
    game.gfmod.mode(id='fist', enter=9090, keys={'Mouse1': 9081}, crosshair=xh)(cls)
    declare_skill(game, sid=9090, key='X', cooldown=0.5, nodes=[('Wait', 'Timer', {'time': 0.2})])
    declare_skill(game, sid=9081, key='Z', hold=True)
    apply(game)
    decl = [d for d in game.gfmod._registry.g_Decls if d['kind'] == 'mode'][-1]
    assert decl['meta']['crosshair'] == xh and 'crosshair' not in decl['spec']
    assert importlib.import_module('gfmod._mode').g_Rules['fist'] == 19000


# ---- 缺省形态（@hero(default_mode=)）与没有 enter 的形态 ----

def setup_default(game, enter=None, exit_key=None, default='fist', modes=('fist',)):
    if enter is not None:
        declare_skill(game, sid=enter, key='X', cooldown=0.5, nodes=[('Wait', 'Timer', {'time': 0.2})])
    declare_skill(game, sid=9081, key='Z')
    declare_skill(game, sid=9083, key='V')
    declare_mode(game, enter=enter, exit_key=exit_key)
    declare_hero(game, sid=540)
    game.gfmod._registry.g_Decls[-1]['meta'].update({'modes': list(modes), 'default_mode': default, 'keys': {'Q': None}})


def default_hero(iID=7, sid=540):
    oHero = hero_obj(iID)
    oHero.m_SID = sid
    return oHero


def enter_scene(oHero, iOld=0):
    return importlib.import_module('cl_hero').CBaseHero.EnterScene(oHero, iOld)


def relife(oHero):
    return importlib.import_module('cl_hero').CBaseHero.OnRelife(oHero)


def test_default_mode_without_enter_registers(game):
    setup_default(game)
    apply(game)
    M = importlib.import_module('gfmod._mode')
    assert M.g_Rules['fist'] == 19000 and M.g_Enter == {} and M.inspect_mode('fist')['enter'] is None
    hero = game.cl_hero.GetHeroData(540)
    assert set([9081, 9083]) <= set(hero.m_PerformList) and None not in hero.m_PerformList
    assert M.default_of(default_hero()) == 'fist' and M.default_of(default_hero(sid=101)) is None


def test_default_mode_lifecycle(game):
    # 进场自动进入 -> 死亡退出 -> 复活重进 -> 离场退出 -> 进新场景重进；Forbid 与 UnForbid 始终成对
    setup_default(game)
    apply(game)
    install(game)
    M = importlib.import_module('gfmod._mode')
    snet = importlib.import_module('cl_snetwar')
    del snet.g_Sent[:]
    oHero = default_hero()
    assert enter_scene(oHero, 0) == 0
    assert M.mode_of(oHero) == 'fist' and oHero.m_ForbidRuleInfo == {19000: {'gfmod_mode_fist': 1}}
    assert snet.g_Sent == [('ActionSM', 7, 1, 'gfmod:mode:fist:1', 0.0)]
    assert game.cl_perform.GetPerformModule(9081)().CanUse(oHero, {}) == 1         # 形态技能开局就能放
    enter_scene(oHero, 3)                                                          # 同一场景内再 Goto：已在形态里，不重复进入 / 广播
    assert len(snet.g_Sent) == 1 and oHero.m_ForbidRuleInfo == {19000: {'gfmod_mode_fist': 1}}
    oHero.Die(1, None)
    assert M.mode_of(oHero) is None and oHero.m_ForbidRuleInfo == {} and snet.g_Sent[-1] == ('ActionSM', 7, 1, 'gfmod:mode:fist:0', 0.0)
    enter_scene(oHero, 3)                                                          # 死着进场：不进入
    assert M.mode_of(oHero) is None
    relife(oHero)
    assert M.mode_of(oHero) == 'fist' and oHero.m_ForbidRuleInfo == {19000: {'gfmod_mode_fist': 1}}
    assert snet.g_Sent[-1] == ('ActionSM', 7, 1, 'gfmod:mode:fist:1', 0.0)
    oHero.LeaveScene(5)
    assert M.mode_of(oHero) is None and oHero.m_ForbidRuleInfo == {}
    enter_scene(oHero, 4)
    assert M.mode_of(oHero) == 'fist' and oHero.m_ForbidRuleInfo == {19000: {'gfmod_mode_fist': 1}}
    assert [m[3] for m in snet.g_Sent] == ['gfmod:mode:fist:1', 'gfmod:mode:fist:0', 'gfmod:mode:fist:1', 'gfmod:mode:fist:0', 'gfmod:mode:fist:1']


def test_heroes_without_default_mode_are_untouched(game):
    setup_fist(game)
    apply(game)
    install(game)
    M = importlib.import_module('gfmod._mode')
    oHero = default_hero()
    enter_scene(oHero, 0)
    relife(oHero)
    oOther = default_hero(8, sid=101)                                              # 原版英雄
    enter_scene(oOther, 0)
    assert M.mode_of(oHero) is None and M.mode_of(oOther) is None and oHero.m_ForbidRuleInfo == {}


def test_default_mode_with_enter_can_still_toggle(game):
    # 缺省形态也可以带切换技能：开局在形态里，按退出键退出（不再自动回去），再放 enter 进入
    setup_default(game, enter=9090, exit_key='F')
    apply(game)
    install(game)
    M = importlib.import_module('gfmod._mode')
    oHero = default_hero()
    enter_scene(oHero, 0)
    cast(game, 9090, oHero)
    assert M.mode_of(oHero) is None and oHero.m_ForbidRuleInfo == {}
    cast(game, 9090, oHero)
    assert M.mode_of(oHero) == 'fist'


def test_leaving_another_mode_returns_to_default(game):
    declare_skill(game, sid=9092, key='Y', cooldown=0.5, nodes=[('Wait', 'Timer', {'time': 0.2})])
    declare_mode(game, mid='palm', enter=9092, keys={}, exit_key='F', forbid=['fire'])
    setup_default(game, modes=('fist', 'palm'))
    apply(game)
    install(game)
    M = importlib.import_module('gfmod._mode')
    oHero = default_hero()
    enter_scene(oHero, 0)
    cast(game, 9092, oHero)
    assert M.mode_of(oHero) == 'palm' and oHero.m_ForbidRuleInfo == {19001: {'gfmod_mode_palm': 1}}
    cast(game, 9092, oHero)
    assert M.mode_of(oHero) == 'fist' and oHero.m_ForbidRuleInfo == {19000: {'gfmod_mode_fist': 1}}


@pytest.mark.parametrize('kw,msg', [
    ({'enter': 9090, 'default': 'palm'}, 'must be one of its modes'),
    ({'exit_key': 'F'}, 'exit_key needs an enter skill'),
])
def test_default_mode_invalid(game, kw, msg):
    setup_default(game, **kw)
    with pytest.raises(ValueError, match=msg):
        apply(game)


def test_mode_without_enter_must_be_default_of_every_hero_using_it(game):
    # 540 把它当缺省形态；541 也挂了它却不是缺省形态 -> 541 永远进不去，报错
    setup_default(game)
    declare_hero(game, sid=541)
    game.gfmod._registry.g_Decls[-1]['meta'].update({'modes': ['fist']})
    with pytest.raises(ValueError, match="hero 541: mode 'fist' has no enter skill"):
        apply(game)


def test_mode_without_enter_needs_a_default_hero(game):
    declare_skill(game, sid=9081, key='Z')
    declare_skill(game, sid=9083, key='V')
    declare_mode(game, enter=None, exit_key=None)
    with pytest.raises(ValueError, match='must be the default_mode of a hero'):
        apply(game)


def test_decorators_accept_default_mode(game):
    cls = type('FistD', (object,), {'__module__': 'gfmods.alpha.x'})
    game.gfmod.mode(id='fist', keys={'Mouse1': 9081})(cls)
    decl = [d for d in game.gfmod._registry.g_Decls if d['kind'] == 'mode'][-1]
    assert decl['meta']['enter'] is None and decl['meta']['exit_key'] is None
    hcls = type('HeroD', (object,), {'__module__': 'gfmods.alpha.x'})
    game.gfmod.hero(sid=540, name='B', slots={'Career': 9081, 'Throw': 9083}, modes=['fist'], default_mode='fist')(hcls)
    assert [d for d in game.gfmod._registry.g_Decls if d['kind'] == 'hero'][-1]['meta']['default_mode'] == 'fist'
