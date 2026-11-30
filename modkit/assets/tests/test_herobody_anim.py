"""第三人称身体的外部动作（herobody_anim）与 .anim 读入（animclip.read_anim）。不需要游戏资源与 Blender。

整条链（起始场景 -> Blender FBX -> 烘焙 -> 覆盖 -> Unity 打包）的自测在 examples/example_brawler/tools/body_anim_selftest.py。
"""
import math
import os

import pytest

from gfassets import animclip, herobody, herobody_anim as ha

RZ = herobody.qaxis([0, 0, 1], -90)


def _body():
    """最小骨架：All_Root（绕 Z -90°）/ Bip001（骨盆高 1）/ Bip001 Pelvis / Bip001 Spine。"""
    return {"pelvis_height": 1.0,
            "bones": [{"name": "All_Root", "parent": -1, "pos": [0, 0, 0], "rot": RZ, "scale": [1, 1, 1]},
                      {"name": "Bip001", "parent": 0, "pos": [-1.0, 0, 0], "rot": [0, 0, 0, 1], "scale": [1, 1, 1]},
                      {"name": "Bip001 Pelvis", "parent": 1, "pos": [0, 0, 0], "rot": [0, 0, 0, 1], "scale": [1, 1, 1]},
                      {"name": "Bip001 Spine", "parent": 2, "pos": [-0.1, 0, 0], "rot": [0, 0, 0, 1], "scale": [1, 1, 1]}]}


HIP = "All_Root/Bip001"
SPINE = "All_Root/Bip001/Bip001 Pelvis/Bip001 Spine"


def _frames(n=31, fps=30.0, hip=lambda t: [-1.0, 0.0, 0.0], spine_deg=lambda t: 0.0):
    out = []
    for i in range(n):
        t = i / fps
        out.append({"All_Root": [0, 0, 0] + RZ, HIP: hip(t) + [0, 0, 0, 1],
                    "All_Root/Bip001/Bip001 Pelvis": [0, 0, 0, 0, 0, 0, 1],
                    SPINE: [-0.1, 0, 0] + herobody.qaxis([0, 0, 1], spine_deg(t))})
    return out


def test_read_anim_roundtrips_write_anim():
    clip = animclip.Clip(name="中文 clip", start_time=0.0, stop_time=1.0, sample_rate=30.0, settings={"m_LoopTime": 1.0})
    rot = animclip.Curve(path_hash=animclip.path_hash(SPINE), attribute=animclip.ATTR_ROTATION,
                         comps=[[animclip.Key(0, v, 0.5, 0.5), animclip.Key(1, v * 0.5, -0.25, 0.0)] for v in (0.1, 0.2, 0.3, 0.9)])
    rot.path = SPINE
    pos = animclip.Curve(path_hash=animclip.path_hash(HIP), attribute=animclip.ATTR_POSITION,
                         comps=[[animclip.Key(0, -1.0), animclip.Key(0.5, -0.9, math.inf, math.inf), animclip.Key(1, -1.0)],
                                [animclip.Key(0, 0.0)], [animclip.Key(0, 0.25)]])
    pos.path = HIP
    clip.curves = [rot, pos]
    text, skipped = animclip.write_anim(clip, clip.name)
    assert skipped == []
    back = animclip.read_anim(text)
    assert back.name == "中文 clip" and back.stop_time == 1.0 and back.settings["m_LoopTime"] == 1.0
    assert animclip.write_anim(back, back.name)[0] == text            # 读回再写逐字节相同
    r = next(c for c in back.curves if c.kind == "rotation")
    assert r.path == SPINE and r.path_hash == animclip.path_hash(SPINE)
    assert [k.out_slope for k in r.comps[0]] == [0.5, 0.0]
    p = next(c for c in back.curves if c.kind == "position")
    assert math.isinf(p.comps[0][1].in_slope)                            # 阶梯切线（Infinity）读得回来


def test_euler_curves_become_quaternions():
    c = animclip.Curve(path_hash=animclip.path_hash(SPINE), attribute=animclip.ATTR_EULER,
                       comps=[[animclip.Key(0, 0.0), animclip.Key(1, 0.0)], [animclip.Key(0, 0.0), animclip.Key(1, 90.0)],
                              [animclip.Key(0, 30.0), animclip.Key(1, 30.0)]])
    c.path = SPINE
    clip = animclip.Clip(name="e", start_time=0, stop_time=1, sample_rate=30, curves=[c])
    assert ha.euler_to_rotation(clip) == 1
    r = clip.curves[0]
    assert r.kind == "rotation" and r.path == SPINE
    want = herobody.qmul(herobody.qaxis([0, 1, 0], 90), herobody.qaxis([0, 0, 1], 30))   # Unity：先 Z 再 X 再 Y
    got = animclip.sample_curve(r, 1.0)
    assert max(abs(a - b) for a, b in zip(got, want)) < 1e-6


def test_clip_from_samples_hits_samples_and_collapses_constants():
    fr = _frames(spine_deg=lambda t: 40.0 * t)
    clip = ha.clip_from_samples("s", 30.0, fr)
    assert clip.length == pytest.approx(1.0)
    sp = next(c for c in clip.curves if c.path == SPINE and c.kind == "rotation")
    for i in (0, 7, 30):
        assert max(abs(a - b) for a, b in zip(animclip.sample_curve(sp, i / 30.0), fr[i][SPINE][3:])) < 1e-9
    const = next(c for c in clip.curves if c.path == HIP and c.kind == "rotation")
    assert all(len(k) == 2 for k in const.comps)


