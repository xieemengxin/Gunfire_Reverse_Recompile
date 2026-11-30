# 形态准星：@mode(crosshair={...}) 的校验、缺省值补齐与 client.json 输出（加载器按同一份缺省值与范围解析，见 loader/CrosshairModel.cs）。
import os
import re

import pytest

from gfmod_sdk import skillspec as S
from gfmod_sdk.extract import _CROSSHAIR_UNTILS, DeclarationError, read_declarations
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


# ---- 按技能状态切换：{"default": 常驻圆环, "while": {"<SID>:aim" | "<SID>:charge": 数值 / 进度}} ----
STATES_SRC = '''from gfmod import mode, node, skill

@skill(9090, "X", "变身", 0.5)
class Shift:
    class Wait(node.Timer):
        time = 0.2

@skill(9081, "Z", "崩拳", 6, hold=True)
class Fist:
    class Dash(node.WinkPos):
        distance = 5

@skill(9082, "V", "砸地", 7, aim={"max_range": 25, "shape": "cone"}, gauges={"slam_mult": {"from": "height", "curve": [[0, 1], [5, 1.5]]}})
class Slam:
    class Dive(node.JumpAttack):
        toward = "mark"

@skill(9091, "C", "手炮", 1.6, charges=4)
class Cannon:
    class Shot(node.RayCast):
        distance = 40

@mode(id="fist", enter=9090, exit_key="F", keys={"Mouse0": 9091, "Mouse1": 9081, "E": 9082},
      crosshair={"default": {"style": "ring", "skill": 9091}, "while": {"9082:aim": {"style": "value", "value": "slam_mult", "scale": 100, "color": "#FF8A2A"},
                                                                        "9081:charge": {"style": "progress"}}})
class FistMode:
    pass
'''
STATE_DEFAULTS = {"format": "{:.0f}", "base": "dim", "until": "release", "color": "auto", "full_color": "#FFF2C8", "empty_color": "#FFFFFF38",
                  "outline_color": "#000000A0", "outline": 1.0}


def test_crosshair_states_defaults_and_client_json(tmp_path):
    m = [d for d in read_declarations(w(tmp_path, STATES_SRC)) if d["kind"] == "mode"][0]
    xh = m["crosshair"]
    assert set(xh) == {"default", "while"}
    assert xh["default"]["style"] == "ring" and xh["default"]["skill"] == 9091 and xh["default"]["segments"] == "charges" and xh["default"]["size"] == 22.0
    assert xh["while"]["9082:aim"] == dict(STATE_DEFAULTS, style="value", value="slam_mult", scale=100.0, font_size=34.0, ticks=5, color="#FF8A2A")
    assert xh["while"]["9081:charge"] == dict(STATE_DEFAULTS, style="progress", size=30.0, thickness=3.0, scale=1.0, font_size=26.0)
    c = build_mod(tmp_path / "b", {"logic/m.py": STATES_SRC})
    assert c["modes"][0]["crosshair"] == xh


def test_crosshair_single_ring_output_unchanged(tmp_path):
    # 旧写法（单个圆环）照旧：输出就是圆环本身，没有 default / while 外壳；与分状态写法的 default 同一份
    a = STATES_SRC.index("crosshair=")
    b = STATES_SRC.index("})\nclass FistMode")
    src = STATES_SRC[:a] + 'crosshair={"style": "ring", "skill": 9091' + STATES_SRC[b:]
    m = [d for d in read_declarations(w(tmp_path, src)) if d["kind"] == "mode"][0]
    full = [d for d in read_declarations(w(tmp_path, STATES_SRC)) if d["kind"] == "mode"][0]
    assert m["crosshair"] == full["crosshair"]["default"] and "while" not in m["crosshair"]


def build_err(tmp_path, src):
    # 跨声明的检查（技能有没有那个阶段、仪表量在不在）在构建时做
    with pytest.raises(DeclarationError) as e:
        build_mod(tmp_path / "b", {"logic/m.py": src})
    return str(e.value)


