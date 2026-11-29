"""AnimationClip（Unity 2018.4，Generic）曲线解码，以及导出为 Unity 可导入的 .anim（YAML）。

运行时 clip 的曲线数据在 m_MuscleClip.m_Clip 里分三段，曲线编号依次排列：
  streamed（按时间帧存的三次多项式系数）-> dense（等间隔采样）-> constant（常量）
编号与 m_ClipBindingConstant.genericBindings 对应：每条绑定占若干个编号
（Transform 的位置/缩放/欧拉 3 个，旋转四元数 4 个，其余属性 1 个）。

streamed 段的帧格式（uint32 小端数组）::

    float time, uint n, n * { uint curveIndex, float a, b, c, d }

一个关键帧对应一段三次多项式 v(dt) = a*dt^3 + b*dt^2 + c*dt + d，dt 为距该帧的时间；
d 是该帧的值，c 是出切线。下一帧的入切线 = 本段多项式在段末的导数。
第一帧时间是 -FLT_MAX，是"起点之前"的占位帧（系数全 0，值同第一个真实关键帧）。
切线为无穷表示阶梯（stepped）。

路径：绑定里只有路径的 crc32；本模块用候选路径表（Avatar 的 m_TOS、预制体层级）反查。
Generic 的路径相对 Avatar 根（如 Home），不含根自身。
"""
from __future__ import annotations

import math
import os
import re
import struct
import zlib
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Tuple

ATTR_POSITION, ATTR_ROTATION, ATTR_SCALE, ATTR_EULER = 1, 2, 3, 4
TYPE_TRANSFORM = 4
INF = float("inf")
NEG_FLT_MAX = -3.4028234663852886e38

_TRANSFORM_DIMS = {ATTR_POSITION: 3, ATTR_ROTATION: 4, ATTR_SCALE: 3, ATTR_EULER: 3}
_KIND = {ATTR_POSITION: "position", ATTR_ROTATION: "rotation", ATTR_SCALE: "scale", ATTR_EULER: "euler"}


def path_hash(path: str) -> int:
    return zlib.crc32(path.encode("utf-8")) & 0xFFFFFFFF


# 非 Transform 曲线的属性名也是 crc32；只认这里列出的常见名字。
KNOWN_FLOAT_ATTRS = ["m_Enabled", "m_IsActive", "m_Intensity", "m_Range", "m_Color.r", "m_Color.g", "m_Color.b",
                     "m_Color.a", "field of view", "m_LocalPosition.x", "m_LocalPosition.y", "m_LocalPosition.z",
                     "m_LocalScale.x", "m_LocalScale.y", "m_LocalScale.z"]


# ---------------------------------------------------------------- 数据结构
@dataclass
class Key:
    time: float
    value: float
    in_slope: float = 0.0
    out_slope: float = 0.0


@dataclass
class Curve:
    """一条绑定。comps 是各分量的关键帧列表（旋转 4 个 xyzw，位置/缩放/欧拉 3 个 xyz，其余 1 个）。"""
    path_hash: int
    attribute: int
    type_id: int = TYPE_TRANSFORM
    custom_type: int = 0
    comps: List[List[Key]] = field(default_factory=list)
    path: Optional[str] = None           # 反查到的路径
    source: str = "streamed"             # streamed / dense / constant（只用于诊断）

    @property
    def kind(self) -> str:
        if self.type_id == TYPE_TRANSFORM:
            return _KIND.get(self.attribute, "unknown")
        return "float"

    @property
    def binding(self) -> Tuple[int, int, int]:
        return (self.path_hash, self.attribute, self.type_id)


@dataclass
class Clip:
    name: str = ""
    legacy: bool = False
    sample_rate: float = 30.0
    wrap_mode: int = 0
    start_time: float = 0.0
    stop_time: float = 0.0
    settings: Dict[str, float] = field(default_factory=dict)  # m_AnimationClipSettings 里的其余项
    has_generic_root_transform: bool = False
    has_motion_float_curves: bool = False
    events: List[dict] = field(default_factory=list)
    curves: List[Curve] = field(default_factory=list)
    unsupported: List[str] = field(default_factory=list)      # PPtr 曲线等没导出的东西

    @property
    def length(self) -> float:
        return self.stop_time - self.start_time

    def bindings(self) -> set:
        return {c.binding for c in self.curves}


