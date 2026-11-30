from gfassets import uisprites


def test_runtime_path_uses_atlas_case():
    assert uisprites.runtime_path("res/atlas/common/common", "Common") == "Res/Atlas/Common/Common"
    assert uisprites.runtime_path("res/atlas/bluenum/bluenum_json", "bluenum_json") == "Res/Atlas/bluenum/bluenum_json"


def test_atlas_bundles_skips_emoji_and_arttext():
    class Ix:
        bundles = {"a": {"container": ["res/atlas/common/common"]}, "b": {"container": ["res/atlas/emoji/x"]},
                   "c": {"container": ["res/atlas/arttext/arttext_cn/y"]}, "d": {"container": ["res/ui/war/z"]}}
    assert uisprites.atlas_bundles(Ix()) == {"a": "res/atlas/common/common"}


def test_preview_html(tmp_path):
    doc = {"atlases": {"common": "Res/Atlas/Common/Common"},
           "sprites": {"btn": [{"atlas": "common", "w": 10, "h": 5, "border": [1, 1, 1, 1]}]}}
    p = uisprites.write_preview_html(doc, str(tmp_path))
    s = open(p, encoding="utf-8").read()
    assert "common/btn.png" in s and "slice" in s
