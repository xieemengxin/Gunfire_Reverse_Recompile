import importlib.util
import os
import py_compile
import sys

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
