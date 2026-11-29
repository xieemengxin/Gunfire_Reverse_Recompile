import pytest

from gfmod_sdk.extract import DeclarationError, read_declarations


def w(tmp_path, src):
    p = tmp_path / "g.py"
    p.write_text(src, encoding="utf-8")
    return str(p)


def test_keyword_and_positional_and_multiple(tmp_path):
    p = w(tmp_path, '''from gfmod import weapon
import gfmod

@weapon(sid=1901, template=1002, name={"SimpleCN": "甲", "English": "A"}, desc={"SimpleCN": "d"}, fire={0: {"skill": 9002, "trigger": "TRIGGER_AUTO"}}, stats={"Att": 1, "AttSpeed": 1})
class A:
    pass

@gfmod.weapon(1902, None, {"English": "B"}, template=1003, fire={0: {"skill": 9002, "trigger": "TRIGGER_AUTO"}}, stats={"Att": 1, "AttSpeed": 1})
class B:
    pass
''')
    r = read_declarations(p)
    assert [d["sid"] for d in r] == [1901, 1902]
    assert r[0]["kind"] == "weapon" and r[0]["class_name"] == "A" and r[0]["lineno"] == 4
    assert r[0]["name"] == {"SimpleCN": "甲", "English": "A"}
    assert r[1]["template"] == 1003 and r[1]["desc"] == {} and r[1]["class_name"] == "B"


def test_str_name_normalized(tmp_path):
    r = read_declarations(w(tmp_path, '@weapon(1, None, "x", desc="y", template=1002, fire={0: {"skill": 9002, "trigger": "TRIGGER_AUTO"}}, stats={"Att": 1, "AttSpeed": 1})\nclass A: pass\n'))
    assert r[0]["name"] == {"default": "x"} and r[0]["desc"] == {"default": "y"}


def test_non_literal_reports_decorator_line(tmp_path):
    p = w(tmp_path, 'X = len("a")\n\n@weapon(sid=X, base=1, name="n")\nclass A: pass\n')
    with pytest.raises(DeclarationError) as e:
        read_declarations(p)
    assert e.value.lineno == 3 and e.value.path == p
    assert str(e.value).startswith("%s:3: " % p)


def test_missing_args(tmp_path):
    with pytest.raises(DeclarationError) as e:
        read_declarations(w(tmp_path, '@weapon(sid=1, base=2)\nclass A: pass\n'))
    assert "name" in str(e.value)


def test_non_str_dict_entries(tmp_path):
    with pytest.raises(DeclarationError):
        read_declarations(w(tmp_path, '@weapon(1, 2, {"a": 3})\nclass A: pass\n'))


def test_syntax_error(tmp_path):
    with pytest.raises(DeclarationError) as e:
        read_declarations(w(tmp_path, 'x = 1\ndef (:\n'))
    assert e.value.lineno == 2


def test_does_not_execute(tmp_path):
    marker = tmp_path / "ran"
    p = w(tmp_path, 'open(%r, "w").write("x")\n' % str(marker))
    assert read_declarations(p) == []
    assert not marker.exists()


def test_top_level_constants_allowed(tmp_path):
    # 文件顶层的常量（字面量 / 常量表达式 / 对常量的下标）可以在声明里引用，便于把数值集中放在文件顶部
    src = 'T = {"sid": 1901, "tpl": 1000 + 2}\nNAME = "n"\n@weapon(sid=T["sid"], template=T["tpl"], name=NAME, fire={0: {"skill": 9002, "trigger": "TRIGGER_AUTO"}}, stats={"Att": 1, "AttSpeed": 1})\nclass A: pass\n'
    d = read_declarations(w(tmp_path, src))[0]
    assert (d["sid"], d["template"], d["name"]) == (1901, 1002, {"default": "n"})
