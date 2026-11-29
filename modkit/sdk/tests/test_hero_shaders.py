"""英雄模型材质的两类 shader（gfmod_sdk.shaders 与 build 里的声明校验）：游戏 shader 名字表、mod shader 的注册与匹配检查。"""
import json

import pytest

from gfmod_sdk import shaders as SH
from gfmod_sdk.extract import DeclarationError
from test_hero_scratch import MODEL, build_src

CHAR = "Lightweight Render Pipeline/M1/Character"
MOD = "GFMod/example_brawler/Pulse"


def model(**bundle0):
    m = json.loads(json.dumps(MODEL))
    m["bundles"][0].update(bundle0)
    return m


# ---------------------------------------------------------------- 数据文件
def test_game_table_has_character_shaders_with_locations():
    t = SH.game_table()
    assert t["unity_version"] == "2018.4.36f1"
    for name in t["character"]:
        e = t["shaders"][name]
        assert e["bundle"] and e["asset"].endswith((".shader", ".shadergraph")) and e["properties"]
    assert SH.game_shader(CHAR)["asset"] == "assets/arts/testasset/m1character/m1character.shader"
    assert SH.game_shader("Lightweight Render Pipeline/M1/Charactor") is None


def test_interface_refers_only_to_real_character_shader_properties():
    """接口清单里每个特效要的属性 / 关键字，游戏的 M1/Character 自己都有（清单不能凭空多要）。"""
    iface = SH.interface()
    char = SH.game_shader(CHAR)
    props = {p["name"]: p for p in char["properties"]}
    for eff in iface["effects"]:
        for name, t in eff.get("properties", {}).items():
            assert name in props, (eff["id"], name)
            assert SH.compatible(t, props[name]["type"], props[name].get("dim")), (eff["id"], name)
        for k in eff.get("keywords", []):
            assert k in char["keywords"], (eff["id"], k)
    errs, _ = SH.match(dict(char, fragment_variants=1), [iface["unity_version"]])
    assert errs == []                                    # 游戏自己的角色 shader 当然匹配


# ---------------------------------------------------------------- 匹配检查
def _good():
    char = SH.game_shader(CHAR)
    return {"properties": [dict(p) for p in char["properties"]], "keywords": list(char["keywords"]),
            "passes": [dict(p) for p in char["passes"]], "subshader_tags": [{"RenderPipeline": "LightweightPipeline"}],
            "platforms": [4], "fragment_variants": 64}


def test_match_failures_name_the_effect():
    iface = SH.interface()
    eff = next(e for e in iface["effects"] if e.get("properties"))
    prop = sorted(eff["properties"])[0]
    info = _good()
    info["properties"] = [p for p in info["properties"] if p["name"] != prop]
    errs, _ = SH.match(info, ["2018.4.36f1"])
    assert len(errs) >= 1 and any(eff["name"] in e and prop in e for e in errs)

    kw_eff = next(e for e in iface["effects"] if e.get("keywords"))
    info = _good()
    info["keywords"] = [k for k in info["keywords"] if k != kw_eff["keywords"][0]]
    errs, _ = SH.match(info, ["2018.4.36f1"])
    assert any(kw_eff["keywords"][0] in e and "multi_compile" in e for e in errs)

    info = _good()
    p = next(p for p in info["properties"] if p["name"] == prop)
    p["type"] = "Texture" if p["type"] != "Texture" else "Float"
    errs, _ = SH.match(info, ["2018.4.36f1"])
    assert any("类型" in e and prop in e for e in errs)


def test_match_render_state_bindings():
    info = _good()
    fwd = next(p for p in info["passes"] if p["lightmode"] == "LightweightForward")
    fwd["state"] = {k: v for k, v in fwd["state"].items() if not k.startswith("rtBlend0")}      # Blend 写死了
    errs, _ = SH.match(info, ["2018.4.36f1"])
    assert any("半透明" in e and "Blend 源" in e and "_SrcBlend" in e for e in errs), errs


@pytest.mark.parametrize("change,msg", [
    (lambda i, v: v.__setitem__(0, "2019.4.1f1"), "Unity 版本"),
    (lambda i, v: i.__setitem__("platforms", [5]), "Direct3D 11"),
    (lambda i, v: i.__setitem__("fragment_variants", 0), "编译"),
    (lambda i, v: i.__setitem__("subshader_tags", [{"RenderPipeline": "HDRenderPipeline"}]), "RenderPipeline"),
    (lambda i, v: i.__setitem__("passes", [p for p in i["passes"] if p["lightmode"] != "LightweightForward"]), "LightweightForward"),
])
def test_match_pipeline_rules(change, msg):
    info, ver = _good(), ["2018.4.36f1"]
    change(info, ver)
    errs, _ = SH.match(info, ver)
    assert any(msg in e for e in errs), errs


def test_match_optional_passes_only_warn():
    info = _good()
    info["passes"] = [p for p in info["passes"] if p["lightmode"] == "LightweightForward"]
    errs, warns = SH.match(info, ["2018.4.36f1"])
    assert not any("OutLine" in e for e in errs) and any("OutLine" in w for w in warns)


