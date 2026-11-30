import pytest

from gfassets import humanoid as h


def test_vrm0_uses_metadata_instead_of_the_node_spelling():
    doc = {"nodes": [{"name": "joint_17"}, {"name": "joint_18"}], "extensions": {
        "VRM": {"humanoid": {"humanBones": [{"bone": "leftUpperArm", "node": 0}, {"bone": "leftThumbProximal", "node": 1}]}}}}
    assert h.from_gltf(doc) == {"l_upper_arm": "joint_17", "l_thumb1": "joint_18"}


def test_vrm1_thumb_does_not_shift_one_phalanx():
    doc = {"nodes": [{"name": "a"}, {"name": "b"}, {"name": "c"}], "extensions": {"VRMC_vrm": {"humanoid": {"humanBones": {
        "leftThumbMetacarpal": {"node": 0}, "leftThumbProximal": {"node": 1}, "leftThumbDistal": {"node": 2}}}}}}
    assert h.from_gltf(doc) == {"l_thumb1": "a", "l_thumb2": "b", "l_thumb3": "c"}
    assert h.from_gltf(doc, {"l_thumb2"}) == {"l_thumb1": "a", "l_thumb3": "c"}


def test_native_mapping_does_not_choose_an_ambiguous_imported_name():
    doc = {"nodes": [{"name": "same"}, {"name": "same"}], "extensions": {"VRMC_vrm": {"humanoid": {"humanBones": {"hips": {"node": 0}}}}}}
    with pytest.raises(ValueError, match="唯一名字"):
        h.from_gltf(doc)
    assert h.from_gltf(doc, {"hips"}) == {}
    doc["extensions"]["VRMC_vrm"]["humanoid"]["humanBones"]["hips"]["node"] = 99
    with pytest.raises(ValueError, match="有效节点"):
        h.from_gltf(doc)


def test_unity_human_description_uses_canonical_roles_and_spaced_human_names():
    doc = {"ModelImporter": {"humanDescription": {"human": [
        {"humanName": "Left Upper Arm", "boneName": "joint_a"}, {"humanName": "Hips", "boneName": "joint_b"}]}}}
    assert h.from_unity_meta(doc) == {"l_upper_arm": "joint_a", "hips": "joint_b"}
    assert h.from_unity_meta(doc, {"hips"}) == {"l_upper_arm": "joint_a"}


def test_unity_meta_file(tmp_path):
    source = tmp_path / "model.fbx"
    source.write_bytes(b"source")
    (tmp_path / "model.fbx.meta").write_text("ModelImporter:\n  humanDescription:\n    human:\n    - humanName: Right Hand\n      boneName: joint_r\n", encoding="utf-8")
    assert h.read(source) == {"r_hand": "joint_r"}
