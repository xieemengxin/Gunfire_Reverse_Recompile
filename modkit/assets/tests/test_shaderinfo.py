"""Shader 接口读取（gfassets.shaderinfo）：合成的 typetree、替身生成；本地有游戏 shader 包时核对真实数据。"""
import os

import pytest

from gfassets import shaderinfo as si

MODKIT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GAME = os.path.join(MODKIT, "dev", "build", "shaders", "data468")


def _prop(name, t, d=(0, 0, 0, 0), tex="", dim=2, flags=0, attrs=()):
    p = {"m_Name": name, "m_Description": name, "m_Attributes": list(attrs), "m_Type": t, "m_Flags": flags,
         "m_DefTexture": {"m_DefaultName": tex, "m_TexDim": dim}}
    for i in range(4):
        p["m_DefValue[%d]" % i] = d[i]
    return p


def _sub(kw):
    return {"m_KeywordIndices": kw}


def _tree():
    names = [("ENABLE_DISSOLVE", 3), ("_EMISSION", 4), ("UNUSED_KW", 5), ("_ZWrite", 6)]
    fwd = {"m_NameIndices": names, "m_Name": "",
           "progVertex": {"m_SubPrograms": [_sub([]), _sub([3])]}, "progFragment": {"m_SubPrograms": [_sub([]), _sub([3, 4])]},
           "m_State": {"m_Name": "ForwardLit", "m_Tags": {"tags": [("LIGHTMODE", "LightweightForward")]},
                       "zWrite": {"val": 1.0, "name": "_ZWrite"}, "fogStart": {"val": 0.0, "name": "unity_FogStart"},
                       "zTest": {"val": 4.0, "name": "<noninit>"}}}
    outline = {"m_NameIndices": [], "m_Name": "", "progVertex": {"m_SubPrograms": [_sub([])]},
               "progFragment": {"m_SubPrograms": [_sub([])]},
               "m_State": {"m_Name": "", "m_Tags": {"tags": [("LIGHTMODE", "OutLine")]}}}
    return {"m_ParsedForm": {"m_Name": "GFMod/m/S", "m_FallbackName": "", "m_PropInfo": {"m_Props": [
        _prop("_Color", 0, (1, 1, 1, 1)), _prop("_MainTex", 4, tex="white"), _prop("_DissolveAmount", 3, (0.3, 0, 1, 0)),
        _prop("_EdgeColor", 0, (0, 1.2, 6, 0), flags=16), _prop("_Toggle", 2, attrs=["Toggle(ENABLE_DISSOLVE)"])]},
        "m_SubShaders": [{"m_Tags": {"tags": [("RenderPipeline", "LightweightPipeline")]}, "m_Passes": [fwd, outline]}]},
        "platforms": [4]}


def test_shader_info_reads_props_keywords_passes():
    info = si.shader_info(_tree())
    assert [p["name"] for p in info["properties"]] == ["_Color", "_MainTex", "_DissolveAmount", "_EdgeColor", "_Toggle"]
    assert info["properties"][2]["type"] == "Range" and info["properties"][2]["default"] == [0.3, 0, 1, 0]
    assert info["properties"][1]["dim"] == "2D" and info["properties"][1]["texture"] == "white"
    assert info["keywords"] == ["ENABLE_DISSOLVE", "_EMISSION"]                        # 只算编进变体的
    assert [(p["lightmode"], p["keywords"]) for p in info["passes"]] == [("LightweightForward", ["ENABLE_DISSOLVE", "_EMISSION"]),
                                                                       ("OutLine", [])]
    assert info["passes"][0]["state"] == {"zWrite": "_ZWrite"}                        # 雾的内置量、没绑属性的不算
    assert info["subshader_tags"] == [{"RenderPipeline": "LightweightPipeline"}]
    assert info["platforms"] == [4] and info["fragment_variants"] == 3


def test_placeholder_source_copies_property_table():
    info = si.shader_info(_tree())
    src = si.placeholder_source("Lightweight Render Pipeline/M1/Character", info)
    assert 'Shader "Lightweight Render Pipeline/M1/Character"' in src
    assert '_DissolveAmount ("_DissolveAmount", Range(0, 1)) = 0.3' in src
    assert '[HDR] _EdgeColor ("_EdgeColor", Color) = (0,1.2,6,0)' in src
    assert '[Toggle(ENABLE_DISSOLVE)] _Toggle ("_Toggle", Float) = 0' in src
    assert '_MainTex ("_MainTex", 2D) = "white" {}' in src


@pytest.mark.skipif(not os.path.exists(GAME), reason="本地没有游戏 shader 包（dev/build/shaders/data468，从游戏 assetbundles 拷）")
def test_game_character_shader_interface():
    doc = si.read_shaders(GAME, ["Lightweight Render Pipeline/M1/Character"])
    info = doc["shaders"]["Lightweight Render Pipeline/M1/Character"]
    assert doc["unity_version"] == ["2018.4.36f1"]
    assert info["asset"] == "assets/arts/testasset/m1character/m1character.shader"
    assert {"ENABLE_DISSOLVE", "_EMISSION", "ENABLE_HIDE_OUTLINE"} <= set(info["keywords"])
    assert [p["lightmode"] for p in info["passes"]] == ["LightweightForward", "SHADOWCASTER", "OutLine", "HideOutLine", "DepthOnly"]
    assert info["passes"][0]["state"]["rtBlend0.srcBlend"] == "_SrcBlend"
