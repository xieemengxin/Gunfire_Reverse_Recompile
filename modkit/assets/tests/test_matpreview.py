"""离线材质预览（gfassets.matpreview）：材质读取与加载器同规则、着色公式的单调性、对仓库自己的示例身体包出图。"""
import os

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("PIL")

from gfassets import matpreview, paths  # noqa: E402

BODY = os.path.join(os.path.dirname(paths.ASSETS_ROOT), "examples", "example_brawler", "assets", "pugilist", "pugilist_body_basic.bundle")


def _tree(name="body", floats=None, kws=""):
    fl = {"_Metallic": 0.0, "_Glossiness": 0.5, "_MainLightIntensity": 1.0, "_ReflectionRatio": 1.0, "_OcclusionStrength": 1.0}
    fl.update(floats or {})
    return {"m_Name": name, "m_ShaderKeywords": kws,
            "m_SavedProperties": {"m_TexEnvs": [], "m_Floats": list(fl.items()),
                                  "m_Colors": [("_Color", {"r": 0.5, "g": 0.5, "b": 0.5, "a": 1})]}}


def test_material_rules_like_loader():
    res = lambda sf, p: None
    m = matpreview.material_from_tree(res, None, _tree("Armor_Plate", {"_Metallic": 0.9, "_Glossiness": 0.95}))
    assert (m.metallic, m.smoothness) == (0.8, 0.6)                 # 没有打包贴图：按预设（名字猜 metal）
    m = matpreview.material_from_tree(res, None, _tree("x", {"_Glossiness": 0.95}), {"material_props": {"*": {"_Glossiness": 0.95}}})
    assert m.smoothness == 0.95                                     # 作者写了的不动
    m = matpreview.material_from_tree(res, None, _tree("x"))
    assert (m.main_light, m.reflection) == (0.83, 1.3)                # 英雄缺省取原版光照档位
    m = matpreview.material_from_tree(res, None, _tree("x"), owner="weapon")
    assert (m.main_light, m.reflection) == (1.0, 1.0)
    m = matpreview.material_from_tree(res, None, _tree("x"), {"normalize": {"lighting": "keep"}})
    assert (m.main_light, m.reflection) == (1.0, 1.0)
    m = matpreview.material_from_tree(res, None, _tree("x", kws="_EMISSION"))
    assert not m.emission_on                                        # 没有打包贴图：加载器关掉 _EMISSION


def test_shade_smoothness_brighter_highlight():
    H, W = matpreview.H, matpreview.W
    mask = np.zeros((H, W), bool)
    mask[10, 10] = True
    n = np.zeros((H, W, 3), np.float32)
    n[10, 10] = (0.3, 0.8, 0.5)                                      # 朝主光
    uv = np.zeros((H, W, 2), np.float32)
    mid = np.where(mask, 0, -1)
    out = []
    for g in (0.2, 0.9):
        m = matpreview.Mat()
        m.color = np.array([0.5, 0.5, 0.5, 1.0])
        m.smoothness = g
        out.append(matpreview.shade(mask, n, uv, mid, [m], matpreview.PRESETS["ingame"])[10, 10].mean())
    assert out[1] > out[0]                                          # 光滑度高：高光更亮
    m = matpreview.Mat()
    m.main_light = 0.5
    dim = matpreview.shade(mask, n, uv, mid, [m], matpreview.PRESETS["ingame"])[10, 10].mean()
    m.main_light = 1.0
    assert matpreview.shade(mask, n, uv, mid, [m], matpreview.PRESETS["ingame"])[10, 10].mean() > dim


@pytest.mark.skipif(not os.path.exists(BODY), reason="示例身体包不在")
def test_render_example_body(tmp_path):
    pytest.importorskip("UnityPy")
    model = matpreview.load_model(BODY, "pugilist_show_home")
    assert len(model[3]) > 100 and model[5]
    out = matpreview.render_sheet([("mod", model)], str(tmp_path / "p.png"))
    from PIL import Image
    im = Image.open(out)
    assert im.size == (matpreview.W * 2, (matpreview.H + 20) * len(matpreview.PRESETS))
