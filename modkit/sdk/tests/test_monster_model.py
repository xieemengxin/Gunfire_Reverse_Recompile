"""怪物 model.json 的 body / client（monstermodel.py）、换了本体预制体的怪物的离线核对接入（monster_check）与 monster_anim 词表 / 层换成作者 controller。
资源包核对本身（gfassets.monstercheck）在 modkit/assets/tests/test_monstercheck.py；这里用桩。"""
import json

import pytest

from gfmod_sdk import features
from gfmod_sdk import monstermodel as MM
from gfmod_sdk.build import build
from gfmod_sdk.extract import DeclarationError
from helpers import fake_compile, make_mod

MONSTER = '''from gfmod import ai, monster, node, skill


@skill(sid=46101, name="砸", host="monster", cooldown=3.0, range=6)
class Slam:
    show = {"start": [%(step)s]}

    class Hit(node.DirectPos):
        radius = 4.0


@monster(sid=40101, skeleton=21821, name="重甲", model="assets/m")
class Brute:
    class AI(ai.Brain):
        moves = [ai.use(46101, dist=(0, 6))]
'''
BODY = {"physx": [1.2, 3.4], "navmesh": [1.0, 3.0], "jump": [14.0, 1.5, [30, 40, 5]], "thump": [0.3, 2.5], "dodge": [12, 34, 56],
        "fixed_top_height": 0.9}
CLIENT = {"die_type": 0, "delay_die": 10, "delay_destroy": 500, "model_metal": "Flesh", "disappear_effect_pos": "Spine", "ragdoll": False}
INFO = {"triggers": ["Roar", "Slam"], "params": {"Roar": 9, "Slam": 9}, "states": {"Idle": [0], "Smash": [2], "Twice": [0, 3]},
        "layers": ["Base Layer", "Move", "Attack", "Extra"]}


def model_json(**kw):
    d = {"format": 1, "motion": 2182}
    d.update(kw)
    return d


def build_mod(tmp_path, model=None, step='{"do": "monster_anim", "trigger": "HugeFire"}', check=None, name="o"):
    files = {"logic/m.py": MONSTER % {"step": step}, "assets/m/model.json": json.dumps(model or model_json()), "assets/m/g.bundle": "UnityFS" + "x" * 32}
    src = make_mod(tmp_path / ("s_" + name), files=files)
    out = tmp_path / name
    build(str(src), str(out), fake_compile, monster_check=check)
    return json.loads((out / "example_gun" / "client.json").read_text(encoding="utf-8")), json.loads((out / "example_gun" / "mod.json").read_text(encoding="utf-8"))


def err(tmp_path, **kw):
    with pytest.raises(DeclarationError) as e:
        build_mod(tmp_path, **kw)
    return e.value.message


class Stub:
    """monster_check 的桩：记下调用，返回给定的 (错误, 提示, 信息)。"""

    def __init__(self, errs=(), notes=(), info=None):
        self.calls = []
        self.result = (list(errs), list(notes), info if info is not None else INFO)

    def __call__(self, bundle, prefab, keep_ragdoll):
        self.calls.append((bundle, prefab, keep_ragdoll))
        return self.result


def without_kind(c):
    """去掉 0.10.0 起每个怪物都带的种类字段（data_sid / tier / flaw），只看模型功能自己要求的加载器版本。"""
    c = json.loads(json.dumps(c))
    for m in c.get("monsters", ()):
        for k in ("data_sid", "tier", "flaw"):
            m.pop(k, None)
    return c


# ---- body / client ----

def test_body_and_client_go_to_client_json(tmp_path):
    c, meta = build_mod(tmp_path, model_json(body=BODY, client=CLIENT))
    m = c["monsters"][0]["model"]
    assert m["body"] == BODY and m["client"] == CLIENT
    assert meta["min_loader"] == "0.10.0"                         # 怪物的产物都带自己的种类号 data_sid（加载器 0.10.0）
    need, why, bad = features.required({}, without_kind(c))
    assert need == "0.7.0" and not bad and any("monsters[].model.body" in w for w, _ in why)     # 新字段：加载器 0.7.0 起才认


def test_without_body_and_client_output_is_unchanged(tmp_path):
    c, meta = build_mod(tmp_path)
    m = c["monsters"][0]["model"]
    assert "body" not in m and "client" not in m and features.version_key(features.required({}, without_kind(c))[0]) < features.version_key("0.7.0")


def test_body_partial_keeps_only_written_keys(tmp_path):
    c, _ = build_mod(tmp_path, model_json(body={"jump": [12, 1, [26, 50, 0]]}))
    assert c["monsters"][0]["model"]["body"] == {"jump": [12.0, 1.0, [26, 50, 0]]}


