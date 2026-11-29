import os
import subprocess
import sys

import pytest

from gfmod_sdk import cli, devtools
from gfmod_sdk.errors import BuildError


def fake_tree(tmp_path):
    win = tmp_path / "win"
    win.mkdir()
    for n in devtools.WIN_FILES:
        (win / n).write_bytes(b"x")
    home = tmp_path / "home"
    (home / "Lib" / "json").mkdir(parents=True)
    (home / "Lib" / "os.py").write_text("")
    (home / "Lib" / "test").mkdir()
    (home / "Lib" / "test" / "big.py").write_text("")
    (home / "Lib" / "json" / "__pycache__").mkdir()
    game = tmp_path / "game"
    (game / "BepInEx").mkdir(parents=True)
    return win, home, game


def test_install_copies_and_skips(tmp_path):
    win, home, game = fake_tree(tmp_path)
    dest = devtools.install_devtools(str(game), win, home)
    assert dest == str(game / "BepInEx" / "gfmod" / "tools")
    assert sorted(os.listdir(dest)) == sorted(list(devtools.WIN_FILES) + ["compile_one.py", "home"])
    assert os.path.isfile(os.path.join(dest, "home", "Lib", "os.py"))
    assert not os.path.exists(os.path.join(dest, "home", "Lib", "test"))
    assert not os.path.exists(os.path.join(dest, "home", "Lib", "json", "__pycache__"))
    devtools.install_devtools(str(game), win, home)           # 重装不报错


def test_install_errors(tmp_path):
    win, home, game = fake_tree(tmp_path)
    (win / "python.exe").unlink()
    with pytest.raises(BuildError, match="python.exe"):
        devtools.install_devtools(str(game), win, home)
    with pytest.raises(BuildError, match="BepInEx"):
        devtools.install_devtools(str(tmp_path), win, home)


def test_cli_install_devtools(tmp_path, monkeypatch, capsys):
    win, home, game = fake_tree(tmp_path)
    monkeypatch.setattr(devtools, "TOOLS_DIR", tmp_path)
    monkeypatch.setattr(devtools, "PYTHON_HOME", home)
    (tmp_path / "m1logic_python3.6_win64").symlink_to(win)
    assert cli.main(["install-devtools", str(game)]) == 0
    assert "已安装开发工具" in capsys.readouterr().out
    assert cli.main(["install-devtools", str(tmp_path / "nope")]) == 1


def run_one(tmp_path, text):
    # 用宿主 Python 跑 compile_one.py（逻辑相同，只是编译器不同）
    (tmp_path / "compile_one.py").write_text(devtools.COMPILE_ONE)
    (tmp_path / "s.py").write_text(text, encoding="utf-8")
    return subprocess.run([sys.executable, str(tmp_path / "compile_one.py"), str(tmp_path / "s.py"), str(tmp_path / "s.pyc"), "my.py"],
                          capture_output=True, text=True)


def run_pyc(tmp_path):
    code = "import marshal,sys;exec(marshal.loads(open(sys.argv[1],'rb').read()[16:]))"
    return subprocess.run([sys.executable, "-c", code, str(tmp_path / "s.pyc")], capture_output=True, text=True).stdout


def test_compile_one_statements_expr_and_errors(tmp_path):
    assert run_one(tmp_path, "print(1)\n").returncode == 0
    assert run_pyc(tmp_path) == "1\n"
    r = run_one(tmp_path, "#gfmod:expr\n1 + 2")
    assert r.returncode == 0 and run_pyc(tmp_path) == "3\n"
    r = run_one(tmp_path, "#gfmod:expr\nx = 5; print(x)")
    assert r.returncode == 0 and run_pyc(tmp_path) == "5\n"
    r = run_one(tmp_path, "def f(:\n")
    assert r.returncode == 2 and "SyntaxError" in r.stdout and "line 1" in r.stdout
    assert not (tmp_path / "s.pyc.src.py").exists()
