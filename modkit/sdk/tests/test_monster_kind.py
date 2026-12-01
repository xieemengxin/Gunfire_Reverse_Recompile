"""怪物的种类规则（gfmod_sdk/monsterkind.py = 运行时 gfmod/_monsterkind.py）：档位、按档位自动登记的规则、作者声明的破绽；
构建期校验与 client.json 的 data_sid / tier / flaw（加载器 0.10.0）。运行时的登记见 runtime/tests/test_monster_kind.py。"""
import filecmp
import json
import os

import pytest

from gfmod_sdk import features
from gfmod_sdk import monsterkind as MK
from gfmod_sdk import spec_export
from gfmod_sdk.build import build
from gfmod_sdk.extract import DeclarationError
from helpers import fake_compile, make_mod

MODKIT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

AI = "    class AI(ai.Brain):\n        moves = [ai.use(21011)]\n"


def src(kw, skeleton=True):
    if skeleton:
        return "from gfmod import ai, monster\n@monster(sid=40031, skeleton=21013%s)\nclass A:\n%s" % (kw, AI)
    return "from gfmod import monster\n@monster(sid=40011, base=21013%s)\nclass A: pass\n" % kw


def build_src(tmp_path, code, name="o"):
    d = make_mod(tmp_path / ("src_" + name), "kmod", {"logic/m.py": code})
    build(str(d), str(tmp_path / name), compile_file=fake_compile, hero_check=None, shader_check=None)
    out = tmp_path / name / "kmod"
    return json.loads((out / "client.json").read_text(encoding="utf-8")), json.loads((out / "mod.json").read_text(encoding="utf-8"))


def build_err(tmp_path, code):
    with pytest.raises(DeclarationError) as e:
        build_src(tmp_path, code, "e")
    return e.value.message


def test_runtime_copy_is_identical():
    assert filecmp.cmp(os.path.join(MODKIT, "sdk", "gfmod_sdk", "monsterkind.py"), os.path.join(MODKIT, "runtime", "gfmod", "_monsterkind.py"), shallow=False)


def test_tables_are_complete():
    params = [k for k, _, _ in MK.FLAW_PARAMS]
    assert len(params) == 13 and MK.FLAW_KEYS == tuple(params) + ("range",) + MK.FLAW_FLAGS
    assert set(MK.TIERS) == set(MK.ATTR_CLASS) == set(MK.FLAW_DEFAULTS) == set(MK.FLAW_REQUIRED)
    for tier in MK.TIERS:
        # 每个档位：必填之外的每一项都有缺省，必填的没有缺省（原版没有能代表多数的值 / 是公式）
        assert set(MK.FLAW_DEFAULTS[tier]) | set(MK.FLAW_REQUIRED[tier]) == set(MK.FLAW_KEYS), tier
        assert not set(MK.FLAW_DEFAULTS[tier]) & set(MK.FLAW_REQUIRED[tier]), tier
    # 游戏常量名与 cl_commondefines/cd_other.py:262-277 的名字对得上（运行时按名字取值）
    assert all(c.startswith("FLAW_") for _, c, _ in MK.FLAW_PARAMS)


def test_tier_of_follows_the_game_bits():
    boss, elite, normal = 0x8000000 | 16384, 0x8000000 | 8192, 0x8000000 | 4096
    assert MK.tier_of(boss | 13, boss, elite) == "boss" and MK.tier_of(elite | 6, boss, elite) == "elite" and MK.tier_of(normal | 3, boss, elite) == "normal"


def test_resolve_tier():
    assert MK.resolve_tier("m", None, None) is None
    assert MK.resolve_tier("m", "boss", None) == "boss" and MK.resolve_tier("m", None, True) == "elite" and MK.resolve_tier("m", None, False) == "normal"
    for tier, elite, msg in (("super", None, "tier 必须是"), ("elite", True, "只写一个"), (None, 1, "elite 必须是")):
        with pytest.raises(MK.KindError, match=msg):
            MK.resolve_tier("m", tier, elite)