@pytest.mark.parametrize("old,new,msg", [
    ('"9081:charge": {"style": "progress"}', '"9081:aim": {"style": "progress"}', "没有 aim="),
    ('"9081:charge": {"style": "progress"}', '"9082:charge": {"style": "progress"}', "按住蓄力技能"),
    ('"value": "slam_mult", "scale"', '"value": "nope", "scale"', "没有仪表量"),
])
def test_crosshair_states_cross_checked_at_build(tmp_path, old, new, msg):
    assert old in STATES_SRC
    assert msg in build_err(tmp_path, STATES_SRC.replace(old, new))


@pytest.mark.parametrize("old,new,msg", [
    ('"while": {"9082:aim"', '"while": {"9082:hold"', "键必须是"),
    ('"while": {"9082:aim"', '"while": {"9083:aim"', "不在这个形态的 keys 里"),
    ('"style": "value", "value": "slam_mult", ', '"style": "value", ', "必须写 value"),
    ('"style": "progress"}', '"style": "ring"}', "style 必须是"),
    ('"scale": 100', '"scale": 0', "scale"),
    ('"scale": 100', '"ticks": 9', "ticks"),
    ('"scale": 100', '"ticks": 2, "size": 30', "没有参数"),
    ('"scale": 100', '"format": "{:.0f}%{}"', "format"),
    ('"scale": 100', '"format": "{:x}"', "format"),
    ('"scale": 100', '"base": "fade"', "base"),
    ('"scale": 100', '"until": "fly"', "until"),
    ('"scale": 100', '"until": 1', "until"),
    ('"color": "#FF8A2A"', '"color": "orange"', "color"),
    ('crosshair={"default": {"style": "ring", "skill": 9091}, ', 'crosshair={', "必须有 default"),
    ('"default": {"style": "ring", "skill": 9091}', '"default": {"style": "ring", "skill": 9091}, "extra": 1', "只有 default / while"),
    ('"default": {"style": "ring", "skill": 9091}', '"default": {"style": "ring", "skill": 9090}', "keys 里绑定的技能"),
])
def test_crosshair_states_bad(tmp_path, old, new, msg):
    assert old in STATES_SRC
    assert msg in err(tmp_path, STATES_SRC.replace(old, new))


def test_crosshair_state_formats_accepted(tmp_path):
    for fmt in ("{}", "{:d}", "x{:.2f}%", "{:.0f}"):
        src = STATES_SRC.replace('"scale": 100', '"scale": 100, "format": "%s"' % fmt)
        m = [d for d in read_declarations(w(tmp_path, src)) if d["kind"] == "mode"][0]
        assert m["crosshair"]["while"]["9082:aim"]["format"] == fmt


# ---- 松手后保持（until）：release（缺省，松开即回到常驻）/ land（本次施放的最后一个位移节点结束 = 落地）/ end（技能结束） ----
def test_crosshair_state_until_accepted(tmp_path):
    for until in ("release", "land", "end"):
        src = STATES_SRC.replace('"scale": 100', '"scale": 100, "until": "%s"' % until).replace('"9081:charge": {"style": "progress"}', '"9081:charge": {"style": "progress", "until": "%s"}' % until)
        m = [d for d in read_declarations(w(tmp_path, src)) if d["kind"] == "mode"][0]
        assert m["crosshair"]["while"]["9082:aim"]["until"] == until and m["crosshair"]["while"]["9081:charge"]["until"] == until
        c = build_mod(tmp_path / ("b_" + until), {"logic/m.py": src})
        assert c["modes"][0]["crosshair"]["while"]["9082:aim"]["until"] == until


def test_crosshair_state_until_land_needs_displacement_node(tmp_path):
    # until="land" 按技能的最后一个位移节点（WinkPos / JumpAttack / JumpCrash）结束判断落地：没有位移节点的技能构建时拒绝（用 "end"）
    src = STATES_SRC.replace("class Dash(node.WinkPos):\n        distance = 5", "class Dash(node.Timer):\n        time = 0.3")
    assert src != STATES_SRC
    land = src.replace('"9081:charge": {"style": "progress"}', '"9081:charge": {"style": "progress", "until": "land"}')
    assert "没有位移节点" in build_err(tmp_path, land)
    build_mod(tmp_path / "ok", {"logic/m.py": land.replace('"until": "land"', '"until": "end"')})


