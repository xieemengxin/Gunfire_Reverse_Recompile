"""SDK：@awaken 的提取、校验（对照 @skill / @resource 规范化修正表）、client.json；修正公式与加载器 AwakenMath 用同样的数核对。"""
import json

import pytest

from gfmod_sdk import skillspec as S
from gfmod_sdk.build import build
from gfmod_sdk.extract import DeclarationError, read_declarations
from helpers import fake_compile, make_mod
from test_hero_scratch import model_files

SRC = '''from gfmod import awaken, grade, hero, node, resource, skill, mode

@skill(9081, "Z", "崩拳", 6.0, hold=True)
class Fist:
    class Dash(node.WinkPos):
        distance = 12.0

@skill(9091, "X", "手炮", 0.8, charges=4)
class Cannon:
    class Shot(node.RayCast):
        pellets = 12

@resource(id="rage", max=100, gain={"damage": 0.002})
class Rage:
    pass

@hero(sid=540, name={"SimpleCN": "拳师"}, slots={"Career": 9081, "Throw": 9091}, model="assets/p",
      trees=[{"name": {"SimpleCN": "拳劲"}, "desc": "近身"}, {"name": "炮火"}, {"name": "怒意"}])
class H:
    pass

@awaken(sid=18501, hero=540, name={"SimpleCN": "远拳"}, desc={"SimpleCN": ["一级", "二级", "三级"]}, max_level=3, weight=12, tree=1)
class LongReach:
    mods = [{"skill": 9081, "param": "Dash.distance", "mul": [1.15, 1.3, 1.5]},
            {"skill": 9081, "param": "cooldown", "add": -0.5},
            {"skill": 9091, "param": "charges", "add": [1, 2, 3]},
            {"resource": "rage", "param": "gain", "mul": 1.5}]

    @classmethod
    def on_gain(cls, hero, level):
        pass

@awaken(sid=18502, hero=540, name="b", desc="冲刺 {mul0}%、冷却 {add1} 秒、生命 {attr_add0}（{level} 级）", max_level=3, tree=2)
class B:
    mods = [{"skill": 9081, "param": "Dash.distance", "mul": [1.1, 1.25, 1.4]}, {"skill": 9081, "param": "cooldown", "add": [-0.5, -1, -1.5]}]
    attrs = [{"attr": "HPMax", "add": [500, 1000, 1500]}]         # 内部单位：面板 +5 / +10 / +15

@awaken(sid=18503, hero=540, name="c", tree=3)
class C:
    pass

@grade(sid=18521, hero=540, level=1, name="体魄", desc="生命 {attr_add0}（{attr_raw0}）")
class G1:
    attrs = [{"attr": "HPMax", "add": 800}]

@grade(sid=18522, hero=540, level=3, name="炮膛", desc="手炮冷却 {mul0}%")
class G3:
    mods = [{"skill": 9091, "param": "cooldown", "mul": 0.9}]
'''


def build_src(tmp_path, src=SRC):
    files = {"logic/h.py": src}
    files.update(model_files())
    out = make_mod(tmp_path / "src", "m", files=files)
    build(out, tmp_path / "out", fake_compile, hero_check=lambda *a: [])
    return json.loads((tmp_path / "out" / "m" / "client.json").read_text(encoding="utf-8"))


def test_client_entry(tmp_path):
    c = build_src(tmp_path)
    a = c["awakens"][0]
    assert (a["sid"], a["hero"], a["max_level"], a["weight"], a["tree"]) == (18501, 540, 3, 12, 1)
    assert c["awakens"][1]["desc"] == {"default": ["冲刺 +10%、冷却 -0.5 秒、生命 +5（1 级）", "冲刺 +25%、冷却 -1 秒、生命 +10（2 级）",
                                                   "冲刺 +40%、冷却 -1.5 秒、生命 +15（3 级）"]}
    assert a["desc"] == {"SimpleCN": ["一级", "二级", "三级"]} and a["icon"] is None
    m0, m1, m2, m3 = a["mods"]
    assert m0 == {"target": "skill", "id": 9081, "param": "Dash.distance", "add": [0.0, 0.0, 0.0], "mul": [1.15, 1.3, 1.5],
                  "type": "float", "min": 0.5, "max": 30.0}
    assert m1["add"] == [-0.5] * 3 and m1["mul"] == [1.0] * 3 and (m1["min"], m1["max"]) == (0.1, 600.0)
    assert m2["type"] == "int" and (m2["min"], m2["max"]) == (1.0, 20.0)
    assert m3["target"] == "resource" and m3["id"] == "rage"
    h = c["heroes"][0]
    assert h["trees"] == [{"name": {"SimpleCN": "拳劲"}, "desc": {"default": "近身"}}, {"name": {"default": "炮火"}, "desc": {}},
                          {"name": {"default": "怒意"}, "desc": {}}]
    assert h["grades"] == [
        {"sid": 18521, "level": 1, "name": {"default": "体魄"}, "desc": {"default": ["生命 +8（+800）"]}, "mods": []},
        {"sid": 18522, "level": 3, "name": {"default": "炮膛"}, "desc": {"default": ["手炮冷却 -10%"]},
         "mods": [{"target": "skill", "id": 9091, "param": "cooldown", "add": [0.0], "mul": [0.9], "type": "float", "min": 0.1, "max": 600.0}]}]


