import importlib
import sys

import pytest


def declare_weapon(game, sid=1901, mod='alpha', template=1002, attrs=None, name='Gun', **meta):
    # 从零的 template 武器（开火槽放原版技能 9002，模板只给外形）；meta 里可再给 drop / fundamental 等
    body = {'__module__': 'gfmods.%s.x' % mod}
    body.update(attrs or {})
    cls = type('Gun%d' % sid, (object,), body)
    dMeta = {'name': name, 'template': template, 'fire': {0: {'skill': 9002, 'trigger': 'TRIGGER_AUTO'}},
             'stats': {'Att': 20000, 'AttSpeed': 300}}
    dMeta.update(meta)
    game.gfmod._registry.declare('weapon', mod, sid, None, cls, dMeta)
    return cls


def table_snapshot(pc):
    names = ['g_ItemPath', 'g_WeaponUnlock', 'g_WeaponPut', 'g_WeaponInternalPut',
             'g_WeaponTypeBySID', 'g_WeaponSIDByType', 'g_WeaponClassifyTag']
    return {n: getattr(pc, n) for n in names}


AUTHOR = {
    'm_ClassifyTag': [10, 12],
    'm_ComponentAttr': {'Bullet': {'Damage': {'Base': 9}}, 'Extra': {'X': 1}},
}


def check_applied(game, sid=1901):
    pc, ci = game.pc, game.cl_item
    cls = ci.GetItemCls(sid)
    tpl = ci.GetItemCls(1002)
    assert cls is not tpl and not issubclass(cls, tpl)          # 从零生成，不继承模板的类
    assert cls.m_SID == sid and tpl.m_SID == 1002
    ca = cls.m_ComponentAttr
    assert ca['Bullet']['BulletType'] == 4502                   # 没写 ammo：弹匣取模板的（副本），类体再合并
    assert ca['Bullet']['Damage'] == {'Base': 9, 'Crit': 1}
    assert 'Fire' not in ca and ca['Extra'] == {'X': 1}         # 模板的特殊组件不带过来
    assert tpl.m_ComponentAttr['Bullet']['Damage'] == {'Base': 5, 'Crit': 1}
    assert 'Extra' not in tpl.m_ComponentAttr
    assert cls.m_Name == 'Gun'
    assert sid in game.cl_putdata.GetAllPutWeapon()
    assert sid in pc.GetUnlockWeapon()
    assert sid in pc.GetWeaponPut() and pc.GetWeaponPut()[sid] == 1
    assert sid in pc.GetWeaponInternalPut()
    assert pc.g_ItemPath[sid] == 'weapon'
    assert pc.g_WeaponTypeBySID[sid] == 1
    assert sid in pc.g_WeaponSIDByType[1]
    assert sid in pc.g_WeaponClassifyTag[10] and pc.g_WeaponClassifyTag[12] == [sid]
    assert sid not in pc.g_WeaponClassifyTag[11]
    assert game.cl_putdata.g_PutInfo[2] is pc.g_WeaponPut
    assert game.cl_putdata.g_InterTestInfo[2] is pc.g_WeaponInternalPut
    mod = sys.modules['cl_platformdata.pc.weapon.i%d' % sid]
    assert ci.g_ItemModule[sid] is mod and mod.CItem is cls


def test_apply_weapon(game):
    declare_weapon(game, attrs=AUTHOR, drop=True)
    assert game.gfmod._registry.apply() == [1901]
    check_applied(game)


def test_name_dict_and_str(game):
    declare_weapon(game, 1901, name={'EN': 'e', 'SimpleCN': '枪'})
    declare_weapon(game, 1902, mod='beta', name={'EN': 'only'})
    declare_weapon(game, 1903, mod='gamma', name='plain')
    game.gfmod._registry.apply()
    g = game.cl_item.GetItemCls
    assert (g(1901).m_Name, g(1902).m_Name, g(1903).m_Name) == ('枪', 'only', 'plain')


def test_apply_twice_same(game):
    declare_weapon(game, attrs=AUTHOR, drop=True)
    r = game.gfmod._registry
    r.apply()
    first = table_snapshot(game.pc)
    cls = game.cl_item.GetItemCls(1901)
    r.apply()
    check_applied(game)
    assert game.cl_item.GetItemCls(1901) is cls
    second = table_snapshot(game.pc)
    for n in first:
        assert first[n] is second[n], n
    assert list(game.pc.g_WeaponUnlock).count(1901) == 1
    assert list(game.pc.g_WeaponInternalPut).count(1901) == 1
    assert list(game.cl_putdata.GetAllPutWeapon()).count(1901) == 1


def test_apply_restores_after_table_rebuild(game):
    pc = game.pc
    old = {n: (dict(v) if hasattr(v, 'keys') else v) for n, v in table_snapshot(pc).items()}
    declare_weapon(game, attrs=AUTHOR, drop=True)
    game.gfmod._registry.apply()
    RO = game.cl_only.ReadOnly
    for n, v in old.items():
        setattr(pc, n, RO(v if not hasattr(v, 'keys') else {k: (list(x) if isinstance(x, tuple) else x)
                                                           for k, x in v.items()}))
    game.cl_item.g_ItemModule.pop(1901)
    assert 1901 not in pc.GetUnlockWeapon()
    game.gfmod._registry.apply()
    check_applied(game)


