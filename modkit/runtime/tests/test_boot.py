import importlib

from conftest import compile_tree
from test_finder import make_mod

GOOD = '''
from gfmod import weapon

@weapon(%d, template=1002, name='Good', fire={0: {'skill': 9002, 'trigger': 'TRIGGER_AUTO'}}, stats={'Att': 20000, 'AttSpeed': 300},
        drop=True)
class G(object):
    m_ComponentAttr = {'Bullet': {'Damage': {'Base': 7}}}
'''


def session(mods, **extra):
    d = {'runtime_dir': '', 'mods': mods, 'fingerprint': 'fp1', 'report_path': ''}
    d.update(extra)
    return d


def add_mods(tmp_path, finder_mod, specs):
    mods = []
    for mid, files in specs:
        m = make_mod(tmp_path, mid, files)
        m['modules'] = [f[:-3] for f in files]
        mods.append(m)
    finder_mod.install(str(tmp_path / 'rt'), mods)
    return mods


def test_boot_ok(game, finder_mod, tmp_path):
    mods = add_mods(tmp_path, finder_mod, [('alpha', {'guns.py': GOOD % 1901}),
                                           ('beta', {'guns.py': GOOD % 1902})])
    st = game.gfmod._boot(session(mods))
    assert st['ok'] and st['error'] == '' and st['fingerprint'] == 'fp1'
    assert st['weapons'] == [1901, 1902] and st['mods'] == ['alpha', 'beta']
    assert game.cl_item.GetItemCls(1901).m_ComponentAttr['Bullet']['Damage'] == {'Base': 7, 'Crit': 1}
    assert 1902 in game.cl_putdata.GetAllPutWeapon()
    # 再次 boot：重新执行 mod 模块，结果一致
    st = game.gfmod._boot(session(mods))
    assert st['ok'] and st['weapons'] == [1901, 1902]


def test_boot_import_failure_touches_nothing(game, finder_mod, tmp_path):
    mods = add_mods(tmp_path, finder_mod, [('alpha', {'guns.py': GOOD % 1901}),
                                           ('beta', {'bad.py': 'raise RuntimeError("boom")\n'})])
    before = (game.pc.g_ItemPath, game.pc.g_WeaponUnlock, game.cl_putdata.GetAllPutWeapon())
    st = game.gfmod._boot(session(mods))
    assert not st['ok'] and 'Traceback' in st['error'] and 'boom' in st['error']
    assert st['weapons'] == []
    assert game.cl_item.GetItemCls(1901) is None
    assert 1901 not in game.pc.g_ItemPath
    assert (game.pc.g_ItemPath, game.pc.g_WeaponUnlock, game.cl_putdata.GetAllPutWeapon()) == before


def test_boot_apply_failure(game, finder_mod, tmp_path):
    mods = add_mods(tmp_path, finder_mod, [('alpha', {'guns.py': GOOD % 5})])
    st = game.gfmod._boot(session(mods))
    assert not st['ok'] and 'out of range' in st['error']
