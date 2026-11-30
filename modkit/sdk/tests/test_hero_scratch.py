"""SDK：从零的英雄（mod 英雄只有这一种）的提取、校验与 client.json。"""
import importlib.util
import json
import os

import pytest

from gfmod_sdk import build as B
from gfmod_sdk.build import build
from gfmod_sdk.extract import DeclarationError, read_declarations
from helpers import fake_compile, make_mod

MODKIT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")

SRC = '''from gfmod import hero, node, skill

@skill(9090, "X", "变身", 0.5)
class Shift:
    class Wait(node.Timer):
        time = 0.2

@skill(9084, "V", "终结", 1.0)
class Ult:
    class Wait(node.Timer):
        time = 0.2

@hero(sid=540, name={"SimpleCN": "拳师"}, slots={"Career": 9090, "Throw": 9084}, model="assets/p"%s)
class H:
    pass
'''

MODEL = {"format": 1, "kind": "hero",
         "bundles": [{"file": "arms.bundle", "prefabs": {"hand": "p_hand"}},
                     {"file": "body.bundle", "prefabs": {"teammate": "p_tm", "show": "p_show"}},
                     {"file": "body/ybot.bundle", "optional": True, "prefabs": {"teammate": "y_tm"}}],
         "hand": {"states": ["Hidden", "FormIdle", "Punch"], "default": "Hidden", "form_idle": "FormIdle"}}


def model_files(model=None, ybot=False):
    files = {"assets/p/model.json": json.dumps(model or MODEL), "assets/p/arms.bundle": "A", "assets/p/body.bundle": "B"}
    if ybot:
        files["assets/p/body/ybot.bundle"] = "Y"
    return files


def build_src(tmp_path, extra="", mod_id="example_brawler", model=None, ybot=False, check=lambda *a: []):
    files = {"logic/h.py": SRC % extra}
    files.update(model_files(model, ybot))
    src = make_mod(tmp_path / "src", mod_id, files=files)
    build(src, tmp_path / "out", fake_compile, hero_check=check)
    return json.loads((tmp_path / "out" / mod_id / "client.json").read_text(encoding="utf-8"))


def test_scratch_client_entry_defaults(tmp_path):
    h = build_src(tmp_path)["heroes"][0]
    assert "base" not in h and h["career"] == 540 and h["shape"] == 10540 and h["start_weapon"] == 1202
    assert h["slots"] == {"Career": 9090, "Throw": 9084, "": 1310}
    assert h["base_attr"] == {"Hp": 6500, "Shield": 6500, "ShieldRate": 10, "ShieldInterval": 300, "MoveSpeed": 500, "Armor": 0}
    assert h["defend"] == 1 and h["career_skills"] == [] and "skills" not in h
    assert h["model"] == {"bundles": [{"file": "assets/p/arms.bundle", "prefabs": {"hand": "p_hand"}},
                                      {"file": "assets/p/body.bundle", "prefabs": {"show": "p_show", "teammate": "p_tm"}}],
                          "hand": {"states": ["Hidden", "FormIdle", "Punch"], "default": "Hidden", "form_idle": "FormIdle"}, "icons": {},
                          "shaders": {"Lightweight Render Pipeline/M1/Character": {
                              "game": {"bundle": "data468", "asset": "assets/arts/testasset/m1character/m1character.shader"}}}}
    assert (tmp_path / "out" / "example_brawler" / "assets" / "p" / "arms.bundle").read_text() == "A"


def test_scratch_optional_bundle_copied_when_present(tmp_path):
    h = build_src(tmp_path, ybot=True)["heroes"][0]
    assert h["model"]["bundles"][2] == {"file": "assets/p/body/ybot.bundle", "prefabs": {"teammate": "y_tm"}, "optional": True}
    assert (tmp_path / "out" / "example_brawler" / "assets" / "p" / "body" / "ybot.bundle").is_file()