def test_parse_name():
    assert ha.parse_name("idle") == (None, "idle")
    assert ha.parse_name("show.show_win") == ("show", "show_win")
    for bad in ("Idle", "show.pistol_stand", "nobody.idle", "ref_pistol_stand"):
        with pytest.raises(ValueError):
            ha.parse_name(bad)
    assert sorted(ha.key_roles()["idle"]) == ["body", "selecthome", "show_home"]
    assert set(ha.KEY_INFO) == set(herobody.CLIP_KEYS)


def test_merge_rejects_duplicates():
    a = {"idle": (animclip.Clip(), "fbx:idle")}
    b = {"idle": (animclip.Clip(), "anim:idle.anim")}
    with pytest.raises(ValueError, match="只能给一份"):
        ha.merge(a, b)
    assert set(ha.merge(a, {"down": (animclip.Clip(), "x")})) == {"idle", "down"}


def test_load_anim_dir(tmp_path):
    clip = ha.clip_from_samples("x", 30.0, _frames())
    text, _ = animclip.write_anim(clip, "x")
    (tmp_path / "idle.anim").write_text(text, encoding="utf-8")
    (tmp_path / "show.show_win.anim").write_text(text, encoding="utf-8")
    (tmp_path / "notes.txt").write_text("ignored", encoding="utf-8")
    got = ha.load_anim_dir(str(tmp_path))
    assert sorted(got) == ["idle", "show.show_win"] and got["idle"][1] == "anim:idle.anim"
    (tmp_path / "walk.anim").write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match="walk"):
        ha.load_anim_dir(str(tmp_path))


def test_prepare_override_rules_and_unknown_paths():
    body = _body()
    targets = herobody.body_paths(body)
    tpl = animclip.Clip(name="tpl", settings={"m_LoopTime": 1.0, "m_LoopBlend": 1.0}, wrap_mode=0)
    clip = ha.clip_from_samples("x", 30.0, _frames(hip=lambda t: [-1.0, 0.05 * math.sin(2 * math.pi * t), 0.0]))
    clip.settings = {"m_LoopTime": 0.0}
    out, rep = ha.prepare_override(clip, targets, "pugilist_body_idle", tpl)
    kinds = {(c.path, c.kind) for c in out.curves}
    assert (HIP, "position") in kinds and ("All_Root", "position") in kinds and (SPINE, "rotation") in kinds
    assert (SPINE, "position") not in kinds                              # 骨长：丢掉
    assert out.settings["m_LoopTime"] == 1.0 and out.name == "pugilist_body_idle"   # 循环照模板
    assert any("循环设置照模板" in n for n in rep["notes"])
    bad = ha.clip_from_samples("x", 30.0, _frames())
    for c in bad.curves:
        if c.path == SPINE:
            c.path = "Bip001/Bip001 Pelvis/Bip001 Spine"                   # 少了 All_Root/ 前缀
    with pytest.raises(ValueError, match="不在骨架里"):
        ha.prepare_override(bad, targets, "x", tpl)


def test_retarget_author_override_keeps_non_biped_translation_and_scale():
    path = "All_Root/gfmod:Hips/gfmod:Chest/cloth"
    clip = ha.clip_from_samples("idle", 30, [{path: [0, 0, 0, 0, 0, 0, 1, 1, 1, 1]},
                                            {path: [.1, .2, .3, 0, 0, 0, 1, 1.2, 1, 1]}])
    result, report = ha.prepare_override(clip, [path], "renamed", None, preserve_transforms=True)
    assert result.name == "renamed" and report["preserve_transforms"] is True
    assert {c.kind for c in result.curves} == {"position", "rotation", "scale"}
    assert animclip.sample_curve(next(c for c in result.curves if c.kind == "scale"), result.stop_time) == pytest.approx([1.2, 1, 1])


def test_check_override_loop_and_drift():
    body = _body()
    ok = ha.clip_from_samples("ok", 30.0, _frames(spine_deg=lambda t: 10 * math.sin(2 * math.pi * t)))
    errs, st = ha.check_override(body, ok, loop=True)
    assert errs == [] and st["loop_rot"] < 1e-3
    gap = ha.clip_from_samples("gap", 30.0, _frames(spine_deg=lambda t: 20 * t))
    errs, _ = ha.check_override(body, gap, loop=True)
    assert any("首末帧不一致" in e and "Bip001 Spine" in e for e in errs)
    assert ha.check_override(body, gap, loop=False)[0] == []            # 一次性 clip 不要求首末帧一致
    # Bip001 局部 y 是世界水平方向（All_Root 绕 Z -90°）：往前走 0.5 m
    walk = ha.clip_from_samples("walk", 30.0, _frames(hip=lambda t: [-1.0, 0.5 * t, 0.0]))
    errs, st = ha.check_override(body, walk, loop=True)
    assert st["hip_drift"] == pytest.approx(0.5, abs=1e-6) and any("原处" in e for e in errs)
    far = ha.clip_from_samples("far", 30.0, _frames(hip=lambda t: [-1.0, 4.0 * t, 0.0]))
    assert any("原地" in e for e in ha.check_override(body, far, loop=False)[0])


def test_template_script_exists():
    assert os.path.exists(ha.template_script())
