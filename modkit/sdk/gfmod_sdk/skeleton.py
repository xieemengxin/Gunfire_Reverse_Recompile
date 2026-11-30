"""模型源文件的骨架声明。只做入口校验，不把源素材或猜名规则写进 client.json。

角色 / 预设 / 缺省值只读 data/skeleton_spec.json；离线工具直接复用本模块。
"""
import json
import math
import os
from functools import lru_cache


class SkeletonError(ValueError):
    pass


@lru_cache(maxsize=1)
def spec():
    with open(os.path.join(os.path.dirname(__file__), "data", "skeleton_spec.json"), encoding="utf-8") as f:
        return json.load(f)


def _object(value, keys, where):
    if not isinstance(value, dict):
        raise SkeletonError("%s 必须是对象" % where)
    unknown = sorted(set(value) - set(keys))
    if unknown:
        raise SkeletonError("%s 有不认识的字段: %s" % (where, ", ".join(unknown)))


def _number(value, where, positive=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise SkeletonError("%s 必须是有限数" % where)
    if (positive and value <= 0) or (not positive and value < 0):
        raise SkeletonError("%s 必须%s" % (where, "大于 0" if positive else "不小于 0"))
    return float(value)


def _enum(value, values, where):
    if value not in values:
        raise SkeletonError("%s 必须是 %s" % (where, " / ".join(values)))
    return value


def _vector(value, where):
    if not isinstance(value, list) or len(value) != 3 or any(
            isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) for x in value):
        raise SkeletonError("%s 必须是 3 个有限数的数组" % where)
    return [float(x) for x in value]


def source_path(source, where, model_dir=None):
    if not isinstance(source, str) or not source or "\\" in source or source.startswith("/") or ":" in source \
            or any(p in ("", ".", "..") for p in source.split("/")):
        raise SkeletonError("%s 必须是模型目录内的相对文件路径（使用 /）" % where)
    if model_dir is not None:
        base = os.path.realpath(model_dir)
        full = os.path.realpath(os.path.join(base, source))
        if os.path.commonpath((base, full)) != base:
            raise SkeletonError("%s 指向模型目录外" % where)
        if not os.path.isfile(full):
            raise SkeletonError("%s 文件不存在: %s" % (where, source))
    return source


def _bone_path(path, where):
    if path is not None and (not isinstance(path, str) or not path or "\\" in path
                             or any(p in ("", ".", "..") for p in path.split("/"))):
        raise SkeletonError("%s 必须是骨名、骨架内路径或 null" % where)


def map_for_view(mapping, view):
    """一张角色映射表可给 FPP / TPP 指定不同源骨；没指定该视图时仍走该视图的自动映射。"""
    return {role: value[view] if isinstance(value, dict) else value for role, value in mapping.items()
            if not isinstance(value, dict) or view in value}


def parse(doc, where="model.json", model_dir=None):
    """解析三个新增源声明段；不写 skeleton 时返回 None。model_dir 给出时核对源文件边界与存在性。

    模式能否构建由调用方的已交付管线决定；解析成功不代表已转换出资源包。
    """
    if not isinstance(doc, dict):
        raise SkeletonError("%s 必须是 JSON 对象" % where)
    if "skeleton" not in doc:
        if "fpp" in doc or "tpp" in doc:
            raise SkeletonError("%s 的 fpp / tpp 需要 skeleton 声明" % where)
        return None
    s = doc["skeleton"]
    sw = where + ".skeleton"
    _object(s, ("source", "preset", "map", "extra_bones"), sw)
    source = source_path(s.get("source"), sw + ".source", model_dir)
    preset = _enum(s.get("preset", "auto"), ["auto"] + list(spec()["presets"]), sw + ".preset")
    mapping = s.get("map", {})
    _object(mapping, spec()["roles"], sw + ".map")
    for role, path in mapping.items():
        rw = sw + ".map." + role
        if isinstance(path, dict):
            _object(path, spec()["views"], rw)
            if not path:
                raise SkeletonError("%s 至少指定一个 fpp / tpp 值" % rw)
            for view, value in path.items():
                _bone_path(value, rw + "." + view)
        else:
            _bone_path(path, rw)
    extra = s.get("extra_bones", {"*": "static"})
    if not isinstance(extra, dict) or not all(isinstance(k, str) and k for k in extra):
        raise SkeletonError("%s.extra_bones 必须是 {骨名模式: static / anim}" % sw)
    for pattern, mode in extra.items():
        _enum(mode, spec()["extra_modes"], sw + ".extra_bones." + pattern)
    out = {"skeleton": {"source": source, "preset": preset, "map": dict(mapping), "extra_bones": dict(extra)}}
    f = doc.get("fpp", {})
    fw = where + ".fpp"
    _object(f, ("mode", "scale", "ik", "little", "offsets", "retarget_states", "source", "build"), fw)
    scale = f.get("scale", spec()["fpp"]["scale"])
    if scale != "auto":
        scale = _number(scale, fw + ".scale", positive=True)
    ik = f.get("ik", {})
    _object(ik, ("stretch",), fw + ".ik")
    offsets = f.get("offsets", {})
    _object(offsets, ("L", "R"), fw + ".offsets")
    of = {}
    for side in ("L", "R"):
        v = offsets.get(side, {})
        ow = fw + ".offsets." + side
        _object(v, ("pos", "rot"), ow)
        of[side] = {k: _vector(v.get(k, [0, 0, 0]), ow + "." + k) for k in ("pos", "rot")}
    states = f.get("retarget_states", [])
    if not isinstance(states, list) or not all(isinstance(x, str) and x for x in states) or len(set(states)) != len(states):
        raise SkeletonError("%s.retarget_states 必须是不重复的非空状态名列表" % fw)
    out["fpp"] = {"mode": _enum(f.get("mode", "template"), spec()["modes"], fw + ".mode"), "scale": scale,
                  "ik": {"stretch": _number(ik.get("stretch", spec()["fpp"]["stretch"]), fw + ".ik.stretch")},
                  "little": _enum(f.get("little", spec()["fpp"]["little"]), spec()["fpp"]["little_modes"], fw + ".little"),
                  "offsets": of, "retarget_states": list(states)}
    t = doc.get("tpp", {})
    tw = where + ".tpp"
    _object(t, ("mode", "template", "sockets", "feet", "source", "build"), tw)
    out["tpp"] = {"mode": _enum(t.get("mode", "template"), spec()["modes"], tw + ".mode"),
                  "template": _enum(t.get("template", "110"), ("110",), tw + ".template"),
                  "sockets": _enum(t.get("sockets", "auto"), ("auto",), tw + ".sockets"),
                  "feet": _enum(t.get("feet", "none"), ("none", "plant"), tw + ".feet")}
    for view in ("fpp", "tpp"):
        for field in ("source", "build"):
            if field in doc.get(view, {}):
                out[view][field] = source_path(doc[view][field], where + "." + view + "." + field, model_dir)
    return out
