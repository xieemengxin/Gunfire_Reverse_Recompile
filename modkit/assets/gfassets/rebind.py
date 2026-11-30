"""构建期改绑：语义关节框架决定网格变形，输出只引用模板骨；不依赖 Blender / UnityPy。

目标骨架、源骨架都采用 skelmap.Rig。源模型的名字、骨轴与骨数不参与模板权重下标的猜测。
"""
from __future__ import annotations

from collections import defaultdict
import math

from . import glb, retarget as rt, skelmap
from .rigmath import matrix_quaternion


class RebindError(ValueError):
    pass


def _path(report, role):
    return report["mapping"][role]["path"]


def _parent_role(report, role):
    p = skelmap.SPEC["roles"][role]["parent"]
    while p and not _path(report, p):
        p = skelmap.SPEC["roles"][p]["parent"]
    return p


def _segment(rig, report, role):
    definition = skelmap.SPEC["roles"][role]
    # 扭转骨可位于段中或段末；骨向取它所属的主段，不拿“扭转点到腕”的余长当段长。
    p = _path(report, definition.get("anchor", role))
    for child in definition["aim"]:
        cp = _path(report, child)
        if cp and rt.length(rt.sub(rig.position[cp], rig.position[p])) > skelmap.EPS:
            return rt.sub(rig.position[cp], rig.position[p])
    # 末端没有语义子关节时，保留上一节的方向 / 尺度；不把导入器为了保骨生成的 1mm tail 当成手指长度。
    parent = _parent_role(report, role)
    if parent:
        delta = rt.sub(rig.position[p], rig.position[_path(report, parent)])
        if rt.length(delta) > skelmap.EPS:
            return delta
    raise RebindError("skeleton.map.%s 没有可确定骨向的相邻关节" % role)


def _frame(rig, report, role):
    """第一轴是骨向，第二轴来自掌面或统一模型朝向；矩阵三列为正交右手基。"""
    axis = rt.unit(_segment(rig, report, role))
    if role.startswith(("l_", "r_")) and any(x in role for x in ("arm", "shoulder", "hand", "thumb", "index", "middle", "ring", "little")):
        side = role[:1]
        hand, middle, thumb = [_path(report, side + "_" + k) for k in ("hand", "middle1", "thumb1")]
        if hand and middle and thumb:
            forward = rt.unit(rt.sub(rig.position[middle], rig.position[hand]))
            palm = rt.unit(rt.cross(forward, rt.sub(rig.position[thumb], rig.position[hand])))
            candidates = [palm, forward]
        else:
            # TPP 不要求手指；这时使用已声明的 +Z 朝前 / +Y 朝上模型坐标，不猜作者骨局部轴。
            candidates = [[0, 0, 1], [0, 1, 0]]
    else:
        candidates = [[0, 0, 1], [0, 1, 0], [1, 0, 0]]
    normal = max(candidates, key=lambda v: rt.length(rt.cross(axis, v)))
    second = rt.unit(rt.sub(normal, rt.mul(axis, rt.dot(axis, normal))))
    third = rt.unit(rt.cross(axis, second))
    return [axis[0], second[0], third[0], 0, axis[1], second[1], third[1], 0,
            axis[2], second[2], third[2], 0, 0, 0, 0, 1]


def _at(frame, position, scales=(1, 1, 1)):
    m = list(frame)
    for row in range(3):
        for col in range(3):
            m[row * 4 + col] *= scales[col]
        m[row * 4 + 3] = position[row]
    return m


def rotation_drivers(source, source_map, template, template_map, little=None):
    """同一份语义双轴校准供 TPP 曲线编译和 FPP 运行时配置使用。"""
    result = {}
    for role in skelmap.SPEC["roles"]:
        sp, tr = _path(source_map, role), role
        if little == "ring" and "_little" in role and not _path(template_map, role):
            tr = role.replace("_little", "_ring")
        tp = _path(template_map, tr)
        if sp and tp:
            a = glb.mat_mul(_frame(template, template_map, tr), glb.mat_inv(_frame(source, source_map, role)))
            aligned = rt.qmul(matrix_quaternion(a), source.rotation[sp])
            result[sp] = {"template": tp, "rotation": rt.qmul(rt.qinv(template.rotation[tp]), aligned), "role": role}
    return result


