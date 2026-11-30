"""英雄第三人称身体资源包的离线核对（herocheck_body）与 clip 转换（herobody）。

- 入库的基础版包 examples/example_brawler/assets/pugilist/pugilist_body_basic.bundle 五个角色都要通过；
- Y Bot 版包（不入库）存在时一并核对；
- 反例：把读出来的预制体数据改坏，核对必须报错；
- convert_clip 用合成 clip 测"只搬旋转"的规则。
"""
import copy
import os

import pytest

from gfassets import animclip, herobody, herocheck_body as hc

MODKIT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PUG = os.path.join(MODKIT, "examples", "example_brawler", "assets", "pugilist")
BASIC = os.path.join(PUG, "pugilist_body_basic.bundle")
YBOT = os.path.join(PUG, "body", "pugilist_ybot.bundle")

needs_basic = pytest.mark.skipif(not os.path.exists(BASIC), reason="基础版包不存在")


@needs_basic
@pytest.mark.parametrize("role", hc.ROLES)
def test_basic_bundle_passes(role):
    assert hc.check_body_prefab(BASIC, role, "pugilist_" + role) == []


@pytest.mark.skipif(not os.path.exists(YBOT), reason="Y Bot 版包不存在（不入库，build_body.sh --ybot 重建）")
@pytest.mark.parametrize("role", hc.ROLES)
def test_ybot_bundle_passes(role):
    assert hc.check_body_prefab(YBOT, role, "pugilist_" + role) == []


@pytest.fixture(scope="module")
def basic():
    if not os.path.exists(BASIC):
        pytest.skip("基础版包不存在")
    return {role: hc.read_prefab(BASIC, "pugilist_" + role) for role in hc.ROLES}


def test_teammate_structure(basic):
    pf = basic["teammate"]
    root = pf["root"]
    assert root["layer"] == 13 and root["tag"] == 20022
    assert [c["name"] for c in root["children"]][:3] == ["LookWarPivot", "LookRoot", "TeamIcon"]
    assert hc.find_by_name(root, "Bip001 Prop1")["path"].endswith("Bip001 R Hand/Bip001 Prop1")
    assert hc.find_by_name(root, "Bip001 Prop2")["path"].endswith("Bip001 L Hand/Bip001 Prop2")
    ctrl = pf["animators"][0]["controller"]
    assert ctrl["params"]["WeaponType"]["default"] == 1201 and len(ctrl["params"]) == 31
    names = [s["name"] for s in ctrl["layers"][0]["states"]]
    assert names[ctrl["layers"][0]["default_state"]] == "Pistol"
    assert any(l["name"] == "All Override_Die" for l in ctrl["layers"])


def test_show_child0_and_body_collider(basic):
    show = basic["show"]
    c0 = show["root"]["children"][0]["path"]
    assert [a["node"] for a in show["animators"]] == [c0]
    assert "CapsuleCollider" in hc._classes(basic["body"]["root"])
    assert "AniHeroRandomStateCtrl" in hc._classes(basic["body"]["root"])


def test_selecthome_placement(basic):
    """选人：根是单位变换，默认 clip 第 0 帧脚点在原点、头朝 +Z（加载器自己建槽位）。"""
    sel = basic["selecthome"]
    L = sel["root"]["local"]
    assert L["position"] == [0.0, 0.0, 0.0] and L["rotation"] == [0.0, 0.0, 0.0, 1.0]
    feet, yaw = hc.prefab_stance(sel, 0.0)
    assert max(abs(v) for v in feet) < 0.01 and abs(yaw) < 0.5


def _bad(pf, role, mutate):
    pf = copy.deepcopy(pf)
    mutate(pf)
    return hc.check_prefab_data(pf, role, "x")


