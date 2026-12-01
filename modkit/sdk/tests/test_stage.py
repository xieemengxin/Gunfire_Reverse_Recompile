import json
import os

import pytest

from gfmod_sdk import cli
from gfmod_sdk.build import build
from gfmod_sdk.errors import BuildError
from gfmod_sdk.export_level import export_level, suggest_id
from gfmod_sdk.extract import DeclarationError, read_declarations
from helpers import GUN, fake_compile, make_mod

MON = '''from gfmod import monster

@monster(sid=%d, base=21013, name={"SimpleCN": "试作兵", "English": "Proto"})
class M%d:
    m_RunSpeedUpMul = 8000
    class Config:
        m_PerformList = (38011,)
'''

LINE = json.dumps({"area": 11, "monsterspawn": {}})
LINE9 = json.dumps({"area": 9, "monsterspawn": {}})

LEVEL = '''from gfmod import level

level(id=8100101, map=1110103, rooms=[(11, "lines/a.json"), (9, {"lines/b.json": 100, "lines/c.json": 0})],
      layer=1, slot=1, weight=50, exclusive=True, like=1101177, info="info.json", topology=[[11, 9]], name="新关")
'''

FILES = {"lines/a.json": LINE, "lines/b.json": LINE9, "lines/c.json": LINE9, "info.json": json.dumps({"Difficult": 1})}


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
    assert "字面量" in err(tmp_path, "from gfmod import monster\nS=int(40011)\n@monster(sid=S, base=21013)\nclass A: pass\n").message
    assert "没有参数" in err(tmp_path, "from gfmod import monster\n@monster(40011, 21013, look=1)\nclass A: pass\n").message


def test_build_monster_client_json(tmp_path):
    out, c = build_files(tmp_path, {"logic/m.py": MON % (40011, 1) + "\n" + MON.replace("from gfmod import monster\n", "") % (40021, 2)})
    new = {"skeleton": None, "skills": [], "move_speed": None, "tier": None, "scale": None, "flaw": None}     # 全新种类的字段，变体形态为空；没写档位 / 破绽
    assert c["monsters"] == [
        dict({"sid": 40011, "data_sid": 40011, "base": 21013, "name": {"SimpleCN": "试作兵", "English": "Proto"}, "shape": None, "model": None}, **new),
        dict({"sid": 40021, "data_sid": 40021, "base": 21013, "name": {"SimpleCN": "试作兵", "English": "Proto"}, "shape": None, "model": None}, **new)]
    assert c["levels"] == [] and "monsters" in c and list(c).index("acts") < list(c).index("levels")


@pytest.mark.parametrize("sid", [40009, 50000, 21014, 39992, 0, -1])
def test_monster_sid_range(tmp_path, sid):
    assert "超出怪物区间" in build_err(tmp_path, {"logic/m.py": MON % (sid, 1)})


def test_monster_sid_boundaries_ok(tmp_path):
    _, c = build_files(tmp_path, {"logic/m.py": MON % (40010, 1) + MON.replace("from gfmod import monster\n", "") % (49999, 2)})
    assert [m["sid"] for m in c["monsters"]] == [40010, 49999]


def test_monster_duplicates_but_shared_sid_div_10_ok(tmp_path):
    body = MON.replace("from gfmod import monster\n", "")
    assert "重复" in build_err(tmp_path, {"logic/m.py": MON % (40011, 1) + body % (40011, 2)})
    _, c = build_files(tmp_path / "x", {"logic/m.py": MON % (40011, 1) + body % (40012, 2)})    # 种类号就是各自的 sid，不要求 sid // 10 不同
    assert [m["sid"] for m in c["monsters"]] == [40011, 40012]


# ---- 关卡 ----

