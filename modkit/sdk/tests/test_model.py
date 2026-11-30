import hashlib
import json
import os

import pytest

from gfmod_sdk import cli
from gfmod_sdk.build import build
from gfmod_sdk.extract import DeclarationError, read_declarations
from glbhelpers import glb, make_glb, quad_prim
from helpers import fake_compile, make_mod
from gfmod_sdk.mesh import read_gfmesh

PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 16
PNG2 = b"\x89PNG\r\n\x1a\n" + b"y" * 16


def sha1(b):
    return hashlib.sha1(b).hexdigest()


def doc(**kw):
    d = {"format": 1, "motion": 1002,
         "materials": {"1002": {"textures": {"_MainTex": "textures/c.png"}}}}
    d.update(kw)
    return d


def model_mod(tmp_path, model_json, files=None, decl='model="assets/m"', model_json_raw=None):
    src = make_mod(tmp_path / "s", files={
        "logic/a.py": '@weapon(sid=1903, template=1002, name="n", fire={0: {"skill": 9002, "trigger": "TRIGGER_AUTO"}}, stats={"Att": 1, "AttSpeed": 1}, %s)\nclass P: pass\n' % decl})
    m = src / "assets" / "m"
    m.mkdir(parents=True, exist_ok=True)
    if model_json_raw is not None:
        (m / "model.json").write_text(model_json_raw, encoding="utf-8")
    elif model_json is not None:
        (m / "model.json").write_text(json.dumps(model_json), encoding="utf-8")
    for rel, data in (files if files is not None else {"textures/c.png": PNG}).items():
        p = m / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    return src


def built(tmp_path, src):
    out = tmp_path / "o"
    build(str(src), str(out), fake_compile)
    return out, json.loads((out / "example_gun/client.json").read_text(encoding="utf-8"))


def fails(tmp_path, src, msg):
    with pytest.raises(DeclarationError) as e:
        build(str(src), str(tmp_path / "o"), fake_compile)
    assert msg in str(e.value) and e.value.lineno == 1, str(e.value)
    assert not (tmp_path / "o").exists()


# ---- 声明 ----

def test_model_declaration_parsed(tmp_path):
    p = tmp_path / "a.py"
    p.write_text('@weapon(1903, None, "n", None, None, "assets/m", template=1002, fire={0: {"skill": 9002, "trigger": "TRIGGER_AUTO"}}, stats={"Att": 1, "AttSpeed": 1})\nclass P: pass\n', encoding="utf-8")
    assert read_declarations(str(p))[0]["model"] == "assets/m"
    p.write_text('@weapon(sid=1903, template=1002, name="n", fire={0: {"skill": 9002, "trigger": "TRIGGER_AUTO"}}, stats={"Att": 1, "AttSpeed": 1})\nclass P: pass\n', encoding="utf-8")
    assert read_declarations(str(p))[0]["model"] is None


@pytest.mark.parametrize("val", ['5', '""', '["a"]'])
def test_model_must_be_nonempty_string(tmp_path, val):
    p = tmp_path / "a.py"
    p.write_text('@weapon(sid=1903, template=1002, name="n", fire={0: {"skill": 9002, "trigger": "TRIGGER_AUTO"}}, stats={"Att": 1, "AttSpeed": 1}, model=%s)\nclass P: pass\n' % val, encoding="utf-8")
    with pytest.raises(DeclarationError) as e:
        read_declarations(str(p))
    assert "model" in str(e.value) and e.value.lineno == 1


def test_look_param_is_rejected_with_hint(tmp_path):
    p = tmp_path / "a.py"
    p.write_text('@weapon(sid=1903, template=1002, name="n", fire={0: {"skill": 9002, "trigger": "TRIGGER_AUTO"}}, stats={"Att": 1, "AttSpeed": 1}, look={"icon": "x.png"})\nclass P: pass\n', encoding="utf-8")
    with pytest.raises(DeclarationError) as e:
        read_declarations(str(p))
    assert "已改为 model=" in str(e.value) and e.value.lineno == 1


# ---- 构建：产物 ----

def test_client_json_full_content_and_copy_scope(tmp_path):
    j = doc(icon="icon.png",
            materials={"b": {"textures": {"_MainTex": "textures/c.png", "_BumpMap": "./textures/n.png"}},
                       "a": {"textures": {"_EmissionMap": "textures/s.png"}}},
            textures={"textures/c.png": {"srgb": True}, "textures/n.png": {"srgb": False}, "textures/s.png": {}})
    src = model_mod(tmp_path, j, {"textures/c.png": PNG, "textures/n.png": PNG, "textures/s.png": PNG,
                                  "icon.png": PNG, "textures/unused.png": PNG, "reference/big.png": PNG})
    out, c = built(tmp_path, src)
    assert c["weapons"][0]["model"] == {
        "motion": 1002, "icon": "assets/m/icon.png", "meshes": {},
        "materials": {
            "a": {"_EmissionMap": {"file": "assets/m/textures/s.png", "srgb": True}},
            "b": {"_BumpMap": {"file": "assets/m/textures/n.png", "srgb": False},
                  "_MainTex": {"file": "assets/m/textures/c.png", "srgb": True}}}}
    got = sorted(os.path.relpath(os.path.join(r, f), out / "example_gun").replace(os.sep, "/")
                 for r, _, fs in os.walk(out / "example_gun" / "assets") for f in fs)
    assert got == ["assets/m/icon.png", "assets/m/textures/c.png", "assets/m/textures/n.png", "assets/m/textures/s.png"]
    assert not (out / "example_gun/assets/m/model.json").exists()


