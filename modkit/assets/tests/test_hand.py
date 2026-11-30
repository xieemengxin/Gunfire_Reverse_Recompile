"""技能手：骨架工具、脚本字段解析、controller 状态表、导出（真实游戏文件，可跳过）、资源包核对（用入库的示例包）。"""
import json
import math
import os
import shutil
import struct
import subprocess

import pytest

from gfassets import export_hand, handskel, herocheck, paths

MODKIT = os.path.dirname(paths.ASSETS_ROOT)
EXAMPLE_BUNDLE = os.path.join(MODKIT, "examples", "example_brawler", "assets", "pugilist", "pugilist_arms.bundle")
STATES = ["Hidden", "Enter", "FormIdle", "CannonFire", "ChargeStart", "ChargeLoop", "Punch", "Uppercut", "SlamRaise",
          "SlamHold", "SlamLand", "UltRise", "UltHover", "UltDive", "UltLand", "Exit"]

try:
    import UnityPy  # noqa: F401
    HAVE_UNITYPY = True
except ImportError:
    HAVE_UNITYPY = False


# ---------------------------------------------------------------- 骨架常量与几何
def test_weapon_bone_list():
    b = handskel.WEAPON_FPP_BONES
    assert len(b) == 68 and len(set(b)) == 68
    assert all(n.startswith("Bip001") for n in b)
    for need in ("Bip001 L Hand", "Bip001 R ForeTwist1", "Bip001 LUpArmTwist", "Bip001 R Finger32", "Bip001 Prop2"):
        assert need in handskel.WEAPON_FPP_BONE_SET


def _tree():
    def node(name, path, pos, rot=(0, 0, 0, 1), children=(), layer=8):
        return {"name": name, "path": path, "layer": layer, "active": True,
                "local": {"position": list(pos), "rotation": list(rot), "scale": [1, 1, 1]}, "children": list(children)}
    s = math.sqrt(0.5)
    hand = node("Bip001 R Hand", "9/Bip001/Bip001 R Hand", (0, 0, 1))
    bip = node("Bip001", "9/Bip001", (0, 1, 0), (0, 0, s, s), [hand])
    line = node("SimLineStart", "9/SimLineStart", (0.1, 0.2, 0.3))
    return node("9", "9", (5, 5, 5), children=[bip, line])


def test_tree_to_nodes_and_world():
    nodes = handskel.tree_to_nodes(_tree())
    assert [n["path"] for n in nodes] == ["Bip001", "Bip001/Bip001 R Hand", "SimLineStart"]
    assert nodes[1]["parent"] == "Bip001" and nodes[0]["parent"] == "" and nodes[2]["bone"] is False
    W = handskel.world_matrices(nodes)
    # 根自己的局部变换不参与（技能手根挂在相机下，相对根算）；Bip001 绕 Z 转 90°：局部 +Z 仍是 +Z
    assert handskel.translation(W["Bip001/Bip001 R Hand"]) == pytest.approx([0, 1, 1], abs=1e-6)
    W2 = handskel.world_matrices(nodes, {"Bip001": {"position": [0, 2, 0]}})
    assert handskel.translation(W2["Bip001/Bip001 R Hand"]) == pytest.approx([0, 2, 1], abs=1e-6)
    loc = handskel.full_locals(nodes, {"Bip001": {"rotation": [0, 0, 0, 2]}})
    assert set(loc) == {"Bip001", "Bip001/Bip001 R Hand"} and loc["Bip001"]["rotation"] == [0, 0, 0, 1]


def test_bindpose_errors():
    nodes = handskel.tree_to_nodes(_tree())
    W = handskel.world_matrices(nodes)
    from gfassets import glb
    good = glb.mat_inv(W["Bip001/Bip001 R Hand"])
    errs = handskel.bindpose_errors(W, "SimLineStart", ["Bip001/Bip001 R Hand", None], [glb.mat_mul(good, W["SimLineStart"]), good])
    assert errs[0] < 1e-9 and errs[1] == float("inf")


