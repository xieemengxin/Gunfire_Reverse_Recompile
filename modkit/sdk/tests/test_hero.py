import json

import pytest

from gfmod_sdk import cli
from gfmod_sdk.build import HERO_SID_RANGE, build
from gfmod_sdk.extract import DeclarationError, read_declarations
from helpers import fake_compile, make_mod

HERO = '''from gfmod import hero

@hero(sid=%d, base=220, name={"SimpleCN": "拳师", "English": "Brawler"}, desc={"SimpleCN": "近战"},
      skills={"Reload": 9051, "Space": 9052}, start_weapon=%d)
class Brawler:
    m_BaseAttr = {"HPMax": 10000}
'''


def w(tmp_path, src):
    p = tmp_path / "a.py"
    p.write_text(src, encoding="utf-8")
    return str(p)


def err(tmp_path, src):
    with pytest.raises(DeclarationError) as e:
        read_declarations(w(tmp_path, src))
    return e.value


def test_extract_hero(tmp_path):
    r = read_declarations(w(tmp_path, HERO % (501, 1950)))
    assert r == [{"kind": "hero", "sid": 501, "base": 220, "name": {"SimpleCN": "拳师", "English": "Brawler"},
                  "desc": {"SimpleCN": "近战"}, "skills": {"Reload": 9051, "Space": 9052}, "start_weapon": 1950, "extra_skills": [], "modes": [], "keys": {}, "replace": {},
                  "class_name": "Brawler", "lineno": 3}]


def test_extract_minimal_and_positional_and_gfmod_dot(tmp_path):
    r = read_declarations(w(tmp_path, '''import gfmod

@gfmod.hero(501, 205, "甲")
class A:
    pass
'''))
    assert r[0]["name"] == {"default": "甲"} and r[0]["skills"] == {} and r[0]["desc"] == {} and r[0]["start_weapon"] is None


@pytest.mark.parametrize("call,msg", [
    ('hero(sid=501, base=220)', "缺少参数 name"),
    ('hero(base=220, name="x")', "缺少参数 sid"),
    ('hero(sid=501, base=220, name="x", skills=[1])', "skills 必须是"),
    ('hero(sid=501, base=220, name="x", skills={1: 2})', "槽名必须是字符串"),
    ('hero(sid=501, base=220, name="x", skills={"Reload": "a"})', "技能 SID"),
    ('hero(sid=501, base=220, name="x", start_weapon="1202")', "start_weapon 必须是"),
    ('hero(sid=501, base=220, name="x", start_weapon=True)', "start_weapon 必须是"),
    ('hero(sid=501, base=220, name="x", bogus=1)', "没有参数 bogus"),
    ('hero(sid=501, base=x, name="x")', "必须是字面量"),
    ('hero(*a)', "不能使用"),
])
def test_extract_bad_calls(tmp_path, call, msg):
    assert msg in err(tmp_path, "@%s\nclass A:\n    pass\n" % call).message


@pytest.mark.parametrize("attr", ["m_SID", "m_Shape", "m_Career"])
def test_extract_forbidden_attr(tmp_path, attr):
    e = err(tmp_path, '@hero(sid=501, base=220, name="x")\nclass A:\n    %s = 1\n' % attr)
    assert attr in e.message and e.lineno == 3


def build_hero(tmp_path, text, mod_id="example_hero"):
    src = make_mod(tmp_path / "src", mod_id, files={"logic/h.py": text})
    build(src, tmp_path / "out", fake_compile)
    return json.loads((tmp_path / "out" / mod_id / "client.json").read_text(encoding="utf-8"))


def test_build_client_json(tmp_path):
    c = build_hero(tmp_path, HERO % (501, 1950))
    assert c["heroes"] == [{"sid": 501, "base": 220, "name": {"SimpleCN": "拳师", "English": "Brawler"}, "desc": {"SimpleCN": "近战"},
                            "skills": {"Reload": 9051, "Space": 9052}, "start_weapon": 1950, "extra_skills": []}]


def test_build_without_heroes_has_no_key(tmp_path):
    c = build_hero(tmp_path, "x = 1\n")
    assert "heroes" not in c


@pytest.mark.parametrize("sid", [499, 1000, 220, 0])
def test_build_sid_out_of_range(tmp_path, sid):
    with pytest.raises(DeclarationError, match="超出英雄区间"):
        build_hero(tmp_path, HERO % (sid, 1950))


