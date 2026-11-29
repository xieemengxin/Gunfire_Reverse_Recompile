"""@attack 已删除（构建报错并指向 @skill）；另有武器开火槽 skills= 的提取与 client.json。"""
import json

import pytest

from gfmod_sdk.build import build
from gfmod_sdk.extract import ATTACK_REMOVED, DeclarationError, read_declarations
from helpers import GUN, fake_compile, make_mod

ATK = '''from gfmod import attack

@attack(sid=%d, base=9404, name={"SimpleCN": "试爆弹", "English": "Test Bomb"})
class B%d:
    pass
'''


def w(tmp_path, src):
    p = tmp_path / "a.py"
    p.write_text(src, encoding="utf-8")
    return str(p)


def err(tmp_path, src):
    with pytest.raises(DeclarationError) as e:
        read_declarations(w(tmp_path, src))
    return e.value


# ---- @attack 已删除 ----

@pytest.mark.parametrize("src", [ATK % (9050, 1), 'import gfmod\n@gfmod.attack(9050, 9404)\nclass A: pass\n', '@attack(9050)\nclass A: pass\n'])
def test_attack_is_a_build_error_pointing_to_skill(tmp_path, src):
    e = err(tmp_path, src)
    assert e.message == ATTACK_REMOVED and "@skill" in e.message and "skill_from_scratch.md" in e.message
    with pytest.raises(DeclarationError, match="@attack"):
        build(str(make_mod(tmp_path / "s", files={"logic/a.py": src})), str(tmp_path / "o"), fake_compile)


# ---- weapon skills 提取 ----

def test_weapon_skills_normalized(tmp_path):
    r = read_declarations(w(tmp_path, '''@weapon(sid=1902, base=1002, name="n",
        skills={1: {"skill": 9050}, 0: {"skill": 9050, "trigger": "TRIGGER_SINGLE"}})
class P: pass

@weapon(1903, 1002, "n", "d", {2: {"skill": 9051}})
class Q: pass

@weapon(1904, 1002, "n")
class R: pass

@weapon(1905, 1002, "n", skills={})
class S: pass
'''))
    assert r[0]["skills"] == {0: {"skill": 9050, "trigger": "TRIGGER_SINGLE"},
                              1: {"skill": 9050, "trigger": None}}
    assert r[1]["desc"] == {"default": "d"} and r[1]["skills"] == {2: {"skill": 9051, "trigger": None}}
    assert r[2]["skills"] == {} and r[3]["skills"] == {}


@pytest.mark.parametrize("skills,needle", [
    ('{"a": {"skill": 1}}', "槽号"),
    ('{-1: {"skill": 1}}', "槽号"),
    ('{True: {"skill": 1}}', "槽号"),
    ('{1.5: {"skill": 1}}', "槽号"),
    ('{0: {"trigger": "TRIGGER_SINGLE"}}', "skill"),
    ('{0: {}}', "skill"),
    ('{0: {"skill": "9050"}}', "skill"),
    ('{0: {"skill": True}}', "skill"),
    ('{0: {"skill": 1, "trigger": "SINGLE"}}', "TRIGGER_"),
    ('{0: {"skill": 1, "trigger": 5}}', "trigger"),
    ('{0: {"skill": 1, "trigger": None}}', "trigger"),
    ('{0: {"skill": 1, "cd": 3}}', "cd"),
    ('{0: 9050}', "字典"),
    ('[9050]', "字典"),
    ('None', "字典"),
])
def test_weapon_skills_invalid(tmp_path, skills, needle):
    e = err(tmp_path, '\n@weapon(1902, 1002, "n", skills=%s)\nclass P: pass\n' % skills)
    assert e.lineno == 2 and needle in e.message


def test_weapon_skills_error_names_slot(tmp_path):
    e = err(tmp_path, '@weapon(1, 2, "n", skills={0: {"skill": 1}, 3: {"skill": 1, "x": 1}})\nclass P: pass\n')
    assert "3" in e.message and "x" in e.message


