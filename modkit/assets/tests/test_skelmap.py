"""用独立构造的人形与病理输入测映射；不使用用户素材或游戏数据。"""
import copy
import json
import math
import os
import subprocess
import sys

import pytest

from gfassets import retarget as rt, skelmap as s
from gfassets.rigmath import qaxis, qmul, qrot


def humanoid(style="mixamo", prefix="mixamorig:"):
    nodes, paths, names = [], {}, {}
    def add(role, name, parent, position):
        name = prefix + name
        path = (paths[parent] + "/" if parent else "") + name
        paths[role], names[role] = path, name
        nodes.append({"path": path, "name": name, "parent": paths[parent] if parent else "", "position": position,
                      "rotation": [0, 0, 0, 1], "scale": [1, 1, 1]})
    if style == "mixamo":
        central = ["Hips", "Spine", "Spine1", "Spine2", "Neck", "Head"]
        arm = ["Shoulder", "Arm", "ForeArm", "Hand"]
        leg = ["UpLeg", "Leg", "Foot", "ToeBase"]
    elif style in ("ue4", "ue5"):
        central = ["pelvis", "spine_01", "spine_02", "spine_03", "neck_01", "head"] if style == "ue4" else ["pelvis", "spine_01", "spine_03", "spine_05", "neck_02", "head"]
        arm, leg = ["clavicle", "upperarm", "lowerarm", "hand"], ["thigh", "calf", "foot", "ball"]
    elif style == "unity_humanoid":
        central = ["Hips", "Spine", "Chest", "UpperChest", "Neck", "Head"]
        arm, leg = ["Shoulder", "UpperArm", "LowerArm", "Hand"], ["UpperLeg", "LowerLeg", "Foot", "Toes"]
    elif style == "vrm":
        central = ["J_Bip_C_" + n for n in ("Hips", "Spine", "Chest", "UpperChest", "Neck", "Head")]
        arm, leg = ["Shoulder", "UpperArm", "LowerArm", "Hand"], ["UpperLeg", "LowerLeg", "Foot", "ToeBase"]
    elif style == "rigify":
        central = ["DEF-spine", "DEF-spine.001", "DEF-spine.002", "DEF-spine.003", "DEF-spine.004", "DEF-spine.006"]
        arm, leg = ["shoulder", "upper_arm", "forearm", "hand"], ["thigh", "shin", "foot", "toe"]
    else:
        raise AssertionError(style)
    last = None
    for i, (role, name) in enumerate(zip(("hips", "spine", "chest", "upper_chest", "neck", "head"), central)):
        add(role, name, last, [0, 1 if i == 0 else 0.1, 0])
        last = role
    for side, word in (("l", "Left"), ("r", "Right")):
        sign = -1 if side == "l" else 1
        def sided(name):
            if style in ("ue4", "ue5"):
                return name + "_" + side
            if style == "rigify":
                return "DEF-" + name + "." + side.upper()
            if style == "vrm":
                return "J_Bip_" + side.upper() + "_" + name
            return word + name
        last = "upper_chest"
        for role, name, pos in zip(("shoulder", "upper_arm", "lower_arm", "hand"), arm,
                                    ([sign * 0.1, 0, 0], [sign * 0.1, 0, 0], [sign * 0.3, 0, 0], [sign * 0.25, 0, 0])):
            add(side + "_" + role, sided(name), last, pos)
            last = side + "_" + role
        for finger in ("thumb", "index", "middle", "ring", "little"):
            last = side + "_hand"
            for j in (1, 2, 3):
                if style == "mixamo":
                    name = word + "Hand" + ("Pinky" if finger == "little" else finger.title()) + str(j)
                elif style in ("ue4", "ue5"):
                    name = ("pinky" if finger == "little" else finger) + "_%02d_" % j + side
                elif style == "rigify":
                    name = "DEF-" + ("thumb" if finger == "thumb" else "f_" + ("pinky" if finger == "little" else finger)) + ".%02d." % j + side.upper()
                elif style == "vrm":
                    name = "J_Bip_" + side.upper() + "_" + finger.title() + str(j)
                else:
                    name = word + finger.title() + ("Proximal", "Intermediate", "Distal")[j - 1]
                add(side + "_" + finger + str(j), name, last, [sign * 0.03, 0, 0.02 if finger == "thumb" else 0])
                last = side + "_" + finger + str(j)
        last = "hips"
        for role, name, pos in zip(("upper_leg", "lower_leg", "foot", "toes"), leg,
                                    ([sign * 0.1, -0.1, 0], [0, -0.45, 0], [0, -0.45, 0], [0, 0, 0.15])):
            add(side + "_" + role, sided(name), last, pos)
            last = side + "_" + role
    return nodes, paths, names


