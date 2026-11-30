import copy
import json

import pytest

from gfassets import animclip, bodyretarget as b, handskel, heromodel as h, retarget as rt, skelmap
from gfassets.rigmath import qaxis
from test_heromodel import snapshot, template_nodes, declaration


def template():
    nodes = template_nodes()
    rig = skelmap.Rig(nodes)
    mapping = skelmap.resolve(rig, {"preset": "biped", "map": {}}, "tpp")
    for name, role in (("Bip001 Prop1", "r_hand"), ("Bip001 Prop2", "l_hand")):
        parent = mapping["mapping"][role]["path"]
        nodes.append({"name": name, "path": parent + "/" + name, "parent": parent, "position": [.02, .03, .04],
                      "rotation": qaxis([1, 2, 3], 28), "scale": [1, 1, 1], "bone": True})
    nodes.append({"name": "Bip001 Footsteps", "path": "Bip001/Bip001 Footsteps", "parent": "Bip001", "position": [0, -1, 0],
                  "rotation": [0, 0, 0, 1], "scale": [1, 1, 1], "bone": True})
    return nodes


def prepared():
    s = snapshot()
    parent = next(n["path"] for n in s["nodes"] if n["name"] == "RightHand")
    p = parent + "/Decoration"
    s["nodes"].append({"name": "Decoration", "path": p, "parent": parent, "position": [.04, .01, 0],
                       "rotation": qaxis([1, 0, 0], 32), "scale": [1, 1, 1], "bone": True})
    s["meshes"][0]["weights"][0] = [[p, 1]]
    s["actions"] = {}
    data, report, profile = b.prepare(s, template(), declaration())
    return s, data, report, profile


def test_author_bones_weights_and_bind_geometry_are_preserved():
    source, data, report, profile = prepared()
    assert report["source_bones"] == report["target_bones"] == len(source["nodes"])
    assert report["extra_bones_preserved"] is True
    assert len(data["nodes"]) == len(source["nodes"]) + 1 + len(skelmap.SPEC["tpp"]["sockets"])
    assert data["meshes"][0]["positions"] == source["meshes"][0]["positions"]
    assert data["meshes"][0]["uv0"] == source["meshes"][0]["uv0"]
    assert data["meshes"][0]["weights"][0][0][0].endswith("gfmod:Decoration")
    assert len({n["name"] for n in data["nodes"]}) == len(data["nodes"])


def test_template_reference_pose_gives_sockets_exact_template_axes():
    source, data, report, profile = prepared()
    pose = profile.evaluate({})
    rig = skelmap.Rig(data["nodes"])
    rotations = b.world_rotations(rig, pose)
    world = handskel.world_matrices(data["nodes"], pose)
    for socket in profile.sockets:
        assert abs(rt.dot(rotations[socket["path"]], profile.template.rotation[socket["template"]])) == pytest.approx(1, abs=1e-8)
        if socket["kind"] == "grip":
            parent = world[socket["parent"]]
            original_parent = profile.template.world[profile.tm["mapping"][socket["role"]]["path"]]
            original = profile.template.world[socket["template"]]
            actual = world[socket["path"]]
            assert [actual[3] - parent[3], actual[7] - parent[7], actual[11] - parent[11]] == pytest.approx(
                [(original[i] - original_parent[i]) * socket["scale"] for i in (3, 7, 11)], abs=1e-8)
    extra = next(n["path"] for n in data["nodes"] if n["name"] == "gfmod:Decoration")
    assert extra not in pose


def test_custom_source_root_motion_is_not_written_as_a_biped_hip_position():
    source, data, report, profile = prepared()
    root = profile.template.find("Bip001")[0]
    p = profile.template.by_path[root]["position"]
    pose = profile.evaluate({root: {"position": rt.add(p, [.1, 0, 0])}})
    path = profile.rename[profile.hips]
    before = profile.evaluate({})
    assert pose[path]["position"][0] - before[path]["position"][0] == pytest.approx(.1 * profile.leg_scale)


def test_author_override_keeps_extra_bone_translation_and_scale():
    source, data, report, profile = prepared()
    rig = profile.source
    extra = next(n["path"] for n in rig.nodes if n["name"] == "Decoration")
    frames = []
    for scale in (1, 1.2):
        w = handskel.world_matrices(rig.nodes, {extra: {"scale": [scale, 1, 1]}})
        frames.append({p: {"matrix": m} for p, m in w.items()})
    result = profile.author_actions({"idle": {"fps": 30, "frames": frames}})["idle"][0]
    curve = next(c for c in result.curves if c.path == profile.rename[extra] and c.kind == "scale")
    assert animclip.sample_curve(curve, result.stop_time) == pytest.approx([1.2, 1, 1])