# ---------------------------------------------------------------- 脚本字段（原始字节）
def _mono_header():
    return struct.pack("<iq", 0, 11) + bytes([1, 0, 0, 0]) + struct.pack("<iq", 0, 22) + struct.pack("<I", 0)


def test_parse_skill_hand_controller():
    raw = _mono_header() + b"".join(struct.pack("<iq", 0, pid) for pid in (101, 102, 0, 0, 0))
    refs = export_hand.parse_skill_hand_controller(raw)
    assert [r["m_PathID"] for r in refs] == [101, 102, 0, 0, 0]


def test_parse_material_ctrl():
    body = struct.pack("<i", 2) + struct.pack("<iq", 0, 7) + struct.pack("<iq", 0, 8)   # renderList
    body += struct.pack("<i", 0)                                                           # matList
    body += struct.pack("<i", 1) + struct.pack("<7f", 0, 1, 0, 0, 0, 0, 0)[:28] + struct.pack("<3i", 2, 2, 4)  # 1 键的曲线
    body += struct.pack("<i", 0) + struct.pack("<3i", 2, 2, 4)                             # 空曲线
    body += struct.pack("<f", 20.0) + bytes([0, 0, 0, 0]) + struct.pack("<f", 0.0)
    body += struct.pack("<i", 2) + struct.pack("<2i", 1, 3) + struct.pack("<f", 1.0)
    mc = export_hand.parse_material_ctrl(_mono_header() + body)
    assert [r["m_PathID"] for r in mc["renderList"]] == [7, 8] and mc["matList"] == []
    assert mc["curve_keys"] == [1, 0] and mc["OutLineInfluence"] == 20.0 and mc["NoElementEffects"] == [1, 3]
    assert mc["DefaultAlpha"] == 1.0
    with pytest.raises(ValueError):
        export_hand.parse_material_ctrl(_mono_header() + body + b"\0\0\0\0")


def test_state_clips():
    tr = {"m_TOS": [[111, "null"], [222, "Punch"]],
          "m_Controller": {"m_LayerArray": [{"data": {"m_StateMachineIndex": 0}}],
                           "m_StateMachineArray": [{"data": {"m_DefaultState": 1, "m_StateConstantArray": [
                               {"data": {"m_NameID": 222, "m_Speed": 1.5, "m_Loop": False,
                                         "m_BlendTreeConstantArray": [{"data": {"m_NodeArray": [{"data": {"m_ClipID": 1}}]}}]}},
                               {"data": {"m_NameID": 111, "m_BlendTreeConstantArray": [
                                   {"data": {"m_NodeArray": [{"data": {"m_ClipID": 0}}]}}]}}]}}]}}
    out = export_hand.state_clips(tr, ["hide", "punch"])
    assert out[0] == {"layer": 0, "state": "Punch", "clip": "punch", "default": False, "speed": 1.5, "loop": False}
    assert out[1]["state"] == "null" and out[1]["clip"] == "hide" and out[1]["default"]


# ---------------------------------------------------------------- 资源包核对（入库的示例包）
need_bundle = pytest.mark.skipif(not (HAVE_UNITYPY and os.path.exists(EXAMPLE_BUNDLE)), reason="没有 UnityPy 或示例包")


@need_bundle
def test_check_hand_bundle_example_passes():
    assert herocheck.check_hand_bundle(EXAMPLE_BUNDLE, "pugilist_hand", 540, STATES) == []


@need_bundle
def test_check_hand_bundle_reports_problems():
    errs = herocheck.check_hand_bundle(EXAMPLE_BUNDLE, "pugilist_hand", 541, STATES + ["Nope"])
    assert any("hero_fpp_541_A_L" in e for e in errs) and any("hero_fpp_541_A_R" in e for e in errs)
    assert any("Nope" in e for e in errs)
    assert herocheck.check_hand_bundle(EXAMPLE_BUNDLE, "no_such_prefab", 540, STATES) == ["资源包里没有预制体 no_such_prefab"]
    assert herocheck.check_hand_bundle(__file__, "x", 540, STATES)[0].startswith("读不了资源包")


