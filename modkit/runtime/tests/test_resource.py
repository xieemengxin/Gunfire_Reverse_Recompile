import importlib

import pytest

from test_hero import install
from test_mode import cast, declare_mode, hero_obj, setup_fist
from test_skill import FakeSkill, apply, declare_skill, module


def declare_res(game, rid='rage', mod='alpha', **meta):
    cls = type('Res_%s' % rid, (object,), {'__module__': 'gfmods.%s.x' % mod})
    dMeta = {'max': 100, 'gain': {'damage': 0.002, 'kill': 3}, 'only_in_mode': 'fist', 'decay': 0.0, 'decay_delay': 3.0,
             'reset_on_death': True, 'name': None}
    dMeta.update(meta)
    game.gfmod._registry.declare('resource', mod, rid, None, cls, dMeta)


def setup(game, cost=True, **meta):
    setup_fist(game)
    declare_res(game, **meta)
    if cost:
        declare_skill(game, sid=9093, key='K', nodes=[('Wait', 'Timer', {'time': 0.2})])
        game.gfmod._registry.g_Decls[-1]['meta']['cost'] = {'rage': 'full'}
        decl = [d for d in game.gfmod._registry.g_Decls if d['kind'] == 'mode'][0]
        decl['meta']['keys'] = dict(decl['meta']['keys'], Q=9093)
    apply(game)
    install(game)
    oHero = hero_obj()
    oHero.m_ModHero = 540
    return oHero


def deal(oHero, dam):
    importlib.import_module('cl_msgcenter').SendMsg(2051, oHero, {'TotalDam': [dam], 'ExcessChange': [], 'DeductionDamage': 0})


def test_gain_only_in_mode_and_broadcast(game):
    oHero = setup(game)
    R = importlib.import_module('gfmod._resource')
    snet = importlib.import_module('cl_snetwar')
    assert R.g_Hero == {540: ['rage']}
    deal(oHero, 500000)                       # 不在形态里：不涨
    assert R.value(oHero, 'rage') == 0
    cast(game, 9090, oHero)
    del snet.g_Sent[:]
    deal(oHero, 500000)                       # 飘字 5000 x 0.002 = 10
    assert R.value(oHero, 'rage') == pytest.approx(10.0)
    assert snet.g_Sent == [('ActionSM', 7, 1, 'gfmod:res:rage:10:100', 0.0)]
    importlib.import_module('cl_msgcenter').SendMsg(2010, oHero, {})
    assert R.value(oHero, 'rage') == pytest.approx(13.0)
    deal(oHero, 10 ** 8)
    assert R.value(oHero, 'rage') == 100     # 封顶


def test_cost_full_gates_and_pays(game):
    oHero = setup(game)
    R = importlib.import_module('gfmod._resource')
    cast(game, 9090, oHero)
    fin = game.cl_perform.GetPerformModule(9093)
    assert fin().CanUse(oHero, {}) == 0
    R.set_value(oHero, 'rage', 100, 'test')
    assert fin().CanUse(oHero, {}) == 1
    cast(game, 9093, oHero)
    assert R.value(oHero, 'rage') == 0


def test_die_resets_and_decay(game):
    oHero = setup(game, decay=10.0, decay_delay=1.0)
    R = importlib.import_module('gfmod._resource')
    cast(game, 9090, oHero)
    deal(oHero, 1000000)                      # 20
    key = 'gfmod_res_decay_rage'
    assert key in oHero.calls
    oHero.run_call(key)                       # 0.5 秒：还没到 decay_delay
    assert R.value(oHero, 'rage') == pytest.approx(20.0)
    oHero.run_call(key)                       # 1.0 秒：开始衰减 10/秒 x 0.5
    assert R.value(oHero, 'rage') == pytest.approx(15.0)
    oHero.Die(1, None)
    assert R.value(oHero, 'rage') == 0