# ---------------------------------------------------------------- 曲线求值
def _hermite(k0: Key, k1: Key, t: float) -> float:
    dt = k1.time - k0.time
    if dt <= 0:
        return k1.value
    m0, m1 = k0.out_slope, k1.in_slope
    if not (math.isfinite(m0) and math.isfinite(m1)):
        return k0.value  # 阶梯
    s = (t - k0.time) / dt
    s2, s3 = s * s, s * s * s
    return ((2 * s3 - 3 * s2 + 1) * k0.value + (s3 - 2 * s2 + s) * m0 * dt
            + (-2 * s3 + 3 * s2) * k1.value + (s3 - s2) * m1 * dt)


def _hermite_slope(k0: Key, k1: Key, t: float) -> float:
    dt = k1.time - k0.time
    m0, m1 = k0.out_slope, k1.in_slope
    if dt <= 0 or not (math.isfinite(m0) and math.isfinite(m1)):
        return INF if not (math.isfinite(m0) and math.isfinite(m1)) else 0.0
    s = (t - k0.time) / dt
    s2 = s * s
    d = ((6 * s2 - 6 * s) * k0.value + (3 * s2 - 4 * s + 1) * m0 * dt
         + (-6 * s2 + 6 * s) * k1.value + (3 * s2 - 2 * s) * m1 * dt)
    return d / dt


def eval_keys(keys: List[Key], t: float) -> float:
    """首尾之外取端点值（Unity 的 Constant 外推）。"""
    if not keys:
        return 0.0
    if t <= keys[0].time:
        return keys[0].value
    if t >= keys[-1].time:
        return keys[-1].value
    lo, hi = 0, len(keys) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if keys[mid].time <= t:
            lo = mid
        else:
            hi = mid
    return _hermite(keys[lo], keys[hi], t)


def eval_keys_with_slopes(keys: List[Key], t: float) -> Tuple[float, float, float]:
    """(值, 入切线, 出切线)；t 在关键帧上取该帧自己的，在段内取曲线在该点的导数（把段一分为二形状不变）。"""
    for k in keys:
        if abs(k.time - t) < 1e-9:
            return k.value, k.in_slope, k.out_slope
    if t < keys[0].time or t > keys[-1].time:
        return eval_keys(keys, t), 0.0, 0.0
    lo = max(i for i, k in enumerate(keys) if k.time <= t and i < len(keys) - 1)
    k0, k1 = keys[lo], keys[lo + 1]
    v = _hermite(k0, k1, t)
    sl = _hermite_slope(k0, k1, t)
    return v, sl, sl


def sample_curve(c: Curve, t: float) -> List[float]:
    return [eval_keys(k, t) for k in c.comps]


def sample_clip(clip: Clip, t: float) -> Dict[Tuple[int, int, int], List[float]]:
    return {c.binding: sample_curve(c, t) for c in clip.curves}


# ---------------------------------------------------------------- 解码
def _f32(u: int) -> float:
    return struct.unpack("<f", struct.pack("<I", u & 0xFFFFFFFF))[0]


def _slot_dims(b: dict) -> int:
    if b.get("typeID") == TYPE_TRANSFORM:
        return _TRANSFORM_DIMS.get(b.get("attribute"), 1)
    return 1


def decode_streamed(data: List[int], curve_count: int, start_time: float = 0.0) -> Dict[int, List[Key]]:
    """返回 曲线编号 -> 关键帧。"""
    per: Dict[int, List[Tuple[float, float, float, float, float]]] = {}
    i, n_words = 0, len(data)
    while i + 1 < n_words:
        time = _f32(data[i])
        n = data[i + 1]
        i += 2
        for _ in range(n):
            idx = data[i]
            a, b, c, d = (_f32(x) for x in data[i + 1:i + 5])
            i += 5
            per.setdefault(idx, []).append((time, a, b, c, d))
    out: Dict[int, List[Key]] = {}
    for idx, frames in per.items():
        if len(frames) > 1 and frames[0][0] <= NEG_FLT_MAX / 2:
            first = frames[0]
            rest = frames[1:]
            # 占位帧：下一帧在起点之后才开始的话，用占位帧的值在起点处补一个关键帧
            frames = rest if rest[0][0] <= start_time else [(start_time,) + first[1:]] + rest
        elif frames[0][0] <= NEG_FLT_MAX / 2:
            frames = [(start_time,) + frames[0][1:]]
        keys: List[Key] = []
        for j, (t, a, b, c, d) in enumerate(frames):
            k = Key(t, d, 0.0, c)
            if j > 0:
                pt, pa, pb, pc, _ = frames[j - 1]
                dx = t - pt
                if not all(math.isfinite(x) for x in (pa, pb, pc)):
                    k.in_slope = INF
                    keys[-1].out_slope = INF
                else:
                    k.in_slope = 3 * pa * dx * dx + 2 * pb * dx + pc
            elif not math.isfinite(c):
                k.in_slope = INF
            keys.append(k)
        # 第一个关键帧的入切线没有意义，取出切线（Unity 里编辑器也是这样显示）
        if keys and keys[0].in_slope == 0.0:
            keys[0].in_slope = keys[0].out_slope if math.isfinite(keys[0].out_slope) else 0.0
        out[idx] = keys
    return out


