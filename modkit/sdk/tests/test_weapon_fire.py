# SDK：武器技能（@skill(kind=...)、W(...)、per_trajectory、Projectile / Charge / Beam）与 @weapon(template=...) 的静态校验和 client.json
import json

import pytest

from gfmod_sdk import skillspec as S
from gfmod_sdk.build import build
from gfmod_sdk.extract import DeclarationError, read_declarations
from helpers import fake_compile, make_mod

SHOT = '''from gfmod import W, fx, node, skill, weapon


@skill(sid=9861, kind="shoot", name={"SimpleCN": "回弹弹"})
class Bouncer:
    show = {"start": [{"do": "weapon_anim"}, {"do": "effect", "path": "Res/Effects/Prefabs/weapon/9512/9512_MuzzleFlash", "at": "muzzle"}]}

    class Shell(node.Projectile):
        speed = W("BulletSpeed", scale=0.5)
        bounces = 2
        visual = "gfmod:orb"

        @classmethod
        def Hit(cls, skill):
            fx.weapon_damage(skill, pct=40)

    class Blast(node.DirectPos):
        center = "prev_end"
        radius = W("Radius", default=3.0)
        explosion = True
        show = {"start": [{"do": "effect", "path": "explosion", "at": "self", "for": "all"}]}


@skill(sid=9862, kind="shoot", name="三连")
class Triple:
    per_trajectory = True
    m_BulletUse = 1

    class Ray(node.RayCast):
        distance = W("AttDis")
        pierce = W("Pierce")
        speed = W("BulletSpeed")
        visual = "Res/Effects/Prefabs/weapon/9002/9002_trail"


@weapon(sid=1951, template="hand_cannon", name={"SimpleCN": "回弹炮"},
        fire={0: {"skill": 9861, "trigger": "TRIGGER_SINGLE"}},
        stats={"Att": 22000, "AttSpeed": 120, "BulletSpeed": 60, "Radius": 3},
        ammo={"type": "special", "clip": 6, "reload_time": 2.2})
class Cannon:
    pass


@weapon(sid=1952, template=1002, name="三连发射线枪",
        fire={0: {"skill": 9862, "trigger": "TRIGGER_AUTO", "name": "全自动"},
              1: {"skill": 9862, "trigger": "TRIGGER_SINGLE", "burst": 3, "burst_interval": 0.08}},
        stats={"Att": 9000, "AttSpeed": 400, "Trajectory": 300})
class Triple3:
    pass
'''


def w(tmp_path, src, name="a.py"):
    p = tmp_path / name
    p.write_text(src, encoding="utf-8")
    return str(p)


def err(tmp_path, src):
    with pytest.raises(DeclarationError) as e:
        read_declarations(w(tmp_path, src))
    return e.value.message


def built(tmp_path, files):
    src = make_mod(tmp_path / "src", "ricochet", files)
    build(src, tmp_path / "out", compile_file=fake_compile)
    return json.loads((tmp_path / "out" / "ricochet" / "client.json").read_text(encoding="utf-8"))


def test_extract_weapon_skill_and_template(tmp_path):
    ds = {(d["kind"], d["sid"]): d for d in read_declarations(w(tmp_path, SHOT))}
    k = ds[("skill", 9861)]
    assert k["skill_kind"] == "shoot" and k["per_trajectory"] is False and k["bullet_use"] == 1
    shell = k["nodes"][0]["params"]
    assert shell["speed"] == {"w": "BulletSpeed", "scale": 0.5, "add": 0.0, "default": 30.0, "min": 1.0, "max": 200.0, "int": False}
    assert shell["bounces"] == 2 and shell["carrier"] == S.PROJECTILE_CARRIER
    assert k["nodes"][1]["params"]["radius"]["default"] == 3.0 and k["nodes"][1]["params"]["explosion"] is True
    assert ds[("skill", 9862)]["per_trajectory"] is True
    g = ds[("weapon", 1951)]
    assert g["template"] == 1205 and g["base"] is None and g["ammo"] == {"type": 4504, "clip": 6, "reload_time": 2.2}
    assert "skills" not in g and g["fundamental"] is False
    assert g["stats"]["Att"] == 22000 and g["stats"]["AIAttSpeed"] == 120 and g["stats"]["Trajectory"] == 100


