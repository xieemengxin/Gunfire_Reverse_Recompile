import json

import pytest

from gfmod_sdk.build import ATTACK_SID_RANGE, build
from gfmod_sdk.extract import DeclarationError, read_declarations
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


# ---- attack 提取 ----

def test_attack_keyword_positional_and_gfmod_dot(tmp_path):
    r = read_declarations(w(tmp_path, '''import gfmod

@gfmod.attack(sid=9050, base=9404, name={"SimpleCN": "甲"})
class A:
    m_BulletUse = 1

@attack(9051, 9405, "乙")
class B:
    pass

@attack(9052, 9406)
class C:
    pass
'''))
    assert [d["sid"] for d in r] == [9050, 9051, 9052]
    assert r[0] == {"kind": "attack", "sid": 9050, "base": 9404, "name": {"SimpleCN": "甲"},
                    "class_name": "A", "lineno": 3, "nodes": []}
    assert r[1]["name"] == {"default": "乙"} and r[1]["base"] == 9405
    assert r[2]["name"] == {} and r[2]["class_name"] == "C"


def test_attack_nodes_sorted(tmp_path):
    r = read_declarations(w(tmp_path, '''@attack(9050, 9404)
class A:
    class Node10:
        pass
    class Node2:
        @classmethod
        def Hit(cls, skill):
            pass
    class Helper:
        pass
    class Node0:
        pass
'''))
    assert r[0]["nodes"] == [0, 2, 10]


@pytest.mark.parametrize("name", ["NodeA", "Node", "Node_1", "Node1a", "Nodes"])
def test_attack_bad_inner_class_name(tmp_path, name):
    e = err(tmp_path, '@attack(9050, 9404)\nclass A:\n    x = 1\n    class %s:\n        pass\n' % name)
    assert e.lineno == 4 and name in e.message


def test_attack_duplicate_node(tmp_path):
    e = err(tmp_path, '@attack(9050, 9404)\nclass A:\n    class Node1:\n        pass\n    class Node01:\n        pass\n')
    assert e.lineno == 5 and "1" in e.message


@pytest.mark.parametrize("src", [
    '@attack(base=1)\nclass A: pass\n',
    '@attack(sid=9050)\nclass A: pass\n',
    '@attack()\nclass A: pass\n',
    '@attack(9050, 1, "n", 4)\nclass A: pass\n',
    '@attack(9050, 1, foo=2)\nclass A: pass\n',
    '@attack(9050, 1, sid=3)\nclass A: pass\n',
])
def test_attack_bad_params(tmp_path, src):
    assert err(tmp_path, "\n" + src).lineno == 2


def test_attack_missing_param_message(tmp_path):
    assert "base" in err(tmp_path, '@attack(sid=9050)\nclass A: pass\n').message


def test_attack_non_literal_reports_decorator_line(tmp_path):
    e = err(tmp_path, 'X = 9050\n\n@attack(sid=X, base=1)\nclass A: pass\n')
    assert e.lineno == 3 and "字面量" in e.message


def test_attack_bad_name(tmp_path):
    assert err(tmp_path, '@attack(9050, 1, {"a": 3})\nclass A: pass\n').lineno == 1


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
    e = err(tmp_path, 'S = {}\n@weapon(1, 2, "n", skills=S)\nclass P: pass\n')
    assert e.lineno == 2 and "字面量" in e.message


def test_weapon_skills_value_non_literal(tmp_path):
    e = err(tmp_path, 'X = 1\n@weapon(1, 2, "n", skills={0: {"skill": X}})\nclass P: pass\n')
    assert e.lineno == 2


def test_weapon_too_many_positional(tmp_path):
    assert err(tmp_path, '@weapon(1, 2, "n", "d", {}, 6, 7)\nclass P: pass\n').lineno == 1


# ---- build 校验 ----

def run_build(tmp_path, files):
    src = make_mod(tmp_path / "s", files=files)
    return build(str(src), str(tmp_path / "o"), fake_compile)


@pytest.mark.parametrize("sid", [8999, 10000, 1902, 0])
def test_attack_sid_out_of_range(tmp_path, sid):
    with pytest.raises(DeclarationError) as e:
        run_build(tmp_path, {"logic/a.py": ATK % (sid, 1)})
    assert e.value.lineno == 3 and "9000" in e.value.message


@pytest.mark.parametrize("sid", [9000, 9999])
def test_attack_sid_range_edges(tmp_path, sid):
    assert ATTACK_SID_RANGE == (9000, 9999)
    run_build(tmp_path, {"logic/a.py": ATK % (sid, 1)})


def test_attack_non_int_sid_and_base(tmp_path):
    with pytest.raises(DeclarationError) as e:
        run_build(tmp_path, {"logic/a.py": '@attack(sid="x", base=1)\nclass A: pass\n'})
    assert "sid" in e.value.message
    with pytest.raises(DeclarationError) as e:
        run_build(tmp_path / "2", {"logic/a.py": '@attack(sid=9050, base="b")\nclass A: pass\n'})
    assert "base" in e.value.message
    with pytest.raises(DeclarationError):
        run_build(tmp_path / "3", {"logic/a.py": '@attack(sid=True, base=1)\nclass A: pass\n'})


def test_attack_duplicate_sid_reports_both(tmp_path):
    with pytest.raises(DeclarationError) as e:
        run_build(tmp_path, {"logic/a.py": ATK % (9050, 1), "logic/b.py": ATK % (9050, 2)})
    msg = str(e.value)
    assert "a.py:3" in msg and "b.py:3" in msg


