"""SDK：@passive / @state 的静态提取、构建期校验（号段、占用、重号、英雄引用）、client.json 的 states 与图标；常量与运行时同值。"""
import ast
import json
import os

import pytest

from gfmod_sdk import effects as E
from gfmod_sdk import game_ids
from gfmod_sdk.build import build
from gfmod_sdk.extract import DeclarationError, read_declarations
from helpers import fake_compile, hero_model_files, make_mod

MODKIT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RUNTIME = os.path.join(MODKIT, "runtime", "gfmod")
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 32

SRC = '''from gfmod import A, every, hero, on, passive, state

BURN = 51001

@state(sid=BURN, name={"SimpleCN": "灼烧", "English": "Burn"}, desc={"SimpleCN": "每秒受到火焰伤害"}, icon="icons/burn.png",
       kind="debuff", duration=4.0, max_stacks=5, tags=["fire", "dot"])
class Burn:
    attrs = [A.pct("MoveSpeed", -5)]
    @every(1.0)
    def tick(cls, ctx):
        ctx.damage(ctx.owner, 20 * ctx.stacks, element="fire")

@state(sid=51002, name="怒意", stack="independent", max_stacks=3, duration=3.0, effect="Res/Effects/Prefabs/common/x")
class Rage:
    attrs = [A.dealt(10)]

@passive(sid=18601, name={"SimpleCN": "嗜血"}, max_level=2)
class Bloodlust:
    attrs = [A.add("HPMax", [800, 1600]), {"attr": "MoveSpeed", "pct": 5}, A.mul("RShield", 1.5)]
    @on("kill", when=lambda ctx: ctx.victim.is_elite, cooldown=0.5)
    def heal(cls, ctx):
        ctx.owner.heal(ratio=0.05)
    @on(msg="MSG_WAR_PICK")
    def pick(cls, ctx):
        pass
    @classmethod
    def on_gain(cls, hero, level):
        pass

@hero(sid=540, name="x", slots={"Career": 9998, "Throw": 9997}, model="assets/p", passives=[18601])
class H:
    pass
'''


def _build(tmp_path, src=SRC, icons=("icons/burn.png",)):
    files = dict(hero_model_files(), **{"logic/fx.py": src})
    root = make_mod(tmp_path / "m", files=files)
    for rel in icons:
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(PNG)
    out = tmp_path / "out"
    build(str(root), str(out), compile_file=fake_compile, hero_check=None)
    return json.loads((out / "example_gun" / "client.json").read_text(encoding="utf-8")), out / "example_gun"


def test_extract(tmp_path):
    p = tmp_path / "a.py"
    p.write_text(SRC, encoding="utf-8")
    ds = {d["kind"] + str(d["sid"]): d for d in read_declarations(str(p))}
    st = ds["state51001"]
    assert st["name"] == {"SimpleCN": "灼烧", "English": "Burn"} and st["state_kind"] == "debuff" and st["duration"] == 4.0 and st["max_stacks"] == 5
    assert st["attrs"] == [{"attr": "MoveSpeed", "add": [0.0], "pct": [-5.0]}] and st["timers"] == [1.0] and st["tags"] == ["fire", "dot"]
    pa = ds["passive18601"]
    assert pa["max_level"] == 2 and pa["events"] == ["kill", "MSG_WAR_PICK"]
    assert pa["attrs"] == [{"attr": "HPMax", "add": [800.0, 1600.0], "pct": [0.0, 0.0]}, {"attr": "MoveSpeed", "add": [0.0, 0.0], "pct": [5.0, 5.0]},
                           {"attr": "RShield", "add": [0.0, 0.0], "pct": [50.0, 50.0]}]
    assert ds["hero540"]["passives"] == [18601] and ds["state51002"]["attrs"][0]["attr"] == "damage_dealt"


def test_build_client_states_and_icon(tmp_path):
    client, prod = _build(tmp_path)
    assert client["states"] == [
        {"sid": 51001, "name": {"SimpleCN": "灼烧", "English": "Burn"}, "desc": {"SimpleCN": "每秒受到火焰伤害"}, "icon": "icons/burn.png", "kind": "debuff",
         "show": True, "max_stacks": 5, "effect": None, "weight": 0},
        {"sid": 51002, "name": {"default": "怒意"}, "desc": {}, "icon": None, "kind": "buff", "show": True, "max_stacks": 3,
         "effect": "Res/Effects/Prefabs/common/x", "weight": 0}]
    assert (prod / "icons" / "burn.png").read_bytes() == PNG
    assert "passives" not in client                      # 被动不进客户端


