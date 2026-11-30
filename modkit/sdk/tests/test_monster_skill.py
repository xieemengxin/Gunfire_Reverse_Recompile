# @skill(host="monster")：怪物 AI 施放、服务器校验的技能（同一套节点声明）。SDK 静态提取、校验与 client.json 的字段
import json

import pytest

from gfmod_sdk import skillspec as S
from gfmod_sdk.build import build
from gfmod_sdk.extract import DeclarationError, read_declarations
from helpers import fake_compile, make_mod
from test_skill import PUNCH, err, w

SWEEP = '''from gfmod import fx, node, skill


@skill(sid=46001, name="横扫", host="monster", cooldown=3.0, range=(1, 4.5), interruptible=False, backswing=0.4, desc="d")
class Sweep:
    show = {"start": [{"do": "monster_anim", "trigger": "Attack"}], "end": [{"do": "sound", "path": "sound_slam"}]}

    class WindUp(node.Timer):
        time = 0.6
        at = "self"
        toward = "target"
        show = {"start": [{"do": "telegraph", "shape": "sector", "radius": 4.5, "angle": 150},
                          {"do": "monster_anim", "state": "Swing", "fade": 0.2}]}

    class Slash(node.DirectPos):
        shape = "sector"
        radius = 4.5
        angle = 150
        show = {"hit": [{"do": "camera_shake", "time": 0.2}, {"do": "effect", "path": "explosion_small"}]}

        @classmethod
        def Hit(cls, skill):
            fx.weapon_damage(skill, 100)
'''

GRENADE = '''from gfmod import fx, node, skill


@skill(46002, name="手雷", host="monster", cooldown=5.0, range=20, repeat_from="Toss")
class Grenade:
    class Aim(node.Timer):
        time = 0.5

    class Toss(node.Projectile):
        speed = 14.0
        gravity = 12.0
        bounces = 2
        lob = True
        toward = "target_ground"

    class Boom(node.DirectPos):
        at = "prev_end"
        radius = 3.0
        explosion = True

    class Charge(node.MonsterDash):
        speed = 20.0
        overshoot = 2.0
        stop_on_hit = False
        show = {"start": [{"do": "telegraph", "shape": "rect", "length": 12, "width": 2, "time": 0.8}]}
'''


def build_mod(tmp_path, files, mod_id="example_monsters"):
    src = make_mod(tmp_path / "src", mod_id, files=files)
    build(src, tmp_path / "out", fake_compile)
    return json.loads((tmp_path / "out" / mod_id / "client.json").read_text(encoding="utf-8"))


def test_extract_monster_skill(tmp_path):
    d = read_declarations(w(tmp_path, SWEEP))[0]
    assert (d["host"], d["range"], d["interruptible"], d["backswing"], d["repeat_from"]) == ("monster", [1, 4.5], False, 0.4, None)
    assert d["forbid_rule"] == 0 and d["key"] is None and d["cooldown"] == 3.0
    t, s = d["nodes"]
    assert t["params"] == {"time": 0.6, "times": 1, "when": "after", "at": "self", "toward": "target", "offset": [0.0, 0.0, 0.0], "casting": True,
                           "bounds_check": False}
    assert s["params"]["at"] == "self" and s["params"]["toward"] == "target" and s["params"]["casting"] is True
    assert "center" not in s["params"] and "facing" not in s["params"]          # 英雄本机的参数不进怪物节点
    assert d["show"]["start"] == [{"do": "monster_anim", "trigger": "Attack", "delay": 0.0, "for": "all"}]
    assert d["show"]["end"][0]["for"] == "all"
    assert t["show"]["start"] == [
        {"do": "telegraph", "shape": "sector", "radius": 4.5, "angle": 150.0, "length": 6.0, "width": 2.0, "at": "node", "time": None,
         "color": "#ff3b2f", "for": "all", "delay": 0.0},
        {"do": "monster_anim", "state": "Swing", "fade": 0.2, "delay": 0.0, "for": "all"}]
    shake, eff = s["show"]["hit"]
    assert shake["for"] == "near" and shake["range"] == 12.0 and eff["for"] == "all" and eff["at"] == "end"