def role_affines(source, source_map, target, target_map, thickness_scale):
    """源语义骨 -> 模板语义骨的仿射变形；轴向匹配段长，横向仅做统一等比缩放。"""
    result = {}
    for role in skelmap.SPEC["roles"]:
        sp, tp = _path(source_map, role), _path(target_map, role)
        if not sp or not tp:
            continue
        sl, tl = rt.length(_segment(source, source_map, role)), rt.length(_segment(target, target_map, role))
        sf, tf = _frame(source, source_map, role), _frame(target, target_map, role)
        a = glb.mat_mul(_at(tf, target.position[tp], (tl / sl, thickness_scale, thickness_scale)),
                        glb.mat_inv(_at(sf, source.position[sp])))
        result[role] = {"source": sp, "target": tp, "matrix": a}
    return result


def weight_plan(source, source_map, target_map, affines, little=None):
    """未映射骨只沿真实父链合并；没有映射祖先时报错，不塞一个骨盆缺省值。"""
    mapped = {v["source"]: role for role, v in affines.items()}
    little_mode = skelmap.SPEC["fpp"]["little"] if little is None else little
    special = {}
    for side in ("l", "r"):
        for i in (1, 2, 3):
            little_role, ring = side + "_little%d" % i, side + "_ring%d" % i
            if _path(source_map, little_role) and not _path(target_map, little_role) and ring in affines:
                # 小指保留相对无名指的横向间距；不能把每根小指直接平移到无名指关节而挤成一根。
                special[_path(source_map, little_role)] = side + "_hand" if little_mode == "rest" else ring
    plan = {}
    for node in source.nodes:
        p = node["path"]
        ancestor = p
        while ancestor and ancestor not in mapped and ancestor not in special:
            ancestor = source.by_path[ancestor]["parent"]
        if ancestor:
            role = special.get(ancestor, mapped.get(ancestor))
            plan[p] = {"role": role, "target": affines[role]["target"], "ancestor": ancestor}
    return plan


def proportioned_template(source, source_map, template, template_map):
    """TPP 保留作者的关节段长，使用模板层级 / 静止骨轴 / 骨向，不按骨盆高度整体放大模板。

    原版模板上下身比例不等同真人；只按髋高放大会把真人输入的胸 / 肩 / 头放大到三米多。
    映射关节按最近的映射祖先量长度；非映射挂点按所属段长缩放，Prop 的朝向仍由模板旋转给出。
    """
    root = template.find("Bip001")
    if len(root) != 1:
        raise RebindError("模板缺少唯一 Bip001 重心根")
    root = root[0]
    hips = _path(source_map, "hips")
    role_of = {_path(template_map, role): role for role in skelmap.SPEC["roles"]
               if _path(template_map, role) and _path(source_map, role)}
    def height(rig, mapping):
        return rig.position[_path(mapping, "hips")][1] - min(rig.position[_path(mapping, side + "_toes")][1] for side in ("l", "r"))
    leg_scale = height(source, source_map) / height(template, template_map)
    if leg_scale <= 0:
        raise RebindError("tpp.source 的骨盆必须高于脚趾；核对导入朝向 / 单位 / 映射")
    positions = {}
    for node in template.nodes:
        p, parent = node["path"], node["parent"]
        if p == root:
            positions[p] = list(source.position[hips])
        elif p in role_of:
            role = role_of[p]
            ancestor = parent
            while ancestor and ancestor != root and ancestor not in role_of:
                ancestor = template.by_path[ancestor]["parent"]
            if not ancestor:
                raise RebindError("模板语义骨 %s 没有映射祖先" % role)
            owner = role_of[ancestor] if ancestor != root else "hips"
            target_delta = rt.sub(template.position[p], template.position[ancestor])
            source_delta = rt.sub(source.position[_path(source_map, role)], source.position[_path(source_map, owner)])
            if rt.length(target_delta) <= skelmap.EPS:
                positions[p] = list(positions[ancestor])
            else:
                positions[p] = rt.add(positions[ancestor], rt.mul(rt.unit(target_delta), rt.length(source_delta)))
        elif parent:
            ancestor = parent
            while ancestor and ancestor != root and ancestor not in role_of:
                ancestor = template.by_path[ancestor]["parent"]
            scale = leg_scale if ancestor == root or not ancestor else (
                rt.length(_segment(source, source_map, role_of[ancestor])) / rt.length(_segment(template, template_map, role_of[ancestor])))
            positions[p] = rt.add(positions[parent], rt.mul(rt.sub(template.position[p], template.position[parent]), scale))
        else:
            positions[p] = list(template.position[p])
    nodes = []
    for node in template.nodes:
        p, parent = node["path"], node["parent"]
        if parent:
            delta = rt.sub(positions[p], positions[parent])
            inverse = glb.mat_inv(template.world[parent])
            local = [sum(inverse[r * 4 + c] * delta[c] for c in range(3)) for r in range(3)]
        else:
            local = positions[p]
        nodes.append(dict(node, position=local))
    return nodes


