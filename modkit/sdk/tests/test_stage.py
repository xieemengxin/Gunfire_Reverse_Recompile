import json

import pytest

from gfmod_sdk.build import build
from gfmod_sdk.extract import DeclarationError, read_declarations
from helpers import fake_compile, make_mod

MON = '''from gfmod import monster

@monster(sid=%d, base=21013, name={"SimpleCN": "试作兵", "English": "Proto"})
class M%d:
    m_RunSpeedUpMul = 8000
    class Config:
        m_PerformList = (38011,)
'''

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
    return out / "example_gun", json.loads((out / "example_gun/client.json").read_text(encoding="utf-8"))


def build_err(tmp_path, files):
    with pytest.raises(DeclarationError) as e:
        build_files(tmp_path, files)
    return str(e.value)


# ---- 怪物 ----

def test_extract_monster(tmp_path):
    (d,) = read_declarations(w(tmp_path, MON % (40011, 1)))
    assert d["kind"] == "monster" and d["sid"] == 40011 and d["base"] == 21013 and d["shape"] is None
    assert d["name"] == {"SimpleCN": "试作兵", "English": "Proto"}


def test_extract_monster_shape_from_config(tmp_path):
    src = MON % (40011, 1)
    (d,) = read_declarations(w(tmp_path, src.replace("(38011,)", "(38011,)\n        m_Shape = 3083")))
    assert d["shape"] == 3083
    assert "m_Shape" in err(tmp_path, src.replace("(38011,)", "(38011,)\n        m_Shape = 'x'")).message


def test_extract_monster_errors(tmp_path):
    assert "缺少参数 base" in err(tmp_path, "from gfmod import monster\n@monster(sid=40011)\nclass A: pass\n").message
    assert "字面量" in err(tmp_path, "from gfmod import monster\nS=40011\n@monster(sid=S, base=21013)\nclass A: pass\n").message
    assert "没有参数" in err(tmp_path, "from gfmod import monster\n@monster(40011, 21013, model=1)\nclass A: pass\n").message


def test_build_monster_client_json(tmp_path):
    out, c = build_files(tmp_path, {"logic/m.py": MON % (40011, 1) + "\n" + MON.replace("from gfmod import monster\n", "") % (40021, 2)})
    assert c["monsters"] == [
        {"sid": 40011, "base": 21013, "name": {"SimpleCN": "试作兵", "English": "Proto"}, "shape": None},
        {"sid": 40021, "base": 21013, "name": {"SimpleCN": "试作兵", "English": "Proto"}, "shape": None}]
    assert list(c)[-1:] == ["monsters"]


@pytest.mark.parametrize("sid", [40009, 50000, 21014, 39992, 0, -1])
def test_monster_sid_range(tmp_path, sid):
    assert "超出怪物区间" in build_err(tmp_path, {"logic/m.py": MON % (sid, 1)})


def test_monster_sid_boundaries_ok(tmp_path):
    _, c = build_files(tmp_path, {"logic/m.py": MON % (40010, 1) + MON.replace("from gfmod import monster\n", "") % (49999, 2)})
    assert [m["sid"] for m in c["monsters"]] == [40010, 49999]


def test_monster_duplicates_and_shared_data_sid(tmp_path):
    body = MON.replace("from gfmod import monster\n", "")
    assert "重复" in build_err(tmp_path, {"logic/m.py": MON % (40011, 1) + body % (40011, 2)})
    assert "共用 DataSID 4001" in build_err(tmp_path / "x", {"logic/m.py": MON % (40011, 1) + body % (40012, 2)})