def test_no_model_gives_null(tmp_path):
    src = make_mod(tmp_path / "s")
    _, c = built(tmp_path, src)
    assert c["weapons"][0]["model"] is None


def test_unchanged_entries_are_dropped(tmp_path):
    j = doc(icon="icon.png",
            materials={"m": {"textures": {"_MainTex": "textures/c.png", "_MetallicGlossMap": "textures/s.png"}},
                       "untouched": {"textures": {"_MainTex": "textures/s.png"}}},
            textures={"textures/c.png": {"srgb": True, "origin": sha1(PNG)},      # 未改
                      "textures/s.png": {"srgb": False, "origin": sha1(PNG)},     # 内容与 origin 不同：已改
                      "icon.png": {"origin": sha1(PNG)}})                          # 图标未改
    src = model_mod(tmp_path, j, {"textures/c.png": PNG, "textures/s.png": PNG2, "icon.png": PNG})
    out, c = built(tmp_path, src)
    assert c["weapons"][0]["model"] == {
        "motion": 1002, "icon": None, "meshes": {},
        "materials": {"m": {"_MetallicGlossMap": {"file": "assets/m/textures/s.png", "srgb": False}},
                      "untouched": {"_MainTex": {"file": "assets/m/textures/s.png", "srgb": False}}}}
    assert not (out / "example_gun/assets/m/textures/c.png").exists()
    assert not (out / "example_gun/assets/m/icon.png").exists()
    assert (out / "example_gun/assets/m/textures/s.png").read_bytes() == PNG2


def test_all_unchanged_still_outputs_model(tmp_path):
    j = doc(textures={"textures/c.png": {"origin": sha1(PNG)}})
    src = model_mod(tmp_path, j)
    out, c = built(tmp_path, src)
    assert c["weapons"][0]["model"] == {"motion": 1002, "icon": None, "materials": {}, "meshes": {}}
    assert not (out / "example_gun/assets").exists()


def test_missing_origin_or_meta_counts_as_changed(tmp_path):
    j = doc(materials={"m": {"textures": {"_MainTex": "textures/c.png", "_BumpMap": "textures/n.png"}}},
            textures={"textures/c.png": {"srgb": False}})          # 有条目但无 origin；n.png 无条目
    src = model_mod(tmp_path, j, {"textures/c.png": PNG, "textures/n.png": PNG})
    _, c = built(tmp_path, src)
    assert c["weapons"][0]["model"]["materials"] == {"m": {
        "_BumpMap": {"file": "assets/m/textures/n.png", "srgb": True},
        "_MainTex": {"file": "assets/m/textures/c.png", "srgb": False}}}


def test_materials_may_be_omitted_or_empty(tmp_path):
    j = {"format": 1, "motion": 1005}
    _, c = built(tmp_path, model_mod(tmp_path, j, {}))
    assert c["weapons"][0]["model"] == {"motion": 1005, "icon": None, "materials": {}, "meshes": {}}


def test_two_weapons_share_model_dir_copy_once(tmp_path):
    src = model_mod(tmp_path, doc())
    (src / "logic/b.py").write_text('@weapon(sid=1904, template=1002, name="m", fire={0: {"skill": 9002, "trigger": "TRIGGER_AUTO"}}, stats={"Att": 1, "AttSpeed": 1}, model="assets/m/")\nclass Q: pass\n',
                                    encoding="utf-8")
    out, c = built(tmp_path, src)
    assert [w["model"]["motion"] for w in c["weapons"]] == [1002, 1002]
    assert (out / "example_gun/assets/m/textures/c.png").exists()


# ---- 构建：网格 ----

GLB = make_glb(lambda b: [quad_prim(b)])
GLB_NO_NORMALS = make_glb(lambda b: [quad_prim(b, normals=None)])


def test_meshes_are_converted_and_glb_not_shipped(tmp_path):
    j = doc(meshes={"zeta": "meshes/z.glb", "weapon_1002": "meshes/weapon_1002.glb", "w@x": "./meshes/sub/w.glb"})
    src = model_mod(tmp_path, j, {"textures/c.png": PNG, "meshes/z.glb": GLB, "meshes/weapon_1002.glb": GLB,
                                  "meshes/sub/w.glb": GLB, "meshes/unused.glb": GLB})
    out, c = built(tmp_path, src)
    assert c["weapons"][0]["model"]["meshes"] == {
        "w@x": "assets/m/meshes/sub/w.gfmesh", "weapon_1002": "assets/m/meshes/weapon_1002.gfmesh",
        "zeta": "assets/m/meshes/z.gfmesh"}
    assert list(c["weapons"][0]["model"]["meshes"]) == sorted(c["weapons"][0]["model"]["meshes"])
    got = sorted(os.path.relpath(os.path.join(r, f), out / "example_gun").replace(os.sep, "/")
                 for r, _, fs in os.walk(out / "example_gun" / "assets") for f in fs)
    assert [g for g in got if "meshes" in g] == ["assets/m/meshes/sub/w.gfmesh", "assets/m/meshes/weapon_1002.gfmesh",
                                                   "assets/m/meshes/z.gfmesh"]
    r = read_gfmesh(str(out / "example_gun/assets/m/meshes/z.gfmesh"))
    assert r["vertex_count"] == 4 and r["submeshes"] == [[2, 1, 0, 3, 2, 0]]


