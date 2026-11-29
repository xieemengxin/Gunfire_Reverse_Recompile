"""SDK：@hero 的公共提取 / 校验 / client.json（mod 英雄只有从零的一种，专属字段见 test_hero_scratch.py）；克隆形态 base= 已删除。"""
import ast
import json
import os

import pytest

from gfmod_sdk import build as B
from gfmod_sdk import cli
from gfmod_sdk.build import HERO_SID_RANGE, build
from gfmod_sdk.extract import _HERO_PARAMS, DeclarationError, read_declarations
from helpers import fake_compile, make_mod
from test_hero_scratch import MODKIT, SRC, build_src, model_files

SECOND = '''
@hero(sid=%d, name="y", slots={"Career": 9090, "Throw": 9084}, model="assets/p", career=600, shape=10600)
class H2:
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


def hero_src(sid=540, extra=""):
    return (SRC % extra).replace("@hero(sid=540,", "@hero(sid=%d," % sid)


def build_text(tmp_path, text, mod_id="m"):
    files = {"logic/h.py": text}
    files.update(model_files())
    build(make_mod(tmp_path / "src", mod_id, files=files), tmp_path / "out", fake_compile, hero_check=lambda *a: [])
    return json.loads((tmp_path / "out" / mod_id / "client.json").read_text(encoding="utf-8"))


# ---- 克隆形态已删除 ----

def test_base_form_is_an_error_pointing_to_the_scratch_form(tmp_path):
    e = err(tmp_path, '@hero(sid=501, base=220, name="x")\nclass A:\n    pass\n')
    assert "base=" in e.message and "从零" in e.message and "hero_from_scratch.md" in e.message and e.lineno == 1
    assert "base=" in err(tmp_path, '@hero(501, 205, "甲")\nclass A:\n    pass\n').message      # 位置参数的 base 同样报错


@pytest.mark.parametrize("kw", ["skills", "replace"])
def test_clone_only_parameters_are_gone(tmp_path, kw):
    assert "没有参数 %s" % kw in err(tmp_path, '@hero(sid=540, name="x", %s={})\nclass A:\n    pass\n' % kw).message


def test_params_match_runtime_signature():
    init = ast.parse(open(os.path.join(MODKIT, "runtime", "gfmod", "__init__.py"), encoding="utf-8").read())
    fn = next(n for n in init.body if isinstance(n, ast.FunctionDef) and n.name == "hero")
    assert tuple(a.arg for a in fn.args.args) == _HERO_PARAMS


# ---- 提取 ----

def test_extract_hero(tmp_path):
    r = read_declarations(w(tmp_path, hero_src(extra=', desc={"SimpleCN": "近战"}, start_weapon=1202')))
    h = [d for d in r if d["kind"] == "hero"][0]
    assert h["sid"] == 540 and h["base"] is None and h["name"] == {"SimpleCN": "拳师"} and h["desc"] == {"SimpleCN": "近战"}
    assert h["start_weapon"] == 1202 and h["extra_skills"] == [] and h["modes"] == [] and h["keys"] == {}
    assert "skills" not in h and "replace" not in h


@pytest.mark.parametrize("call,msg", [
    ('hero(sid=540)', "缺少参数 name"),
    ('hero(name="x")', "缺少参数 sid"),
    ('hero(sid=540, name="x", start_weapon="1202")', "start_weapon 必须是"),
    ('hero(sid=540, name="x", start_weapon=True)', "start_weapon 必须是"),
    ('hero(sid=540, name="x", bogus=1)', "没有参数 bogus"),
    ('hero(sid=x, name="x")', "必须是字面量"),
    ('hero(*a)', "不能使用"),
])
def test_extract_bad_calls(tmp_path, call, msg):
    assert msg in err(tmp_path, "@%s\nclass A:\n    pass\n" % call).message


@pytest.mark.parametrize("attr", ["m_SID", "m_Shape", "m_Career"])
def test_extract_forbidden_attr(tmp_path, attr):
    e = err(tmp_path, '@hero(sid=540, name="x", slots={"Career": 9090, "Throw": 9084})\nclass A:\n    %s = 1\n' % attr)
    assert attr in e.message and e.lineno == 3


# ---- 构建 ----

def test_build_client_json_has_no_clone_fields(tmp_path):
    h = build_src(tmp_path, ', desc={"SimpleCN": "近战"}')["heroes"][0]
    assert "base" not in h and "skills" not in h
    assert h["sid"] == 540 and h["desc"] == {"SimpleCN": "近战"} and h["start_weapon"] == 1202 and h["extra_skills"] == []


def test_build_without_heroes_has_no_key(tmp_path):
    src = make_mod(tmp_path / "src", "m", files={"logic/x.py": "x = 1\n"})
    build(src, tmp_path / "out", fake_compile)
    assert "heroes" not in json.loads((tmp_path / "out" / "m" / "client.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("sid", [499, 1000, 220, 0])
def test_build_sid_out_of_range(tmp_path, sid):
    with pytest.raises(DeclarationError, match="超出英雄区间"):
        build_text(tmp_path, hero_src(sid, ", career=600, shape=10600"))


@pytest.mark.parametrize("sid", HERO_SID_RANGE)
def test_build_range_edges(tmp_path, sid):
    assert build_text(tmp_path, hero_src(sid, ", career=600, shape=10600"))["heroes"][0]["sid"] == sid


def test_build_duplicate(tmp_path):
    with pytest.raises(DeclarationError, match="重复"):
        build_text(tmp_path, hero_src() + SECOND % 540)


def test_build_start_weapon_must_be_weapon_range(tmp_path):
    with pytest.raises(DeclarationError, match="start_weapon"):
        build_src(tmp_path, ", start_weapon=20")


def test_cli_prints_heroes(tmp_path, capsys, monkeypatch):
    files = {"logic/h.py": hero_src()}
    files.update(model_files())
    src = make_mod(tmp_path / "src", "h1", files=files)
    monkeypatch.setattr(B.build, "__defaults__", (None, lambda *a: [], None))  # 资源包核对换成桩（假资源包），不做 mod shader 匹配检查
    assert cli.main(["build", str(src), "-o", str(tmp_path / "out")]) == 0
    assert "英雄 sid: 540" in capsys.readouterr().out


def test_extra_skills_extracted_and_built(tmp_path):
    extra = ', extra_skills=[{"key": "Z", "skill": 9061}, {"key": "F5", "skill": 9062}]'
    r = [d for d in read_declarations(w(tmp_path, hero_src(extra=extra))) if d["kind"] == "hero"]
    assert r[0]["extra_skills"] == [{"key": "Z", "skill": 9061}, {"key": "F5", "skill": 9062}]
    assert build_src(tmp_path / "b", extra)["heroes"][0]["extra_skills"] == r[0]["extra_skills"]


@pytest.mark.parametrize("extra,msg", [
    ('[{"key": "E", "skill": 1}]', "不可用"), ('[{"key": "z", "skill": 1}]', "不可用"), ('[{"key": "Space", "skill": 1}]', "不可用"),
    ('[{"key": 1, "skill": 1}]', "不可用"), ('[{"key": "Z", "skill": 1}, {"key": "Z", "skill": 2}]', "重复"),
    ('[{"key": "Z"}]', "每一项"), ('[{"key": "Z", "skill": "1"}]', "每一项"), ('["9081"]', "每一项"), ('{"Z": 1}', "必须是"),
])
def test_extra_skills_bad(tmp_path, extra, msg):
    assert msg in err(tmp_path, '@hero(sid=540, name="x", extra_skills=%s)\nclass A:\n    pass\n' % extra).message
