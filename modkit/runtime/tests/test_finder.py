import importlib
import os

import pytest

from conftest import compile_tree


def make_mod(tmp_path, mod_id, files):
    src = tmp_path / ('src_' + mod_id)
    for rel, text in files.items():
        p = src / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    out = tmp_path / mod_id
    compile_tree(str(src), str(out / 'logic'))
    return {'id': mod_id, 'version': '1', 'dir': str(out)}


def test_loads_mod_modules_and_packages(finder_mod, tmp_path):
    mod = make_mod(tmp_path, 'alpha', {'guns.py': 'X = 1\n', 'sub/__init__.py': '', 'sub/deep.py': 'Y = 2\n'})
    finder_mod.install(str(tmp_path / 'rt'), [mod])
    assert importlib.import_module('gfmods.alpha.guns').X == 1
    assert importlib.import_module('gfmods.alpha.sub.deep').Y == 2


def test_ignores_other_names(finder_mod, tmp_path):
    f = finder_mod.install(str(tmp_path / 'rt'), [])
    assert f.find_spec('json') is None
    assert f.find_spec('gfmodx') is None
    assert f.find_spec('cl_item') is None


def test_unknown_mod_is_import_error(finder_mod, tmp_path):
    finder_mod.install(str(tmp_path / 'rt'), [])
    with pytest.raises(ImportError):
        importlib.import_module('gfmods.nope')


def test_source_file_is_rejected(finder_mod, tmp_path):
    mod = make_mod(tmp_path, 'beta', {'guns.py': 'X = 1\n'})
    open(os.path.join(mod['dir'], 'logic', 'guns.py'), 'w').write('X = 2\n')
    finder_mod.install(str(tmp_path / 'rt'), [mod])
    with pytest.raises(ImportError, match='source file not allowed'):
        importlib.import_module('gfmods.beta.guns')


def test_bad_magic_is_rejected(finder_mod, tmp_path):
    mod = make_mod(tmp_path, 'gamma', {'guns.py': 'X = 1\n'})
    p = os.path.join(mod['dir'], 'logic', 'guns.pyc')
    data = open(p, 'rb').read()
    open(p, 'wb').write(b'\x00\x00\x00\x00' + data[4:])
    finder_mod.install(str(tmp_path / 'rt'), [mod])
    with pytest.raises(ImportError, match='bad pyc magic'):
        importlib.import_module('gfmods.gamma.guns')


def test_install_twice_keeps_one_finder(finder_mod, tmp_path):
    import sys
    finder_mod.install(str(tmp_path / 'rt'), [])
    finder_mod.install(str(tmp_path / 'rt'), [])
    assert sum(isinstance(x, finder_mod.ModFinder) for x in sys.meta_path) == 1