@pytest.mark.parametrize("body,client,want", [
    ({"navmesh": [5.5, 2]}, None, "navmesh[0]"),                     # g_MaxNavMeshRadius = 5.0
    ({"physx": [0.5]}, None, "physx"),
    ({"jump": [12, 1.4, [26, 50]]}, None, "jump[2]"),
    ({"dodge": [1, 2, 3.5]}, None, "dodge[2]"),
    ({"scale": 2}, None, "scale"),
    ({}, None, "body"),
    (None, {"die_type": 3}, "die_type"),
    (None, {"delay_die": -1}, "delay_die"),
    (None, {"model_metal": "Steel"}, "model_metal"),
    (None, {"disappear_effect_pos": "a/b"}, "disappear_effect_pos"),
    (None, {"ragdoll": True}, "ragdoll"),
    (None, {"sounds": {}}, "sounds"),                              # 本体音效这次不开放
    (None, {"born_effect": 8124}, "born_effect"),                  # 特效号离线核对不了是否存在，不开放
])
def test_body_and_client_value_domain(tmp_path, body, client, want):
    kw = {}
    if body is not None:
        kw["body"] = body
    if client is not None:
        kw["client"] = client
    msg = err(tmp_path, model=model_json(**kw))
    assert want in msg and "model.json" in msg


def test_weapon_model_has_no_body(tmp_path):
    gun = ('from gfmod import weapon\n@weapon(sid=1903, template=1002, name="n", fire={0: {"skill": 9002, "trigger": "TRIGGER_AUTO"}}, '
           'stats={"Att": 1, "AttSpeed": 1}, model="assets/w")\nclass P: pass\n')
    src = make_mod(tmp_path / "s", files={"logic/a.py": gun, "assets/w/model.json": json.dumps({"format": 1, "motion": 1002, "body": BODY})})
    with pytest.raises(DeclarationError) as e:
        build(str(src), str(tmp_path / "o"), fake_compile)
    assert "不认识的键" in e.value.message and "body" in e.value.message


def test_monstermodel_helpers():
    with pytest.raises(MM.ModelSpecError):
        MM.load_body({"physx": [0, 1]}, "x")
    assert MM.keeps_ragdoll({"client": {"ragdoll": False}}) is False and MM.keeps_ragdoll({}) is True
    assert MM.main_prefab({"motion": 2182}) == "2182"


# ---- 换了本体预制体：核对接入 ----

def own_model(**kw):
    return model_json(bundle={"file": "g.bundle", "prefabs": {"2182": "my_monster"}}, **kw)


def test_check_called_for_main_prefab_with_ragdoll_flag(tmp_path, capsys):
    stub = Stub(notes=["缺 CenterPoint"])
    build_mod(tmp_path, own_model(client={"die_type": 0, "ragdoll": False}), step='{"do": "monster_anim", "trigger": "Slam"}', check=stub)
    assert len(stub.calls) == 1
    bundle, prefab, keep = stub.calls[0]
    assert bundle.endswith("assets/m/g.bundle") and prefab == "my_monster" and keep is False
    errtext = capsys.readouterr().err
    assert "缺 CenterPoint" in errtext and "40101" in errtext
    assert "DeadModelFile" not in errtext and "斩杀" not in errtext   # die_type 0、ragdoll false：附属预制体的提示不出现


def test_check_errors_fail_the_build(tmp_path):
    msg = err(tmp_path, model=own_model(), check=Stub(errs=["根上没有 AnimCtrl", "没有 MonsterHp 节点"]))
    assert "my_monster" in msg and "AnimCtrl" in msg and "MonsterHp" in msg and "2 处" in msg and "monster_modeling.md" in msg


def test_attached_prefab_hints(tmp_path, capsys):
    build_mod(tmp_path, own_model(), step='{"do": "monster_anim", "trigger": "Slam"}', check=Stub())
    errtext = capsys.readouterr().err
    assert "2182_Ragdoll" in errtext and "die_type" in errtext and "ragdoll" in errtext


def test_no_main_prefab_no_check(tmp_path, capsys):
    stub = Stub()
    build_mod(tmp_path, model_json(bundle={"file": "g.bundle", "prefabs": {"2182_model": "x"}}), check=stub)
    assert stub.calls == [] and "没有替换本体" in capsys.readouterr().err


# ---- monster_anim：词表换成作者的 controller ----

def test_trigger_checked_against_own_controller(tmp_path):
    c, _ = build_mod(tmp_path, own_model(), step='{"do": "monster_anim", "trigger": "Roar"}', check=Stub())
    assert c["skills"][0]["show"]["start"][0]["trigger"] == "Roar"
    msg = err(tmp_path, model=own_model(), step='{"do": "monster_anim", "trigger": "HugeFire"}', check=Stub())
    assert "HugeFire" in msg and "my_monster" in msg and "Roar / Slam" in msg     # motion 的原版词表（HugeFire）不再适用


