# SDK：节点 damage 的声明式写法（按主武器输出：{"kind", "base", "scale", "fallback"} / W("DPS", scale=…)）的静态提取、校验与 client.json
import json

import pytest

from gfmod_sdk import skillspec as S
from gfmod_sdk.build import build
from gfmod_sdk.extract import DeclarationError, read_declarations
from helpers import fake_compile, make_mod

SRC = '''from gfmod import W, node, skill

CANNON = {"seconds": 1.4, "fallback": 6.0}


@skill(sid=9091, key="Z", cooldown=0.8, charges=4, interval=0.33, name="手炮")
class Cannon:
    m_BaseAttrData = {"Att": 40000}

    class Shot(node.RayCast):
        damage = {"kind": "weapon", "base": "dps", "scale": CANNON["seconds"], "fallback": CANNON["fallback"]}
        pellets = 12
        falloff = 0.3

        @classmethod
        def Hit(cls, skill):
            cls.deal(skill)

    class Blast(node.DirectPos):
        damage = W("ShotDamage", scale=0.5)


@skill(sid=9089, key="X", cooldown=1, name="x")
class Plain:
    class Shot(node.RayCast):
        damage = "weapon"
'''


def w(tmp_path, src, name="a.py"):
    p = tmp_path / name
    p.write_text(src, encoding="utf-8")
    return str(p)


def err(tmp_path, src):
    with pytest.raises(DeclarationError) as e:
        read_declarations(w(tmp_path, src))
    return e.value.message


def test_extract_damage_forms(tmp_path):
    ds = {d["sid"]: d for d in read_declarations(w(tmp_path, SRC)) if d["kind"] == "skill"}
    shot, blast = ds[9091]["nodes"]
    assert shot["params"]["damage"] == {"kind": "weapon", "base": "dps", "scale": 1.4, "fallback": 6.0}
    assert blast["params"]["damage"] == {"kind": "weapon", "base": "shot", "scale": 0.5, "fallback": 1.0}    # W 简写
    assert ds[9089]["nodes"][0]["params"]["damage"] == "weapon"                                              # 原有写法不变


def test_client_json_carries_damage_as_plain_object(tmp_path):
    src = make_mod(tmp_path / "src", "dmg", {"logic/a.py": SRC})
    build(src, tmp_path / "out", compile_file=fake_compile)
    c = json.loads((tmp_path / "out" / "dmg" / "client.json").read_text(encoding="utf-8"))
    row = {r["sid"]: r for r in c["skills"]}[9091]
    d = row["nodes"][0]["params"]["damage"]
    assert d["base"] == "dps" and "w" not in d          # 不是 W 绑定（加载器只把带 "w" 的对象当 W）：客户端不用它


@pytest.mark.parametrize("line,needle", [
    ('damage = {"base": "hp"}', "damage.base"),
    ('damage = {"base": "dps", "scale": 0}', "damage.scale"),
    ('damage = {"base": "dps", "mult": 2}', "mult"),
    ('damage = W("DPS", add=3)', "不能写 add"),
    ('damage = W("Pierce")', "伤害只能按"),
    ('distance = W("DPS")', "只能写在节点的 damage 里"),
    ('damage = "weapn"', "damage 必须是"),
])
def test_damage_errors(tmp_path, line, needle):
    src = 'from gfmod import W, node, skill\n\n@skill(sid=9091, key="Z", cooldown=1, name="x")\nclass A:\n    class R(node.RayCast):\n        %s\n' % line
    assert needle in err(tmp_path, src)


def test_spec_matches_vanilla_rate_formula():
    # 原版 1002 铁骑（Att 12800、AttSpeed 300、AttPerform (9002, 3, 200, 0)）：每秒 6.25 发
    assert S.weapon_output(12800, 100, 300, 3, 200)["DPS"] == pytest.approx(80000.0)