def decode_clip(tree: dict) -> Clip:
    """tree = AnimationClip 的 typetree（UnityPy 的 read_typetree()）。"""
    mc = tree["m_MuscleClip"]
    clip = Clip(name=tree.get("m_Name", ""), legacy=bool(tree.get("m_Legacy")),
                sample_rate=float(tree.get("m_SampleRate", 30.0)), wrap_mode=int(tree.get("m_WrapMode", 0)),
                start_time=float(mc.get("m_StartTime", 0.0)), stop_time=float(mc.get("m_StopTime", 0.0)),
                has_generic_root_transform=bool(tree.get("m_HasGenericRootTransform")),
                has_motion_float_curves=bool(tree.get("m_HasMotionFloatCurves")))
    for k in ("m_OrientationOffsetY", "m_Level", "m_CycleOffset", "m_LoopTime", "m_LoopBlend",
              "m_LoopBlendOrientation", "m_LoopBlendPositionY", "m_LoopBlendPositionXZ",
              "m_KeepOriginalOrientation", "m_KeepOriginalPositionY", "m_KeepOriginalPositionXZ",
              "m_HeightFromFeet", "m_Mirror"):
        if k in mc:
            clip.settings[k] = float(mc[k]) if isinstance(mc[k], float) else int(mc[k])
    for ev in tree.get("m_Events", []) or []:
        clip.events.append({"time": ev.get("time", 0.0), "functionName": ev.get("functionName", ""),
                            "data": ev.get("data", ""), "floatParameter": ev.get("floatParameter", 0.0),
                            "intParameter": ev.get("intParameter", 0), "messageOptions": ev.get("messageOptions", 0)})

    data = mc["m_Clip"]["data"]
    st, dn, cn = data["m_StreamedClip"], data["m_DenseClip"], data["m_ConstantClip"]
    n_stream = int(st["curveCount"])
    n_dense = int(dn["m_CurveCount"])
    const_vals = list(cn["data"])
    streamed = decode_streamed(list(st["data"]), n_stream, clip.start_time)

    dense: Dict[int, List[Key]] = {}
    if n_dense:
        frames = int(dn["m_FrameCount"])
        rate = float(dn["m_SampleRate"]) or clip.sample_rate
        begin = float(dn["m_BeginTime"])
        arr = list(dn["m_SampleArray"])
        for j in range(n_dense):
            vals = [arr[f * n_dense + j] for f in range(frames)]
            times = [begin + f / rate for f in range(frames)]
            keys = [Key(t, v) for t, v in zip(times, vals)]
            for f, k in enumerate(keys):  # 线性插值：相邻两帧斜率
                if f > 0:
                    k.in_slope = (k.value - keys[f - 1].value) / (k.time - keys[f - 1].time)
                if f + 1 < len(keys):
                    k.out_slope = (keys[f + 1].value - k.value) / (keys[f + 1].time - k.time)
            if keys and len(keys) > 1:
                keys[0].in_slope = keys[0].out_slope
            dense[j] = keys

    bindings = tree["m_ClipBindingConstant"]["genericBindings"]
    total = sum(_slot_dims(b) for b in bindings)
    if total != n_stream + n_dense + len(const_vals):
        raise ValueError("绑定占用的曲线数 %d 与三段曲线数 %d+%d+%d 不一致" % (total, n_stream, n_dense, len(const_vals)))

    idx = 0
    t0 = clip.start_time
    for b in bindings:
        dims = _slot_dims(b)
        comps: List[List[Key]] = []
        sources = set()
        for d in range(dims):
            i = idx + d
            if i < n_stream:
                comps.append(streamed.get(i) or [Key(t0, 0.0)])
                sources.add("streamed")
            elif i < n_stream + n_dense:
                comps.append(dense[i - n_stream])
                sources.add("dense")
            else:
                comps.append([Key(t0, float(const_vals[i - n_stream - n_dense]))])
                sources.add("constant")
        idx += dims
        c = Curve(path_hash=int(b["path"]) & 0xFFFFFFFF, attribute=int(b["attribute"]), type_id=int(b.get("typeID", 0)),
                  custom_type=int(b.get("customType", 0)), comps=comps, source="+".join(sorted(sources)))
        if b.get("isPPtrCurve"):
            clip.unsupported.append("pptr:%08x" % c.path_hash)
            continue
        clip.curves.append(c)
    if tree.get("m_PPtrCurves"):
        clip.unsupported.append("pptr_curves:%d" % len(tree["m_PPtrCurves"]))
    return clip


