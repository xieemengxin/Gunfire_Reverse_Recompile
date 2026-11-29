import json
import os

import pytest

from gfmod_sdk.build import build
from gfmod_sdk.extract import DeclarationError, read_declarations
from helpers import fake_compile, make_mod

SRC = '''from gfmod import weapon

@weapon(sid=%d, base=%d, name="n"%s)
class W:
    pass
'''


def w(tmp_path, text):
    p = tmp_path / "a.py"
    p.write_text(text, encoding="utf-8")
    return str(p)


def extract(tmp_path, extra="", sid=1960, base=1202):
    return read_declarations(w(tmp_path, SRC % (sid, base, extra)))[0]


def test_defaults_are_closed(tmp_path):
    d = extract(tmp_path)
    assert (d["inscribable"], d["start_inscriptions"], d["tags"]) == (False, None, None)


def test_extract_fields(tmp_path):
    d = extract(tmp_path, ", inscribable=True, start_inscriptions=3, tags=[5, 26]")
    assert (d["inscribable"], d["start_inscriptions"], d["tags"]) == (True, 3, [5, 26])


@pytest.mark.parametrize("extra,msg", [
    (", inscribable=1", "inscribable"),
    (", inscribable=True, start_inscriptions=7", "start_inscriptions"),
    (", inscribable=True, start_inscriptions=-1", "start_inscriptions"),
    (", start_inscriptions=2", "inscribable=True"),
    (", tags=[]", "tags"),
    (", tags=[0]", "tags"),
    (", tags=5", "tags"),
])
def test_extract_rejects(tmp_path, extra, msg):
    with pytest.raises(DeclarationError, match=msg):
        extract(tmp_path, extra)


def build_text(tmp_path, text):
    src = make_mod(tmp_path / "src", "m1", files={"logic/a.py": text})
    build(src, tmp_path / "o", fake_compile)
    return json.loads((tmp_path / "o" / "m1" / "client.json").read_text(encoding="utf-8"))


def test_client_json_flag_only_when_open(tmp_path):
    c = build_text(tmp_path, SRC % (1960, 1202, ", inscribable=True") + "\n" + (SRC % (1961, 1202, "")).replace("class W", "class V"))
    assert [("inscribable" in x, x["sid"]) for x in c["weapons"]] == [(True, 1960), (False, 1961)]


def test_build_chain_through_mod_base_weapon(tmp_path):
    text = SRC % (1960, 1202, "") + "\n" + (SRC % (1961, 1960, ", inscribable=True")).replace("class W", "class V")
    assert build_text(tmp_path, text)["weapons"][1]["inscribable"] is True


def test_build_rejects_non_base_weapon(tmp_path):
    with pytest.raises(DeclarationError, match="inscribable"):
        build_text(tmp_path, SRC % (1960, 1002, ", inscribable=True"))


def test_example_cannon_builds(tmp_path):
    src = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "examples", "example_cannon")
    build(src, tmp_path / "o", fake_compile)
    c = json.loads((tmp_path / "o" / "example_cannon" / "client.json").read_text(encoding="utf-8"))
    assert c["weapons"][0]["sid"] == 1960 and c["weapons"][0]["inscribable"] is True and c["weapons"][0]["base"] == 1202
    assert c["heroes"][0]["sid"] == 560 and c["heroes"][0]["base"] == 205 and c["heroes"][0]["start_weapon"] == 1960