def test_scratch_bundle_shader_and_materials_pass_through(tmp_path):
    m = json.loads(json.dumps(MODEL))
    m["bundles"][0]["shader"] = "Lightweight Render Pipeline/M1/Character"
    m["bundles"][1]["materials"] = {"glow": "Lightweight Render Pipeline/M1/TempCharacter"}
    h = build_src(tmp_path, model=m)["heroes"][0]
    assert h["model"]["bundles"][0]["shader"] == "Lightweight Render Pipeline/M1/Character"
    assert h["model"]["bundles"][1]["materials"] == {"glow": "Lightweight Render Pipeline/M1/TempCharacter"}
    assert "shader" not in h["model"]["bundles"][1] and "materials" not in h["model"]["bundles"][0]


def test_scratch_bundle_outline_width_pass_through(tmp_path):
    m = json.loads(json.dumps(MODEL))
    m["bundles"][0]["outline_width"] = 0
    m["bundles"][1]["outline_width"] = 0.012
    h = build_src(tmp_path, model=m)["heroes"][0]
    assert h["model"]["bundles"][0]["outline_width"] == 0 and h["model"]["bundles"][1]["outline_width"] == 0.012
    assert B.HERO_FPP_OUTLINE == 0.004          # 规则 data/material_rules.json（加载器编进 dll，同一份）


def test_scratch_bundle_material_decl(tmp_path):
    m = json.loads(json.dumps(MODEL))
    m["bundles"][1]["outline_width"] = {"teammate": 0.015, "show": 0}
    m["bundles"][1]["material_props"] = {"*": {"_EnableShield": 0, "keywords": {"_EMISSION": False}},
                                         "skin": {"_Glossiness": 0.3, "_Color": [1, 0.9, 0.9, 1], "render": "cutout"}}
    m["bundles"][1]["effect_textures"] = "keep"
    m["bundles"][1]["normalize"] = {"shield_off": False, "pbr_defaults": False, "lighting": "vanilla", "light_probes": "keep", "shading_normals": "keep"}
    m["bundles"][1]["material_props"]["cape"] = {"profile": "cloth"}
    b = build_src(tmp_path, model=m)["heroes"][0]["model"]["bundles"][1]
    assert b["material_props"]["cape"] == {"profile": "cloth"}
    assert b["outline_width"] == {"show": 0, "teammate": 0.015}
    assert b["material_props"]["skin"] == {"_Color": [1.0, 0.9, 0.9, 1.0], "_Glossiness": 0.3, "render": "cutout"}
    assert b["material_props"]["*"] == {"_EnableShield": 0, "keywords": {"_EMISSION": False}}
    assert b["effect_textures"] == "keep" and b["normalize"] == {"light_probes": "keep", "lighting": "vanilla", "pbr_defaults": False, "shading_normals": "keep", "shield_off": False}
    assert "material_props" not in build_src(tmp_path / "again", model=MODEL)["heroes"][0]["model"]["bundles"][1]


@pytest.mark.parametrize("field,value,msg", [
    ("outline_width", {"hand": 0.004}, "不在这个包里"),                       # 包 1 只有 teammate / show
    ("outline_width", {"teammate": 2}, "outline_width"),
    ("material_props", {"*": {"_EnableShieldd": 0}}, "没有属性 _EnableShieldd"),
    ("material_props", {"*": {"_Color": 1}}, "Color 属性"),
    ("material_props", {"*": {"_MainTex": [1, 1, 1, 1]}}, "Texture"),
    ("material_props", {"skin": {"render": "cut"}}, "render"),
    ("material_props", {"skin": {"keywords": {"_EMISSION": 1}}}, "keywords"),
    ("effect_textures", "none", "effect_textures"),
    ("normalize", {"shield": True}, "normalize"),
    ("normalize", {"lighting": "bright"}, "normalize"),
    ("normalize", {"light_probes": "on"}, "normalize"),
    ("normalize", {"shading_normals": "smooth"}, "normalize"),
    ("normalize", {"pbr_defaults": "yes"}, "normalize"),
    ("material_props", {"skin": {"profile": "plastic"}}, "profile"),
])
def test_scratch_bundle_material_decl_errors(tmp_path, field, value, msg):
    m = json.loads(json.dumps(MODEL))
    m["bundles"][1][field] = value
    with pytest.raises(DeclarationError, match=msg):
        build_src(tmp_path, model=m)


