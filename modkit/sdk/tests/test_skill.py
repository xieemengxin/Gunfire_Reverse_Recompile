import filecmp
import json
import os

import pytest

from gfmod_sdk import skillspec as S
from gfmod_sdk.build import BuildError, build
from gfmod_sdk.extract import DeclarationError, read_declarations
from helpers import HERO_ARGS, fake_compile, hero_model_files, make_mod

HERE = os.path.dirname(os.path.abspath(__file__))
MODKIT = os.path.dirname(os.path.dirname(HERE))

PUNCH = '''import cl_action
from gfmod import node, skill


@skill(sid=9081, key="Z", cooldown=6.0, hold=True, charge_time=0.8, name={"SimpleCN": "崩拳"}, desc="d")
class Punch:
    m_BaseAttrData = {"Att": 60000}
    show = {"start": [{"do": "weapon_down"}], "end": [{"do": "weapon_up", "time": 0.3}]}

    class Dash(node.WinkPos):
        radius = 1.4
        charge = {"distance": [4.0, 12.0], "speed": [22, 32]}
        show = {"hit": [{"do": "camera_shake", "amp": [0, 0, 2]}]}

        @classmethod
        def Hit(cls, skill):
            cl_action.PerformDamage(skill, {"Att": 1})

        def helper(self):
            return 1

    class Wait(node.Timer):
        time = 0.3
'''


def w(tmp_path, src, name="a.py"):
    p = tmp_path / name
    p.write_text(src, encoding="utf-8")
    return str(p)


def err(tmp_path, src):
    with pytest.raises(DeclarationError) as e:
        read_declarations(w(tmp_path, src))
    return e.value.message


def test_spec_files_identical():
    # 运行时与 SDK 各一份规格，内容必须逐字相同
    assert filecmp.cmp(os.path.join(MODKIT, "sdk", "gfmod_sdk", "skillspec.py"),
                       os.path.join(MODKIT, "runtime", "gfmod", "_skillspec.py"), shallow=False)


def test_extract_skill(tmp_path):
    r = read_declarations(w(tmp_path, PUNCH))
    assert len(r) == 1
    d = r[0]
    assert d["kind"] == "skill" and d["sid"] == 9081 and d["key"] == "Z" and d["hold"] is True and d["charge_time"] == 0.8
    assert d["cooldown"] == 6.0 and d["forbid_rule"] == S.DEFAULT_FORBID_RULE and d["desc"] == {"default": "d"}
    assert d["show"] == {"start": [{"do": "weapon_down", "time": 0.1, "delay": 0.0}], "end": [{"do": "weapon_up", "time": 0.3, "delay": 0.0}]}
    n0, n1 = d["nodes"]
    assert (n0["index"], n0["name"], n0["kind"], n1["index"], n1["kind"]) == (0, "Dash", "WinkPos", 1, "Timer")
    assert n0["charge"] == {"distance": [4.0, 12.0], "speed": [22.0, 32.0]}
    assert n0["params"] == {"radius": 1.4, "shape": "sphere", "target": "enemy", "damage": "skill", "stop_on_hit": False, "up_speed": 0.0,
                            "acceleration": 1.0, "decrease": 2.0, "when": "after", "pitch": False,
                            "air_speed_scale": 1.0, "air_distance_scale": 1.0, "carry_ground": 0.0, "carry_air": 0.0, "bounds_check": False}
    assert n0["callbacks"] == ["Hit"]
    assert n0["show"] == {"hit": [{"do": "camera_shake", "amp": [0.0, 0.0, 2.0], "speed": 9.0, "time": 0.2, "delay": 0.0}]}
    assert n1["params"] == {"time": 0.3, "times": 1, "when": "after", "hover": False, "mark": 0.0, "mark_range": 30.0, "confirm": "none",
                            "progress": False, "view": "normal", "view_height": 16.0, "view_key": "none", "bounds_check": False} and n1["charge"] == {}
    assert d["bounds_check"] is False


def test_cold_time_override_and_forbid(tmp_path):
    src = PUNCH.replace('m_BaseAttrData = {"Att": 60000}', 'm_BaseAttrData = {"Att": 60000, "ColdTime": 450}\n    m_ForbidRule = 0')
    d = read_declarations(w(tmp_path, src))[0]
    assert d["cooldown"] == 4.5 and d["forbid_rule"] == 0


def test_node_numbers_follow_declaration_order(tmp_path):
    src = '''from gfmod import node, skill
@skill(9100, "X", "n", 3)
class K:
    class B(node.Timer):
        time = 0.1
    class A(node.DirectPos):
        radius = 2
    class C(node.WinkPos):
        distance = 3
'''
    d = read_declarations(w(tmp_path, src))[0]
    assert [(n["index"], n["name"]) for n in d["nodes"]] == [(0, "B"), (1, "A"), (2, "C")]
    assert [S.node_id(n["index"]) for n in d["nodes"]] == [0, 256, 512]