def test_client_json_rows(tmp_path):
    c = built(tmp_path, {"logic/fire.py": SHOT})
    sk = {r["sid"]: r for r in c["skills"]}
    assert sk[9861]["kind"] == "shoot" and sk[9861]["pf_type"] == "PF_TYPE_SHOOT" and sk[9862]["per_trajectory"] is True
    assert sk[9861]["show"]["start"][0] == {"do": "weapon_anim", "trigger": "Fire", "clip": "attack", "delay": 0.0}
    assert "for" not in sk[9861]["show"]["start"][1]                       # 不写 for：客户端按技能种类定
    assert sk[9861]["nodes"][1]["show"]["start"][0]["for"] == "all"
    wp = {r["sid"]: r for r in c["weapons"]}
    assert wp[1951]["template"] == 1205 and "base" not in wp[1951] and "skills" not in wp[1951]       # 行号是武器自己的，模板只给外形行
    assert wp[1951]["ammo"] == {"type": 4504, "clip": 6, "fill_time": 220, "reload_skill": 1003, "dual_reload_skill": 1004}
    assert wp[1951]["fly"] == {"bullet_speed": 60, "att_dis": 100}
    assert wp[1952]["fire"]["1"] == {"skill": 9862, "trigger": "TRIGGER_SINGLE", "burst": 3, "burst_interval": 0.08, "name": "", "cont_cd": 8}
    assert "ammo" not in wp[1952]                                           # 没写 ammo：沿用模板的弹匣与换弹


def test_hero_skill_rows_unchanged(tmp_path):
    src = '''from gfmod import node, skill

@skill(sid=9081, key="Z", cooldown=6.0, name="x")
class A:
    class R(node.RayCast):
        pass
'''
    row = built(tmp_path, {"logic/a.py": src})["skills"][0]
    assert "kind" not in row and "per_trajectory" not in row
    assert row["nodes"][0]["params"]["speed"] == 500.0 and row["nodes"][0]["params"]["visual"] == ""


@pytest.mark.parametrize("snippet,needle", [
    ('@skill(sid=9861, kind="shoot", name="x", cooldown=3)', "不能写 cooldown"),
    ('@skill(sid=9861, kind="shoot", name="x", key="Z")', "不能写 key"),
    ('@skill(sid=9861, kind="laser", name="x")', "kind 必须是"),
])
def test_weapon_skill_meta_errors(tmp_path, snippet, needle):
    src = 'from gfmod import node, skill\n\n%s\nclass A:\n    class R(node.RayCast):\n        pass\n' % snippet
    assert needle in err(tmp_path, src)


def test_charge_and_beam_placement(tmp_path):
    base = 'from gfmod import node, skill\n\n@skill(sid=9861, kind="%s", name="x")\nclass A:\n%s'
    assert "node.Charge" in err(tmp_path, base % ("charge", "    class R(node.RayCast):\n        pass\n"))
    assert "只能作为" in err(tmp_path, base % ("shoot", "    class C(node.Charge):\n        pass\n"))
    assert "Beam" in err(tmp_path, 'from gfmod import node, skill\n\n@skill(sid=9861, cooldown=2, name="x")\nclass A:\n    class B(node.Beam):\n        pass\n')
    assert "per_trajectory" in err(tmp_path, base % ("continuous", "    per_trajectory = True\n    class B(node.Beam):\n        pass\n"))
    ok = base % ("charge", "    per_trajectory = True\n    class C(node.Charge):\n        max_level = 5\n    class A(node.Projectile):\n        charge = {\"speed\": [10, 40]}\n")
    d = read_declarations(w(tmp_path, ok))[0]
    assert d["nodes"][1]["charge"] == {"speed": [10.0, 40.0]}


