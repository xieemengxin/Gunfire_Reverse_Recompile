import struct

from gfassets import export_weapon as ew


def test_unique_name_same_content_reused_different_gets_suffix():
    used = {}
    assert ew.unique_name(used, "tex", "aaaa1111", ".png") == "tex.png"
    assert ew.unique_name(used, "tex", "aaaa1111", ".png") == "tex.png"
    n2 = ew.unique_name(used, "tex", "bbbb2222", ".png")
    assert n2 == "tex__bbbb2222.png"
    assert ew.unique_name(used, "tex", "bbbb2222", ".png") == n2


def test_safe_name():
    assert ew.safe_name("(1002_Fire)--1002_Fire") == "(1002_Fire)--1002_Fire"
    assert ew.safe_name("a/b:c") == "a_b_c"
    assert ew.safe_name("") == "_"


def _mono(name=b"", extra=b"\x01" * 20, script=(0, 1234)):
    raw = struct.pack("<iq", 0, 99) + b"\x01\0\0\0" + struct.pack("<iq", *script)
    raw += struct.pack("<I", len(name)) + name + b"\0" * (-len(name) % 4)
    return raw + extra


def test_parse_mono_header():
    h = ew.parse_mono_header(_mono())
    assert h["script_ref"] == (0, 1234) and h["name"] == "" and h["data_size"] == 20 and h["enabled"]
    h = ew.parse_mono_header(_mono(name=b"abcde", extra=b"x" * 7, script=(2, -5)))
    assert h["name"] == "abcde" and h["script_ref"] == (2, -5) and h["data_size"] == 7


def test_layers_resolves_names_from_tos():
    tr = {"m_TOS": [[11, "Base Layer"], [21, "Fire"], [22, "Reload"]],
          "m_Controller": {"m_LayerArray": [{"data": {"m_Binding": 11, "m_StateMachineIndex": 0}}],
                           "m_StateMachineArray": [{"data": {"m_StateConstantArray": [
                               {"data": {"m_NameID": 21}}, {"data": {"m_NameID": 22}}, {"data": {"m_NameID": 99}}]}}]}}
    layers = ew.Exporter._layers(tr)
    assert layers == [{"name": "Base Layer", "states": ["Fire", "Reload", "hash:99"]}]


def test_texture_format_name():
    assert ew.texture_format_name(10) == "DXT1"
    assert ew.texture_format_name(12) == "DXT5"
    assert ew.texture_format_name(9999).startswith("TextureFormat(")


def test_store_resolve_reports_missing_external():
    class Ext:
        path = "archive:/cab-zz/cab-zz"

    class SF:
        name = "CAB-main"
        externals = [Ext()]
        objects = {}

    st = ew.Store.__new__(ew.Store)
    st.problems, st.cab_sf, st.cab_index = [], {}, {}
    assert st.resolve(SF(), {"m_FileID": 1, "m_PathID": 5}) is None
    assert any("缺失的依赖" in p for p in st.problems)
    assert st.resolve(SF(), {"m_FileID": 0, "m_PathID": 0}) is None  # 空引用不算问题
    assert len(st.problems) == 1


# ---- model.json ----

def test_color_space_srgb():
    class T:
        pass
    t = T()
    assert ew.color_space_srgb(t) is None
    t.m_ColorSpace = 1
    assert ew.color_space_srgb(t) is True
    t.m_ColorSpace = 0
    assert ew.color_space_srgb(t) is False
    t.m_ColorSpace = None
    assert ew.color_space_srgb(t) is None


def test_build_model_json_structure():
    mats = [{"name": "1002", "texture_files": {
        "_MainTex": "textures/c.png", "_MetallicGlossMap": "textures/s.png", "_EmissionMap": "textures/s.png",
        "_AnimationTex": None}},
        {"name": "empty", "texture_files": {"_MainTex": None}}]
    doc, problems = ew.build_model_json(
        1002, mats, {"textures/c.png": True, "textures/s.png": False},
        {"textures/c.png": "aa", "textures/s.png": "bb", "icon.png": "cc"}, "icon.png")
    assert problems == []
    assert doc == {
        "format": 1, "motion": 1002, "icon": "icon.png",
        "materials": {
            "1002": {"textures": {"_EmissionMap": "textures/s.png", "_MainTex": "textures/c.png",
                                  "_MetallicGlossMap": "textures/s.png"}},
            "empty": {"textures": {}}},
        "textures": {"textures/c.png": {"srgb": True, "origin": "aa"},
                     "textures/s.png": {"srgb": False, "origin": "bb"},
                     "icon.png": {"srgb": True, "origin": "cc"}}}


def test_build_model_json_fallback_srgb_and_problem():
    mats = [{"name": "m", "texture_files": {"_MainTex": "a.png", "_OcclusionMap": "b.png"}}]
    doc, problems = ew.build_model_json(1002, mats, {}, {"a.png": "1", "b.png": "2"}, None)
    assert doc["icon"] is None
    assert doc["textures"]["a.png"]["srgb"] is True and doc["textures"]["b.png"]["srgb"] is False
    assert len(problems) == 2 and "a.png" in problems[0]


def test_build_model_json_duplicate_material_name():
    mats = [{"name": "m", "texture_files": {"_MainTex": "a.png"}}, {"name": "m", "texture_files": {"_MainTex": "b.png"}}]
    doc, problems = ew.build_model_json(1002, mats, {"a.png": True}, {"a.png": "1"}, None)
    assert doc["materials"]["m"]["textures"]["_MainTex"] == "a.png" and "b.png" not in doc["textures"]
    assert any("重复" in p for p in problems)


def test_file_sha1(tmp_path):
    p = tmp_path / "f"
    p.write_bytes(b"abc")
    assert ew.file_sha1(str(p)) == "a9993e364706816aba3e25717850c26c9cd0d89d"


def test_default_clip_of_picks_default_state_clip():
    def state(cid):
        return {"data": {"m_BlendTreeConstantArray": [{"data": {"m_NodeArray": [{"data": {"m_ClipID": cid}}]}}]}}
    tr = {"m_Controller": {"m_LayerArray": [{"data": {"m_StateMachineIndex": 0}}],
                           "m_StateMachineArray": [{"data": {"m_DefaultState": 1, "m_StateConstantArray": [state(0), state(1)]}}]}}
    assert ew.default_clip_of(tr, ["Fire", "Pose"]) == "Pose"
    assert ew.default_clip_of({}, ["a"]) is None


def test_build_model_json_writes_locators_when_given():
    loc = {"muzzle": {"mesh": "m", "origin": [0, 0, 1], "targets": []}}
    doc, _ = ew.build_model_json(1002, [], {}, {}, None, locators=loc)
    assert doc["locators"] == loc
    assert "locators" not in ew.build_model_json(1002, [], {}, {}, None)[0]