def test_unchanged_mesh_is_dropped_by_origin(tmp_path):
    other = make_glb(lambda b: [quad_prim(b, pos=[(0, 0, 0), (2, 0, 0), (2, 2, 0), (0, 2, 0)])])
    j = doc(meshes={"a": "meshes/a.glb", "b": "meshes/b.glb", "c": "meshes/c.glb"},
            mesh_origins={"meshes/a.glb": sha1(GLB).upper(), "meshes/b.glb": sha1(GLB)})   # a 未改；b 的 origin 与内容不同
    src = model_mod(tmp_path, j, {"textures/c.png": PNG, "meshes/a.glb": GLB, "meshes/b.glb": other, "meshes/c.glb": GLB})
    out, c = built(tmp_path, src)
    assert c["weapons"][0]["model"]["meshes"] == {"b": "assets/m/meshes/b.gfmesh", "c": "assets/m/meshes/c.gfmesh"}
    assert not (out / "example_gun/assets/m/meshes/a.gfmesh").exists()


def test_mesh_only_model_without_textures(tmp_path):
    j = {"format": 1, "motion": 1002, "meshes": {"k": "m.glb"}}
    out, c = built(tmp_path, model_mod(tmp_path, j, {"m.glb": GLB}))
    assert c["weapons"][0]["model"] == {"motion": 1002, "icon": None, "materials": {}, "meshes": {"k": "assets/m/m.gfmesh"}}
    assert (out / "example_gun/assets/m/m.gfmesh").read_bytes()[:8] == b"GFMESH1\0"


def test_two_weapons_share_mesh_output(tmp_path):
    src = model_mod(tmp_path, doc(meshes={"k": "m.glb"}), {"textures/c.png": PNG, "m.glb": GLB})
    (src / "logic/b.py").write_text('@weapon(sid=1904, template=1002, name="m", fire={0: {"skill": 9002, "trigger": "TRIGGER_AUTO"}}, stats={"Att": 1, "AttSpeed": 1}, model="assets/m/")\nclass Q: pass\n', encoding="utf-8")
    out, c = built(tmp_path, src)
    assert [w["model"]["meshes"] for w in c["weapons"]] == [{"k": "assets/m/m.gfmesh"}] * 2


def test_mesh_conversion_error_is_reported_with_key_and_file(tmp_path):
    src = model_mod(tmp_path, doc(meshes={"gun": "meshes/g.glb"}), {"textures/c.png": PNG, "meshes/g.glb": GLB_NO_NORMALS})
    with pytest.raises(DeclarationError) as e:
        build(str(src), str(tmp_path / "o"), fake_compile)
    msg = str(e.value)
    assert "gun" in msg and "meshes/g.glb" in msg and "法线" in msg and e.value.lineno == 1
    assert not (tmp_path / "o").exists()


# ---- 构建：非法输入 ----

BAD = [
    ('model="../outside"', doc(), None, "mod 目录"),
    ('model="/abs"', doc(), None, "相对路径"),
    ('model="assets/nope"', doc(), None, "不存在"),
    ('model="assets/m"', None, None, "model.json"),
    ('model="assets/m"', "[]", None, "JSON 对象"),
    ('model="assets/m"', "{not json", None, "无法读取"),
    ('model="assets/m"', doc(format=2), None, "format"),
    ('model="assets/m"', doc(format=True), None, "format"),
    ('model="assets/m"', {"motion": 1002}, None, "format"),
    ('model="assets/m"', doc(motion=1000), None, "motion"),
    ('model="assets/m"', doc(motion=2000), None, "motion"),
    ('model="assets/m"', doc(motion="1002"), None, "motion"),
    ('model="assets/m"', doc(motion=True), None, "motion"),
    ('model="assets/m"', {"format": 1}, None, "motion"),
    ('model="assets/m"', doc(extra=1), None, "不认识的键"),
    ('model="assets/m"', doc(materials=[]), None, "materials"),
    ('model="assets/m"', doc(materials={"m": []}), None, "材质"),
    ('model="assets/m"', doc(materials={"m": {"textures": []}}), None, "textures"),
    ('model="assets/m"', doc(materials={"m": {"tex": {}}}), None, "材质"),
    ('model="assets/m"', doc(materials={"m": {"textures": {"_MainTex": 5}}}), None, "路径"),
    ('model="assets/m"', doc(materials={"m": {"textures": {"_MainTex": ""}}}), None, "路径"),
    ('model="assets/m"', doc(materials={"m": {"textures": {"": "textures/c.png"}}}), None, "贴图槽"),
    ('model="assets/m"', doc(materials={"m": {"textures": {"_MainTex": "textures/none.png"}}}), None, "不存在"),
    ('model="assets/m"', doc(materials={"m": {"textures": {"_MainTex": "../x.png"}}}), None, "不能超出"),
    ('model="assets/m"', doc(materials={"m": {"textures": {"_MainTex": "textures/../../x.png"}}}), None, "不能超出"),
    ('model="assets/m"', doc(materials={"m": {"textures": {"_MainTex": "/etc/x.png"}}}), None, "相对路径"),
    ('model="assets/m"', doc(materials={"m": {"textures": {"_MainTex": "textures/c.png"}}}),
     {"textures/c.png": b"nope"}, "不是 PNG"),
    ('model="assets/m"', doc(icon=3), None, "icon"),
    ('model="assets/m"', doc(icon="missing.png"), None, "不存在"),
    ('model="assets/m"', doc(icon="../i.png"), None, "不能超出"),
    ('model="assets/m"', doc(textures=[]), None, "textures"),
    ('model="assets/m"', doc(textures={"textures/c.png": 1}), None, "字典"),
    ('model="assets/m"', doc(textures={"textures/c.png": {"srgb": 1}}), None, "srgb"),
    ('model="assets/m"', doc(textures={"textures/c.png": {"origin": 5}}), None, "origin"),
    ('model="assets/m"', doc(textures={"textures/c.png": {"x": 1}}), None, "不认识的键"),
    ('model="assets/m"', doc(textures={"../c.png": {}}), None, "不能超出"),
    ('model="assets/m"', doc(meshes=[]), None, "meshes"),
    ('model="assets/m"', doc(meshes={"": "a.glb"}), None, "meshes"),
    ('model="assets/m"', doc(meshes={"k": 5}), None, "meshes"),
    ('model="assets/m"', doc(meshes={"k": "none.glb"}), None, "不存在"),
    ('model="assets/m"', doc(meshes={"k": "../x.glb"}), None, "不能超出"),
    ('model="assets/m"', doc(meshes={"k": "/abs.glb"}), None, "相对路径"),
    ('model="assets/m"', doc(meshes={"k": "textures/c.png"}), None, "不是 glb"),
    ('model="assets/m"', doc(meshes={"k": "a.glb"}, mesh_origins=[]), {"a.glb": GLB, "textures/c.png": PNG}, "mesh_origins"),
    ('model="assets/m"', doc(meshes={"k": "a.glb"}, mesh_origins={"a.glb": 5}), {"a.glb": GLB, "textures/c.png": PNG}, "mesh_origins"),
    ('model="assets/m"', doc(meshes={"k": "a.glb"}, mesh_origins={"../a.glb": "x"}), {"a.glb": GLB, "textures/c.png": PNG}, "不能超出"),
    ('model="assets/m"', doc(meshes={"k": "a.glb"}), {"a.glb": b"glTF-but-garbage", "textures/c.png": PNG}, "转换失败"),
]