def test_monster_damage_skill_base_allowed(tmp_path):
    src = GRENADE.replace("        explosion = True\n", '        explosion = True\n        damage = {"base": "skill", "scale": 1.5}\n')
    d = read_declarations(w(tmp_path, src))[0]
    assert d["nodes"][2]["params"]["damage"] == {"kind": "weapon", "base": "skill", "scale": 1.5, "fallback": 1.0}


def test_extract_projectile_dash_and_defaults(tmp_path):
    d = read_declarations(w(tmp_path, GRENADE))[0]
    aim, toss, boom, dash = d["nodes"]
    assert aim["params"]["at"] is None and aim["params"]["toward"] is None
    assert toss["params"]["at"] == "muzzle" and toss["params"]["offset"] == [0.0, 1.2, 0.8] and toss["params"]["toward"] == "target_ground"
    assert toss["params"]["lob"] is True and toss["params"]["casting"] is False and toss["params"]["bounces"] == 2
    assert boom["params"]["at"] == "prev_end" and boom["params"]["casting"] is True
    assert dash["kind"] == "MonsterDash" and dash["params"]["toward"] == "target" and dash["params"]["at"] == "self"
    assert dash["params"]["overshoot"] == 2.0 and dash["params"]["stop_on_hit"] is False and dash["params"]["casting"] is True
    assert d["repeat_from"] == "Toss" and d["range"] == [0, 20]


@pytest.mark.parametrize("old,new,msg", [
    ('host="monster", cooldown', 'host="monster", key="Z", cooldown', "不能写 key"),
    ('host="monster", cooldown', 'host="monster", hold=True, cooldown', "不能写 hold"),
    ('host="monster", cooldown', 'host="monster", aim={"max_range": 5}, cooldown', "不能写 aim"),
    ('host="monster", cooldown', 'host="monster", cost={"rage": 1}, cooldown', "不能写 cost"),
    ('host="monster", cooldown', 'host="monster", blocking=False, cooldown', "不能写 blocking"),
    ('host="monster", cooldown', 'host="monster", cancel_by=[9081], cooldown', "不能写 cancel_by"),
    ('host="monster", cooldown', 'host="monster", category="career", cooldown', "不能写 category"),
    ('host="monster", cooldown', 'host="monster", kind="shoot", cooldown', "不能写 kind"),
    ("range=(1, 4.5), ", "", "必须写 range"),
    ("range=(1, 4.5)", "range=(5, 4)", "range 必须满足"),
    ('host="monster"', 'host="boss"', "host 必须是"),
    ("backswing=0.4", "backswing=9", "backswing"),
    ("interruptible=False", "interruptible=0", "interruptible"),
    ("        at = \"self\"\n        toward = \"target\"\n", "        at = \"self\"\n        toward = \"target\"\n        hover = True\n", "不能写 hover"),
    ("        shape = \"sector\"\n", "        shape = \"sector\"\n        center = \"front\"\n", "不能写 center"),
    ("        shape = \"sector\"\n", "        shape = \"sector\"\n        toward = \"self\"\n", "不能是同一个位置"),
    ("        shape = \"sector\"\n", "        shape = \"sector\"\n        offset = (0, 1, 1)\n", "offset 只用于"),
    ("        shape = \"sector\"\n", "        shape = \"sector\"\n        at = \"elsewhere\"\n", "at 必须是"),
    ("class WindUp(node.Timer)", "class WindUp(node.JumpCrash)", "没有服务器分支"),
    ("class WindUp(node.Timer)", "class WindUp(node.WinkPos)", "node.MonsterDash"),
    ("class WindUp(node.Timer)", "class WindUp(node.JumpAttack)", "本轮不支持"),
    ("class Slash(node.DirectPos)", "class Slash(node.Beam)", "本轮不支持"),
    ('[{"do": "monster_anim", "trigger": "Attack"}]', '[{"do": "hand_anim", "state": "Punch"}]', "不能用表现步骤 hand_anim"),
    ('"end": [{"do": "sound", "path": "sound_slam"}]', '"halt": [{"do": "sound", "path": "sound_slam"}]', "没有 halt / cancel"),
    ('"end": [{"do": "sound", "path": "sound_slam"}]', '"halt": []', "没有 halt / cancel"),
    ('[{"do": "monster_anim", "trigger": "Attack"}]', '[{"do": "fov", "delta": 5}]', "不能用表现步骤 fov"),
    ('[{"do": "monster_anim", "trigger": "Attack"}]', '[{"do": "weapon_down"}]', "不能用表现步骤 weapon_down"),
    ('[{"do": "monster_anim", "trigger": "Attack"}]', '[{"do": "hitstop"}]', "不能用表现步骤 hitstop"),
    ('[{"do": "monster_anim", "trigger": "Attack"}]', '[{"do": "monster_anim"}]', "trigger"),
    ('[{"do": "monster_anim", "trigger": "Attack"}]', '[{"do": "monster_anim", "trigger": "A", "state": "B"}]', "只能写一个"),
    ('[{"do": "monster_anim", "trigger": "Attack"}]', '[{"do": "monster_anim", "trigger": "A", "fade": 0.1}]', "fade 只用于 state"),
    ('[{"do": "monster_anim", "trigger": "Attack"}]', '[{"do": "telegraph", "at": "self"}]', "要写 time"),
    ('[{"do": "monster_anim", "trigger": "Attack"}]', '[{"do": "telegraph", "time": 1}]', 'at="node" 只用于'),
    ('{"do": "camera_shake", "time": 0.2}', '{"do": "camera_shake", "for": "all"}', "for 必须是 near"),
    ('{"do": "effect", "path": "explosion_small"}', '{"do": "effect", "path": "explosion_small", "for": "self"}', "for 必须是 all"),
    ('{"do": "effect", "path": "explosion_small"}', '{"do": "effect", "path": "explosion_small", "at": "muzzle"}', "at 必须是 self / end"),
])
def test_monster_bad_declarations(tmp_path, old, new, msg):
    assert old in SWEEP
    assert msg in err(tmp_path, SWEEP.replace(old, new))