def test_no_states_keeps_client_json(tmp_path):
    client, _ = _build(tmp_path, src='from gfmod import passive\n@passive(sid=18601)\nclass P:\n    pass\n', icons=())
    assert "states" not in client


BAD = [
    ('@passive(sid=9050)\nclass P:\n    pass\n', "超出区间"),
    ('@passive(sid=18601, max_level=7)\nclass P:\n    pass\n', "max_level"),
    ('@passive(sid=18601)\nclass P:\n    @on("explode")\n    def f(cls, ctx):\n        pass\n', "不认识"),
    ('@passive(sid=18601)\nclass P:\n    @on()\n    def f(cls, ctx):\n        pass\n', "msg="),
    ('@passive(sid=18601)\nclass P:\n    @on("kill", chance=2)\n    def f(cls, ctx):\n        pass\n', "chance"),
    ('@passive(sid=18601)\nclass P:\n    @every(0)\n    def f(cls, ctx):\n        pass\n', "秒数"),
    ('@passive(sid=18601)\nclass P:\n    attrs = [A.add("Hp", 5)]\n', "不认识"),
    ('@passive(sid=18601)\nclass P:\n    attrs = [A.dealt(-100)]\n', "大于 -100"),
    ('@passive(sid=18601, max_level=2)\nclass P:\n    attrs = [A.add("HPMax", [1, 2, 3])]\n', "每级一个"),
    ('@passive(sid=18601)\nclass P:\n    m_Name = "x"\n', "不能在类体里设置"),
    ('@passive(sid=18601)\nclass P:\n    def on_gain(cls, hero, level):\n        pass\n', "classmethod"),
    ('@state(sid=45000, name="x")\nclass S:\n    pass\n', "超出区间"),
    ('@state(sid=51001, name="x", kind="curse")\nclass S:\n    pass\n', "kind"),
    ('@state(sid=51001, name="x", stack="sideways")\nclass S:\n    pass\n', "stack"),
    ('@state(sid=51001, name="x", save=True, duration=3)\nclass S:\n    pass\n', "永久"),
    ('@state(sid=51001, name="x", effect="fx/burn")\nclass S:\n    pass\n', "Res/"),
    ('@state(sid=51001, name="x", icon="burn.jpg")\nclass S:\n    pass\n', "PNG"),
    ('@state(sid=51001, name="x")\nclass S:\n    pass\n@state(sid=51001, name="y")\nclass T:\n    pass\n', "重复"),
    ('@hero(sid=540, name="x", slots={"Career": 9998, "Throw": 9997}, model="assets/p", passives=[18609])\nclass H:\n    pass\n', "不是本 mod 的 @passive"),
    ('@skill(9081, "Z", "x", 6.0)\nclass K:\n    class W(node.Timer):\n        time = 0.2\n@passive(sid=18601)\nclass P:\n    pass\n', None),
]


@pytest.mark.parametrize("src,msg", BAD)
def test_invalid(tmp_path, src, msg):
    head = "from gfmod import A, every, hero, node, on, passive, skill, state\n"
    if msg is None:
        _build(tmp_path, src=head + src, icons=())            # @skill 与 @passive 不同号：正常
        return
    with pytest.raises(DeclarationError, match=msg):
        _build(tmp_path, src=head + src, icons=())


def test_passive_and_awaken_share_namespace():
    # 被动与 @skill / @attack / @awaken / @grade 共用 perform 号命名空间（build._validate 的 seen["attack"]）
    d = {"kind": "passive", "sid": 18601, "path": "x.py", "lineno": 3}
    with pytest.raises(DeclarationError, match="重号"):
        E.validate([d], {18601: "y.py:9"})
    seen = {}
    E.validate([d], seen)
    assert seen == {18601: "x.py:3"}