def test_resolve_flaw_defaults_and_client_part():
    assert MK.resolve_flaw("m", None, "normal") is None and MK.client_flaw(None) is None
    f = MK.resolve_flaw("m", {"size": 120, "unbalance_prob": 3000}, "normal")
    assert f["range"] == 45 and f["weakness"] and not f["share"] and not f["execute_immune"]
    assert f["params"]["kill_line"] == 3000 and f["params"]["max_kill_line"] == 10000 and f["params"]["unbalance_kill_line"] == 10000
    e = MK.resolve_flaw("m", {"size": 120, "unbalance_prob": 3000, "unbalance_kill_line": 1500, "execute_immune": True}, "elite")
    assert e["range"] == MK.RANGE_ALL and e["params"]["kill_line"] == 750 and e["params"]["max_kill_line"] == 5000
    assert MK.client_flaw(e) == {"max_kill_line": 5000, "execute_immune": True}
    b = MK.resolve_flaw("m", {"size": 600, "unbalance_prob": 1000, "unbalance_kill_line": 1000, "range": "all"}, "boss")
    assert b["params"]["max_kill_line"] == 3333 and b["params"]["unbalance_immobilize_time"] == 150 and b["range"] == 99
    row = MK.flaw_row(MK.resolve_flaw("m", {"size": 80, "unbalance_prob": 3000, "lock_max_count": True}, "normal"), lambda c: c)
    assert row["FLAW_LOCKMAXCOUNT"] == 1 and row["FLAW_SIZE"] == 80 and len(row) == 13


# ---- 构建期 ----

def test_client_json_kind_fields(tmp_path):
    c, meta = build_src(tmp_path, src(', tier="boss", flaw={"size": 700, "unbalance_prob": 800, "unbalance_kill_line": 1000, "max_kill_line": 4000}'))
    (m,) = c["monsters"]
    assert m["data_sid"] == 40031 and m["tier"] == "boss" and m["flaw"] == {"max_kill_line": 4000, "execute_immune": False}
    assert meta["min_loader"] == "0.10.0"
    need, why, bad = features.required({}, c)
    assert need == "0.10.0" and not bad and any("monsters[].data_sid" in w for w, _ in why) and any("monsters[].flaw" in w for w, _ in why)


def test_base_variant_takes_tier_and_flaw(tmp_path):
    c, _ = build_src(tmp_path, src(', elite=True, flaw={"size": 80, "unbalance_prob": 3000, "unbalance_kill_line": 1500}', skeleton=False))
    (m,) = c["monsters"]
    assert m["data_sid"] == 40011 and m["tier"] == "elite" and m["flaw"] == {"max_kill_line": 5000, "execute_immune": False}


def test_nothing_declared_means_no_flaw_and_template_tier(tmp_path):
    c, _ = build_src(tmp_path, src("", skeleton=False))
    assert c["monsters"][0]["tier"] is None and c["monsters"][0]["flaw"] is None and c["monsters"][0]["data_sid"] == 40011


@pytest.mark.parametrize("kw, msg", [
    (', tier="super"', "tier 必须是"),
    (', tier="elite", elite=True', "只写一个"),
    (', elite=2', "elite 必须是"),
    (', flaw={"size": 80, "unbalance_prob": 3000}', "要写 tier"),
    (', tier="normal", flaw={"unbalance_prob": 3000}', "缺少 size"),
    (', tier="boss", flaw={"size": 80, "unbalance_prob": 3000}', "缺少 unbalance_kill_line"),
    (', tier="normal", flaw={"size": 80, "unbalance_prob": 3000, "kill": 1}', "没有键"),
    (', tier="normal", flaw={"size": 80, "unbalance_prob": 0.3}', "整数"),
    (', tier="normal", flaw={"size": 80, "unbalance_prob": 3000, "range": "near"}', "range"),
])
def test_build_rejects(tmp_path, kw, msg):
    assert msg in build_err(tmp_path, src(kw))


def test_feature_table_and_spec_know_the_tiers():
    t = features.load()
    known = [v["known"] for v in t["client"]["values"] if "monsters[].tier" in v["paths"]]
    assert known == [list(MK.TIERS)]
    spec = spec_export.load_json()["monster_kind"]
    assert spec["tiers"] == list(MK.TIERS) and spec["ratio_max"] == MK.RATIO_MAX
    since = {f["path"]: f["since"] for f in t["features"]}
    assert since["monsters[].data_sid"] == since["monsters[].tier"] == since["monsters[].flaw"] == "0.10.0"
