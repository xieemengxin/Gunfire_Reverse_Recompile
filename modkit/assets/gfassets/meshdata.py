"""网格数据的提取与命名：UnityPy Mesh -> MeshData（Unity 坐标系的纯数据，结构见 glb.py 注释）；网格键分配。"""
from __future__ import annotations

import hashlib
import json
from typing import Dict, List, Optional


def from_unity_mesh(m) -> dict:
    """UnityPy 的 Mesh 对象 -> MeshData。bones 只有 bindpose（名字由调用者按渲染器的骨骼列表补上）。"""
    from UnityPy.helpers.MeshHelper import MeshHandler

    h = MeshHandler(m)
    h.process()
    if not h.m_Vertices:
        raise ValueError("网格没有顶点数据")
    md = {
        "name": m.m_Name,
        "positions": [tuple(map(float, p)) for p in h.m_Vertices],
        "normals": [tuple(map(float, v)) for v in h.m_Normals] if h.m_Normals else None,
        "tangents": [tuple(map(float, v)) for v in h.m_Tangents] if h.m_Tangents else None,
        "uv0": [tuple(map(float, v)) for v in h.m_UV0] if h.m_UV0 else None,
        "uv1": [tuple(map(float, v)) for v in h.m_UV1] if h.m_UV1 else None,
        "colors": [tuple(map(float, v)) for v in h.m_Colors] if h.m_Colors else None,
        "bone_indices": None, "bone_weights": None, "bones": [],
    }
    n = len(md["positions"])
    for key in ("normals", "tangents", "uv0", "uv1", "colors"):
        if md[key] is not None and len(md[key]) != n:
            raise ValueError("%s 数量 %d 与顶点数 %d 不一致" % (key, len(md[key]), n))
    bind = list(getattr(m, "m_BindPose", None) or [])
    if h.m_BoneWeights and h.m_BoneIndices and bind:
        md["bone_indices"] = [tuple(int(i) for i in v) for v in h.m_BoneIndices]
        md["bone_weights"] = [tuple(float(w) for w in v) for v in h.m_BoneWeights]
        md["bones"] = [{"name": None, "bindpose": [float(getattr(b, "e%d%d" % (r, c))) for r in range(4) for c in range(4)]}
                       for b in bind]
    md["submeshes"] = [[i for tri in sm for i in tri] for sm in h.get_triangles()]
    return md


def digest(md: dict) -> str:
    """网格内容的哈希（不含骨骼名字）：用来判断两个网格对象是不是同一个东西。"""
    core = {k: md.get(k) for k in ("positions", "normals", "tangents", "uv0", "uv1", "colors",
                                    "bone_indices", "bone_weights", "submeshes")}
    core["bindposes"] = [b["bindpose"] for b in md.get("bones", [])]
    return hashlib.sha1(json.dumps(core, separators=(",", ":")).encode("utf-8")).hexdigest()


def assign_mesh_keys(entries: List[dict]) -> Dict[object, str]:
    """给同名的不同网格分配键。

    entries（按发现顺序）：{"id", "name", "skinned": bool, "in_main": bool（被主预制体用到）, "prefabs": [用到它的预制体名...]}
    同名里排第一的（蒙皮的优先，其次被主预制体用到的，再其次先发现的）键就是网格名；
    其余的键为 "<网格名>@<预制体名>"（预制体名取字典序最小的一个；仍冲突时再加 "~2"、"~3"）。
    """
    by_name: Dict[str, List[dict]] = {}
    for e in entries:
        by_name.setdefault(e["name"], []).append(e)
    out: Dict[object, str] = {}
    used = set()
    for name, group in by_name.items():
        ranked = sorted(enumerate(group), key=lambda t: (not t[1]["skinned"], not t[1]["in_main"], t[0]))
        for rank, (_, e) in enumerate(ranked):
            if rank == 0:
                key = name
            else:
                pf = sorted(e["prefabs"])[0] if e["prefabs"] else "mesh"
                key = "%s@%s" % (name, pf)
                n = 2
                while key in used:
                    key = "%s@%s~%d" % (name, pf, n)
                    n += 1
            used.add(key)
            out[e["id"]] = key
    return out