def test_extract_level(tmp_path):
    (d,) = read_declarations(w(tmp_path, LEVEL))
    assert d["kind"] == "level" and d["sid"] == 8100101 and d["map"] == 1110103 and d["layer"] == 1 and d["slot"] == 1
    assert d["rooms"] == [(11, {"lines/a.json": 100}), (9, {"lines/b.json": 100, "lines/c.json": 0})]
    assert d["weight"] == 50 and d["exclusive"] is True and d["like"] == 1101177 and d["info"] == "info.json"
    assert d["topology"] == [[11, 9]] and d["name"] == {"default": "新关"}


def test_extract_level_defaults_and_gfmod_dot(tmp_path):
    (d,) = read_declarations(w(tmp_path, "import gfmod\ngfmod.level(8100101, 1110103, [(1, 'a.json')], 1, 2)\n"))
    assert d["weight"] == 100 and d["exclusive"] is False and d["like"] is None and d["info"] is None and d["topology"] is None


@pytest.mark.parametrize("call, msg", [
    ("level(id=8100101, map=1, layer=1, slot=1)", "缺少参数 rooms"),
    ("level(id='x', map=1, rooms=[(1,'a')], layer=1, slot=1)", "id 必须是整数"),
    ("level(id=8100101, map=1, rooms=[], layer=1, slot=1)", "非空列表"),
    ("level(id=8100101, map=1, rooms=[(1,)], layer=1, slot=1)", "rooms 的每一项"),
    ("level(id=8100101, map=1, rooms=[(1, {})], layer=1, slot=1)", "非空"),
    ("level(id=8100101, map=1, rooms=[(1, {'a': 0})], layer=1, slot=1)", "权重大于 0"),
    ("level(id=8100101, map=1, rooms=[(1, {'a': -1})], layer=1, slot=1)", "权重"),
    ("level(id=8100101, map=1, rooms=[(1, 'a')], layer=1, slot=1, weight=0)", "weight"),
    ("level(id=8100101, map=1, rooms=[(1, 'a')], layer=1, slot=1, exclusive=1)", "exclusive"),
    ("level(id=8100101, map=1, rooms=[(1, 'a')], layer=1, slot=1, like='x')", "like"),
    ("level(id=8100101, map=1, rooms=[(1, 'a')], layer=1, slot=1, topology=[1])", "topology"),
    ("level(id=8100101, map=1, rooms=[(1, 'a')], layer=1, slot=1, bogus=1)", "没有参数 bogus"),
    ("level(id=8100101, map=1, rooms=[(1, 'a')], layer=1, slot=1, *x)", "展开"),
    ("n = int(1)\nlevel(id=n, map=1, rooms=[(1, 'a')], layer=1, slot=1)", "字面量"),
])
def test_extract_level_errors(tmp_path, call, msg):
    assert msg in err(tmp_path, "from gfmod import level\n" + call + "\n").message


def test_non_level_names_ignored(tmp_path):
    assert read_declarations(w(tmp_path, "level = 3\nprint(level)\nother.level(1)\n")) == []


def test_build_level_copies_files_and_writes_client_json(tmp_path):
    files = dict(FILES)
    files["logic/s.py"] = LEVEL
    out, c = build_files(tmp_path, files)
    assert c["levels"] == [{"id": 8100101, "like": 1101177, "layer": 1, "name": {"default": "新关"}}]
    for rel in FILES:
        assert (out / rel).read_bytes() == FILES[rel].encode("utf-8")
    assert not (out / "lines/other.json").exists()


