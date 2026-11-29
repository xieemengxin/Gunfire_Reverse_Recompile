import pytest

from test_boot import add_mods, session
from test_registry import declare_weapon


def patch(game, sid=1002, mod='alpha', attrs=None, **meta):
    body = {'__module__': 'gfmods.%s.x' % mod}
    body.update(attrs or {})
    cls = type('Patch%d' % sid, (object,), body)
    return game.gfmod.patch_weapon(sid, **meta)(cls)


def rifle(game):
    return game.cl_item.GetItemCls(1002)


def apply(game):
    return game.gfmod._registry.apply()


def test_patch_in_place(game):
    orig = rifle(game)
    patch(game, attrs={'m_Type': 7, 'm_ComponentAttr': {'Bullet': {'Speed': 99}}}, name='New')
    apply(game)
    cls = rifle(game)
    assert cls is orig
    assert cls.m_Type == 7 and cls.m_Name == 'New' and cls.m_SID == 1002
    assert cls.m_ComponentAttr['Bullet'] == {'BulletType': 4502, 'Speed': 99, 'Damage': {'Base': 5, 'Crit': 1}}
    assert cls.m_ComponentAttr['Fire'] == {'Rate': 3}
    assert game.gfmod._registry.declarations('weapon') == []


def test_apply_twice_same(game):
    patch(game, attrs={'m_ClassifyTag': [10, 12], 'm_ComponentAttr': {'Bullet': {'Speed': 99}}})
    apply(game)
    apply(game)
    cls = rifle(game)
    assert cls.m_ClassifyTag == [10, 12]
    assert cls.m_ComponentAttr['Bullet']['Speed'] == 99 and cls.m_ComponentAttr['Bullet']['Damage'] == {'Base': 5, 'Crit': 1}


def test_two_mods_stack_in_order(game):
    patch(game, mod='alpha', attrs={'m_Type': 5, 'm_ComponentAttr': {'Bullet': {'Speed': 20}}})
    patch(game, mod='beta', attrs={'m_Type': 6, 'm_Shape': (2, 2), 'm_ComponentAttr': {'Fire': {'Rate': 9}}})
    patch(game, mod='beta', attrs={'m_ComponentAttr': {'Bullet': {'Speed': 30}}})
    apply(game)
    cls = rifle(game)
    assert cls.m_Type == 6 and cls.m_Shape == (2, 2)
    assert cls.m_ComponentAttr['Bullet']['Speed'] == 30 and cls.m_ComponentAttr['Fire'] == {'Rate': 9}


def test_swapped_order_changes_result(game):
    patch(game, mod='beta', attrs={'m_Type': 6})
    patch(game, mod='alpha', attrs={'m_Type': 5})
    apply(game)
    assert rifle(game).m_Type == 5


def test_game_reset_recovers(game):
    patch(game, attrs={'m_Type': 7, 'm_ComponentAttr': {'Fire': {'Rate': 8}}})
    apply(game)
    cls = rifle(game)
    cls.m_Type = 1
    cls.m_ComponentAttr = {'Bullet': {'BulletType': 4502, 'Speed': 10, 'Damage': {'Base': 5, 'Crit': 1}},
                           'Fire': {'Rate': 3},
                           'Perform': {'AttPerform': {0: (9002, 3, 200, 0), 1: (9002, 3, 125, 0)}}}
    apply(game)
    assert cls.m_Type == 7 and cls.m_ComponentAttr['Fire'] == {'Rate': 8}
    assert cls.m_ComponentAttr['Bullet']['Speed'] == 10


def test_remove_patch_restores(game):
    r = game.gfmod._registry
    patch(game, mod='alpha', attrs={'m_Type': 5, 'm_Rarity': 3})
    patch(game, mod='beta', attrs={'m_Shape': (3, 3), 'm_ComponentAttr': {'Fire': {'Rate': 8}}})
    apply(game)
    cls = rifle(game)
    assert cls.m_Rarity == 3 and 'm_Rarity' in cls.__dict__
    r.clear()
    patch(game, mod='beta', attrs={'m_Shape': (3, 3), 'm_ComponentAttr': {'Fire': {'Rate': 8}}})
    apply(game)
    assert cls.m_Type == 1 and cls.m_Rarity == 1 and 'm_Rarity' not in cls.__dict__
    assert cls.m_Shape == (3, 3) and cls.m_ComponentAttr['Fire'] == {'Rate': 8}
    r.clear()
    apply(game)
    assert cls.m_Shape == (1, 1) and 'm_Shape' not in cls.__dict__
    assert cls.m_ComponentAttr['Fire'] == {'Rate': 3}


def test_skills(game):
    patch(game, skills={1: {'skill': 9404}})
    apply(game)
    att = rifle(game).m_ComponentAttr['Perform']['AttPerform']
    assert att[1] == (9404, 3, 125, 0) and att[0] == (9002, 3, 200, 0)
    # 再次应用：槽位不累积
    apply(game)
    assert rifle(game).m_ComponentAttr['Perform']['AttPerform'][1] == (9404, 3, 125, 0)


def test_skills_errors(game):
    patch(game, skills={7: {'skill': 9404}})
    with pytest.raises(ValueError):
        apply(game)
    game.gfmod._registry.clear()
    patch(game, skills={1: {'skill': 12345}})
    with pytest.raises(ValueError):
        apply(game)
    assert rifle(game).m_ComponentAttr['Perform']['AttPerform'][1] == (9002, 3, 125, 0)


