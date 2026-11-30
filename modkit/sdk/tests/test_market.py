"""gfmod pack / market-index / market-serve（市场接口约定见 docs/workshop_api.md）。"""
import hashlib
import json
import threading
import urllib.error
import urllib.request
import zipfile

import pytest

from gfmod_sdk import market
from gfmod_sdk.errors import BuildError


def make_built(tmp_path, mid="demo", version="1.0.0", client=None, extra=None, meta=None):
    d = tmp_path / ("built_%s_%s_%d" % (mid, version, len(list(tmp_path.iterdir()))))
    (d / "logic").mkdir(parents=True)
    m = {"id": mid, "name": {"SimpleCN": "演示 " + mid, "English": "Demo " + mid}, "version": version, "author": "me", "description": {"English": "short " + mid}, "requires": [], "modules": ["m"], "gfmod": 1}
    m.update(meta or {})
    (d / "mod.json").write_text(json.dumps(m), encoding="utf-8")
    (d / "client.json").write_text(json.dumps(client if client is not None else {"weapons": [{"sid": 1901, "template": 1002, "name": {"English": "g"}}], "acts": [{"id": "trial"}]}), encoding="utf-8")
    (d / "logic" / "m.pyc").write_bytes(b"\x00pyc")
    for rel, data in (extra or {}).items():
        p = d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    return d


def test_pack_layout_and_version_fields(tmp_path):
    built = make_built(tmp_path, extra={"preview.png": b"PNG"})
    out = tmp_path / "market"
    zpath, v = market.pack(built, out)
    with zipfile.ZipFile(zpath) as z:
        names = sorted(z.namelist())
    assert names == ["demo/client.json", "demo/logic/m.pyc", "demo/mod.json", "demo/preview.png"]
    assert v["size"] == len(open(zpath, "rb").read()) and v["sha256"] == hashlib.sha256(open(zpath, "rb").read()).hexdigest()
    assert v["declares"] == {"acts": ["trial"], "weapons": ["1901"]} and v["min_loader"] == "0.2.0" and v["requires"] == []
    assert len(v["fingerprint"]) == 64 and v["download"] == "files/demo/1.0.0/demo-1.0.0.zip"
    assert (out / "thumbs" / "demo.png").read_bytes() == b"PNG"
    meta = json.loads((out / "files/demo/demo.meta.json").read_text(encoding="utf-8"))
    assert meta["tags"] == ["acts", "weapons"] and meta["author"] == "me" and meta["summary"] == {"English": "short demo"}


def test_pack_is_deterministic(tmp_path):
    built = make_built(tmp_path)
    _, a = market.pack(built, tmp_path / "m1")
    _, b = market.pack(built, tmp_path / "m2")
    assert a["sha256"] == b["sha256"] and a["fingerprint"] == b["fingerprint"]


def test_pack_requires_become_objects_and_min_loader(tmp_path):
    built = make_built(tmp_path, meta={"requires": ["base_mod"], "min_loader": "0.3.0", "game_versions": ["1.0"]})
    _, v = market.pack(built, tmp_path / "m")
    assert v["requires"] == [{"id": "base_mod"}] and v["min_loader"] == "0.3.0" and v["game_versions"] == ["1.0"]


@pytest.mark.parametrize("bad", ["x.dll", "x.exe", "x.py", "x.bat", "noext"])
def test_pack_rejects_disallowed_files(tmp_path, bad):
    built = make_built(tmp_path, extra={"assets/" + bad: b"x"})
    with pytest.raises(BuildError):
        market.pack(built, tmp_path / "m")


def test_pack_needs_client_json(tmp_path):
    built = make_built(tmp_path)
    (built / "client.json").unlink()
    with pytest.raises(BuildError):
        market.pack(built, tmp_path / "m")


def test_fingerprint_excludes_optional_hero_bundles(tmp_path):
    client = {"heroes": [{"sid": 540, "model": {"bundles": [{"file": "assets/body.bundle", "optional": True}]}}]}
    a = make_built(tmp_path, mid="h", client=client, extra={"assets/body.bundle": b"a"})
    b = make_built(tmp_path, mid="h", version="1.0.0", client=client, extra={"assets/body.bundle": b"different"})
    fa = market.fingerprint(str(a), "h", "1.0.0", client)
    fb = market.fingerprint(str(b), "h", "1.0.0", client)
    assert fa == fb