def test_occupied_state_sid(tmp_path, monkeypatch):
    monkeypatch.setattr(game_ids, "state_sids", lambda: frozenset([51001]))
    with pytest.raises(DeclarationError, match="已被游戏占用"):
        _build(tmp_path, src='from gfmod import state\n@state(sid=51001, name="x")\nclass S:\n    pass\n', icons=())


def test_state_census():
    real = game_ids.state_sids()
    assert real is not None and 1003 in real and 20026 in real and 45222 in real
    assert not [s for s in real if 50000 <= s <= 65535]            # mod 状态号段全空


def test_state_census_generator(tmp_path):
    src = tmp_path / "clientlogic"
    for rel, text in (("cl_platformdata/pc/__init__.py", "g_State = (1002,\n 1003, 20026)\n"), ("cl_platformdata/mobile/__init__.py", "g_State = (1002,)\n"),
                      ("cl_platformdata/pc/state/st33975.py", "")):
        (src / rel).parent.mkdir(parents=True, exist_ok=True)
        (src / rel).write_text(text, encoding="utf-8")
    assert game_ids.generate_states(str(src)) == {1002, 1003, 20026, 33975}


# ---- 与运行时同值 ----
def _assigns(path):
    tree = ast.parse(open(path, encoding="utf-8").read())
    out = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name):
                    out[t.id] = node.value
                elif isinstance(t, ast.Tuple):
                    for i, e in enumerate(t.elts):
                        out[e.id] = node.value.elts[i]
    return out


def test_constants_match_runtime():
    ev = _assigns(os.path.join(RUNTIME, "_events.py"))["EVENTS"]
    assert tuple(sorted(ast.literal_eval(k) for k in ev.keys)) == E.EVENT_NAMES
    eff = _assigns(os.path.join(RUNTIME, "_effect.py"))
    assert ast.literal_eval(eff["HERO_ATTRS"]) == E.HERO_ATTRS and ast.literal_eval(eff["MONSTER_ATTRS"]) == E.MONSTER_ATTRS
    assert ast.literal_eval(eff["DAMAGE_ATTRS"]) == E.DAMAGE_ATTRS
    pa = _assigns(os.path.join(RUNTIME, "_passive.py"))
    st = _assigns(os.path.join(RUNTIME, "_state.py"))
    assert (ast.literal_eval(pa["SID_MIN"]), ast.literal_eval(pa["SID_MAX"])) == E.PASSIVE_SID_RANGE
    assert (ast.literal_eval(st["SID_MIN"]), ast.literal_eval(st["SID_MAX"])) == E.STATE_SID_RANGE
    assert tuple(sorted(ast.literal_eval(k) for k in st["KINDS"].keys)) == E.KINDS and set(ast.literal_eval(k) for k in st["STACKS"].keys) == set(E.STACKS)
    init = ast.parse(open(os.path.join(RUNTIME, "__init__.py"), encoding="utf-8").read())
    fns = {n.name: n for n in init.body if isinstance(n, ast.FunctionDef)}
    assert tuple(a.arg for a in fns["passive"].args.args) == E.PASSIVE_PARAMS
    assert tuple(a.arg for a in fns["state"].args.args) == E.STATE_PARAMS
    assert "passives" in [a.arg for a in fns["hero"].args.args]


def test_example_ember_builds(tmp_path):
    src = os.path.join(MODKIT, "examples", "example_ember")
    build(src, tmp_path / "o", fake_compile)
    c = json.loads((tmp_path / "o" / "example_ember" / "client.json").read_text(encoding="utf-8"))
    assert "heroes" not in c                       # 被动用代码授予所有英雄（gfmod.grant），示例不声明英雄
    assert [(s["sid"], s["kind"], s["max_stacks"], s["icon"]) for s in c["states"]] == [
        (51001, "debuff", 5, "assets/icons/burn.png"), (51002, "buff", 1, "assets/icons/ember_guard.png")]
    assert (tmp_path / "o" / "example_ember" / "assets" / "icons" / "burn.png").exists()
    # 入库的构建产物与源码一致（改了示例要重新 gfmod build examples/example_ember -o examples/build）
    built = json.loads(open(os.path.join(MODKIT, "examples", "build", "example_ember", "client.json"), encoding="utf-8").read())
    assert built == c
