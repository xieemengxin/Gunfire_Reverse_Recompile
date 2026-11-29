"""monster_anim 的 trigger 对骨架的动画触发器词表做构建期核对（data/monster_anim_triggers.json：原版代码对这个骨架设过的触发器）。
有词表的骨架写了词表外的名字报错；没有词表的骨架、以及 state=（Animator 状态名，离线无数据）给警告。"""
import json

import pytest

from gfmod_sdk import monster_anims as MA
from gfmod_sdk.build import build
from gfmod_sdk.extract import DeclarationError
from helpers import fake_compile, make_mod

SRC = '''from gfmod import ai, monster, node, skill


@skill(sid=46101, name="砸", host="monster", cooldown=3.0, range=6)
class Slam:
    show = {"start": [{"do": "monster_anim", "%(key)s": "%(name)s"}]}

    class Hit(node.DirectPos):
        radius = 4.0


@skill(sid=46102, name="空", host="monster", cooldown=3.0, range=6)
class Idle:
    class Wait(node.Timer):
        time = 0.5
        show = {"end": [{"do": "monster_anim", "trigger": "Attack"}]}


@monster(sid=40101, skeleton=%(skeleton)d, name="重甲"%(model)s)
class Brute:
    class AI(ai.Brain):
        moves = [ai.use(46101, dist=(0, 6)), ai.use(46102, dist=(6, 20))]
'''


def build_src(tmp_path, name="HugeFire", key="trigger", skeleton=21821, model="", files=None):
    out = tmp_path / "o"
    f = {"logic/m.py": SRC % {"key": key, "name": name, "skeleton": skeleton, "model": model}}
    f.update(files or {})
    s = make_mod(tmp_path / "s", files=f)
    build(str(s), str(out), fake_compile)
    return json.loads((out / "example_gun/client.json").read_text(encoding="utf-8"))


def build_err(tmp_path, **kw):
    with pytest.raises(DeclarationError) as e:
        build_src(tmp_path, **kw)
    return e.value.message


def test_vocabulary_data_is_checked_in():
    d = MA.load()
    assert d is not None and d["ignored"] == ["Hit"] and d["aliases"] == {"attack": "Attack"}
    titan = MA.skeleton_info(21821)
    assert titan["data_sid"] == 2182 and titan["shape"] == 2182 and titan["name"] == "荒漠泰坦" and titan["skills"] == [21821, 21822]
    assert MA.triggers_for(21821) == ["Attack", "HugeFire"]              # IDA：CAction21821 SetTrigger("HugeFire")、CAction21822 SetTrigger("Attack")
    assert MA.triggers_for(shape=2182) == ["Attack", "HugeFire"]
    assert MA.triggers_for(21011) == MA.triggers_for(21013)               # 同一个模型 2101 合并
    assert MA.triggers_for(99999) is None and MA.triggers_for(shape=99999) is None
    assert d["skill_triggers"]["21821"] == {"HugeFire": ["0"]}


def test_generate_merges_shapes_and_drops_hand_targets(tmp_path):
    src = tmp_path / "cl"
    (src / "cl_wardata" / "w3001").mkdir(parents=True)
    (src / "cl_platformdata" / "pc" / "monsterconfig").mkdir(parents=True)
    (src / "cl_platformdata" / "pc" / "pfai").mkdir(parents=True)
    (src / "cl_wardata" / "w3001" / "monster.py").write_text(
        "class CMonsterData11(b):\n    m_SID = 11\n    m_DataSID = 1\n    m_Name = 'A'\n\n"
        "class CMonsterData21(b):\n    m_SID = 21\n    m_DataSID = 2\n    m_Name = 'B'\n", encoding="utf-8")
    (src / "cl_platformdata" / "pc" / "monsterconfig" / "c1.py").write_text(
        "class C:\n    m_Shape = 7\n    m_AttPerform = 100\n    m_PerformList = (101,)\n    m_AIConfig = { (0, 1): { 'PFAI': 500 } }\n\n    m_X = 1\n", encoding="utf-8")
    (src / "cl_platformdata" / "pc" / "monsterconfig" / "c2.py").write_text(
        "class C:\n    m_Shape = 7\n    m_AttPerform = 200\n    m_PerformList = ()\n", encoding="utf-8")
    (src / "cl_platformdata" / "pc" / "pfai" / "pfai500.py").write_text(
        "class P:\n    m_PFGroup = { 1001: { 0: [ 102, 1, 1, 0] } }\n", encoding="utf-8")
    doc = MA.generate(str(src), {"100": {"Slam": ["0"], "Hit": ["0"]}, "101": {"Hand": ["2"]}, "102": {"attack": ["None"]}, "200": {"Roar": ["0"]}})
    assert doc["shapes"] == {"7": ["Attack", "Roar", "Slam"]}                # 同模型合并；Hit 丢掉、attack -> Attack、目标是技能手（2）的不算；PFAI 的技能也算
    assert doc["skeletons"]["11"]["skills"] == [100, 101, 102] and doc["skeletons"]["21"]["triggers"] == ["Attack", "Roar", "Slam"]


def test_listed_trigger_builds(tmp_path, capsys):
    c = build_src(tmp_path)
    assert [m["sid"] for m in c["monsters"]] == [40101]
    assert "monster_anim" not in capsys.readouterr().err


def test_unknown_trigger_on_listed_skeleton_is_error(tmp_path):
    msg = build_err(tmp_path, name="Slam")
    assert "Slam" in msg and "21821" in msg and "Attack / HugeFire" in msg and "46101" in msg


def test_alias_and_ignored(tmp_path):
    build_src(tmp_path, name="attack")                                     # Animator_SetTrigger 自己换成 Attack
    msg = build_err(tmp_path, name="Hit")
    assert "Hit" in msg and "丢掉" in msg


def test_unlisted_skeleton_warns(tmp_path, capsys):
    build_src(tmp_path, name="Whatever", skeleton=20451)                  # 原版怪物，但原版代码没对它的模型设过触发器：没有词表
    err = capsys.readouterr().err
    assert "20451" in err and "Whatever" in err and "没有动画触发器词表" in err


def test_state_is_not_checked_but_warns(tmp_path, capsys):
    build_src(tmp_path, name="Idle", key="state")
    err = capsys.readouterr().err
    assert "state" in err and "Idle" in err and "不核对" in err


def test_skill_used_by_two_monsters_checked_per_skeleton(tmp_path):
    extra = {"logic/n.py": '''from gfmod import ai, monster

@monster(sid=40102, skeleton=21011, name="弩")
class Archer:
    class AI(ai.Brain):
        moves = [ai.use(46101, dist=(0, 6))]
'''}
    msg = build_err(tmp_path, files=extra)                                 # HugeFire 对 21821 对，对 21011（左弩兵）不对
    assert "40102" in msg and "21011" in msg and "HugeFire" in msg