def test_duplicate_sid(game):
    declare_weapon(game, 1901, mod='alpha')
    with pytest.raises(ValueError) as e:
        declare_weapon(game, 1901, mod='beta')
    assert 'alpha' in str(e.value) and 'beta' in str(e.value)


@pytest.mark.parametrize('sid', [19999, 32768, 1002])
def test_sid_out_of_range(game, sid):
    declare_weapon(game, sid)
    with pytest.raises(ValueError):
        game.gfmod._registry.apply()


@pytest.mark.parametrize('bt', [4501, 4505, None])
def test_bad_bullet_type(game, bt):
    declare_weapon(game, attrs={'m_ComponentAttr': {'Bullet': {'BulletType': bt}}})
    with pytest.raises(ValueError):
        game.gfmod._registry.apply()
    assert 1901 not in game.pc.g_ItemPath


def test_good_bullet_override(game):
    declare_weapon(game, attrs={'m_ComponentAttr': {'Bullet': {'BulletType': 4503}}})
    game.gfmod._registry.apply()
    assert game.cl_item.GetItemCls(1901).GetBulletType() == 4503


def test_missing_template(game):
    declare_weapon(game, template=1999)
    with pytest.raises(ValueError, match='not a weapon of the game'):
        game.gfmod._registry.apply()
    game.gfmod._registry.clear()
    declare_weapon(game, 1902, template=None)
    with pytest.raises(ValueError, match='template= is required'):
        game.gfmod._registry.apply()


def test_weapon_base_is_removed(game):
    # @weapon(base=…)（复制一把原版武器换号）已删除：装饰器当场报错，直接登记的 base 声明整轮回滚
    with pytest.raises(ValueError) as e:
        game.gfmod.weapon(1901, base=1002, name='Gun')
    msg = str(e.value)
    assert 'base=' in msg and 'template=' in msg and 'weapon_fire.md' in msg
    with pytest.raises(ValueError):
        game.gfmod.weapon(1901, 1002, 'Gun')                     # 位置参数的 base 也一样
    cls = type('Gun', (object,), {'__module__': 'gfmods.alpha.x'})
    game.gfmod._registry.declare('weapon', 'alpha', 1901, 1002, cls, {'name': 'Gun', 'template': 1002})
    with pytest.raises(ValueError, match='has been removed'):
        game.gfmod._registry.apply()
    assert 1901 not in game.pc.g_ItemPath
    import inspect
    assert 'skills' not in inspect.signature(game.gfmod.weapon).parameters     # 开火槽只有 fire=


def test_state_and_clear(game):
    r = game.gfmod._registry
    declare_weapon(game)
    st = r.state()
    assert st == {'ok': True, 'error': '', 'weapons': [1901], 'skills': [], 'modes': [], 'resources': [], 'heroes': [], 'patches': [], 'monsters': [], 'levels': [], 'acts': [], 'maps': [],
                  'mods': ['alpha']}
    assert len(r.declarations('weapon')) == 1 and r.declarations('other') == []
    r.clear()
    assert r.declarations() == []


def test_sid_already_used_by_game_is_rejected(game):
    declare_weapon(game, 1003)                      # 1003 是游戏自己的武器
    with pytest.raises(ValueError, match='already used by the game'):
        game.gfmod._registry.apply()
    assert game.pc.g_ItemPath[1003] == 'weapon' and 1003 not in game.cl_item.g_ItemModule


@pytest.mark.parametrize('sid', [1000, 2000, 20001])
def test_sid_outside_client_weapon_range_is_rejected(game, sid):
    declare_weapon(game, sid)
    with pytest.raises(ValueError, match='out of range 1001-1999'):
        game.gfmod._registry.apply()


def test_model_gives_weapon_its_own_shape(game):
    declare_weapon(game, 1901, name='a', model='assets/m')
    declare_weapon(game, 1902, name='b', model=None)
    declare_weapon(game, 1903, name='c')
    game.gfmod._registry.apply()
    g = game.cl_item.GetItemCls
    assert g(1901).m_Shape == 1901                       # 自己的外形号（目录里没有被改的贴图也一样）
    assert g(1902).m_Shape == g(1002).m_Shape            # 没声明 model：沿用原外形
    assert g(1903).m_Shape == g(1002).m_Shape


def test_weapon_decorator_records_model_in_meta(game):
    cls = type('D', (), {'__module__': 'gfmods.alpha.x'})
    game.gfmod.weapon(1904, name='d', template=1002, model='assets/m')(cls)
    assert game.gfmod._registry.declarations('weapon')[-1]['meta']['model'] == 'assets/m'
    with pytest.raises(TypeError):
        game.gfmod.weapon(1905, name='e', template=1002, look={})
