import sys

import pytest

from test_boot import add_mods, session
from test_registry import declare_weapon


def declare_attack(game, sid=9050, mod='alpha', base=9404, attrs=None, nodes=None, name=None):
    body = {'__module__': 'gfmods.%s.x' % mod}
    body.update(attrs or {})
    for n, d in (nodes or {}).items():
        body['Node%d' % n] = type('Node%d' % n, (object,), dict(d, __module__='gfmods.%s.x' % mod))
    cls = type('Atk%s' % sid, (object,), body)
    game.gfmod._registry.declare('attack', mod, sid, base, cls, {'name': name})
    return cls


def hit3(cls, skill):
    return 'new-hit-3'


def perform(game, sid):
    return game.cl_perform.GetPerformModule(sid)


def test_derived_class(game):
    declare_attack(game)
    game.gfmod._registry.apply()
    new, old = perform(game, 9050), perform(game, 9404)
    assert new.m_SID == 9050 and old.m_SID == 9404
    oMod = game.cl_perform.g_PerformModule[9050]
    assert oMod.__name__ == 'gfmods_gen.attack.p9050' and sys.modules[oMod.__name__] is oMod
    assert new.__mro__[1] is oMod.__dict__['CPerform'].__mro__[1] and new.__mro__[1].__module__ == oMod.__name__
    assert not issubclass(new, old)
    assert game.cl_perform.load.g_PerformPath[9050] == 'gfmods_gen.attack'
    assert 'gfmods_gen' in sys.modules and 'gfmods_gen.attack' in sys.modules
    assert old.m_Name == 'Shark'


def test_node_override_and_global_refs(game):
    declare_attack(game, nodes={3: {'Hit': classmethod(hit3)}})
    game.gfmod._registry.apply()
    perform(game, 9404)
    oBase = game.cl_perform.g_PerformModule[9404]
    oNew = game.cl_perform.g_PerformModule[9050]
    assert oBase.CCartoon3.Hit(None) == 'orig-hit-3' and oBase.CCartoon3.__module__ == oBase.__name__
    assert oNew.CCartoon3.Hit(None) == 'new-hit-3'
    assert oNew.CCartoon3.__name__ == 'CCartoon3' and oNew.CCartoon3.__mro__[1].__module__ == oNew.__name__
    assert not issubclass(oNew.CCartoon3, oBase.CCartoon3)
    assert oNew.CCartoon2 is not oBase.CCartoon2 and oNew.CCartoon2.Hit(None) == 'orig-hit-2'
    assert oNew.CCartoon2.__module__ == oNew.__name__
    # CCartoon1.Hit 经全局名 CCartoon3 走到覆盖后的类
    assert oNew.CCartoon1.Hit('s') is oNew.CCartoon3
    assert oBase.CCartoon1.Hit('s') is oBase.CCartoon3


def test_action_uses_new_globals(game):
    declare_attack(game)
    game.gfmod._registry.apply()
    fn = perform(game, 9050).m_ActionInfo[1]
    oNew = game.cl_perform.g_PerformModule[9050]
    oBase = game.cl_perform.g_PerformModule[9404]
    assert fn is oNew.Action and fn.__globals__ is oNew.__dict__
    assert perform(game, 9404).m_ActionInfo[1] is oBase.Action
    mobject = sys.modules['cl_perform.cartoon.mobject']
    del mobject.g_Calls[:]
    fn(None)
    assert [c[0] for c in mobject.g_Calls] == [oNew.CCartoon1, oNew.CCartoon2]


def test_perform_attrs_and_dict_merge(game):
    declare_attack(game, attrs={'m_BulletUse': 5, 'm_BaseAttrData': {'ColdTime': 9}}, name={'SimpleCN': '试爆弹'})
    game.gfmod._registry.apply()
    new, old = perform(game, 9050), perform(game, 9404)
    assert new.m_BulletUse == 5 and new.m_BaseAttrData == {'ColdTime': 9, 'ChargeTime': 2}
    assert new.m_Name == '试爆弹'
    assert old.m_BulletUse == 1 and old.m_BaseAttrData == {'ColdTime': 1, 'ChargeTime': 2}
    assert game.cl_perform.g_PerformModule[9050].CPerform is new


def test_apply_twice_same_module(game):
    declare_attack(game)
    game.gfmod._registry.apply()
    oMod = game.cl_perform.g_PerformModule[9050]
    game.gfmod._registry.apply()
    assert game.cl_perform.g_PerformModule[9050] is oMod
    assert list(game.cl_perform.g_PerformModule).count(9050) == 1
    del game.cl_perform.g_PerformModule[9050]
    game.gfmod._registry.apply()
    assert game.cl_perform.g_PerformModule[9050] is oMod
    assert game.cl_perform.GetPerformModule(9050) is oMod.CPerform


@pytest.mark.parametrize('sid', [8999, 10000, True, '9050'])
def test_sid_out_of_range(game, sid):
    declare_attack(game, sid=sid)
    with pytest.raises(ValueError, match='out of range'):
        game.gfmod._registry.apply()


def test_sid_used_by_game(game):
    declare_attack(game, sid=9002)
    with pytest.raises(ValueError, match='9002.*already used by the game'):
        game.gfmod._registry.apply()


