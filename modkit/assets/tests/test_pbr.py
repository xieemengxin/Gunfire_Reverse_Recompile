"""构建期 PBR 贴图转换（gfassets.pbr）：来源识别、打包贴图的通道、构建描述改写；与加载器 / Unity 的打包贴图规则同值。"""
import json
import os
import re

import pytest

PIL = pytest.importorskip("PIL")
from PIL import Image  # noqa: E402

from gfassets import pbr, paths  # noqa: E402

MODKIT = os.path.dirname(paths.ASSETS_ROOT)


def _img(path, mode, color, size=(8, 8)):
    Image.new(mode, size, color).save(path)
    return os.path.basename(path)


def test_kind_of_names():
    assert pbr.kind_of("_BaseMap") == "base" and pbr.kind_of("_Albedo") == "base" and pbr.kind_of("_MainTex") == "base"
    assert pbr.kind_of("_Roughness") == "roughness" and pbr.kind_of("_Smoothness") == "smoothness" and pbr.kind_of("_Metallic") == "metallic"
    assert pbr.kind_of("_NormalMap") == "normal" and pbr.kind_of("_AO") == "occlusion" and pbr.kind_of("_EmissionMap") == "emission"
    assert pbr.kind_of("_MetallicGlossMap") == "metallicgloss" and pbr.kind_of("x", "Hero_ORM.png") == "orm" and pbr.kind_of("x", "hero_mra.png") == "mra"
    assert pbr.kind_of("tex1", "body_roughness.png") == "roughness" and pbr.kind_of("tex2", "body_c.png") == "base"
    assert pbr.kind_of("tex3", "notes.png") is None


def test_convert_separate_maps(tmp_path):
    d = str(tmp_path)
    t = {"_BaseColor": _img(os.path.join(d, "c.png"), "RGB", (200, 100, 50)),
         "_Metallic": _img(os.path.join(d, "m.png"), "L", 255),
         "_Roughness": _img(os.path.join(d, "r.png"), "L", 51),          # 粗糙 0.2 -> 光滑 0.8
         "_AO": _img(os.path.join(d, "ao.png"), "L", 128),
         "_Emission": _img(os.path.join(d, "e.png"), "RGB", (0, 0, 0))}
    res = pbr.convert(t, d, d, "skin")
    assert res["textures"]["_MainTex"] == "c.png"
    packed = res["textures"]["_OcclusionMap"]
    assert res["textures"]["_MetallicGlossMap"] == packed
    r, g, b, a = Image.open(os.path.join(d, packed)).getpixel((0, 0))
    assert (r, g, b, a) == (255, 128, 0, 204)
    assert res["keywords"][:2] == ["_METALLICSPECGLOSSMAP", "_OCCLUSIONMAP"] and "_EMISSION" in res["keywords"]
    assert res["floats"]["_GlossMapScale"] == 1.0 and res["floats"]["_OcclusionStrength"] == 1.0


def test_convert_packed_sources_and_defaults(tmp_path):
    d = str(tmp_path)
    orm = _img(os.path.join(d, "x_orm.png"), "RGB", (100, 200, 50))   # R 遮蔽 G 粗糙 B 金属
    res = pbr.convert({"tex": orm}, d, d, "armor")
    r, g, b, a = Image.open(os.path.join(d, res["textures"]["_OcclusionMap"])).getpixel((0, 0))
    assert (r, g, b, a) == (50, 100, 0, 55)
    mg = _img(os.path.join(d, "mg.png"), "RGBA", (10, 0, 0, 180))       # Unity Standard：R 金属 A 光滑；没有遮蔽 -> 强度 0
    res = pbr.convert({"_MetallicGlossMap": mg}, d, d, "plate")
    r, g, b, a = Image.open(os.path.join(d, res["textures"]["_OcclusionMap"])).getpixel((0, 0))
    assert (r, g, a) == (10, 255, 180) and res["floats"]["_OcclusionStrength"] == 0.0
    res = pbr.convert({"_MainTex": _img(os.path.join(d, "c2.png"), "RGB", (1, 2, 3))}, d, d, "cloth")
    assert set(res["textures"]) == {"_MainTex"} and res["keywords"] == []        # 只有底色：不生成打包贴图（运行时按材质预设）


def test_convert_normal(tmp_path):
    d = str(tmp_path)
    n = _img(os.path.join(d, "body_normal_dx.png"), "RGB", (128, 100, 255))
    res = pbr.convert({"_NormalMap": n}, d, d, "gun", shader="tempcharacter")
    assert res["textures"]["_BumpMap"].endswith("_normal_gl.png") and "_NORMALMAP" in res["keywords"]
    r, g, b, a = Image.open(os.path.join(d, res["textures"]["_OcclusionMap"])).getpixel((0, 0))   # TempCharacter 的法线变体要连打包贴图一起
    assert (r, g, b, a) == (0, 255, 0, 128) and res["floats"]["_OcclusionStrength"] == 0.0
    assert Image.open(os.path.join(d, res["textures"]["_BumpMap"])).getpixel((0, 0))[1] == 155       # DirectX 绿通道取反
    res = pbr.convert({"_NormalMap": n}, d, d, "body", shader="character")
    assert "_BumpMap" not in res["textures"] and any("没有法线贴图槽" in x for x in res["notes"])


