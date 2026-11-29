# 形态准星：@mode(crosshair={...}) 的校验、缺省值补齐与 client.json 输出（加载器按同一份缺省值与范围解析，见 loader/CrosshairModel.cs）。
import pytest

from gfmod_sdk.extract import read_declarations
from test_skill import MODE_SRC, build_mod, err, w

SRC = MODE_SRC.replace('show={"enter": [{"do": "weapon_down"}]})',
                       'show={"enter": [{"do": "weapon_down"}]}, crosshair={"style": "ring", "skill": 9081, "segments": "charges", "size": 24})')


def test_crosshair_defaults_and_client_json(tmp_path):
    assert SRC != MODE_SRC
    m = [d for d in read_declarations(w(tmp_path, SRC)) if d["kind"] == "mode"][0]
    assert m["crosshair"] == {"style": "ring", "skill": 9081, "segments": "charges", "size": 24.0, "thickness": 2.0, "gap": 8.0, "dot": 3.0,
                              "outline": 1.0, "spread": 5.0, "recover": 0.15, "hit": True, "empty": "both", "color": "auto", "hit_color": "auto",
                              "empty_color": "#FFFFFF38", "outline_color": "#000000A0", "warn_color": "#FF5040"}
    c = build_mod(tmp_path / "b", {"logic/m.py": SRC})
    assert c["modes"][0]["crosshair"] == m["crosshair"]


def test_mode_without_crosshair_keeps_client_json(tmp_path):
    c = build_mod(tmp_path / "b", {"logic/m.py": MODE_SRC})
    assert "crosshair" not in c["modes"][0]


def test_fixed_segments_and_colors(tmp_path):
    src = SRC.replace('"segments": "charges"', '"segments": 3, "color": "#FFF0C0", "hit": False, "empty": "shake"')
    m = [d for d in read_declarations(w(tmp_path, src)) if d["kind"] == "mode"][0]
    assert m["crosshair"]["segments"] == 3 and m["crosshair"]["color"] == "#FFF0C0" and m["crosshair"]["hit"] is False and m["crosshair"]["empty"] == "shake"


@pytest.mark.parametrize("old,new,msg", [
    ('crosshair={"style": "ring", "skill": 9081, "segments": "charges", "size": 24}', 'crosshair="ring"', "必须是字典"),
    ('"style": "ring"', '"style": "cross"', "style"),
    ('"ring", "skill": 9081', '"ring", "skill": 9090', "keys 里绑定的技能"),
    ('"ring", "skill": 9081', '"ring", "skill": "9081"', "keys 里绑定的技能"),
    ('"segments": "charges"', '"segments": 0', "segments"),
    ('"segments": "charges"', '"segments": 13', "segments"),
    ('"segments": "charges"', '"segments": "ammo"', "segments"),
    ('"size": 24', '"size": 200', "size"),
    ('"size": 24', '"size": True', "size"),
    ('"size": 24', '"gap": "wide"', "gap"),
    ('"size": 24', '"hit": 1', "hit"),
    ('"size": 24', '"empty": "boom"', "empty"),
    ('"size": 24', '"color": "yellow"', "color"),
    ('"size": 24', '"warn_color": "auto"', "warn_color"),
    ('"size": 24', '"glow": 1', "没有参数"),
])
def test_crosshair_bad(tmp_path, old, new, msg):
    assert old in SRC
    assert msg in err(tmp_path, SRC.replace(old, new))