def test_negative_cases(basic):
    tm = basic["teammate"]
    assert any("LookRoot" in e for e in _bad(tm, "teammate", lambda p: p["root"]["children"].pop(1)))
    assert any("tag" in e for e in _bad(tm, "teammate", lambda p: p["root"].__setitem__("tag", 0)))
    assert any("layer" in e for e in _bad(tm, "teammate", lambda p: p["root"].__setitem__("layer", 0)))

    def drop_prop1(p):
        n = hc.find_by_name(p["root"], "Bip001 Prop1")
        n["name"] = "Prop1_renamed"
    assert any("Bip001 Prop1" in e for e in _bad(tm, "teammate", drop_prop1))

    def drop_animctrl(p):
        p["root"]["components"] = [c for c in p["root"]["components"] if c.get("class") != "AnimCtrl"]
    assert any("AnimCtrl" in e for e in _bad(tm, "teammate", drop_animctrl))

    def break_bindpose(p):
        p["smrs"][0]["mesh"]["bones"][5]["bindpose"][3] += 0.1
    assert any("bindpose" in e for e in _bad(tm, "teammate", break_bindpose))

    def break_clip(p):
        c = p["animators"][0]["controller"]["clips"][0]
        c.curves.append(animclip.Curve(path_hash=animclip.path_hash("All_Root/NoSuchBone"), attribute=2,
                                       comps=[[animclip.Key(0, 0)]] * 4))
    assert any("路径" in e for e in _bad(tm, "teammate", break_clip))

    def no_win(p):
        p["animators"][0]["controller"]["params"].pop("Win")
    assert any("Win" in e for e in _bad(basic["show"], "show", no_win))

    def no_collider(p):
        p["root"]["components"] = [c for c in p["root"]["components"] if c["type"] != "CapsuleCollider"]
    assert any("CapsuleCollider" in e for e in _bad(basic["body"], "body", no_collider))

    def move_root(p):
        p["root"]["local"]["position"] = [-1.282, -0.304, 0.137]
    errs = _bad(basic["selecthome"], "selecthome", move_root)
    assert any("单位变换" in e for e in errs) and any("脚点" in e for e in errs)

    def turn_root(p):
        p["root"]["local"]["rotation"] = herobody.qaxis([0, 1, 0], -90)
    assert any("朝向" in e for e in _bad(basic["selecthome"], "selecthome", turn_root))

    assert hc.check_body_prefab(BASIC, "nope", "pugilist_teammate")
    assert hc.check_body_prefab(BASIC, "teammate", "pugilist_nope")


def test_center_is_required_but_its_transform_name_is_not_a_game_restriction(basic):
    pf = copy.deepcopy(basic["teammate"])
    ac = hc._comp(pf["root"], "AnimCtrl")
    ac["refs"]["Center"] = None
    assert any("AnimCtrl.Center 为空" in e for e in hc.check_prefab_data(pf, "teammate", "x"))
    chest = hc.find_by_name(pf["root"], "Bip001 Spine1")
    ac["refs"]["Center"] = chest["path"]
    assert hc.check_prefab_data(pf, "teammate", "x") == []
    ac["refs"]["Center"] = "LookRoot"
    assert hc.check_prefab_data(pf, "teammate", "x") == []
    ac["refs"]["Center"] = "not_in_prefab"
    assert any("Center 不在预制体" in e for e in hc.check_prefab_data(pf, "teammate", "x"))


def test_retarget_contract_detects_broken_hierarchy_rest_socket_and_center(basic):
    pf = copy.deepcopy(basic["teammate"])
    hand = hc.find_by_name(pf["root"], "Bip001 R Hand")
    chest = hc.find_by_name(pf["root"], "Bip001 Spine1")
    prop = hc.find_by_name(pf["root"], "Bip001 Prop1")
    author = dict(copy.deepcopy(hand["local"]), name=hand["name"], path=hand["path"])
    socket = dict(copy.deepcopy(prop["local"]), name=prop["name"], parent=hand["path"])
    pf["skeleton_contract"] = {"format": 1, "mode": "retarget", "author_nodes": [author], "center": chest["name"], "sockets": [socket]}
    assert hc.check_prefab_data(pf, "teammate", "x") == []

    def corrupt(mutator, message):
        changed = copy.deepcopy(pf)
        mutator(changed)
        assert any(message in e for e in hc.check_prefab_data(changed, "teammate", "x"))

    corrupt(lambda p: p["skeleton_contract"]["author_nodes"][0].__setitem__("name", "missing_author"), "缺作者骨")
    corrupt(lambda p: p["skeleton_contract"]["author_nodes"][0].__setitem__("path", "wrong/parent/hand"), "层级与构建契约")
    corrupt(lambda p: p["nodes"][hand["path"]]["local"].__setitem__("scale", [1.1, 1, 1]), "静止变换与构建契约")
    corrupt(lambda p: p["nodes"][hand["path"]]["components"].append({"type": "CapsuleCollider"}), "上不能有 CapsuleCollider")
    corrupt(lambda p: p["skeleton_contract"]["sockets"][0].__setitem__("name", "missing_socket"), "缺构建期挂点")
    corrupt(lambda p: p["skeleton_contract"]["sockets"][0].__setitem__("parent", "wrong"), "父节点")
    corrupt(lambda p: p["nodes"][prop["path"]]["local"].__setitem__("position", [1, 2, 3]), "位置与构建契约")
    corrupt(lambda p: p["nodes"][prop["path"]]["local"].__setitem__("rotation", herobody.qaxis([1, 0, 0], 30)), "朝向与模板校准契约")
    corrupt(lambda p: hc._comp(p["root"], "AnimCtrl")["refs"].__setitem__("Center", "LookRoot"), "没有指向构建契约的胸部")


