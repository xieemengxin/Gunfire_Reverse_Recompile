"""通用模型构建的数据产物；Blender / Unity 端到端另外实际运行，不在纯数据测试里伪造包。"""
import copy
import json
import struct

import pytest

from gfassets import handskel, heromodel as h, rebind, skelmap
from test_skelmap import humanoid, config
from test_rebind import triangle


def template_nodes():
    nodes, paths, _ = humanoid(prefix="")
    roles = {p: r for r, p in paths.items()}
    result = [{"name": "Bip001", "path": "Bip001", "parent": "", "position": [0, 1, 0], "rotation": [0, 0, 0, 1], "scale": [1, 1, 1], "bone": True}]
    target_paths = {}
    for n in nodes:
        r = roles[n["path"]]
        if "little" in r:
            continue
        name = skelmap.SPEC["presets"]["biped"].get(r, ["extra_chest"])[0]
        parent = target_paths[n["parent"]] if n["parent"] else "Bip001"
        path = parent + "/" + name
        target_paths[n["path"]] = path
        result.append(dict(n, name=name, path=path, parent=parent, position=n["position"] if n["parent"] else [0, 0, 0], bone=True))
    return result


def snapshot():
    nodes, paths, _ = humanoid(prefix="")
    rig = skelmap.Rig(nodes)
    mesh = triangle(paths["r_hand"])
    mesh["materials"] = ["fabric"]
    frame = {p: {"rotation": rig.rotation[p], "position": rig.position[p]} for p in rig.by_path}
    return {"nodes": nodes, "meshes": [mesh], "materials": [{"name": "fabric", "textures": {}, "colors": {"_Color": [1, 1, 1, 1]}}],
            "actions": {"Idle": {"fps": 60, "length": 1 / 60, "frames": [frame, frame]}}}


def declaration():
    return skelmap.declaration.parse({"skeleton": {"source": "source.fbx"}, "fpp": {"mode": "rebind"}})


def test_prepare_maps_author_to_template_without_leaking_source_bones():
    source = snapshot()
    result, report = h.prepare(source, template_nodes(), declaration(), "fpp")
    target = {n["path"] for n in result["nodes"]}
    assert report["source_bones"] == 52 and report["extra_bones_preserved"] is False
    assert result["meshes"][0]["uv0"] == source["meshes"][0]["uv0"]
    assert all(p in target for row in result["meshes"][0]["weights"] for p, _ in row)
    assert set(result["actions"]["Idle"]["frames"][0]) == target
    assert result["nodes"][0]["name"] == "Bip001"
    assert result["materials"][0]["shader"] == h.SH.DEFAULT_SHADER


def test_body_binary_keeps_submeshes_materials_and_local_bones(tmp_path):
    data, _ = h.prepare(snapshot(), template_nodes(), declaration(), "tpp")
    body = h.write_body(data, "test_avatar", 599, tmp_path)
    assert body["heroSid"] == 599 and body["mesh"]["rootBone"] == "Bip001"
    assert body["mesh"]["indexCounts"] == [3]
    assert body["materials"][0]["name"] == "fabric"
    assert body["materials"][0]["colors"] == [{"name": "_Color", "value": [1, 1, 1, 1]}]
    raw = (tmp_path / "mesh.bin").read_bytes()
    assert len(raw) == 3 * (3 + 3 + 2 + 4 + 4) * 4 + 3 * 4
    assert struct.unpack_from("<3i", raw, len(raw) - 12) == (0, 1, 2)
    assert json.loads((tmp_path / "body.json").read_text(encoding="utf-8")) == body


def test_tpp_does_not_scale_template_torso_by_hip_height():
    source = snapshot()
    original = template_nodes()
    enlarged = copy.deepcopy(original)
    for n in enlarged:
        if "Spine" in n["name"] or "Clavicle" in n["name"]:
            n["position"] = [v * 4 for v in n["position"]]
    result, _ = h.prepare(source, enlarged, declaration(), "tpp")
    sr = skelmap.Rig(source["nodes"])
    tr = skelmap.Rig(result["nodes"])
    sm = skelmap.resolve(sr, config(), "tpp")
    tm = skelmap.resolve(tr, {"preset": "biped", "map": {}}, "tpp")
    source_chest = sr.position[sm["mapping"]["chest"]["path"]]
    target_chest = tr.position[tm["mapping"]["chest"]["path"]]
    assert target_chest == pytest.approx(source_chest, abs=1e-8)
    for side in ("l", "r"):
        for parent, child in (("upper_arm", "lower_arm"), ("lower_arm", "hand")):
            a, b = side + "_" + parent, side + "_" + child
            sl = h.rebind.rt.length(h.rebind.rt.sub(sr.position[sm["mapping"][b]["path"]], sr.position[sm["mapping"][a]["path"]]))
            tl = h.rebind.rt.length(h.rebind.rt.sub(tr.position[tm["mapping"][b]["path"]], tr.position[tm["mapping"][a]["path"]]))
            assert tl == pytest.approx(sl, abs=1e-8)


def test_hand_description_does_not_invent_missing_actions():
    data, _ = h.prepare(snapshot(), template_nodes(), declaration(), "fpp")
    data["meshes"] = [dict(data["meshes"][0], name="hero_fpp_599_A_" + s) for s in ("L", "R")]
    doc = {"hand": {"states": ["Idle"], "default": "Idle", "form_idle": "Idle"}}
    desc = h.hand_description(doc, data, "test_avatar", 599)
    assert desc["prefab"] == "test_avatar_hand"
    assert desc["renderers"][0]["materials"] == ["fabric"]
    assert desc["controller"]["states"][0]["loop"] is True
    bad = copy.deepcopy(desc)
    bad["controller"]["states"][0]["take"] = "not_in_fbx"
    with pytest.raises(rebind.RebindError, match="缺源动作"):
        h.hand_description(doc, data, "test_avatar", 599, bad)