def test_state_layer_resolved_from_controller(tmp_path):
    c, meta = build_mod(tmp_path, own_model(), step='{"do": "monster_anim", "state": "Smash"}', check=Stub())
    st = c["skills"][0]["show"]["start"][0]
    assert st["state"] == "Smash" and st["layer"] == 2 and features.required({}, without_kind(c))[0] == "0.7.0" and meta["min_loader"] == "0.10.0"
    c0, meta0 = build_mod(tmp_path, own_model(), step='{"do": "monster_anim", "state": "Idle"}', check=Stub(), name="o0")
    assert "layer" not in c0["skills"][0]["show"]["start"][0]              # 第 0 层不写（加载器缺省 0）


@pytest.mark.parametrize("step,want", [
    ('{"do": "monster_anim", "state": "Nope"}', "不在资源包 controller 的状态里"),
    ('{"do": "monster_anim", "state": "Twice"}', "写 layer 指明"),
    ('{"do": "monster_anim", "state": "Smash", "layer": 1}', "与 layer=1 不符"),
    ('{"do": "monster_anim", "trigger": "Hit"}', "丢掉"),
])
def test_state_and_trigger_errors(tmp_path, step, want):
    assert want in err(tmp_path, model=own_model(), step=step, check=Stub())


def test_explicit_layer_kept(tmp_path):
    c, _ = build_mod(tmp_path, own_model(), step='{"do": "monster_anim", "state": "Twice", "layer": 3}', check=Stub())
    assert c["skills"][0]["show"]["start"][0]["layer"] == 3


def test_layer_only_with_state(tmp_path):
    msg = err(tmp_path, model=own_model(), step='{"do": "monster_anim", "trigger": "Slam", "layer": 1}', check=Stub())
    assert "layer 只用于 state" in msg


def test_check_disabled_does_not_use_motion_vocabulary(tmp_path, capsys):
    # 没读包（monster_check=None）时不知道作者 controller 的触发器：只警告，不拿 motion 的原版词表去拦
    c, _ = build_mod(tmp_path, own_model(), step='{"do": "monster_anim", "trigger": "Roar"}', check=None)
    assert c["skills"][0]["show"]["start"][0]["trigger"] == "Roar"
    assert "没核对" in capsys.readouterr().err


def test_monster_without_own_prefab_keeps_motion_vocabulary(tmp_path):
    msg = err(tmp_path, step='{"do": "monster_anim", "trigger": "Roar"}', check=Stub())
    assert "Roar" in msg and "2182" in msg and "Attack / HugeFire" in msg


# ---- 从零的模型（model.json 不写 motion）：不借任何原版怪物的模型 ----

SCRATCH_CLIENT = {"die_type": 1, "delay_die": 10, "delay_destroy": 500, "model_metal": "Flesh"}


def scratch_model(**kw):
    d = {"format": 1, "bundle": {"file": "g.bundle", "prefabs": {"body": "my_monster", "dead": "my_monster_dead", "slay": "my_slay"},
                                 "outline_width": {"body": 0.01}},
         "body": BODY, "client": SCRATCH_CLIENT}
    d.update(kw)
    return d


def test_scratch_model_goes_to_client_json_with_roles(tmp_path):
    c, meta = build_mod(tmp_path, scratch_model(), step='{"do": "monster_anim", "trigger": "Slam"}', check=Stub())
    m = c["monsters"][0]
    assert m["shape"] == 40101 + 10000 and m["model"]["motion"] is None
    b = m["model"]["bundle"]
    # client.json 里是 bundle.roles（角色 -> 包里的名字），没有模板用的 prefabs / animations；材质声明按角色
    assert b["roles"] == {"body": "my_monster", "dead": "my_monster_dead", "slay": "my_slay"} and "prefabs" not in b and "animations" not in b
    assert b["outline_width"] == {"body": 0.01} and b["file"] == "assets/m/g.bundle"
    assert m["model"]["body"] == BODY and m["model"]["client"] == SCRATCH_CLIENT
    assert meta["min_loader"] == "0.10.0"                                 # 怪物的产物都带自己的种类号 data_sid（加载器 0.10.0）
    need, why, bad = features.required({}, without_kind(c))              # 从零的模型：加载器 0.9.0 起才认
    assert need == "0.9.0" and not bad and any("monsters[].model.bundle.roles" in w for w, _ in why)