def config(preset="auto", mapping=None):
    return {"preset": preset, "map": mapping or {}}


@pytest.mark.parametrize("preset", ["mixamo", "ue4", "ue5", "rigify", "vrm", "unity_humanoid"])
@pytest.mark.parametrize("usage", ["fpp", "tpp"])
def test_common_presets_and_auto(preset, usage):
    nodes, paths, _ = humanoid(preset, "" if preset != "mixamo" else "mixamorig1:")
    for pick in (preset, "auto"):
        report = s.resolve(s.Rig(nodes), config(pick), usage)
        assert report["errors"] == []
        assert {k: v["path"] for k, v in report["mapping"].items() if v["path"]} == paths


def test_native_and_explicit_override_name_guess():
    nodes, paths, _ = humanoid()
    report = s.resolve(s.Rig(nodes), config(mapping={"l_upper_arm_twist": None}), "fpp", {"l_hand": paths["l_hand"]})
    assert report["mapping"]["l_hand"]["source"] == "native"
    assert report["mapping"]["l_upper_arm_twist"]["path"] is None
    report = s.resolve(s.Rig(nodes), config(mapping={"l_hand": paths["l_hand"]}), "fpp", {"l_hand": "missing"})
    assert report["errors"] == [] and report["mapping"]["l_hand"]["source"] == "explicit"


def test_view_specific_values_in_one_mapping_table():
    nodes, paths, _ = humanoid()
    rig = s.Rig(nodes)
    mapping = {"l_hand": {"fpp": paths["l_hand"]}, "l_upper_leg": {"fpp": None, "tpp": paths["l_upper_leg"]}}
    fpp = s.resolve(rig, config(mapping=mapping), "fpp")
    tpp = s.resolve(rig, config(mapping=mapping), "tpp")
    assert fpp["errors"] == [] and tpp["errors"] == []
    assert fpp["mapping"]["l_upper_leg"]["path"] is None
    assert tpp["mapping"]["l_hand"]["source"] == "preset"


def test_non_bone_renderer_name_is_not_an_automatic_candidate():
    nodes, paths, names = humanoid()
    nodes.append({"name": names["r_hand"], "path": names["r_hand"], "parent": "", "position": [0, 0, 0],
                  "rotation": [0, 0, 0, 1], "scale": [1, 1, 1], "bone": False})
    report = s.resolve(s.Rig(nodes), config(), "fpp")
    assert report["errors"] == [] and report["mapping"]["r_hand"]["path"] == paths["r_hand"]
    assert report["nodes"] == report["bones"] + 1


@pytest.mark.parametrize("native", [[], {"r_hand": None}, {"not_a_role": "some_bone"}])
def test_bad_native_mapping_is_an_entry_error(native):
    nodes, _, _ = humanoid()
    with pytest.raises(s.MappingError, match="human_bones|未知角色"):
        s.resolve(s.Rig(nodes), config(), "fpp", native)