@pytest.mark.parametrize('meta,msg', [
    ({'max': 0}, 'max must be'), ({'gain': {'heal': 1}}, 'gain must be'), ({'only_in_mode': 'palm'}, 'not declared with @mode'),
    ({'decay': -1}, 'decay'), ({'reset_on_death': 1}, 'reset_on_death'),
])
def test_resource_invalid(game, meta, msg):
    setup_fist(game)
    declare_res(game, **meta)
    with pytest.raises(ValueError, match=msg):
        apply(game)


def test_cost_unknown_resource(game):
    declare_skill(game, sid=9093, key='K')
    game.gfmod._registry.g_Decls[-1]['meta']['cost'] = {'mana': 10}
    with pytest.raises(ValueError, match='not declared with @resource'):
        apply(game)


def test_invulnerable(game):
    declare_skill(game)
    apply(game)
    act = importlib.import_module('cl_action')
    del act.g_Calls[:]
    assert game.gfmod.fx.invulnerable(FakeSkill(), 4.0)
    assert game.gfmod.fx.invulnerable(FakeSkill(), 1.0, full=True, until_skill_end=False)
    assert act.g_Calls == [('AttackerAddState', 33060, 400, 1), ('AttackerAddState', 1009, 100, 0)]
    with pytest.raises(ValueError):
        game.gfmod.fx.invulnerable(FakeSkill(), 0)


def test_jumpattack_and_timer_mark(game):
    declare_skill(game, nodes=[('Rise', 'JumpAttack', {'toward': 'up', 'stop_on_hit': False, 'speed': 20.0, 'time': 0.4}),
                               ('Aim', 'Timer', {'time': 1.5, 'hover': True, 'mark': 6.0, 'confirm': 'Mouse0'}),
                               ('Dive', 'JumpAttack', {'toward': 'mark', 'speed': 45.0, 'time': 1.0})])
    apply(game)
    oMod = module(game, 9081)
    skill = FakeSkill()
    oMod.Action(skill)
    assert skill.m_Shown[0][1] == (0, 0, 40, 40, 20.0, 1.0)
    oMod.CCartoon0.End(skill)
    assert skill.m_Shown[1][1] == (150, 1)
    oMod.CCartoon1.End(skill)
    assert skill.m_Shown[2][1] == (0, 0, 100, 5, 45.0, 1.0)


def test_toward_mark_needs_mark_timer(game):
    declare_skill(game, nodes=[('Aim', 'Timer', {'time': 1.0}), ('Dive', 'JumpAttack', {'toward': 'mark'})])
    with pytest.raises(ValueError, match='toward="mark"'):
        apply(game)


def test_skill_aim_allows_toward_mark_and_is_validated(game):
    declare_skill(game, nodes=[('Hop', 'JumpAttack', {'toward': 'mark', 'lift': 1.3, 'stop_on_hit': False, 'time': 0.15}),
                               ('Dive', 'JumpAttack', {'toward': 'mark', 'speed': 32.0, 'time': 0.6}),
                               ('Hit', 'DirectPos', {'shape': 'sector', 'facing': 'dash', 'angle': 140.0})])
    game.gfmod._registry.g_Decls[-1]['meta']['aim'] = {'max_range': 15.0, 'shape': 'sector', 'radius': 5.0}
    apply(game)
    spec = game.gfmod._registry.g_Decls[-1]['spec']
    assert spec['aim'] == {'max_range': 15.0, 'shape': 'sector', 'radius': 5.0, 'angle': 120.0, 'tap': 0.5, 'tap_time': 0.2, 'inner': 0.0, 'near': 1.5, 'move_scale': 1.0,
                           'line': True}
    oMod = module(game, 9081)
    skill = FakeSkill()
    oMod.Action(skill)
    assert skill.m_Shown[0][1] == (0, 0, 15, 15, 30.0, 1.0)       # 起跳：不停在命中上，最短时长 = 总时长


@pytest.mark.parametrize('aim,msg', [({'max_range': 0}, '超出范围'), ({'shape': 'blob'}, '之一'), ({'range': 3}, '没有参数'), ('far', 'aim 必须是')])
def test_skill_aim_invalid(game, aim, msg):
    declare_skill(game)
    game.gfmod._registry.g_Decls[-1]['meta']['aim'] = aim
    with pytest.raises(ValueError, match=msg):
        apply(game)
