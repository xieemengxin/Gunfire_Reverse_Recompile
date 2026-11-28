import json
import os

import pytest

from gfmod_sdk.build import BuildError, build
from gfmod_sdk.extract import DeclarationError
from helpers import GUN, fake_compile, make_mod


def test_output_structure(tmp_path):
    src = make_mod(tmp_path / "src", files={
        "logic/guns.py": GUN % (20002, 2) + "\n" + (GUN % (20001, 1)).split("\n", 1)[1],
        "logic/sub/__init__.py": "",
        "logic/sub/deep.py": "x = 1\n",
    })
    out = tmp_path / "out"
    meta = build(str(src), str(out), fake_compile)
    root = out / "example_gun"
    assert sorted(os.listdir(str(root))) == ["client.json", "logic", "mod.json"]
    allfiles = [f for _, _, fs in os.walk(str(root)) for f in fs]
    assert not [f for f in allfiles if f.endswith(".py")]
    assert (root / "logic/sub/deep.pyc").read_text() == "gfmods/example_gun/sub/deep.py"
    m = json.loads((root / "mod.json").read_text(encoding="utf-8"))
    assert m == meta
    assert m["modules"] == ["guns", "sub", "sub.deep"] and m["gfmod"] == 1
    assert m["requires"] == [] and m["name"] == "示例"
    c = json.loads((root / "client.json").read_text(encoding="utf-8"))
    assert [w["sid"] for w in c["weapons"]] == [20001, 20002]
    assert c["weapons"][0]["name"] == {"SimpleCN": "n", "English": "N"}
    assert os.listdir(str(out)) == ["example_gun"]


def test_name_defaults_to_id(tmp_path):
    src = make_mod(tmp_path / "s")
    mj = json.loads((src / "mod.json").read_text())
    del mj["name"], mj["requires"]
    (src / "mod.json").write_text(json.dumps(mj))
    assert build(str(src), str(tmp_path / "o"), fake_compile)["name"] == "example_gun"


@pytest.mark.parametrize("sid", [19999, 32768])
def test_sid_out_of_range(tmp_path, sid):
    src = make_mod(tmp_path / "s", files={"logic/g.py": GUN % (sid, 1)})
    with pytest.raises(DeclarationError) as e:
        build(str(src), str(tmp_path / "o"), fake_compile)
    assert e.value.lineno == 3


def test_duplicate_sid_reports_both(tmp_path):
    src = make_mod(tmp_path / "s", files={"logic/a.py": GUN % (20001, 1), "logic/b.py": GUN % (20001, 2)})
    with pytest.raises(DeclarationError) as e:
        build(str(src), str(tmp_path / "o"), fake_compile)
    msg = str(e.value)
    assert "a.py:3" in msg and "b.py:3" in msg


def test_non_int_sid(tmp_path):
    src = make_mod(tmp_path / "s", files={"logic/a.py": '@weapon(sid="x", base=1, name="n")\nclass A: pass\n'})
    with pytest.raises(DeclarationError):
        build(str(src), str(tmp_path / "o"), fake_compile)


@pytest.mark.parametrize("bad", ["Bad", "1abc", "a-b", ""])
def test_bad_id(tmp_path, bad):
    src = make_mod(tmp_path / "s", meta={"id": bad})
    with pytest.raises(BuildError):
        build(str(src), str(tmp_path / "o"), fake_compile)


def test_bad_version_requires(tmp_path):
    for meta in ({"version": ""}, {"requires": "x"}, {"requires": [1]}):
        src = make_mod(tmp_path / "s", meta=meta)
        with pytest.raises(BuildError):
            build(str(src), str(tmp_path / "o"), fake_compile)


def test_no_logic(tmp_path):
    src = make_mod(tmp_path / "s", files={})
    with pytest.raises(BuildError):
        build(str(src), str(tmp_path / "o"), fake_compile)
    (src / "logic").mkdir()
    with pytest.raises(BuildError):
        build(str(src), str(tmp_path / "o"), fake_compile)


def test_failure_keeps_old_output_and_no_temp(tmp_path):
    src = make_mod(tmp_path / "s", files={"logic/a.py": "a=1\n", "logic/b.py": "b=1\n"})
    out = tmp_path / "o"
    build(str(src), str(out), fake_compile)
    before = (out / "example_gun/logic/a.pyc").read_text()
    (out / "example_gun/marker").write_text("old")

    def failing(py, pyc, dfile):
        fake_compile(py, pyc, dfile + "-new")
        if py.endswith("b.py"):
            raise BuildError("boom")

    with pytest.raises(BuildError):
        build(str(src), str(out), failing)
    assert os.listdir(str(out)) == ["example_gun"]
    assert (out / "example_gun/marker").read_text() == "old"
    assert (out / "example_gun/logic/a.pyc").read_text() == before


def test_failure_on_fresh_out_leaves_nothing(tmp_path):
    src = make_mod(tmp_path / "s")

    def failing(py, pyc, dfile):
        raise BuildError("boom")

    out = tmp_path / "o"
    with pytest.raises(BuildError):
        build(str(src), str(out), failing)
    assert not out.exists()


def test_rebuild_replaces(tmp_path):
    src = make_mod(tmp_path / "s")
    out = tmp_path / "o"
    build(str(src), str(out), fake_compile)
    (out / "example_gun/stale").write_text("x")
    build(str(src), str(out), fake_compile)
    assert not (out / "example_gun/stale").exists()
    assert os.listdir(str(out)) == ["example_gun"]