# ---------------------------------------------------------------- clip 转换
def _curve(path, attr, vals, t=(0.0, 1.0)):
    comps = [[animclip.Key(t[0], v, 0.5, 0.5), animclip.Key(t[1], v * 2, 0.5, 0.5)] for v in vals]
    c = animclip.Curve(path_hash=animclip.path_hash(path), attribute=attr, comps=comps)
    c.path = path
    return c


def test_convert_clip_rules():
    hip = "All_Root/Bip001"
    calf = hip + "/Bip001 Pelvis/Bip001 L Thigh/Bip001 L Calf"
    prop = hip + "/Bip001 Pelvis/Bip001 Spine/Bip001 Spine1/Bip001 R Clavicle/Bip001 R UpperArm/Bip001 R Forearm/Bip001 R Hand/Bip001 Prop1"
    src = animclip.Clip(name="src", start_time=0, stop_time=1, settings={"m_LoopTime": 1},
                        events=[{"time": 0.5, "functionName": "PlaySound", "data": "", "floatParameter": 0,
                                 "intParameter": 0, "messageOptions": 0}])
    src.curves = [_curve(hip, 1, [0.1, 0.4, 0.0]), _curve(hip, 2, [0, 0, 0, 1]), _curve(calf, 1, [-0.2, 0, 0]),
                  _curve(calf, 2, [0, 0, 0.1, 1]), _curve(calf, 3, [1, 1, 1]), _curve(prop, 1, [0.01, 0.02, 0.03]),
                  _curve("All_Root", 1, [0, 0, 0]), _curve("All_Root/Bip001/Gui_Bone1", 2, [0, 0, 0, 1])]
    src.curves.append(animclip.Curve(path_hash=0x12345678, attribute=2, comps=[[animclip.Key(0, 0)]] * 4))
    out, rep = herobody.convert_clip(src, ["All_Root", hip, calf, prop], 2.0, "dst")
    kinds = {(c.path, c.kind) for c in out.curves}
    assert kinds == {(hip, "position"), (hip, "rotation"), (calf, "rotation"), (prop, "position"), ("All_Root", "position")}
    hp = next(c for c in out.curves if c.path == hip and c.kind == "position")
    assert [k.value for k in hp.comps[1]] == [0.8, 1.6] and hp.comps[1][0].out_slope == 1.0   # ×k，切线一起缩放
    pp = next(c for c in out.curves if c.path == prop and c.kind == "position")
    assert pp.comps[2][0].value == 0.03                                                       # Prop 位置原样
    assert out.events == [] and out.name == "dst" and out.settings["m_LoopTime"] == 1
    assert rep["dropped"]["缩放曲线"] == 1 and rep["dropped"]["位置曲线（骨长）"] == 1
    assert rep["dropped"]["新骨架里没有的节点"] == 1 and rep["dropped"]["路径哈希反查不到"] == 1
    text, skipped = animclip.write_anim(out, "dst")
    assert skipped == [] and "m_EulerCurves: []" in text and "m_ScaleCurves: []" in text


def test_world_transforms_and_body_paths():
    bones = [{"name": "All_Root", "parent": -1, "pos": [0, 0, 0], "rot": herobody.qaxis([0, 0, 1], -90)},
             {"name": "Bip001", "parent": 0, "pos": [-1.0, 0, 0], "rot": [0, 0, 0, 1]}]
    w = herobody.world_transforms([{"parent": None if b["parent"] < 0 else b["parent"], "pos": b["pos"], "rot": b["rot"]}
                                   for b in bones])
    assert abs(w[1][0][1] - 1.0) < 1e-9 and abs(w[1][0][0]) < 1e-9      # Biped 骨轴 -X，经 All_Root 绕 Z -90° 朝上
    assert herobody.body_paths({"bones": bones}) == ["All_Root", "All_Root/Bip001"]


def test_fold_root_composes_constant_transform():
    rz = herobody.qaxis([0, 0, 1], -90)
    clip = animclip.Clip(name="c", start_time=0, stop_time=1)
    rot = _curve("All_Root", 2, rz)
    for keys, v in zip(rot.comps, rz):          # 常量旋转
        for key in keys:
            key.value, key.in_slope, key.out_slope = v, 0.0, 0.0
    clip.curves = [rot]                          # 没有位置曲线：按绑定姿势补
    q = herobody.qaxis([0, 1, 0], 90)
    herobody.fold_root(clip, q, [1.0, 0.0, 2.0], ([0.0, 0.0, 0.0], rz))
    pos = next(c for c in clip.curves if c.path == "All_Root" and c.kind == "position")
    r = next(c for c in clip.curves if c.path == "All_Root" and c.kind == "rotation")
    assert [round(v, 6) for v in animclip.sample_curve(pos, 0.5)] == [1.0, 0.0, 2.0]
    want = herobody.qmul(q, rz)
    assert max(abs(a - b) for a, b in zip(animclip.sample_curve(r, 0.5), want)) < 1e-9
