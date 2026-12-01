"""加载器功能表（gfmod_sdk/data/loader_features.json）：版本推算、作者声明的校验、未登记字段、快照（表变了版本没变就失败）。"""
import json
import os
import re

import pytest

from gfmod_sdk import build as B
from gfmod_sdk import features, market
from gfmod_sdk.errors import BuildError
from helpers import fake_compile, make_mod

MODKIT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 功能表的快照：loader_version -> table_digest()。功能 / client.json 已知键 / 取值 / 接口表任何变化都会改变摘要：
#   改了表 -> 递增 loader_version（新增接口同时递增 api_version 并登记进 api），再把新版本与新摘要加到这里（旧的保留，作为历史）。
SNAPSHOTS = {
    "0.11.0": "873b33814f8952b8fd505eabfc2f874264ce57d4d6a20d3a57ace310c096ed5f",    # 按住期间的循环声音
    "0.10.0": "7d648c7c802beae93eb9dc0715a0bd726ea01eab2589e1e3b77e02ec4ebc9537",    # 怪物自己的种类号（data_sid）、档位 tier、破绽 flaw
    "0.9.0": "f2225bee4a87a3d95b4be2a8e2b680f1151f4bf9566860725d2e5d7d2c07a160",     # 从零的怪物模型（bundle.roles：不写 motion，不借原版模板）
    "0.8.0": "83d54260da81f393c180965e847abfca9a78c7466501ca4e34d6ef77d00b59f7",     # sound 步骤的 mod 自带声音（wav / bus / space / volume / pitch）
    "0.7.0":"afbaa47103a7223614c5769af0c769950398adb72eee491ad39f48711fc4f745",     # 怪物模型自己的 body / client、monster_anim 的 layer
    "0.6.0": "2d438ffc1b1fd08834276a261b4c2fbf49ff45dc3515973b4c12eedbd5a76c5b",
    "0.5.0": "ee529ff5f9fee131ebf6578e77869b3820f4ae9d76cecc541dbd7ea666c201ae",     # 含 hand_rig（第一人称保留作者骨架），0.6.0 已移除：英雄模型只收按游戏骨架绑定的模板格式
    "0.3.0": "00634e5834c5cba0aa2f73590c87ea3146afac0fd29efd355b5b93824bd95cbd",
    "0.4.0": "ef0976e7c9288a2a80abdf1bdfe598b8706413dbfef202cefe7f8a23fb50fa8c",
}

SKILL = '''from gfmod import node, skill
@skill(9082, name="砸地", cooldown=7%s)
class Slam:
    class Hit(node.DirectPos):
        radius = 4
'''
GAUGES = ', gauges={"slam_mult": {"from": "height", "curve": [[0, 1], [5, 1.5]]}}'


def built(tmp_path, files, meta=None, name="b"):
    src = make_mod(tmp_path / ("src_" + name), "fmod", files, meta)
    B.build(str(src), str(tmp_path / ("out_" + name)), compile_file=fake_compile, hero_check=None, shader_check=None)
    return json.loads((tmp_path / ("out_" + name) / "fmod" / "mod.json").read_text(encoding="utf-8"))


def test_snapshot_bumps_with_table():
    v = features.loader_version()
    digest = features.table_digest()
    assert v in SNAPSHOTS, "功能表的 loader_version %s 没有快照：新版本把 %r: %r 加进 SNAPSHOTS" % (v, v, digest)
    assert SNAPSHOTS[v] == digest, (
        "功能表（client.json 已知键 / 取值 / features / api）变了但 loader_version 还是 %s：递增 loader_version（新增接口同时递增 api_version），"
        "登记 since，再把新版本的摘要 %s 加进 SNAPSHOTS" % (v, digest))
    # 版本号只往上走：快照里最大的版本就是当前版本
    assert max(SNAPSHOTS, key=features.version_key) == v