@pytest.mark.parametrize("old,new,msg", [
    ('sid=18501', 'sid=18503', "重复"),
    ('sid=18501', 'sid=9111', "超出觉醒区间"),
    ('"add": [500, 1000, 1500]}]  ', '"add": [5, 10, 15]}]  ', "不到面板 1 点"),
    ('sid=18522, hero=540, level=3', 'sid=18522, hero=540, level=1', "已经有等级被动"),
    ('desc="冲刺 {mul0}%', 'desc="冲刺 {mul7}%', "占位符"),
    ('attrs = [{"attr": "HPMax", "add": [500, 1000, 1500]}]', 'attrs = [{"attr": "Hp", "add": [500, 1000, 1500]}]', "attrs"),
    ('@awaken(sid=18503, hero=540, name="c", tree=3)\nclass C:\n    pass\n', '', "至少要 3 个"),
    ('sid=18501, hero=540', 'sid=18501, hero=541', "必须是本 mod 的 @hero"),
    ('max_level=3, weight=12', 'max_level=2, weight=12', "只能是 1 或 3"),
    ('weight=12', 'weight=0', "weight"),
    ('tree=1', 'tree=4', "tree"),
    ('["一级", "二级", "三级"]', '["一级"]', "desc"),
    ('"param": "Dash.distance"', '"param": "Dash.speedy"', "没有可修正的数值参数"),
    ('"param": "Dash.distance"', '"param": "Dash.target"', "没有可修正的数值参数"),
    ('{"skill": 9081, "param": "cooldown", "add": -0.5}', '{"skill": 9999, "param": "cooldown", "add": -0.5}', "不是 @skill"),
    ('"mul": [1.15, 1.3, 1.5]}', '"mul": [1.15, 1.3]}', "3 个数"),
    ('{"resource": "rage", "param": "gain", "mul": 1.5}', '{"resource": "fury", "param": "gain", "mul": 1.5}', "没有声明"),
    ('{"resource": "rage", "param": "gain", "mul": 1.5}', '{"resource": "rage", "param": "max", "mul": 1.5}', "资源只能修正"),
    ('{"skill": 9081, "param": "cooldown", "add": -0.5}', '{"skill": 9081, "param": "cooldown"}', "至少要写"),
])
def test_bad_awakens(tmp_path, old, new, msg):
    assert old in SRC, old
    with pytest.raises(DeclarationError, match=msg):
        build_src(tmp_path, SRC.replace(old, new))


def test_class_body_and_extract(tmp_path):
    p = tmp_path / "a.py"
    p.write_text(SRC.replace("    mods = [", "    m_MaxLevel = 3\n    mods = ["), encoding="utf-8")
    with pytest.raises(DeclarationError, match="m_MaxLevel"):
        read_declarations(str(p))
    p.write_text(SRC.replace('trees=[{"name": {"SimpleCN": "拳劲"}, "desc": "近身"}, {"name": "炮火"}, {"name": "怒意"}]', 'trees=[{}]'), encoding="utf-8")
    with pytest.raises(DeclarationError, match="trees"):
        read_declarations(str(p))


