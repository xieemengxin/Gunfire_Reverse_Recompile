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


# ---- template 武器做基础武器：fundamental=True、inscribable / start_inscriptions ----

SHOT = '''from gfmod import node, skill, weapon

@skill(sid=9861, kind="shoot", name="射")
class Shot:
    class Ray(node.RayCast):
        pass
'''
TPL = '''
@weapon(sid=%d, template=%s, name="n", fire={0: {"skill": 9861, "trigger": "TRIGGER_SINGLE"}}, stats={"Att": 20000, "AttSpeed": 300}%s)
class W%d:
    pass
'''


def tpl(sid=1960, template="1002", extra=""):
    return TPL % (sid, template, extra, sid)


def weapons_of(tmp_path, text):
    return [d for d in read_declarations(w(tmp_path, SHOT + text)) if d["kind"] == "weapon"]


def test_template_fundamental_extract(tmp_path):
    d = weapons_of(tmp_path, tpl(extra=", fundamental=True, inscribable=True, start_inscriptions=2"))[0]
    assert (d["fundamental"], d["inscribable"], d["start_inscriptions"], d["template"]) == (True, True, 2, 1002)
    assert weapons_of(tmp_path, tpl())[0]["fundamental"] is False


@pytest.mark.parametrize("extra,msg", [
    (", fundamental=1", "fundamental 必须是 True 或 False"),
    (", inscribable=True", "fundamental=True"),                       # 带铭刻只对基础武器
    (", fundamental=False, inscribable=True, start_inscriptions=1", "fundamental=True"),
])
def test_template_fundamental_extract_rejects(tmp_path, extra, msg):
    with pytest.raises(DeclarationError, match=msg):
        weapons_of(tmp_path, tpl(extra=extra))


def test_template_fundamental_client_json(tmp_path):
    text = SHOT + tpl(1960, "1002", ", fundamental=True, inscribable=True") + tpl(1961, "1202", ", fundamental=True") + tpl(1962, '"rifle"')
    c = {x["sid"]: x for x in build_text(tmp_path, text)["weapons"]}
    assert c[1960]["fundamental"] is True and c[1960]["inscribable"] is True and c[1960]["template"] == 1002
    assert c[1961]["fundamental"] is True and "inscribable" not in c[1961]
    assert "fundamental" not in c[1962] and "inscribable" not in c[1962]              # 主武器的行与以前一样


def test_template_1202_needs_fundamental(tmp_path):
    with pytest.raises(DeclarationError, match="fundamental=True"):
        build_text(tmp_path, SHOT + tpl(1960, "1202"))


def test_hero_start_weapon_must_be_fundamental():
    from gfmod_sdk import build as B
    decls = [{"kind": "weapon", "sid": 1960, "template": 1002, "fundamental": False, "path": "a.py", "lineno": 3},
             {"kind": "weapon", "sid": 1961, "template": 1002, "fundamental": True, "path": "a.py", "lineno": 9},
             {"kind": "hero", "sid": 540, "start_weapon": 1960, "path": "b.py", "lineno": 2}]
    with pytest.raises(DeclarationError, match="fundamental=True"):
        B._check_start_weapons(decls)
    decls[2]["start_weapon"] = 1961
    B._check_start_weapons(decls)
    decls[2]["start_weapon"] = 1202                     # 原版 1202 照旧
    B._check_start_weapons(decls)


def test_weapon_params_match_runtime_signature():
    import ast
    from gfmod_sdk.extract import _WEAPON_PARAMS
    modkit = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    init = ast.parse(open(os.path.join(modkit, "runtime", "gfmod", "__init__.py"), encoding="utf-8").read())
    fn = next(n for n in init.body if isinstance(n, ast.FunctionDef) and n.name == "weapon")
    assert tuple(a.arg for a in fn.args.args) == _WEAPON_PARAMS