@pytest.mark.parametrize("decl,mj,files,msg", BAD)
def test_model_errors(tmp_path, decl, mj, files, msg):
    if isinstance(mj, str):
        src = model_mod(tmp_path, None, decl=decl, model_json_raw=mj)
    else:
        src = model_mod(tmp_path, mj, files, decl=decl)
        if mj is None:
            pass
    fails(tmp_path, src, msg)


def test_symlink_escape_rejected(tmp_path):
    outside = tmp_path / "outside.png"
    outside.write_bytes(PNG)
    src = model_mod(tmp_path, doc(), {})
    link = src / "assets/m/textures"
    link.mkdir(parents=True)
    os.symlink(str(outside), str(link / "c.png"))
    fails(tmp_path, src, "不能超出")


# ---- gfmod export weapon ----

def test_export_command_calls_gfassets(tmp_path, monkeypatch, capsys):
    calls = []

    class FakeEW:
        @staticmethod
        def run(model, out, index_path, cache):
            calls.append((model, out, index_path, cache))
            os.makedirs(out, exist_ok=True)
            open(os.path.join(out, "model.json"), "w").write("{}")
            return 0

    class FakePaths:
        INDEX_PATH = "IDX"
        CACHE_DIR = "CACHE"

    monkeypatch.setattr(cli, "_load_gfassets", lambda what="weapon": (FakeEW, FakePaths))
    out = tmp_path / "proto3"
    assert cli.main(["export", "weapon", "1002", "-o", str(out)]) == 0
    assert calls == [("1002", str(out), "IDX", "CACHE")]
    assert "model=" in capsys.readouterr().out
    # 非空目录拒绝覆盖
    assert cli.main(["export", "weapon", "1002", "-o", str(out)]) == 1
    assert len(calls) == 1


def test_export_command_reports_missing_unitypy(tmp_path, monkeypatch, capsys):
    from gfmod_sdk.errors import BuildError

    def boom(what="weapon"):
        raise BuildError("无法加载导出工具（No module named 'UnityPy'）。请先安装: pip install UnityPy")

    monkeypatch.setattr(cli, "_load_gfassets", boom)
    assert cli.main(["export", "weapon", "1002", "-o", str(tmp_path / "x")]) == 1
    assert "UnityPy" in capsys.readouterr().err


def test_load_gfassets_import_failure_is_friendly(monkeypatch):
    import builtins
    real = builtins.__import__

    def fake(name, *a, **k):
        if name.startswith("gfassets"):
            raise ImportError("No module named 'UnityPy'")
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", fake)
    from gfmod_sdk.errors import BuildError
    with pytest.raises(BuildError) as e:
        cli._load_gfassets()
    assert "UnityPy" in str(e.value)


# ---- 资源包（Unity 档）----

BUNDLE = b"UnityFS\x00" + b"x" * 32


def test_bundle_is_copied_and_listed(tmp_path):
    src = model_mod(tmp_path, doc(bundle={"file": "g.bundle", "animations": {"b": "y", "a": "x"}, "prefabs": {"1002_TPP": "p"}}),
                    {"g.bundle": BUNDLE, "textures/c.png": PNG})
    out, c = built(tmp_path, src)
    m = c["weapons"][0]["model"]
    assert m["bundle"] == {"file": "assets/m/g.bundle", "animations": {"a": "x", "b": "y"}, "prefabs": {"1002_TPP": "p"}}
    assert list(m["bundle"]["animations"]) == ["a", "b"]
    assert (out / "example_gun/assets/m/g.bundle").read_bytes() == BUNDLE


