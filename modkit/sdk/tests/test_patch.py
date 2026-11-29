import json

import pytest

from gfmod_sdk.build import build
from gfmod_sdk.extract import DeclarationError, read_declarations
from helpers import GUN, fake_compile, make_mod


def w(tmp_path, src):
    p = tmp_path / "a.py"
    p.write_text(src, encoding="utf-8")
    return str(p)


def err(tmp_path, src):
    with pytest.raises(DeclarationError) as e:
        read_declarations(w(tmp_path, src))
    return e.value


def build_files(tmp_path, files):
    out = tmp_path / "o"
    s = make_mod(tmp_path / "s", files=files)
    build(str(s), str(out), fake_compile)
    return json.loads((out / "example_gun/client.json").read_text(encoding="utf-8"))


# ---- 提取 ----

def test_extract_keyword_and_gfmod_dot(tmp_path):
    r = read_declarations(w(tmp_path, '''import gfmod

@gfmod.patch_weapon(sid=1002, name={"SimpleCN": "铁骑·改"}, desc="更大弹匣",
                    skills={0: {"skill": 9050, "trigger": "TRIGGER_SINGLE"}}, effects=1404)
class IronRiderTweak:
    m_ComponentAttr = {'Bullet': {'MaxBullet': 60}}
'''))
    assert r == [{
        "kind": "patch_weapon", "sid": 1002,
        "name": {"SimpleCN": "铁骑·改"}, "desc": {"default": "更大弹匣"},
        "skills": {0: {"skill": 9050, "trigger": "TRIGGER_SINGLE"}}, "effects": 1404,
        "class_name": "IronRiderTweak", "lineno": 3,
    }]


def test_extract_positional_order(tmp_path):
    r = read_declarations(w(tmp_path, '''@patch_weapon(1002, "名", {"English": "d"}, {1: {"skill": 9051}}, 1404)
class P:
    pass
'''))
    d = r[0]
    assert d["sid"] == 1002 and d["name"] == {"default": "名"} and d["desc"] == {"English": "d"}
    assert d["skills"] == {1: {"skill": 9051, "trigger": None}} and d["effects"] == 1404


def test_extract_defaults_none_not_empty(tmp_path):
    d = read_declarations(w(tmp_path, "@patch_weapon(1002)\nclass P:\n    pass\n"))[0]
    assert d["name"] is None and d["desc"] is None and d["skills"] == {} and d["effects"] is None
    d = read_declarations(w(tmp_path, "@patch_weapon(1002, name=None, desc=None)\nclass P:\n    pass\n"))[0]
    assert d["name"] is None and d["desc"] is None


def test_extract_does_not_confuse_with_weapon(tmp_path):
    r = read_declarations(w(tmp_path, '@weapon(1901, None, "n", template=1002, fire={0: {"skill": 9002, "trigger": "TRIGGER_AUTO"}}, stats={"Att": 1, "AttSpeed": 1})\nclass A: pass\n@patch_weapon(1002)\nclass B: pass\n'))
    assert [d["kind"] for d in r] == ["weapon", "patch_weapon"]


@pytest.mark.parametrize("src,msg", [
    ("@patch_weapon(sid=x)\nclass P: pass\n", "字面量"),
    ("@patch_weapon(1002, name=f())\nclass P: pass\n", "字面量"),
    ("@patch_weapon(name='n')\nclass P: pass\n", "缺少参数 sid"),
    ("@patch_weapon(1002, color=1)\nclass P: pass\n", "没有参数 color"),
    ("@patch_weapon(1002, 'n', 'd', {}, 1404, 7)\nclass P: pass\n", "位置参数过多"),
    ("@patch_weapon(1002, sid=1002)\nclass P: pass\n", "重复"),
    ("@patch_weapon(1002, name=5)\nclass P: pass\n", "name"),
    ("@patch_weapon(1002, desc=[1])\nclass P: pass\n", "desc"),
    ("@patch_weapon(1002, skills=[1])\nclass P: pass\n", "skills"),
    ("@patch_weapon(1002, skills={0: {'trigger': 'TRIGGER_X'}})\nclass P: pass\n", "skill"),
    ("@patch_weapon(1002, effects='1404')\nclass P: pass\n", "effects"),
    ("@patch_weapon(1002, effects=True)\nclass P: pass\n", "effects"),
])
def test_extract_errors(tmp_path, src, msg):
    e = err(tmp_path, "\n" + src)
    assert e.lineno == 2 and msg in e.message


