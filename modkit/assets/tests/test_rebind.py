"""任意骨架 -> 模板改绑的几何与动作；全部输入为程序构造，不读取用户素材。"""
import copy
import math

import pytest

from gfassets import glb, rebind as b, retarget as rt, skelmap as s
from gfassets.rigmath import qaxis, qinv, qmul, qrot
from test_skelmap import humanoid, config


def rigs(scale=1):
    nodes, paths, _ = humanoid()
    src = s.Rig(nodes)
    target_nodes = copy.deepcopy(nodes)
    for n in target_nodes:
        n["position"] = [x * scale for x in n["position"]]
    dst = s.Rig(target_nodes)
    sm, tm = s.resolve(src, config(), "fpp"), s.resolve(dst, config(), "fpp")
    aff = b.role_affines(src, sm, dst, tm, scale)
    return src, dst, sm, tm, aff, b.weight_plan(src, sm, tm, aff), paths


def triangle(path):
    return {"name": "hands", "positions": [[0.01, 0.1, 0.2], [0.02, 0.2, 0.3], [0.03, 0.3, 0.4]],
            "normals": [[0, 0, 1]] * 3, "weights": [[[path, 1]]] * 3,
            "uv0": [[0, 0], [1, 0], [0, 1]], "submeshes": [[0, 1, 2]], "materials": ["fabric"]}


def test_identity_and_scaling_keep_uv_submeshes_and_weights():
    for scale in (1, 1.8):
        src, dst, sm, tm, aff, plan, paths = rigs(scale)
        mesh = triangle(paths["r_hand"])
        out, report = b.transform_mesh(mesh, plan, aff, list(dst.by_path))
        assert out["uv0"] == mesh["uv0"] and out["submeshes"] == mesh["submeshes"] and out["materials"] == ["fabric"]
        for actual, p in zip(out["positions"], mesh["positions"]):
            assert actual == pytest.approx([v * scale for v in p], abs=1e-9)
        assert out["weights"] == mesh["weights"] and report["collapsed"] == []


def test_extra_weights_merge_only_to_real_mapped_ancestor():
    src, dst, sm, tm, aff, plan, paths = rigs()
    nodes = copy.deepcopy(src.nodes)
    parent = paths["r_lower_arm"]
    extra = parent + "/sleeve"
    nodes.append(dict(nodes[0], name="sleeve", path=extra, parent=parent, position=[0, 0, 0]))
    src = s.Rig(nodes)
    sm = s.resolve(src, config(), "fpp")
    plan = b.weight_plan(src, sm, tm, aff)
    mesh = triangle(parent)
    mesh["weights"] = [[[extra, 0.25], [parent, 0.75]]] * 3
    out, report = b.transform_mesh(mesh, plan, aff, list(dst.by_path))
    assert out["weights"] == [[[parent, 1.0]]] * 3
    assert report["collapsed"] == [extra]
    mesh["weights"][0] = [["not_in_the_rig", 1.0]]
    with pytest.raises(b.RebindError, match="没有已映射祖先"):
        b.transform_mesh(mesh, plan, aff, list(dst.by_path))


def test_missing_template_little_finger_follows_ring_without_collapsing_its_spacing():
    src, dst, sm, tm, aff, plan, paths = rigs()
    removed = {p for role, p in paths.items() if "little" in role}
    target = s.Rig([n for n in dst.nodes if n["path"] not in removed])
    target_map = s.resolve(target, config(), "fpp")
    aff = b.role_affines(src, sm, target, target_map, 1)
    plan = b.weight_plan(src, sm, target_map, aff)
    mesh = triangle(paths["r_little1"])
    mesh["positions"] = [rt.add(p, [0, 0, 0.05]) for p in mesh["positions"]]
    out, report = b.transform_mesh(mesh, plan, aff, list(target.by_path))
    for actual, expected in zip(out["positions"], mesh["positions"]):
        assert actual == pytest.approx(expected, abs=1e-9)
    assert out["weights"] == [[[paths["r_ring1"], 1]]] * 3
    rest_plan = b.weight_plan(src, sm, target_map, aff, little="rest")
    resting, _ = b.transform_mesh(mesh, rest_plan, aff, list(target.by_path))
    assert resting["weights"] == [[[paths["r_hand"], 1]]] * 3