def test_versions_compare_by_number_segments():
    """版本按数字分段比较，不是按字符串：0.10.0 > 0.9.0（字符串比较会反过来）；加载器 MarketRules.CompareVersions 同规则（loader.tests 的 VersionTests）。"""
    k = features.version_key
    assert k("0.10.0") > k("0.9.0") > k("0.8.0") and k("0.10.0") < k("0.11.0") < k("1.0") and k("0.10") == k("0.10.0")
    assert features.vmax("0.9.0", "0.10.0") == features.vmax("0.10.0", "0.9.0") == "0.10.0"
    need, _, _ = features.required({}, {"monsters": [{"sid": 40011, "data_sid": 40011}]})
    assert need == "0.10.0"
    assert features.check_declared({"min_loader": "0.10.0"}, "0.9.0", []) == "0.10.0"
    with pytest.raises(BuildError, match="min_loader 写的是 0.9.0"):
        features.check_declared({"min_loader": "0.9.0"}, "0.10.0", [("monsters[].data_sid", "0.10.0")])


def test_table_is_consistent():
    t = features.load()
    v = t["loader_version"]
    assert re.match(r"^\d+\.\d+\.\d+$", v) and re.match(r"^\d+\.\d+$", t["api_version"]) and isinstance(t["structure"], int)
    assert t["api"][t["api_version"]] == v or features.version_key(t["api"][t["api_version"]]) <= features.version_key(v)
    assert all(features.version_key(s) <= features.version_key(v) for s in t["api"].values())
    keys = set(t["client"]["keys"])
    for f in t["features"]:
        assert features.version_key(f["since"]) <= features.version_key(v), f
        assert features.version_key(f["since"]) >= features.version_key(t["floor"]), f
        assert f["where"] in ("client", "mod", "logic", "api"), f
        if f["where"] == "client":
            parent, _, last = f["path"].rpartition(".")
            is_map, names = features._map_rule(t, parent)
            assert f["path"] in keys or (is_map and names and last in names), "功能的路径不在已知键里: %s" % f["path"]
    # 本次升版本新增的接口都登记了（GFMod.Api 1.1：Own / ObjectIdOf / OverlapObjects / LoaderVersion）
    api = {f["path"] for f in t["features"] if f["where"] == "api"}
    assert {"GFMod.Api.INodeContext::Own", "GFMod.Api.INodeContext::ObjectIdOf", "GFMod.Api.INodeContext::OverlapObjects",
            "GFMod.Api.IGFModContext::get_LoaderVersion"} <= api
    # GFMod.Api 1.2：按持有者的视野偏移与原版准星显隐
    assert {"GFMod.Api.IGFModContext::get_Camera", "GFMod.Api.ICameraControl", "GFMod.Api.IGFModContext::get_Crosshair",
            "GFMod.Api.ICrosshairControl"} <= api


def test_api_source_declares_the_registered_members():
    """GFModApi.cs 里实际有的接口成员：功能表登记的 api 成员都必须存在（写错名字就永远匹配不上）。"""
    with open(os.path.join(MODKIT, "api", "GFModApi.cs"), encoding="utf-8") as f:
        src = f.read()
    for f in features.load()["features"]:
        if f["where"] != "api":
            continue
        typ, _, member = f["path"].partition("::")
        assert re.search(r"\b(interface|class|struct)\s+%s\b" % typ.split(".")[-1], src), typ
        if member:
            assert re.search(r"\b%s\b" % member.replace("get_", ""), src), f["path"]


def test_plain_mod_needs_floor(tmp_path):
    meta = built(tmp_path, {"logic/s.py": SKILL % ""})
    assert meta["min_loader"] == features.load()["floor"] == "0.2.0" and meta["gfmod"] == features.structure() == 1


def test_gauges_need_0_3_0(tmp_path):
    meta = built(tmp_path, {"logic/s.py": SKILL % GAUGES})
    assert meta["min_loader"] == "0.3.0"
    need, reasons, bad = features.required(meta, {"skills": [{"sid": 1, "gauges": {"x": {"from": "height", "curve": [[0, 1], [1, 2]]}}}]})
    assert need == "0.3.0" and not bad and any("仪表量" in w and s == "0.3.0" for w, s in reasons)


