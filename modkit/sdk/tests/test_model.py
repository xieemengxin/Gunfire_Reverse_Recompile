import hashlib
import json
import os

import pytest

from gfmod_sdk import cli
from gfmod_sdk.build import build
from gfmod_sdk.extract import DeclarationError, read_declarations
from helpers import fake_compile, make_mod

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
        "logic/a.py": '@weapon(sid=1903, base=1002, name="n", %s)\nclass P: pass\n' % decl})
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
    p.write_text('@weapon(1903, 1002, "n", None, {}, None, "assets/m")\nclass P: pass\n', encoding="utf-8")
    assert read_declarations(str(p))[0]["model"] == "assets/m"
    p.write_text('@weapon(sid=1903, base=1002, name="n")\nclass P: pass\n', encoding="utf-8")
    assert read_declarations(str(p))[0]["model"] is None


@pytest.mark.parametrize("val", ['5', '""', '["a"]'])
def test_model_must_be_nonempty_string(tmp_path, val):
    p = tmp_path / "a.py"
    p.write_text('@weapon(sid=1903, base=1002, name="n", model=%s)\nclass P: pass\n' % val, encoding="utf-8")
    with pytest.raises(DeclarationError) as e:
        read_declarations(str(p))
    assert "model" in str(e.value) and e.value.lineno == 1


def test_look_param_is_rejected_with_hint(tmp_path):
    p = tmp_path / "a.py"
    p.write_text('@weapon(sid=1903, base=1002, name="n", look={"icon": "x.png"})\nclass P: pass\n', encoding="utf-8")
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
        "motion": 1002, "icon": "assets/m/icon.png",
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
        "motion": 1002, "icon": None,
        "materials": {"m": {"_MetallicGlossMap": {"file": "assets/m/textures/s.png", "srgb": False}},
                      "untouched": {"_MainTex": {"file": "assets/m/textures/s.png", "srgb": False}}}}
    assert not (out / "example_gun/assets/m/textures/c.png").exists()
    assert not (out / "example_gun/assets/m/icon.png").exists()
    assert (out / "example_gun/assets/m/textures/s.png").read_bytes() == PNG2


def test_all_unchanged_still_outputs_model(tmp_path):
    j = doc(textures={"textures/c.png": {"origin": sha1(PNG)}})
    src = model_mod(tmp_path, j)
    out, c = built(tmp_path, src)
    assert c["weapons"][0]["model"] == {"motion": 1002, "icon": None, "materials": {}}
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
    assert c["weapons"][0]["model"] == {"motion": 1005, "icon": None, "materials": {}}


def test_two_weapons_share_model_dir_copy_once(tmp_path):
    src = model_mod(tmp_path, doc())
    (src / "logic/b.py").write_text('@weapon(sid=1904, base=1002, name="m", model="assets/m/")\nclass Q: pass\n',
                                    encoding="utf-8")
    out, c = built(tmp_path, src)
    assert [w["model"]["motion"] for w in c["weapons"]] == [1002, 1002]
    assert (out / "example_gun/assets/m/textures/c.png").exists()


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

    monkeypatch.setattr(cli, "_load_gfassets", lambda: (FakeEW, FakePaths))
    out = tmp_path / "proto3"
    assert cli.main(["export", "weapon", "1002", "-o", str(out)]) == 0
    assert calls == [("1002", str(out), "IDX", "CACHE")]
    assert "model=" in capsys.readouterr().out
    # 非空目录拒绝覆盖
    assert cli.main(["export", "weapon", "1002", "-o", str(out)]) == 1
    assert len(calls) == 1


def test_export_command_reports_missing_unitypy(tmp_path, monkeypatch, capsys):
    from gfmod_sdk.errors import BuildError

    def boom():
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