def load_clips(bundle_path: str) -> Dict[str, Clip]:
    """读资源包里所有 AnimationClip（名字 -> Clip；重名时后者加 #path_id 后缀）。"""
    from .bundle import open_bundle

    env = open_bundle(bundle_path)
    out: Dict[str, Clip] = {}
    for o in env.objects:
        if o.type.name != "AnimationClip":
            continue
        clip = decode_clip(o.read_typetree())
        name = clip.name if clip.name not in out else "%s#%d" % (clip.name, o.path_id)
        out[name] = clip
    return out


# ---------------------------------------------------------------- 路径反查
def candidate_paths_from_tree(root: dict) -> List[str]:
    """预制体层级树（export 里的 reference/prefabs/*.json 的 root）-> 所有节点相对各祖先的路径后缀。"""
    out = set()

    def walk(n: dict):
        p = n.get("path") or n.get("name") or ""
        parts = p.split("/")
        for i in range(len(parts)):
            out.add("/".join(parts[i:]))
        for ch in n.get("children", []):
            walk(ch)

    walk(root)
    return sorted(out)


def resolve_paths(clip: Clip, candidates: Iterable[str], tos: Optional[Dict[int, str]] = None) -> List[int]:
    """给每条曲线填 path（先 Avatar 的 m_TOS，再候选路径）；返回没反查到的路径哈希（去重）。"""
    table: Dict[int, str] = {}
    for p in candidates:
        table.setdefault(path_hash(p), p)
    table[0] = ""
    if tos:
        table.update({int(h) & 0xFFFFFFFF: p for h, p in tos.items()})
    missing: List[int] = []
    for c in clip.curves:
        if c.path_hash in table:
            c.path = table[c.path_hash]
        elif c.path_hash not in missing:
            missing.append(c.path_hash)
    return missing


def float_attribute_name(h: int) -> Optional[str]:
    for n in KNOWN_FLOAT_ATTRS:
        if path_hash(n) == h:
            return n
    return None


# ---------------------------------------------------------------- 比较（回环验证用）
def compare_clips(a: Clip, b: Clip, fps: float = 60.0, ignore_hashes: Iterable[int] = ()) -> dict:
    """绑定集合与按 fps 采样的各分量最大误差。ignore_hashes：两边都不参与比较的路径哈希（如反查不到、没导出的）。"""
    ig = set(ignore_hashes)
    a = Clip(**{**a.__dict__, "curves": [c for c in a.curves if c.path_hash not in ig]})
    b = Clip(**{**b.__dict__, "curves": [c for c in b.curves if c.path_hash not in ig]})
    ba, bb = a.bindings(), b.bindings()
    res = {"bindings_a": len(ba), "bindings_b": len(bb), "same_bindings": ba == bb,
           "only_a": sorted(ba - bb), "only_b": sorted(bb - ba), "samples": 0, "values": 0, "max_err": 0.0,
           "worst": None}
    length = max(a.length, b.length)
    n = int(math.ceil(length * fps - 1e-6)) + 1
    times = [min(i / fps, length) + a.start_time for i in range(n)]
    cb = {c.binding: c for c in b.curves}
    ca = [c for c in a.curves if c.binding in cb]
    for t in times:
        res["samples"] += 1
        for c in ca:
            va, vb = sample_curve(c, t), sample_curve(cb[c.binding], t)
            for i, (x, y) in enumerate(zip(va, vb)):
                res["values"] += 1
                e = abs(x - y)
                if e > res["max_err"]:
                    res["max_err"] = e
                    res["worst"] = (c.binding, i, t, x, y)
    return res


