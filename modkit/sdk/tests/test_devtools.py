import os

import pytest

from gfmod_sdk import cli, devtools
from gfmod_sdk.errors import BuildError


def fake_tree(tmp_path):
    win = tmp_path / "win"
    win.mkdir()
    for n in devtools.WIN_FILES:
        (win / n).write_bytes(b"x")
    home = tmp_path / "home"
    for rel in devtools.PYLIB_FILES:
        p = home / "Lib" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("# " + rel)
    (home / "Lib" / "os.py").write_text("")          # 不在清单里的不应被复制
    game = tmp_path / "game"
    (game / "BepInEx").mkdir(parents=True)
    return win, home, game


def fake_plugin(tmp_path):
    pd = tmp_path / "plugin"
    pd.mkdir()
    (pd / devtools.PLUGIN_DLL).write_bytes(b"dll")
    return pd


def test_stage_copies_dlls_and_minimal_lib_only(tmp_path):
    win, home, _ = fake_tree(tmp_path)
    dest = tmp_path / "stage"
    devtools.stage(str(dest), win, home)
    assert sorted(os.listdir(dest)) == sorted(list(devtools.WIN_FILES) + ["pylib"])
    got = sorted(os.path.relpath(os.path.join(r, f), dest / "pylib").replace(os.sep, "/") for r, _, fs in os.walk(dest / "pylib") for f in fs)
    assert got == sorted(devtools.PYLIB_FILES)
    devtools.stage(str(dest), win, home)             # 重复不报错


def test_stage_errors(tmp_path):
    win, home, _ = fake_tree(tmp_path)
    (win / "python36.dll").unlink()
    with pytest.raises(BuildError, match="python36.dll"):
        devtools.stage(str(tmp_path / "s"), win, home)


def test_install_copies_plugin_dir(tmp_path):
    win, home, game = fake_tree(tmp_path)
    pd = fake_plugin(tmp_path)
    devtools.stage(str(pd), win, home)
    dest = devtools.install_devtools(str(game), pd)
    assert dest == str(game / "BepInEx" / "plugins" / "GFMod.DevConsole")
    assert os.path.isfile(os.path.join(dest, devtools.PLUGIN_DLL)) and os.path.isfile(os.path.join(dest, "pylib", "encodings", "utf_8.py"))
    devtools.install_devtools(str(game), pd)         # 重装不报错


def test_install_errors(tmp_path):
    win, home, game = fake_tree(tmp_path)
    pd = fake_plugin(tmp_path)
    with pytest.raises(BuildError, match="不完整"):
        devtools.install_devtools(str(game), pd)
    with pytest.raises(BuildError, match="BepInEx"):
        devtools.install_devtools(str(tmp_path), pd)
    with pytest.raises(BuildError, match="build.sh"):
        devtools.install_devtools(str(game), tmp_path / "nope")


def test_cli_install_devtools(tmp_path, capsys):
    win, home, game = fake_tree(tmp_path)
    pd = fake_plugin(tmp_path)
    devtools.stage(str(pd), win, home)
    assert cli.main(["install-devtools", str(game), "--plugin-dir", str(pd)]) == 0
    assert "已安装开发控制台插件" in capsys.readouterr().out
    assert cli.main(["install-devtools", str(tmp_path / "nope"), "--plugin-dir", str(pd)]) == 1


def test_pylib_list_matches_real_recompiler_lib():
    # 清单里的文件在仓库的标准库里都存在（hosttest 实测得出的最小集）
    for rel in devtools.PYLIB_FILES:
        assert os.path.isfile(os.path.join(devtools.PYTHON_HOME, "Lib", rel)), rel
