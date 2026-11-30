import json
import os
import sys

import pytest

from gfmod_sdk.build import build
from gfmod_sdk.extract import DeclarationError, read_declarations
from helpers import fake_compile, make_mod

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..", "maps")))
from gfmaps import flspack  # noqa: E402
from gfmaps.build_map import room  # noqa: E402

STAGE = '''from gfmod import game_map, level

game_map(id=8000101, dir="maps/room")
level(id=8100102, map=8000101, rooms=[(1, "levels/room.json")], layer=1, slot=1, weight=500, like=1101177)
'''


def map_json(**over):
    boxes = room([0, 0, 14.4, 14.4]) + [{"name": "c", "kind": "cover", "center": [7.2, 1, 7.2], "size": [2, 2, 2]}]
    d = {"format": 1, "name": {"SimpleCN": "房间"}, "like": 1230111, "areas": [1, 99],
         "walkable": [{"area": 1, "rect": [0, 0, 14.4, 14.4]}], "boxes": boxes}
    d.update(over)
    return json.dumps(d)


def line(**over):
    d = {"area": 1, "bornpos": [{"Pos": [2, 0, 2], "Facing": [0, 0, 1], "SID": 1001}],
         "monsterspawn": [{"Index": 1, "SpawnPos": [[11, 0, 11]]}], "SpawnRule": [],
         "scenenpc": {"npc": [], "transfer": [{"Pos": [11, 0, 2], "SID": 1001}]}}
    d.update(over)
    return json.dumps(d)


def files(**over):
    f = {"logic/stages.py": STAGE, "maps/room/map.json": map_json(), "levels/room.json": line(),
         "maps/room/client/scene.bundle": "UnityFS-scene", "maps/room/client/assets.bundle": "UnityFS-assets"}
    f.update(over)
    return {k: v for k, v in f.items() if v is not None}


def do_build(tmp_path, f):
    out = tmp_path / "o"
    s = make_mod(tmp_path / "s", files=f)
    build(str(s), str(out), fake_compile)
    return out / "example_gun", json.loads((out / "example_gun/client.json").read_text(encoding="utf-8"))


def err(tmp_path, f):
    with pytest.raises(DeclarationError) as e:
        do_build(tmp_path, f)
    return str(e.value)


def test_extract_game_map(tmp_path):
    p = tmp_path / "a.py"
    p.write_text(STAGE, encoding="utf-8")
    d = [x for x in read_declarations(str(p)) if x["kind"] == "game_map"]
    assert d == [{"kind": "game_map", "sid": 8000101, "dir": "maps/room", "lineno": 3}]


def test_build_products(tmp_path):
    out, client = do_build(tmp_path, files())
    base = out / "maps/8000101"
    man = json.loads((base / "map.json").read_text(encoding="utf-8"))
    assert man["id"] == 8000101 and man["areas"] == [1, 99] and man["like"] == 1230111
    assert man["entries"] == ["8000101.map3dnavmesh", "8000101.pxsc", "8000101.hidepos"] or sorted(man["entries"]) == [
        "8000101.hidepos", "8000101.map3dnavmesh", "8000101.pxsc"]
    packs = [p for p in os.listdir(base) if p.endswith(".fls")]
    assert packs == [man["pack"] + ".fls"] and man["pack"].startswith("logic.") and len(man["pack"]) == len("logic.") + 8
    inner = flspack.unpack((base / packs[0]).read_bytes(), man["entries"])
    assert sorted(inner) == sorted(man["entries"]) and all(inner[n] for n in inner)
    assert json.loads((base / "mapinfo.json").read_text(encoding="utf-8"))["newconfig"] == 1
    scene = (base / "scene.bundle").read_bytes()
    assert scene[:9] == bytes.fromhex("7c6d7972277a73783f") and scene[50:] == b"UnityFS-scene" and len(scene) == 50 + 13
    assert (base / "assets.bundle").read_bytes() == b"UnityFS-assets"
    m = client["maps"]
    assert m == [{"id": 8000101, "like": 1230111, "name": {"SimpleCN": "房间"}, "areas": [1, 99],
                  "scene": "maps/8000101/scene.bundle", "assets": "maps/8000101/assets.bundle",
                  "prefabs": ["Res/ArtMapRootPrefab/8000101/Area1", "Res/ArtMapRootPrefab/8000101/Area99",
                              "Res/MapRootPrefab/8000101/AirWall/AirWall", "Res/SceneEffects/8000101/EffectRoot"]}]
    assert client["levels"][0]["like"] == 1101177


def test_pack_name_follows_content(tmp_path):
    a, _ = do_build(tmp_path / "a", files())
    b, _ = do_build(tmp_path / "b", files())
    c, _ = do_build(tmp_path / "c", files(**{"maps/room/map.json": map_json(boxes=room([0, 0, 14.4, 14.4]))}))
    pn = lambda o: json.loads((o / "maps/8000101/map.json").read_text(encoding="utf-8"))["pack"]
    assert pn(a) == pn(b) and pn(a) != pn(c)