def test_formula_same_numbers_as_loader():
    # 与 loader.tests 的"觉醒修正"同一组数（AwakenMath.Totals / Value）
    kinds = lambda sid: {"Dash": "WinkPos", "Shot": "RayCast"}
    a = S.check_mods("a", [{"skill": 9081, "param": "Dash.distance", "mul": [1.15, 1.3, 1.5]}], 3, kinds)
    b = S.check_mods("b", [{"skill": 9081, "param": "Dash.distance", "add": [1, 2, 3]},
                           {"skill": 9081, "param": "Shot.pellets", "add": [2, 4, 6]}], 3, kinds)
    t = S.mod_totals([(m, 2) for m in a] + [(m, 1) for m in b])
    assert abs(S.mod_value(12, t[("skill", 9081, "Dash.distance")]) - 16.6) < 1e-9
    assert S.mod_value(25, t[("skill", 9081, "Dash.distance")]) == 30.0
    assert S.mod_value(12, t[("skill", 9081, "Shot.pellets")]) == 14
    t2 = S.mod_totals([(m, 0) for m in a] + [(m, 5) for m in b])
    assert ("skill", 9081, "Dash.distance") in t2 and abs(S.mod_value(12, t2[("skill", 9081, "Dash.distance")]) - 15) < 1e-9
    assert S.mod_value(7.5, None) == 7.5


MAXED = '''
@awaken(sid=18504, hero=540, name="d", max_level=3, tree=3, desc={"SimpleCN": "冲刺 {mul0}%", "English": "Dash {mul0}%"},
        desc_max={"SimpleCN": "贯穿路径上所有敌人（冲刺 {mul0}%）", "English": "pierce everything"})
class D:
    mods = [{"skill": 9081, "param": "Dash.distance", "mul": [1.1, 1.2, 1.3]}, {"skill": 9081, "param": "Dash.stop_on_hit", "add": [0, 0, -1]}]

@awaken(sid=18505, hero=540, name="e", max_level=3, tree=3, desc="每级相同", desc_max="满级多一样")
class E:
    pass
'''


def test_desc_max_line_every_level(tmp_path):
    # desc_max：满级多出的效果单独一行渲染进每一级（不到满级标"3 级解锁"、灰色；满级金色）；占位符按 3 级的数值
    c = build_src(tmp_path, SRC + MAXED)
    d = [a for a in c["awakens"] if a["sid"] == 18504][0]
    lock = "<color=#8C8C8C>满级（3 级解锁）：贯穿路径上所有敌人（冲刺 +30%）</color>"
    assert d["desc"]["SimpleCN"] == ["冲刺 +10%\n" + lock, "冲刺 +20%\n" + lock, "冲刺 +30%\n<color=#E8B04A>满级：贯穿路径上所有敌人（冲刺 +30%）</color>"]
    assert d["desc"]["English"][0] == "Dash +10%\n<color=#8C8C8C>Max level (unlocks at Lv 3): pierce everything</color>"
    assert d["desc"]["English"][2] == "Dash +30%\n<color=#E8B04A>Max level: pierce everything</color>"
    m = d["mods"][1]
    assert (m["param"], m["type"], m["min"], m["max"], m["add"]) == ("Dash.stop_on_hit", "bool", 0.0, 1.0, [0.0, 0.0, -1.0])   # 布尔参数按 0 / 1 修正
    e = [a for a in c["awakens"] if a["sid"] == 18505][0]
    assert e["desc"]["default"][1] == "每级相同\n<color=#8C8C8C>满级（3 级解锁）：满级多一样</color>"


VALS = '''
T = {"stun": [0.3, 0.6, 0.9], "icd": 3.0, "pct": 25}

@awaken(sid=18506, hero=540, name="f", max_level=3, tree=2, desc="眩晕 +{stun} 秒、{pct}%", desc_max="内置冷却 {icd} 秒")
class F:
    vals = T                      # 写在回调里的数（不经 mods）：desc 里按名字引用，每级渲染

@awaken(sid=18507, hero=540, name="g", tree=2, desc="冷却 {icd} 秒")
class G:
    vals = {"icd": 3}
'''


def test_vals_placeholders(tmp_path):
    # vals = {名字: 数 | [每级]}：回调里用到的数值集中在文件顶部的表里，desc / desc_max 用 {名字} 引用（按等级渲染，desc_max 按满级）
    c = build_src(tmp_path, SRC + VALS)
    f = [a for a in c["awakens"] if a["sid"] == 18506][0]
    assert f["desc"]["default"][0].startswith("眩晕 +0.3 秒、25%\n") and f["desc"]["default"][2] == "眩晕 +0.9 秒、25%\n<color=#E8B04A>满级：内置冷却 3 秒</color>"
    assert [a for a in c["awakens"] if a["sid"] == 18507][0]["desc"] == {"default": ["冷却 3 秒"]}