def test_sid_used_by_loaded_game_module(game):
    perform(game, 9002)      # 已进缓存
    declare_attack(game, sid=9002)
    with pytest.raises(ValueError, match='already used by the game'):
        game.gfmod._registry.apply()


def test_sid_used_by_path_table(game):
    game.cl_perform.load.g_PerformPath[9100] = 'somewhere'
    declare_attack(game, sid=9100)
    with pytest.raises(ValueError, match='already used by the game'):
        game.gfmod._registry.apply()


def test_base_missing(game):
    declare_attack(game, base=9999)
    with pytest.raises(ValueError, match='9050.*base'):
        game.gfmod._registry.apply()


def test_node_missing(game):
    declare_attack(game, nodes={7: {}})
    with pytest.raises(ValueError, match='node 7'):
        game.gfmod._registry.apply()


def test_node_ambiguous(game):
    declare_attack(game, base=9404, nodes={1: {}})
    # 复制一个同号节点类，制造歧义
    orig_clone = game.gfmod._apply._clone_module

    def clone(b, n):
        m = orig_clone(b, n)
        m.CCartoon1b = type('CCartoon1b', (m.CCartoon1,), {'__module__': n})
        return m
    game.gfmod._apply._clone_module = clone
    try:
        with pytest.raises(ValueError, match='node 1.*ambiguous'):
            game.gfmod._registry.apply()
    finally:
        game.gfmod._apply._clone_module = orig_clone


def test_no_code_object(game):
    perform(game, 9404)
    game.cl_perform.g_PerformModule[9404].__spec__ = None
    declare_attack(game)
    with pytest.raises(ValueError, match='code object'):
        game.gfmod._registry.apply()


def att(game, sid):
    return game.cl_item.GetItemCls(sid).m_ComponentAttr['Perform']['AttPerform']


@pytest.mark.parametrize('attrs', [None, {'m_ComponentAttr': {'Extra': {'X': 1}}}])
def test_weapon_skills(game, attrs):
    declare_attack(game)
    declare_weapon(game, attrs=attrs)
    game.gfmod._registry.g_Decls[-1]['meta']['skills'] = {0: {'skill': 9050, 'trigger': 'TRIGGER_SINGLE'}}
    game.gfmod._registry.apply()
    assert att(game, 1901) == {0: (9050, 3, 200, 0), 1: (9002, 3, 125, 0)}
    assert att(game, 1002) == {0: (9002, 3, 200, 0), 1: (9002, 3, 125, 0)}
    assert game.gfmod._apply.inspect_weapon(1901)['att_perform'] == {'0': 9050, '1': 9002}


def test_weapon_skill_slot_missing(game):
    declare_attack(game)
    declare_weapon(game)
    game.gfmod._registry.g_Decls[-1]['meta']['skills'] = {5: {'skill': 9050}}
    with pytest.raises(ValueError, match='slot 5'):
        game.gfmod._registry.apply()
    assert att(game, 1002)[0] == (9002, 3, 200, 0)


def test_weapon_skill_missing(game):
    declare_weapon(game)
    game.gfmod._registry.g_Decls[-1]['meta']['skills'] = {0: {'skill': 9777}}
    with pytest.raises(ValueError, match='9777'):
        game.gfmod._registry.apply()


def test_weapon_may_use_game_skill(game):
    declare_weapon(game)
    game.gfmod._registry.g_Decls[-1]['meta']['skills'] = {1: {'skill': 9404}}
    game.gfmod._registry.apply()
    assert att(game, 1901)[1] == (9404, 3, 125, 0)


MOD_SRC = '''
from gfmod import weapon, attack

@weapon(1901, base=1002, name='W', skills={0: {'skill': 9050, 'trigger': 'TRIGGER_SINGLE'}})
class W(object):
    pass

@attack(9050, base=9404, name='A')
class A(object):
    m_BulletUse = 3
    class Node2:
        @classmethod
        def Hit(cls, skill):
            return 'boot-hit-2'
'''


def test_declaration_order_and_boot_report(game, finder_mod, tmp_path):
    mods = add_mods(tmp_path, finder_mod, [('alpha', {'guns.py': MOD_SRC})])
    st = game.gfmod._boot(session(mods))
    assert st['ok'], st['error']
    assert st['weapons'] == [1901] and st['attacks'] == [9050]
    assert 'inspect_error' not in st
    d = st['inspect_attacks']['9050']
    assert d['found'] and d['module'] == 'gfmods_gen.attack.p9050' and d['name'] == 'A'
    assert d['base_class'] == 'gfmods_gen.attack.p9050'
    assert d['nodes']['2']['overridden'] is True and d['nodes']['1']['overridden'] is False
    assert d['nodes']['2']['class'] == 'CCartoon2'
    assert st['inspect']['1901']['att_perform'] == {'0': 9050, '1': 9002}
    assert game.cl_perform.g_PerformModule[9050].CCartoon2.Hit(None) == 'boot-hit-2'
    st = game.gfmod._boot(session(mods))      # 再次 boot 也成功
    assert st['ok'], st['error']