def test_crosshair_until_constants_same_as_loader():
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "..", "..", "loader", "CrosshairModel.cs"), encoding="utf-8") as f:
        src = f.read()

    def arr(name):
        m = re.search(r"static readonly string\[\] %s =\s*\{(.*?)\};" % name, src, re.S)
        return tuple(re.findall(r'"([^"]+)"', m.group(1)))

    assert arr("Untils") == _CROSSHAIR_UNTILS
    assert "LandKinds = Spec.Skill.DisplacementKinds;" in src         # 位移节点引用生成的规格（test_platform_spec 核对它与 skillspec.DISPLACEMENT_KINDS 相同）


# ---- pips 样式：中心点 + 正下方一条横杠，横杠中间并排 N 个斜切的充能段（每段 = 绑定技能的一格充能）----
# 参数表只有一份：skillspec.PIPS_*（= 运行时 _skillspec），加载器读生成的 Spec.Crosshair；SDK 与加载器同一套校验。
PIPS = 'crosshair={"style": "pips", "skill": 9081, "segments": "charges", "bar": {"length": 240}, "pips": {"shape": "slant", "arc": 6}}'
PIPS_SRC = SRC.replace('crosshair={"style": "ring", "skill": 9081, "segments": "charges", "size": 24}', PIPS)
PIPS_FULL = {
    "style": "pips", "skill": 9081, "segments": "charges",
    "dot": {"size": 6.0, "outline": 1.0, "color": "#3CD2FF"},
    "bar": {"length": 240.0, "thickness": 2.0, "offset": 70.0, "end_dots": 5.0, "color": "#BFEFFF73"},
    "pips": {"shape": "slant", "width": 26.0, "height": 10.0, "spacing": 4.0, "arc": 6.0, "outline": 1.0, "glow": 0.6,
             "lit": "#3CD2FF", "dim": "#3CD2FF33", "recharge": "#3CD2FFA0"},
    "hit": True, "empty": "flash", "hit_color": "auto", "outline_color": "#000000A0", "warn_color": "#FF5040",
}


def mode_of(tmp_path, src):
    return [d for d in read_declarations(w(tmp_path, src)) if d["kind"] == "mode"][0]


def test_pips_defaults_and_client_json(tmp_path):
    assert PIPS_SRC != SRC
    xh = mode_of(tmp_path, PIPS_SRC)["crosshair"]
    assert xh == PIPS_FULL
    assert list(xh) == list(PIPS_FULL) and list(xh["pips"]) == list(PIPS_FULL["pips"])     # 输出的键序固定（client.json 稳定）
    # 颜色缺省是明确的亮青蓝（不是 auto）；auto 仍然可以写
    assert xh["pips"]["lit"] != "auto" and xh["dot"]["color"] != "auto"
    c = build_mod(tmp_path / "b", {"logic/m.py": PIPS_SRC})
    assert c["modes"][0]["crosshair"] == xh


def test_pips_validation_is_the_spec_function():
    # SDK 直接调规格里的校验（运行时同一个函数）：同一个输入给出同一个结果
    value = {"style": "pips", "skill": 9081, "segments": "charges", "bar": {"length": 240}, "pips": {"shape": "slant", "arc": 6}}
    assert S.check_crosshair_pips("w", value, [9081]) == PIPS_FULL
    from gfmod_sdk import extract as X
    assert X._CROSSHAIR_STYLES == S.CROSSHAIR_STYLES == ("ring", "pips") and X._CROSSHAIR_EMPTY == S.CROSSHAIR_EMPTY
    # 缺省值都在参数范围内、颜色都是合法写法
    for key, (lo, hi, dv) in S.PIPS_PARAMS.items():
        assert key.split(".")[0] in S.PIPS_GROUPS and lo <= dv <= hi, key
    for key, dv in S.PIPS_COLORS.items():
        assert dv == "auto" or re.match(r"^#[0-9A-F]{6}([0-9A-F]{2})?$", dv), key
    assert set(S.PIPS_AUTO_COLORS) <= set(S.PIPS_COLORS) and "warn_color" not in S.PIPS_AUTO_COLORS
    assert S.PIPS_EMPTY in S.CROSSHAIR_EMPTY and S.PIPS_SHAPES[0] == "chevron"
    # 横杠全长的上限 = 1080 画布高度的 25%（更扁的屏幕由加载器按屏幕缩小，见 CrosshairLayout.PipsFit）
    assert S.PIPS_PARAMS["bar.length"][1] == 270.0
    # 分状态写法里取常驻的那一项
    assert S.crosshair_base({"default": value, "while": {}}) is value and S.crosshair_base(value) is value and S.crosshair_base(None) is None