def test_unknown_names_work_with_explicit_map_and_125_plus_bones():
    nodes, paths, _ = humanoid()
    new = {}
    for i, n in enumerate(nodes):
        parent = new.get(n["parent"], "")
        new[n["path"]] = (parent + "/" if parent else "") + "bone_%d" % i
        n["name"], n["path"], n["parent"] = "bone_%d" % i, new[n["path"]], parent
    for i in range(150):
        nodes.append({"name": "extra_%d" % i, "path": "extra_%d" % i, "parent": "", "position": [0, 0, 0], "rotation": [0, 0, 0, 1], "scale": [1, 1, 1]})
    report = s.resolve(s.Rig(list(reversed(nodes))), config(mapping={r: new[p] for r, p in paths.items()}), "tpp")
    assert report["errors"] == [] and report["bones"] > 125 and len(report["unmapped"]) == 150


def test_short_name_ambiguity_does_not_choose_first():
    nodes, paths, names = humanoid()
    dupe = dict(nodes[0], name=names["r_hand"], path="Other/" + names["r_hand"], parent="Other")
    nodes += [dict(nodes[0], name="Other", path="Other", parent=""), dupe]
    rig = s.Rig(nodes)
    bad = s.resolve(rig, config(), "fpp")
    assert any("r_hand 有歧义" in e for e in bad["errors"])
    good = s.resolve(rig, config(mapping={"r_hand": paths["r_hand"]}), "fpp")
    assert good["errors"] == []


def test_low_confidence_generic_requires_confirmation():
    nodes, paths, _ = humanoid()
    # 只有一根换成通用别名，不能因为其余骨都像 Mixamo 就静默接受。
    old = paths["r_hand"]
    new = old.rsplit("/", 1)[0] + "/RightWrist"
    for n in nodes:
        n["path"] = n["path"].replace(old, new)
        n["parent"] = n["parent"].replace(old, new)
        if n["path"] == new:
            n["name"] = "RightWrist"
    rig = s.Rig(nodes)
    report = s.resolve(rig, config(), "fpp")
    assert report["mapping"]["r_hand"]["confidence"] == 0.6
    assert any("需在 map 明确确认" in e for e in report["errors"])
    assert s.resolve(rig, config(mapping={"r_hand": new}), "fpp")["errors"] == []


def test_bad_chain_duplicate_missing_and_left_right():
    nodes, paths, _ = humanoid()
    rig = s.Rig(nodes)
    duplicate = s.resolve(rig, config(mapping={"r_hand": paths["r_lower_arm"]}), "fpp")
    assert any("重复使用" in e for e in duplicate["errors"])
    wrong = s.resolve(rig, config(mapping={"r_hand": paths["l_hand"]}), "fpp")
    assert any("后代链" in e for e in wrong["errors"])
    missing = s.resolve(rig, config(mapping={"r_hand": None}), "fpp")
    with pytest.raises(s.MappingError, match="必需角色"):
        s.require_valid(missing)
    swapped = s.resolve(rig, config(mapping={r: paths[("r" if r[0] == "l" else "l") + r[1:]] for r in paths if r.startswith(("l_", "r_"))}), "fpp")
    assert any("左右上臂" in e for e in swapped["errors"])


def test_zero_length_and_scale_report():
    nodes, paths, _ = humanoid()
    rig = s.Rig(nodes)
    report = s.resolve(rig, config(), "fpp")
    for n in nodes:
        n["position"] = [v * 2 for v in n["position"]]
    larger = s.resolve(s.Rig(nodes), config(), "fpp")
    scaled = s.arm_scale(larger, report)
    assert scaled["scale"] == pytest.approx(0.5)
    assert scaled["scaled_arms"]["l"] == pytest.approx(report["arm_lengths"]["l"])
    assert s.arm_scale(larger, report, override=12)["unit_check"] is True
    for n in nodes:
        if n["path"] == paths["r_lower_arm"]:
            n["position"] = [0, 0, 0]
    assert any("骨长为 0" in e for e in s.resolve(s.Rig(nodes), config(), "fpp")["errors"])


