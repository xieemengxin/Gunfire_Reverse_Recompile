"""TPP 保留作者骨架：模板姿态 -> 作者局部曲线；生成挂点、权重路径与离线核对契约。

只用纯几何。游戏按名查找的落点是构建期生成的空节点，不把作者的蒙皮骨改成游戏 ID。
"""
from __future__ import annotations

import copy
import math

from . import glb, handskel, rebind, retarget as rt, skelmap
from .rigmath import matrix_quaternion, decompose_trs


def world_rotations(rig, local):
    out = {}
    for n in rig.nodes:
        p, par = n["path"], n["parent"]
        q = local.get(p, {}).get("rotation", n["rotation"])
        out[p] = rt.qmul(out[par], q) if par else q
    return out


def blend_rotation(a, b, k):
    if rt.dot(a, b) < 0:
        b = [-x for x in b]
    return rt.qnorm([x * (1 - k) + y * k for x, y in zip(a, b)])


class Profile:
    def __init__(self, source, source_map, template, template_map, ground):
        self.source, self.sm, self.template, self.tm, self.ground = source, source_map, template, template_map, ground
        self.spec = skelmap.SPEC["tpp"]
        self.offsets = {}
        self.clip_reports = {}
        for role in skelmap.SPEC["roles"]:
            sp, tp = source_map["mapping"][role]["path"], template_map["mapping"][role]["path"]
            if sp and tp:
                a = glb.mat_mul(rebind._frame(template, template_map, role), glb.mat_inv(rebind._frame(source, source_map, role)))
                aligned = rt.qmul(matrix_quaternion(a), source.rotation[sp])
                self.offsets[sp] = {"template": tp, "rotation": rt.qmul(rt.qinv(template.rotation[tp]), aligned), "role": role}
        self.hips = self.path("hips")
        def height(rig, mapping):
            return rig.position[mapping["mapping"]["hips"]["path"]][1] - min(rig.position[mapping["mapping"][s + "_toes"]["path"]][1] for s in ("l", "r"))
        self.leg_scale = height(source, source_map) / height(template, template_map)
        if self.leg_scale <= 0:
            raise ValueError("tpp.source 骨盆必须高于脚趾")
        self.root = self.spec["root"]
        self.rename, self.names = {}, {}
        self.nodes = [{"name": self.root, "path": self.root, "parent": "", "position": [0, 0, 0], "rotation": [0, 0, 0, 1], "scale": [1, 1, 1], "bone": False}]
        for n in source.nodes:
            name = self.spec["namespace"] + n["name"]
            parent = self.rename[n["parent"]] if n["parent"] else self.root
            path = parent + "/" + name
            self.rename[n["path"]], self.names[n["path"]] = path, name
            self.nodes.append(dict(n, name=name, path=path, parent=parent))
        _, reference_world, reference_rot = self.author_pose(template.world, template.rotation)
        self.sockets = []
        for name, spec in self.spec["sockets"].items():
            parent_old = self.path(spec["role"])
            parent = self.root if spec["kind"] == "ground" else self.rename[parent_old]
            tp = template.find(name)
            if len(tp) != 1:
                raise ValueError("模板挂点不唯一: " + name)
            scale = self.hand_scale(spec["role"]) if spec["kind"] == "grip" else 1.0
            if spec["kind"] == "grip":
                target_hand = template_map["mapping"][spec["role"]]["path"]
                offset = rt.mul(rt.sub(template.position[tp[0]], template.position[target_hand]), scale)
                position = rt.qrot(rt.qinv(reference_rot[parent_old]), offset)
            elif spec["kind"] == "ground":
                hp = self.source.position[self.hips]
                position = [hp[0], ground, hp[2]]
            else:
                position = [0, 0, 0]
            rotation = template.rotation[tp[0]] if spec["kind"] == "ground" else rt.qmul(rt.qinv(reference_rot[parent_old]), template.rotation[tp[0]])
            path = parent + "/" + name
            node = {"name": name, "path": path, "parent": parent, "position": position, "rotation": rotation, "scale": [1, 1, 1], "bone": False}
            self.nodes.append(node)
            self.sockets.append(dict(node, role=spec["role"], kind=spec["kind"], template=tp[0], scale=scale))

    def path(self, role):
        return self.sm["mapping"][role]["path"]

    def hand_scale(self, role):
        side = role[:1]
        if not self.path(side + "_middle1"):
            return 1.0  # 没有指根就没有掌长证据，使用模板挂点偏移，不把前臂当手掌放大。
        return rt.length(rebind._segment(self.source, self.sm, role)) / rt.length(rebind._segment(self.template, self.tm, role))

    def author_pose(self, template_world, template_rot):
        local, world, rotation = {}, {}, {}
        target_hips = self.tm["mapping"]["hips"]["path"]
        hm = template_world[target_hips]
        delta = rt.mul(rt.sub([hm[3], hm[7], hm[11]], self.template.position[target_hips]), self.leg_scale)
        hip_target = rt.add(self.source.position[self.hips], delta)
        for n in self.source.nodes:
            p, par = n["path"], n["parent"]
            parent_matrix = world[par] if par else glb.IDENTITY
            parent_rot = rotation[par] if par else [0, 0, 0, 1]
            q = n["rotation"]
            if p in self.offsets:
                driver = self.offsets[p]
                desired = rt.qmul(template_rot[driver["template"]], driver["rotation"])
                q = rt.qnorm(rt.qmul(rt.qinv(parent_rot), desired))
            pos = glb.mat_apply_point(glb.mat_inv(parent_matrix), hip_target) if p == self.hips else n["position"]
            local[p] = {"position": pos, "rotation": q, "scale": n["scale"]}
            world[p] = glb.mat_mul(parent_matrix, glb.mat_trs(pos, q, n["scale"]))
            rotation[p] = rt.qmul(parent_rot, q)
        return local, world, rotation

    def evaluate(self, template_local, feet="none"):
        self.ik_errors = []
        tw = handskel.world_matrices(self.template.nodes, template_local)
        tr = world_rotations(self.template, template_local)
        local, world, rotation = self.author_pose(tw, tr)
        if feet == "plant":
            local, world, rotation = self.plant(local, world, rotation, tw, tr)
        out = {self.rename[p]: local[p] for p in self.offsets}
        for socket in self.sockets:
            role, kind, tp = socket["role"], socket["kind"], socket["template"]
            parent_old = self.path(role)
            pm = world[parent_old]
            if kind == "ground":
                hm = world[self.hips]
                pos = [hm[3], self.ground, hm[11]]
                q = tr[tp]
            else:
                pos = [0, 0, 0]
                if kind == "grip":
                    hand = tw[self.tm["mapping"][role]["path"]]
                    desired = rt.add([pm[3], pm[7], pm[11]], rt.mul(rt.sub([tw[tp][3], tw[tp][7], tw[tp][11]], [hand[3], hand[7], hand[11]]), socket["scale"]))
                    pos = glb.mat_apply_point(glb.mat_inv(pm), desired)
                q = rt.qmul(rt.qinv(rotation[parent_old]), tr[tp])
            out[socket["path"]] = {"position": pos, "rotation": q, "scale": [1, 1, 1]}
        return out

    def plant(self, local, world, rotation, tw, tr):
        """两段腿 IK：目标取模板脚踝相对静止的轨迹，不改变骨长 / 缩放。"""
        for side in ("l", "r"):
            roles = [side + "_" + name for name in ("upper_leg", "lower_leg", "foot")]
            sp = [self.path(r) for r in roles]
            tp = [self.tm["mapping"][r]["path"] for r in roles]
            pos = lambda m: [m[3], m[7], m[11]]
            th = self.tm["mapping"]["hips"]["path"]
            # 作者与模板的静止腿形差必须随骨盆转，不能作为世界常量：否则结算转身会把腿撑开。
            correction = rt.sub(rt.sub(self.source.position[sp[2]], self.source.position[self.hips]),
                                rt.mul(rt.sub(self.template.position[tp[2]], self.template.position[th]), self.leg_scale))
            hip_delta = rt.qmul(tr[th], rt.qinv(self.template.rotation[th]))
            goal = rt.add(pos(world[self.hips]), rt.add(rt.mul(rt.sub(pos(tw[tp[2]]), pos(tw[th])), self.leg_scale),
                                                      rt.qrot(hip_delta, correction)))
            a = rt.length(rt.sub(self.source.position[sp[1]], self.source.position[sp[0]]))
            b = rt.length(rt.sub(self.source.position[sp[2]], self.source.position[sp[1]]))
            upper = rt.sub(self.template.position[tp[1]], self.template.position[tp[0]])
            lower = rt.sub(self.template.position[tp[2]], self.template.position[tp[1]])
            plane = rt.cross(upper, lower)
            if rt.length(plane) <= skelmap.EPS:
                plane = rt.cross(upper, [0, 0, 1])
            pole = rt.qrot(rt.qmul(tr[tp[0]], rt.qinv(self.template.rotation[tp[0]])), rt.unit(plane))
            current_plane = rt.cross(rt.sub(pos(tw[tp[1]]), pos(tw[tp[0]])), rt.sub(pos(tw[tp[2]]), pos(tw[tp[1]])))
            if rt.length(current_plane) > skelmap.EPS:
                pole = rt.unit(current_plane)
            foot_rotation = rotation[sp[2]]
            solved = rt.two_bone(pos(world[sp[0]]), goal, a, b, pole, upper)
            for p, target in ((sp[0], solved["elbow"]), (sp[1], solved["wrist"])):
                child = sp[1] if p == sp[0] else sp[2]
                current = rt.sub(pos(world[child]), pos(world[p]))
                direction = rt.sub(target, pos(world[p]))
                desired = rt.qmul(rt.between(current, direction, pole), rotation[p])
                parent = self.source.by_path[p]["parent"]
                parent_rot = rotation[parent] if parent else [0, 0, 0, 1]
                local[p]["rotation"] = rt.qmul(rt.qinv(parent_rot), desired)
                world = handskel.world_matrices(self.source.nodes, local)
                rotation = world_rotations(self.source, local)
            parent = self.source.by_path[sp[2]]["parent"]
            local[sp[2]]["rotation"] = rt.qmul(rt.qinv(rotation[parent]), foot_rotation)
            world = handskel.world_matrices(self.source.nodes, local)
            rotation = world_rotations(self.source, local)
            self.ik_errors.append(rt.length(rt.sub(pos(world[sp[2]]), goal)))
        return local, world, rotation

    def data(self, snapshot):
        meshes = []
        for m in snapshot["meshes"]:
            if not (len(m["positions"]) == len(m["normals"]) == len(m["uv0"]) == len(m["weights"])):
                raise ValueError("网格 %s 的位置 / 法线 / UV / 权重数量不一致" % m["name"])
            weights = []
            for i, row in enumerate(m["weights"]):
                if not row or any(not math.isfinite(w) or w < 0 or p not in self.rename for p, w in row):
                    raise ValueError("网格 %s 顶点 %d 的骨 / 权重无效" % (m["name"], i))
                active = [(p, w) for p, w in row if w > 0]
                if not active or len(active) > 4:
                    raise ValueError("网格 %s 顶点 %d 需要 1–4 个正权重" % (m["name"], i))
                total = sum(w for _, w in active)
                weights.append([[self.rename[p], w / total] for p, w in active])
            meshes.append(dict(copy.deepcopy(m), weights=weights))
        source_height = max(v[1] for m in meshes for v in m["positions"]) - self.ground
        contract = {"format": 1, "mode": "retarget", "author_nodes": self.nodes[1:1 + len(self.source.nodes)], "center": self.spec["center"],
                    "sockets": [{k: s[k] for k in ("name", "parent", "position", "rotation")} for s in self.sockets]}
        return {"format": 1, "fps": 30, "nodes": self.nodes, "meshes": meshes, "materials": copy.deepcopy(snapshot["materials"]),
                "actions": {}, "height": source_height, "motion_root": self.rename[self.hips], "contract": contract,
                "preserve_skeleton": True, "source_bones": len(self.source.nodes)}

    def compile_clip(self, clip, feet="none"):
        from . import animclip, herobody_anim
        count = max(1, round(clip.length * 30))
        template_samples = []
        for i in range(count + 1):
            local = handskel.sample_locals(clip, clip.start_time + min(i / 30, clip.length))
            template_samples.append({n["path"]: {k: local.get(n["path"], {}).get(k, n[k]) for k in ("position", "rotation", "scale")} for n in self.template.nodes})
        closed = bool(int(clip.settings.get("m_LoopTime", 0)))
        if closed:
            # 原版 110 部分循环本来有 24–30° 接缝；只修自动借用的模板，不替作者覆盖动作降低检查。
            span = min(count, max(1, round(.1 * 30)))
            for i in range(count - span + 1, count + 1):
                k = (i - count + span) / span
                k = k * k * (3 - 2 * k)
                for p, row in template_samples[i].items():
                    first = template_samples[0][p]
                    for field in ("position", "scale"):
                        row[field] = [a * (1 - k) + b * k for a, b in zip(row[field], first[field])]
                    row["rotation"] = blend_rotation(row["rotation"], first["rotation"], k)
        samples, ik_errors = [], []
        for local in template_samples:
            pose = self.evaluate(local, feet)
            samples.append({p: v["position"] + v["rotation"] for p, v in pose.items()})
            ik_errors.extend(self.ik_errors)
        result = herobody_anim.clip_from_samples(clip.name, 30, samples)
        result.settings = dict(clip.settings)
        result.wrap_mode = clip.wrap_mode
        self.clip_reports[clip.name] = {"loop_closed": closed, "feet": feet,
                                       "ik_samples": len(ik_errors), "ik_unreachable": sum(v > 1e-4 for v in ik_errors),
                                       "ik_max_error": max(ik_errors, default=0)}
        return result

    def author_actions(self, actions):
        from . import herobody_anim
        result = {}
        for name, action in actions.items():
            frames = []
            for row in action["frames"]:
                matrices = {p: v["matrix"] if "matrix" in v else glb.mat_trs(v["position"], v["rotation"], v["scale"]) for p, v in row.items()}
                frame = {}
                for n in self.source.nodes:
                    p, parent = n["path"], n["parent"]
                    matrix = glb.mat_mul(glb.mat_inv(matrices[parent]), matrices[p]) if parent else matrices[p]
                    try:
                        local = decompose_trs(matrix)
                    except ValueError as e:
                        raise ValueError("源动作 %s 骨 %s: %s" % (name, p, e)) from e
                    frame[self.rename[p]] = local["position"] + local["rotation"] + local["scale"]
                frames.append(frame)
            result[name] = (herobody_anim.clip_from_samples(name, action["fps"], frames), "source:" + name)
        return result


def prepare(snapshot, template_nodes, config):
    source, template = skelmap.Rig(snapshot["nodes"]), skelmap.Rig(template_nodes)
    sm = skelmap.require_valid(skelmap.resolve(source, config["skeleton"], "tpp", snapshot.get("human_bones")))
    tm = skelmap.require_valid(skelmap.resolve(template, {"preset": "biped", "map": {}}, "tpp"))
    ground = min(v[1] for m in snapshot["meshes"] for v in m["positions"])
    profile = Profile(source, sm, template, tm, ground)
    data = profile.data(snapshot)
    report = {"view": "tpp", "mode": "retarget", "source_bones": sm["bones"], "target_bones": sm["bones"],
              "generated_nodes": len(data["nodes"]) - len(source.nodes), "mapping": sm, "extra_bones_preserved": True,
              "leg_scale": profile.leg_scale, "height": data["height"]}
    return data, report, profile
