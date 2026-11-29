"""@attack 已删除（构建报错并指向 @skill）；client.json 不再有 attacks。"""
import json

import pytest

from gfmod_sdk.build import build
from gfmod_sdk.extract import ATTACK_REMOVED, DeclarationError, read_declarations
from helpers import fake_compile, make_mod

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


@pytest.mark.parametrize("src", [ATK % (9050, 1), 'import gfmod\n@gfmod.attack(9050, 9404)\nclass A: pass\n', '@attack(9050)\nclass A: pass\n'])
def test_attack_is_a_build_error_pointing_to_skill(tmp_path, src):
    e = err(tmp_path, src)
    assert e.message == ATTACK_REMOVED and "@skill" in e.message and "skill_from_scratch.md" in e.message
    with pytest.raises(DeclarationError, match="@attack"):
        build(str(make_mod(tmp_path / "s", files={"logic/a.py": src})), str(tmp_path / "o"), fake_compile)


def test_client_json_has_no_attacks(tmp_path):
    out = tmp_path / "o"
    build(str(make_mod(tmp_path / "s")), str(out), fake_compile)
    assert "attacks" not in json.loads((out / "example_gun/client.json").read_text(encoding="utf-8"))


def test_cli_has_no_attack_skill_line(tmp_path, capsys, monkeypatch):
    from gfmod_sdk import build as build_mod, cli
    monkeypatch.setattr(build_mod, "_default_compile", fake_compile)
    s = make_mod(tmp_path / "s")
    assert cli.main(["build", str(s), "-o", str(tmp_path / "o")]) == 0
    assert "技能" not in capsys.readouterr().out
