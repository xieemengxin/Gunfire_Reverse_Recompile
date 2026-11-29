# gfmod run：编译 + 投递 + 读结果（用临时目录模拟游戏目录，一个线程扮演游戏侧的运行时）。
import os
import threading
import time

import pytest

from gfmod_sdk import cli, devrun


@pytest.fixture
def game_dir(tmp_path):
    d = tmp_path / "game"
    (d / "BepInEx" / "gfmod").mkdir(parents=True)
    return d


class FakeRuntime(object):
    """游戏侧：看到 exec/*.pyc 就写 out/<名字>.txt 并把文件移到 done/。"""

    def __init__(self, game_dir, reply="hi\n=== gfmod exec done: ok ===\n", encoding="utf-8"):
        self.dir = game_dir / "BepInEx" / "gfmod" / "exec"
        self.reply = reply
        self.encoding = encoding
        self.seen = []
        self.stop = False
        self.t = threading.Thread(target=self.loop, daemon=True)

    def loop(self):
        while not self.stop:
            if self.dir.is_dir():
                for p in sorted(self.dir.glob("*.py")):
                    self.seen.append((p.name, p.read_text()))
                    (self.dir / "out").mkdir(exist_ok=True)
                    (self.dir / "out" / (p.stem + ".txt")).write_bytes(self.reply.encode(self.encoding))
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
    a = devrun.deliver(str(game_dir), "print(1)\n", name="n1")
    b = devrun.deliver(str(game_dir), "print(2)\n")
    d = game_dir / "BepInEx" / "gfmod" / "exec"
    assert a == "n1" and b != a
    assert sorted(p.name for p in d.iterdir()) == sorted(["n1.py", b + ".py"])     # 没有残留 .tmp
    assert (d / "n1.py").read_text() == "print(1)\n"


def test_source_for_code():
    assert devrun.source_for_code("dev.hero()") == "#gfmod:single\ndev.hero()\n"
    assert devrun.source_for_code("a = 1; print(a)\n") == "#gfmod:single\na = 1; print(a)\n"
    assert devrun.source_for_code("x = 1\nprint(x)") == "x = 1\nprint(x)\n"        # 多行：整段脚本


def test_split_result():
    assert devrun.split_result("a\nb\n=== gfmod exec done: ok ===\n") == ("a\nb", True)
    assert devrun.split_result("Traceback\n=== gfmod exec done: error ===\n") == ("Traceback", False)
    assert devrun.split_result("cut off") == ("cut off", False)


def test_run_prints_output(game_dir, capsys):
    with FakeRuntime(game_dir) as rt:
        assert cli.main(["run", "-c", "print(1)", "--game", str(game_dir), "--timeout", "5"]) == 0
    assert capsys.readouterr().out == "hi\n"
    assert rt.seen[0][1] == "#gfmod:single\nprint(1)\n"


def test_run_script_file_and_exit_code_on_error(game_dir, tmp_path, capsys):
    script = tmp_path / "t.py"
    script.write_text("raise SystemExit\n")
    with FakeRuntime(game_dir, "Traceback...\nValueError: x\n=== gfmod exec done: error ===\n") as rt:
        assert cli.main(["run", str(script), "--game", str(game_dir), "--timeout", "5"]) == 1
    out = capsys.readouterr().out
    assert "ValueError: x" in out and "done:" not in out
    assert rt.seen[0][1] == "raise SystemExit\n"


def test_run_timeout_withdraws_and_explains(game_dir, capsys):
    assert cli.main(["run", "-c", "1", "--game", str(game_dir), "--timeout", "0.5"]) == 2
    err = capsys.readouterr().err
    assert "超时" in err and "Dev.Console" in err and "游戏没有运行" in err and "已撤回" in err
    assert not list((game_dir / "BepInEx" / "gfmod" / "exec").glob("*.py"))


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


@pytest.mark.parametrize("encoding", ["utf-8", "gbk"])
def test_run_prints_chinese(game_dir, capsys, encoding):
    # 实机：中文 Windows 上游戏内 Python 缺省按 GBK 写结果文件，Mac 终端回显成乱码。运行时改成 UTF-8 写；SDK 按 UTF-8 读，旧版运行时的 GBK 文件也能认
    with FakeRuntime(game_dir, reply="已在英雄脚下掉落武器 1952\n=== gfmod exec done: ok ===\n", encoding=encoding):
        assert cli.main(["run", "-c", "print(1)", "--game", str(game_dir), "--timeout", "5"]) == 0
    assert capsys.readouterr().out == "已在英雄脚下掉落武器 1952\n"


def test_decode_result():
    assert devrun.decode_result("中文".encode("utf-8")) == "中文"
    assert devrun.decode_result("中文".encode("gbk")) == "中文"
    assert devrun.decode_result(b"\xff\xfe\xfa") == "\ufffd" * 3


def test_run_passes_script_args_before_delivery(game_dir, tmp_path, capsys):
    # gfmod run 脚本.py -- 参数...：参数先写 exec/args/<名字>.json（运行时读它），再投递 .py；名字与 .py 相同
    import json
    script = tmp_path / "s.py"
    script.write_text("print(arg(0, 1))\n")
    seen_args = []

    class ArgsRuntime(FakeRuntime):
        def loop(self):
            while not self.stop:
                for p in sorted(self.dir.glob("*.py")) if self.dir.is_dir() else ():
                    a = self.dir / "args" / (p.stem + ".json")
                    seen_args.append(json.loads(a.read_text(encoding="utf-8")) if a.exists() else None)
                    break
                if seen_args:
                    return super().loop()
                time.sleep(0.02)

    with ArgsRuntime(game_dir):
        assert cli.main(["run", str(script), "--game", str(game_dir), "--timeout", "5", "--", "40101", "count=3", "-1"]) == 0
    assert seen_args == [["40101", "count=3", "-1"]]
    capsys.readouterr()


def test_run_without_args_writes_no_args_file_and_withdraw_removes_it(game_dir):
    d = game_dir / "BepInEx" / "gfmod" / "exec"
    n = devrun.deliver(str(game_dir), "print(1)\n", name="w1")
    assert not (d / "args").exists()
    n2 = devrun.deliver(str(game_dir), "print(1)\n", name="w2", args=["1"])
    assert (d / "args" / (n2 + ".json")).exists()
    assert devrun.withdraw(str(game_dir), n2) and not (d / "args" / (n2 + ".json")).exists()
    assert devrun.withdraw(str(game_dir), n)