@need_bundle
def test_check_hero_model(tmp_path, monkeypatch):
    shutil.copy(EXAMPLE_BUNDLE, tmp_path / "pugilist_arms.bundle")
    doc = {"format": 1, "kind": "hero",
           "bundles": [{"file": "pugilist_arms.bundle", "prefabs": {"hand": "pugilist_hand"}},
                       {"file": "missing.bundle", "prefabs": {"body": "b"}},
                       {"file": "body/opt.bundle", "optional": True, "prefabs": {"body": "b"}}],
           "hand": {"states": STATES, "default": "Hidden", "form_idle": "FormIdle"}}
    monkeypatch.setattr(herocheck, "_body_checker", lambda: None)
    assert herocheck.check_hero_model(str(tmp_path), doc, 540) == ["资源包不存在: missing.bundle"]
    doc["bundles"] = doc["bundles"][:1] + [{"file": "pugilist_arms.bundle", "prefabs": {"teammate": "t"}}]
    calls = []
    monkeypatch.setattr(herocheck, "_body_checker", lambda: (lambda p, role, pf: calls.append((role, pf)) or ["坏了"]))
    assert herocheck.check_hero_model(str(tmp_path), doc, 540) == ["pugilist_arms.bundle[t]: 坏了"]
    assert calls == [("teammate", "t")]
    doc["hand"]["default"] = "Idle"
    monkeypatch.setattr(herocheck, "_body_checker", lambda: None)
    assert herocheck.check_hero_model(str(tmp_path), doc, 540) == ["model.json 的 hand.default='Idle' 不在 hand.states 里"]


@need_bundle
def test_overridden_hand_bundle_not_checked_for_states(tmp_path, monkeypatch):
    # 技能手按登记顺序后面的覆盖前面的：被覆盖的包不会被用到，不按 hand.states 查缺状态（作者自己的手臂提供可选状态 SlamDive，示例手臂没有）
    shutil.copy(EXAMPLE_BUNDLE, tmp_path / "pugilist_arms.bundle")
    (tmp_path / "arms").mkdir()
    shutil.copy(EXAMPLE_BUNDLE, tmp_path / "arms" / "own.bundle")
    monkeypatch.setattr(herocheck, "_body_checker", lambda: None)
    doc = {"format": 1, "kind": "hero",
           "bundles": [{"file": "pugilist_arms.bundle", "prefabs": {"hand": "pugilist_hand"}},
                       {"file": "arms/own.bundle", "optional": True, "prefabs": {"hand": "pugilist_hand"}}],
           "hand": {"states": STATES + ["SlamDive"], "default": "Hidden", "form_idle": "FormIdle"}}
    assert herocheck.check_hero_model(str(tmp_path), doc, 540) == ["arms/own.bundle[pugilist_hand]: controller 缺少状态: SlamDive"]
    os.remove(tmp_path / "arms" / "own.bundle")          # 自己的手臂不在：示例手臂生效，就要有全部状态
    assert herocheck.check_hero_model(str(tmp_path), doc, 540) == ["pugilist_arms.bundle[pugilist_hand]: controller 缺少状态: SlamDive"]