def test_shared_dict_untouched(game):
    other = game.cl_item.GetItemCls(1003)
    assert other.m_ComponentAttr is rifle(game).m_ComponentAttr
    patch(game, skills={0: {'skill': 9404}}, attrs={'m_ComponentAttr': {'Fire': {'Rate': 8}}})
    apply(game)
    assert other.m_ComponentAttr['Perform']['AttPerform'][0] == (9002, 3, 200, 0)
    assert other.m_ComponentAttr['Fire'] == {'Rate': 3}
    assert rifle(game).m_ComponentAttr['Perform']['AttPerform'][0][0] == 9404


def test_target_missing(game):
    patch(game, sid=1777, attrs={'m_Type': 2})
    with pytest.raises(ValueError, match='1777'):
        apply(game)


def test_target_is_mod_weapon(game):
    declare_weapon(game, 1901)
    patch(game, sid=1901, attrs={'m_Type': 2})
    with pytest.raises(ValueError, match='1901'):
        apply(game)


def test_bad_bullet_restores(game):
    patch(game, mod='alpha', attrs={'m_Type': 5})
    patch(game, mod='beta', attrs={'m_ComponentAttr': {'Bullet': {'BulletType': 1}}})
    with pytest.raises(ValueError, match='BulletType'):
        apply(game)
    cls = rifle(game)
    assert cls.m_Type == 1 and cls.m_ComponentAttr['Bullet']['BulletType'] == 4502


@pytest.mark.parametrize('patch_first', [True, False])
def test_new_weapon_follows_patched_template(game, patch_first):
    # template 武器建类时复制模板的手持组件：模板被 @patch_weapon 改了，新武器跟着变
    hold = {'m_ComponentAttr': {'Hold': {'WarriorAttr': {'MoveSpeed': (0, 900)}}}}
    if patch_first:
        patch(game, attrs=hold)
        declare_weapon(game, 1901)
    else:
        declare_weapon(game, 1901)
        patch(game, attrs=hold)
    apply(game)
    assert game.cl_item.GetItemCls(1901).m_ComponentAttr['Hold']['WarriorAttr'] == {'MoveSpeed': (0, 900)}
    # 补丁变化后再次 apply，新武器跟着变（缓存不能陈旧）
    r = game.gfmod._registry
    for d in r.declarations('patch_weapon'):
        r.g_Decls.remove(d)
    apply(game)
    assert game.cl_item.GetItemCls(1901).m_ComponentAttr['Hold']['WarriorAttr'] == {'MoveSpeed': (0, 0)}


MOD = '''
from gfmod import patch_weapon

@patch_weapon(1002, name='Boot', desc='d', effects=1003)
class P(object):
    m_Type = 4

@patch_weapon(1002)
class Q(object):
    m_Shape = (2, 1)
'''


def test_boot_report(game, finder_mod, tmp_path):
    mods = add_mods(tmp_path, finder_mod, [('alpha', {'p.py': MOD})])
    st = game.gfmod._boot(session(mods))
    assert st['ok'], st['error']
    assert st['patches'] == [1002] and st['weapons'] == []
    info = st['inspect_patches']['1002']
    assert info['found'] and info['name'] == 'Boot'
    assert info['patched_attrs'] == ['m_Name', 'm_Shape', 'm_Type']
    assert info['att_perform'] == {'0': 9002, '1': 9002}
    st = game.gfmod._boot(session(mods))
    assert st['ok'] and rifle(game).m_Type == 4


def test_mod_sid_filter_unaffected(game):
    from gfmod import _savefilter
    patch(game, attrs={'m_Type': 4})
    declare_weapon(game, 1901, fundamental=True)          # 模板 1002 被改成了基础武器类型
    apply(game)
    assert _savefilter.is_mod_sid(1002) is False
    assert _savefilter.is_mod_sid(1901) is True


def test_boot_failure_restores_patched_weapons(game, finder_mod, tmp_path):
    # 任何 mod 出错时整套不启用：之前改过的原版武器也要回到原样
    orig = rifle(game).m_Type
    good = add_mods(tmp_path, finder_mod, [('alpha', {'p.py': MOD})])
    assert game.gfmod._boot(session(good))['ok'] and rifle(game).m_Type == 4
    # 导入阶段失败
    bad = add_mods(tmp_path, finder_mod, [('alpha', {'p.py': MOD}),
                                          ('beta', {'bad.py': 'raise RuntimeError("boom")\n'})])
    st = game.gfmod._boot(session(bad))
    assert not st['ok'] and rifle(game).m_Type == orig
    # 应用阶段失败（补丁先于武器应用，武器的 sid 越界）
    assert game.gfmod._boot(session(good))['ok'] and rifle(game).m_Type == 4
    bad = add_mods(tmp_path, finder_mod, [('alpha', {'p.py': MOD}),
                                          ('gamma', {'g.py': 'from gfmod import weapon\n@weapon(sid=5, template=1002, name="x", fire={0: {"skill": 9002, "trigger": "TRIGGER_AUTO"}}, '
                                                                 'stats={"Att": 1, "AttSpeed": 1})\nclass G: pass\n'})])
    st = game.gfmod._boot(session(bad))
    assert not st['ok'] and rifle(game).m_Type == orig