@pytest.mark.parametrize("field,value", [("shader", ""), ("shader", 3), ("materials", {"a": ""}), ("materials", ["x"]),
                                         ("outline_width", -0.1), ("outline_width", 2), ("outline_width", "thin"), ("outline_width", True)])
def test_scratch_bundle_shader_errors(tmp_path, field, value):
    m = json.loads(json.dumps(MODEL))
    m["bundles"][0][field] = value
    with pytest.raises(DeclarationError, match=field):
        build_src(tmp_path, model=m)


def test_scratch_model_check_failure_fails_build(tmp_path):
    seen = []

    def check(model_dir, doc, career):
        seen.append((os.path.basename(model_dir), doc["kind"], career))
        return ["arms.bundle[p_hand]: bone 'Bip001 R Finger9' not in the weapon skeleton"]
    with pytest.raises(DeclarationError, match="核对没通过") as e:
        build_src(tmp_path, check=check)
    assert "Finger9" in e.value.message and seen == [("p", "hero", 540)]


@pytest.mark.parametrize("change,msg", [
    (lambda m: m.update(kind="weapon"), "kind"),
    (lambda m: m["bundles"].pop(1), "teammate"),
    (lambda m: m["bundles"][0]["prefabs"].update(face="x"), "不认识的角色"),
    (lambda m: m["bundles"][0].update(file="nope.bundle"), "不存在"),
    (lambda m: m["hand"].update(default="Nope"), "hand.default"),
    (lambda m: m.update(icons={"talent": ["a.png"]}), "3 张"),
    (lambda m: m.update(extra=1), "不认识的键"),
])
def test_scratch_model_errors(tmp_path, change, msg):
    m = json.loads(json.dumps(MODEL))
    change(m)
    with pytest.raises(DeclarationError, match=msg):
        build_src(tmp_path, model=m)


def test_scratch_requires_model(tmp_path):
    src = make_mod(tmp_path / "src", "m", files={"logic/h.py": (SRC % "").replace(', model="assets/p"', "")})
    with pytest.raises(DeclarationError, match="必须写 model="):
        build(src, tmp_path / "out", fake_compile, hero_check=None)


def test_scratch_custom_fields(tmp_path):
    h = build_src(tmp_path, ', career=777, shape=12000, attrs={"HPMax": 8000, "MoveSpeed": 520}, defend="armor", start_weapon=1950, '
                            'career_skills=[9090]')["heroes"][0]
    assert (h["career"], h["shape"], h["start_weapon"], h["defend"], h["career_skills"]) == (777, 12000, 1950, 2, [9090])
    assert h["base_attr"]["Hp"] == 8000 and h["base_attr"]["MoveSpeed"] == 520


@pytest.mark.parametrize("extra,msg", [
    (', career="a"', "career 必须是整数"),
    (', attrs={"HPMax": "x"}', "attrs 必须是"),
    (', defend="magic"', "defend 必须是"),
    (', career_skills=[1, "a"]', "career_skills"),
    (', model=3', "model 必须是"),
])
def test_scratch_extract_errors(tmp_path, extra, msg):
    p = tmp_path / "a.py"
    src = SRC % extra
    if "model=" in extra:
        src = src.replace(', model="assets/p"', "", 1)
    p.write_text(src, encoding="utf-8")
    with pytest.raises(DeclarationError) as e:
        read_declarations(str(p))
    assert msg in e.value.message


def test_scratch_requires_both_slots(tmp_path):
    p = tmp_path / "a.py"
    p.write_text((SRC % "").replace(', slots={"Career": 9090, "Throw": 9084}', ', slots={"Career": 9090}'), encoding="utf-8")
    with pytest.raises(DeclarationError, match="slots="):
        read_declarations(str(p))


@pytest.mark.parametrize("extra,msg", [
    (", career=118", "career 118 超出区间"),
    (", shape=2101", "超出区间"),
    (', attrs={"Hpmax": 1}', "不认识的属性"),
])
def test_scratch_build_errors(tmp_path, extra, msg):
    with pytest.raises(DeclarationError, match=msg):
        build_src(tmp_path, extra)


