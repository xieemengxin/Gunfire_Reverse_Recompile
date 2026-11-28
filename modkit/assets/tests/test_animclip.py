import math
import struct
import zlib

from gfassets import animclip as A


def u(f):
    return struct.unpack("<I", struct.pack("<f", f))[0]


def frame(t, keys):
    out = [u(t), len(keys)]
    for idx, (a, b, c, d) in keys:
        out += [idx, u(a), u(b), u(c), u(d)]
    return out


def binding(path, attr, type_id=4):
    return {"path": zlib.crc32(path.encode()), "attribute": attr, "typeID": type_id, "customType": 0, "isPPtrCurve": 0}


def tree(bindings, streamed=(), n_stream=0, dense=None, const=(), stop=1.0):
    d = dense or {"m_FrameCount": 0, "m_CurveCount": 0, "m_SampleRate": 30.0, "m_BeginTime": 0.0, "m_SampleArray": []}
    return {"m_Name": "t", "m_Legacy": False, "m_SampleRate": 30.0, "m_WrapMode": 0, "m_Events": [],
            "m_PPtrCurves": [], "m_HasGenericRootTransform": False, "m_HasMotionFloatCurves": False,
            "m_MuscleClip": {"m_StartTime": 0.0, "m_StopTime": stop, "m_LoopTime": False,
                             "m_Clip": {"data": {"m_StreamedClip": {"data": list(streamed), "curveCount": n_stream},
                                                 "m_DenseClip": d, "m_ConstantClip": {"data": list(const)}}}},
            "m_ClipBindingConstant": {"genericBindings": bindings}}


def test_path_hash_is_crc32():
    assert A.path_hash("Home/x") == zlib.crc32(b"Home/x")


def test_streamed_hermite_segments():
    # 一条标量曲线（位置 xyz 里的 x，y、z 为常量）：0 -> 1，线性段 v = dt（c=1,a=b=0），再回到 1 保持
    s = frame(-3.4028234663852886e38, [(0, (0, 0, 0, 0))]) + frame(0.0, [(0, (0, 0, 1.0, 0.0))]) \
        + frame(1.0, [(0, (0, 0, 0, 1.0))])
    t = tree([binding("a", 1)], s, 1, const=[5.0, 6.0], stop=1.0)
    # 位置占 3 个编号：streamed 只有 1 个，所以需要 3 个 streamed 或加 dense/const；这里 1+0+2
    clip = A.decode_clip(t)
    c = clip.curves[0]
    assert [len(x) for x in c.comps] == [2, 1, 1]
    k0, k1 = c.comps[0]
    assert (k0.time, k0.value, k0.out_slope) == (0.0, 0.0, 1.0)
    assert math.isclose(k1.in_slope, 1.0) and k1.value == 1.0
    assert math.isclose(A.eval_keys(c.comps[0], 0.25), 0.25)
    assert c.comps[1][0].value == 5.0 and c.comps[2][0].value == 6.0
    assert c.source == "constant+streamed"


def test_streamed_cubic_matches_polynomial():
    a, b, cc, d, dx = 2.0, -3.0, 0.5, 1.0, 0.5
    s = frame(0.0, [(0, (a, b, cc, d))]) + frame(dx, [(0, (0, 0, 0, a * dx**3 + b * dx**2 + cc * dx + d))])
    clip = A.decode_clip(tree([binding("a", 4, 4)], s, 1, const=[0, 0], stop=dx))  # euler 3 分量
    keys = clip.curves[0].comps[0]
    for t in (0.1, 0.2, 0.37):
        assert math.isclose(A.eval_keys(keys, t), a * t**3 + b * t**2 + cc * t + d, abs_tol=1e-5)


def test_stepped_segment():
    inf = float("inf")
    s = frame(0.0, [(0, (0, 0, inf, 1.0))]) + frame(1.0, [(0, (0, 0, 0, 2.0))])
    clip = A.decode_clip(tree([binding("a", 4, 4)], s, 1, const=[0, 0]))
    keys = clip.curves[0].comps[0]
    assert keys[0].out_slope == inf and keys[1].in_slope == inf
    assert A.eval_keys(keys, 0.99) == 1.0 and A.eval_keys(keys, 1.0) == 2.0