# ---- 校验 ----

@pytest.mark.parametrize("sid", [1000, 2000, 9050, 0])
def test_sid_out_of_range(tmp_path, sid):
    s = make_mod(tmp_path / "s", files={"logic/a.py": "@patch_weapon(%d)\nclass P: pass\n" % sid})
    with pytest.raises(DeclarationError) as e:
        build(str(s), str(tmp_path / "o"), fake_compile)
    assert "区间" in e.value.message and e.value.lineno == 1
    assert not (tmp_path / "o").exists()


@pytest.mark.parametrize("sid", ['"1002"', "True", "1002.0"])
def test_sid_not_int(tmp_path, sid):
    s = make_mod(tmp_path / "s", files={"logic/a.py": "@patch_weapon(%s)\nclass P: pass\n" % sid})
    with pytest.raises(DeclarationError) as e:
        build(str(s), str(tmp_path / "o"), fake_compile)
    assert "整数" in e.value.message


def test_boundaries_ok(tmp_path):
    c = build_files(tmp_path, {"logic/a.py": "@patch_weapon(1001)\nclass A: pass\n@patch_weapon(1999)\nclass B: pass\n"})
    assert [p["sid"] for p in c["patches"]] == [1001, 1999]


def test_same_sid_twice_stacks_in_order(tmp_path):
    src = '''@patch_weapon(1002, name="一", effects=1404)
class First:
    pass

@patch_weapon(sid=1002, name="二")
class Second:
    pass
'''
    c = build_files(tmp_path, {"logic/a.py": src})
    assert c["patches"] == [
        {"sid": 1002, "name": {"default": "一"}, "desc": None, "skills": {}, "effects": 1404},
        {"sid": 1002, "name": {"default": "二"}, "desc": None, "skills": {}, "effects": None},
    ]


def test_same_sid_across_files_ordered_by_path_then_line(tmp_path):
    c = build_files(tmp_path, {
        "logic/b.py": '@patch_weapon(1002, name="b")\nclass B: pass\n',
        "logic/a.py": '\n\n@patch_weapon(1002, name="a2")\nclass A2: pass\n@patch_weapon(1002, name="a1")\nclass A1: pass\n',
    })
    assert [p["name"]["default"] for p in c["patches"]] == ["a2", "a1", "b"]


def test_patch_conflicts_with_weapon_same_mod(tmp_path):
    files = {
        "logic/guns.py": GUN % (1901, 1),
        "logic/p.py": "\n@patch_weapon(1901, name='x')\nclass P: pass\n",
    }
    s = make_mod(tmp_path / "s", files=files)
    with pytest.raises(DeclarationError) as e:
        build(str(s), str(tmp_path / "o"), fake_compile)
    assert e.value.lineno == 2 and e.value.path.endswith("p.py")
    assert "1901" in e.value.message and "新增" in e.value.message
    assert "guns.py:3" in e.value.message
    assert not (tmp_path / "o").exists()


def test_patch_conflicts_with_weapon_same_file_either_order(tmp_path):
    for i, src in enumerate([
        '@patch_weapon(1901)\nclass P: pass\n@weapon(1901, None, "n", template=1002, fire={0: {"skill": 9002, "trigger": "TRIGGER_AUTO"}}, stats={"Att": 1, "AttSpeed": 1})\nclass W: pass\n',
        '@weapon(1901, None, "n", template=1002, fire={0: {"skill": 9002, "trigger": "TRIGGER_AUTO"}}, stats={"Att": 1, "AttSpeed": 1})\nclass W: pass\n@patch_weapon(1901)\nclass P: pass\n',
    ]):
        s = make_mod(tmp_path / ("s%d" % i), files={"logic/a.py": src})
        with pytest.raises(DeclarationError) as e:
            build(str(s), str(tmp_path / ("o%d" % i)), fake_compile)
        assert "新增" in e.value.message and "a.py:" in e.value.message


def test_patch_may_use_other_sid_than_weapons(tmp_path):
    c = build_files(tmp_path, {"logic/a.py": GUN % (1901, 1) + '@patch_weapon(1002)\nclass P: pass\n'})
    assert [p["sid"] for p in c["patches"]] == [1002] and [x["sid"] for x in c["weapons"]] == [1901]


