"""预制体层级 JSON 的组装（纯数据，不依赖 UnityPy，便于测试）。

输入是已经从序列化对象里取出的简单字典：
  transforms: {tid: {"go": gid, "father": tid|None, "children": [tid], "pos": [x,y,z], "rot": [x,y,z,w], "scale": [x,y,z]}}
  gos:        {gid: {"name": str, "active": bool, "layer": int, "tag": int, "components": [cid]}}
  describe:   cid -> dict（组件描述，至少含 "type"）；Transform 本身不在 components 里重复输出。
"""
from __future__ import annotations

from typing import Callable, Dict, List, Optional


def transform_paths(root_tid, transforms: dict, gos: dict) -> Dict[object, str]:
    """root 为根的每个 Transform 的路径（root 名/子/孙...），同名兄弟不加后缀。"""
    out: Dict[object, str] = {}
    stack = [(root_tid, "")]
    seen = set()
    while stack:
        tid, prefix = stack.pop()
        if tid in seen or tid not in transforms:
            continue
        seen.add(tid)
        name = gos[transforms[tid]["go"]]["name"]
        p = prefix + "/" + name if prefix else name
        out[tid] = p
        for c in transforms[tid]["children"]:
            stack.append((c, p))
    return out


def build_node(tid, transforms: dict, gos: dict, describe: Callable, paths: dict, _seen=None) -> dict:
    _seen = _seen if _seen is not None else set()
    _seen.add(tid)
    t = transforms[tid]
    g = gos[t["go"]]
    comps = []
    for cid in g["components"]:
        d = describe(cid)
        if d is not None:
            comps.append(d)
    node = {
        "name": g["name"],
        "path": paths.get(tid, g["name"]),
        "active": bool(g["active"]),
        "layer": g.get("layer", 0),
        "tag": g.get("tag", 0),
        "local": {"position": list(t["pos"]), "rotation": list(t["rot"]), "scale": list(t["scale"])},
        "components": comps,
        "children": [],
    }
    for c in t["children"]:
        if c in transforms and c not in _seen:  # 防环
            node["children"].append(build_node(c, transforms, gos, describe, paths, _seen))
    return node


def build_hierarchy(root_tid, transforms: dict, gos: dict, describe: Callable) -> dict:
    paths = transform_paths(root_tid, transforms, gos)
    return build_node(root_tid, transforms, gos, describe, paths)


def count_nodes(node: dict) -> int:
    return 1 + sum(count_nodes(c) for c in node["children"])


def walk(node: dict):
    yield node
    for c in node["children"]:
        yield from walk(c)


def summarize(node: dict, depth: int = 2, _d: int = 0) -> List[str]:
    """缩略成缩进文本：节点名 [组件类型/脚本类名...]，只展开 depth 层。"""
    comps = []
    for c in node["components"]:
        comps.append(c.get("script", {}).get("class") if c["type"] == "MonoBehaviour" and c.get("script") else c["type"])
    line = "  " * _d + node["name"] + (" [" + ", ".join(str(x) for x in comps) + "]" if comps else "")
    out = [line]
    if _d < depth:
        for ch in node["children"]:
            out.extend(summarize(ch, depth, _d + 1))
    elif node["children"]:
        out.append("  " * (_d + 1) + "... (%d 个子节点)" % sum(count_nodes(c) for c in node["children"]))
    return out


def skeleton_from_prefab(root: dict, bone_paths: List[Optional[str]]) -> dict:
    """从预制体层级里抽出骨架：骨骼节点及其到预制体根的祖先链（保留局部变换），供导出 glb 的节点层级用。

    bone_paths: 渲染器的骨骼路径（与 Transform.path 同写法；None 表示没解析出来）。
    返回 {"nodes": [根节点树], "joints": [与 bone_paths 一一对应的树节点或 None]}；
    树节点 {"name", "position", "rotation", "scale", "children"}（Unity 局部变换，原样）。
    """
    want = {p for p in bone_paths if p}
    joint_of: Dict[str, dict] = {}

    def build(n: dict) -> Optional[dict]:
        kids = [k for k in (build(c) for c in n["children"]) if k is not None]
        hit = n["path"] in want
        if not kids and not hit:
            return None
        loc = n["local"]
        t = {"name": n["name"], "position": list(loc["position"]), "rotation": list(loc["rotation"]),
             "scale": list(loc["scale"]), "children": kids}
        if hit:
            joint_of.setdefault(n["path"], t)
        return t

    top = build(root)
    return {"nodes": [top] if top else [], "joints": [joint_of.get(p) if p else None for p in bone_paths]}
