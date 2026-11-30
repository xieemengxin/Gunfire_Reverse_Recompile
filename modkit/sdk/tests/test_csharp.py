"""mod 的 C# 插件（docs/csharp_plugins.md）的 SDK 一侧：mod.json 的 csharp 段、程序集名与平台同名的拒绝、node.Custom 与 csharp.nodes、
构建产物带上 csharp/*.dll、市场打包（只放行 csharp/*.dll、has_csharp）、gfmod new --csharp 模板、规则常量与加载器同值。"""
import glob
import json
import os
import re
import shutil
import time
import zipfile

import pytest

from gfmod_sdk import build as B
from gfmod_sdk import cli, csharp, market
from gfmod_sdk.errors import BuildError
from gfmod_sdk.extract import DeclarationError

from helpers import fake_compile

MODKIT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def any_plugin_dll():
    """一个真的 .NET 程序集（loader.tests 的测试插件或示例插件的构建产物）；都没有就跳过。"""
    hits = glob.glob(os.path.join(MODKIT, "loader.tests", "plugins", "GFModTestPlugin", "bin", "*", "GFModTestPlugin.dll"))
    if hits:
        return hits[0], "GFModTestPlugin"
    ex = os.path.join(MODKIT, "examples", "example_csharp", "csharp", "ExampleCsharp.dll")
    if os.path.isfile(ex):
        return ex, "ExampleCsharp"
    pytest.skip("没有已构建的插件程序集（先跑 loader.tests 或 dotnet build examples/example_csharp/plugin）")


SKILL = '''from gfmod import node, skill


@skill(sid=9872, key="Z", cooldown=3.0, name={"SimpleCN": "s"})
class S:
    class Orbit(node.Custom(%r, turns=2, speed=14.0)):
        time = 2.0
        max_hits = 4

        @classmethod
        def Hit(cls, skill):
            pass
'''


def expected_min_loader(dll_path):
    """node.Custom 的功能版本与插件引用的 GFMod.Api 版本对应的加载器版本，取较高者（都来自功能表，不写死）。"""
    from gfmod_sdk import features
    table = features.load()
    custom = [f["since"] for f in table["features"] if f.get("path") == "node.Custom" or "node.Custom" in f.get("what", "")]
    api_ver, _ = features.api_refs([dll_path])
    return features.vmax(*(custom + [table["api"][api_ver]] if api_ver else custom))


def make(tmp_path, csharp_spec="default", node_name="orbit", dll=True, extra_files=None):
    src = tmp_path / "src"
    (src / "logic").mkdir(parents=True)
    path, name = any_plugin_dll() if dll else (None, "Plug")
    meta = {"id": "cs_demo", "version": "1.0.0", "requires": []}
    if csharp_spec == "default":
        meta["csharp"] = {"assemblies": [name + ".dll"], "nodes": ["orbit"]}
    elif csharp_spec is not None:
        meta["csharp"] = csharp_spec
    (src / "mod.json").write_text(json.dumps(meta), encoding="utf-8")
    (src / "logic" / "s.py").write_text(SKILL % node_name, encoding="utf-8")
    if dll:
        (src / "csharp").mkdir()
        shutil.copyfile(path, str(src / "csharp" / (name + ".dll")))
    for rel, data in (extra_files or {}).items():
        p = src / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    return src, name


def test_build_copies_assemblies_and_writes_contract(tmp_path):
    src, name = make(tmp_path)
    B.build(str(src), str(tmp_path / "out"), compile_file=fake_compile, hero_check=None, shader_check=None)
    out = tmp_path / "out" / "cs_demo"
    assert (out / "csharp" / (name + ".dll")).read_bytes() == (src / "csharp" / (name + ".dll")).read_bytes()
    meta = json.loads((out / "mod.json").read_text(encoding="utf-8"))
    # node.Custom 需要 0.3.0 的加载器（功能表）：顶层 min_loader 与旧写法 csharp.min_loader 同值（0.2.0 的加载器只认后者）
    want = expected_min_loader(str(out / "csharp" / (name + ".dll")))
    assert meta["min_loader"] == want and meta["gfmod"] == 1
    assert meta["csharp"] == {"assemblies": [name + ".dll"], "nodes": ["orbit"], "min_loader": want}
    node = json.loads((out / "client.json").read_text(encoding="utf-8"))["skills"][0]["nodes"][0]
    assert node["kind"] == "Custom" and node["params"]["custom"] == "cs_demo:orbit" and node["args"] == {"turns": 2, "speed": 14.0}
    assert node["params"]["max_hits"] == 4 and node["params"]["time"] == 2.0 and node["params"]["per_victim"] == 1