def test_material_files_are_copied_by_declared_slots_and_cannot_escape(tmp_path):
    src, dst = tmp_path / "source", tmp_path / "output"
    src.mkdir(); dst.mkdir()
    (src / "albedo.png").write_bytes(b"image")
    materials = [{"name": "fabric", "texture": "albedo.png", "textures": [], "colors": [{"name": "_Color", "value": [1, 1, 1, 1]}]}]
    h._copy_material_files(materials, src, dst)
    assert materials[0]["textures"] == {"_MainTex": "tex_0__MainTex.png"}
    assert (dst / "tex_0__MainTex.png").read_bytes() == b"image"
    assert materials[0]["colors"] == {"_Color": [1, 1, 1, 1]}
    with pytest.raises(skelmap.declaration.SkeletonError, match="相对文件"):
        h._copy_material_files([{"name": "bad", "textures": {"_MainTex": "../private.png"}}], src, dst)


def test_bundle_shader_mapping_and_registration_have_one_owner():
    doc = {"bundles": [{"file": "old.bundle", "shaders": [{"name": "GFMod/test/Pulse", "file": "old.bundle"}]}]}
    mats = [{"name": "skin", "shader": h.SH.DEFAULT_SHADER, "colors": {"_Color": [.3, .4, .5, 1]}},
            {"name": "armor", "shader": "Lightweight Render Pipeline/M1/TempCharacter"},
            {"name": "effect", "shader": "GFMod/test/Pulse"}]
    entry = h.bundle_declaration(doc, "new.bundle", {"hand": "test_hand"}, mats)
    assert entry["materials"] == {"armor": "Lightweight Render Pipeline/M1/TempCharacter", "effect": "GFMod/test/Pulse"}
    assert entry["material_props"] == {"skin": {"_Color": [.3, .4, .5, 1]}}
    assert doc["bundles"][0]["shaders"] == [{"name": "GFMod/test/Pulse", "file": "new.bundle"}]
    assert "shaders" not in doc
    h.bundle_declaration(doc, "newest.bundle", {}, mats)
    assert doc["bundles"][0]["shaders"][0]["file"] == "newest.bundle"


def test_hand_palette_contains_only_used_bones_not_unused_template_nubs():
    reference = {"renderers": {"left": {"bones": ["hand", "finger", "nub"]}}}
    data = {"nodes": [{"path": "hand"}, {"path": "finger"}, {"path": "nub"}], "meshes": [
        {"name": "ordinary", "weights": [[["hand", 1], ["nub", 0]]]}, {"name": "armor", "weights": [[["finger", 1]]]}]}
    desc = {"renderers": [{"name": "ordinary", "bones_like": "left"}, {"name": "armor", "bones_like": "left"}]}
    result = h.hand_skeleton(reference, data, desc)
    assert result["renderers"]["left"]["bones"] == ["hand", "finger"]
    assert reference["renderers"]["left"]["bones"] == ["hand", "finger", "nub"]


@pytest.mark.parametrize("mutate,match", [
    (lambda d: d["controller"].update(default="missing"), "controller.default"),
    (lambda d: d["controller"]["states"][0].update(loop=1), "states.*loop"),
    (lambda d: d["controller"]["states"][0].update(next="missing"), "states.*next"),
    (lambda d: d["renderers"][0].update(mesh="missing"), "renderers.*mesh"),
    (lambda d: d["renderers"][0].update(materials=["missing"]), "未声明的材质"),
    (lambda d: d["renderers"][0].update(materials=["fabric", "fabric"]), "数量与源子网格不一致"),
])
def test_hand_build_entry_errors_before_unity(mutate, match):
    data, _ = h.prepare(snapshot(), template_nodes(), declaration(), "fpp")
    data["meshes"] = [dict(data["meshes"][0], name="hero_fpp_599_A_" + side) for side in ("L", "R")]
    doc = {"hand": {"states": ["Idle"], "default": "Idle", "form_idle": "Idle"}}
    desc = h.hand_description(doc, data, "test_avatar", 599)
    mutate(desc)
    with pytest.raises(rebind.RebindError, match=match):
        h.hand_description(doc, data, "test_avatar", 599, desc)


@pytest.mark.parametrize("desc,field", [(None, "controller"), ({"controller": {}}, "states"),
                                      ({"controller": {"states": [{}]}}, "name"),
                                      ({"controller": {"states": [{"name": "Idle", "take": None}]}}, "take")])
def test_hand_source_shape_errors_have_field_paths(desc, field):
    with pytest.raises(rebind.RebindError, match="fpp.build.*" + field):
        h.validate_hand_source(desc)


@pytest.mark.parametrize("view,settings,match", [("fpp", {"ik": {"stretch": .03}}, "fpp.ik"),
                                               ("fpp", {"offsets": {}}, "fpp.offsets"),
                                               ("tpp", {"feet": "plant"}, "tpp.feet")])
def test_unsupported_rebind_options_are_not_silently_ignored(tmp_path, view, settings, match):
    (tmp_path / "source.fbx").write_bytes(b"source")
    doc = {"format": 1, "kind": "hero", "skeleton": {"source": "source.fbx"}, view: dict(settings, mode="rebind")}
    (tmp_path / "model.json").write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(rebind.RebindError, match=match):
        h.build_model(tmp_path, tmp_path / "out")