def test_pips_auto_and_fixed_segments(tmp_path):
    src = PIPS_SRC.replace('"segments": "charges"', '"segments": 8, "dot": {"color": "auto"}, "empty": "both", "hit": False') \
                  .replace('"arc": 6}', '"arc": -6, "lit": "auto", "dim": "auto", "recharge": "#FFFFFF80"}')
    xh = mode_of(tmp_path, src)["crosshair"]
    assert xh["segments"] == 8 and xh["dot"]["color"] == "auto" and xh["pips"]["lit"] == "auto" and xh["pips"]["dim"] == "auto"
    assert xh["pips"]["arc"] == -6.0 and xh["pips"]["recharge"] == "#FFFFFF80" and xh["empty"] == "both" and xh["hit"] is False


def test_pips_as_default_with_states(tmp_path):
    # 分状态写法：常驻的 default 可以是 pips；while 的倍率数字 / 蓄力进度照旧叠在它上面
    src = STATES_SRC.replace('"default": {"style": "ring", "skill": 9091}', '"default": {"style": "pips", "skill": 9091, "pips": {"width": 20}}')
    assert src != STATES_SRC
    xh = mode_of(tmp_path, src)["crosshair"]
    assert xh["default"]["style"] == "pips" and xh["default"]["pips"]["width"] == 20.0 and set(xh["while"]) == {"9081:charge", "9082:aim"}
    c = build_mod(tmp_path / "b", {"logic/m.py": src})
    assert c["modes"][0]["crosshair"] == xh


@pytest.mark.parametrize("old,new,msg", [
    ('"segments": "charges"', '"segments": 9', "segments"),
    ('"segments": "charges"', '"segments": 0', "segments"),
    ('"pips", "skill": 9081', '"pips", "skill": 9090', "keys 里绑定的技能"),
    ('"pips", "skill": 9081', '"pips", "skill": "9081"', "keys 里绑定的技能"),
    ('"bar": {"length": 240}', '"bar": {"length": 300}', "bar.length"),
    ('"bar": {"length": 240}', '"bar": {"length": True}', "bar.length"),
    ('"bar": {"length": 240}', '"bar": {"len": 3}', "没有参数 'len'"),
    ('"bar": {"length": 240}', '"bar": [240]', "bar 必须是字典"),
    ('"bar": {"length": 240}', '"bar": {"offset": 5}', "bar.offset"),
    ('"bar": {"length": 240}', '"bar": {"color": "white"}', "bar.color"),
    ('"bar": {"length": 240}', '"dot": {"size": -1}', "dot.size"),
    ('"bar": {"length": 240}', '"dot": {"outline_color": "#000000"}', "没有参数 'outline_color'"),
    ('"shape": "slant"', '"shape": "star"', "pips.shape"),
    ('"arc": 6', '"arc": 40', "pips.arc"),
    ('"arc": 6', '"glow": 2', "pips.glow"),
    ('"arc": 6', '"width": 0', "pips.width"),
    ('"arc": 6', '"lit": "cyan"', "pips.lit"),
    ('"arc": 6', '"lit": "#3CD2FF", "lit2": 1', "没有参数 'lit2'"),
    ('"bar": {"length": 240}', '"size": 24', "没有参数 'size'"),             # ring 的参数不能用在 pips 上
    ('"bar": {"length": 240}', '"spread": 5', "没有参数 'spread'"),
    ('"bar": {"length": 240}', '"warn_color": "auto"', "warn_color"),
    ('"bar": {"length": 240}', '"outline_color": "auto"', "outline_color"),
    ('"bar": {"length": 240}', '"empty": "boom"', "empty"),
    ('"bar": {"length": 240}', '"hit": 1', "hit"),
])
def test_pips_bad(tmp_path, old, new, msg):
    assert old in PIPS_SRC
    assert msg in err(tmp_path, PIPS_SRC.replace(old, new))


def test_unknown_style_lists_pips(tmp_path):
    assert "ring / pips" in err(tmp_path, SRC.replace('"style": "ring"', '"style": "cross"'))