@pytest.mark.parametrize("old,new,msg", [
    ("        lob = True\n", "        lob = True\n        pellets = 3\n", "没有参数"),
    ("        at = \"prev_end\"\n", "        at = \"prev_end\"\n        charge = {\"radius\": [1, 2]}\n", "不能写 charge"),
    ("    class Aim(node.Timer):\n        time = 0.5\n", "    class Aim(node.Timer):\n        time = 0.5\n        at = \"prev_end\"\n", "第一个节点"),
    ('repeat_from="Toss"', 'repeat_from="Nope"', "repeat_from"),
    ("        explosion = True\n", '        explosion = True\n        damage = W("DPS", scale=1.0)\n', "不能按主武器的输出定量"),
    ("        explosion = True\n", '        explosion = True\n        damage = {"base": "att"}\n', "不能按主武器的输出定量"),
    ("        speed = 20.0\n", "        speed = 20.0\n        at = \"target\"\n", 'at 只能是 "self"'),
])
def test_monster_bad_nodes(tmp_path, old, new, msg):
    assert old in GRENADE
    assert msg in err(tmp_path, GRENADE.replace(old, new))


def test_prev_end_after_bare_timer_rejected(tmp_path):
    src = GRENADE.replace("    class Toss(node.Projectile):", "    class Wait(node.Timer):\n        time = 0.2\n\n    class Toss(node.Projectile):")
    src = src.replace("        toward = \"target_ground\"\n", "        toward = \"target_ground\"\n        at = \"prev_end\"\n")
    assert "没有 at / toward 的 Timer" in err(tmp_path, src)