def test_scratch_model_checks_the_body_prefab_and_own_controller(tmp_path):
    stub = Stub()
    c, _ = build_mod(tmp_path, scratch_model(), step='{"do": "monster_anim", "state": "Smash"}', check=stub)
    bundle, prefab, keep = stub.calls[0]
    assert bundle.endswith("assets/m/g.bundle") and prefab == "my_monster" and keep is True        # 给了 slay：斩杀布娃娃非空
    assert c["skills"][0]["show"]["start"][0]["layer"] == 2                                          # state 按作者 controller 定层
    msg = err(tmp_path, model=scratch_model(), step='{"do": "monster_anim", "trigger": "HugeFire"}', check=Stub())
    assert "HugeFire" in msg and "my_monster" in msg                                                  # 没有 motion，没有原版词表
    stub2 = Stub()
    build_mod(tmp_path, scratch_model(bundle={"file": "g.bundle", "prefabs": {"body": "b", "dead": "d"}}),
              step='{"do": "monster_anim", "trigger": "Slam"}', check=stub2, name="o2")
    assert stub2.calls[0][2] is False                                                                 # 没给 slay / unbalance：布娃娃为空


def test_scratch_model_has_no_motion_prefab_hints(tmp_path, capsys):
    build_mod(tmp_path, scratch_model(), step='{"do": "monster_anim", "trigger": "Slam"}', check=Stub())
    errtext = capsys.readouterr().err
    assert "DeadModelFile" not in errtext and "沿用 motion" not in errtext


@pytest.mark.parametrize("model,want", [
    (scratch_model(body={k: v for k, v in BODY.items() if k != "thump"}), "thump"),
    (scratch_model(client={"die_type": 0, "delay_die": 0}), "delay_destroy"),
    (scratch_model(client=dict(SCRATCH_CLIENT, ragdoll=False)), "ragdoll"),
    (scratch_model(client=dict(SCRATCH_CLIENT, disappear_effect_pos="Spine")), "disappear_effect_pos"),
    (scratch_model(bundle={"file": "g.bundle", "prefabs": {"body": "b"}}), "dead"),                  # 死亡方式 1 要 dead
    (scratch_model(bundle={"file": "g.bundle", "prefabs": {"dead": "d"}}), "body"),
    (scratch_model(bundle={"file": "g.bundle", "prefabs": {"2182": "b", "dead": "d"}}), "2182"),     # 键是角色名
    (scratch_model(bundle={"file": "g.bundle", "prefabs": {"body": "b", "dead": "d"}, "animations": {"x": "y"}}), "animations"),
    ({k: v for k, v in scratch_model().items() if k != "bundle"}, "bundle"),
    (scratch_model(materials={"m": {"textures": {"_MainTex": "t.png"}}}), "materials"),
    (scratch_model(motion=None), "motion"),                                                         # 从零是不写 motion，不是写 null
])
def test_scratch_model_errors(tmp_path, model, want):
    msg = err(tmp_path, model=model, step='{"do": "monster_anim", "trigger": "Slam"}', check=Stub())
    assert want in msg and "model.json" in msg


def test_scratch_die_type_zero_needs_only_body(tmp_path):
    c, _ = build_mod(tmp_path, scratch_model(bundle={"file": "g.bundle", "prefabs": {"body": "b"}}, client={"die_type": 0, "delay_die": 0, "delay_destroy": 600}),
                     step='{"do": "monster_anim", "trigger": "Slam"}', check=Stub())
    assert c["monsters"][0]["model"]["bundle"]["roles"] == {"body": "b"}


def test_scratch_helpers_and_feature_table():
    scratch = {"motion": None, "bundle": {"file": "f", "roles": {"body": "b", "unbalance": "u"}}}
    motion = {"motion": 2182, "bundle": {"file": "f", "prefabs": {"2182": "b"}}, "client": {"ragdoll": False}}
    assert MM.is_scratch(scratch) and not MM.is_scratch(motion)
    assert MM.main_prefab(scratch) == "body" and MM.prefab_map(scratch) == {"body": "b", "unbalance": "u"} and MM.keeps_ragdoll(scratch)
    assert MM.main_prefab(motion) == "2182" and MM.prefab_map(motion) == {"2182": "b"} and not MM.keeps_ragdoll(motion)
    # 功能表认的角色名与 monstermodel.ROLES 同一份；角色 -> 路径字段的对照覆盖全部角色
    assert features.load()["client"]["maps"]["monsters[].model.bundle.roles"] == list(MM.ROLES)
    assert list(MM.ROLE_FIELDS) == list(MM.ROLES) and set(MM.SCRATCH_BODY_REQUIRED) == set(MM.BODY_KEYS)
    assert set(MM.SCRATCH_CLIENT_REQUIRED) | set(MM.SCRATCH_CLIENT_FORBIDDEN) <= set(MM.CLIENT_KEYS)