def test_bundle_material_decl(tmp_path):
    """武器 / 怪物资源包预制体的材质声明：目标 shader（写 shaders 表给加载器取）与同英雄的四个键，角色 = 模板预制体名。"""
    temp = "Lightweight Render Pipeline/M1/TempCharacter"
    src = model_mod(tmp_path, doc(bundle={"file": "g.bundle", "prefabs": {"1002": "p", "1002_TPP": "q"}, "shader": temp,
                                          "materials": {"glow": "Lightweight Render Pipeline/M1/Character"},
                                          "outline_width": {"1002": 0.004}, "material_props": {"*": {"_EnableShield": 0}},
                                          "effect_textures": "keep", "normalize": {"shield_off": True}}),
                    {"g.bundle": BUNDLE, "textures/c.png": PNG})
    b = built(tmp_path, src)[1]["weapons"][0]["model"]["bundle"]
    assert b["shader"] == temp and b["materials"] == {"glow": "Lightweight Render Pipeline/M1/Character"}
    assert b["shaders"][temp] == {"game": {"bundle": "data468", "asset": "assets/arts/testasset/m1tempcharacter/m1tempcharacter.shader"}}
    assert b["outline_width"] == {"1002": 0.004} and b["material_props"] == {"*": {"_EnableShield": 0}}
    assert b["effect_textures"] == "keep" and b["normalize"] == {"shield_off": True}


@pytest.mark.parametrize("extra,msg", [
    ({"shader": "M1/Nope"}, "不是游戏 shader"),
    ({"materials": {"glow": "Lightweight Render Pipeline/M1/Charactr"}}, "是不是"),
    ({"outline_width": {"1003": 0.004}}, "不在这个包里"),
    ({"material_props": {"*": {"_NoSuchProp": 1}}}, "没有属性"),
    ({"material_props": {"*": {"_BumpScale": 1}}}, None),                      # 武器模板 TempCharacter 有：没声明 shader 时按并集核对
])
def test_bundle_material_decl_checks(tmp_path, extra, msg):
    bundle = dict({"file": "g.bundle", "prefabs": {"1002": "p"}}, **extra)
    src = model_mod(tmp_path, doc(bundle=bundle), {"g.bundle": BUNDLE, "textures/c.png": PNG})
    if msg is None:
        built(tmp_path, src)
    else:
        fails(tmp_path, src, msg)


def test_no_bundle_key_when_not_declared(tmp_path):
    out, c = built(tmp_path, model_mod(tmp_path, doc()))
    assert "bundle" not in c["weapons"][0]["model"]


@pytest.mark.parametrize("bundle,files,msg", [
    ("x", {}, "字典"),
    ({"file": "g.bundle", "animations": {"a": "x"}}, {}, "不存在"),
    ({"file": "g.bundle", "animations": {"a": "x"}}, {"g.bundle": b"not a bundle"}, "不是 Unity 资源包"),
    ({"file": "../g.bundle", "animations": {"a": "x"}}, {}, "不能超出"),
    ({"file": "g.bundle"}, {"g.bundle": BUNDLE}, "至少"),
    ({"file": "g.bundle", "animations": {"a": 1}}, {"g.bundle": BUNDLE}, "animations"),
    ({"file": "g.bundle", "prefabs": ["p"]}, {"g.bundle": BUNDLE}, "prefabs"),
    ({"file": "g.bundle", "animations": {"a": "x"}, "clips": {}}, {"g.bundle": BUNDLE}, "不认识的键"),
])
def test_bundle_errors(tmp_path, bundle, files, msg):
    fails(tmp_path, model_mod(tmp_path, doc(bundle=bundle), dict(files, **{"textures/c.png": PNG})), msg)


# ---- 节点调整 ----

def test_nodes_pass_through_normalized(tmp_path):
    out, c = built(tmp_path, model_mod(tmp_path, doc(nodes={"1002/1002_Right/Home/muzzle": {"position": [1, 2.5, 3]},
                                                            "1002/1002_Left/Home/muzzle": {"scale": [1, 1, 1], "rotation": [0, 0, 0, 1]}})))
    n = c["weapons"][0]["model"]["nodes"]
    assert list(n) == ["1002/1002_Left/Home/muzzle", "1002/1002_Right/Home/muzzle"]
    assert n["1002/1002_Right/Home/muzzle"] == {"position": [1.0, 2.5, 3.0]}
    assert list(n["1002/1002_Left/Home/muzzle"]) == ["rotation", "scale"]


def test_no_nodes_key_when_not_declared(tmp_path):
    out, c = built(tmp_path, model_mod(tmp_path, doc()))
    assert "nodes" not in c["weapons"][0]["model"]


@pytest.mark.parametrize("nodes,msg", [
    ([], "nodes 必须是"),
    ({"muzzle": {"position": [0, 0, 0]}}, "路径"),
    ({"1002//muzzle": {"position": [0, 0, 0]}}, "路径"),
    ({"1002/muzzle": {}}, "非空字典"),
    ({"1002/muzzle": {"pos": [0, 0, 0]}}, "不认识的键"),
    ({"1002/muzzle": {"position": [0, 0]}}, "3 个有限数字"),
    ({"1002/muzzle": {"rotation": [0, 0, 0]}}, "4 个有限数字"),
    ({"1002/muzzle": {"position": [0, True, 0]}}, "有限数字"),
    ({"1002/muzzle": {"position": [0, "1", 0]}}, "有限数字"),
])
def test_nodes_errors(tmp_path, nodes, msg):
    fails(tmp_path, model_mod(tmp_path, doc(nodes=nodes)), msg)


