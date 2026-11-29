"""@monster(skeleton=...) 的静态提取、构建期校验与 client.json 行。"""
import json

import pytest

from gfmod_sdk import build as B
from gfmod_sdk.build import build
from gfmod_sdk.extract import DeclarationError, read_declarations
from helpers import fake_compile, make_mod

SRC = '''from gfmod import monster, ai, passive

@passive(sid=18601, name="硬皮")
class Hide:
    pass

@monster(sid=40031, skeleton=21013, name={"SimpleCN": "酸蚀重甲"}, attrs={"HPMax": 380000, "MoveSpeed": 260}, elite=True, scale=1.2, exp=5,
         passives=[18601])
class AcidBrute:
    m_RunSpeedUpMul = 6000

    class AI(ai.Brain):
        sense = {"view": 30, "angle": 90}
        keep_distance = (0, 12)
        tree = "MonsterNear.SmallNearFsm"
        moves = [
            ai.use(21011, weight=10, dist=(0, 4)),
            ai.use(21012, weight=6, dist=(4, 20), repeat=(1, 3)),
            ai.use(21012, weight=2, dist=(0, 4), when=lambda m, t: m.hp_ratio < 0.5),
        ]
        phases = [ai.phase(hp_below=0.5, add=[ai.use(21021, weight=20, dist=(0, 6))], cooldown_scale=0.6, on_enter=lambda m: None),
                  ai.phase(0.2)]
'''


def w(tmp_path, src):
    p = tmp_path / "a.py"
    p.write_text(src, encoding="utf-8")
    return str(p)


def err(tmp_path, src):
    with pytest.raises(DeclarationError) as e:
        read_declarations(w(tmp_path, src))
    return e.value.message


def build_files(tmp_path, src):
    out = tmp_path / "o"
    s = make_mod(tmp_path / "s", files={"logic/m.py": src})
    build(str(s), str(out), fake_compile)
    return json.loads((out / "example_gun/client.json").read_text(encoding="utf-8"))


def build_err(tmp_path, src):
    with pytest.raises(DeclarationError) as e:
        build_files(tmp_path, src)
    return e.value.message


def test_extract_skeleton_monster(tmp_path):
    d = [x for x in read_declarations(w(tmp_path, SRC)) if x["kind"] == "monster"][0]
    assert d["skeleton"] == 21013 and d["base"] is None and d["elite"] is True and d["scale"] == 1.2 and d["exp"] == 5
    assert d["attrs"] == {"HPMax": 380000, "MoveSpeed": 260} and d["passives"] == [18601]
    assert d["skills"] == [21011, 21012, 21021]
    ai = d["ai"]
    assert ai["sense"] == {"view": 30, "angle": 90} and ai["keep_distance"] == (0, 12) and ai["tree"] == "MonsterNear.SmallNearFsm"
    assert [(m["sid"], m.get("weight"), m.get("dist"), m.get("repeat"), m.get("has_when", False)) for m in ai["moves"]] == [
        (21011, 10, (0, 4), None, False), (21012, 6, (4, 20), (1, 3), False), (21012, 2, (0, 4), None, True)]
    p1, p2 = ai["phases"]
    assert p1["hp_below"] == 0.5 and p1["cooldown_scale"] == 0.6 and p1["has_on_enter"] and p1["add"][0]["sid"] == 21021
    assert p2["hp_below"] == 0.2 and "add" not in p2


def test_build_skeleton_client_row(tmp_path):
    c = build_files(tmp_path, SRC)
    assert c["monsters"] == [{"sid": 40031, "base": None, "name": {"SimpleCN": "酸蚀重甲"}, "shape": None, "model": None,
                              "skeleton": 21013, "skills": [21011, 21012, 21021], "move_speed": 260, "elite": True, "scale": 1.2}]


def test_variant_row_has_empty_new_fields(tmp_path):
    c = build_files(tmp_path, 'from gfmod import monster\n@monster(sid=40011, base=21013, name="n")\nclass P: pass\n')
    assert c["monsters"][0] == {"sid": 40011, "base": 21013, "name": {"default": "n"}, "shape": None, "model": None,
                                "skeleton": None, "skills": [], "move_speed": None, "elite": None, "scale": None}


AI_MIN = "    class AI(ai.Brain):\n        moves = [ai.use(21011)]\n"


@pytest.mark.parametrize("src, msg", [
    ("@monster(sid=40031)\nclass A: pass\n", "缺少参数 base"),
    ("@monster(sid=40031, base=21013, skeleton=21013)\nclass A:\n" + AI_MIN, "只能写一个"),
    ("@monster(sid=40031, skeleton=21013)\nclass A: pass\n", "必须写嵌套类 AI"),
    ("@monster(sid=40031, skeleton=21013)\nclass A:\n    class AI(ai.Brain):\n        moves = []\n", "至少一个"),
    ("@monster(sid=40031, skeleton=21013)\nclass A:\n    class Config:\n        m_Shape = 1\n" + AI_MIN, "不能写 Config"),
    ("@monster(sid=40011, base=21013, scale=2.0)\nclass A: pass\n", "只用于 skeleton"),
    ("@monster(sid=40011, base=21013)\nclass A:\n" + AI_MIN, "只用于 skeleton"),
    ("@monster(sid=40031, skeleton=21013)\nclass A:\n    class AI(ai.Brain):\n        moves = [foo(1)]\n", "只能写 ai.use"),
    ("@monster(sid=40031, skeleton=21013)\nclass A:\n    class AI(ai.Brain):\n        moves = [ai.use(weight=3)]\n", "缺少技能号"),
    ("@monster(sid=40031, skeleton=21013)\nclass A:\n    class AI(ai.Brain):\n        moves = [ai.use(21011, speed=3)]\n", "没有参数 speed"),
    ("@monster(sid=40031, skeleton=21013)\nclass A:\n    class AI(ai.Brain):\n        moves = [ai.use(21011)]\n        phases = [ai.phase(add=[])]\n",
     "缺少参数 hp_below"),
])
def test_extract_errors(tmp_path, src, msg):
    assert msg in err(tmp_path, "from gfmod import monster, ai\n" + src)


