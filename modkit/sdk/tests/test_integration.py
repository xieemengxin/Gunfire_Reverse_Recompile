import os

import pytest

from gfmod_sdk import compiler
from gfmod_sdk.build import build
from helpers import GUN, make_mod

pytestmark = pytest.mark.skipif(
    not (compiler.TOOLS_DIR / "m1logic_python3.6_macos").exists(), reason="no macOS compiler")


def test_real_compiler(tmp_path, monkeypatch):
    monkeypatch.delenv("GFMOD_COMPILER", raising=False)
    monkeypatch.setattr(compiler.sys, "platform", "darwin")
    src = make_mod(tmp_path / "s", files={"logic/guns.py": GUN % (20001, 1), "logic/sub/x.py": "y = 1\n"})
    build(str(src), str(tmp_path / "o"))
    for rel in ("guns.pyc", "sub/x.pyc"):
        with open(str(tmp_path / "o/example_gun/logic" / rel), "rb") as f:
            assert f.read(4) == bytes([0x33, 0x0d, 0x0d, 0x0a])


def test_compile_error_is_builderror(tmp_path, monkeypatch):
    from gfmod_sdk.errors import BuildError
    bad = tmp_path / "bad.py"
    bad.write_text("def (:\n")
    with pytest.raises(BuildError):
        compiler.compile_file(str(bad), str(tmp_path / "bad.pyc"), "x.py")


def test_missing_compiler(tmp_path, monkeypatch):
    from gfmod_sdk.errors import BuildError
    monkeypatch.setenv("GFMOD_COMPILER", str(tmp_path / "nope"))
    with pytest.raises(BuildError) as e:
        compiler.compile_file("a.py", "a.pyc", "a.py")
    assert "nope" in str(e.value)


def test_windows_compiler_path(monkeypatch):
    monkeypatch.delenv("GFMOD_COMPILER", raising=False)
    monkeypatch.setattr(compiler.sys, "platform", "win32")
    monkeypatch.setattr(compiler.Path, "is_file", lambda self: True)
    assert compiler.find_compiler() == compiler.TOOLS_DIR / "m1logic_python3.6_win64" / "python.exe"
