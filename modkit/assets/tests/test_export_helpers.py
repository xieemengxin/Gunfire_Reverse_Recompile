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
