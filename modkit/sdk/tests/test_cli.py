import json
import os
import subprocess
import sys

import pytest

from gfmod_sdk import build as build_mod
from gfmod_sdk import cli
from helpers import GUN, fake_compile, make_mod

SDK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(autouse=True)
def fake(monkeypatch):
    monkeypatch.setattr(build_mod, "_default_compile", fake_compile)


def test_new_success_and_buildable(tmp_path, capsys):
    d = tmp_path / "m"
    assert cli.main(["new", "my_mod", "--dir", str(d)]) == 0
    assert json.loads((d / "mod.json").read_text())["id"] == "my_mod"
    assert (d / "logic/guns.py").exists()
    assert cli.main(["build", str(d)]) == 0
    out = capsys.readouterr().out
    assert "1901" in out and str(d / "build" / "my_mod") in out


def test_new_default_dir_and_refusals(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert cli.main(["new", "abc"]) == 0
    assert (tmp_path / "abc/mod.json").exists()
    assert cli.main(["new", "abc"]) == 1
    assert cli.main(["new", "Bad-Id"]) == 1
    assert capsys.readouterr().err


def test_build_default_src_and_out(tmp_path, monkeypatch):
    make_mod(tmp_path / "s")
    monkeypatch.chdir(tmp_path / "s")
    assert cli.main(["build"]) == 0
    assert (tmp_path / "s/build/example_gun/mod.json").exists()


def test_build_failures_stderr_exit1(tmp_path, capsys):
    src = make_mod(tmp_path / "s", files={"logic/a.py": GUN % (5, 1)})
    assert cli.main(["build", str(src), "-o", str(tmp_path / "o")]) == 1
    cap = capsys.readouterr()
    assert "a.py:3" in cap.err and "Traceback" not in cap.err and cap.out == ""
    src2 = make_mod(tmp_path / "t", files={})
    assert cli.main(["build", str(src2)]) == 1
    assert "Traceback" not in capsys.readouterr().err


def test_install(tmp_path, capsys):
    src = make_mod(tmp_path / "s")
    assert cli.main(["build", str(src), "-o", str(tmp_path / "o")]) == 0
    game = tmp_path / "game"
    (game / "BepInEx/mods/example_gun").mkdir(parents=True)
    (game / "BepInEx/mods/example_gun/old").write_text("x")
    built = tmp_path / "o/example_gun"
    assert cli.main(["install", str(built), str(game)]) == 0
    dest = game / "BepInEx/mods/example_gun"
    assert (dest / "mod.json").exists() and (dest / "logic/guns.pyc").exists()
    assert not (dest / "old").exists()


def test_install_failures(tmp_path, capsys):
    src = make_mod(tmp_path / "s")
    cli.main(["build", str(src), "-o", str(tmp_path / "o")])
    game = tmp_path / "game"
    game.mkdir()
    capsys.readouterr()
    assert cli.main(["install", str(tmp_path / "o/example_gun"), str(game)]) == 1
    assert "BepInEx" in capsys.readouterr().err
    (game / "BepInEx").mkdir()
    assert cli.main(["install", str(tmp_path / "nope"), str(game)]) == 1


def test_executable_entry(tmp_path):
    r = subprocess.run([sys.executable, os.path.join(SDK, "gfmod"), "new", "zz", "--dir", str(tmp_path / "zz")],
                       capture_output=True, text=True)
    assert r.returncode == 0 and (tmp_path / "zz/mod.json").exists()


def test_preview_materials(tmp_path):
    """gfmod build --preview-materials：英雄资源包的预制体按游戏角色 shader 的公式离线出图（不画原版对照，不需要游戏资源索引）。"""
    pytest.importorskip("numpy")
    pytest.importorskip("UnityPy")
    pytest.importorskip("PIL")
    here = os.path.dirname(os.path.abspath(__file__))
    model = os.path.normpath(os.path.join(here, "..", "..", "examples", "example_brawler", "assets", "pugilist"))
    if not os.path.exists(os.path.join(model, "pugilist_body_basic.bundle")):
        pytest.skip("示例身体包不在")
    mod_out = tmp_path / "mod"
    (mod_out / "assets").mkdir(parents=True)
    os.symlink(model, str(mod_out / "assets" / "pugilist"))
    client = {"heroes": [{"sid": 540, "model": {"bundles": [
        {"file": "assets/pugilist/pugilist_body_basic.bundle", "prefabs": {"body": "pugilist_body", "show_home": "pugilist_show_home"}},
        {"file": "assets/pugilist/missing_optional.bundle", "prefabs": {"show_home": "x"}}]}}]}
    out = cli.preview_materials(str(mod_out), client, str(tmp_path / "preview"), vanilla=None)
    assert [os.path.basename(f) for f in out] == ["hero_540_show_home.png"] and os.path.getsize(out[0]) > 1000