@pytest.mark.parametrize("mut, msg", [
    (lambda f: f.pop("lines/a.json"), "线路文件 不存在"),
    (lambda f: f.update({"lines/a.json": "{nope"}), "无法解析为 JSON"),
    (lambda f: f.update({"lines/a.json": "[1]"}), "必须是 JSON 对象"),
    (lambda f: f.update({"lines/a.json": json.dumps({"area": 3})}), "area 是 3"),
    (lambda f: f.pop("info.json"), "levelinfo 文件 不存在"),
    (lambda f: f.update({"logic/s.py": LEVEL.replace('"lines/a.json"', '"../a.json"')}), "不能超出"),
    (lambda f: f.update({"logic/s.py": LEVEL.replace('"lines/a.json"', '"/etc/passwd"')}), "相对路径"),
    (lambda f: f.update({"logic/s.py": LEVEL.replace("8100101", "8200101")}), "第 2 位"),
    (lambda f: f.update({"logic/s.py": LEVEL.replace("8100101", "7100101")}), "超出关卡区间"),
    (lambda f: f.update({"logic/s.py": LEVEL.replace("8100101", "1101177")}), "超出关卡区间"),
    (lambda f: f.update({"logic/s.py": LEVEL.replace("8100101", "8100001")}), "百位"),
    (lambda f: f.update({"logic/s.py": LEVEL.replace("layer=1", "layer=0")}), "layer"),
    (lambda f: f.update({"logic/s.py": LEVEL.replace("slot=1", "slot=0")}), "slot"),
    (lambda f: f.update({"logic/s.py": LEVEL.replace("[[11, 9]]", "[[11, 5]]")}), "topology"),
    (lambda f: f.update({"logic/s.py": LEVEL.replace("(9, {", "(11, {")}), "区域号重复"),
    (lambda f: f.update({"logic/s.py": LEVEL + LEVEL.replace("from gfmod import level", "")}), "关 id 8100101 重复"),
])
def test_build_level_errors(tmp_path, mut, msg):
    files = dict(FILES)
    files["logic/s.py"] = LEVEL
    mut(files)
    assert msg in build_err(tmp_path, files)


def test_failed_build_leaves_no_output(tmp_path):
    files = dict(FILES)
    files["logic/s.py"] = LEVEL
    files.pop("lines/a.json")
    with pytest.raises(DeclarationError):
        build_files(tmp_path, files)
    assert not (tmp_path / "o").exists()


def test_mixed_weapon_monster_level(tmp_path):
    files = dict(FILES)
    files["logic/s.py"] = LEVEL
    files["logic/g.py"] = GUN % (1901, 1)
    files["logic/m.py"] = MON % (40011, 1)
    out, c = build_files(tmp_path, files)
    assert [x["sid"] for x in c["weapons"]] == [1901] and [x["sid"] for x in c["monsters"]] == [40011]
    assert [x["id"] for x in c["levels"]] == [8100101]


# ---- 导出 ----

@pytest.fixture
def extracted(tmp_path):
    root = tmp_path / "ex"
    (root / "extracted_data0").mkdir(parents=True)
    conf = {"1101177": {"arealine": {"11": {"11_a": 100, "11_b": 0}, "9": {"9_a": 100}, "99": {}}, "map": 1110103,
                        "roundfilter": {}, "topology": [[11, 9]]},
            "1100001": {"arealine": {"1": {"h": 100}}, "map": 1110001, "topology": [[1]]}}
    (root / "extracted_data0" / "fls0_0xA4ECD129_0000.json").write_text(json.dumps(conf), encoding="utf-8")
    m = root / "levelconf" / "1110103"
    m.mkdir(parents=True)
    for n in ("11_a", "11_b", "9_a"):
        (m / (n + ".json")).write_text(json.dumps({"area": int(n.split("_")[0]), "n": n}), encoding="utf-8")
    (m / "levelinfo.json").write_text(json.dumps({"1101177": {"Difficult": 1}}), encoding="utf-8")
    return str(root)


def test_export_level(tmp_path, extracted):
    out = str(tmp_path / "out")
    info = export_level(1101177, out, extracted)
    assert info == {"lines": 3, "info": True, "map": 1110103}
    assert sorted(os.listdir(out)) == ["level.json", "level_example.py", "levelinfo.json", "lines"]
    assert sorted(os.listdir(os.path.join(out, "lines"))) == ["11_a.json", "11_b.json", "9_a.json"]
    assert json.load(open(os.path.join(out, "levelinfo.json"))) == {"Difficult": 1}
    assert json.load(open(os.path.join(out, "level.json")))["topology"] == [[11, 9]]
    # 样例声明能被提取器读回来，且指向导出的文件
    (d,) = read_declarations(os.path.join(out, "level_example.py"))
    assert d["sid"] == 8100101 == suggest_id(1101177) and d["map"] == 1110103 and d["like"] == 1101177
    assert d["rooms"] == [(11, {"lines/11_a.json": 100, "lines/11_b.json": 0}), (9, {"lines/9_a.json": 100})]
    assert d["info"] == "levelinfo.json" and d["topology"] == [[11, 9]] and d["layer"] == 1


