"""C# 插件的混淆检测（gfmod_sdk/obfuscation.py + data/csharp_obfuscation_rules.json）：正常程序集不误报，混淆特征必须命中；
gfmod pack 拒绝、gfmod build 只警告、gfmod csharp-check --obfuscation。夹具：loader.tests/plugins/GFModTestObfuscated（混淆器标记特性 + calli），
以及对正常程序集打补丁得到的（名字换成不可打印字符、多出的元数据流）。"""
import glob
import json
import os
import shutil

import pytest

from gfmod_sdk import build as B
from gfmod_sdk import cli, market, obfuscation
from gfmod_sdk.dotnet_meta import Metadata
from gfmod_sdk.errors import BuildError

from helpers import fake_compile

MODKIT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def dll(pattern):
    hits = glob.glob(os.path.join(MODKIT, pattern))
    if not hits:
        pytest.skip("没有 %s（先跑 loader.tests 构建测试插件，或 dotnet build examples/example_csharp/plugin）" % pattern)
    return max(hits, key=os.path.getmtime)


def clean_dll():
    hits = glob.glob(os.path.join(MODKIT, "examples", "example_csharp", "csharp", "ExampleCsharp.dll"))
    return hits[0] if hits else dll("loader.tests/plugins/GFModTestPlugin/bin/*/GFModTestPlugin.dll")


def ids(path):
    return sorted(r for r, _, _ in obfuscation.check(path))


def patch_strings(src, dst, replace):
    """把 #Strings 堆里的名字原地换成等长的另一串（只改堆内，不动别处）。"""
    data = bytearray(open(src, "rb").read())
    start, size = Metadata(bytes(data)).streams["#Strings"]
    for old, new in replace.items():
        assert len(old) == len(new)
        i = bytes(data[start:start + size]).find(b"\0" + old + b"\0")
        assert i >= 0, old
        data[start + i + 1:start + i + 1 + len(old)] = new
    open(dst, "wb").write(bytes(data))


def test_clean_assemblies_pass():
    assert ids(clean_dll()) == []
    for d in glob.glob(os.path.join(MODKIT, "loader", "out", "plugins", "GFMod.Loader", "*.dll")) + glob.glob(os.path.join(MODKIT, "dev", "interop", "*.dll"))[:20]:
        assert ids(d) == [], d


def test_fixture_with_marker_and_calli_is_rejected():
    d = dll("loader.tests/plugins/GFModTestObfuscated/bin/*/GFModTestObfuscated.dll")
    assert ids(d) == ["calli", "obfuscator-marker"]


def test_unprintable_names_rule(tmp_path):
    src = dll("loader.tests/plugins/GFModTestPlugin/bin/*/GFModTestPlugin.dll")
    out = str(tmp_path / "Unprintable.dll")
    patch_strings(src, out, {b"PatchOk": b"P\x01t\x02h\x03k", b"PatchFail": b"P\xe2\x80\x8bhF\x01il", b"Hello": b"H\x01\x01lo"})
    assert "unprintable-names" in ids(out)


def test_extra_stream_is_metadata_anomaly(tmp_path):
    src = clean_dll()
    data = open(src, "rb").read()
    assert data.count(b"#GUID\0") == 1
    out = tmp_path / "Streams.dll"
    out.write_bytes(data.replace(b"#GUID\0", b"#GXID\0"))
    assert ids(str(out)) == ["metadata-anomaly"]


def test_rules_are_data():
    with open(obfuscation.RULES_PATH, encoding="utf-8") as f:
        doc = json.load(f)
    rids = [r["id"] for r in doc["rules"]]
    assert rids == ["obfuscator-marker", "unprintable-names", "random-long-names", "module-methods", "metadata-anomaly", "encrypted-strings", "calli"]
    assert all(r["desc"] for r in doc["rules"]) and doc["version"] >= 1


def _built(tmp_path, dll_path, name):
    d = tmp_path / "built" / "cs_obf"
    (d / "logic").mkdir(parents=True)
    (d / "csharp").mkdir()
    shutil.copyfile(dll_path, str(d / "csharp" / (name + ".dll")))
    (d / "mod.json").write_text(json.dumps({"id": "cs_obf", "version": "1.0.0", "requires": [], "modules": [], "gfmod": 1,
                                            "csharp": {"assemblies": [name + ".dll"], "nodes": []}}), encoding="utf-8")
    (d / "client.json").write_text("{}", encoding="utf-8")
    (d / "logic" / "m.pyc").write_bytes(b"\0")
    return d


def test_pack_rejects_obfuscated_and_accepts_clean(tmp_path):
    bad = dll("loader.tests/plugins/GFModTestObfuscated/bin/*/GFModTestObfuscated.dll")
    with pytest.raises(BuildError, match=r"GFModTestObfuscated\.dll.*obfuscator-marker"):
        market.pack(str(_built(tmp_path / "a", bad, "GFModTestObfuscated")), str(tmp_path / "m1"))
    good = clean_dll()
    _, v = market.pack(str(_built(tmp_path / "b", good, os.path.basename(good)[:-4])), str(tmp_path / "m2"))
    assert v["has_csharp"] is True


def test_build_only_warns(tmp_path, capsys):
    bad = dll("loader.tests/plugins/GFModTestObfuscated/bin/*/GFModTestObfuscated.dll")
    src = tmp_path / "src"
    (src / "logic").mkdir(parents=True)
    (src / "csharp").mkdir()
    shutil.copyfile(bad, str(src / "csharp" / "GFModTestObfuscated.dll"))
    (src / "mod.json").write_text(json.dumps({"id": "cs_obf", "version": "1.0.0", "csharp": {"assemblies": ["GFModTestObfuscated.dll"]}}), encoding="utf-8")
    (src / "logic" / "a.py").write_text("X = 1\n", encoding="utf-8")
    B.build(str(src), str(tmp_path / "out"), compile_file=fake_compile, hero_check=None, shader_check=None)
    assert (tmp_path / "out" / "cs_obf" / "csharp" / "GFModTestObfuscated.dll").is_file()
    assert "疑似混淆" in capsys.readouterr().err


def test_cli_obfuscation_check(capsys):
    bad = dll("loader.tests/plugins/GFModTestObfuscated/bin/*/GFModTestObfuscated.dll")
    assert cli.main(["csharp-check", "--obfuscation", bad]) == 1
    assert "obfuscator-marker" in capsys.readouterr().out
    assert cli.main(["csharp-check", "--obfuscation", clean_dll()]) == 0