# ---------------------------------------------------------------- .anim 写出
def fmt(x: float) -> str:
    """Unity YAML 风格的浮点：无穷用 Infinity，其余取能无损还原 float32 的最短表示。"""
    if x != x:
        return "NaN"
    if x == INF:
        return "Infinity"
    if x == -INF:
        return "-Infinity"
    if x == 0:
        return "-0" if math.copysign(1, x) < 0 else "0"
    target = struct.unpack("<f", struct.pack("<f", x))[0]
    for prec in range(6, 10):
        s = "%.*g" % (prec, target)
        if struct.unpack("<f", struct.pack("<f", float(s)))[0] == target:
            return s
    return "%.9g" % target


def yaml_str(s: str) -> str:
    """Unity 风格的字符串标量：普通 ASCII 原样写；含非 ASCII、首尾空白或 YAML 特殊字符时用双引号 + \\uXXXX。"""
    plain = re.fullmatch(r"[A-Za-z0-9_()+.,\-][A-Za-z0-9_()+.,\- /]*[A-Za-z0-9_()+.,\-/]|[A-Za-z0-9_()+.,\-]", s) is not None
    if plain and not re.fullmatch(r"[-+.]?[0-9.]+(e[-+]?[0-9]+)?|true|false|null|yes|no|on|off|~", s, re.I):
        return s
    if s == "":
        return ""
    out = []
    for ch in s:
        o = ord(ch)
        if ch == '"' or ch == "\\":
            out.append("\\" + ch)
        elif 0x20 <= o < 0x7F:
            out.append(ch)
        elif o <= 0xFFFF:
            out.append("\\u%04X" % o)
        else:
            o -= 0x10000
            out.append("\\u%04X\\u%04X" % (0xD800 + (o >> 10), 0xDC00 + (o & 0x3FF)))
    return '"' + "".join(out) + '"'


_AXES = "xyzw"
_W = "0.33333334"


def _union_times(comps: List[List[Key]]) -> List[float]:
    ts: List[float] = []
    for keys in comps:
        for k in keys:
            if not any(abs(k.time - t) < 1e-7 for t in ts):
                ts.append(k.time)
    return sorted(ts)


def _vec(vals: List[float]) -> str:
    return "{" + ", ".join("%s: %s" % (_AXES[i], fmt(v)) for i, v in enumerate(vals)) + "}"


def _vec_const(n: int, v: str) -> str:
    return "{" + ", ".join("%s: %s" % (_AXES[i], v) for i in range(n)) + "}"


def _curve_vec_yaml(c: Curve, ind: str) -> List[str]:
    n = len(c.comps)
    times = _union_times(c.comps)
    L = [ind + "- curve:", ind + "    serializedVersion: 2", ind + "    m_Curve:"]
    for t in times:
        trip = [eval_keys_with_slopes(k, t) for k in c.comps]
        L += [ind + "    - serializedVersion: 3",
              ind + "      time: " + fmt(t),
              ind + "      value: " + _vec([x[0] for x in trip]),
              ind + "      inSlope: " + _vec([x[1] for x in trip]),
              ind + "      outSlope: " + _vec([x[2] for x in trip]),
              ind + "      tangentMode: 0",
              ind + "      weightedMode: 0",
              ind + "      inWeight: " + _vec_const(n, _W),
              ind + "      outWeight: " + _vec_const(n, _W)]
    L += [ind + "    m_PreInfinity: 2", ind + "    m_PostInfinity: 2", ind + "    m_RotationOrder: 4",
          ind + "  path: " + yaml_str(c.path or "")]
    return L


