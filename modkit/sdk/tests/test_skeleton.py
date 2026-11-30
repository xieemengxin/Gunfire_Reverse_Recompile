"""骨架源声明不执行作者代码；源数据不等于运行时描述。"""
import copy
import json

import pytest

from gfmod_sdk import skeleton as s


def base():
    return {"skeleton": {"source": "body/hero.fbx", "preset": "auto", "map": {"r_hand": "Rig/Hand", "l_upper_arm_twist": None}},
            "fpp": {"mode": "rebind"}, "tpp": {"mode": "retarget"}}


def test_legacy_has_no_implicit_conversion():
    assert s.parse({"format": 1, "kind": "hero"}) is None
    with pytest.raises(s.SkeletonError, match="需要 skeleton"):
        s.parse({"fpp": {}})
    with pytest.raises(s.SkeletonError, match="JSON 对象"):
        s.parse([])


def test_defaults_and_input_is_not_mutated():
    doc = base()
    old = copy.deepcopy(doc)
    got = s.parse(doc)
    assert doc == old
    assert got["skeleton"]["map"]["l_upper_arm_twist"] is None
    assert got["skeleton"]["extra_bones"] == {"*": "static"}
    assert got["fpp"]["scale"] == "auto" and got["fpp"]["ik"] == {"stretch": 0.03}
    assert got["fpp"]["offsets"]["L"] == {"pos": [0, 0, 0], "rot": [0, 0, 0]}
    assert got["tpp"] == {"mode": "retarget", "template": "110", "sockets": "auto", "feet": "none"}
    assert s.parse({"skeleton": {"source": "rig.fbx"}})["fpp"]["mode"] == "template"


def test_one_map_can_select_different_view_bones_without_faking_missing_nodes():
    mapping = {"r_hand": "Wrist_R", "l_upper_leg": {"tpp": "Thigh_L", "fpp": None}, "l_hand": {"fpp": "Hand_L"}}
    doc = {"skeleton": {"source": "rig.fbx", "map": mapping}}
    out = s.parse(doc)
    assert s.map_for_view(out["skeleton"]["map"], "fpp") == {"r_hand": "Wrist_R", "l_upper_leg": None, "l_hand": "Hand_L"}
    assert s.map_for_view(out["skeleton"]["map"], "tpp") == {"r_hand": "Wrist_R", "l_upper_leg": "Thigh_L"}
    for bad in ({}, {"first_person": "bone"}, {"fpp": 1}):
        with pytest.raises(s.SkeletonError, match="skeleton.map.r_hand"):
            s.parse({"skeleton": {"source": "rig.fbx", "map": {"r_hand": bad}}})


@pytest.mark.parametrize("path,value,match", [
    (("skeleton", "preset"), "magic", "skeleton.preset"),
    (("skeleton", "map"), {"right_hand": "x"}, "right_hand"),
    (("skeleton", "map"), {"r_hand": 4}, "skeleton.map.r_hand"),
    (("skeleton", "map"), {"r_hand": "Rig/../Hand"}, "skeleton.map.r_hand"),
    (("skeleton", "extra_bones"), {"*": "spring"}, "extra_bones"),
    (("fpp", "scale"), 0, "fpp.scale"),
    (("fpp", "scale"), True, "fpp.scale"),
    (("fpp", "scale"), float("nan"), "fpp.scale"),
    (("fpp", "mode"), "fallback", "fpp.mode"),
    (("fpp", "ik"), {"stretch": -1}, "fpp.ik.stretch"),
    (("fpp", "ik"), {"strech": 1}, "strech"),
    (("fpp", "offsets"), {"R": {"pos": [1, 2, float("inf")]}}, "fpp.offsets.R.pos"),
    (("fpp", "offsets"), {"r": {}}, "fpp.offsets"),
    (("fpp", "retarget_states"), ["Throw", "Throw"], "retarget_states"),
    (("fpp", "hand_fit"), "scale", "hand_fit"),
    (("tpp", "template"), "101", "tpp.template"),
    (("tpp", "feet"), "slide", "tpp.feet"),
])
def test_rejects_invalid_fields_with_paths(path, value, match):
    doc = base()
    doc[path[0]][path[1]] = value
    with pytest.raises(s.SkeletonError, match=match):
        s.parse(doc)


@pytest.mark.parametrize("source", ["../hero.fbx", "/tmp/hero.fbx", "C:/hero.fbx", "body\\hero.fbx", "body//hero.fbx", ""])
def test_source_is_model_relative(source):
    with pytest.raises(s.SkeletonError, match="skeleton.source"):
        s.parse({"skeleton": {"source": source}})


def test_source_exists_and_cannot_escape_by_symlink(tmp_path):
    model = tmp_path / "model"
    model.mkdir()
    outside = tmp_path / "hero.fbx"
    outside.write_bytes(b"source")
    (model / "rig.fbx").symlink_to(outside)
    with pytest.raises(s.SkeletonError, match="目录外"):
        s.parse({"skeleton": {"source": "rig.fbx"}}, model_dir=str(model))
    with pytest.raises(s.SkeletonError, match="文件不存在"):
        s.parse({"skeleton": {"source": "absent.fbx"}}, model_dir=str(model))
    (model / "own.fbx").write_bytes(b"source")
    assert s.parse({"skeleton": {"source": "own.fbx"}}, model_dir=str(model))["skeleton"]["source"] == "own.fbx"


def test_spec_presets_only_use_canonical_roles_and_markers_cover_all():
    spec = s.spec()
    assert set(spec["presets"]) == set(spec["preset_markers"])
    assert all(set(m) <= set(spec["roles"]) for m in spec["presets"].values())
    assert all(r["parent"] is None or r["parent"] in spec["roles"] for r in spec["roles"].values())
    assert json.loads(json.dumps(spec, allow_nan=False)) == spec