# ---- 定位点 ----

def loc_glb(pos_gltf, name="locator_muzzle", extra_nodes=()):
    nodes = [{"name": name, "translation": list(pos_gltf)}] + list(extra_nodes)
    return make_glb(lambda b: [quad_prim(b)], nodes=nodes, scene_nodes=lambda mi: list(range(len(nodes))) + [mi])


IDENT9 = [1, 0, 0, 0, 1, 0, 0, 0, 1]
R = "1002/1002_Right/Home/muzzle"


def loc_doc(glb_bytes, origin=(0, 0, 0), targets=None, sha=False, **kw):
    spec = {"mesh": "w", "origin": list(origin),
            "targets": targets or [{"node": R, "local": [1, 2, 3], "matrix": IDENT9}]}
    j = doc(meshes={"w": "m.glb"}, locators={"muzzle": spec}, **kw)
    if sha:
        j["mesh_origins"] = {"m.glb": sha1(glb_bytes)}
    return j


def loc_nodes(tmp_path, j, g):
    out, c = built(tmp_path, model_mod(tmp_path, j, {"textures/c.png": PNG, "m.glb": g}))
    return c["weapons"][0]["model"]


def test_locator_moved_generates_nodes_identity(tmp_path):
    # glTF x 取反：(-0.5, 0.25, 1) -> Unity (0.5, 0.25, 1)
    m = loc_nodes(tmp_path, loc_doc(GLB), loc_glb((-0.5, 0.25, 1)))
    assert m["nodes"] == {R: {"position": [1.5, 2.25, 4.0]}}


def test_locator_matrix_with_rotation_and_scale(tmp_path):
    # 局部 x = 2*mesh z，局部 y = -mesh x，局部 z = 0.5*mesh y
    mat = [0, 0, 2, -1, 0, 0, 0, 0.5, 0]
    tg = [{"node": R, "local": [1, 2, 3], "matrix": mat},
          {"node": "1002_TPP/Pos/muzzle", "local": [0, 0, 0], "matrix": IDENT9}]
    j = loc_doc(GLB, origin=(1, 1, 1), targets=tg)
    m = loc_nodes(tmp_path, j, loc_glb((-2, 3, 4)))           # Unity (2,3,4)，delta (1,2,3)
    assert m["nodes"][R]["position"] == pytest.approx([1 + 6, 2 - 1, 3 + 1])
    assert m["nodes"]["1002_TPP/Pos/muzzle"]["position"] == pytest.approx([1, 2, 3])


def test_locator_explicit_node_position_wins(tmp_path):
    j = loc_doc(GLB, nodes={R: {"position": [9, 9, 9], "scale": [1, 1, 1]}})
    m = loc_nodes(tmp_path, j, loc_glb((-0.5, 0, 0)))
    assert m["nodes"][R] == {"position": [9.0, 9.0, 9.0], "scale": [1.0, 1.0, 1.0]}


def test_locator_explicit_rotation_merges_with_generated_position(tmp_path):
    j = loc_doc(GLB, nodes={R: {"rotation": [0, 0, 0, 1]}})
    m = loc_nodes(tmp_path, j, loc_glb((-1, 0, 0)))
    assert m["nodes"][R] == {"position": [2.0, 2.0, 3.0], "rotation": [0.0, 0.0, 0.0, 1.0]}


def test_locator_not_moved_generates_nothing(tmp_path):
    m = loc_nodes(tmp_path, loc_doc(GLB, origin=(0.5, 0.25, 1)), loc_glb((-0.5, 0.25, 1 + 5e-6)))
    assert "nodes" not in m


def test_locator_unchanged_glb_is_ignored(tmp_path):
    g = loc_glb((-5, 0, 0))
    m = loc_nodes(tmp_path, loc_doc(g, sha=True), g)
    assert "nodes" not in m and m["meshes"] == {}


def test_locator_moved_even_if_mesh_itself_unchanged_in_shape(tmp_path):
    # glb 内容变了（sha1 不同）但顶点没动：网格照常进产物，定位点动了照样生成 nodes
    g0, g1 = loc_glb((0, 0, 0)), loc_glb((-1, 0, 0))
    j = loc_doc(g1)
    j["mesh_origins"] = {"m.glb": sha1(g0)}
    m = loc_nodes(tmp_path, j, g1)
    assert m["nodes"][R]["position"] == [2.0, 2.0, 3.0] and "w" in m["meshes"]


def test_locator_node_missing_in_glb_is_ignored(tmp_path):
    m = loc_nodes(tmp_path, loc_doc(GLB), GLB)
    assert "nodes" not in m
    m = loc_nodes(tmp_path, loc_doc(GLB), loc_glb((-1, 0, 0), name="locator_other"))
    assert "nodes" not in m


def test_locator_uses_world_position_of_nested_node(tmp_path):
    # 定位点挂在带平移的父节点下（Blender 可能给场景加整体变换）：取世界位置
    nodes = [{"name": "locator_muzzle", "translation": [-0.5, 0, 0]}, {"name": "root", "translation": [0, 1, 0], "children": [0]}]
    g = make_glb(lambda b: [quad_prim(b)], nodes=nodes, scene_nodes=lambda mi: [1, mi])
    m = loc_nodes(tmp_path, loc_doc(GLB), g)
    assert m["nodes"][R]["position"] == pytest.approx([1.5, 3.0, 3.0])