def test_weapon_and_attack_sid_spaces_independent(tmp_path):
    run_build(tmp_path, {"logic/a.py": ATK % (9050, 1) + "\n" + GUN % (1902, 1)})
    # 武器 sid 不能落在攻击区间，反之亦然
    with pytest.raises(DeclarationError):
        run_build(tmp_path / "2", {"logic/a.py": GUN % (9050, 1)})


# ---- client.json ----

def test_client_json_full_content_and_order(tmp_path):
    src = '''from gfmod import weapon, attack

@attack(sid=9060, base=9405)
class Later:
    pass

@attack(sid=9050, base=9404, name={"SimpleCN": "试爆弹", "English": "Test Bomb"})
class TestBomb:
    m_BulletUse = 1
    class Node2:
        pass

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
        "attacks": [
            {"sid": 9050, "base": 9404, "name": {"SimpleCN": "试爆弹", "English": "Test Bomb"}},
            {"sid": 9060, "base": 9405, "name": {}},
        ],
        "patches": [],
        "weapons": [
            {"sid": 1902, "base": 1002, "name": {"SimpleCN": "试作二型"}, "desc": {},
             "skills": {"0": {"skill": 9050, "trigger": "TRIGGER_SINGLE"},
                        "1": {"skill": 9050, "trigger": None},
                        "10": {"skill": 9060, "trigger": None}}, "effects": None, "look": None},
            {"sid": 1903, "base": 1002, "name": {"default": "三"}, "desc": {}, "skills": {}, "effects": None, "look": None},
        ],
    }
    # 槽号按数值升序（不是字符串序）写出
    assert list(c["weapons"][0]["skills"]) == ["0", "1", "10"]
    assert '"trigger": null' in text


def test_client_json_defaults(tmp_path):
    out = tmp_path / "o"
    s = make_mod(tmp_path / "s")
    build(str(s), str(out), fake_compile)
    c = json.loads((out / "example_gun/client.json").read_text(encoding="utf-8"))
    assert c["attacks"] == []
    assert c["weapons"][0]["skills"] == {}


def test_attack_only_mod(tmp_path):
    out = tmp_path / "o"
    s = make_mod(tmp_path / "s", files={"logic/a.py": ATK % (9050, 1)})
    build(str(s), str(out), fake_compile)
    c = json.loads((out / "example_gun/client.json").read_text(encoding="utf-8"))
    assert c["weapons"] == [] and [a["sid"] for a in c["attacks"]] == [9050]


def test_weapon_with_attack_in_one_mod_builds(tmp_path):
    src = ATK % (9050, 1) + '''
@weapon(sid=1902, base=1002, name="n", skills={0: {"skill": 9050}})
class P:
    pass
'''
    run_build(tmp_path, {"logic/a.py": src})


# ---- CLI ----

def test_cli_prints_skill_sids(tmp_path, capsys, monkeypatch):
    from gfmod_sdk import build as build_mod, cli
    monkeypatch.setattr(build_mod, "_default_compile", fake_compile)
    s = make_mod(tmp_path / "s", files={"logic/a.py": ATK % (9051, 2) + "\n" + ATK % (9050, 1)
                                        + "\n" + GUN % (1901, 1)})
    assert cli.main(["build", str(s), "-o", str(tmp_path / "o")]) == 0
    out = capsys.readouterr().out
    assert "武器 sid: 1901" in out and "技能 sid: 9050, 9051" in out


def test_cli_no_skill_line_without_attacks(tmp_path, capsys, monkeypatch):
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


PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 16


def look_mod(tmp_path, look, files=None):
    src = make_mod(tmp_path / "s", files={"logic/a.py": '@weapon(sid=1903, base=1002, name="n", look=%s)\nclass P: pass\n' % look})
    for rel, data in (files or {}).items():
        p = src / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    return src


def test_look_assets_are_copied_and_listed(tmp_path):
    src = look_mod(tmp_path, '{"textures": {"*": "assets/./gun.png"}, "icon": "assets/icon.png"}',
                   {"assets/gun.png": PNG, "assets/icon.png": PNG, "assets/unused.png": PNG})
    out = tmp_path / "o"
    build(str(src), str(out), fake_compile)
    c = json.loads((out / "example_gun/client.json").read_text(encoding="utf-8"))
    assert c["weapons"][0]["look"] == {"textures": {"*": "assets/gun.png"}, "icon": "assets/icon.png"}
    assert (out / "example_gun/assets/gun.png").read_bytes() == PNG
    assert (out / "example_gun/assets/icon.png").exists()
    assert not (out / "example_gun/assets/unused.png").exists()      # 只带声明里引用的文件


@pytest.mark.parametrize("look,files,msg", [
    ('{"textures": {"*": "assets/gun.png"}}', {}, "不存在"),
    ('{"textures": {"*": "assets/gun.png"}}', {"assets/gun.png": b"not a png at all"}, "不是 PNG"),
    ('{"icon": "../outside.png"}', {}, "mod 目录内"),
    ('{}', {}, "至少"),
    ('{"textures": {"*": 5}}', {}, "textures"),
    ('{"model": "x.glb"}', {}, "不认识的键"),
    ('"gun.png"', {}, "字典"),
])
def test_look_errors(tmp_path, look, files, msg):
    src = look_mod(tmp_path, look, files)
    with pytest.raises(DeclarationError) as e:
        build(str(src), str(tmp_path / "o"), fake_compile)
    assert msg in str(e.value) and e.value.lineno == 1
    assert not (tmp_path / "o").exists()
