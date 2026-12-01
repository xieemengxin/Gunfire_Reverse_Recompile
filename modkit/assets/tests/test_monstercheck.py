"""怪物本体预制体的离线核对（gfassets.monstercheck）：纯逻辑用合成的预制体数据（herocheck_body.read_prefab 的形状）测，
TagManager 用 Unity 工程里那份游戏的 tag / 层表测。"""
import copy

import pytest

from gfassets import monstercheck as mc

TM = mc.load_tag_manager()


def T(name):
    """tag 名 -> 预制体里的序号（20000 + 下标；Untagged 是 0）。"""
    return 0 if name == "Untagged" else mc.CUSTOM_TAG_BASE + TM[0].index(name)


def node(name, path, layer=0, tag=0, comps=(), children=()):
    return {"name": name, "path": path, "layer": layer, "tag": tag, "active": True,
            "local": {"position": [0, 0, 0], "rotation": [0, 0, 0, 1], "scale": [1, 1, 1]},
            "components": list(comps), "children": list(children)}


def mono(cls, data=None, refs=None):
    c = {"type": "MonoBehaviour", "class": cls, "data": data or {}}
    if refs is not None:
        c["refs"] = refs
    return c


def comp(t):
    return {"type": t}


def good_prefab():
    """照原版 2101 的结构（调研 1.11）：根上 Animator / AnimCtrl / HitedShakeCtrl / MaterialCtrl，MonsterHp / aimat / move 是直接子节点，
    骨骼上的命中胶囊在层 11（头 = Monster_Weakness、躯干 = Monster_UpperBody），CenterPoint 在胸口。"""
    head = node("Bip001 Head", "All_Root/Bip001/Bip001 Spine1/Bip001 Head", layer=11, tag=T("Monster_Weakness"), comps=[comp("CapsuleCollider")])
    center = node("CenterPoint", "All_Root/Bip001/Bip001 Spine1/CenterPoint")
    spine = node("Bip001 Spine1", "All_Root/Bip001/Bip001 Spine1", layer=11, tag=T("Monster_UpperBody"), comps=[comp("CapsuleCollider")],
                 children=[head, center])
    root = node("my_monster", "", layer=11, comps=[
        comp("Animator"),
        mono("AnimCtrl", {"HasTurnParam": 0}),
        mono("HitedShakeCtrl", refs={"Head": head["path"]}),
        mono("MaterialCtrl", refs={"renderList": ["body"]}),
    ], children=[
        node("MonsterHp", "MonsterHp"),
        node("aimat", "aimat", layer=17, tag=T("AccAim"), comps=[comp("CapsuleCollider")]),
        node("move", "move", layer=15, comps=[comp("CapsuleCollider")]),
        node("All_Root", "All_Root", children=[node("Bip001", "All_Root/Bip001", children=[spine])]),
        node("body", "body", comps=[comp("SkinnedMeshRenderer")]),
    ])
    params = {k: {"type": t, "default": None} for k, t in mc.PARAMS.items()}
    params.update({"Slam": {"type": 9, "default": None}, "Roar": {"type": 9, "default": None}})
    ctrl = {"params": params, "clips": [], "layers": [
        {"name": "Base Layer", "default_state": 0, "states": [{"name": "Idle", "clips": []}, {"name": "DefaultResetState", "clips": []}]},
        {"name": "Attack", "default_state": 0, "states": [{"name": "DefaultResetState", "clips": []}, {"name": "Smash", "clips": []},
                                                          {"name": "Idle", "clips": []}]},
    ]}
    return {"root": root, "animators": [{"node": "", "controller": ctrl, "avatar": True}], "smrs": []}


def walk(n):
    yield n
    for c in n["children"]:
        yield from walk(c)


def find(pf, name):
    return next(n for n in walk(pf["root"]) if n["name"] == name)


def check(pf, keep_ragdoll=True):
    return mc.check_prefab_data(pf, TM, keep_ragdoll)


def test_tag_manager_is_the_games():
    tags, layers = TM
    # 与调研 1.4 / herobody 的约定一致：tag 序号 = 20000 + 下标，层号 = 下标
    assert tags[8] == "Monster_Shield" and tags[10] == "Monster_Weakness" and tags[13] == "Monster_UpperBody" and tags[20] == "AccAim"
    assert tags[22] == "Third person"                                         # 英雄队友模型的 tag 20022（herocheck_body.TEAMMATE_TAG）
    assert len(layers) == 32 and layers[11] == "Monster" and layers[15] == "MoveCollider" and layers[17] == "AimatCollider" and layers[3] == ""
    assert mc.tag_name(0, tags) == "Untagged" and mc.tag_name(20010, tags) == "Monster_Weakness" and mc.tag_name(20000 + len(tags), tags) is None
    assert all(t in tags or t == "Untagged" for t in mc.HIT_PART_TAGS)       # Mon_Hit_Part.HPDict 的部位 tag 都在游戏 TagManager 里