def test_custom_name_must_be_declared(tmp_path):
    src, _ = make(tmp_path, node_name="other")
    with pytest.raises(BuildError, match="csharp.nodes"):
        B.build(str(src), str(tmp_path / "out"), compile_file=fake_compile, hero_check=None, shader_check=None)


def test_custom_needs_csharp_section(tmp_path):
    src, _ = make(tmp_path, csharp_spec=None, dll=False)
    with pytest.raises(BuildError, match="没有 csharp 段"):
        B.build(str(src), str(tmp_path / "out"), compile_file=fake_compile, hero_check=None, shader_check=None)


def test_csharp_section_rules(tmp_path):
    src, name = make(tmp_path, extra_files={"csharp/Other.pdb": b"x"})
    with pytest.raises(BuildError, match="Other.pdb"):
        csharp.check(json.loads((src / "mod.json").read_text(encoding="utf-8")), str(src))
    src2, _ = make(tmp_path / "b", csharp_spec={"assemblies": ["Missing.dll"]})
    with pytest.raises(BuildError, match="不存在"):
        csharp.check(json.loads((src2 / "mod.json").read_text(encoding="utf-8")), str(src2))
    src3, _ = make(tmp_path / "c", csharp_spec=None)
    with pytest.raises(BuildError, match="没有 csharp 段"):
        csharp.check({"id": "x"}, str(src3))
    with pytest.raises(BuildError, match="没有键"):
        csharp.check({"csharp": {"assemblies": [name + ".dll"], "extra": 1}}, str(src))
    with pytest.raises(BuildError, match="nodes"):
        csharp.check({"csharp": {"assemblies": [name + ".dll"], "nodes": ["Bad Name"]}}, str(src))


def test_rejects_platform_named_and_misnamed_assemblies(tmp_path):
    api = os.path.join(MODKIT, "loader", "out", "plugins", "GFMod.Loader", "GFMod.Api.dll")
    if not os.path.isfile(api):
        pytest.skip("没有已构建的 GFMod.Api.dll（先 modkit/loader/build.sh）")
    src = tmp_path / "m"
    (src / "csharp").mkdir(parents=True)
    shutil.copyfile(api, str(src / "csharp" / "GFMod.Api.dll"))
    with pytest.raises(BuildError, match="与平台同名"):
        csharp.check({"csharp": {"assemblies": ["GFMod.Api.dll"]}}, str(src))
    shutil.copyfile(api, str(src / "csharp" / "Renamed.dll"))
    os.remove(str(src / "csharp" / "GFMod.Api.dll"))
    with pytest.raises(BuildError, match="文件名必须与它一致"):
        csharp.check({"csharp": {"assemblies": ["Renamed.dll"]}}, str(src))
    assert csharp.reserved("BepInEx.Core") and csharp.reserved("Il2Cppmscorlib") and csharp.reserved("0harmony") and not csharp.reserved("MyModPlugin")


def test_assembly_name_reader_matches_files():
    dlls = glob.glob(os.path.join(MODKIT, "dev", "interop", "*.dll"))[:30] + glob.glob(os.path.join(MODKIT, "loader", "out", "plugins", "GFMod.Loader", "*.dll"))
    if not dlls:
        pytest.skip("没有可读的程序集")
    for d in dlls:
        assert csharp.assembly_name(d) == os.path.basename(d)[:-4]


def test_reserved_names_same_as_loader():
    with open(os.path.join(MODKIT, "loader", "CSharpPlugins.cs"), encoding="utf-8") as f:
        src = f.read()

    def arr(name):
        m = re.search(r"static readonly string\[\] %s =\s*\{(.*?)\};" % name, src, re.S)
        return tuple(re.findall(r'"([^"]+)"', m.group(1)))

    assert arr("ReservedExact") == csharp.RESERVED_EXACT and arr("ReservedPrefix") == csharp.RESERVED_PREFIX
    assert 'MinCsharpLoader = "%s"' % csharp.MIN_LOADER in src