def test_dense_and_constant():
    dense = {"m_FrameCount": 3, "m_CurveCount": 1, "m_SampleRate": 10.0, "m_BeginTime": 0.0,
             "m_SampleArray": [0.0, 1.0, 4.0]}
    # 一条 float 曲线（typeID 非 4）在 dense，一条在 constant
    b = [binding("a", 7, 114), binding("b", 7, 114)]
    clip = A.decode_clip(tree(b, dense=dense, const=[9.0]))
    d, c = clip.curves
    assert d.source == "dense" and c.source == "constant"
    assert math.isclose(A.eval_keys(d.comps[0], 0.05), 0.5) and math.isclose(A.eval_keys(d.comps[0], 0.15), 2.5)
    assert A.eval_keys(c.comps[0], 123.0) == 9.0


def test_rotation_has_four_components_and_count_mismatch():
    clip = A.decode_clip(tree([binding("r", 2)], const=[0, 0, 0, 1]))
    assert len(clip.curves[0].comps) == 4 and clip.curves[0].kind == "rotation"
    try:
        A.decode_clip(tree([binding("r", 2)], const=[0, 0, 0]))
    except ValueError:
        pass
    else:
        raise AssertionError("曲线数不符应报错")


def test_resolve_paths_prefers_tos_and_reports_missing():
    clip = A.decode_clip(tree([binding("Home/b", 1), binding("x", 1), binding("zz", 1)], const=[0] * 9))
    missing = A.resolve_paths(clip, ["Home/b", "x"], tos={A.path_hash("x"): "x-from-tos"})
    assert [c.path for c in clip.curves] == ["Home/b", "x-from-tos", None]
    assert missing == [A.path_hash("zz")]


def test_candidate_paths_from_tree_suffixes():
    root = {"path": "r", "children": [{"path": "r/Home", "children": [{"path": "r/Home/b", "children": []}]}]}
    cands = A.candidate_paths_from_tree(root)
    assert "Home/b" in cands and "b" in cands and "r/Home/b" in cands


def test_write_anim_structure():
    clip = A.decode_clip(tree([binding("Home/b", 1), binding("Home/b", 2), binding("Home/b", 3), binding("miss", 1)],
                              const=[1, 2, 3, 0, 0, 0, 1, 1, 1, 1, 7, 8, 9]))
    A.resolve_paths(clip, ["Home/b"])
    text, skipped = A.write_anim(clip)
    assert text.startswith("%YAML 1.1\n%TAG !u!")
    assert "--- !u!74 &7400000\nAnimationClip:" in text
    assert "  m_PositionCurves:\n  - curve:" in text and "  m_RotationCurves:\n  - curve:" in text
    assert "  m_ScaleCurves:\n  - curve:" in text and "  m_FloatCurves: []" in text
    assert "value: {x: 1, y: 2, z: 3}" in text and "value: {x: 0, y: 0, z: 0, w: 1}" in text
    assert "path: Home/b" in text and "m_Legacy: 0" in text and "m_StopTime: 1" in text
    assert len(skipped) == 1 and "无法反查" in skipped[0]


def test_write_anim_unions_key_times_without_changing_shape():
    from gfassets.animclip import Key, Curve, Clip
    cx = [Key(0, 0, 0, 2), Key(1, 2, 2, 0)]  # 线性 0->2
    cy = [Key(0, 0, 0, 0), Key(0.5, 1, 0, 0), Key(1, 0, 0, 0)]
    c = Curve(1, 1, comps=[cx, cy, [Key(0, 0)]], path="p")
    text, _ = A.write_anim(Clip(name="n", stop_time=1.0, curves=[c]))
    assert "time: 0.5" in text and "value: {x: 1, y: 1, z: 0}" in text


def test_fmt_and_yaml_str():
    assert A.fmt(float("inf")) == "Infinity" and A.fmt(0.0) == "0" and A.fmt(1.0) == "1"
    assert struct.unpack("<f", struct.pack("<f", float(A.fmt(0.1))))[0] == struct.unpack("<f", struct.pack("<f", 0.1))[0]
    assert A.yaml_str("Home/1102_Bone007") == "Home/1102_Bone007"
    assert A.yaml_str("　") == '"\\u3000\\uE813"'
    assert A.yaml_str("1102") == '"1102"'


def test_compare_clips_detects_differences():
    a = A.decode_clip(tree([binding("a", 1)], const=[0, 0, 0]))
    b = A.decode_clip(tree([binding("a", 1)], const=[0, 0, 0.5]))
    r = A.compare_clips(a, b)
    assert r["same_bindings"] and math.isclose(r["max_err"], 0.5)
    c = A.decode_clip(tree([binding("c", 1)], const=[0, 0, 0]))
    assert not A.compare_clips(a, c)["same_bindings"]