def transform_mesh(mesh, plan, affines, target_paths):
    """顶点 / 法线 / 权重一起转换，UV 与材质子网格原样保留；入口拒收 >4 个实际影响。"""
    index = {p: i for i, p in enumerate(target_paths)}
    positions, normals, weights = [], [], []
    used, collapsed = set(), set()
    normal_matrices = {r: glb.mat_inv(a["matrix"]) for r, a in affines.items()}
    if len(mesh["positions"]) != len(mesh["normals"]) or len(mesh["positions"]) != len(mesh["weights"]):
        raise RebindError("mesh %s 的位置 / 法线 / 权重数量不一致" % mesh["name"])
    for vi, (v, n, influences) in enumerate(zip(mesh["positions"], mesh["normals"], mesh["weights"])):
        if any(not math.isfinite(w) or w < 0 for _, w in influences):
            raise RebindError("mesh %s 顶点 %d 的权重必须是有限非负数" % (mesh["name"], vi))
        active = [(p, float(w)) for p, w in influences if w > 0]
        if not active or len(active) > 4:
            raise RebindError("mesh %s 顶点 %d 必须有 1–4 个有限正权重" % (mesh["name"], vi))
        total = sum(w for _, w in active)
        pos, normal, merged = [0.0] * 3, [0.0] * 3, defaultdict(float)
        for path, weight in active:
            if path not in plan:
                raise RebindError("mesh %s 顶点 %d 的骨 %s 没有已映射祖先" % (mesh["name"], vi, path))
            item = plan[path]
            role, tp = item["role"], item["target"]
            if tp not in index:
                raise RebindError("mesh %s 的目标骨 %s 不在该渲染器骨表里" % (mesh["name"], tp))
            matrix = affines[role]["matrix"]
            pv = glb.mat_apply_point(matrix, v)
            inv = normal_matrices[role]
            nv = rt.unit([sum(inv[c * 4 + r] * n[c] for c in range(3)) for r in range(3)])
            w = weight / total
            pos, normal = rt.add(pos, rt.mul(pv, w)), rt.add(normal, rt.mul(nv, w))
            merged[tp] += w
            used.add(tp)
            if path != item["ancestor"]:
                collapsed.add(path)
        positions.append(pos)
        normals.append(rt.unit(normal))
        weights.append([[p, w] for p, w in sorted(merged.items(), key=lambda item: (-item[1], index[item[0]]))])
    result = dict(mesh, positions=positions, normals=normals, weights=weights)
    return result, {"used": sorted(used), "collapsed": sorted(collapsed), "vertices": len(positions)}


def retarget_rotations(source, target, drivers, source_world):
    """作者动作转到模板骨轴；未驱动节点取静止局部姿态，关节位置 / 缩放保持模板值。"""
    rotations = {}
    for node in target.nodes:
        p = node["path"]
        if p in drivers:
            sp = drivers[p]
            desired = rt.qmul(rt.qmul(source_world[sp]["rotation"], rt.qinv(source.rotation[sp])), target.rotation[p])
            parent_rot = rotations[node["parent"]] if node["parent"] else [0, 0, 0, 1]
            local = rt.qnorm(rt.qmul(rt.qinv(parent_rot), desired))
        else:
            local = node["rotation"]
        rotations[p] = rt.qmul(rotations[node["parent"]], local) if node["parent"] else local
    return {p: {"rotation": rt.qnorm(rt.qmul(rt.qinv(rotations[target.by_path[p]["parent"]]), q))
                if target.by_path[p]["parent"] else q} for p, q in rotations.items()}


def sample_pose(source, target, drivers, source_world, root, hips, scale):
    """只给重心根搬位移，其余关节不搬源骨长 / 缩放。root/hips 由语义编译结果显式传入。"""
    local = retarget_rotations(source, target, drivers, source_world)
    delta = rt.mul(rt.sub(source_world[hips]["position"], source.position[hips]), scale)
    parent = target.by_path[root]["parent"]
    delta = rt.qrot(rt.qinv(target.rotation[parent]), delta) if parent else delta
    local[root]["position"] = rt.add(target.by_path[root]["position"], delta)
    return local