def _curve_float_yaml(c: Curve, attr: str, ind: str) -> List[str]:
    L = [ind + "- curve:", ind + "    serializedVersion: 2", ind + "    m_Curve:"]
    for k in c.comps[0]:
        L += [ind + "    - serializedVersion: 3",
              ind + "      time: " + fmt(k.time), ind + "      value: " + fmt(k.value),
              ind + "      inSlope: " + fmt(k.in_slope), ind + "      outSlope: " + fmt(k.out_slope),
              ind + "      tangentMode: 0", ind + "      weightedMode: 0",
              ind + "      inWeight: " + _W, ind + "      outWeight: " + _W]
    L += [ind + "    m_PreInfinity: 2", ind + "    m_PostInfinity: 2", ind + "    m_RotationOrder: 4",
          ind + "  attribute: " + yaml_str(attr), ind + "  path: " + yaml_str(c.path or ""),
          ind + "  classID: %d" % c.type_id, ind + "  script: {fileID: 0}"]
    return L


_SETTINGS_ORDER = ["m_OrientationOffsetY", "m_Level", "m_CycleOffset"]
_SETTINGS_FLAGS = ["m_LoopTime", "m_LoopBlend", "m_LoopBlendOrientation", "m_LoopBlendPositionY",
                   "m_LoopBlendPositionXZ", "m_KeepOriginalOrientation", "m_KeepOriginalPositionY",
                   "m_KeepOriginalPositionXZ", "m_HeightFromFeet", "m_Mirror"]


def write_anim(clip: Clip, name: Optional[str] = None) -> Tuple[str, List[str]]:
    """clip -> (.anim 的 YAML 文本, 没能写出的曲线说明)。路径没反查到的曲线写不出来（Unity 的 .anim 只存字符串路径）。"""
    skipped: List[str] = []
    pos, rot, scl, eul, flt = [], [], [], [], []
    for c in clip.curves:
        if c.path is None:
            skipped.append("路径哈希 %08x 无法反查（属性 %d）" % (c.path_hash, c.attribute))
            continue
        if c.type_id == TYPE_TRANSFORM and c.attribute == ATTR_ROTATION:
            rot.append(c)
        elif c.type_id == TYPE_TRANSFORM and c.attribute == ATTR_POSITION:
            pos.append(c)
        elif c.type_id == TYPE_TRANSFORM and c.attribute == ATTR_SCALE:
            scl.append(c)
        elif c.type_id == TYPE_TRANSFORM and c.attribute == ATTR_EULER:
            eul.append(c)
        elif c.type_id != TYPE_TRANSFORM and float_attribute_name(c.attribute):
            flt.append(c)
        else:
            skipped.append("无法还原属性名：路径 %r 类型 %d 属性哈希 %08x" % (c.path, c.type_id, c.attribute))

    L = ["%YAML 1.1", "%TAG !u! tag:unity3d.com,2011:", "--- !u!74 &7400000", "AnimationClip:",
         "  m_ObjectHideFlags: 0", "  m_CorrespondingSourceObject: {fileID: 0}", "  m_PrefabInstance: {fileID: 0}",
         "  m_PrefabAsset: {fileID: 0}", "  m_Name: " + yaml_str(name or clip.name), "  serializedVersion: 6",
         "  m_Legacy: 0", "  m_Compressed: 0", "  m_UseHighQualityCurve: 1"]

    def section(key: str, items: List[Curve], fn):
        if not items:
            L.append("  %s: []" % key)
            return
        L.append("  %s:" % key)
        for c in items:
            L.extend(fn(c))

    section("m_RotationCurves", rot, lambda c: _curve_vec_yaml(c, "  "))
    L.append("  m_CompressedRotationCurves: []")
    section("m_EulerCurves", eul, lambda c: _curve_vec_yaml(c, "  "))
    section("m_PositionCurves", pos, lambda c: _curve_vec_yaml(c, "  "))
    section("m_ScaleCurves", scl, lambda c: _curve_vec_yaml(c, "  "))
    section("m_FloatCurves", flt, lambda c: _curve_float_yaml(c, float_attribute_name(c.attribute), "  "))
    L += ["  m_PPtrCurves: []", "  m_SampleRate: " + fmt(clip.sample_rate), "  m_WrapMode: %d" % clip.wrap_mode,
          "  m_Bounds:", "    m_Center: {x: 0, y: 0, z: 0}", "    m_Extent: {x: 0, y: 0, z: 0}",
          "  m_ClipBindingConstant:", "    genericBindings: []", "    pptrCurveMapping: []",
          "  m_AnimationClipSettings:", "    serializedVersion: 2", "    m_AdditiveReferencePoseClip: {fileID: 0}",
          "    m_AdditiveReferencePoseTime: 0", "    m_StartTime: " + fmt(clip.start_time),
          "    m_StopTime: " + fmt(clip.stop_time)]
    for k in _SETTINGS_ORDER:
        L.append("    %s: %s" % (k, fmt(float(clip.settings.get(k, 0)))))
    L.append("    m_HasAdditiveReferencePose: 0")
    for k in _SETTINGS_FLAGS:
        L.append("    %s: %d" % (k, int(clip.settings.get(k, 0))))
    L += ["  m_EditorCurves: []", "  m_EulerEditorCurves: []",
          "  m_HasGenericRootTransform: %d" % int(clip.has_generic_root_transform),
          "  m_HasMotionFloatCurves: %d" % int(clip.has_motion_float_curves)]
    if clip.events:
        L.append("  m_Events:")
        for ev in clip.events:
            L += ["  - time: " + fmt(ev["time"]), "    functionName: " + str(ev["functionName"]),
                  "    data: " + str(ev["data"]), "    objectReferenceParameter: {fileID: 0}",
                  "    floatParameter: " + fmt(ev["floatParameter"]), "    intParameter: %d" % ev["intParameter"],
                  "    messageOptions: %d" % ev["messageOptions"]]
    else:
        L.append("  m_Events: []")
    return "\n".join(L) + "\n", skipped


