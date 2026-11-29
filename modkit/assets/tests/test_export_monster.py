import json
import os

import pytest

from gfassets import export_monster, export_weapon, index, paths


class FakeIdx:
    def __init__(self, keys):
        self.path_to_bundle = {k: "data1" for k in keys}


COMMON = "res/characters/monsters/common/"


def test_find_dir_by_model_number():
    idx = FakeIdx([COMMON + "2101/2101", COMMON + "2101/2101_model", COMMON + "2101/2117", COMMON + "2102/2102",
                   "res/characters/weapons/2101/2101", "res/characters/pet/common/2101/2101"])
    assert export_monster.find_dir(idx, "2101") == COMMON + "2101"
    assert export_monster.find_dir(FakeIdx(["res/characters/monsters/elite/3087/3087"]), "3087") == "res/characters/monsters/elite/3087"


def test_find_dir_unknown_or_ambiguous():
    with pytest.raises(SystemExit, match="没有怪物模型 9999"):
        export_monster.find_dir(FakeIdx([COMMON + "2101/2101"]), "9999")
    with pytest.raises(SystemExit, match="多个类别"):
        export_monster.find_dir(FakeIdx([COMMON + "2101/2101", "res/characters/monsters/elite/2101/2101"]), "2101")
    # 目录里有别的模型号的预制体（2117 放在 2101 目录里）不算它自己的
    with pytest.raises(SystemExit):
        export_monster.find_dir(FakeIdx([COMMON + "2101/2117"]), "2117")


def test_want_prefab_matches_own_prefabs_only():
    ex = export_monster.Exporter.__new__(export_monster.Exporter)
    ex.model = "2101"
    for n in ("2101", "2101_model", "2101_ragdoll", "2101_slay_ragdoll", "2101_unbalance_ragdoll"):
        assert ex.want_prefab(COMMON + "2101/" + n), n
    for n in ("2117", "2119", "21011", "210"):
        assert not ex.want_prefab(COMMON + "2101/" + n), n


def test_monster_exporter_has_no_locators_and_weapon_has():
    assert export_monster.Exporter.LOCATORS is False and export_weapon.Exporter.LOCATORS is True
    assert export_weapon.Exporter.export_icon is not export_monster.Exporter.export_icon


@pytest.mark.skipif(not os.path.isdir(paths.DEFAULT_BUNDLES) or not os.path.exists(paths.INDEX_PATH), reason="没有游戏资源或索引")
def test_real_export_monster_2101(tmp_path):
    idx = index.Index.load()
    ex = export_monster.Exporter("2101", str(tmp_path / "m"), idx, paths.CACHE_DIR)
    man = ex.run()
    out = tmp_path / "m"
    assert {p["name"] for p in man["prefabs"]} == {"2101", "2101_model", "2101_Ragdoll", "2101_Slay_Ragdoll", "2101_Unbalance_Ragdoll"}
    assert man["problems"] == [] and man["icon"] is None
    model = json.load(open(out / "model.json"))
    assert model["motion"] == 2101 and model["icon"] is None and "locators" not in model
    assert "_MainTex" in model["materials"]["2101"]["textures"] and "2101_die" in model["materials"]
    assert "monster_body_2002_11" in model["meshes"] and model["meshes"]["monster_body_2002_11"].endswith(".glb")
    assert (out / "reference" / "prefabs" / "2101_Ragdoll.json").exists()