def test_locator_in_skinned_glb_is_expressed_relative_to_bind_pose():
    # 蒙皮网格：关节世界 × ibm 把网格空间摆到世界里；整体旋转（Blender 的 Z 向上）下，换回网格空间的结果应跟着转
    from gfmod_sdk import mesh as sm
    g = glb
    rot = g.mat_trs((0, 0, 0), (0.7071067811865476, 0, 0, 0.7071067811865476), (1, 1, 1))   # 绕 x 转 90 度（glTF 里）
    ibm = g.rows_to_gltf_matrix(g.IDENTITY)
    # 关节世界 = rot，ibm = 单位 => C = rot；定位点世界位置 P = rot * p
    p = (1.0, 2.0, 3.0)
    P = (rot[0] * p[0] + rot[1] * p[1] + rot[2] * p[2], rot[4] * p[0] + rot[5] * p[1] + rot[6] * p[2],
         rot[8] * p[0] + rot[9] * p[1] + rot[10] * p[2])
    b = g.GlbBuilder()
    pr = quad_prim(b, joints=[(0, 0, 0, 0)] * 4, weights=[(1, 0, 0, 0)] * 4)
    b.gltf["meshes"] = [{"name": "M", "primitives": [pr]}]
    jn = b.add_node({"name": "j", "matrix": g.rows_to_gltf_matrix(rot)})
    ln = b.add_node({"name": "locator_muzzle", "translation": list(P)})
    mn = b.add_node({"name": "obj", "mesh": 0, "skin": 0})
    iba = b.add_accessor([tuple(ibm)], 5126, "MAT4")
    b.gltf["skins"] = [{"joints": [jn], "inverseBindMatrices": iba}]
    b.gltf["scenes"][0]["nodes"] = [jn, ln, mn]
    gl, bn = b.finish()
    got = g.read_locators(g.write_glb(gl, bn))["muzzle"]
    assert got == pytest.approx((-p[0], p[1], p[2]), abs=1e-6)       # glTF -> Unity：x 取反


@pytest.mark.parametrize("locs,msg", [
    ([], "locators 必须是"),
    ({"": {}}, "非空字符串"),
    ({"m": []}, "必须是字典"),
    ({"m": {"mesh": "w", "origin": [0, 0, 0], "targets": [{"node": R, "local": [0, 0, 0], "matrix": IDENT9}], "x": 1}}, "不认识的键"),
    ({"m": {"mesh": "nope", "origin": [0, 0, 0], "targets": [{"node": R, "local": [0, 0, 0], "matrix": IDENT9}]}}, ".mesh 必须是 meshes"),
    ({"m": {"mesh": "w", "origin": [0, 0], "targets": [{"node": R, "local": [0, 0, 0], "matrix": IDENT9}]}}, ".origin 必须是 3 个"),
    ({"m": {"mesh": "w", "origin": [0, True, 0], "targets": [{"node": R, "local": [0, 0, 0], "matrix": IDENT9}]}}, ".origin 必须是 3 个"),
    ({"m": {"mesh": "w", "origin": [0, 0, 0], "targets": []}}, "targets 必须是非空列表"),
    ({"m": {"mesh": "w", "origin": [0, 0, 0], "targets": [5]}}, "targets[0] 必须是字典"),
    ({"m": {"mesh": "w", "origin": [0, 0, 0], "targets": [{"node": "muzzle", "local": [0, 0, 0], "matrix": IDENT9}]}}, ".node 必须是"),
    ({"m": {"mesh": "w", "origin": [0, 0, 0], "targets": [{"node": R, "local": [0, 0, "x"], "matrix": IDENT9}]}}, ".local 必须是 3 个"),
    ({"m": {"mesh": "w", "origin": [0, 0, 0], "targets": [{"node": R, "local": [0, 0, 0], "matrix": [1, 0, 0]}]}}, ".matrix 必须是 9 个"),
    ({"m": {"mesh": "w", "origin": [0, 0, 0], "targets": [{"node": R, "local": [0, 0, 0], "matrix": IDENT9, "q": 1}]}}, "不认识的键"),
])
def test_locators_errors(tmp_path, locs, msg):
    j = doc(meshes={"w": "m.glb"}, locators=locs)
    src = model_mod(tmp_path, j, {"textures/c.png": PNG, "m.glb": GLB})
    fails(tmp_path, src, msg)


# ---- 怪物自带模型 ----

def monster_mod(tmp_path, model_json, files=None, decl='model="assets/m"', extra="", mod_id="example_stage"):
    src = make_mod(tmp_path / "s", mod_id=mod_id, files={
        "logic/a.py": '@monster(sid=40011, base=21013, name="n", %s)\nclass P:\n    pass%s\n' % (decl, extra)})
    m = src / "assets" / "m"
    m.mkdir(parents=True, exist_ok=True)
    (m / "model.json").write_text(json.dumps(model_json), encoding="utf-8")
    for rel, data in (files if files is not None else {"textures/c.png": PNG}).items():
        p = m / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    return src


def monster_built(tmp_path, src):
    out = tmp_path / "o"
    build(str(src), str(out), fake_compile)
    return out, json.loads((out / "example_stage/client.json").read_text(encoding="utf-8"))