@pytest.mark.parametrize("old,new,msg", [
    ('key="Z"', 'key="F"', "不可用"),
    ('key="Z"', 'key="Space"', "不可用"),
    ('cooldown=6.0', 'cooldown=0', "cooldown"),
    ('hold=True', 'hold=1', "hold"),
    ('charge_time=0.8', 'charge_time=20', "charge_time"),
    ('desc="d"', 'desc="d", icon="a.jpg"', "PNG"),
    ('desc="d"', 'desc="d", look=1', "没有参数 look"),
    ('class Dash(node.WinkPos)', 'class Dash(WinkPos)', "必须继承节点原语"),
    ('class Dash(node.WinkPos)', 'class Dash(node.PowerJump)', "预留"),
    ('class Dash(node.WinkPos)', 'class Dash(node.Laser)', "必须继承节点原语"),
    ('radius = 1.4', 'radius = 1.4\n        distanse = 3', "没有参数 'distanse'"),
    ('radius = 1.4', 'radius = 99', "超出范围"),
    ('radius = 1.4', 'radius = "big"', "必须是数字"),
    ('radius = 1.4', 'shape = "cube"', "之一"),
    ('radius = 1.4', 'distance = 5', "只能写一处"),
    ('"speed": [22, 32]', '"speed": [22]', "两个数"),
    ('"speed": [22, 32]', '"target": ["enemy", "all"]', "不能随蓄力变化"),
    ('{"do": "weapon_down"}', '{"do": "hand_anim"}', "必须写 state"),
    ('{"do": "weapon_down"}', '{"do": "hand_anim", "state": "a-b"}', "Animator 状态名"),
    ('"end": [{"do": "weapon_up", "time": 0.3}]', '"hold": [{"do": "weapon_up"}]', "show[hold] 只能用"),
    ('hold=True, ', '', "既没有 hold=True"),
    ('{"do": "weapon_down"}', '{"do": "effect", "path": "boom"}', "FX_ALIASES"),
    ('{"do": "weapon_down"}', '{"do": "explode"}', "未知的表现步骤"),
    ('{"do": "weapon_down"}', '{"do": "weapon_down", "speed": 3}', "没有参数"),
    ('"amp": [0, 0, 2]', '"amp": [0, 2]', "三个数"),
    ('"start":', '"hit":', "未知事件"),
    ('m_BaseAttrData = {"Att": 60000}', 'm_SID = 1', "不能设置 m_SID"),
    ('m_BaseAttrData = {"Att": 60000}', 'm_BaseAttrData = {"ColdTime": 1.5}', "ColdTime"),
    ('m_BaseAttrData = {"Att": 60000}', 'm_ForbidRule = -1', "m_ForbidRule"),
    ('class Wait(node.Timer):\n        time = 0.3', 'class Wait(node.Timer):\n        times = 2', "缺少参数 time"),
])
def test_bad_declarations(tmp_path, old, new, msg):
    assert old in PUNCH
    src = PUNCH.replace(old, new)
    if msg == "既没有 hold=True":
        src = src.replace('"end": [{"do": "weapon_up", "time": 0.3}]', '"hold": [{"do": "hand_anim", "state": "ChargeLoop"}]').replace(
            'charge = {"distance": [4.0, 12.0], "speed": [22, 32]}', 'distance = 4.0')
    assert msg in err(tmp_path, src)


def test_charge_needs_hold(tmp_path):
    assert "hold=True" in err(tmp_path, PUNCH.replace("hold=True, ", ""))


def test_needs_nodes(tmp_path):
    assert "至少要有一个节点" in err(tmp_path, 'from gfmod import skill\n@skill(9100, "X", "n", 3)\nclass K:\n    pass\n')


def build_mod(tmp_path, files, mod_id="example_brawler"):
    files = dict(hero_model_files(), **files)          # 声明英雄的源码要有模型目录（HERO_ARGS）
    src = make_mod(tmp_path / "src", mod_id, files=files)
    build(src, tmp_path / "out", fake_compile, hero_check=lambda *a: [])
    return json.loads((tmp_path / "out" / mod_id / "client.json").read_text(encoding="utf-8"))


HERO = '''from gfmod import hero
@hero(sid=540, name="拳师", ''' + HERO_ARGS + ''', extra_skills=%s)
class H:
    pass
'''


def test_build_client_json_and_hero_keys(tmp_path):
    c = build_mod(tmp_path, {"logic/s.py": PUNCH, "logic/h.py": HERO % '[9081, {"skill": 9999, "key": "X"}, {"skill": 9500}]'})
    s = c["skills"][0]
    assert s["sid"] == 9081 and s["key"] == "Z" and s["cooldown"] == 6.0 and s["icon"] is None and s["forbid_rule"] == 1044
    assert [n["kind"] for n in s["nodes"]] == ["WinkPos", "Timer"] and "callbacks" not in s["nodes"][0]
    # 本 mod 的 @skill 不写键就取它的 key；别的 mod 的技能没写键留空，由加载器按那个 @skill 补
    assert c["heroes"][0]["extra_skills"] == [{"key": "Z", "skill": 9081}, {"key": "X", "skill": 9999}, {"key": None, "skill": 9500}]