def test_pack_allows_only_csharp_dlls(tmp_path):
    src, name = make(tmp_path)
    B.build(str(src), str(tmp_path / "out"), compile_file=fake_compile, hero_check=None, shader_check=None)
    built = tmp_path / "out" / "cs_demo"
    zpath, v = market.pack(str(built), str(tmp_path / "market"))
    with zipfile.ZipFile(zpath) as z:
        assert "cs_demo/csharp/%s.dll" % name in z.namelist()
    assert v["has_csharp"] is True and v["min_loader"] == expected_min_loader(str(built / "csharp" / (name + ".dll")))          # 与 gfmod build 写进 mod.json 的同一个值
    (built / "assets").mkdir()
    (built / "assets" / "x.dll").write_bytes(b"MZ")
    with pytest.raises(BuildError, match="x.dll"):
        market.pack(str(built), str(tmp_path / "market2"))
    assert market.csharp_dll("csharp/A.dll") and not market.csharp_dll("csharp/sub/A.dll") and not market.csharp_dll("A.dll")


def test_new_csharp_template(tmp_path):
    target = tmp_path / "mymod"
    assert cli.main(["new", "my_mod", "--dir", str(target), "--csharp"]) == 0
    meta = json.loads((target / "mod.json").read_text(encoding="utf-8"))
    assert meta["csharp"] == {"assemblies": ["MyModPlugin.dll"], "nodes": ["strike"]}       # min_loader 由 gfmod build 推算，模板不写
    proj = (target / "plugin" / "MyModPlugin.csproj").read_text(encoding="utf-8")
    assert "<OutputPath>../csharp/</OutputPath>" in proj and 'Private="false"' in proj and "--" not in proj.split("<!--", 1)[1].split("-->", 1)[0]
    cs = (target / "plugin" / "Plugin.cs").read_text(encoding="utf-8")
    assert '[GFModPlugin("my_mod", "main", "0.1.0")]' in cs and 'Register("strike"' in cs
    assert 'node.Custom("strike"' in (target / "logic" / "plugin_skill.py").read_text(encoding="utf-8")
    with pytest.raises(BuildError, match="dotnet build"):            # 还没 dotnet build：构建报错并给出提示
        B.build(str(target), str(tmp_path / "out"), compile_file=fake_compile, hero_check=None, shader_check=None)


def test_sdk_refs_collects(tmp_path):
    if not os.path.isdir(os.path.join(MODKIT, "dev", "interop")) or not os.path.isfile(os.path.join(MODKIT, "loader", "out", "plugins", "GFMod.Loader", "GFMod.Api.dll")):
        pytest.skip("没有 modkit/dev/interop 或已构建的加载器")
    n = csharp.sdk_refs(str(tmp_path / "refs"))
    assert n > 10 and (tmp_path / "refs" / "GFMod.Api.dll").is_file() and (tmp_path / "refs" / "core" / "0Harmony.dll").is_file()
    assert (tmp_path / "refs" / "interop" / "UnityEngine.CoreModule.dll").is_file() and "不要随 mod 分发" in (tmp_path / "refs" / "README.txt").read_text(encoding="utf-8")


def test_reload_request_writes_marker_and_reads_result(tmp_path):
    state = tmp_path / "BepInEx" / "gfmod"
    state.mkdir(parents=True)
    assert csharp.request_reload(str(tmp_path), ["a", "b"], timeout=0.3) is None
    assert (state / "csharp_reload").read_text(encoding="utf-8").split() == ["a", "b"]


@pytest.mark.parametrize("extra, msg", [
    ({"load_after": "a"}, "load_after 必须是 mod id 的列表"),
    ({"conflicts": ["Bad-Id"]}, "conflicts 必须是 mod id 的列表"),
    ({"load_before": ["cs_demo"]}, "不能写自己"),
    ({"requires": ["x"], "conflicts": ["x"]}, "同时写在 conflicts"),
    ({"load_after": ["y"], "load_before": ["y"]}, "同时写在 load_after 与 load_before"),
])
def test_order_and_conflict_fields_validated(tmp_path, extra, msg):
    src = tmp_path / "src"
    (src / "logic").mkdir(parents=True)
    (src / "mod.json").write_text(json.dumps(dict({"id": "cs_demo", "version": "1.0.0"}, **extra)), encoding="utf-8")
    with pytest.raises(BuildError, match=msg):
        B.load_mod_json(str(src))