# ---------------------------------------------------------------- .anim（YAML）读入
_VEC_RE = re.compile(r"([xyzw]):\s*([^,}\s]+)")
_SECTIONS = {"m_RotationCurves": ATTR_ROTATION, "m_EulerCurves": ATTR_EULER, "m_PositionCurves": ATTR_POSITION,
             "m_ScaleCurves": ATTR_SCALE}
_VEC_DIMS = {ATTR_ROTATION: 4, ATTR_EULER: 3, ATTR_POSITION: 3, ATTR_SCALE: 3}


def _num(s: str) -> float:
    s = s.strip()
    if s.lower() in ("infinity", "inf"):
        return INF
    if s.lower() in ("-infinity", "-inf"):
        return -INF
    return float(s)


def _vec_of(s: str, n: int) -> List[float]:
    d = {k: _num(v) for k, v in _VEC_RE.findall(s)}
    return [d.get(_AXES[i], 0.0) for i in range(n)]


def _yaml_unquote(s: str) -> str:
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] == '"':
        body = s[1:-1]
        out, i = [], 0
        while i < len(body):
            ch = body[i]
            if ch == "\\" and i + 1 < len(body):
                nx = body[i + 1]
                if nx == "u" and i + 5 < len(body):
                    out.append(chr(int(body[i + 2:i + 6], 16)))
                    i += 6
                    continue
                out.append(nx)
                i += 2
                continue
            out.append(ch)
            i += 1
        return "".join(out)
    if len(s) >= 2 and s[0] == s[-1] == "'":
        return s[1:-1].replace("''", "'")
    return s