@pytest.mark.parametrize("sid", HERO_SID_RANGE)
def test_build_range_edges(tmp_path, sid):
    assert build_hero(tmp_path, HERO % (sid, 1950))["heroes"][0]["sid"] == sid


def test_build_duplicate(tmp_path):
    text = HERO % (501, 1950) + "\n" + HERO.replace("Brawler", "Other") % (501, 1950)
    with pytest.raises(DeclarationError, match="重复"):
        build_hero(tmp_path, text)


def test_build_start_weapon_must_be_weapon_range(tmp_path):
    with pytest.raises(DeclarationError, match="start_weapon"):
        build_hero(tmp_path, HERO % (501, 20))


def test_cli_prints_heroes(tmp_path, capsys):
    src = make_mod(tmp_path / "src", "h1", files={"logic/h.py": HERO % (501, 1950)})
    assert cli.main(["build", str(src), "-o", str(tmp_path / "out")]) == 0
    assert "英雄 sid: 501" in capsys.readouterr().out


def test_example_hero_builds(tmp_path):
    import os
    src = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "examples", "example_hero")
    build(src, tmp_path / "o", fake_compile)
    c = json.loads((tmp_path / "o" / "example_hero" / "client.json").read_text(encoding="utf-8"))
    assert [h["sid"] for h in c["heroes"]] == [501] and c["heroes"][0]["start_weapon"] == 1950
    assert c["heroes"][0]["skills"] == {"": 9067, "Career": 9064, "Left": 9062, "Reload": 9060, "Right": 9068, "Space": 9061, "Throw": 9065}
    assert [a["sid"] for a in c["attacks"]] == [9060, 9061, 9062, 9063, 9064, 9065, 9066, 9067, 9068, 9069, 9070, 9071, 9072, 9073, 9074, 9075]
    assert [a["base"] for a in c["attacks"]] == [1331, 1332, 1330, 9404, 1329, 1434, 1435, 1334, 1336, 1335, 1681, 1337, 1439, 8020, 5327, 5337]
    assert c["weapons"][0]["base"] == 1202 and c["weapons"][0]["skills"] == {"0": {"skill": 9063, "trigger": "TRIGGER_SINGLE"}}


def test_extra_skills_extracted_and_built(tmp_path):
    text = (HERO % (501, 1950)).replace('start_weapon=1950)', 'start_weapon=1950,\n      extra_skills=[{"key": "Z", "skill": 9061}, {"key": "F5", "skill": 9062}])')
    r = read_declarations(w(tmp_path, text))
    assert r[0]["extra_skills"] == [{"key": "Z", "skill": 9061}, {"key": "F5", "skill": 9062}]
    assert build_hero(tmp_path / "b", text)["heroes"][0]["extra_skills"] == r[0]["extra_skills"]


@pytest.mark.parametrize("extra,msg", [
    ('[{"key": "E", "skill": 1}]', "不可用"), ('[{"key": "z", "skill": 1}]', "不可用"), ('[{"key": "Space", "skill": 1}]', "不可用"),
    ('[{"key": 1, "skill": 1}]', "不可用"), ('[{"key": "Z", "skill": 1}, {"key": "Z", "skill": 2}]', "重复"),
    ('[{"key": "Z"}]', "每一项"), ('[{"key": "Z", "skill": "1"}]', "每一项"), ('["9081"]', "每一项"), ('{"Z": 1}', "必须是"),
])
def test_extra_skills_bad(tmp_path, extra, msg):
    assert msg in err(tmp_path, '@hero(sid=501, base=220, name="x", extra_skills=%s)\nclass A:\n    pass\n' % extra).message


def test_replace_extracted_and_validated(tmp_path):
    r = read_declarations(w(tmp_path, '@hero(sid=501, base=220, name="x", replace={1435: 9072})\nclass A:\n    pass\n'))
    assert r[0]["replace"] == {1435: 9072}


@pytest.mark.parametrize("rep", ['[1]', '{"a": 1}', '{1: "b"}', '{1: True}'])
def test_replace_bad(tmp_path, rep):
    assert "replace" in err(tmp_path, '@hero(sid=501, base=220, name="x", replace=%s)\nclass A:\n    pass\n' % rep).message