def test_bounds_check_is_logic_only(tmp_path):
    # bounds_check（受控位移期间是否照常受逻辑层场景边界检查）只在逻辑层用：SDK 校验，但不写进 client.json（加载器不读，产物不变）
    src = PUNCH.replace('desc="d")', 'desc="d", bounds_check=True)').replace("        radius = 1.4\n", "        radius = 1.4\n        bounds_check = True\n")
    d = read_declarations(w(tmp_path, src))[0]
    assert d["bounds_check"] is True and d["nodes"][0]["params"]["bounds_check"] is True and d["nodes"][1]["params"]["bounds_check"] is False
    c = build_mod(tmp_path, {"logic/s.py": src, "logic/h.py": HERO % "[9081]"})
    s = c["skills"][0]
    assert "bounds_check" not in s and all("bounds_check" not in n["params"] for n in s["nodes"])
    assert "bounds_check" in err(tmp_path, PUNCH.replace('desc="d")', 'desc="d", bounds_check=1)'))
    assert "bounds_check" in err(tmp_path, PUNCH.replace("        radius = 1.4\n", "        radius = 1.4\n        bounds_check = \"no\"\n"))


def test_build_without_skills_keeps_client_json(tmp_path):
    from helpers import GUN
    c = build_mod(tmp_path, {"logic/g.py": GUN % (1901, 1)}, mod_id="example_gun")
    assert "skills" not in c


def test_build_rejects_duplicate_resolved_keys(tmp_path):
    with pytest.raises(DeclarationError, match="重复"):
        build_mod(tmp_path, {"logic/s.py": PUNCH, "logic/h.py": HERO % '[9081, {"skill": 9082, "key": "Z"}]'})


def test_build_sid_range(tmp_path):
    with pytest.raises(DeclarationError, match="超出主动技能区间"):
        build_mod(tmp_path, {"logic/s.py": PUNCH.replace("sid=9081", "sid=9000")})