def test_body_checker_optional(monkeypatch):
    import builtins
    real = builtins.__import__

    def fake(name, globals=None, locals=None, fromlist=(), level=0):
        if level and fromlist and "herocheck_body" in fromlist:
            e = ModuleNotFoundError("No module named 'gfassets.herocheck_body'")
            e.name = "gfassets.herocheck_body"
            raise e
        return real(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", fake)
    assert herocheck._body_checker() is None


# ---------------------------------------------------------------- 导出（真实游戏文件）
HAVE_REAL = os.path.exists(paths.INDEX_PATH) and all(os.path.exists(os.path.join(paths.CACHE_DIR, b)) for b in ("data526", "data29"))


@pytest.mark.skipif(not (HAVE_UNITYPY and HAVE_REAL), reason="真实游戏资源（索引/缓存 data526、data29）不可用")
def test_real_export_hand_101(tmp_path):
    from gfassets.index import Index

    out = tmp_path / "hand101"
    ex = export_hand.Exporter("101", str(out), Index.load(paths.INDEX_PATH), paths.CACHE_DIR)
    man = ex.run()
    assert man["problems"] == []
    assert not (out / "model.json").exists() and (out / "reference" / "model_export.json").exists()
    skel = json.load(open(out / "skeleton.json"))
    bones = [n for n in skel["nodes"] if n["bone"]]
    assert len(skel["nodes"]) == 72 and len(bones) == 68
    assert [n["name"] for n in bones] == list(handskel.WEAPON_FPP_BONES)
    assert all(n["layer"] == 8 for n in skel["nodes"])
    assert skel["attach"] == ["SimLineStart", "SimLineMid"]
    for side, first in (("L", "Bip001 L ForeTwist1"), ("R", "Bip001 R ForeTwist")):
        r = skel["renderers"]["hero_fpp_101_A_%s" % side]
        assert r["direct_child"] and len(r["bones"]) == 17 and r["bones"][0].endswith(first)
        assert r["root_bone"].endswith("Bip001 %s Hand" % side) and r["glb"] == "meshes/hero_fpp_101_A_%s.glb" % side
    shc = next(c for c in skel["components"] if (c.get("script") or {}).get("class") == "SkillHandController")
    assert shc["fields"]["SimLineStart"] == "SimLineStart" and shc["fields"]["SimLineMid"] == "SimLineMid"
    mc = next(c for c in skel["components"] if (c.get("script") or {}).get("class") == "MaterialCtrl")
    assert mc["fields"]["renderList"] == ["hero_fpp_101_A_L", "hero_fpp_101_A_R"] and mc["fields"]["OutLineInfluence"] == 20.0
    assert {s["state"] for s in skel["animator"]["states"]} >= {"null", "Throw", "SKill", "52009_charge"}
    poses = json.load(open(out / "poses.json"))
    hide, ready = poses["poses"]["hide"], poses["poses"]["ready"]
    assert hide["clip"] == "101_default" and ready["clip"] == "112_skill_pre_loop_0"
    assert hide["locals"]["Bip001"]["position"] == pytest.approx([0, -1.2431, -0.5885], abs=1e-3)
    assert ready["locals"]["Bip001"]["position"] == pytest.approx([0, -1.2431, -0.3954], abs=1e-3)
    assert len(hide["locals"]) == 68
    W = handskel.world_matrices(skel["nodes"], hide["locals"])
    rh = next(n["path"] for n in bones if n["name"] == "Bip001 R Hand")
    assert handskel.translation(W[rh])[2] < -0.4               # 藏手：手在相机后方
    assert (out / "blender_skeleton.py").exists() and (out / "meshes" / "hero_fpp_101_A_R.glb").exists()
    blender = next((c for c in (shutil.which("blender"), "/Applications/Blender.app/Contents/MacOS/Blender") if c and os.path.exists(c)), None)
    if blender:      # 起始脚本冒烟：建出来的骨架名字与关节位置对得上
        r = subprocess.run([blender, "-b", "--factory-startup", "-P", str(out / "blender_skeleton.py"), "--",
                            str(out / "skeleton.json"), "--poses", str(out / "poses.json"), "--pose", "ready"],
                           capture_output=True, text=True, timeout=120)
        assert "HANDSKEL bones=68 problems=[]" in r.stdout, r.stdout[-2000:] + r.stderr[-2000:]


# ---------------------------------------------------------------- 替换模型的常见问题（replace_model.md「常见问题」）
def _scratch_bundle(tmp_path, edit):
    """拿入库的示例包改一处（UnityPy 改 typetree 再存），给核对造反例。"""
    import UnityPy
    env = UnityPy.load(EXAMPLE_BUNDLE)
    for o in env.objects:
        edit(o)
    out = tmp_path / "edited.bundle"
    out.write_bytes(env.file.save(packer="lz4"))
    return str(out)


def _material_edit(fn):
    def edit(o):
        if o.type.name == "Material":
            t = o.read_typetree()
            if t["m_Name"] == "pugilist_fpp":
                fn(t)
                o.save_typetree(t)
    return edit


def _no_emission(notes):
    """示例手臂的材质开着 _EMISSION、接的是 _EmissionMap（角色 shader 不采样它），网格的切线是 Unity 的（不是着色法线）：
    这三类提示是示例包本身的，别的用例里滤掉。"""
    return [n for n in notes if "_EmissionMap" not in n and "开了 _EMISSION 但没有打包贴图" not in n and "取光照法线" not in n]


@need_bundle
def test_check_materials_main_texture(tmp_path):
    entry = {"materials": {"pugilist_gauntlet": "GFMod/example_brawler/GauntletPulse"}}
    errs, notes = herocheck.check_materials(EXAMPLE_BUNDLE, "pugilist_hand", entry)
    assert errs == [] and len(notes) == 4 and _no_emission(notes) == []          # 示例手臂：_EmissionMap 不被采样、_EMISSION 会整体自发光、两块手臂网格的切线不是着色法线
    assert sum("取光照法线" in n and "加载器会写一份平滑法线" in n for n in notes) == 2                # 拳套用 mod 自带 shader，不查

    def to_basemap(t):
        te = t["m_SavedProperties"]["m_TexEnvs"]
        t["m_SavedProperties"]["m_TexEnvs"] = [("_BaseMap", v) if k == "_MainTex" else (k, v) for k, v in te]
    errs, notes = herocheck.check_materials(_scratch_bundle(tmp_path, _material_edit(to_basemap)), "pugilist_hand", entry)
    notes = _no_emission(notes)
    assert errs == [] and len(notes) == 1 and "_BaseMap" in notes[0] and "pugilist_fpp" in notes[0]

    def no_main(t):
        t["m_SavedProperties"]["m_TexEnvs"] = [(k, v) for k, v in t["m_SavedProperties"]["m_TexEnvs"] if k != "_MainTex"]
    errs, notes = herocheck.check_materials(_scratch_bundle(tmp_path, _material_edit(no_main)), "pugilist_hand", entry)
    notes = _no_emission(notes)
    assert errs == [] and len(notes) == 1 and "没有底色贴图" in notes[0]

    def external(t):
        for k, v in t["m_SavedProperties"]["m_TexEnvs"]:
            if k == "_MainTex":
                v["m_Texture"]["m_FileID"] = 1          # 指到包外（替身 shader 的包）
    errs, notes = herocheck.check_materials(_scratch_bundle(tmp_path, _material_edit(external)), "pugilist_hand", entry)
    assert len(errs) == 1 and "_MainTex 不在这个包里" in errs[0]


def _node(path, name, parent, scale=(1, 1, 1), pos=(0, 0, 0)):
    return {"path": path, "name": name, "parent": parent, "bone": name.startswith("Bip001"),
            "position": list(pos), "rotation": [0, 0, 0, 1], "scale": list(scale)}


def test_weapon_hand_scale():
    nodes = [_node("Bip001", "Bip001", ""), _node("Bip001/Bip001 R Clavicle", "Bip001 R Clavicle", "Bip001"),
             _node("Bip001/Bip001 R Clavicle/Bip001 R Hand", "Bip001 R Hand", "Bip001/Bip001 R Clavicle", pos=(0.5, 0, 0)),
             _node("hero_fpp_540_A_R", "hero_fpp_540_A_R", "")]
    W = handskel.world_matrices(nodes)
    assert herocheck._check_weapon_hand_scale("A_R", "hero_fpp_540_A_R", ["Bip001 R Hand"], nodes, W) == []
    nodes[1]["scale"] = [1.25, 1.25, 1.25]                     # 骨架上带缩放：持枪时手按 1/1.25 变细
    W = handskel.world_matrices(nodes)
    errs = herocheck._check_weapon_hand_scale("A_R", "hero_fpp_540_A_R", ["Bip001 R Hand"], nodes, W)
    assert len(errs) == 1 and "Bip001 R Hand 1.250" in errs[0] and "Apply Scale" in errs[0]
    nodes[1]["scale"] = [1, 1, 1]
    nodes[3]["scale"] = [0.01, 0.01, 0.01]
    errs = herocheck._check_weapon_hand_scale("A_R", "hero_fpp_540_A_R", ["Bip001 R Hand"], nodes, handskel.world_matrices(nodes))
    assert len(errs) == 1 and "渲染器节点" in errs[0]


def test_clip_arm_lengths():
    from gfassets import animclip
    nodes = [_node("Bip001", "Bip001", ""), _node("Bip001/Bip001 R Clavicle", "Bip001 R Clavicle", "Bip001"),
             _node("Bip001/Bip001 R Clavicle/Bip001 R Forearm", "Bip001 R Forearm", "Bip001/Bip001 R Clavicle", pos=(0.3, 0, 0))]
    arm = herocheck._arm_bone_paths(nodes)
    assert list(arm) == ["Bip001/Bip001 R Clavicle/Bip001 R Forearm"]

    def curve(path, attr, a, b):
        return animclip.Curve(path_hash=0, attribute=attr, path=path,
                              comps=[[animclip.Key(0, x), animclip.Key(1, y)] for x, y in zip(a, b)])

    p = "Bip001/Bip001 R Clavicle/Bip001 R Forearm"
    ok = animclip.Clip(name="ok", stop_time=1.0, curves=[curve(p, animclip.ATTR_POSITION, (0.3, 0, 0), (0.3, 0, 0)),
                                                         curve(p, animclip.ATTR_SCALE, (-1, -1, -1), (-1, -1, -1)),
                                                         curve("Bip001", animclip.ATTR_POSITION, (0, 0, 0), (0, 0.5, 0))])
    assert herocheck._check_clip_lengths(ok, arm) is None      # 根骨可以移动；手臂骨缩放 ±1 都算 1
    long = animclip.Clip(name="slam", stop_time=1.0, curves=[curve(p, animclip.ATTR_POSITION, (0.3, 0, 0), (0.45, 0, 0))])
    e = herocheck._check_clip_lengths(long, arm)
    assert e and "slam" in e and "Bip001 R Forearm" in e and "骨长变了" in e
    big = animclip.Clip(name="big", stop_time=1.0, curves=[curve(p, animclip.ATTR_SCALE, (1.3, 1.3, 1.3), (1.3, 1.3, 1.3))])
    assert "缩放偏离" in herocheck._check_clip_lengths(big, arm)


def test_property_moves_same_everywhere():
    """材质规则只有一份（sdk/gfmod_sdk/data/material_rules.json，加载器编进 dll）；Unity 构建入口的同义表与贴图槽关键字与它同值。"""
    import json
    import re
    rules = json.load(open(herocheck.RULES_PATH, encoding="utf-8"))
    unity = open(os.path.join(MODKIT, "unity", "GFModAssets", "Assets", "Editor", "GFModMaterials.cs"), encoding="utf-8").read()
    moves = {(m["from"], m["to"]) for m in rules["property_moves"]}
    aliases = set(re.findall(r'\{ "(_\w+)", "(_\w+)" \}', unity.split("SlotAliases", 1)[1].split("};", 1)[0]))
    slot_kw = set(re.findall(r'\{ "(_\w+)", "(_\w+)" \}', unity.split("SlotKeywords", 1)[1].split("};", 1)[0]))
    assert moves == aliases and slot_kw == set(rules["slot_keywords"].items())
    assert set(herocheck.PROPERTY_MOVES) == {(m["from"], m["to"], m["texture"]) for m in rules["property_moves"]}
    csproj = open(os.path.join(MODKIT, "loader", "GFMod.Loader.csproj"), encoding="utf-8").read()
    assert 'material_rules.json" LogicalName="material_rules.json"' in csproj
    loader = open(os.path.join(MODKIT, "loader", "HeroModel.cs"), encoding="utf-8").read()
    assert "PropertyMoves" not in loader                    # 加载器不再另存一份
    shaders = json.load(open(os.path.join(MODKIT, "sdk", "gfmod_sdk", "data", "game_shaders.json"), encoding="utf-8"))["shaders"]
    for name, info in rules["shaders"].items():              # 规则里的默认 shader 表与游戏 shader 表同值
        assert (info["bundle"], info["asset"]) == (shaders[name]["bundle"], shaders[name]["asset"])
        assert sorted(info["keywords"]) == sorted(shaders[name]["keywords"])
        assert info["properties"] == {p["name"]: p["type"] for p in shaders[name]["properties"]}


@need_bundle
def test_material_white_notes(tmp_path):
    """材质取值让模型整体发白的几种情况（M1/Character 前向 pass：_EnableShield × _EdgeColor、HDR _Color、无贴图的自发光、线性导入的底色贴图）。"""
    entry = {"materials": {"pugilist_gauntlet": "GFMod/example_brawler/GauntletPulse"}}

    def check(fn, extra=None, keep_emission=False):
        path = _scratch_bundle(tmp_path, extra or _material_edit(fn))
        notes = herocheck.check_materials(path, "pugilist_hand", entry)[1]
        return [n for n in notes if "取光照法线" not in n] if keep_emission else _no_emission(notes)

    def floats(t, k, v):
        t["m_SavedProperties"]["m_Floats"] = [(a, v if a == k else b) for a, b in t["m_SavedProperties"]["m_Floats"]]

    def color(t, k, v):
        for a, b in t["m_SavedProperties"]["m_Colors"]:
            if a == k:
                b.update(dict(zip("rgba", v)))

    assert check(lambda t: floats(t, "_EnableShield", 1.0)) == []          # 缺省 normalize.shield_off：加载器写 0，不再提示
    entry["normalize"] = {"shield_off": False}
    notes = check(lambda t: floats(t, "_EnableShield", 1.0))
    assert len(notes) == 1 and "_EnableShield=1" in notes[0]
    del entry["normalize"]
    entry["material_props"] = {"pugilist_fpp": {"_Color": [1, 1, 1, 1]}}
    assert check(lambda t: color(t, "_Color", (2, 2, 2, 1))) == []         # json 里覆盖了 _Color
    del entry["material_props"]
    notes = check(lambda t: color(t, "_Color", (2, 2, 2, 1)))
    assert len(notes) == 1 and "HDR" in notes[0]

    def emission(t):
        color(t, "_EmissionColor", (1, 1, 1, 1))
        t["m_SavedProperties"]["m_TexEnvs"] = [(k, v) for k, v in t["m_SavedProperties"]["m_TexEnvs"] if k != "_EmissionMap"]
    notes = check(emission, keep_emission=True)
    assert len(notes) == 1 and "整个模型按底色自发光" in notes[0]       # 示例手臂开着 _EMISSION、没有打包贴图

    def linear(o):
        if o.type.name == "Texture2D":
            t = o.read_typetree()
            if t["m_Name"] == "pugilist_arms_c":
                t["m_ColorSpace"] = 0
                o.save_typetree(t)
    notes = check(None, linear)
    assert notes and all("sRGB" in n for n in notes)