@pytest.mark.parametrize("client,need,what", [
    ({"skills": [{"sid": 1, "aim": {"line": False}}]}, "0.3.0", "指向线"),
    ({"skills": [{"sid": 1, "nodes": [{"index": 0, "kind": "Timer", "params": {"time": 1, "mark_line": False}}]}]}, "0.3.0", "mark_line"),
    ({"skills": [{"sid": 1, "nodes": [{"index": 0, "kind": "Custom", "params": {"time": 1}}]}]}, "0.3.0", "node.Custom"),
    ({"skills": [{"sid": 1, "nodes": [{"index": 0, "kind": "Timer", "params": {"time": 1}}]}]}, "0.2.0", None),
    ({"modes": [{"id": "m", "enter": 1, "crosshair": {"style": "ring", "skill": 1}}]}, "0.2.0", None),
    ({"modes": [{"id": "m", "enter": 1, "crosshair": {"default": {"style": "ring"}, "while": {"1:aim": {"style": "value", "until": "land"}}}}]}, "0.3.0", "until"),
    ({"modes": [{"id": "m", "enter": 1, "crosshair": {"style": "pips", "skill": 1, "dot": {"size": 6.0}, "bar": {"length": 260.0}, "pips": {"shape": "slant"}}}]}, "0.4.0", "pips"),
    ({"modes": [{"id": "m", "enter": 1, "crosshair": {"default": {"style": "pips", "skill": 1, "pips": {"shape": "rect"}}, "while": {}}}]}, "0.4.0", "pips"),
    ({"heroes": [{"sid": 540, "model": {"bundles": [{"file": "a", "outline_width": 0}]}}]}, "0.3.0", "描边"),
    ({"heroes": [{"sid": 540, "model": {"bundles": [{"file": "a", "shader": "x", "materials": {"m": "x"}}]}}]}, "0.2.0", None),
    ({"heroes": [{"sid": 540, "model": {"bundles": [{"file": "a", "material_props": {"skin": {"_Color": [1, 1, 1, 1], "keywords": {"_EMISSION": True}}}}]}}]}, "0.3.0", "material_props"),
    ({"weapons": [{"sid": 1901, "template": 1002, "model": {"motion": 1002, "bundle": {"file": "w.bundle", "normalize": {"shield_off": True}}}}]}, "0.3.0", "normalize"),
    ({"monsters": [{"sid": 880001, "model": {"motion": 2101, "bundle": {"file": "m.bundle", "shader": "x"}}}]}, "0.3.0", "怪物模型包的目标 shader"),
])
def test_client_features(client, need, what):
    got, reasons, bad = features.required({}, client)
    assert not bad and got == need, (got, reasons, bad)
    if what:
        assert any(what in w for w, _ in reasons), reasons


def test_mod_json_and_logic_and_api_features(tmp_path):
    assert features.required({"conflicts": ["x"]}, {})[0] == "0.3.0"
    assert features.required({"load_after": []}, {})[0] == "0.2.0"          # 空列表不算用了
    assert features.required({"language_fallback": ["SimpleCN"]}, {})[0] == "0.3.0"
    assert features.required({}, {}, logic={"gauge"})[0] == "0.3.0"
    assert features.required({}, {}, api_ver="1.0")[0] == "0.2.0"
    assert features.required({}, {}, api_ver="1.1")[0] == "0.3.0"
    assert features.required({}, {}, api_ver="9.9")[0] == features.loader_version()      # 比表里都新的接口版本：按本 SDK 的加载器版本
    assert features.required({}, {}, api_ver="1.0", api_members={"GFMod.Api.INodeContext::Own"})[0] == "0.3.0"   # 旧接口版本编出来却用了新成员
    # 逻辑层源码里用到 gfmod.gauge（各种写法）
    for code in ("import gfmod\nx = gfmod.gauge(s, 'a')\n", "from gfmod import gauge\n", "import gfmod as g\ng.gauge(1, 2)\n"):
        p = tmp_path / "l.py"
        p.write_text(code, encoding="utf-8")
        assert "gauge" in features.logic_names([str(p)]), code
    p.write_text("from gfmod import fx\nfx.every_during(1)\n", encoding="utf-8")
    assert {"fx", "fx.every_during"} <= features.logic_names([str(p)])