# ---- client.json ----

def test_client_json_full_content_and_key_order(tmp_path):
    src = '''from gfmod import weapon, patch_weapon

@weapon(sid=1903, template=1002, name="三", fire={0: {"skill": 9002, "trigger": "TRIGGER_AUTO"}}, stats={"Att": 1, "AttSpeed": 1})
class W3:
    pass

@patch_weapon(1005, desc={"SimpleCN": "新描述"})
class PB:
    pass

@patch_weapon(1002, name={"SimpleCN": "铁骑·改"}, desc={"SimpleCN": "弹匣更大的铁骑"},
              skills={10: {"skill": 9060}, 0: {"skill": 9050, "trigger": "TRIGGER_SINGLE"}}, effects=1404)
class PA:
    m_ComponentAttr = {'Bullet': {'MaxBullet': 60}}
'''
    out = tmp_path / "o"
    s = make_mod(tmp_path / "s", files={"logic/a.py": src})
    build(str(s), str(out), fake_compile)
    c = json.loads((out / "example_gun/client.json").read_text(encoding="utf-8"))
    assert list(c) == ["patches", "weapons", "monsters", "acts", "levels"]
    assert c["patches"] == [
        {"sid": 1002, "name": {"SimpleCN": "铁骑·改"}, "desc": {"SimpleCN": "弹匣更大的铁骑"},
         "skills": {"0": {"skill": 9050, "trigger": "TRIGGER_SINGLE"}, "10": {"skill": 9060, "trigger": None}},
         "effects": 1404},
        {"sid": 1005, "name": None, "desc": {"SimpleCN": "新描述"}, "skills": {}, "effects": None},
    ]
    assert list(c["patches"][0]) == ["sid", "name", "desc", "skills", "effects"]
    assert list(c["patches"][0]["skills"]) == ["0", "10"]
    assert [x["sid"] for x in c["weapons"]] == [1903] and "attacks" not in c
    text = (out / "example_gun/client.json").read_text(encoding="utf-8")
    assert text.index('"patches"') < text.index('"weapons"')
    assert '"name": null' in text


def test_client_json_no_patches_default(tmp_path):
    c = build_files(tmp_path, {"logic/guns.py": GUN % (1901, 1)})
    assert c["patches"] == []
    assert list(c) == ["patches", "weapons", "monsters", "acts", "levels"]


def test_patch_only_mod(tmp_path):
    c = build_files(tmp_path, {"logic/a.py": "@patch_weapon(1002, effects=1404)\nclass P: pass\n"})
    assert c["weapons"] == [] and "attacks" not in c and len(c["patches"]) == 1


# ---- CLI ----

def cli_run(tmp_path, monkeypatch, capsys, files):
    from gfmod_sdk import build as build_mod, cli
    monkeypatch.setattr(build_mod, "_default_compile", fake_compile)
    s = make_mod(tmp_path / "s", files=files)
    rc = cli.main(["build", str(s), "-o", str(tmp_path / "o")])
    return rc, capsys.readouterr()


def test_cli_prints_patched_sids_dedup_sorted(tmp_path, capsys, monkeypatch):
    src = ('@patch_weapon(1005)\nclass A: pass\n@patch_weapon(1002)\nclass B: pass\n'
           '@patch_weapon(1005, name="x")\nclass C: pass\n')
    rc, cap = cli_run(tmp_path, monkeypatch, capsys, {"logic/a.py": src})
    assert rc == 0
    assert "修改武器 sid: 1002, 1005" in cap.out
    assert cap.out.count("1005") == 1


def test_cli_no_patch_line_without_patches(tmp_path, capsys, monkeypatch):
    rc, cap = cli_run(tmp_path, monkeypatch, capsys, {"logic/guns.py": GUN % (1901, 1)})
    assert rc == 0 and "修改" not in cap.out and "武器 sid: 1901" in cap.out


def test_cli_reports_conflict(tmp_path, capsys, monkeypatch):
    rc, cap = cli_run(tmp_path, monkeypatch, capsys,
                      {"logic/a.py": GUN % (1901, 1) + "@patch_weapon(1901)\nclass P: pass\n"})
    assert rc == 1 and "新增" in cap.err