def test_compatible_type_classes():
    assert SH.compatible("Float", "Range") and SH.compatible("Color", "Vector") and SH.compatible("Texture", "Texture", "2D")
    assert not SH.compatible("Float", "Color") and not SH.compatible("Texture", "Texture", "Cube")


def test_mod_name_rules():
    assert SH.check_mod_name(MOD, "example_brawler") is None
    assert "GFMod/example_brawler/" in SH.check_mod_name("GFMod/other/Pulse", "example_brawler")
    assert "游戏自己的" in SH.check_mod_name(CHAR, "example_brawler")
    assert SH.check_mod_name("GFMod/example_brawler/", "example_brawler") is not None


# ---------------------------------------------------------------- model.json 声明
def test_game_shader_names_are_checked(tmp_path):
    with pytest.raises(DeclarationError, match="既不是游戏 shader") as e:
        build_src(tmp_path, model=model(shader="Lightweight Render Pipeline/M1/Charactor"))
    assert "M1/Character" in e.value.message                       # 给出相近的名字
    with pytest.raises(DeclarationError, match="materials"):
        build_src(tmp_path, model=model(materials={"glow": "M1/Nope"}))


def test_game_shaders_resolved_into_client_json(tmp_path):
    h = build_src(tmp_path, model=model(materials={"glow": "Lightweight Render Pipeline/M1/TempCharacter"}))["heroes"][0]
    sh = h["model"]["shaders"]
    assert sh[CHAR]["game"]["bundle"] == "data468"
    assert sh["Lightweight Render Pipeline/M1/TempCharacter"]["game"]["asset"].endswith("m1tempcharacter.shader")


def test_mod_shader_registration_and_check(tmp_path):
    seen = []

    def check(path, name):
        seen.append((path.replace("\\", "/").rsplit("/", 2)[-2:], name))
        return [], ["没有 LightMode=OutLine 的 pass：没有描边"]
    m = model(shaders=[{"name": MOD, "file": "arms.bundle"}], materials={"pugilist_gauntlet": MOD})
    files = {"logic/h.py": None}
    from test_hero_scratch import SRC, model_files
    from gfmod_sdk.build import build
    from helpers import fake_compile, make_mod
    files = {"logic/h.py": SRC % ""}
    files.update(model_files(m))
    src = make_mod(tmp_path / "src", "example_brawler", files=files)
    build(src, tmp_path / "out", fake_compile, hero_check=lambda *a: [], shader_check=check)
    h = json.loads((tmp_path / "out" / "example_brawler" / "client.json").read_text(encoding="utf-8"))["heroes"][0]
    assert seen == [(["p", "arms.bundle"], MOD)]
    assert h["model"]["shaders"][MOD] == {"mod": "assets/p/arms.bundle"}
    assert h["model"]["bundles"][0]["materials"] == {"pugilist_gauntlet": MOD}


def test_mod_shader_check_failure_fails_build(tmp_path):
    from test_hero_scratch import SRC, model_files
    from gfmod_sdk.build import build
    from helpers import fake_compile, make_mod
    m = model(shaders=[{"name": MOD, "file": "arms.bundle"}], materials={"g": MOD})
    files = {"logic/h.py": SRC % ""}
    files.update(model_files(m))
    src = make_mod(tmp_path / "src", "example_brawler", files=files)
    with pytest.raises(DeclarationError, match="不匹配") as e:
        build(src, tmp_path / "out", fake_compile, hero_check=lambda *a: [],
              shader_check=lambda p, n: (["影响「受击闪白」：缺 属性 _EdgeColor（Color）"], []))
    assert "_EdgeColor" in e.value.message


@pytest.mark.parametrize("shaders,msg", [
    ([{"name": "GFMod/other/Pulse", "file": "arms.bundle"}], "GFMod/example_brawler/"),
    ([{"name": CHAR, "file": "arms.bundle"}], "游戏自己的"),
    ([{"name": MOD, "file": "arms.bundle"}, {"name": MOD, "file": "body.bundle"}], "注册了两次"),
    ([{"name": MOD}], r"\[\{name, file\}\]"),
    ([{"name": MOD, "file": "nope.bundle"}], "不存在"),
])
def test_mod_shader_registration_errors(tmp_path, shaders, msg):
    with pytest.raises(DeclarationError, match=msg):
        build_src(tmp_path, model=model(shaders=shaders))


def test_mod_shader_registered_at_model_top_level(tmp_path):
    m = model(materials={"g": MOD})
    m["shaders"] = [{"name": MOD, "file": "body.bundle"}]
    from test_hero_scratch import SRC, model_files
    from gfmod_sdk.build import build
    from helpers import fake_compile, make_mod
    files = {"logic/h.py": SRC % ""}
    files.update(model_files(m))
    src = make_mod(tmp_path / "src", "example_brawler", files=files)
    build(src, tmp_path / "out", fake_compile, hero_check=lambda *a: [], shader_check=lambda p, n: ([], []))
    h = json.loads((tmp_path / "out" / "example_brawler" / "client.json").read_text(encoding="utf-8"))["heroes"][0]
    assert h["model"]["shaders"][MOD] == {"mod": "assets/p/body.bundle"}
