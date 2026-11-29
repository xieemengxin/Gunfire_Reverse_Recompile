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
    assert sorted(k for k in ns if not k.startswith('__')) == ['ARGS', 'arg', 'gfmod', 'reset', 'sys']


def put_args(c, name, args):
    import json
    (c.dir / 'args').mkdir(exist_ok=True)
    (c.dir / 'args' / (name + '.json')).write_text(json.dumps(args), encoding='utf-8')


def test_script_args_read_once_and_converted(console):
    # gfmod run <脚本> -- <参数...>：开发机先写 exec/args/<名字>.json；运行时读入、删掉，放进 ARGS / arg()
    enable(console)
    put_args(console, 'a1', ['40101', 'count=3', 'dist=2.5', 'on=false', '中文'])
    src = ('print(ARGS)\n'
           'print(arg(0, 1), arg(1, "x"), arg(2, 7), arg("count", 1), arg("dist", 8.0), arg("on", True), arg("missing", 5))\n')
    text = console.run(src, name='a1')
    assert "['40101', 'count=3', 'dist=2.5', 'on=false', '中文']" in text
    assert '40101 中文 7 3 2.5 False 5' in text
    assert not (console.dir / 'args' / 'a1.json').exists()
    assert '[] 9' in console.run('print(ARGS, arg(0, 9))\n', name='a2')       # 下一次没有参数：空表，不沿用上一次的


def test_script_args_bad_value_is_reported(console):
    enable(console)
    put_args(console, 'b1', ['abc'])
    text = console.run('n = arg(0, 1)\n', name='b1')
    assert 'ValueError' in text and text.endswith('=== gfmod exec done: error ===\n')
    put_args(console, 'b2', {'not': 'a list'})
    assert 'cannot load the payload' in console.run('print(1)\n', name='b2')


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


def test_result_file_is_utf8_whatever_the_locale(console, monkeypatch):
    # 游戏内 Python 的缺省编码是系统区域（中文 Windows = GBK）：结果文件必须显式按 UTF-8 写，SDK 按 UTF-8 读
    import _locale
    monkeypatch.setattr(_locale, 'getpreferredencoding', lambda *a: 'gbk', raising=False)
    import locale
    monkeypatch.setattr(locale, 'getpreferredencoding', lambda *a: 'gbk')
    enable(console)
    text = console.run('print("已在英雄脚下掉落武器 1952")\n')
    assert text == '已在英雄脚下掉落武器 1952\n=== gfmod exec done: ok ===\n'
    assert (console.dir / 'out' / 't1.txt').read_bytes().decode('utf-8') == text


def test_every_text_open_in_runtime_names_utf8():
    # 静态检查：运行时（游戏内 Python）里所有文本方式的 open 都写 encoding（缺省编码随系统区域，中文 Windows 上是 GBK）
    import ast
    import os
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    root = os.path.join(base, 'gfmod')
    files = [os.path.join(root, n) for n in sorted(os.listdir(root)) if n.endswith('.py')] + [os.path.join(base, 'bootstrap.py')]
    bad = []
    for path in files:
        name = os.path.basename(path)
        tree = ast.parse(open(path, encoding='utf-8').read())
        for n in ast.walk(tree):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == 'open':
                mode = n.args[1].value if len(n.args) > 1 and isinstance(n.args[1], ast.Constant) else next(
                    (k.value.value for k in n.keywords if k.arg == 'mode' and isinstance(k.value, ast.Constant)), 'r')
                if 'b' not in mode and not any(k.arg == 'encoding' for k in n.keywords):
                    bad.append('%s:%d' % (name, n.lineno))
    assert bad == []