def test_scratch_class_body_restrictions(tmp_path):
    p = tmp_path / "a.py"
    p.write_text((SRC % "").replace("class H:\n    pass", "class H:\n    m_BaseAttr = {'HPMax': 1}"), encoding="utf-8")
    with pytest.raises(DeclarationError, match="attrs="):
        read_declarations(str(p))
    p.write_text((SRC % "").replace("class H:\n    pass", "class H:\n    m_Career = 5"), encoding="utf-8")
    with pytest.raises(DeclarationError, match="career= / shape="):
        read_declarations(str(p))


def _runtime_hero():
    spec = importlib.util.spec_from_file_location("gfmod_hero_consts", os.path.join(MODKIT, "runtime", "gfmod", "_hero.py"))
    src = open(spec.origin, encoding="utf-8").read()
    ns = {}
    # 只取常量那一段执行（模块本身的 import 依赖运行时包）
    start = src.index("SHAPE_OFFSET = ")
    end = src.index("g_Models = set()")
    exec(src[start:end], ns)
    return ns


def test_constants_match_runtime():
    r = _runtime_hero()
    assert r["SCRATCH_BASE_ATTR"] == B.SCRATCH_BASE_ATTR
    assert r["SHAPE_OFFSET"] == B.HERO_SHAPE_OFFSET and (r["SHAPE_MIN"], r["SHAPE_MAX"]) == B.HERO_SHAPE_RANGE
    assert (r["CAREER_MIN"], r["CAREER_MAX"]) == B.HERO_CAREER_RANGE and r["SCRATCH_START_WEAPON"] == B.HERO_START_WEAPON
    assert r["SCRATCH_PERFORMS"][0] == B.HERO_DASH_SKILL
    from gfmod_sdk import extract
    assert r["DEFEND_TRENDS"] == extract.DEFEND_TRENDS and tuple(r["SLOT_NAMES"]) == extract.SCRATCH_SLOTS


def test_hand_anim_step_normalized_and_checked_against_model(tmp_path):
    src = SRC.replace('''class Shift:
    class Wait(node.Timer):
        time = 0.2''', '''class Shift:
    show = {"start": [{"do": "hand_anim", "state": "Punch"}]}

    class Wait(node.Timer):
        time = 0.2
        show = {"end": [{"do": "hand_anim", "state": "FormIdle", "fade": 0.2}]}''')
    files = {"logic/h.py": src % ""}
    files.update(model_files())
    out = make_mod(tmp_path / "src", "m", files=files)
    build(out, tmp_path / "out", fake_compile, hero_check=lambda *a: [])
    c = json.loads((tmp_path / "out" / "m" / "client.json").read_text(encoding="utf-8"))
    sk = [s for s in c["skills"] if s["sid"] == 9090][0]
    assert sk["show"]["start"] == [{"do": "hand_anim", "state": "Punch", "fade": 0.08, "delay": 0.0}]
    assert sk["nodes"][0]["show"]["end"][0]["fade"] == 0.2
    bad = make_mod(tmp_path / "src2", "m", files=dict(files, **{"logic/h.py": (src % "").replace('"state": "Punch"', '"state": "Nope"')}))
    with pytest.raises(DeclarationError, match="技能手没有这些状态") as e:
        build(bad, tmp_path / "out2", fake_compile, hero_check=lambda *a: [])
    assert "skill 9090 用了 'Nope'" in e.value.message
    # "optional": True 的状态可以不在 hand.states 里（作者自己的手臂提供；没有时客户端跳过，日志 hand-anim skip-missing）
    opt = (src % "").replace('{"do": "hand_anim", "state": "Punch"}', '{"do": "hand_anim", "state": "SlamDive", "fade": 0.05, "optional": True}')
    ok = make_mod(tmp_path / "src3", "m", files=dict(files, **{"logic/h.py": opt}))
    build(ok, tmp_path / "out3", fake_compile, hero_check=lambda *a: [])
    c = json.loads((tmp_path / "out3" / "m" / "client.json").read_text(encoding="utf-8"))
    sk = [s for s in c["skills"] if s["sid"] == 9090][0]
    assert sk["show"]["start"] == [{"do": "hand_anim", "state": "SlamDive", "fade": 0.05, "optional": True, "delay": 0.0}]
    assert "SlamDive" not in c["heroes"][0]["model"]["hand"]["states"]