def test_exported_level_builds(tmp_path, extracted):
    out = tmp_path / "mod"
    export_level(1101177, str(tmp_path / "e"), extracted)
    files = {}
    for root, _, names in os.walk(tmp_path / "e"):
        for n in names:
            if n in ("level.json",):
                continue
            full = os.path.join(root, n)
            rel = os.path.relpath(full, tmp_path / "e")
            files[("logic/stage.py" if n == "level_example.py" else rel)] = open(full, encoding="utf-8").read()
    _, c = build_files(tmp_path / "b", files)
    assert c["levels"][0]["id"] == 8100101 and c["levels"][0]["like"] == 1101177


def test_export_level_without_info(tmp_path, extracted):
    m = os.path.join(extracted, "levelconf", "1110001")
    os.makedirs(m)
    open(os.path.join(m, "h.json"), "w").write(json.dumps({"area": 1}))
    out = str(tmp_path / "out")
    info = export_level(1100001, out, extracted)
    assert info["info"] is False and not os.path.exists(os.path.join(out, "levelinfo.json"))
    text = open(os.path.join(out, "level_example.py"), encoding="utf-8").read()
    assert "info=" not in text
    (d,) = read_declarations(os.path.join(out, "level_example.py"))
    assert d["info"] is None and d["rooms"] == [(1, {"lines/h.json": 100})]


def test_export_errors(tmp_path, extracted):
    with pytest.raises(BuildError, match="没有关 5"):
        export_level(5, str(tmp_path / "o1"), extracted)
    with pytest.raises(BuildError, match="找不到关卡表"):
        export_level(1101177, str(tmp_path / "o2"), str(tmp_path / "nowhere"))
    os.makedirs(tmp_path / "o3")
    (tmp_path / "o3" / "x").write_text("1")
    with pytest.raises(BuildError, match="已存在且非空"):
        export_level(1101177, str(tmp_path / "o3"), extracted)
    os.remove(os.path.join(extracted, "levelconf", "1110103", "11_b.json"))
    with pytest.raises(BuildError, match="缺少线路文件: 11_b"):
        export_level(1101177, str(tmp_path / "o4"), extracted)
    assert not (tmp_path / "o4").exists()


def test_cli_export_level_and_build_summary(tmp_path, extracted, capsys):
    assert cli.main(["export", "level", "1101177", "-o", str(tmp_path / "o"), "--extracted", extracted]) == 0
    assert "线路 3 个" in capsys.readouterr().out
    assert cli.main(["export", "level", "5", "-o", str(tmp_path / "o5"), "--extracted", extracted]) == 1
    assert "没有关 5" in capsys.readouterr().err
    s = make_mod(tmp_path / "s", files={"logic/s.py": LEVEL, "logic/m.py": MON % (40011, 1), **FILES})
    import gfmod_sdk.build as b
    orig = b._default_compile
    b._default_compile = fake_compile
    try:
        assert cli.main(["build", str(s), "-o", str(tmp_path / "bo")]) == 0
    finally:
        b._default_compile = orig
    out = capsys.readouterr().out
    assert "怪物 sid: 40011" in out and "关卡 id: 8100101" in out


def test_extract_level_insert_before(tmp_path):
    (d,) = read_declarations(w(tmp_path, "from gfmod import level\nlevel(id=8100101, map=1, rooms=[(1, 'a.json')], layer=1, insert_before=1)\n"))
    assert d["slot"] is None and d["insert_before"] == 1