def test_good_prefab_passes_without_notes():
    errs, notes, info = check(good_prefab())
    assert errs == [] and notes == []
    assert info["triggers"] == sorted([k for k, t in mc.PARAMS.items() if t == 9] + ["Roar", "Slam"])
    assert info["states"] == {"Idle": [0, 1], "DefaultResetState": [0, 1], "Smash": [1]} and info["layers"] == ["Base Layer", "Attack"]


def drop_comp(pf, node_name, cls):
    n = find(pf, node_name)
    n["components"] = [c for c in n["components"] if (c.get("class") or c["type"]) != cls]


@pytest.mark.parametrize("mutate,want", [
    (lambda pf: pf.update(animators=[]), "根上没有 Animator"),
    (lambda pf: pf["animators"][0].update(controller=None), "没有 controller"),
    (lambda pf: drop_comp(pf, "my_monster", "AnimCtrl"), "AnimCtrl"),
    (lambda pf: drop_comp(pf, "my_monster", "HitedShakeCtrl"), "HitedShakeCtrl"),
    (lambda pf: pf["root"]["children"].pop(0), "MonsterHp"),
    (lambda pf: [n.update(layer=0) for n in walk(pf["root"]) if n["layer"] == 11], "没有层 11"),
    (lambda pf: find(pf, "body").update(tag=29999), "body=29999"),
])
def test_required_items_are_errors(mutate, want):
    pf = good_prefab()
    mutate(pf)
    errs, _, _ = check(pf)
    assert any(want in e for e in errs), errs


def test_head_shake_ctrl_also_satisfies():
    pf = good_prefab()
    for c in pf["root"]["components"]:
        if c.get("class") == "HitedShakeCtrl":
            c["class"] = "HeadShakeCtrl"
    assert check(pf)[0] == []


def test_monster_hp_deep_is_only_a_note():
    pf = good_prefab()
    hp = pf["root"]["children"].pop(0)
    find(pf, "Bip001")["children"].append(dict(hp, path="All_Root/Bip001/MonsterHp"))
    errs, notes, _ = check(pf)
    assert errs == [] and any("MonsterHp 在 All_Root/Bip001/MonsterHp" in n for n in notes)


@pytest.mark.parametrize("mutate,want", [
    (lambda pf: drop_comp(pf, "my_monster", "MaterialCtrl"), "没有 MaterialCtrl"),
    (lambda pf: find(pf, "my_monster")["components"][3]["refs"].update(renderList=[]), "renderList 没列"),
    (lambda pf: find(pf, "my_monster")["components"][2]["refs"].update(Head=None), "Head 为空"),
    (lambda pf: find(pf, "Bip001 Spine1")["children"].pop(1), "没有 CenterPoint"),
    (lambda pf: find(pf, "aimat").update(layer=0), "aimat"),
    (lambda pf: find(pf, "move").update(components=[]), "move"),
    (lambda pf: find(pf, "Bip001 Head").update(tag=T("Monster_UpperBody")), "Monster_Weakness"),
    (lambda pf: find(pf, "Bip001 Head").update(tag=T("AccAim")), "不是怪物部位"),
    (lambda pf: pf["animators"][0]["controller"]["params"].pop("LightHit"), "LightHit"),
    (lambda pf: pf["animators"][0]["controller"]["params"]["IsMove"].update(type=9), "IsMove 是 Trigger（应为 Bool）"),
    (lambda pf: pf["animators"][0]["controller"]["layers"][1]["states"].pop(0), "DefaultResetState"),
    (lambda pf: find(pf, "my_monster")["components"][1]["data"].update(HasTurnParam=1), "Turn"),
])
def test_suggested_items_are_notes(mutate, want):
    pf = good_prefab()
    mutate(pf)
    errs, notes, _ = check(pf)
    assert errs == [] and any(want in n for n in notes), notes


def test_slay_part_only_matters_while_ragdoll_kept():
    pf = good_prefab()
    find(pf, "Bip001 Head")["name"] = "Head"
    assert any("Bip001 Head" in n for n in check(pf)[1])
    assert not any("Bip001 Head" in n for n in check(pf, keep_ragdoll=False)[1])


def test_controller_info_without_animator():
    assert mc.controller_info(None) == {"triggers": [], "params": {}, "states": {}, "layers": []}


def test_parse_tag_manager_keeps_empty_layer_slots():
    text = "TagManager:\n  serializedVersion: 2\n  tags:\n  - A\n  - B\n  layers:\n  - Default\n  - \n  - Water\n  m_SortingLayers:\n  - name: Default\n"
    assert mc.parse_tag_manager(text) == (["A", "B"], ["Default", "", "Water"])


def test_unreadable_bundle_is_an_error(tmp_path):
    pytest.importorskip("UnityPy")
    p = tmp_path / "x.bundle"
    p.write_bytes(b"UnityFS\x00garbage")
    errs, notes, info = mc.check_monster_prefab(str(p), "my_monster")
    assert len(errs) == 1 and errs[0].startswith("读包失败") and info["triggers"] == []