def test_w_errors(tmp_path):
    base = 'from gfmod import W, node, skill\n\n@skill(sid=9861, %s name="x")\nclass A:\n    class R(node.RayCast):\n        %s\n'
    assert "能绑定的武器属性" in err(tmp_path, base % ('kind="shoot",', 'distance = W("Att")'))
    assert "只能用在武器技能" in err(tmp_path, base % ('cooldown=3, key="Z",', 'distance = W("AttDis")'))
    assert "不是数值参数" in err(tmp_path, base % ('kind="shoot",', 'target = W("Pierce")'))
    assert "没有参数" in err(tmp_path, base % ('kind="shoot",', 'distance = W("AttDis", mul=2)'))


def test_visual_and_step_values(tmp_path):
    base = 'from gfmod import node, skill\n\n@skill(sid=9861, kind="shoot", name="x")\nclass A:\n%s'
    assert "visual" in err(tmp_path, base % '    class R(node.RayCast):\n        visual = "assets/orb.png"\n')
    assert "carrier" in err(tmp_path, base % '    class P(node.Projectile):\n        carrier = "gfmod:orb"\n')
    assert "for" in err(tmp_path, base % '    show = {"start": [{"do": "effect", "path": "explosion", "for": "team"}]}\n    class R(node.RayCast):\n        pass\n')
    assert "没有参数" in err(tmp_path, base % '    show = {"start": [{"do": "camera_shake", "for": "all"}]}\n    class R(node.RayCast):\n        pass\n')
    assert "#RRGGBB" in err(tmp_path, base % '    class R(node.RayCast):\n        color = "red"\n')


def test_trigger_whitelist_on_patched_weapons(tmp_path):
    src = '''from gfmod import patch_weapon

@patch_weapon(1002, skills={0: {"skill": 9002, "trigger": "TRIGGER_AUTOMATIC"}})
class G:
    pass
'''
    assert "客户端认得" in err(tmp_path, src)


@pytest.mark.parametrize("weapon_src,needle", [
    ('@weapon(sid=1951, base=1002, template=1002, name="x", fire={0: {"skill": 9861, "trigger": "TRIGGER_AUTO"}}, stats={"Att": 1, "AttSpeed": 1})', "base=（复制一把原版武器换号的写法）已删除"),
    ('@weapon(1951, 1002, "x")', "已删除"),                                     # 位置参数的 base 也一样
    ('@weapon(sid=1951, name="x", fire={0: {"skill": 9861, "trigger": "TRIGGER_AUTO"}}, stats={"Att": 1, "AttSpeed": 1})', "缺少参数 template"),
    ('@weapon(sid=1951, template=1002, name="x", skills={0: {"skill": 9861}}, fire={0: {"skill": 9861, "trigger": "TRIGGER_AUTO"}}, stats={"Att": 1, "AttSpeed": 1})', "没有参数 skills"),
    ('@weapon(sid=1951, template=1002, name="x", stats={"Att": 1, "AttSpeed": 1})', "必须写 fire"),
    ('@weapon(sid=1951, template="minigun", name="x", fire={0: {"skill": 9861, "trigger": "TRIGGER_AUTO"}}, stats={"Att": 1, "AttSpeed": 1})', "类型名"),
    ('@weapon(sid=1951, template=1002, name="x", fire={0: {"skill": 9861, "trigger": "TRIGGER_AUTO"}}, stats={"Att": 1})', "AttSpeed"),
    ('@weapon(sid=1951, template=1002, name="x", fire={0: {"skill": 9861, "trigger": "TRIGGER_AUTO"}}, stats={"Att": 1, "AttSpeed": 1}, ammo={"type": "rocket", "clip": 3})', "ammo.type"),
    ('@weapon(sid=1951, template=1002, name="x", fire={0: {"skill": 9861, "trigger": "TRIGGER_AUTO"}}, stats={"Att": 1, "AttSpeed": 1}, drop="yes")', "drop 必须是"),
])
def test_template_extract_errors(tmp_path, weapon_src, needle):
    src = 'from gfmod import weapon\n\n%s\nclass G:\n    pass\n' % weapon_src
    assert needle in err(tmp_path, src)


