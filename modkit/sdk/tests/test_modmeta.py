"""mod.json 展示元数据（name / description 多语言、author、homepage、preview）的校验与构建。"""
import json

import pytest

from gfmod_sdk.build import BuildError, build, load_mod_json
from helpers import fake_compile, make_mod


def test_full_metadata_accepted(tmp_path):
    src = make_mod(tmp_path / "m", meta={
        "name": {"SimpleCN": "名", "English": "Name"}, "author": "me", "version": "1.0.0",
        "description": {"SimpleCN": "描述", "English": "desc"}, "homepage": "https://example.com/x"})
    meta = load_mod_json(src)
    assert meta["name"]["English"] == "Name" and meta["author"] == "me"


def test_string_name_and_description_accepted(tmp_path):
    src = make_mod(tmp_path / "m", meta={"name": "单语言", "description": "只有一句"})
    assert load_mod_json(src)["description"] == "只有一句"


@pytest.mark.parametrize("meta,word", [
    ({"name": {}}, "name"),
    ({"name": {"English": 3}}, "name"),
    ({"description": 5}, "description"),
    ({"author": ["a"]}, "author"),
    ({"homepage": "ftp://x"}, "homepage"),
    ({"homepage": 3}, "homepage"),
    ({"preview": "../x.png"}, "preview"),
    ({"preview": "/abs.png"}, "preview"),
    ({"preview": "p.gif"}, "preview"),
    ({"preview": "missing.png"}, "不存在"),
])
def test_bad_metadata_rejected(tmp_path, meta, word):
    src = make_mod(tmp_path / "m", meta=meta)
    with pytest.raises(BuildError) as e:
        load_mod_json(src)
    assert word in str(e.value)


def test_preview_is_packed_into_build(tmp_path):
    src = make_mod(tmp_path / "m")
    (src / "preview.png").write_bytes(b"\x89PNG fake")
    out = tmp_path / "out"
    build(str(src), str(out), fake_compile)
    assert (out / "example_gun" / "preview.png").read_bytes() == b"\x89PNG fake"


def test_explicit_preview_path_is_packed(tmp_path):
    src = make_mod(tmp_path / "m", meta={"preview": "art/shot.jpg"}, files={"logic/g.py": "x = 1\n", "art/shot.jpg": "j"})
    out = tmp_path / "out"
    build(str(src), str(out), fake_compile)
    assert (out / "example_gun" / "art" / "shot.jpg").exists()
    assert json.loads((out / "example_gun" / "mod.json").read_text(encoding="utf-8"))["preview"] == "art/shot.jpg"


def test_no_preview_is_fine(tmp_path):
    src = make_mod(tmp_path / "m")
    out = tmp_path / "out"
    build(str(src), str(out), fake_compile)
    assert not (out / "example_gun" / "preview.png").exists()