def test_arbitrary_local_bone_axes_do_not_change_mesh_warp():
    src, dst, sm, tm, _, _, paths = rigs()
    new = []
    rotations = {}
    for i, n in enumerate(src.nodes):
        p, par = n["path"], n["parent"]
        q = qaxis([1, 2, 3], (i * 67) % 360)
        rotations[p] = q
        pp = rt.sub(src.position[p], src.position[par]) if par else src.position[p]
        new.append(dict(n, position=qrot(qinv(rotations[par]), pp) if par else pp,
                        rotation=qmul(qinv(rotations[par]), q) if par else q))
    arbitrary = s.Rig(new)
    mapping = s.resolve(arbitrary, config(), "fpp")
    aff = b.role_affines(arbitrary, mapping, dst, tm, 1)
    plan = b.weight_plan(arbitrary, mapping, tm, aff)
    mesh = triangle(paths["l_hand"])
    out, _ = b.transform_mesh(mesh, plan, aff, list(dst.by_path))
    for actual, expected in zip(out["positions"], mesh["positions"]):
        assert actual == pytest.approx(expected, abs=1e-9)


def test_normals_use_inverse_transpose_and_not_position_transform():
    src, dst, sm, tm, aff, plan, paths = rigs()
    p = paths["r_hand"]
    aff["r_hand"]["matrix"] = glb.mat_trs([7, 0, 0], [0, 0, 0, 1], [2, 1, 1])
    mesh = triangle(p)
    mesh["normals"] = [[1 / math.sqrt(2), 1 / math.sqrt(2), 0]] * 3
    out, _ = b.transform_mesh(mesh, plan, aff, list(dst.by_path))
    assert out["normals"][0] == pytest.approx([1 / math.sqrt(5), 2 / math.sqrt(5), 0])
    assert out["positions"][0] == pytest.approx([7.02, 0.1, 0.2])


@pytest.mark.parametrize("weights", [[], [["a", float("nan")]], [["a", -1]], [["a", 1]] * 5])
def test_invalid_influences_are_not_truncated_or_replaced(weights):
    src, dst, sm, tm, aff, plan, paths = rigs()
    mesh = triangle(paths["r_hand"])
    mesh["weights"][0] = weights
    with pytest.raises(b.RebindError, match="权重"):
        b.transform_mesh(mesh, plan, aff, list(dst.by_path))


def test_action_rest_is_identity_and_motion_keeps_target_local_lengths():
    src, dst, sm, tm, aff, plan, paths = rigs(1.8)
    drivers = {row["target"]: row["source"] for row in aff.values()}
    world = {p: {"rotation": src.rotation[p], "position": src.position[p]} for p in src.by_path}
    local = b.sample_pose(src, dst, drivers, world, paths["hips"], paths["hips"], 1.8)
    for n in dst.nodes:
        assert abs(rt.dot(local[n["path"]]["rotation"], n["rotation"])) == pytest.approx(1)
    p = paths["r_upper_arm"]
    world[p] = dict(world[p], rotation=qmul(qaxis([0, 0, 1], 30), world[p]["rotation"]))
    world[paths["hips"]] = dict(world[paths["hips"]], position=rt.add(src.position[paths["hips"]], [0.1, 0.2, 0.3]))
    local = b.sample_pose(src, dst, drivers, world, paths["hips"], paths["hips"], 1.8)
    assert local[paths["hips"]]["position"] == pytest.approx(rt.add(dst.by_path[paths["hips"]]["position"], [0.18, 0.36, 0.54]))
    assert all("position" not in v for path, v in local.items() if path != paths["hips"])
