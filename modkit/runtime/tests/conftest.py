import importlib
import importlib.util
import os
import py_compile
import sys
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
RUNTIME_SRC = os.path.join(os.path.dirname(HERE), 'gfmod')
sys.path.insert(0, os.path.join(HERE, 'fakegame'))


def compile_tree(src_dir, dst_dir):
    """把 src_dir 下的 .py 用宿主 Python 编成 dst_dir 下的无源码 .pyc。"""
    for root, _, files in os.walk(src_dir):
        for name in files:
            if name.endswith('.py'):
                rel = os.path.relpath(os.path.join(root, name), src_dir)
                out = os.path.join(dst_dir, rel + 'c')
                os.makedirs(os.path.dirname(out), exist_ok=True)
                py_compile.compile(os.path.join(root, name), cfile=out, doraise=True)


@pytest.fixture
def finder_mod(monkeypatch):
    """按宿主 Python 的 pyc 头格式加载 _finder，测试结束后还原导入状态。"""
    spec = importlib.util.spec_from_file_location('gfmod_finder_under_test',
                                                  os.path.join(RUNTIME_SRC, '_finder.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.MAGIC = importlib.util.MAGIC_NUMBER
    mod.HEADER = 16
    saved_meta = list(sys.meta_path)
    saved_mods = set(sys.modules)
    yield mod
    sys.meta_path[:] = saved_meta
    for name in set(sys.modules) - saved_mods:
        del sys.modules[name]


@pytest.fixture
def runtime_dir(tmp_path):
    out = tmp_path / 'runtime'
    compile_tree(RUNTIME_SRC, str(out / 'gfmod'))
    return str(out)


RUNTIME_DIR = os.path.dirname(HERE)
FAKE_ROOTS = ('cl_action', 'cl_evcon', 'cl_hero', 'cl_netattr', 'cl_only', 'cl_commondefines', 'cl_modeldefine', 'cl_platformdata', 'cl_item', 'cl_putdata',
              'cl_interface', 'player', 'notify', 'rpc', 'container', 'cl_perform', 'cl_wardata', 'cl_warmgr', 'cl_resmgr', 'cllib', 'roomsub', 'gfmod', 'gfmods', 'gfmods_gen', 'C_logic', 'C_frscene', 'cl_npc', 'cl_formula', 'cl_snetwar', 'cl_betree', 'cl_warrior', 'cl_forbid', 'cl_msgcenter', 'cl_state', 'cl_pxlayer', 'cl_movectrl', 'cl_war', 'cl_minigame',
              'cl_object', 'cl_evact', 'cl_math', 'cl_betreedata', 'cl_progressunlock', 'cl_cnetwar', 'cl_scene', 'cl_framegame')


def _purge():
    for name in list(sys.modules):
        if name.split('.')[0] in FAKE_ROOTS:
            del sys.modules[name]


@pytest.fixture(params=[True, False], ids=['stable', 'readonly'])
def game(request, monkeypatch):
    """全新的假游戏 + gfmod（从源码导入）；stable 表为普通容器，readonly 表经 ReadOnly 包装。"""
    monkeypatch.syspath_prepend(RUNTIME_DIR)
    saved_meta = list(sys.meta_path)
    _purge()
    cl_only = importlib.import_module('cl_only')
    cl_only.g_IsStableRun = request.param
    ns = types.SimpleNamespace(
        stable=request.param,
        cl_only=cl_only,
        pc=importlib.import_module('cl_platformdata.pc'),
        cl_item=importlib.import_module('cl_item'),
        cl_putdata=importlib.import_module('cl_putdata'),
        cl_interface=importlib.import_module('cl_interface'),
        cl_perform=importlib.import_module('cl_perform'),
        cl_wardata=importlib.import_module('cl_wardata.w3001'),
        cl_modeldefine=importlib.import_module('cl_modeldefine'),
        cl_hero=importlib.import_module('cl_hero'),
        hero_pc=importlib.import_module('cl_hero.pc'),
        load=importlib.import_module('cl_wardata.levelconf.load'),
        wm=importlib.import_module('cl_wardata.wm3001'),
        lib_load=importlib.import_module('cllib.lib_load'),
        gfmod=importlib.import_module('gfmod'),
    )
    ns.load.Init()            # 真游戏里 SetResourcePath 时已经建好关卡表
    yield ns
    sys.meta_path[:] = saved_meta
    _purge()