def test_weapon_base_error_points_to_template(tmp_path):
    from gfmod_sdk.extract import WEAPON_BASE_REMOVED
    msg = err(tmp_path, 'from gfmod import weapon\n\n@weapon(sid=1951, base=1202, name="x")\nclass G:\n    pass\n')
    assert msg == WEAPON_BASE_REMOVED and "template=" in msg and "fundamental=True" in msg and "weapon_fire.md" in msg


def test_build_checks_kind_trigger_and_hero_refs(tmp_path):
    from gfmod_sdk.extract import DeclarationError as DE
    bad_trigger = SHOT.replace('"trigger": "TRIGGER_SINGLE"}},\n        stats={"Att": 22000', '"trigger": "TRIGGER_CONTINUE"}},\n        stats={"Att": 22000')
    with pytest.raises(DE) as e:
        built(tmp_path / "a", {"logic/fire.py": bad_trigger})
    assert 'kind="shoot"' in e.value.message
    hero_skill = '''from gfmod import node, skill, weapon

@skill(sid=9081, key="Z", cooldown=6.0, name="x")
class A:
    class R(node.RayCast):
        pass

@weapon(sid=1901, template=1002, name="x", fire={0: {"skill": 9081, "trigger": "TRIGGER_AUTO"}}, stats={"Att": 1, "AttSpeed": 1})
class G:
    pass
'''
    with pytest.raises(DE) as e:
        built(tmp_path / "b", {"logic/a.py": hero_skill})
    assert "英雄技能" in e.value.message
    no_trigger = SHOT.replace("from gfmod import W, fx, node, skill, weapon", "from gfmod import W, fx, node, patch_weapon, skill, weapon") + '''

@patch_weapon(1002, skills={0: {"skill": 9862}})
class G3:
    pass
'''
    with pytest.raises(DE) as e:
        built(tmp_path / "c", {"logic/fire.py": no_trigger})
    assert "要写 trigger" in e.value.message


def test_mod_bundle_visual_is_packed(tmp_path):
    src = '''from gfmod import node, skill

@skill(sid=9861, kind="shoot", name="x")
class A:
    class R(node.RayCast):
        visual = "mod:assets/fx.bundle#orb"
'''
    with pytest.raises(DeclarationError) as e:
        built(tmp_path / "a", {"logic/a.py": src})
    assert "资源包不存在" in e.value.message
    c = built(tmp_path / "b", {"logic/a.py": src, "assets/fx.bundle": "x"})
    assert (tmp_path / "b" / "out" / "ricochet" / "assets" / "fx.bundle").is_file()
    assert c["skills"][0]["nodes"][0]["params"]["visual"] == "mod:assets/fx.bundle#orb"


def test_spec_helpers():
    b = {"w": "Pierce", "scale": 1.0, "add": 1.0, "default": 1, "min": 1.0, "max": 10.0, "int": True}
    assert S.w_value(b, 2) == 3 and S.w_value(b, None) == 1 and S.w_value(b, 100) == 10
    assert S.node_casting("active", 3) == 1 and S.node_casting("shoot", 0) == 0 and S.node_casting("charge", 0) == 1 and S.node_casting("charge", 1) == 0
    assert S.fan_index("charge") == 1 and S.fan_index("shoot") == 0
    assert S.burst_cd(0.08) == (8, 200) and S.burst_cd(0.05) == (5, 125)       # 原版 1002 的两个槽
    assert len(S.TRIGGERS) == 17 and "TRIGGER_ALLBULLET" not in S.TRIGGERS
    assert all(t in S.TRIGGERS for ts in S.KIND_TRIGGERS.values() for t in ts)
    assert S.visual_ok("mod:assets/a.bundle#orb") and not S.visual_ok("mod:../a.bundle#orb") and not S.visual_ok("gfmod:cube")


def test_drop_default(tmp_path):
    ds = {d["sid"]: d for d in read_declarations(w(tmp_path, SHOT + '''

@weapon(sid=1953, template=1002, name="b", fire={0: {"skill": 9862, "trigger": "TRIGGER_AUTO"}}, stats={"Att": 1, "AttSpeed": 1}, drop=True)
class B:
    pass
'''))if d["kind"] == "weapon"}
    assert ds[1951]["drop"] is False and ds[1953]["drop"] is True        # 声明 drop=True 才进掉落池
