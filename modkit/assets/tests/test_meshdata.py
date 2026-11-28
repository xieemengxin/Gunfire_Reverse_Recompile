from gfassets import export_weapon as ew
from gfassets import hierarchy, meshdata


def E(i, name, skinned=False, in_main=False, prefabs=()):
    return {"id": i, "name": name, "skinned": skinned, "in_main": in_main, "prefabs": list(prefabs)}


def test_keys_unique_name_is_plain():
    assert meshdata.assign_mesh_keys([E(1, "a"), E(2, "b")]) == {1: "a", 2: "b"}


def test_keys_skinned_wins_then_main_then_order():
    ks = meshdata.assign_mesh_keys([E("static", "w", prefabs=["1002_Show"]), E("skin", "w", skinned=True, prefabs=["1002", "1002_TPP"])])
    assert ks == {"skin": "w", "static": "w@1002_Show"}
    ks = meshdata.assign_mesh_keys([E(1, "w", prefabs=["x"]), E(2, "w", in_main=True, prefabs=["y"])])
    assert ks == {2: "w", 1: "w@x"}
    ks = meshdata.assign_mesh_keys([E(1, "w", prefabs=["x"]), E(2, "w", prefabs=["y"])])
    assert ks == {1: "w", 2: "w@y"}


def test_keys_collision_gets_counter():
    ks = meshdata.assign_mesh_keys([E(1, "w", skinned=True), E(2, "w", prefabs=["p"]), E(3, "w", prefabs=["p"])])
    assert ks[1] == "w" and {ks[2], ks[3]} == {"w@p", "w@p~2"}


def test_digest_ignores_names_but_not_content():
    base = {"positions": [(0, 0, 0)], "normals": None, "tangents": None, "uv0": None, "uv1": None, "colors": None,
            "bone_indices": None, "bone_weights": None, "submeshes": [[0, 0, 0]],
            "bones": [{"name": "a", "bindpose": [1.0] * 16}]}
    other = dict(base, bones=[{"name": "zzz", "bindpose": [1.0] * 16}])
    assert meshdata.digest(base) == meshdata.digest(other)
    moved = dict(base, positions=[(0, 0, 1)])
    assert meshdata.digest(moved) != meshdata.digest(base)


def node(name, path, pos=(0, 0, 0), kids=()):
    return {"name": name, "path": path, "local": {"position": list(pos), "rotation": [0, 0, 0, 1], "scale": [1, 1, 1]},
            "components": [], "children": list(kids)}


def test_skeleton_from_prefab_keeps_bones_and_ancestor_chain_only():
    tree = node("r", "r", kids=[
        node("h", "r/h", pos=(1, 0, 0), kids=[
            node("b1", "r/h/b1", pos=(0, 1, 0), kids=[node("b2", "r/h/b1/b2")]),
            node("other", "r/h/other")]),
        node("unrelated", "r/unrelated")])
    sk = hierarchy.skeleton_from_prefab(tree, ["r/h/b1/b2", "r/h/b1", None])
    root = sk["nodes"][0]
    assert root["name"] == "r" and [c["name"] for c in root["children"]] == ["h"]
    h = root["children"][0]
    assert [c["name"] for c in h["children"]] == ["b1"] and h["position"] == [1, 0, 0]
    b1 = h["children"][0]
    assert [c["name"] for c in b1["children"]] == ["b2"]
    assert sk["joints"][0] is b1["children"][0] and sk["joints"][1] is b1 and sk["joints"][2] is None


def test_skeleton_with_no_bones_is_empty():
    assert hierarchy.skeleton_from_prefab(node("r", "r"), [None]) == {"nodes": [], "joints": [None]}


def test_build_model_json_with_meshes():
    doc, _ = ew.build_model_json(1002, [], {}, {}, None, meshes={"b": "meshes/b.glb", "a": "meshes/a.glb"},
                                 mesh_origins={"meshes/a.glb": "x"})
    assert list(doc["meshes"]) == ["a", "b"] and doc["mesh_origins"] == {"meshes/a.glb": "x"}
    doc, _ = ew.build_model_json(1002, [], {}, {}, None)
    assert "meshes" not in doc and "mesh_origins" not in doc