def test_calibration_from_snapshots_has_one_scale_and_aligned_axes():
    nodes, _, _ = humanoid()
    rig = s.Rig(nodes)
    mapping = s.resolve(rig, config(), "fpp")
    bigger = copy.deepcopy(nodes)
    for n in bigger:
        n["position"] = [v * 1.8 for v in n["position"]]
    other = s.Rig(bigger)
    other_map = s.resolve(other, config(), "fpp")
    result = s.calibrate_arms(rig, mapping, other, other_map)
    assert result["scale"] == pytest.approx(1.8)
    assert len(result["arms"]) == 6
    assert max(row["direction_error"] for row in result["arms"].values()) < 1e-9
    assert all(abs(rt.dot(row["offset"], [0, 0, 0, 1])) == pytest.approx(1) for row in result["arms"].values())


@pytest.mark.parametrize("mutation,match", [
    (lambda n: n.update(position=[float("nan"), 0, 0]), "有限数"),
    (lambda n: n.update(scale=[0, 1, 1]), "缩放不可为零"),
    (lambda n: n.update(rotation=[0, 0, 0, 0]), "旋转和缩放不可为零"),
    (lambda n: n.update(parent="absent", path="absent/" + n["name"]), "父路径不存在"),
    (lambda n: n.update(path="bad"), "不一致"),
])
def test_rig_input_validation(mutation, match):
    nodes, _, _ = humanoid()
    mutation(nodes[0])
    with pytest.raises(s.MappingError, match=match):
        s.Rig(nodes)


def test_biped_prefix_variants_and_reflected_terminal_nodes():
    nodes, paths, _ = humanoid(prefix="")
    names = {"hips": "Bip01 Pelvis", "spine": "Bip01 Spine", "chest": "Bip01 Spine1", "upper_chest": "extra_chest",
             "neck": "Bip01 Neck", "head": "Bip01 Head"}
    for side in ("l", "r"):
        for role, short in (("shoulder", "Clavicle"), ("upper_arm", "UpperArm"), ("lower_arm", "Forearm"), ("hand", "Hand"),
                            ("upper_leg", "Thigh"), ("lower_leg", "Calf"), ("foot", "Foot"), ("toes", "Toe0")):
            names[side + "_" + role] = "Bip01 " + side.upper() + " " + short
        for i, finger in enumerate(("thumb", "index", "middle", "ring", "little")):
            for j in (1, 2, 3):
                names[side + "_" + finger + str(j)] = "Bip01 " + side.upper() + " Finger" + str(i) + ("" if j == 1 else str(j - 1))
    roles = {p: r for r, p in paths.items()}
    new_paths = {}
    for n in nodes:
        old = n["path"]
        name, parent = names[roles[old]], new_paths.get(n["parent"], "")
        new_paths[old] = (parent + "/" if parent else "") + name
        n.update(name=name, path=new_paths[old], parent=parent)
    parent = new_paths[paths["r_thumb3"]]
    nodes.append({"path": parent + "/Nub", "name": "Nub", "parent": parent, "position": [0.02, 0, 0], "rotation": [0, 0, 0, 1], "scale": [-1, -1, -1]})
    report = s.resolve(s.Rig(nodes), config(), "tpp")
    assert report["errors"] == [] and report["presets"] == ["biped"]
    assert report["mapping"]["chest"]["path"] == new_paths[paths["chest"]]
    assert report["scale_bake"] == [parent + "/Nub"]


