"""任意骨架的语义映射、入口检查与静止姿态报告（不依赖 Blender / UnityPy）。

    python3 -m gfassets.skelmap <model.json> --rig <骨架快照.json> --usage fpp|tpp -o <报告.json> [--preview <图.svg>]

快照 nodes 采用 handskel 的 path / name / parent / position / rotation / scale，Unity 空间。
这里不猜资源包，也不执行作者代码；源素材的 Blender 导入接在后续构建管线。
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import html
import json
import math
import os
import re
import sys

from . import retarget as rt

SDK = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "..", "sdk"))
if SDK not in sys.path:
    sys.path.insert(0, SDK)
from gfmod_sdk import skeleton as declaration

SPEC = declaration.spec()
EPS = SPEC["limits"]["epsilon"]


class MappingError(ValueError):
    pass


def normalized(name):
    """命名空间不影响语义，但原路径保留用于精确绑定。Bip01 / Bip001 视作同一预设。"""
    name = name.rsplit(":", 1)[-1].lower()
    name = re.sub(r"^bip0*\d+[ _]*", "bip", name)
    return re.sub(r"[^a-z0-9]", "", name)


class Rig:
    """校验一次后，内部以完整路径索引；相同短名不靠先后顺序消歧。"""
    def __init__(self, nodes):
        if not isinstance(nodes, list) or not nodes:
            raise MappingError("rig.nodes 必须是非空节点列表")
        self.nodes, self.by_path, self.by_name = [], {}, defaultdict(list)
        for i, node in enumerate(nodes):
            where = "rig.nodes[%d]" % i
            if not isinstance(node, dict) or not all(k in node for k in ("path", "name", "parent", "position", "rotation", "scale")):
                raise MappingError("%s 缺少 path / name / parent / position / rotation / scale" % where)
            path, name, parent = node["path"], node["name"], node["parent"]
            if not isinstance(name, str) or not name or "/" in name or not isinstance(parent, str) \
                    or path != (parent + "/" if parent else "") + name:
                raise MappingError("%s 的 path / name / parent 不一致" % where)
            if path in self.by_path:
                raise MappingError("%s 路径重复: %s" % (where, path))
            for key, size in (("position", 3), ("rotation", 4), ("scale", 3)):
                v = node[key]
                if not isinstance(v, (list, tuple)) or len(v) != size or any(
                        isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) for x in v):
                    raise MappingError("%s.%s 必须是 %d 个有限数" % (where, key, size))
            if rt.length(node["rotation"]) <= EPS or min(abs(v) for v in node["scale"]) <= EPS:
                raise MappingError("%s 的旋转和缩放不可为零" % where)
            n = dict(node, rotation=rt.qnorm(node["rotation"]))
            self.by_path[path] = n
            self.by_name[name].append(path)
        visiting, done = set(), set()

        def visit(path):
            if path in visiting:
                raise MappingError("rig.nodes 层级成环: %s" % path)
            if path in done:
                return
            visiting.add(path)
            n = self.by_path[path]
            if n["parent"]:
                if n["parent"] not in self.by_path:
                    raise MappingError("rig.nodes[%s] 父路径不存在: %s" % (path, n["parent"]))
                visit(n["parent"])
            visiting.remove(path)
            done.add(path)
            self.nodes.append(n)

        for path in self.by_path:
            visit(path)
        self.world = rt.world_matrices(self.nodes)
        self.position = {p: [m[3], m[7], m[11]] for p, m in self.world.items()}
        self.rotation = {}
        for path, m in self.world.items():
            cols = [[m[r * 4 + c] for r in range(3)] for c in range(3)]
            if any(abs(rt.dot(rt.unit(cols[a]), rt.unit(cols[b]))) > 1e-5 for a, b in ((0, 1), (0, 2), (1, 2))):
                raise MappingError("rig.nodes[%s] 世界变换含剪切，需在导入期烘焙" % path)
            n = self.by_path[path]
            self.rotation[path] = rt.qmul(self.rotation[n["parent"]], n["rotation"]) if n["parent"] else n["rotation"]
        # 原版 Toe/Finger 的 Nub 本来就有 (-1,-1,-1)，不能把未驱动的合法末端骨拒收。
        # 保留完整 TRS，转换管线据此烘焙，不从反射矩阵强行提取一个错误四元数。
        self.scaled = [n["path"] for n in self.nodes if any(abs(v - 1) > 1e-5 for v in n["scale"])]

    def find(self, name):
        if name in self.by_path:
            # 根节点路径也是短名；有别的同名节点时仍要求作者使用完整路径消歧。
            if "/" in name or len(self.by_name.get(name, [])) == 1:
                return [name]
        return sorted(self.by_name.get(name, []))

    def ancestor(self, parent, child):
        p = self.by_path[child]["parent"]
        while p:
            if p == parent:
                return True
            p = self.by_path[p]["parent"]
        return False


def _preset_matches(rig, name):
    names = defaultdict(set)
    for n in rig.nodes:
        if n.get("bone", True) and n.get("deform", True):
            names[normalized(n["name"])].add(n["path"])
    return {role: sorted(set().union(*(names[normalized(n)] for n in aliases)))
            for role, aliases in SPEC["presets"][name].items()}


def _generic_name(name):
    name = name.rsplit(":", 1)[-1]
    if name.startswith(("ORG-", "MCH-", "WGT-")):
        return None, None
    name = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name).lower()
    name = re.sub(r"^bip0*\d+", "", name)
    tokens = re.findall(r"[a-z]+|\d+", name)
    tokens = [x for x in tokens if x not in ("def", "j", "bip")]
    side = None
    if tokens and tokens[0] in ("l", "left", "r", "right"):
        side = tokens.pop(0)[0]
    elif tokens and tokens[-1] in ("l", "left", "r", "right"):
        side = tokens.pop()[0]
    return side, "".join(tokens)


def resolve(rig, skeleton, usage, native_map=None):
    """返回完整报告；有 errors 的报告只能供作者修映射，不能交给转换器。"""
    if usage not in ("fpp", "tpp"):
        raise MappingError("usage 必须是 fpp / tpp")
    native_map = {} if native_map is None else native_map
    if not isinstance(native_map, dict) or any(not isinstance(v, str) or not v for v in native_map.values()):
        raise MappingError("文件内 human_bones 必须是 {标准角色: 骨名或路径}")
    unknown = set(native_map) - set(SPEC["roles"])
    if unknown:
        raise MappingError("文件内人形映射有未知角色: %s" % ", ".join(sorted(unknown)))
    matches = {p: _preset_matches(rig, p) for p in SPEC["presets"]}
    preset = skeleton["preset"]
    if preset == "auto":
        names = {normalized(n["name"]) for n in rig.nodes if n.get("bone", True) and n.get("deform", True)}
        scores = {p: (sum(normalized(n) in names for n in SPEC["preset_markers"][p]), sum(bool(v) for v in m.values()))
                  for p, m in matches.items()}
        best = max(scores.values())
        selected = [p for p, score in scores.items() if score == best and score[1] > 0]
    else:
        selected = [preset]
    report = {"format": 1, "usage": usage, "nodes": len(rig.nodes), "bones": sum(n.get("bone", True) for n in rig.nodes), "presets": selected,
              "mapping": {}, "unmapped": [], "errors": [], "notes": [], "arm_lengths": {}, "scale_bake": rig.scaled}
    mapping, errors = report["mapping"], report["errors"]
    explicit_map = declaration.map_for_view(skeleton["map"], usage)
    for role in SPEC["roles"]:
        if role in explicit_map:
            value, origin, confidence = explicit_map[role], "explicit", 1.0
            candidates = rig.find(value) if value is not None else []
            if value is not None and not candidates:
                errors.append("skeleton.map.%s 找不到骨: %s" % (role, value))
        elif role in native_map:
            value, origin, confidence = native_map[role], "native", 1.0
            candidates = rig.find(value)
            if not candidates:
                errors.append("文件内人形映射 %s 找不到骨: %s" % (role, value))
        else:
            candidates = sorted({path for p in selected for path in matches[p].get(role, [])})
            origin, confidence = "preset", 0.98
            if not candidates and preset == "auto":
                origin, confidence = "guess", 0.6
                side = role[:1] if role.startswith(("l_", "r_")) else None
                for n in rig.nodes:
                    if not n.get("bone", True) or not n.get("deform", True):
                        continue
                    ns, body = _generic_name(n["name"])
                    if ns == side and body in SPEC["roles"][role]["aliases"]:
                        candidates.append(n["path"])
        path = candidates[0] if len(candidates) == 1 else None
        entry = {"path": path, "source": origin, "confidence": confidence if path else 0.0, "candidates": candidates}
        mapping[role] = entry
        if len(candidates) > 1:
            errors.append("skeleton.map.%s 有歧义，需指定完整路径: %s" % (role, ", ".join(candidates)))
        if path and origin == "guess":
            errors.append("skeleton.map.%s 仅按通用名字猜到 %s，需在 map 明确确认" % (role, path))
        if usage in SPEC["roles"][role]["required"] and path is None:
            errors.append("skeleton.map.%s 是 %s 必需角色，尚未映射" % (role, usage))
    owners = {}
    for role, entry in mapping.items():
        path = entry["path"]
        if path is None:
            continue
        if path in owners:
            errors.append("skeleton.map.%s 与 %s 重复使用骨 %s" % (role, owners[path], path))
        owners[path] = role
        parent = SPEC["roles"][role]["parent"]
        while parent and mapping[parent]["path"] is None:
            parent = SPEC["roles"][parent]["parent"]
        if parent and not rig.ancestor(mapping[parent]["path"], path):
            errors.append("skeleton.map.%s 不在 %s 的后代链上" % (role, parent))
    for side in ("l", "r"):
        chain = [mapping[side + "_" + part]["path"] for part in ("upper_arm", "lower_arm", "hand")]
        if all(chain):
            lengths = [rt.length(rt.sub(rig.position[b], rig.position[a])) for a, b in zip(chain, chain[1:])]
            report["arm_lengths"][side] = lengths
            if min(lengths) <= EPS:
                errors.append("skeleton.map.%s_arm 主链骨长为 0" % side)
    # 标准快照已经归一到 Unity +Z 朝前；比较肩关节，而不是可能交叉的手腕。
    l, r = mapping["l_upper_arm"]["path"], mapping["r_upper_arm"]["path"]
    if l and r and rig.position[l][0] > rig.position[r][0] + EPS:
        errors.append("skeleton.map 左右上臂与 Unity 空间的 X 方向相反；核对映射或导入朝向")
    report["unmapped"] = sorted(set(rig.by_path) - set(owners))
    return report


def require_valid(report):
    if report["errors"]:
        raise MappingError("骨架映射未通过（%d 处）:\n  %s" % (len(report["errors"]), "\n  ".join(report["errors"])))
    return report


def arm_scale(author, template, override="auto"):
    """使用两侧平均臂长，只返回一个等比缩放；不偷偷独立拉长左 / 右臂。"""
    require_valid(author)
    require_valid(template)
    a = sum(sum(author["arm_lengths"][s]) for s in ("l", "r")) / 2
    t = sum(sum(template["arm_lengths"][s]) for s in ("l", "r")) / 2
    k = t / a if override == "auto" else float(override)
    if not math.isfinite(k) or k <= 0:
        raise MappingError("fpp.scale 必须是有限正数")
    lo, hi = SPEC["limits"]["unit_scale_hint"]
    return {"scale": k, "author_arm_length": a, "template_arm_length": t,
            "unit_check": not lo <= k <= hi, "scaled_arms": {s: [v * k for v in author["arm_lengths"][s]] for s in ("l", "r")}}


def calibrate_arms(author_rig, author_report, template_rig, template_report, scale="auto"):
    """用真实静止关节定轴，不假设作者骨的 X/Y/Z 指向。输出只依赖两个已校验快照。"""
    result = arm_scale(author_report, template_report, scale)
    result["arms"] = {}

    def frames(rig, report, side):
        paths = {k: report["mapping"][side + "_" + k]["path"]
                 for k in ("upper_arm", "lower_arm", "hand", "middle1", "thumb1")}
        p = {k: rig.position[v] for k, v in paths.items()}
        upper = rt.unit(rt.sub(p["lower_arm"], p["upper_arm"]))
        lower = rt.unit(rt.sub(p["hand"], p["lower_arm"]))
        hand = rt.unit(rt.sub(p["middle1"], p["hand"]))
        palm = rt.unit(rt.cross(hand, rt.sub(p["thumb1"], p["hand"])))
        bend = rt.cross(upper, lower)
        # 静止臂完全伸直时没有肘平面，使用可观测的掌面；不是随机世界轴。
        plane = rt.unit(bend) if rt.length(bend) > EPS else palm
        return paths, {"upper_arm": (upper, plane), "lower_arm": (lower, plane), "hand": (hand, palm)}

    for side in ("l", "r"):
        ap, af = frames(author_rig, author_report, side)
        tp, tf = frames(template_rig, template_report, side)
        for part in ("upper_arm", "lower_arm", "hand"):
            ar, tr = author_rig.rotation[ap[part]], template_rig.rotation[tp[part]]
            axis = rt.qrot(rt.qinv(ar), af[part][0])
            normal = rt.qrot(rt.qinv(ar), af[part][1])
            offset = rt.rest_offset(tr, ar, axis, normal, tf[part][0], tf[part][1])
            aligned = rt.qmul(tr, offset)
            direction_error = rt.length(rt.sub(rt.qrot(aligned, axis), tf[part][0]))
            result["arms"][side + "_" + part] = {"path": ap[part], "template_path": tp[part],
                                                    "axis": axis, "normal": normal, "offset": offset,
                                                    "direction_error": direction_error}
    return result


def preview_svg(rig, report):
    """正面 / 侧面正交骨架图；文本与路径转义，不需要浏览器或图形库。"""
    positions = list(rig.position.values())
    bounds = [[min(p[i] for p in positions), max(p[i] for p in positions)] for i in range(3)]
    scale = 480 / max(max(hi - lo for lo, hi in bounds), 1e-6)
    mapped = {e["path"]: role for role, e in report["mapping"].items() if e["path"]}
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="620" viewBox="0 0 1200 620">',
             '<rect width="1200" height="620" fill="#111827"/>']
    for view, axis in enumerate((0, 2)):
        def xy(p):
            return (60 + view * 600 + (p[axis] - bounds[axis][0]) * scale, 560 - (p[1] - bounds[1][0]) * scale)
        parts.append('<text x="%d" y="30" fill="white">%s</text>' % (60 + view * 600, "Front / X-Y" if view == 0 else "Side / Z-Y"))
        for n in rig.nodes:
            p = n["path"]
            x, y = xy(rig.position[p])
            color = "#38bdf8" if p in mapped else "#64748b"
            if n["parent"]:
                px, py = xy(rig.position[n["parent"]])
                parts.append('<line x1="%.2f" y1="%.2f" x2="%.2f" y2="%.2f" stroke="%s"/>' % (px, py, x, y, color))
            label = html.escape(mapped.get(p, n["name"]) + " : " + p)
            parts.append('<circle cx="%.2f" cy="%.2f" r="3" fill="%s"><title>%s</title></circle>' % (x, y, color, label))
            if p in mapped and not re.search(r"\d$", mapped[p]):
                parts.append('<text x="%.2f" y="%.2f" font-size="10" fill="%s">%s</text>' % (x + 5, y - 5, color, html.escape(mapped[p])))
    parts.append('</svg>')
    return "\n".join(parts)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("model")
    p.add_argument("--rig", required=True)
    p.add_argument("--usage", choices=("fpp", "tpp"), required=True)
    p.add_argument("-o", "--out", required=True)
    p.add_argument("--preview")
    p.add_argument("--template", help="FPP 模板骨架快照，额外输出等比缩放与手臂静止偏移")
    args = p.parse_args(argv)
    with open(args.model, encoding="utf-8") as f:
        config = declaration.parse(json.load(f), model_dir=os.path.dirname(os.path.abspath(args.model)))
    if config is None:
        p.error("model.json 没有 skeleton 声明")
    with open(args.rig, encoding="utf-8") as f:
        snapshot = json.load(f)
    rig = Rig(snapshot["nodes"])
    report = resolve(rig, config["skeleton"], args.usage, snapshot.get("human_bones"))
    if args.template:
        if args.usage != "fpp":
            p.error("--template 校准当前只用于 fpp")
        with open(args.template, encoding="utf-8") as f:
            reference = json.load(f)
        tpl = Rig(reference["nodes"])
        report["calibration"] = calibrate_arms(rig, report, tpl, resolve(tpl, {"preset": "biped", "map": {}}, "fpp"), config["fpp"]["scale"])
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.write("\n")
    if args.preview:
        with open(args.preview, "w", encoding="utf-8") as f:
            f.write(preview_svg(rig, report))
    for role, entry in report["mapping"].items():
        print("%s -> %s [%s %.2f]" % (role, entry["path"] or "-", entry["source"], entry["confidence"]))
    print("skeleton bones=%d mapped=%d errors=%d" % (report["bones"], sum(e["path"] is not None for e in report["mapping"].values()), len(report["errors"])))
    for error in report["errors"]:
        print(error, file=sys.stderr)
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
