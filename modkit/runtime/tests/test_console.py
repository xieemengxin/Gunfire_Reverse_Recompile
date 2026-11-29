# 开发用脚本执行口（运行时一侧）：执行 / 输出捕获 / 异常回传 / 跨次保留的命名空间 / 开关。
import importlib
import importlib.util
import py_compile
import sys

import pytest


@pytest.fixture
def console(game, tmp_path, monkeypatch):
    c = importlib.import_module('gfmod._console')
    fin = importlib.import_module('gfmod._finder')
    monkeypatch.setattr(fin, 'MAGIC', importlib.util.MAGIC_NUMBER)       # 用宿主 Python 编的 pyc
    monkeypatch.setattr(fin, 'HEADER', 16)
    d = tmp_path / 'exec'
    d.mkdir()
    monkeypatch.setattr(c, 'g_Dir', str(d))
    c.reset()
    c.dir = d

    def deliver(name, src):
        py = tmp_path / ('%s.py' % name)
        py.write_text(src)
        py_compile.compile(str(py), cfile=str(d / (name + '.pyc')), doraise=True)
    c.deliver = deliver
    yield c
    c.reset()


def enable(c):
    (c.dir / 'enabled').write_text('1')


def out_of(c, name):
    return (c.dir / 'out' / (name + '.txt')).read_text()


def test_script_runs_and_captures(console):
    enable(console)
    console.deliver('a1', 'print("hello")\nx = [i * 2 for i in range(3)]\nprint(x)\nprint("e", file=__import__("sys").stderr)\n')
    assert console.poll() == ['a1.pyc']
    assert out_of(console, 'a1') == 'hello\n[0, 2, 4]\ne\n=== gfmod exec done: ok ===\n'
    assert (console.dir / 'done' / 'a1.pyc').exists() and not (console.dir / 'a1.pyc').exists()


def test_script_exception_traceback(console):
    enable(console)
    console.deliver('b1', 'print("before")\nraise ValueError("boom")\n')
    console.poll()
    out = out_of(console, 'b1')
    assert out.startswith('before\n') and 'Traceback' in out and 'ValueError: boom' in out
    assert out.endswith('=== gfmod exec done: error ===\n')
    assert (console.dir / 'done' / 'b1.pyc').exists()


def test_namespace_persists_in_order_and_reset(console):
    enable(console)
    console.deliver('c2', 'print(f(), gfmod.__name__, sys.__name__)\nreset()\n')
    console.deliver('c1', 'x = 41\ndef f():\n    return x + 1\n')
    console.deliver('c3', 'print("x" in globals(), "gfmod" in globals())\n')
    assert console.poll() == ['c1.pyc', 'c2.pyc', 'c3.pyc']
    assert '42 gfmod sys' in out_of(console, 'c2')
    assert 'False True' in out_of(console, 'c3')


def test_only_generic_names_preset(console):
    ns = console.namespace()
    assert sorted(k for k in ns if not k.startswith('__')) == ['gfmod', 'reset', 'sys']


def test_disabled_does_nothing(console):
    console.deliver('f1', 'print("should not run")\n')
    assert console.poll() == []
    assert (console.dir / 'f1.pyc').exists() and not (console.dir / 'out').exists()


def test_stdout_restored_and_bad_file(console):
    enable(console)
    before = (sys.stdout, sys.stderr)
    (console.dir / 'g1.pyc').write_bytes(b'not a pyc')
    console.poll()
    assert (sys.stdout, sys.stderr) == before
    out = out_of(console, 'g1')
    assert 'cannot load g1.pyc' in out and out.endswith('error ===\n')
    assert (console.dir / 'done' / 'g1.pyc').exists()


def test_output_truncated(console):
    enable(console)
    console.deliver('h1', 'print("x" * 200000)\n')
    console.poll()
    out = out_of(console, 'h1')
    assert 'output truncated' in out and len(out) < 70000 and out.endswith('ok ===\n')


def test_systemexit_is_reported_not_raised(console):
    enable(console)
    console.deliver('i1', 'raise SystemExit(3)\n')
    console.poll()
    assert out_of(console, 'i1').endswith('error ===\n')


def test_no_exec_dir_without_log_path(game, monkeypatch):
    c = importlib.import_module('gfmod._console')
    monkeypatch.setattr(c, 'g_Dir', None)
    monkeypatch.setattr(importlib.import_module('gfmod._log'), 'g_Path', None)
    assert c.poll() == []