def test_user_mapinfo_wins(tmp_path):
    out, _ = do_build(tmp_path, files(**{"maps/room/mapinfo.json": json.dumps({"newconfig": 1, "marker": 7})}))
    assert json.loads((out / "maps/8000101/mapinfo.json").read_text(encoding="utf-8"))["marker"] == 7


def test_errors(tmp_path):
    assert "超出" in err(tmp_path / "1", files(**{"logic/stages.py": STAGE.replace("8000101", "9100101")}))
    assert "缺少客户端场景包" in err(tmp_path / "2", files(**{"maps/room/client/scene.bundle": None}))
    assert "缺少客户端资源包" in err(tmp_path / "3", files(**{"maps/room/client/assets.bundle": None}))
    assert "UnityFS" in err(tmp_path / "4", files(**{"maps/room/client/assets.bundle": "junk"}))
    assert "like" in err(tmp_path / "5", files(**{"maps/room/map.json": json.dumps({**json.loads(map_json()), "like": None})}))
    assert "like" in err(tmp_path / "6", files(**{"logic/stages.py": STAGE.replace(", like=1101177", "")}))
    assert "不是地图 8000101 的区域" in err(tmp_path / "7", files(**{"logic/stages.py": STAGE.replace("(1, ", "(5, "),
                                                                       "levels/room.json": line(area=5)}))
    assert "重复" in err(tmp_path / "8", files(**{"logic/stages.py": STAGE + 'game_map(id=8000101, dir="maps/room")\n'}))
    assert "不存在" in err(tmp_path / "9", files(**{"maps/room/map.json": None}) | {"logic/stages.py": STAGE.replace("maps/room", "maps/none")})
    assert "不能超出" in err(tmp_path / "10", files(**{"logic/stages.py": STAGE.replace("maps/room", "../x")}))


def test_line_points_must_be_walkable(tmp_path):
    msg = err(tmp_path / "1", files(**{"levels/room.json": line(bornpos=[{"Pos": [0.2, 0, 0.2], "SID": 1001}])}))
    assert "bornpos[0]" in msg and "不在可行走区域" in msg
    msg = err(tmp_path / "2", files(**{"levels/room.json": line(monsterspawn=[{"Index": 1, "SpawnPos": [[7.2, 0, 7.2]]}])}))     # 掩体里
    assert "SpawnPos[0]" in msg
    msg = err(tmp_path / "3", files(**{"levels/room.json": line(scenenpc={"npc": [], "transfer": [{"Pos": [11, 5, 2], "SID": 1001}]})}))
    assert "高度" in msg


def test_no_maps_keeps_client_json_unchanged(tmp_path):
    out, client = do_build(tmp_path, {"logic/guns.py": "from gfmod import weapon\n"})
    assert "maps" not in client


def test_visuals_and_materials_keys_are_accepted(tmp_path):
    """视觉网格与材质（只给客户端 Unity 工具用）不影响逻辑层产物；碰撞体可以 render:false。"""
    boxes = json.loads(map_json())["boxes"]
    for b in boxes:
        b["render"] = False
    extra = {"boxes": boxes, "visuals": [{"name": "v", "area": 1, "file": "visual/v.gfvm", "shadows": False}],
             "materials": {"m": {"texture": "textures/m.jpg"}, "water": {"color": [0.1, 0.3, 0.3, 1.0]}}}
    a, _ = do_build(tmp_path / "a", files(**{"maps/room/map.json": map_json(**extra)}))
    b_, _ = do_build(tmp_path / "b", files())
    pn = lambda o: json.loads((o / "maps/8000101/map.json").read_text(encoding="utf-8"))["pack"]
    assert pn(a) == pn(b_)                  # render / visuals / materials 不进逻辑层，包指纹相同


def test_bounds_key_is_accepted_and_changes_the_safe_box(tmp_path):
    """map.json 的 bounds（逻辑层安全盒的余量，docs/map_format.md）经 gfmod build 生效：以前 SDK 的键白名单漏了它，整张图被拒。"""
    from gfmaps.build_map import MAP_KEYS
    assert "bounds" in MAP_KEYS
    a, _ = do_build(tmp_path / "a", files(**{"maps/room/map.json": map_json(bounds={"top_margin": 50})}))
    b_, _ = do_build(tmp_path / "b", files())
    pn = lambda o: json.loads((o / "maps/8000101/map.json").read_text(encoding="utf-8"))["pack"]
    assert pn(a) != pn(b_)                  # 盒顶写进 pxsc，逻辑层包随之变化
    assert "bounds" in err(tmp_path / "c", files(**{"maps/room/map.json": map_json(bounds={"top_margin": 5, "top": 40})}))


def test_unknown_map_key_is_rejected(tmp_path):
    assert "不认识的键: boundz" in err(tmp_path, files(**{"maps/room/map.json": map_json(boundz={})}))
