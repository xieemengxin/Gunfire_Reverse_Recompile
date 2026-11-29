"""@attack（以原版技能为底、换号克隆出派生技能）已删除：装饰器报错指向 @skill，整套 mod 不启用；平台里不再有它的登记、node(cls, 号) 与启动回报项。"""
import pytest

from test_boot import add_mods, session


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
