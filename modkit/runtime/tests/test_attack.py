"""@attack（以原版技能为底、换号克隆出派生技能）已删除：装饰器报错指向 @skill，整套 mod 不启用；平台里不再有它的登记、node(cls, 号) 与启动回报项。
另有 base 武器的开火槽（skills=）放原版技能的几条。"""
import pytest

from test_boot import add_mods, session
from test_registry import declare_weapon


def test_attack_decorator_is_removed(game):
    with pytest.raises(ValueError) as e:
        game.gfmod.attack(9050, base=9404, name='A')
    msg = str(e.value)
    assert '@attack' in msg and '@skill' in msg and 'skill_from_scratch.md' in msg
    assert game.gfmod._registry.declarations('attack') == []


def test_attack_kind_and_helpers_are_gone(game):
    A = game.gfmod._apply
    assert 'attack' not in A.KIND_ORDER and 'attack' not in A.HANDLERS
    for name in ('_build_attack', '_clone_module', 'apply_attack', 'inspect_attack', 'find_node', 'ATTACK_PKG', 'g_AttackKind'):
        assert not hasattr(A, name), name
    assert 'attacks' not in game.gfmod._registry.state()
    assert not callable(game.gfmod.node)                  # node(cls, 节点号) 只给 @attack 用，node.WinkPos 等原语照旧
    assert game.gfmod.node.WinkPos is not None


MOD_SRC = '''
from gfmod import attack

@attack(9050, base=9404, name='A')
class A(object):
    pass
'''


def test_mod_using_attack_fails_to_boot(game, finder_mod, tmp_path):
    mods = add_mods(tmp_path, finder_mod, [('alpha', {'guns.py': MOD_SRC})])
    st = game.gfmod._boot(session(mods))
    assert not st['ok'] and '@skill' in st['error'] and 'attacks' not in st and 'inspect_attacks' not in st
    assert 9050 not in game.cl_perform.g_PerformModule


def att(game, sid):
    return game.cl_item.GetItemCls(sid).m_ComponentAttr['Perform']['AttPerform']


@pytest.mark.parametrize('attrs', [None, {'m_ComponentAttr': {'Extra': {'X': 1}}}])
def test_weapon_skills(game, attrs):
    declare_weapon(game, attrs=attrs)
    game.gfmod._registry.g_Decls[-1]['meta']['skills'] = {0: {'skill': 9404, 'trigger': 'TRIGGER_SINGLE'}}
    game.gfmod._registry.apply()
    assert att(game, 1901) == {0: (9404, 3, 200, 0), 1: (9002, 3, 125, 0)}
    assert att(game, 1002) == {0: (9002, 3, 200, 0), 1: (9002, 3, 125, 0)}
    assert game.gfmod._apply.inspect_weapon(1901)['att_perform'] == {'0': 9404, '1': 9002}


def test_weapon_skill_slot_missing(game):
    declare_weapon(game)
    game.gfmod._registry.g_Decls[-1]['meta']['skills'] = {5: {'skill': 9404}}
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