def test_order_fields_pass_through_and_pack_conflicts(tmp_path):
    src = tmp_path / "src"
    (src / "logic").mkdir(parents=True)
    (src / "mod.json").write_text(json.dumps({"id": "cs_demo", "version": "1.0.0", "load_after": ["a"], "load_before": ["b"], "conflicts": ["c"]}), encoding="utf-8")
    (src / "logic" / "x.py").write_text("X = 1\n", encoding="utf-8")
    B.build(str(src), str(tmp_path / "out"), compile_file=fake_compile, hero_check=None, shader_check=None)
    meta = json.loads((tmp_path / "out" / "cs_demo" / "mod.json").read_text(encoding="utf-8"))
    assert meta["load_after"] == ["a"] and meta["load_before"] == ["b"] and meta["conflicts"] == ["c"]
    _, v = market.pack(str(tmp_path / "out" / "cs_demo"), str(tmp_path / "market"))
    assert v["conflicts"] == ["c"] and v["has_csharp"] is False


def test_skill_templates_match_generator():
    d = os.path.join(MODKIT, "skills", "gfmod-csharp", "templates")
    with open(os.path.join(d, "Plugin.cs"), encoding="utf-8") as f:
        assert f.read() == csharp.PLUGIN_CS % {"id": "mymod", "asm": "MymodPlugin", "node": "strike"}
    with open(os.path.join(d, "MymodPlugin.csproj"), encoding="utf-8") as f:
        assert f.read() == csharp.CSPROJ % {"id": "mymod", "asm": "MymodPlugin"}
    with open(os.path.join(d, "plugin_skill.py"), encoding="utf-8") as f:
        assert f.read() == csharp.SKILL_PY % {"node": "strike"}


def test_custom_node_declaration_errors(tmp_path):
    from gfmod_sdk.extract import read_declarations
    p = tmp_path / "x.py"
    p.write_text('from gfmod import node, skill\n@skill(sid=9873, key="Z", cooldown=1.0, name={"SimpleCN": "s"})\nclass S:\n    class A(node.Custom):\n        time = 1.0\n', encoding="utf-8")
    with pytest.raises(DeclarationError, match="node.Custom"):
        read_declarations(str(p))
    p.write_text('from gfmod import node, skill\n@skill(sid=9873, key="Z", cooldown=1.0, name={"SimpleCN": "s"})\nclass S:\n    class A(node.Custom("Bad")):\n        time = 1.0\n', encoding="utf-8")
    with pytest.raises(DeclarationError, match="名字"):
        read_declarations(str(p))
    p.write_text('from gfmod import node, skill\n@skill(sid=9873, key="Z", cooldown=1.0, name={"SimpleCN": "s"})\nclass S:\n    class A(node.Timer):\n        time = 1.0\n        def CustomEvent(cls, skill, data):\n            pass\n', encoding="utf-8")
    with pytest.raises(DeclarationError, match="CustomEvent"):
        read_declarations(str(p))


def test_build_warns_when_dll_older_than_plugin_sources(tmp_path, capsys):
    src, name = make(tmp_path, extra_files={"plugin/Plug.cs": b"class A {}", "plugin/Plug.csproj": b"<Project/>", "plugin/obj/x.cs": b"//"})
    dll = src / "csharp" / (name + ".dll")
    now = time.time()
    os.utime(str(src / "plugin" / "Plug.cs"), (now, now))
    os.utime(str(src / "plugin" / "Plug.csproj"), (now - 100, now - 100))
    os.utime(str(src / "plugin" / "obj" / "x.cs"), (now - 200, now - 200))
    os.utime(str(dll), (now - 50, now - 50))
    assert csharp.stale_assemblies(str(src), [name + ".dll"]) == [(name + ".dll", "plugin/Plug.cs")]
    B.build(str(src), str(tmp_path / "out"), compile_file=fake_compile, hero_check=None, shader_check=None)
    err = capsys.readouterr().err
    assert "比插件工程源码旧" in err and "plugin/Plug.cs" in err
    os.utime(str(dll), (now + 10, now + 10))           # 重新编过：不再警告；obj/ 里的生成文件不算源码
    os.utime(str(src / "plugin" / "obj" / "x.cs"), (now + 100, now + 100))
    assert csharp.stale_assemblies(str(src), [name + ".dll"]) == []
