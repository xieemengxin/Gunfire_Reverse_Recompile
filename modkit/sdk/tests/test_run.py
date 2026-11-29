# gfmod run：编译 + 投递 + 读结果（用临时目录模拟游戏目录，一个线程扮演游戏侧的运行时）。
import os
import threading
import time

import pytest

from gfmod_sdk import cli, devrun
from helpers import fake_compile


@pytest.fixture(autouse=True)
def fake(monkeypatch):
    monkeypatch.setattr(devrun, "compile_file", fake_compile)


@pytest.fixture
def game_dir(tmp_path):
    d = tmp_path / "game"
    (d / "BepInEx" / "gfmod").mkdir(parents=True)
    return d


class FakeRuntime(object):
    """游戏侧：看到 exec/*.pyc 就写 out/<名字>.txt 并把文件移到 done/。"""

    def __init__(self, game_dir, reply="hi\n=== gfmod exec done: ok ===\n"):
        self.dir = game_dir / "BepInEx" / "gfmod" / "exec"
        self.reply = reply
        self.seen = []
        self.stop = False
        self.t = threading.Thread(target=self.loop, daemon=True)

    def loop(self):
        while not self.stop:
            if self.dir.is_dir():
                for p in sorted(self.dir.glob("*.pyc")):
                    self.seen.append((p.name, p.read_text()))
                    (self.dir / "out").mkdir(exist_ok=True)
                    (self.dir / "out" / (p.stem + ".txt")).write_text(self.reply)
                    (self.dir / "done").mkdir(exist_ok=True)
                    p.replace(self.dir / "done" / p.name)
            time.sleep(0.02)

    def __enter__(self):
        self.t.start()
        return self

    def __exit__(self, *a):
        self.stop = True
        self.t.join()


def test_deliver_names_are_unique_and_atomic(game_dir):
    a = devrun.deliver(str(game_dir), "print(1)\n", "a.py", name="n1")
    b = devrun.deliver(str(game_dir), "print(2)\n", "b.py")
    d = game_dir / "BepInEx" / "gfmod" / "exec"
    assert a == "n1" and b != a
    assert sorted(p.name for p in d.iterdir()) == sorted(["n1.pyc", b + ".pyc"])     # 没有残留 .tmp
    assert (d / "n1.pyc").read_text() == "a.py"                                      # fake_compile 把 dfile 写进去


def test_source_for_code():
    assert devrun.source_for_code("dev.hero()") == "_ = (dev.hero()\n)\nif _ is not None:\n    print(repr(_))\n"
    assert devrun.source_for_code("x = 1") == "x = 1\n"
    assert devrun.source_for_code("a = 1; print(a)") == "a = 1; print(a)\n"
    compile(devrun.source_for_code("1 + 1"), "x", "exec")


def test_split_result():
    assert devrun.split_result("a\nb\n=== gfmod exec done: ok ===\n") == ("a\nb", True)
    assert devrun.split_result("Traceback\n=== gfmod exec done: error ===\n") == ("Traceback", False)
    assert devrun.split_result("cut off") == ("cut off", False)


def test_run_prints_output(game_dir, capsys):
    with FakeRuntime(game_dir) as rt:
        assert cli.main(["run", "-c", "print('hi')", "--game", str(game_dir), "--timeout", "5"]) == 0
    assert capsys.readouterr().out == "hi\n"
    assert rt.seen and rt.seen[0][1] == "cmdline.py"


def test_run_script_file_and_exit_code_on_error(game_dir, tmp_path, capsys):
    script = tmp_path / "t.py"
    script.write_text("raise SystemExit\n")
    with FakeRuntime(game_dir, "Traceback...\nValueError: x\n=== gfmod exec done: error ===\n") as rt:
        assert cli.main(["run", str(script), "--game", str(game_dir), "--timeout", "5"]) == 1
    out = capsys.readouterr().out
    assert "ValueError: x" in out and "done:" not in out
    assert rt.seen[0][1] == "t.py"


def test_run_timeout_withdraws_and_explains(game_dir, capsys):
    assert cli.main(["run", "-c", "1", "--game", str(game_dir), "--timeout", "0.5"]) == 2
    err = capsys.readouterr().err
    assert "超时" in err and "Dev.Console" in err and "游戏没有运行" in err and "已撤回" in err
    assert not list((game_dir / "BepInEx" / "gfmod" / "exec").glob("*.pyc"))


def test_run_game_dir_from_env_and_errors(game_dir, tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("GFMOD_GAME_DIR", raising=False)
    assert cli.main(["run", "-c", "1"]) == 1
    assert "GFMOD_GAME_DIR" in capsys.readouterr().err
    assert cli.main(["run", "-c", "1", "--game", str(tmp_path)]) == 1
    assert "BepInEx" in capsys.readouterr().err
    assert cli.main(["run", "--game", str(game_dir)]) == 1
    assert cli.main(["run", "x.py", "-c", "1", "--game", str(game_dir)]) == 1
    capsys.readouterr()
    monkeypatch.setenv("GFMOD_GAME_DIR", str(game_dir))
    with FakeRuntime(game_dir):
        assert cli.main(["run", "-c", "1", "--timeout", "5"]) == 0


def test_enabled_hint(game_dir, capsys):
    with FakeRuntime(game_dir):
        cli.main(["run", "-c", "1", "--game", str(game_dir), "--timeout", "5"])
    assert "exec/enabled" in capsys.readouterr().err
    (game_dir / "BepInEx" / "gfmod" / "exec" / "enabled").write_text("1")
    with FakeRuntime(game_dir):
        cli.main(["run", "-c", "1", "--game", str(game_dir), "--timeout", "5"])
    assert "exec/enabled" not in capsys.readouterr().err