def test_monster_model_declaration_parsed(tmp_path):
    p = tmp_path / "a.py"
    p.write_text('@monster(40011, 21013, "n", "assets/m")\nclass P: pass\n', encoding="utf-8")
    d = read_declarations(str(p))[0]
    assert d["model"] == "assets/m" and d["shape"] is None
    p.write_text('@monster(sid=40011, base=21013)\nclass P: pass\n', encoding="utf-8")
    assert read_declarations(str(p))[0]["model"] is None
    p.write_text('@monster(sid=40011, base=21013, model=3)\nclass P: pass\n', encoding="utf-8")
    with pytest.raises(DeclarationError) as e:
        read_declarations(str(p))
    assert "monster 的 model" in str(e.value)


def test_monster_model_and_config_shape_conflict(tmp_path):
    p = tmp_path / "a.py"
    p.write_text('@monster(sid=40011, base=21013, model="assets/m")\nclass P:\n    class Config:\n        m_Shape = 3083\n', encoding="utf-8")
    with pytest.raises(DeclarationError) as e:
        read_declarations(str(p))
    assert "m_Shape" in str(e.value)


def test_monster_model_client_json(tmp_path):
    j = {"format": 1, "motion": 2101, "icon": None,
         "materials": {"2101": {"textures": {"_MainTex": "textures/c.png"}}},
         "textures": {"textures/c.png": {"srgb": True, "origin": sha1(PNG2)}}}
    out, c = monster_built(tmp_path, monster_mod(tmp_path, j))
    (m,) = c["monsters"]
    assert m["sid"] == 40011 and m["shape"] == 50011 and m["base"] == 21013
    assert m["model"] == {"motion": 2101, "icon": None, "meshes": {},
                          "materials": {"2101": {"_MainTex": {"file": "assets/m/textures/c.png", "srgb": True}}}}
    assert (out / "example_stage/assets/m/textures/c.png").read_bytes() == PNG
    assert not (out / "example_stage/assets/m/model.json").exists()


def test_monster_model_unchanged_texture_dropped(tmp_path):
    j = {"format": 1, "motion": 2101, "icon": None,
         "materials": {"2101": {"textures": {"_MainTex": "textures/c.png"}}},
         "textures": {"textures/c.png": {"srgb": True, "origin": sha1(PNG)}}}
    out, c = monster_built(tmp_path, monster_mod(tmp_path, j))
    assert c["monsters"][0]["model"]["materials"] == {}
    assert not (out / "example_stage/assets/m/textures/c.png").exists()


def test_monster_model_mesh_converted(tmp_path):
    g = GLB
    j = {"format": 1, "motion": 2101, "materials": {}, "meshes": {"body": "meshes/body.glb"}}
    out, c = monster_built(tmp_path, monster_mod(tmp_path, j, files={"meshes/body.glb": g}))
    assert c["monsters"][0]["model"]["meshes"] == {"body": "assets/m/meshes/body.gfmesh"}
    assert (out / "example_stage/assets/m/meshes/body.gfmesh").exists()


def test_monster_without_model_keeps_shape_rules(tmp_path):
    src = make_mod(tmp_path / "s", mod_id="example_stage", files={
        "logic/a.py": '@monster(sid=40011, base=21013, name="n")\nclass P:\n    class Config:\n        m_Shape = 3083\n'})
    _, c = monster_built(tmp_path, src)
    assert c["monsters"][0]["shape"] == 3083 and c["monsters"][0]["model"] is None


def fails_monster(tmp_path, src, msg):
    with pytest.raises(DeclarationError) as e:
        build(str(src), str(tmp_path / "o"), fake_compile)
    assert msg in str(e.value), str(e.value)
    assert not (tmp_path / "o").exists()


@pytest.mark.parametrize("motion", [1002, 2000, 8000, "2101", None])
def test_monster_motion_must_be_a_monster_model(tmp_path, motion):
    fails_monster(tmp_path, monster_mod(tmp_path, {"format": 1, "motion": motion}, files={}), "motion")


def test_weapon_motion_range_unchanged(tmp_path):
    fails(tmp_path, model_mod(tmp_path, doc(motion=2101)), "motion")


def test_monster_model_rejects_icon(tmp_path):
    fails_monster(tmp_path, monster_mod(tmp_path, {"format": 1, "motion": 2101, "icon": "icon.png"},
                                        files={"icon.png": PNG}), "icon")


def test_monster_model_dir_must_exist_and_stay_inside(tmp_path):
    src = monster_mod(tmp_path, {"format": 1, "motion": 2101}, decl='model="assets/none"')
    fails_monster(tmp_path, src, "不存在")
    src2 = monster_mod(tmp_path / "x", {"format": 1, "motion": 2101}, decl='model="../outside"')
    fails_monster(tmp_path / "x", src2, "不能超出")


def test_export_monster_command(tmp_path, monkeypatch, capsys):
    calls = []

    class FakeEM:
        @staticmethod
        def run(model, out, index_path, cache):
            calls.append((model, out))
            os.makedirs(out, exist_ok=True)
            open(os.path.join(out, "model.json"), "w").write("{}")
            return 0

    class FakePaths:
        INDEX_PATH = "IDX"
        CACHE_DIR = "CACHE"

    asked = []
    monkeypatch.setattr(cli, "_load_gfassets", lambda what="weapon": (asked.append(what), (FakeEM, FakePaths))[1])
    out = tmp_path / "grunt"
    assert cli.main(["export", "monster", "2101", "-o", str(out)]) == 0
    assert asked == ["monster"] and calls == [("2101", str(out))]
    assert "@monster" in capsys.readouterr().out
