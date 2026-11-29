# 开发控制台（运行时一侧）：remote_exec 的执行 / 输出捕获 / 异常回传 / single 与 eval 回显 / 跨次保留的命名空间 / 开关。
import base64
import importlib
import marshal
import sys

import pytest


@pytest.fixture
def console(game, tmp_path, monkeypatch):
    c = importlib.import_module('gfmod._console')
    d = tmp_path / 'exec'
    d.mkdir()
    monkeypatch.setattr(c, 'g_Dir', str(d))
    c.reset()
    c.dir = d

    def run(src, mode='file', name='t1'):
        # 宿主 Python 的 marshal 代替 recompiler 的产物（remote_exec 对两者一视同仁：只做 marshal.loads + exec）
        code = compile(src, name + '.py', 'exec' if mode == 'file' else mode)
        return c.remote_exec(base64.b64encode(marshal.dumps(code)).decode(), mode, name)
    c.run = run
    yield c
    c.reset()


def enable(c):
    (c.dir / 'enabled').write_text('1')


def result_file(c, name):
    return (c.dir / 'out' / (name + '.txt')).read_text()


def test_runs_captures_and_writes_result_file(console):
    enable(console)
    text = console.run('print("hello")\nx = [i * 2 for i in range(3)]\nprint(x)\nprint("e", file=__import__("sys").stderr)\n')
    assert text == 'hello\n[0, 2, 4]\ne\n=== gfmod exec done: ok ===\n'
    assert result_file(console, 't1') == text
    assert not list((console.dir / 'out').glob('*.tmp'))


def test_exception_traceback(console):
    enable(console)
    text = console.run('print("before")\nraise ValueError("boom")\n')
    assert text.startswith('before\n') and 'Traceback' in text and 'ValueError: boom' in text
    assert text.endswith('=== gfmod exec done: error ===\n')


def test_single_mode_echoes_expression_value(console):
    enable(console)
    assert console.run('1 + 2', 'single', 's1') == '3\n=== gfmod exec done: ok ===\n'
    assert console.run('_ * 2', 'single', 's2') == '6\n=== gfmod exec done: ok ===\n'       # _ 保留上一个值，像交互解释器
    assert console.run('x = 5', 'single', 's3') == '=== gfmod exec done: ok ===\n'         # 语句不回显
    assert console.run('None', 'single', 's4') == '=== gfmod exec done: ok ===\n'


def test_eval_mode_echoes(console):
    enable(console)
    code = compile('[1, 2]', 'e.py', 'eval')
    text = console.remote_exec(base64.b64encode(marshal.dumps(code)).decode(), 'eval', 'e1')
    assert text == '[1, 2]\n=== gfmod exec done: ok ===\n'


def test_namespace_persists_and_reset(console):
    enable(console)
    console.run('x = 41\ndef f():\n    return x + 1\n', name='c1')
    assert '42 gfmod sys' in console.run('print(f(), gfmod.__name__, sys.__name__)\nreset()\n', name='c2')
    assert 'False True' in console.run('print("x" in globals(), "gfmod" in globals())\n', name='c3')


def test_only_generic_names_preset(console):
    ns = console.namespace()
    assert sorted(k for k in ns if not k.startswith('__')) == ['gfmod', 'reset', 'sys']


def test_disabled_does_nothing(console):
    assert console.run('print("should not run")\n') is None
    assert not (console.dir / 'out').exists()


def test_streams_and_hook_restored(console):
    enable(console)
    before = (sys.stdout, sys.stderr, sys.displayhook)
    console.run('raise SystemExit(3)\n', name='i1')
    assert (sys.stdout, sys.stderr, sys.displayhook) == before
    assert result_file(console, 'i1').endswith('error ===\n')


def test_bad_payload_and_bad_name(console):
    enable(console)
    text = console.remote_exec('!!!notbase64', 'file', 'p1')
    assert 'cannot load the payload' in text and text.endswith('error ===\n')
    with pytest.raises(ValueError):
        console.remote_exec('', 'file', '../evil')
    with pytest.raises(ValueError):
        console.remote_exec('', 'exec', 'ok')


def test_output_truncated(console):
    enable(console)
    text = console.run('print("x" * 200000)\n', name='h1')
    assert 'output truncated' in text and len(text) < 70000 and text.endswith('ok ===\n')


def test_no_exec_dir_without_log_path(game, monkeypatch):
    c = importlib.import_module('gfmod._console')
    monkeypatch.setattr(c, 'g_Dir', None)
    monkeypatch.setattr(importlib.import_module('gfmod._log'), 'g_Path', None)
    assert c.remote_exec('', 'file', 'x') is None