@pytest.mark.parametrize("extra, msg", [
    ("slot=1, insert_before=1", "只能给 slot"),
    ("", "必须与 slot"),
    ("insert_before='x'", "insert_before 必须是整数"),
])
def test_extract_level_slot_or_insert(tmp_path, extra, msg):
    assert msg in err(tmp_path, "from gfmod import level\nlevel(id=8100101, map=1, rooms=[(1, 'a')], layer=1, %s)\n" % extra).message


def test_build_level_insert_before_validation(tmp_path):
    files = dict(FILES)
    files["logic/s.py"] = LEVEL.replace("slot=1", "insert_before=2")
    out, c = build_files(tmp_path, files)
    assert c["levels"][0]["id"] == 8100101
    files["logic/s.py"] = LEVEL.replace("slot=1", "insert_before=0")
    assert "insert_before" in build_err(tmp_path / "x", files)


ACT = '''from gfmod import act, level

level(id=8100103, map=1110103, rooms=[(11, "lines/a.json")])
act(id="trial", after=1, like=1, hall=1100001, slots=[[8100103], {8100103: 5, 1101177: 10}, [(1101178, 3)]], boss=1101009,
    name={"SimpleCN": "试炼之幕"}, grade_offset=2)
'''


def test_extract_act_and_free_level(tmp_path):
    lv, a = read_declarations(w(tmp_path, ACT))
    assert lv["layer"] is None and lv["slot"] is None and lv["insert_before"] is None
    assert a["kind"] == "act" and a["sid"] == "trial" and a["after"] == 1 and a["like"] == 1 and a["hall"] == 1100001 and a["boss"] == 1101009
    assert a["slots"] == [[(8100103, 10)], [(8100103, 5), (1101177, 10)], [(1101178, 3)]] and a["grade_offset"] == 2
    assert a["name"] == {"SimpleCN": "试炼之幕"} and a["require_unlocked"] is True


@pytest.mark.parametrize("old, new, msg", [
    ('id="trial"', 'id=""', "非空字符串"),
    ("after=1", "after=-1", "after"),
    ("after=1", 'after="mid"', "after"),
    ("like=1", 'like="1"', "like"),
    ("slots=[[8100103], {8100103: 5, 1101177: 10}, [(1101178, 3)]]", "slots=[]", "slots"),
    ("[(1101178, 3)]", "[]", "关序"),
    ("[(1101178, 3)]", "[(1101178, 0)]", "权重"),
    ("grade_offset=2", "grade_offset=1.5", "grade_offset"),
    ("boss=1101009,", "", "缺少参数 boss"),
    ("grade_offset=2", "grade_offset=2, require_unlocked=1", "require_unlocked"),
])
def test_extract_act_errors(tmp_path, old, new, msg):
    assert msg in err(tmp_path, ACT.replace(old, new)).message


def test_build_act_client_json_and_validation(tmp_path):
    files = {"lines/a.json": LINE, "logic/a.py": ACT}
    out, c = build_files(tmp_path, files)
    assert c["acts"] == [{"id": "trial", "after": 1, "like": 1, "name": {"SimpleCN": "试炼之幕"}}]
    assert c["levels"] == [{"id": 8100103, "like": None, "layer": 1, "name": {}}]
    dup = ACT + ACT.split("\n\n", 1)[1]
    assert "重复" in build_err(tmp_path / "x", {"lines/a.json": LINE, "logic/a.py": dup})
    bad = ACT.replace("8100103, map", "8000103, map").replace("8100103", "8000103")
    assert "1–9" in build_err(tmp_path / "y", {"lines/a.json": LINE, "logic/a.py": bad})


def test_extract_act_after_zero(tmp_path):
    _, a = read_declarations(w(tmp_path, ACT.replace("after=1", "after=0")))
    assert a["after"] == 0


def test_extract_act_require_unlocked(tmp_path):
    _, a = read_declarations(w(tmp_path, ACT.replace("grade_offset=2", "grade_offset=2, require_unlocked=False")))
    assert a["require_unlocked"] is False