@pytest.mark.parametrize("old,new,msg", [
    ("cooldown=6.0", "cooldown=6.0, range=5", "range 只用于"),
    ("cooldown=6.0", "cooldown=6.0, interruptible=False", "interruptible 只用于"),
    ("cooldown=6.0", "cooldown=6.0, backswing=0.5", "backswing 只用于"),
    ("    class Wait(node.Timer):", "    class Wait(node.MonsterDash):", "只用于 @skill(host=\"monster\")"),
    ('"end": [{"do": "weapon_up", "time": 0.3}]', '"end": [{"do": "telegraph", "time": 1, "at": "self"}]', "只用于 @skill(host=\"monster\")"),
    ("        time = 0.3\n", "        time = 0.3\n        at = \"self\"\n", "没有参数"),
])
def test_hero_skill_rejects_monster_only(tmp_path, old, new, msg):
    assert old in PUNCH
    assert msg in err(tmp_path, PUNCH.replace(old, new))


def test_client_json_monster_row(tmp_path):
    c = build_mod(tmp_path, {"logic/m.py": SWEEP, "logic/g.py": GRENADE})
    a, b = c["skills"]
    assert (a["sid"], a["host"], a["range"], a["interruptible"], a["backswing"], a["repeat_from"]) == (46001, "monster", [1, 4.5], False, 0.4, None)
    assert a["key"] is None and a["forbid_rule"] == 0 and a["cooldown"] == 3.0 and "kind" not in a
    n0, n1 = a["nodes"]
    assert n0["params"]["at"] == "self" and n0["params"]["toward"] == "target" and n0["params"]["offset"] == [0.0, 0.0, 0.0]
    assert n0["show"]["start"][0]["do"] == "telegraph" and n0["show"]["start"][0]["time"] is None
    assert b["repeat_from"] == "Toss" and b["nodes"][1]["params"]["offset"] == [0.0, 1.2, 0.8] and b["nodes"][3]["kind"] == "MonsterDash"


def test_hero_rows_unchanged(tmp_path):
    # 英雄技能的行没有新增字段（加载器按原样读）
    c = build_mod(tmp_path, {"logic/s.py": PUNCH})
    row = c["skills"][0]
    assert not set(row) & {"host", "range", "interruptible", "backswing", "repeat_from"}
    for n in row["nodes"]:
        assert not set(n["params"]) & {"at", "toward", "casting", "lob"}
    assert all("for" not in st for steps in row["show"].values() for st in steps)


def test_monster_sid_range(tmp_path):
    with pytest.raises(DeclarationError, match="超出怪物技能区间"):
        build_mod(tmp_path / "a", {"logic/m.py": SWEEP.replace("sid=46001", "sid=9101")})
    with pytest.raises(DeclarationError, match="超出主动技能区间"):
        build_mod(tmp_path / "b", {"logic/s.py": PUNCH.replace("sid=9081", "sid=46005")})


@pytest.mark.parametrize("ref", [
    '''from gfmod import hero\n@hero(sid=540, name="h", slots={"Career": 9998, "Throw": 9997}, model="assets/p", extra_skills=[{"skill": 46001, "key": "Z"}])\nclass H:\n    pass\n''',
    '''from gfmod import mode\n@mode(id="m", enter=46001)\nclass M:\n    pass\n''',
    '''from gfmod import weapon\n@weapon(sid=1901, template=1002, name="g", fire={0: {"skill": 46001, "trigger": "TRIGGER_AUTO"}}, stats={"Att": 1, "AttSpeed": 1})\nclass G:\n    pass\n''',
])
def test_monster_skill_not_referenced_by_heroes_or_weapons(tmp_path, ref):
    with pytest.raises(DeclarationError, match="引用了怪物技能 46001"):
        build_mod(tmp_path, {"logic/m.py": SWEEP, "logic/r.py": ref})


def test_spec_helpers():
    assert S.monster_offset((0.5, 1.2, 0.8)) == (-0.5, 1.2, -0.8)
    assert S.monster_accel(12.0) == (0.0, 6.0, 0.0) and S.monster_accel(0.0) == (0.0, 18.0, 0.0)
    assert S.node_casting("active", 0, "monster", False) == 0 and S.node_casting("active", 0, "monster", True) == 1
    assert S.node_casting("active", 3) == 1          # 英雄技能不变