def test_mapping_cli_and_preview(tmp_path):
    nodes, _, _ = humanoid()
    (tmp_path / "rig.json").write_text(json.dumps({"nodes": nodes}), encoding="utf-8")
    (tmp_path / "model.json").write_text(json.dumps({"skeleton": {"source": "rig.json"}}), encoding="utf-8")
    args = [str(tmp_path / "model.json"), "--rig", str(tmp_path / "rig.json"), "--usage", "fpp", "-o", str(tmp_path / "map.json"), "--preview", str(tmp_path / "map.svg")]
    assert s.main(args) == 0
    report = json.loads((tmp_path / "map.json").read_text(encoding="utf-8"))
    assert report["errors"] == []
    assert "Front / X-Y" in (tmp_path / "map.svg").read_text(encoding="utf-8")


def test_pure_mapping_does_not_import_unitypy():
    env = dict(os.environ, PYTHONPATH=os.path.dirname(os.path.dirname(__file__)))
    proc = subprocess.run([sys.executable, "-c", "import sys; from gfassets import skelmap, retarget; assert 'UnityPy' not in sys.modules"], env=env, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


def test_shared_ik_vectors():
    with open(os.path.join(os.path.dirname(__file__), "data", "retarget_vectors.json"), encoding="utf-8") as f:
        data = json.load(f)
    for row in data["ik"]:
        got = rt.two_bone(**{k: row[k] for k in ("shoulder", "target", "upper", "lower", "normal", "rest_direction", "stretch")})
        for k in ("elbow", "wrist", "error", "extension"):
            assert got[k] == pytest.approx(row[k], abs=2e-8), (row["name"], k, got)
        assert rt.length(rt.sub(got["elbow"], row["shoulder"])) == pytest.approx(row["upper"])
        assert rt.length(rt.sub(got["wrist"], got["elbow"])) == pytest.approx(got["lower"])


def test_ik_near_straight_never_flips_elbow():
    for d in (0.98, 0.999, 0.999999, 1.0, 1.00001):
        got = rt.two_bone([0, 0, 0], [d, 0, 0], 0.6, 0.4, [0, 0, 1], [1, 0, 0], 0.03)
        assert got["elbow"][1] >= 0
        assert got["error"] < 1e-8


def test_rest_offset_aligns_bone_direction_and_palm_with_arbitrary_axes():
    author = qmul(qaxis([0, 0, 1], 79), qaxis([1, 0, 0], 132))
    template = qaxis([0, 1, 0], 26)
    o = rt.rest_offset(template, author, [0, 1, 0], [0, 0, 1], [1, 0, 0], [0, 0, 1])
    aligned = qmul(template, o)
    assert qrot(aligned, [0, 1, 0]) == pytest.approx([1, 0, 0], abs=1e-9)
    assert qrot(aligned, [0, 0, 1]) == pytest.approx([0, 0, 1], abs=1e-9)
    turn = qaxis([0, 0, 1], 42)
    current = qmul(qmul(turn, template), o)
    assert qrot(current, [0, 1, 0]) == pytest.approx(qrot(turn, [1, 0, 0]), abs=1e-9)


def test_ik_rejects_invalid_inputs_and_antiparallel_is_deterministic():
    for upper, stretch, normal in ((0, 0, [0, 0, 1]), (1, -0.1, [0, 0, 1]), (1, 0, [1, 0, 0])):
        with pytest.raises(ValueError):
            rt.two_bone([0, 0, 0], [1, 0, 0], upper, 1, normal, [1, 0, 0], stretch)
    assert qrot(rt.between([1, 0, 0], [-1, 0, 0], [0, 0, 1]), [1, 0, 0]) == pytest.approx([-1, 0, 0])


def test_shared_rest_offset_vectors():
    with open(os.path.join(os.path.dirname(__file__), "data", "retarget_vectors.json"), encoding="utf-8") as f:
        data = json.load(f)
    for row in data["offset"]:
        got = rt.rest_offset(**{k: row[k] for k in ("template_rotation", "author_rotation", "author_axis", "author_normal", "template_direction", "template_normal")})
        for axis in ([1, 0, 0], [0, 1, 0]):
            assert qrot(got, axis) == pytest.approx(qrot(row["offset"], axis), abs=1e-9), row["name"]