def test_declares_rule_matches_loader(tmp_path):
    c = {"weapons": [{"sid": 1}, {"sid": 2}], "acts": [{"id": "x"}], "empty": [], "scalar": 3, "odd": [5, {"name": "n"}]}
    assert market.declares_of(c) == {"acts": ["x"], "weapons": ["1", "2"]}


@pytest.fixture
def served(tmp_path):
    out = tmp_path / "market"
    market.pack(make_built(tmp_path, "alpha", "1.0.0", {"weapons": [{"sid": 1901}]}, {"preview.png": b"PNG"}), out)
    market.pack(make_built(tmp_path, "alpha", "1.2.0", {"weapons": [{"sid": 1901}]}), out)
    market.pack(make_built(tmp_path, "beta", "0.5.0", {"heroes": [{"sid": 540}]}, meta={"name": "Beta 英雄", "author": "zed"}), out)
    market.build_index(str(out))
    srv = market.make_server(out, 0)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield "http://127.0.0.1:%d" % srv.server_port, out
    srv.shutdown()
    srv.server_close()


def get(url):
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            return r.status, r.read(), r.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers


def test_index_picks_newest_version_and_lists_versions(served):
    base, out = served
    code, body, _ = get(base + "/api/v1/mods/alpha")
    d = json.loads(body)
    assert code == 200 and [v["version"] for v in d["versions"]] == ["1.2.0", "1.0.0"] and d["latest"]["version"] == "1.2.0" and d["thumbnail"] == "thumbs/alpha.png"


def test_list_search_tag_sort_paging(served):
    base, _ = served
    j = lambda q: json.loads(get(base + "/api/v1/mods" + q)[1])
    assert j("")["total"] == 2
    assert [i["id"] for i in j("?q=beta")["items"]] == ["beta"]
    assert [i["id"] for i in j("?q=ZED")["items"]] == ["beta"]
    assert [i["id"] for i in j("?tag=heroes")["items"]] == ["beta"]
    assert [i["id"] for i in j("?sort=name")["items"]] == ["beta", "alpha"]      # 按 SimpleCN 名称："Beta 英雄" < "演示 alpha"
    p = j("?page=2&page_size=1&sort=name")
    assert p["total"] == 2 and p["page"] == 2 and [i["id"] for i in p["items"]] == ["alpha"]
    assert j("?q=nothing")["items"] == []


def test_tags_and_files_and_thumbs(served):
    base, out = served
    tags = json.loads(get(base + "/api/v1/tags")[1])["tags"]
    assert {"id": "heroes", "name": {"SimpleCN": "英雄", "English": "Heroes"}} in tags
    code, body, h = get(base + "/files/alpha/1.2.0/alpha-1.2.0.zip")
    assert code == 200 and h["Content-Type"] == "application/zip" and hashlib.sha256(body).hexdigest() == json.loads(get(base + "/api/v1/mods/alpha")[1])["latest"]["sha256"]
    assert get(base + "/thumbs/alpha.png")[1] == b"PNG"


def test_errors_use_error_body(served):
    base, _ = served
    for url, status, code in [("/api/v1/mods/nope", 404, "not_found"), ("/api/v1/mods?sort=bogus", 400, "bad_sort"), ("/api/v1/mods?page=x", 400, "bad_page"), ("/api/v1/zzz", 404, "not_found")]:
        s, body, _ = get(base + url)
        assert s == status and json.loads(body)["error"]["code"] == code


def test_path_traversal_is_blocked(served):
    base, out = served
    (out.parent / "secret.txt").write_text("secret")
    s, body, _ = get(base + "/files/%2e%2e/%2e%2e/secret.txt")
    assert s == 404 and b"secret" not in body


def test_only_get(served):
    base, _ = served
    req = urllib.request.Request(base + "/api/v1/mods", data=b"{}", method="POST")
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req, timeout=5)
    assert e.value.code == 405 and json.loads(e.value.read())["error"]["code"] == "method_not_allowed"


def test_server_binds_loopback_only(tmp_path):
    out = tmp_path / "m"
    market.pack(make_built(tmp_path), out)
    market.build_index(str(out))
    srv = market.make_server(out, 0)
    try:
        assert srv.server_address[0] == "127.0.0.1"
    finally:
        srv.server_close()


def test_cli_pack_and_index(tmp_path, capsys):
    from gfmod_sdk.cli import main
    built = make_built(tmp_path)
    out = tmp_path / "market"
    assert main(["pack", str(built), "-o", str(out)]) == 0
    assert (out / "index.json").exists()
    assert main(["market-index", str(out)]) == 0
    assert main(["market-serve", str(tmp_path / "empty")]) == 1