def test_convert_desc_both_forms(tmp_path):
    d = str(tmp_path)
    _img(os.path.join(d, "c.png"), "RGB", (1, 1, 1))
    _img(os.path.join(d, "r.png"), "L", 0)
    arms = {"materials": [{"name": "fpp", "shader": "Lightweight Render Pipeline/M1/Character", "textures": {"_BaseMap": "c.png", "_Roughness": "r.png"}},
                          {"name": "glow", "shader": "GFMod/x/Pulse", "textures": {"_MainTex": "c.png"}}]}
    p = os.path.join(d, "a_build.json")
    json.dump(arms, open(p, "w"))
    pbr.convert_desc(p)
    out = json.load(open(p))
    m = out["materials"][0]
    assert m["textures"]["_MainTex"] == "c.png" and m["textures"]["_OcclusionMap"] == "fpp_packed.png"
    assert m["floats"]["_GlossMapScale"] == 1.0 and "_OCCLUSIONMAP" in m["keywords"]
    assert out["materials"][1]["textures"] == {"_MainTex": "c.png"}                  # mod 自带 shader 不转
    body = {"materials": [{"name": "skin", "texture": "c.png", "textures": [{"slot": "_Roughness", "file": "r.png"}]}]}
    p2 = os.path.join(d, "body.json")
    json.dump(body, open(p2, "w"))
    pbr.convert_desc(p2)
    b = json.load(open(p2))["materials"][0]
    assert b["texture"] == "c.png" and {"slot": "_OcclusionMap", "file": "skin_packed.png"} in b["textures"]
    assert {"name": "_GlossMapScale", "value": 1.0} in b["floats"]


def test_packed_rules_same_everywhere():
    """打包贴图规则：material_rules.json（加载器编进 dll）与 Unity GFModMaterials 同值。"""
    r = pbr.rules()["packed_map"]
    unity = open(os.path.join(MODKIT, "unity", "GFModAssets", "Assets", "Editor", "GFModMaterials.cs"), encoding="utf-8").read()
    shaders = set(re.findall(r'"(Lightweight Render Pipeline/M1/\w+)"', unity.split("PackedShaders", 1)[1].split("};", 1)[0]))
    kws = re.findall(r'"(_\w+)"', unity.split("PackedKeywords =", 1)[1].split("};", 1)[0])
    assert shaders == set(r["shaders"]) and kws == r["keywords"] and r["slot"] == "_OcclusionMap" and r["mirror_slot"] == "_MetallicGlossMap"


def test_sources_agree_with_property_moves():
    """运行时的贴图改名（property_moves）与构建期转换认的来源同组：_BaseMap -> _MainTex 两边都是底色。"""
    for mv in pbr.rules()["property_moves"]:
        if mv["texture"]:
            assert pbr.kind_of(mv["from"]) == pbr.kind_of(mv["to"]) is not None, mv


def test_palette_size_same_in_unity():
    unity = open(os.path.join(MODKIT, "unity", "GFModAssets", "Assets", "Editor", "GFModMaterials.cs"), encoding="utf-8").read()
    m = re.search(r"PaletteMaxSize = (\d+);", unity)
    assert m and int(m.group(1)) == pbr.rules()["texture_import"]["palette_max_size"]


def test_texture_import_note(monkeypatch):
    """底色贴图按色板方式导入（大图、无 mip、Clamp、点采样）：离线核对提示。"""
    from gfassets import herocheck
    info = {"name": "body_c", "w": 2048, "h": 2048, "srgb": True, "mips": 1, "format": 3, "wrap": 1, "filter": 0}
    monkeypatch.setattr(herocheck, "_texture_mean", lambda b, sf, te, uvs: ([0.3, 0.3, 0.3], dict(info)))
    mt = {"m_Name": "skin", "m_ShaderKeywords": "", "m_SavedProperties": {
        "m_TexEnvs": [("_MainTex", {"m_Texture": {"m_FileID": 0, "m_PathID": 5}})], "m_Floats": [], "m_Colors": []}}
    notes = herocheck.material_value_notes(None, None, mt, [])
    assert len(notes) == 1 and "没有 mip、Clamp、点采样" in notes[0]
    info.update(w=64, h=64)
    assert herocheck.material_value_notes(None, None, mt, []) == []          # 色板贴图：本来就这样导入
    info.update(w=1024, h=1024, mips=11, wrap=0, filter=1)
    assert herocheck.material_value_notes(None, None, mt, []) == []


def test_shading_normal_notes():
    """游戏角色 shader 从切线（M1/Character）/ 顶点色（TempCharacter）取光照法线：示例身体网格没有切线，离线核对提示加载器会写平滑法线。"""
    from gfassets import herocheck
    assert herocheck.shading_channel_cos([(0, 1, 0)], []) is None
    assert abs(herocheck.shading_channel_cos([(0, 1, 0), (1, 0, 0)], [(0, 1, 0), (0, 1, 0)]) - 0.5) < 1e-9
    body = os.path.join(MODKIT, "examples", "example_brawler", "assets", "pugilist", "pugilist_body_basic.bundle")
    if not os.path.exists(body):
        pytest.skip("示例身体包不在")
    pytest.importorskip("UnityPy")
    errs, notes = herocheck.check_materials(body, "pugilist_show_home", {})
    assert errs == [] and len(notes) == 1 and "没有切线" in notes[0] and "加载器会写一份平滑法线" in notes[0]
    r = herocheck.MATERIAL_RULES["shading_normal"]
    assert r["channels"]["Lightweight Render Pipeline/M1/Character"] == "tangent" and r["channels"]["Lightweight Render Pipeline/M1/TempCharacter"] == "color"