def test_build_icon_copied(tmp_path):
    src = PUNCH.replace('desc="d"', 'desc="d", icon="icons/punch.png"')
    root = make_mod(tmp_path / "src", "example_brawler", files={"logic/s.py": src})
    (root / "icons").mkdir()
    (root / "icons" / "punch.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    build(root, tmp_path / "out", fake_compile)
    c = json.loads((tmp_path / "out" / "example_brawler" / "client.json").read_text(encoding="utf-8"))
    assert c["skills"][0]["icon"] == "icons/punch.png"
    assert (tmp_path / "out" / "example_brawler" / "icons" / "punch.png").is_file()


def test_build_icon_missing(tmp_path):
    with pytest.raises(DeclarationError, match="技能图标不存在"):
        build_mod(tmp_path, {"logic/s.py": PUNCH.replace('desc="d"', 'desc="d", icon="icons/none.png"')})


def test_example_brawler_builds(tmp_path):
    build(os.path.join(MODKIT, "examples", "example_brawler"), tmp_path / "out", fake_compile)
    c = json.loads((tmp_path / "out" / "example_brawler" / "client.json").read_text(encoding="utf-8"))
    assert [s["sid"] for s in c["skills"]] == [9081, 9082, 9083, 9084, 9091] and c["resources"][0]["id"] == "rage"
    assert c["skills"][0]["hold"] and not c["skills"][1]["hold"]
    assert [n["kind"] for n in c["skills"][0]["nodes"]] == ["WinkPos", "DirectPos", "Timer"]
    assert c["skills"][2]["forbid_rule"] == 0
    h = c["heroes"][0]
    assert h["sid"] == 540 and "base" not in h and h["modes"] == ["fist"]        # 从零的英雄（不借外壳）
    assert (h["career"], h["shape"], h["slots"]) == (540, 10540, {"Career": 9081, "Throw": 9084, "": 1310})
    assert [b["file"] for b in h["model"]["bundles"]][:2] == ["assets/pugilist/pugilist_arms.bundle", "assets/pugilist/pugilist_body_basic.bundle"]
    assert "Punch" in h["model"]["hand"]["states"] and h["model"]["hand"]["default"] == "Hidden"
    assert c["skills"][0]["show"]["hold"][0] == {"do": "hand_anim", "state": "ChargeStart", "fade": 0.05, "delay": 0.0}
    assert all(s["icon"] == "assets/icons/skills/%d.png" % s["sid"] for s in c["skills"])
    # 常驻拳法形态：英雄的缺省形态，形态没有切换技能 / 退出键，也不需要形态外的按键覆盖
    assert h["default_mode"] == "fist" and "keys" not in h
    mode = c["modes"][0]
    assert mode["id"] == "fist" and "enter" not in mode and mode["exit_key"] is None
    assert [st["do"] for st in mode["show"]["enter"]] == ["weapon_down", "hand_anim"] and "exit" not in mode["show"]
    assert mode["keys"]["LeftShift"] == {"skill": 9083, "fallback": "vanilla"} and mode["keys"]["Mouse1"]["skill"] == 9081


def test_interpolation_formula():
    # 与加载器 SkillMath.Value 同一条公式（离线测试里用同样的数核对）
    vals = S.node_values({"radius": 1.4}, {"distance": [4.0, 12.0], "speed": [22.0, 32.0]}, 0.25)
    assert vals == {"radius": 1.4, "distance": 6.0, "speed": 24.5}
    assert S.node_values({}, {"distance": [4.0, 12.0]}, 2.0)["distance"] == 12.0
    assert S.node_values({}, {"distance": [4.0, 12.0]}, -1)["distance"] == 4.0
    assert S.charge_to_wire(0.4567) == 457 and S.charge_from_wire(457) == 0.457 and S.charge_from_wire(5000) == 1.0


def test_when_after_hit_and_constants(tmp_path):
    src = '''from gfmod import node, skill
T = {"cd": 5.0, "r": [1.0, 2.0], "t": 0.4}
@skill(9100, "X", "n", T["cd"], hold=True)
class K:
    class Dash(node.WinkPos):
        distance = 5
        stop_on_hit = True
    class Punch(node.DirectPos):
        when = "after_hit"
        charge = {"radius": T["r"]}
    class Wait(node.Timer):
        time = T["t"] + 0.1
'''
    d = read_declarations(w(tmp_path, src))[0]
    assert d["cooldown"] == 5.0
    assert d["nodes"][0]["params"]["stop_on_hit"] is True and d["nodes"][1]["params"]["when"] == "after_hit"
    assert d["nodes"][1]["charge"] == {"radius": [1.0, 2.0]} and abs(d["nodes"][2]["params"]["time"] - 0.5) < 1e-9
    assert "第一个节点" in err(tmp_path, src.replace("    class Dash(node.WinkPos):\n        distance = 5\n        stop_on_hit = True\n", ""))
    assert "之一" in err(tmp_path, src.replace('when = "after_hit"', 'when = "later"'))


MODE_SRC = '''from gfmod import hero, mode, node, skill

@skill(9090, "X", "变身", 0.5)
class Shift:
    class Wait(node.Timer):
        time = 0.2

@skill(9081, "Z", "崩拳", 6)
class Fist:
    class Dash(node.WinkPos):
        distance = 5

@mode(id="fist", enter=9090, exit_key="F", forbid=["fire", "aim"], keys={"Mouse1": 9081, "LeftShift": {"skill": 9081, "fallback": "vanilla"}},
      show={"enter": [{"do": "weapon_down"}]})
class FistMode:
    pass

@hero(sid=540, name="拳师", slots={"Career": 9998, "Throw": 9997}, model="assets/p", modes=["fist"], keys={"E": 9090, "Q": None})
class H:
    pass
'''


def test_mode_extracted_and_built(tmp_path):
    decls = read_declarations(w(tmp_path, MODE_SRC))
    m = [d for d in decls if d["kind"] == "mode"][0]
    assert m["sid"] == "fist" and m["enter"] == 9090 and m["exit_key"] == "F" and m["forbid"] == ["fire", "aim"]
    assert m["keys"] == {"LeftShift": {"skill": 9081, "fallback": "vanilla"}, "Mouse1": {"skill": 9081, "fallback": "swallow"}}
    assert m["show"] == {"enter": [{"do": "weapon_down", "time": 0.1, "delay": 0.0}]}
    c = build_mod(tmp_path / "b", {"logic/m.py": MODE_SRC})
    assert c["modes"] == [{"id": "fist", "enter": 9090, "exit_key": "F", "keys": m["keys"], "forbid": ["fire", "aim"], "show": m["show"]}]
    assert c["heroes"][0]["modes"] == ["fist"]
    assert c["heroes"][0]["keys"] == {"E": {"skill": 9090, "fallback": "swallow"}, "Q": {"skill": None, "fallback": "swallow"}}


@pytest.mark.parametrize("old,new,msg", [
    ('id="fist"', 'id="Fist"', "id 必须"),
    ('enter=9090,', 'enter="x",', "enter 必须"),
    ('exit_key="F"', 'exit_key="Space"', "exit_key"),
    ('"Mouse1": 9081', '"Space": 9081', "不可用"),
    ('"fallback": "vanilla"', '"fallback": "maybe"', "fallback"),
    ('forbid=["fire", "aim"]', 'forbid=["fire", "fly"]', "未知项"),
    ('"Mouse1": 9081', '"F": 9081', "同时绑在"),
    ('"Mouse1": 9081', '"Mouse1": 9090', "enter 技能"),
    ('keys={"E": 9090, "Q": None}', 'keys={"Space": 9090}', "不可用"),
])
def test_mode_bad(tmp_path, old, new, msg):
    assert old in MODE_SRC
    assert msg in err(tmp_path, MODE_SRC.replace(old, new))


def test_mode_build_checks(tmp_path):
    with pytest.raises(DeclarationError, match="没有在本 mod 里用 @mode 声明"):
        build_mod(tmp_path / "a", {"logic/m.py": MODE_SRC.replace('modes=["fist"]', 'modes=["palm"]')})
    with pytest.raises(DeclarationError, match="重复"):
        build_mod(tmp_path / "c", {"logic/m.py": MODE_SRC + MODE_SRC.split("@mode")[0].split("@skill")[0] + "@mode" + MODE_SRC.split("@mode")[1].split("@hero")[0]})


# 缺省形态（常驻形态）：没有 enter 的形态 + @hero(default_mode=)
DEFAULT_SRC = (MODE_SRC.replace('@mode(id="fist", enter=9090, exit_key="F", ', '@mode(id="fist", ')
               .replace('modes=["fist"], keys={"E": 9090, "Q": None}', 'modes=["fist"], default_mode="fist", keys={"Q": None}'))


def test_default_mode_extracted_and_built(tmp_path):
    assert 'enter=9090' not in DEFAULT_SRC and 'default_mode="fist"' in DEFAULT_SRC
    decls = read_declarations(w(tmp_path, DEFAULT_SRC))
    m = [d for d in decls if d["kind"] == "mode"][0]
    h = [d for d in decls if d["kind"] == "hero"][0]
    assert m["enter"] is None and m["exit_key"] is None and h["default_mode"] == "fist"
    out = tmp_path / "b"
    c = build_mod(out, {"logic/m.py": DEFAULT_SRC})
    # 没有 enter 的形态不写 enter 键（不塞假 SID）；英雄带 default_mode
    assert c["modes"] == [{"id": "fist", "exit_key": None, "keys": m["keys"], "forbid": ["fire", "aim"], "show": m["show"]}]
    assert c["heroes"][0]["default_mode"] == "fist" and c["heroes"][0]["modes"] == ["fist"]
    # 没写 default_mode 的英雄 client.json 保持不变；带切换技能的形态也可以作缺省形态
    c2 = build_mod(tmp_path / "c", {"logic/m.py": MODE_SRC})
    assert "default_mode" not in c2["heroes"][0]
    c3 = build_mod(tmp_path / "d", {"logic/m.py": MODE_SRC.replace('modes=["fist"],', 'modes=["fist"], default_mode="fist",')})
    assert c3["heroes"][0]["default_mode"] == "fist" and c3["modes"][0]["enter"] == 9090


def test_default_mode_needs_loader_0_6(tmp_path):
    from gfmod_sdk import features
    c = build_mod(tmp_path / "b", {"logic/m.py": DEFAULT_SRC})
    version, why, bad = features.required({}, c)
    assert version == "0.6.0" and not bad and any("default_mode" in text and since == "0.6.0" for text, since in why)


@pytest.mark.parametrize("old,new,msg", [
    ('default_mode="fist"', 'default_mode="palm"', "必须是它 modes 里的一个"),
    ('default_mode="fist"', 'default_mode=9090', "必须是它 modes 里的一个"),
    ('@mode(id="fist", ', '@mode(id="fist", exit_key="F", ', "不能写 exit_key"),
    (', default_mode="fist"', '', "必须是某个英雄的 default_mode"),
])
def test_default_mode_bad(tmp_path, old, new, msg):
    assert old in DEFAULT_SRC
    with pytest.raises(DeclarationError, match=msg):
        build_mod(tmp_path / "b", {"logic/m.py": DEFAULT_SRC.replace(old, new)})


def test_enterless_mode_must_be_default_of_every_hero_using_it(tmp_path):
    src = DEFAULT_SRC + '''
@hero(sid=541, name="拳师二", slots={"Career": 9998, "Throw": 9997}, model="assets/p", modes=["fist"])
class H2:
    pass
'''
    with pytest.raises(DeclarationError, match="hero 541 的形态 'fist' 没有 enter"):
        build_mod(tmp_path / "b", {"logic/m.py": src})


def test_batch2_raycast_sector_charges(tmp_path):
    src = '''from gfmod import node, skill
@skill(9091, name="手炮", cooldown=0.8, charges=4, interval=0.33)
class Cannon:
    class Shot(node.RayCast):
        distance = 60
    class Blast(node.DirectPos):
        center = "prev_end"
        shape = "sector"
        angle = 45
'''
    d = read_declarations(w(tmp_path, src))[0]
    assert d["key"] is None and d["charges"] == 4 and d["interval"] == 0.33
    assert d["nodes"][0]["kind"] == "RayCast" and d["nodes"][0]["params"]["distance"] == 60.0 and d["nodes"][0]["params"]["pierce"] == 1
    assert d["nodes"][1]["params"]["center"] == "prev_end" and d["nodes"][1]["params"]["shape"] == "sector" and d["nodes"][1]["params"]["height"] == 2.0
    c = build_mod(tmp_path / "b", {"logic/c.py": src})
    assert c["skills"][0]["charges"] == 4 and c["skills"][0]["interval"] == 0.33
    assert "charges" in err(tmp_path, src.replace("charges=4", "charges=0"))
    assert "interval" in err(tmp_path, src.replace("interval=0.33", "interval=-1"))
    assert "prev_end" in err(tmp_path, src.replace("    class Shot(node.RayCast):\n        distance = 60\n", ""))
    assert "没有按键" in str(pytest.raises(DeclarationError, build_mod, tmp_path / "c",
                                          {"logic/c.py": src + '\nfrom gfmod import hero\n@hero(sid=540, name="x", slots={"Career": 9998, "Throw": 9997}, model="assets/p", extra_skills=[9091])\nclass H:\n    pass\n'}).value)


RES_SRC = MODE_SRC.replace("from gfmod import hero, mode, node, skill", "from gfmod import hero, mode, node, resource, skill") + '''
@resource(id="rage", max=100, gain={"damage": 0.002, "kill": 3}, only_in_mode="fist", name="拳意")
class Rage:
    pass

@skill(9084, name="终结", cooldown=1, cost={"rage": "full"})
class Fin:
    class Rise(node.JumpAttack):
        toward = "up"
        stop_on_hit = False
    class Aim(node.Timer):
        time = 1.5
        hover = True
        mark = 6
        confirm = "Mouse0"
    class Dive(node.JumpAttack):
        toward = "mark"
'''


def test_resource_and_finisher(tmp_path):
    decls = read_declarations(w(tmp_path, RES_SRC))
    r = [d for d in decls if d["kind"] == "resource"][0]
    assert r["sid"] == "rage" and r["max"] == 100 and r["gain"] == {"damage": 0.002, "kill": 3.0} and r["name"] == {"SimpleCN": "拳意"}
    fin = [d for d in decls if d["kind"] == "skill" and d["sid"] == 9084][0]
    assert fin["cost"] == {"rage": "full"} and fin["nodes"][2]["params"]["toward"] == "mark" and fin["nodes"][1]["params"]["confirm"] == "Mouse0"
    c = build_mod(tmp_path / "b", {"logic/m.py": RES_SRC})
    assert c["resources"] == [{"id": "rage", "max": 100, "name": {"SimpleCN": "拳意"}, "only_in_mode": "fist"}]
    assert [s for s in c["skills"] if s["sid"] == 9084][0]["cost"] == {"rage": -1}


@pytest.mark.parametrize("old,new,msg", [
    ('max=100', 'max=0', "max"),
    ('gain={"damage": 0.002, "kill": 3}', 'gain={"heal": 1}', "gain"),
    ('cost={"rage": "full"}', 'cost={"rage": 0}', "cost"),
    ('        mark = 6\n', '', "落点圈"),
    ('confirm = "Mouse0"', 'confirm = "Space"', "之一"),
])
def test_resource_bad(tmp_path, old, new, msg):
    assert old in RES_SRC
    assert msg in err(tmp_path, RES_SRC.replace(old, new))


def test_resource_build_checks(tmp_path):
    with pytest.raises(DeclarationError, match="没有在本 mod 里用 @mode 声明"):
        build_mod(tmp_path / "a", {"logic/m.py": RES_SRC.replace('only_in_mode="fist"', 'only_in_mode="palm"')})
    with pytest.raises(DeclarationError, match="没有在本 mod 里用 @resource 声明"):
        build_mod(tmp_path / "b", {"logic/m.py": RES_SRC.replace('cost={"rage": "full"}', 'cost={"mana": 5}')})


def test_occupied_skill_sid_rejected(tmp_path):
    src = 'from gfmod import node, skill\n@skill(9093, name="x", cooldown=1)\nclass A:\n    class W(node.Timer):\n        time = 0.2\n'
    with pytest.raises(DeclarationError, match="已被游戏占用"):
        build_mod(tmp_path / "a", {"logic/a.py": src})


def test_game_ids_generator(tmp_path):
    from gfmod_sdk import game_ids
    src = tmp_path / "clientlogic"
    for rel, text in (("cl_perform/load.py", "g_PerformPath = { }\ng_PerformPath[6101] = 'x'\n"),
                      ("cl_platformdata/pc/__init__.py", "g_PerformPath[9002] = 'attack'\ng_PerformPath[9003] = 'attack'\n"),
                      ("cl_platformdata/mobile/__init__.py", ""), ("cl_platformdata/pc/attack/p9093.py", "")):
        (src / rel).parent.mkdir(parents=True, exist_ok=True)
        (src / rel).write_text(text, encoding="utf-8")
    ids = game_ids.generate(str(src))
    assert ids == {6101, 9002, 9003, 9093}
    out = tmp_path / "ids.json"
    game_ids.write(ids, str(out))
    import json
    assert json.loads(out.read_text(encoding="utf-8"))["skill_ranges"] == [[6101, 6101], [9002, 9003], [9093, 9093]]
    real = game_ids.skill_sids()
    assert 9093 in real and 9084 not in real and 9081 not in real      # 入库清单：9093 被游戏占用，示例用的号是空号


def test_skill_aim_extracted(tmp_path):
    src = '''from gfmod import node, skill
@skill(9082, name="砸地", cooldown=7, aim={"max_range": 15, "shape": "sector", "radius": 5, "angle": 140})
class Slam:
    class Hop(node.JumpAttack):
        toward = "mark"
        lift = 1.3
        stop_on_hit = False
    class Hit(node.DirectPos):
        shape = "sector"
        facing = "dash"
'''
    d = read_declarations(w(tmp_path, src))[0]
    assert d["aim"] == {"max_range": 15.0, "shape": "sector", "radius": 5.0, "angle": 140.0, "tap": 0.5, "tap_time": 0.2, "inner": 0.0, "near": 1.5, "move_scale": 1.0,
                        "line": True}
    assert d["nodes"][0]["params"]["lift"] == 1.3 and d["nodes"][1]["params"]["facing"] == "dash"
    c = build_mod(tmp_path / "b", {"logic/s.py": src})
    assert c["skills"][0]["aim"]["shape"] == "sector"
    assert "之一" in err(tmp_path, src.replace('"shape": "sector", "radius"', '"shape": "blob", "radius"'))
    assert "落点" in err(tmp_path, src.replace(', aim={"max_range": 15, "shape": "sector", "radius": 5, "angle": 140}', ''))


def test_aim_line_option(tmp_path):
    # 落点指示器的指向线：aim={"line": False} / Timer 的 mark_line = False 只画落点区域；缺省照旧画。mark_line 是可选参数，不写不进产物
    src = '''from gfmod import node, skill
@skill(9082, name="砸地", cooldown=7, aim={"max_range": 15, "shape": "cone", "line": False})
class Slam:
    class Dive(node.JumpAttack):
        toward = "mark"
@skill(9084, name="毁天灭地", cooldown=1)
class Ult:
    class Aim(node.Timer):
        time = 4.0
        mark = 7.0
        mark_line = False
    class Aim2(node.Timer):
        time = 1.0
        mark = 3.0
    class Dive(node.JumpAttack):
        toward = "mark"
'''
    c = build_mod(tmp_path / "b", {"logic/s.py": src})
    slam, ult = c["skills"]
    assert slam["aim"]["line"] is False
    assert ult["nodes"][0]["params"]["mark_line"] is False and "mark_line" not in ult["nodes"][1]["params"]
    assert "line" in err(tmp_path, src.replace('"line": False', '"line": 0'))
    assert "mark_line" in err(tmp_path, src.replace("mark_line = False", 'mark_line = "no"'))


def test_gauges_extracted_into_client_json(tmp_path):
    # 仪表量：两层同一条曲线（客户端准星显示、逻辑层结算）；没写的技能行保持不变
    src = '''from gfmod import node, skill
SLAM = {"full": 5.0, "max": 1.5}
@skill(9082, name="砸地", cooldown=7, gauges={"slam_mult": {"from": "height", "curve": [[0, 1], [SLAM["full"], SLAM["max"]]]}})
class Slam:
    class Hit(node.DirectPos):
        radius = 4
@skill(9083, name="别的", cooldown=7)
class Other:
    class Hit(node.DirectPos):
        radius = 4
'''
    d = read_declarations(w(tmp_path, src))[0]
    assert d["gauges"] == {"slam_mult": {"from": "height", "curve": [[0.0, 1.0], [5.0, 1.5]]}}
    c = build_mod(tmp_path / "b", {"logic/s.py": src})
    assert c["skills"][0]["gauges"] == d["gauges"] and "gauges" not in c["skills"][1]
    assert "from" in err(tmp_path, src.replace('"from": "height"', '"from": "speed"'))
    assert "严格递增" in err(tmp_path, src.replace('[0, 1], [SLAM', '[9, 1], [SLAM'))
    assert "名字" in err(tmp_path, src.replace('"slam_mult"', '"Slam"'))


def test_blocking_arc_and_steps_extracted(tmp_path):
    src = '''from gfmod import node, skill
@skill(9083, name="冲天拳", cooldown=8, blocking=0.22, cancel_by=[9081])
class Up:
    class Hit(node.DirectPos):
        shape = "arc"
        inner = 1.5
        radius = 6
        show = {"start": [{"do": "effect", "path": "explosion", "at": "end"}, {"do": "sound"}, {"do": "tracer"}]}
    class Float(node.Timer):
        time = 0.2
        hover = True
        progress = True
        view = "topdown"
'''
    d = read_declarations(w(tmp_path, src))[0]
    assert d["blocking"] == 0.22 and d["cancel_by"] == [9081]
    assert d["nodes"][0]["params"]["shape"] == "arc" and d["nodes"][0]["params"]["inner"] == 1.5
    steps = d["nodes"][0]["show"]["start"]
    assert steps[0] == {"do": "effect", "path": "explosion", "at": "end", "time": 2.0, "scale": 1.0, "delay": 0.0}
    assert steps[1]["path"] == "sound_explosion" and steps[2]["color"] == [1.0, 0.8, 0.35]
    c = build_mod(tmp_path / "b", {"logic/s.py": src})
    assert c["skills"][0]["blocking"] == 0.22 and c["skills"][0]["cancel_by"] == [9081]
    c2 = build_mod(tmp_path / "c", {"logic/s.py": src.replace("blocking=0.22, cancel_by=[9081]", "blocking=True")})
    assert c2["skills"][0]["blocking"] == -1.0
    assert "blocking" in err(tmp_path, src.replace("blocking=0.22", 'blocking="x"'))
    assert "FX_ALIASES" in err(tmp_path, src.replace('"path": "explosion"', '"path": "boom"'))


def test_hold_move_scale_extracted_and_validated(tmp_path):
    src = '''from gfmod import node, skill
@skill(9081, name="崩拳", cooldown=6, hold=True, hold_move_scale=0.45)
class Fist:
    class Dash(node.WinkPos):
        distance = 6
'''
    d = read_declarations(w(tmp_path, src))[0]
    assert d["hold_move_scale"] == 0.45
    c = build_mod(tmp_path / "b", {"logic/s.py": src})
    assert c["skills"][0]["hold_move_scale"] == 0.45
    c2 = build_mod(tmp_path / "c", {"logic/s.py": src.replace(", hold_move_scale=0.45", "")})
    assert c2["skills"][0]["hold_move_scale"] == 1.0
    assert "hold_move_scale" in err(tmp_path, src.replace("hold_move_scale=0.45", "hold_move_scale=0"))
    assert "move_scale" in err(tmp_path, src.replace("hold_move_scale=0.45", 'aim={"move_scale": 3}'))


# ---- 实机第一轮：技能归类 category 与节点 damage ----

CAT_SRC = '''
from gfmod import node, skill

@skill(sid=9081, name="a", cooldown=1.0, category=%s)
class A:
    class Shot(node.RayCast):
        damage = %s
'''


def test_category_and_damage_declared(tmp_path):
    d = [x for x in read_declarations(w(tmp_path, CAT_SRC % ('"career"', '"weapon"'))) if x["kind"] == "skill"][0]
    assert d["category"] == "career" and d["nodes"][0]["params"]["damage"] == "weapon"
    d = [x for x in read_declarations(w(tmp_path, CAT_SRC.replace(", category=%s", "") % ('"skill"',), "b.py")) if x["kind"] == "skill"][0]
    assert d["category"] == "skill" and d["nodes"][0]["params"]["damage"] == "skill"


@pytest.mark.parametrize("cat,dmg,msg", [('"throw"', '"skill"', "category"), ('"career"', '"gun"', "damage")])
def test_category_and_damage_rejected(tmp_path, cat, dmg, msg):
    with pytest.raises(DeclarationError, match=msg):
        read_declarations(w(tmp_path, CAT_SRC % (cat, dmg)))


# ---- 技能手的收尾归 mod：halt / cancel 时间线、可选的 hand_anim 状态 ----

def _skill_decl(tmp_path, src, name="a.py"):
    return [d for d in read_declarations(w(tmp_path, src, name)) if d["kind"] == "skill"][0]


def test_halt_cancel_phases_extracted(tmp_path):
    # halt：技能被打断 / 超时等非正常结束时执行；cancel：按住蓄力 / 瞄准时被取消时执行。写了（哪怕是空列表）就由 mod 负责，平台不再自动复位
    src = PUNCH.replace('"end": [{"do": "weapon_up", "time": 0.3}]',
                        '"end": [{"do": "weapon_up", "time": 0.3}], "halt": [], '
                        '"cancel": [{"do": "hand_anim", "state": "FormIdle", "fade": 0.2}, {"do": "fov", "delta": 2, "delay": 0.1}]')
    sk = _skill_decl(tmp_path, src)
    assert sk["show"]["halt"] == []
    assert sk["show"]["cancel"] == [{"do": "hand_anim", "state": "FormIdle", "fade": 0.2, "delay": 0.0},
                                    {"do": "fov", "delta": 2.0, "time": 0.1, "back": 0.0, "delay": 0.1}]
    assert "halt" not in _skill_decl(tmp_path, PUNCH, "b.py")["show"] and S.CLOSE_EVENTS == ("halt", "cancel")


@pytest.mark.parametrize("phases,msg", [
    ('"halt": [{"do": "weapon_up"}]', "show[halt] 只能用"),
    ('"halt": [{"do": "camera_shake"}]', "show[halt] 只能用"),
    ('"cancel": [{"do": "effect", "path": "explosion"}]', "show[cancel] 只能用"),
])
def test_halt_cancel_steps_limited(tmp_path, phases, msg):
    src = PUNCH.replace('"end": [{"do": "weapon_up", "time": 0.3}]', '"end": [{"do": "weapon_up", "time": 0.3}], ' + phases)
    assert msg in err(tmp_path, src)


def test_cancel_needs_hold_or_aim(tmp_path):
    src = PUNCH.replace("hold=True, ", "").replace('charge = {"distance": [4.0, 12.0], "speed": [22, 32]}', "distance = 4.0")
    assert "show 写了 cancel" in err(tmp_path, src.replace('"end": [{"do": "weapon_up", "time": 0.3}]', '"cancel": []'))
    ok = src.replace('"end": [{"do": "weapon_up", "time": 0.3}]', '"halt": [{"do": "hand_anim", "state": "FormIdle"}]')
    assert _skill_decl(tmp_path, ok, "b.py")["show"]["halt"][0]["state"] == "FormIdle"      # halt 不要求按住
    aimed = src.replace('desc="d")', 'desc="d", aim={"max_range": 10})').replace('"end": [{"do": "weapon_up", "time": 0.3}]', '"cancel": []')
    assert _skill_decl(tmp_path, aimed, "c.py")["show"]["cancel"] == []


def test_hand_anim_optional_flag(tmp_path):
    src = PUNCH.replace('{"do": "weapon_down"}', '{"do": "hand_anim", "state": "SlamDive", "fade": 0.05, "optional": True}')
    assert _skill_decl(tmp_path, src)["show"]["start"] == [{"do": "hand_anim", "state": "SlamDive", "fade": 0.05, "optional": True, "delay": 0.0}]
    plain = PUNCH.replace('{"do": "weapon_down"}', '{"do": "hand_anim", "state": "Punch"}')
    assert _skill_decl(tmp_path, plain, "b.py")["show"]["start"] == [{"do": "hand_anim", "state": "Punch", "fade": 0.08, "delay": 0.0}]   # 没写 optional 不进产物
    assert "True / False" in err(tmp_path, PUNCH.replace('{"do": "weapon_down"}', '{"do": "hand_anim", "state": "A", "optional": 1}'))
    assert "没有参数" in err(tmp_path, PUNCH.replace('{"do": "weapon_down"}', '{"do": "fov", "optional": True}'))