def skel(ai_body, **kw):
    args = "".join(", %s=%s" % (k, v) for k, v in kw.items())
    return ("from gfmod import monster, ai, skill\n@monster(sid=40031, skeleton=21013%s)\nclass A:\n    class AI(ai.Brain):\n" % args
            + "".join("        %s\n" % line for line in ai_body))


@pytest.mark.parametrize("src, msg", [
    (skel(["moves = [ai.use(21011, weight=0)]"]), "weight 必须是正整数"),
    (skel(["moves = [ai.use(21011, dist=(5, 2))]"]), "dist 必须是"),
    (skel(["moves = [ai.use(21011, repeat=(0, 2))]"]), "repeat 必须是"),
    (skel(["moves = [ai.use(21011)]", "phases = [ai.phase(0.3), ai.phase(0.5)]"]), "严格递减"),
    (skel(["moves = [ai.use(21011)]", "phases = [ai.phase(1.5)]"]), "hp_below 必须是"),
    (skel(["moves = [ai.use(21011)]", "phases = [ai.phase(0.5, cooldown_scale=0)]"]), "cooldown_scale"),
    (skel(["moves = [ai.use(21011)]", "phases = [ai.phase(0.5, add=[ai.use(21011, weight=-1)])]"]), "weight 必须是正整数"),
    (skel(["moves = [ai.use(21011)]", "sense = {'hear': 3}"]), "没有键 'hear'"),
    (skel(["moves = [ai.use(21011)]", "keep_distance = (5, 1)"]), "keep_distance"),
    (skel(["moves = [ai.use(21011)]", "tree = 'farFuzzyFsm'"]), "原版行为树名"),
    (skel(["moves = [ai.use(46999)]"]), "也不是游戏里已有的技能号"),
    (skel(["moves = [ai.use(21011)]"], attrs="{'Luck': 1}"), "没有怪物属性 'Luck'"),
    (skel(["moves = [ai.use(21011)]"], attrs="{'HPMax': -1}"), "非负数"),
    (skel(["moves = [ai.use(21011)]"], elite=1), "elite 必须是"),
    (skel(["moves = [ai.use(21011)]"], scale=20), "scale 必须是"),
    (skel(["moves = [ai.use(21011)]"], exp=-2), "exp 必须是"),
    (skel(["moves = [ai.use(21011)]"], passives="[18999]"), "不是本 mod 的 @passive"),
    (skel(["moves = [ai.use(21011)]"]).replace("skeleton=21013", "skeleton=40011"), "骨架必须是原版怪物"),
])
def test_build_validation(tmp_path, src, msg):
    assert msg in build_err(tmp_path, src)


def test_hero_skill_rejected_as_move(tmp_path):
    src = skel(["moves = [ai.use(9081)]"]).replace("import monster, ai, skill", "import monster, ai, skill, node") + (
        '\n@skill(sid=9081, key="Z", name="x", cooldown=3)\nclass S:\n    class N(node.Timer):\n        time = 0.5\n')
    assert "英雄技能" in build_err(tmp_path, src)


def test_monster_skill_decl_and_attack_accepted():
    # @skill(host="monster") 由另一处实现（提取出 host 字段）；这里直接给出声明，核对引用规则
    decl = {"kind": "monster", "sid": 40031, "path": "a.py", "lineno": 3, "passives": None, "skeleton": 21013, "attrs": None, "elite": None,
            "scale": None, "exp": None, "ai": {"moves": [{"sid": 46001, "lineno": 4}, {"sid": 9301, "lineno": 5}], "phases": [], "sense": None,
                                              "keep_distance": None, "tree": None, "lineno": 3}}
    skill = {"kind": "skill", "sid": 46001, "host": "monster", "path": "a.py", "lineno": 1}
    attack = {"kind": "attack", "sid": 9301, "base": 21011, "path": "a.py", "lineno": 2}
    B._check_monsters([decl, skill, attack])
    skill["host"] = None
    with pytest.raises(DeclarationError, match="英雄技能"):
        B._check_monsters([decl, skill, attack])


def test_game_skill_outside_monster_range_warns(tmp_path, capsys):
    build_files(tmp_path, skel(["moves = [ai.use(4153)]"]))
    assert "4153 不在原版怪物技能号范围" in capsys.readouterr().err


def test_without_game_skill_list_range_check_with_warning(monkeypatch, capsys):
    monkeypatch.setattr(B.game_ids, "skill_sids", lambda: None)
    decl = {"kind": "monster", "sid": 40031, "path": "a.py", "lineno": 3, "passives": None, "skeleton": 21013, "attrs": None, "elite": None,
            "scale": None, "exp": None, "ai": {"moves": [{"sid": 21011, "lineno": 4}], "phases": [], "sense": None, "keep_distance": None,
                                              "tree": None, "lineno": 3}}
    B._check_monsters([decl])
    assert "当作原版怪物技能" in capsys.readouterr().err
    decl["ai"]["moves"][0]["sid"] = 46999
    with pytest.raises(DeclarationError, match="原版怪物技能号范围"):
        B._check_monsters([decl])


def test_variant_passives_checked(tmp_path):
    src = 'from gfmod import monster\n@monster(sid=40011, base=21013, passives=[18601])\nclass P: pass\n'
    assert "不是本 mod 的 @passive" in build_err(tmp_path, src)
