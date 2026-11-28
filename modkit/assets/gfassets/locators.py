"""定位点（枪口等）：识别、换到网格空间、与各预制体里的目标节点建立换算关系。纯数据，不依赖 UnityPy。

定位点是模板预制体里挂在武器上、既不是骨骼也不是渲染器的小节点（如 `muzzle`）。网格改了形状后它们要跟着挪，
但作者在 Blender 里只看得到网格空间，所以导出时把每个定位点换到网格空间写进 glb（`locator_<名字>` 节点），
打包时再按位移换算回各预制体里目标节点的局部坐标。

约定：矩阵一律行主序 16 元素（见 glb.py），Unity 坐标系。预制体树是 reference/prefabs/*.json 的 root（name/path/local/components/children）。
"""
from __future__ import annotations

import math
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from . import glb

IGNORED_PREFIXES = ("Bip", "hero_")


def is_renderer(comp: dict) -> bool:
    t = comp.get("type") or ""
    return t.endswith("Renderer") or t == "MeshFilter"


class PrefabIndex:
    """预制体树的路径索引。"""

    def __init__(self, root: dict):
        self.root = root
        self.nodes: Dict[str, dict] = {}
        self.parent: Dict[str, Optional[str]] = {}

        def walk(n: dict, parent: Optional[str]):
            self.nodes[n["path"]] = n
            self.parent[n["path"]] = parent
            for c in n["children"]:
                walk(c, n["path"])

        walk(root, None)

    def ancestors(self, path: str) -> List[str]:
        """从父节点到根（不含自身）。"""
        out = []
        p = self.parent.get(path)
        while p is not None:
            out.append(p)
            p = self.parent.get(p)
        return out

    def local_matrix(self, path: str, pose: Optional[dict] = None) -> List[float]:
        loc = dict(self.nodes[path]["local"])
        if pose and path in pose:
            loc.update(pose[path])
        return glb.mat_trs(loc["position"], loc["rotation"], loc["scale"])

    def world_matrix(self, path: str, pose: Optional[dict] = None) -> List[float]:
        chain = [path] + self.ancestors(path)
        m = list(glb.IDENTITY)
        for p in reversed(chain):
            m = glb.mat_mul(m, self.local_matrix(p, pose))
        return m


def _under(path: str, prefix: str) -> bool:
    return path == prefix or path.startswith(prefix + "/")


def find_locator_nodes(ix: PrefabIndex, anchor: str) -> List[str]:
    """锚点（蒙皮网格的根骨骼路径；静态网格取渲染器节点路径）所在武器之下的定位点，只返回顶层的那些。

    搜索范围：预制体根的、含锚点的那个直接子节点之下（锚点本身就是直接子节点时取整个预制体）。
    排除：骨骼、任何渲染器、名字以 Bip / hero_ 开头的节点及它们的子孙，以及这些节点的祖先（纯容器，如 Home）；
    剩下的节点里，只留没有候选祖先的（muzzle 的子节点 FireLight 跟着 muzzle 走）。
    """
    parts = anchor.split("/")
    scope = "/".join(parts[:2]) if len(parts) > 2 else parts[0]
    banned_roots = set()    # 这些节点及其子孙不是定位点
    keep_out = set()        # 这些节点本身不是定位点（它们是容器）
    for p, n in ix.nodes.items():
        if not _under(p, scope):
            continue
        banned = n["name"].startswith(IGNORED_PREFIXES)
        for c in n["components"]:
            if is_renderer(c):
                banned = True
            if c.get("type") == "SkinnedMeshRenderer":
                for b in list(c.get("bones") or []) + [c.get("root_bone")]:
                    if b:
                        banned_roots.add(b)
        if banned:
            banned_roots.add(p)
    for b in banned_roots:
        keep_out.update(a for a in ix.ancestors(b))
    cands = []
    for p in ix.nodes:
        if p == scope or not _under(p, scope):
            continue
        if any(_under(p, b) for b in banned_roots) or p in keep_out:
            continue
        cands.append(p)
    cand_set = set(cands)
    return [p for p in cands if not any(a in cand_set for a in ix.ancestors(p))]


# ---------------------------------------------------------------------- 参考姿态

def reference_pose(ix: PrefabIndex, animator_path: str, clip, t: Optional[float] = None) -> Dict[str, dict]:
    """Animator 所在节点下，clip 在时刻 t（默认 clip 起点）的局部变换：{节点路径: {position/rotation/scale}}。

    曲线路径相对 Avatar 根（不含根自身），这里按“以该路径结尾的、Animator 节点的子孙”匹配，取层级最浅的。
    欧拉曲线与非 Transform 曲线忽略。
    """
    from . import animclip

    t = clip.start_time if t is None else t
    prefix = animator_path + "/"
    below = [p for p in ix.nodes if p.startswith(prefix)]
    depth = lambda p: p.count("/")  # noqa: E731
    pose: Dict[str, dict] = {}
    for c in clip.curves:
        if c.type_id != animclip.TYPE_TRANSFORM or c.path is None or c.kind not in ("position", "rotation", "scale"):
            continue
        hits = [p for p in below if p.endswith("/" + c.path) or p == prefix + c.path]
        if not hits:
            continue
        target = min(hits, key=depth)
        vals = animclip.sample_curve(c, t)
        pose.setdefault(target, {})[c.kind] = list(vals)
    return pose