@pytest.mark.parametrize("old,new,msg", [
    ('vals = {"icd": 3}', 'vals = {"icd": "3"}', "vals"),
    ('vals = {"icd": 3}', 'vals = {"mul0": 3}', "vals"),
    ('vals = {"icd": 3}', 'vals = [3]', "vals"),
    ('T = {"stun": [0.3, 0.6, 0.9]', 'T = {"stun": [0.3, 0.6]', "vals"),
])
def test_bad_vals(tmp_path, old, new, msg):
    src = SRC + VALS
    assert old in src, old
    with pytest.raises(DeclarationError, match=msg):
        build_src(tmp_path, src.replace(old, new))


@pytest.mark.parametrize("old,new,msg", [
    ('desc_max="满级多一样"', 'desc_max=3', "desc_max"),
    ('name="e", max_level=3, tree=3', 'name="e", max_level=1, tree=3', "max_level=3"),
    ('（冲刺 {mul0}%）', '（冲刺 {mul9}%）', "占位符"),
])
def test_bad_desc_max(tmp_path, old, new, msg):
    src = SRC + MAXED
    assert old in src, old
    with pytest.raises(DeclarationError, match=msg):
        build_src(tmp_path, src.replace(old, new))


def test_tree_capacity(tmp_path):
    extra = "".join('\n@awaken(sid=%d, hero=540, name="x", tree=1)\nclass X%d:\n    pass\n' % (18530 + i, i) for i in range(6))
    with pytest.raises(DeclarationError, match="最多 6 个"):
        build_src(tmp_path, SRC + extra)


def test_example_brawler_awakens(tmp_path):
    # 示例拳师：三棵树各 6 个（A：一级新机制，权重 6；B：三级、满级有质变（desc_max），权重 9；C：三级纯数值，权重 10），每个都有图标；
    # 每一级的说明按表里的数渲染（B 每级带一行"满级"，1、2 级标"3 级解锁"）
    import os
    modkit = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    src = os.path.join(modkit, "examples", "example_brawler")
    build(src, tmp_path / "out", fake_compile)
    c = json.loads((tmp_path / "out" / "example_brawler" / "client.json").read_text(encoding="utf-8"))
    aw = {a["sid"]: a for a in c["awakens"]}
    assert len(aw) == 18
    for tree in (1, 2, 3):
        mine = [a for a in aw.values() if a["tree"] == tree]
        cls = sorted(("A" if a["max_level"] == 1 else "B" if "满级" in a["desc"]["SimpleCN"][0] else "C", a["weight"]) for a in mine)
        assert cls == [("A", 6), ("A", 6), ("B", 9), ("B", 9), ("C", 10), ("C", 10)], (tree, cls)
    for a in aw.values():
        assert a["icon"] == "assets/icons/awakens/%d.png" % a["sid"] and os.path.isfile(os.path.join(src, a["icon"]))
        assert (tmp_path / "out" / "example_brawler" / a["icon"]).is_file()
        for lang in ("SimpleCN", "English"):
            texts = a["desc"][lang]
            assert len(texts) == a["max_level"] and all(t and "{" not in t for t in texts), (a["sid"], lang, texts)
            if a["max_level"] == 3:
                assert len(set(texts)) == 3, (a["sid"], texts)                   # 每级的数不同
    step = aw[18501]["desc"]["SimpleCN"]
    assert step[0].startswith("崩拳冲刺距离 +15%，击退距离 +10%\n<color=#8C8C8C>满级（3 级解锁）：")
    assert step[2].startswith("崩拳冲刺距离 +50%，击退距离 +35%\n<color=#E8B04A>满级：冲刺不再停在第一个敌人身上")
    assert aw[18515]["desc"]["SimpleCN"][1].startswith("主要技能或毁天灭地命中受控") and "-0.7 秒" in aw[18515]["desc"]["SimpleCN"][1]
    assert aw[18520]["desc"]["SimpleCN"][2].startswith("每份硬气功护盾 +15 点、持续 +3 秒\n") and "6 米内的敌人受到 400 点伤害" in aw[18520]["desc"]["SimpleCN"][2]
    assert aw[18513]["desc"]["SimpleCN"] == ["崩拳打飞的敌人撞上其他敌人时，对它们造成这一拳 50% 的伤害并击晕 0.6 秒（每次打飞每个敌人一次）；撞墙伤害 +100%"]
    assert aw[18510]["desc"]["SimpleCN"][1] == "毁天灭地范围 +30%、伤害 +40%，悬停时间 +1.5 秒"
    stop = [m for m in aw[18501]["mods"] if m["param"] == "Dash.stop_on_hit"][0]
    assert (stop["type"], stop["add"]) == ("bool", [0.0, 0.0, -1.0])           # 崩山步满级贯穿：两层同一修正