def test_mesh_palette_does_not_delete_the_rest_of_the_author_skeleton(tmp_path):
    source, data, report, profile = prepared()
    data["materials"] = h.normalize_materials(data["materials"])
    body = h.write_body(data, "probe", 599, tmp_path)
    assert len(body["bones"]) == len(data["nodes"])
    assert len(body["mesh"]["bones"]) == 2
    assert json.loads((tmp_path / "skeleton_contract.json").read_text(encoding="utf-8"))["author_nodes"] == data["contract"]["author_nodes"]


def test_leg_ik_reaches_reference_ankles_without_scaling():
    source, data, report, profile = prepared()
    result = profile.evaluate({}, feet="plant")
    world = handskel.world_matrices(data["nodes"], result)
    for side in ("l", "r"):
        for part in ("upper_leg", "lower_leg", "foot"):
            row = result[profile.rename[profile.path(side + "_" + part)]]
            assert row["scale"] == [1, 1, 1]
        foot = profile.path(side + "_foot")
        matrix = world[profile.rename[foot]]
        assert [matrix[3], matrix[7], matrix[11]] == pytest.approx(profile.source.position[foot], abs=1e-8)


def test_leg_targets_rotate_with_the_hip_instead_of_a_world_fixed_rest_offset():
    source = snapshot()
    for n in source["nodes"]:
        n["position"] = [n["position"][0] * 1.8, n["position"][1] * 1.2, n["position"][2] * 1.4]
    data, _, profile = b.prepare(source, template(), declaration())
    root = profile.template.find("Bip001")[0]
    q = qaxis([0, 1, 0], 65)
    before = handskel.world_matrices(data["nodes"], profile.evaluate({}, feet="plant"))
    after = handskel.world_matrices(data["nodes"], profile.evaluate({root: {"rotation": q}}, feet="plant"))
    center = profile.source.position[profile.hips]
    for side in ("l", "r"):
        path = profile.rename[profile.path(side + "_foot")]
        p = [before[path][i] for i in (3, 7, 11)]
        expected = rt.add(center, rt.qrot(q, rt.sub(p, center)))
        assert [after[path][i] for i in (3, 7, 11)] == pytest.approx(expected, abs=1e-8)


def test_borrowed_loop_is_closed_before_leg_ik_and_extra_bones_have_no_curves():
    source, data, report, profile = prepared()
    path = profile.tm["mapping"]["l_lower_leg"]["path"]
    curve = animclip.Curve(path_hash=animclip.path_hash(path), attribute=animclip.ATTR_ROTATION,
                          comps=[[animclip.Key(0, a), animclip.Key(.5, b)] for a, b in zip([0, 0, 0, 1], qaxis([0, 0, 1], 20))])
    curve.path = path
    clip = animclip.Clip(name="loop", start_time=0, stop_time=.5, sample_rate=30, settings={"m_LoopTime": 1}, curves=[curve])
    out = profile.compile_clip(clip, feet="plant")
    for c in out.curves:
        assert animclip.sample_curve(c, 0) == pytest.approx(animclip.sample_curve(c, .5), abs=1e-6)
        assert "Decoration" not in c.path
    assert profile.clip_reports["loop"]["loop_closed"] is True


@pytest.mark.parametrize("field,value", [("position", [.1, .02, 0]), ("scale", [1.2, 1, 1])])
def test_preserved_author_loop_rejects_extra_bone_position_and_scale_seams(tmp_path, field, value):
    from gfassets import herobody_anim
    source, data, report, profile = prepared()
    data["materials"] = h.normalize_materials(data["materials"])
    body = h.write_body(data, "probe", 599, tmp_path)
    extra = next(n["path"] for n in profile.source.nodes if n["name"] == "Decoration")
    frames = [{p: {"matrix": m} for p, m in handskel.world_matrices(profile.source.nodes, local).items()}
              for local in ({}, {extra: {field: value}})]
    clip = profile.author_actions({"idle": {"fps": 30, "frames": frames}})["idle"][0]
    errors, _ = herobody_anim.check_override(body, clip, True)
    assert any("Decoration" in e and field in e for e in errors)


def test_leg_ik_keeps_the_template_knee_side_for_equal_proportions():
    source, data, report, profile = prepared()
    local={profile.tm['mapping'][side+'_lower_leg']['path']:{'rotation':qaxis([1,0,0],-30)} for side in ('l','r')}
    expected=handskel.world_matrices(profile.template.nodes,local)
    actual=handskel.world_matrices(data['nodes'],profile.evaluate(local,feet='plant'))
    for side in ('l','r'):
        knee=profile.path(side+'_lower_leg');target=profile.tm['mapping'][side+'_lower_leg']['path']
        assert [actual[profile.rename[knee]][i] for i in (3,7,11)]==pytest.approx([expected[target][i] for i in (3,7,11)],abs=1e-8)
