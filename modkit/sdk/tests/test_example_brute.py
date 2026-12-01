"""示例 example_brute（全新种类的怪物）能构建，client.json 的怪物 / 技能 / 关卡行符合约定，入库的产物与源码一致。"""
import json
import os

from gfmod_sdk.build import build
from helpers import fake_compile

MODKIT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(MODKIT, "examples", "example_brute")


def test_example_brute_builds(tmp_path, capsys):
    build(SRC, tmp_path / "o", fake_compile)
    out = tmp_path / "o" / "example_brute"
    c = json.loads((out / "client.json").read_text(encoding="utf-8"))
    assert "monster_anim" not in capsys.readouterr().err               # 两个触发器都在荒漠泰坦的词表里，没有警告
    (m,) = c["monsters"]
    assert (m["sid"], m["base"], m["skeleton"], m["skills"], m["move_speed"], m["scale"]) == (40101, None, 21821, [46101, 46102, 46103], 80, 1.15)
    # 自己的种类号、普通档、声明的破绽（客户端只要斩杀线上限与免处决：普通档缺省 10000 / 否）
    assert (m["data_sid"], m["tier"], m["flaw"]) == (40101, "normal", {"max_kill_line": 10000, "execute_immune": False})
    by = {s["sid"]: s for s in c["skills"]}
    assert sorted(by) == [46101, 46102, 46103] and all(s["host"] == "monster" and s["key"] is None for s in by.values())
    slam, lob, ram = by[46101], by[46102], by[46103]
    assert [n["kind"] for n in slam["nodes"]] == ["Timer", "DirectPos"] and slam["interruptible"] is False and slam["range"] == [0, 7.0]
    assert slam["nodes"][0]["params"]["at"] == "front" and slam["nodes"][0]["params"]["offset"] == [0.0, 0.0, 2.0]
    assert [n["kind"] for n in lob["nodes"]] == ["Timer", "Projectile", "DirectPos"] and lob["repeat_from"] == "Aim"
    assert lob["nodes"][1]["params"]["lob"] is True and lob["nodes"][1]["params"]["casting"] is False
    assert [n["kind"] for n in ram["nodes"]] == ["Timer", "MonsterDash"] and ram["nodes"][1]["params"]["distance"] == 14.0
    shakes = [st for s in by.values() for n in s["nodes"] for v in n["show"].values() for st in v if st["do"] == "camera_shake"]
    assert shakes and all(st["for"] == "near" for st in shakes)
    assert c["levels"] == [{"id": 8100111, "like": 1101177, "layer": 1, "name": {"SimpleCN": "酸蚀重甲的伏击", "English": "Juggernaut Ambush"}}]
    assert sorted(os.listdir(out / "levels")) == ["11_0009001.json", "9_brute.json", "levelinfo.json"]
    # 入库的构建产物与源码一致（改了示例要重新 gfmod build examples/example_brute -o examples/build）。
    built = os.path.join(MODKIT, "examples", "build", "example_brute")
    assert json.loads(open(os.path.join(built, "client.json"), encoding="utf-8").read()) == c
    for name in os.listdir(out / "levels"):
        assert open(os.path.join(built, "levels", name), "rb").read() == (out / "levels" / name).read_bytes()