def test_weapon_skills_non_literal(tmp_path):
    e = err(tmp_path, 'S = dict()\n@weapon(1, 2, "n", skills=S)\nclass P: pass\n')
    assert e.lineno == 2 and "字面量" in e.message


def test_weapon_skills_value_non_literal(tmp_path):
    e = err(tmp_path, 'X = len("a")\n@weapon(1, 2, "n", skills={0: {"skill": X}})\nclass P: pass\n')
    assert e.lineno == 2


def test_weapon_too_many_positional(tmp_path):
    assert err(tmp_path, '@weapon(1, 2, "n", "d", {}, 6, 7)\nclass P: pass\n').lineno == 1


# ---- build 校验 ----

def run_build(tmp_path, files):
    src = make_mod(tmp_path / "s", files=files)
    return build(str(src), str(tmp_path / "o"), fake_compile)


# ---- client.json ----

def test_client_json_full_content_and_order(tmp_path):
    src = '''from gfmod import weapon

@weapon(sid=1903, base=1002, name="三")
class W3:
    pass

@weapon(sid=1902, base=1002, name={"SimpleCN": "试作二型"},
        skills={10: {"skill": 9060}, 1: {"skill": 9050}, 0: {"skill": 9050, "trigger": "TRIGGER_SINGLE"}})
class Prototype2:
    pass
'''
    out = tmp_path / "o"
    s = make_mod(tmp_path / "s", files={"logic/a.py": src})
    build(str(s), str(out), fake_compile)
    text = (out / "example_gun/client.json").read_text(encoding="utf-8")
    c = json.loads(text)
    assert c == {
        "patches": [],
        "weapons": [
            {"sid": 1902, "base": 1002, "name": {"SimpleCN": "试作二型"}, "desc": {},
             "skills": {"0": {"skill": 9050, "trigger": "TRIGGER_SINGLE"},
                        "1": {"skill": 9050, "trigger": None},
                        "10": {"skill": 9060, "trigger": None}}, "effects": None, "model": None},
            {"sid": 1903, "base": 1002, "name": {"default": "三"}, "desc": {}, "skills": {}, "effects": None, "model": None},
        ],
        "monsters": [],
        "acts": [],
        "levels": [],
    }
    # 槽号按数值升序（不是字符串序）写出
    assert list(c["weapons"][0]["skills"]) == ["0", "1", "10"]
    assert '"trigger": null' in text


def test_client_json_defaults(tmp_path):
    out = tmp_path / "o"
    s = make_mod(tmp_path / "s")
    build(str(s), str(out), fake_compile)
    c = json.loads((out / "example_gun/client.json").read_text(encoding="utf-8"))
    assert "attacks" not in c
    assert c["weapons"][0]["skills"] == {}


# ---- CLI ----

def test_cli_has_no_attack_skill_line(tmp_path, capsys, monkeypatch):
    from gfmod_sdk import build as build_mod, cli
    monkeypatch.setattr(build_mod, "_default_compile", fake_compile)
    s = make_mod(tmp_path / "s")
    assert cli.main(["build", str(s), "-o", str(tmp_path / "o")]) == 0
    assert "技能" not in capsys.readouterr().out


def test_weapon_effects_param(tmp_path):
    from gfmod_sdk.extract import read_declarations
    p = tmp_path / "a.py"
    p.write_text('@weapon(sid=1902, base=1002, name="n", effects=1404)\nclass P: pass\n', encoding="utf-8")
    assert read_declarations(str(p))[0]["effects"] == 1404
    assert err(tmp_path, '@weapon(sid=1902, base=1002, name="n", effects="1404")\nclass P: pass\n').lineno == 1
    assert err(tmp_path, '@weapon(sid=1902, base=1002, name="n", effects=True)\nclass P: pass\n').lineno == 1
