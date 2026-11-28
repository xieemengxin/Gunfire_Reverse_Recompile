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