def test_author_higher_is_kept(tmp_path):
    meta = built(tmp_path, {"logic/s.py": SKILL % GAUGES}, meta={"min_loader": "0.3.5"})
    assert meta["min_loader"] == "0.3.5"


def test_author_lower_is_an_error_listing_features(tmp_path):
    with pytest.raises(BuildError) as e:
        built(tmp_path, {"logic/s.py": SKILL % GAUGES}, meta={"min_loader": "0.2.0"})
    msg = str(e.value)
    assert "min_loader 写的是 0.2.0" in msg and "至少需要加载器 0.3.0" in msg and "仪表量" in msg and "skills[].gauges" in msg
    with pytest.raises(BuildError, match="点分数字版本"):
        built(tmp_path, {"logic/s.py": SKILL % ""}, meta={"min_loader": "latest"}, name="c")


def test_csharp_min_loader_lower_is_an_error(tmp_path):
    with pytest.raises(BuildError, match="csharp.min_loader 写的是 0.2.0"):
        features.check_declared({"csharp": {"min_loader": "0.2.0"}}, "0.3.0", [("node.Custom", "0.3.0")])
    assert features.check_declared({"csharp": {"min_loader": "0.4.0"}, "min_loader": "0.3.0"}, "0.3.0", []) == "0.4.0"


def test_unknown_client_field(tmp_path, monkeypatch):
    client = {"skills": [{"sid": 1, "brand_new_field": 1, "nodes": [{"index": 0, "kind": "Warp", "params": {"time": 1, "zap": 2}}]}]}
    bad = features.unknown(client)
    assert "client.json 路径 skills[].brand_new_field" in bad and any("'Warp'" in b for b in bad) and any("'zap'" in b for b in bad)
    need, _, _ = features.required({}, client)
    assert need == features.loader_version()              # 没登记的按本 SDK 对应的加载器版本（宁可要求更新的加载器）
    # 构建：严格模式（测试缺省）报错；关掉只警告
    real = B._skill_client

    def patched(d):
        row = real(d)
        row["brand_new_field"] = 1
        return row

    monkeypatch.setattr(B, "_skill_client", patched)
    with pytest.raises(BuildError, match="brand_new_field"):
        built(tmp_path, {"logic/s.py": SKILL % ""})
    monkeypatch.setenv(features.STRICT_ENV, "0")
    meta = built(tmp_path, {"logic/s.py": SKILL % ""}, name="w")
    assert meta["min_loader"] == features.loader_version()


def test_pack_uses_the_same_value(tmp_path):
    built(tmp_path, {"logic/s.py": SKILL % GAUGES})
    _, v = market.pack(str(tmp_path / "out_b" / "fmod"), str(tmp_path / "market"))
    assert v["min_loader"] == "0.3.0"
    # 旧 SDK 打的产物（没有顶层 min_loader）：按产物重新推算
    mj = tmp_path / "out_b" / "fmod" / "mod.json"
    m = json.loads(mj.read_text(encoding="utf-8"))
    del m["min_loader"]
    mj.write_text(json.dumps(m), encoding="utf-8")
    assert features.for_build_dir(str(tmp_path / "out_b" / "fmod")) == "0.3.0"


def test_loader_sources_take_the_version_from_the_table():
    """加载器 / GFMod.Api 不另写版本号：都从功能表生成（loader/GFModVersion.props）。"""
    def read(rel):
        with open(os.path.join(MODKIT, rel), encoding="utf-8") as f:
            return f.read()
    props = read("loader/GFModVersion.props")
    assert "sdk/gfmod_sdk/data/loader_features.json" in props and "loader_version" in props and "api_version" in props
    assert '<Import Project="GFModVersion.props" />' in read("loader/GFMod.Loader.csproj")
    assert "<Version>$(GFModApiVersion)</Version>" in read("api/GFMod.Api.csproj")
    cs = read("loader/CSharpPlugins.cs")
    assert "LoaderVersion = LoaderVersionInfo.Loader" in cs
    assert not re.search(r'LoaderVersion\s*=\s*"\d', cs + read("loader/Workshop.cs") + read("loader/Plugin.cs"))
    assert "public const string Version" not in read("api/GFModApi.cs")          # ApiInfo.Version 不能是会被内联的常量