def read_anim(text: str) -> Clip:
    """Unity 2018.4 的 .anim（YAML 文本：write_anim 写的、或 Unity 编辑器保存的）-> Clip。

    读 m_RotationCurves / m_EulerCurves / m_PositionCurves / m_ScaleCurves（向量曲线）与 m_FloatCurves（属性名按
    KNOWN_FLOAT_ATTRS 反查哈希），以及采样率、起止时间、m_AnimationClipSettings 的标志。路径直接是字符串（.anim 里存的就是路径）。
    m_EditorCurves（编辑器的分量曲线，与上面重复）、m_PPtrCurves 与事件不读。
    """
    clip = Clip(legacy=False)
    lines = text.splitlines()
    i, n = 0, len(lines)
    section = None
    cur = None            # (属性, 维数, 关键帧列表, 浮点属性名)
    key = None

    def flush_key():
        nonlocal key
        if key is not None and cur is not None:
            cur[2].append(key)
        key = None

    def flush_curve(path: str):
        nonlocal cur
        flush_key()
        if cur is None:
            return
        attr, dims, keys, fname = cur
        if fname is not None:
            c = Curve(path_hash=path_hash(path), attribute=path_hash(fname) if fname else 0, type_id=cur_class[0],
                      comps=[[Key(k["time"], k["value"][0], k["in"][0], k["out"][0]) for k in keys]])
        else:
            c = Curve(path_hash=path_hash(path), attribute=attr,
                      comps=[[Key(k["time"], k["value"][d], k["in"][d], k["out"][d]) for k in keys] for d in range(dims)])
        c.path = path
        c.source = "yaml"
        clip.curves.append(c)
        cur = None

    cur_class = [TYPE_TRANSFORM]
    pending_path = None
    while i < n:
        raw = lines[i]
        line = raw.strip()
        i += 1
        if raw.startswith("  m_") and not raw.startswith("   "):
            name, _, rest = line.partition(":")
            if cur is not None and pending_path is not None:
                flush_curve(pending_path)
                pending_path = None
            section = name if name in _SECTIONS or name == "m_FloatCurves" else None
            rest = rest.strip()
            if name == "m_Name":
                clip.name = _yaml_unquote(rest)
            elif name == "m_SampleRate":
                clip.sample_rate = _num(rest)
            elif name == "m_WrapMode":
                clip.wrap_mode = int(_num(rest))
            elif name == "m_Legacy":
                clip.legacy = bool(int(_num(rest)))
            elif name == "m_HasGenericRootTransform":
                clip.has_generic_root_transform = bool(int(_num(rest)))
            elif name == "m_HasMotionFloatCurves":
                clip.has_motion_float_curves = bool(int(_num(rest)))
            continue
        if raw.startswith("    m_") and section is None:
            name, _, rest = line.partition(":")
            rest = rest.strip()
            if name == "m_StartTime":
                clip.start_time = _num(rest)
            elif name == "m_StopTime":
                clip.stop_time = _num(rest)
            elif name in _SETTINGS_ORDER or name in _SETTINGS_FLAGS:
                clip.settings[name] = _num(rest)
            continue
        if section is None:
            continue
        if raw.startswith("  - curve:"):
            if cur is not None and pending_path is not None:
                flush_curve(pending_path)
                pending_path = None
            if section == "m_FloatCurves":
                cur = (0, 1, [], "")
            else:
                attr = _SECTIONS[section]
                cur = (attr, _VEC_DIMS[attr], [], None)
            cur_class[0] = TYPE_TRANSFORM
            continue
        if cur is None:
            continue
        if line.startswith("- serializedVersion:"):
            flush_key()
            key = {"time": 0.0, "value": [0.0] * cur[1], "in": [0.0] * cur[1], "out": [0.0] * cur[1]}
            continue
        k, _, v = line.partition(":")
        v = v.strip()
        if key is not None and k in ("time", "value", "inSlope", "outSlope"):
            if k == "time":
                key["time"] = _num(v)
            else:
                vals = _vec_of(v, cur[1]) if v.startswith("{") else [_num(v)]
                key[{"value": "value", "inSlope": "in", "outSlope": "out"}[k]] = vals
            continue
        if k == "attribute" and cur[3] is not None:
            cur = (cur[0], cur[1], cur[2], _yaml_unquote(v))
            continue
        if k == "classID":
            cur_class[0] = int(_num(v))
            continue
        if k == "path":
            flush_key()
            pending_path = _yaml_unquote(v)
            if cur[3] is None:          # 向量曲线：path 是最后一项
                flush_curve(pending_path)
                pending_path = None
            continue
        if k == "script" and cur is not None and pending_path is not None:   # 浮点曲线：script 是最后一项
            flush_curve(pending_path)
            pending_path = None
    if cur is not None and pending_path is not None:
        flush_curve(pending_path)
    return clip


def load_anim(path: str) -> Clip:
    with open(path, encoding="utf-8") as f:
        return read_anim(f.read())


def anim_file_stem(name: str) -> str:
    s = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", name).strip()
    return s or "_"


def clip_summary(clip: Clip) -> dict:
    """animations.json 里每个 clip 的曲线概况。"""
    paths = sorted({c.path for c in clip.curves if c.path is not None})
    return {"bindings": len(clip.curves), "paths": paths,
            "unresolved_paths": sorted({"%08x" % c.path_hash for c in clip.curves if c.path is None}),
            "kinds": {k: sum(1 for c in clip.curves if c.kind == k) for k in sorted({c.kind for c in clip.curves})}}