def find_animator(ix: PrefabIndex, anchor: str) -> Optional[Tuple[str, dict]]:
    """锚点自身或最近的带 Animator 的祖先：(节点路径, Animator 组件字典)。"""
    for p in [anchor] + ix.ancestors(anchor):
        for c in ix.nodes[p]["components"]:
            if c.get("type") == "Animator":
                return p, c
    return None


# ---------------------------------------------------------------------- 矩阵与定位点

def xform_point(m: Sequence[float], p: Sequence[float]) -> Tuple[float, float, float]:
    return (m[0] * p[0] + m[1] * p[1] + m[2] * p[2] + m[3],
            m[4] * p[0] + m[5] * p[1] + m[6] * p[2] + m[7],
            m[8] * p[0] + m[9] * p[1] + m[10] * p[2] + m[11])


def linear3(m: Sequence[float]) -> List[float]:
    return [m[0], m[1], m[2], m[4], m[5], m[6], m[8], m[9], m[10]]


def dist(a: Sequence[float], b: Sequence[float]) -> float:
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def mesh_to_parent(ix: PrefabIndex, parent_path: str, usage: dict, bindposes: Optional[Sequence[Sequence[float]]],
                   bones: Optional[Sequence[str]], pose: Optional[dict]) -> List[float]:
    """网格空间 -> 目标节点的父节点局部空间（4x4）。

    蒙皮：(父节点世界)^-1 × 根骨骼世界 × bindpose[根骨骼]（世界姿态取参考姿态）；
    静态：(父节点世界)^-1 × 渲染器节点世界。
    """
    pw_inv = glb.mat_inv(ix.world_matrix(parent_path, pose))
    if usage.get("root_bone"):
        if not bones or usage["root_bone"] not in bones:
            raise ValueError("根骨骼 %s 不在渲染器的骨骼列表里" % usage["root_bone"])
        bp = bindposes[list(bones).index(usage["root_bone"])]
        return glb.mat_mul(pw_inv, glb.mat_mul(ix.world_matrix(usage["root_bone"], pose), list(bp)))
    return glb.mat_mul(pw_inv, ix.world_matrix(usage["node"], pose))


def compute_mesh_locators(trees: Dict[str, dict], usages: List[dict], bindposes: Optional[Sequence[Sequence[float]]],
                          clip_for: Callable[[dict], Optional[object]], main_prefab: str = "") -> Dict[str, dict]:
    """一张网格的全部定位点。

    trees: 预制体名 -> 预制体树；usages: 用到该网格的渲染器（prefab/node/renderer/bones/root_bone）；
    bindposes: 网格的 bindpose（与 usage["bones"] 同序，静态网格为 None）；
    clip_for(animator 组件字典) -> 待机 Clip 或 None（没有 Animator 或解不出时用静态姿态）。
    返回 {名字: {"origin": [x,y,z] 各目标换算结果的均值, "spread": 目标间最大距离, "targets": [...]}}。
    target = {"node", "local", "matrix"（3x3 行主序：网格空间位移 -> 父节点局部位移）, "mesh_position", "pose": 说明}。
    """
    found: Dict[str, List[dict]] = {}
    seen_nodes = set()
    for u in sorted(usages, key=lambda u: (u["prefab"] != main_prefab, u["prefab"])):
        ix = PrefabIndex(trees[u["prefab"]]) if not isinstance(trees[u["prefab"]], PrefabIndex) else trees[u["prefab"]]
        anchor = u.get("root_bone") or u["node"]
        locs = find_locator_nodes(ix, anchor)
        if not locs:
            continue
        pose, pose_note = None, "静态姿态"
        an = find_animator(ix, anchor)
        if an is not None:
            clip = clip_for(an[1])
            if clip is not None:
                pose = reference_pose(ix, an[0], clip)
                pose_note = "%s 的 %s t=0" % (an[1].get("controller"), clip.name)
        for p in locs:
            if p in seen_nodes:
                continue
            seen_nodes.add(p)
            node = ix.nodes[p]
            parent = ix.parent[p]
            m = mesh_to_parent(ix, parent, u, bindposes, u.get("bones"), pose)
            local = list(node["local"]["position"])
            at_mesh = xform_point(glb.mat_inv(m), local)
            found.setdefault(node["name"], []).append(
                {"node": p, "local": local, "matrix": linear3(m), "mesh_position": list(at_mesh), "pose": pose_note})
    out = {}
    for name, targets in found.items():
        pts = [t["mesh_position"] for t in targets]
        origin = [sum(c) / len(pts) for c in zip(*pts)]
        spread = max(dist(a, b) for a in pts for b in pts)
        out[name] = {"origin": origin, "spread": spread, "targets": targets}
    return out
