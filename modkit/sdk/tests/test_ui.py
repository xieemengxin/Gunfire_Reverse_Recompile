# gfmod.ui 的构建期部分：静态求值 layout、事件方法核对、资源引用核对、client.json "ui"、与运行时同一哈希。
import importlib.util
import json
import os
import struct
import zlib

import pytest

from gfmod_sdk import uispec as U
from gfmod_sdk.build import build
from gfmod_sdk.extract import DeclarationError, read_declarations
from helpers import fake_compile, make_mod

HERE = os.path.dirname(os.path.abspath(__file__))

SRC = '''from gfmod import ui

GOLD = "#f2cc75"
CARD = ui.card(title="{name}", desc="{desc}", icon="{icon}", color="{color}", on_click="choose", size=[360, 480])


@ui.screen(id="pick", esc_close=False)
class Pick:
    defaults = {"title": {"SimpleCN": "选择"}}
    layout = ui.window(title="{title}", size=[1300, 700], children=[
        ui.row(id="cards", size=[0, 500], spacing=30, justify="center", children=[ui.repeat(items="cards", template=CARD)]),
        ui.button(id="reroll", text="重抽", on_click="reroll", anchor="bottom", pos=[0, 40], icon="game:UIbase"),
        ui.text(text="x", color=GOLD, size=[200 + 100, 40]),
    ])

    def choose(cls, ev):
        pass

    def reroll(cls, ev):
        pass


@ui.screen(id="hud", modal=False)
class Hud:
    layout = ui.row(anchor="top_right", pos=[-20, -20], children=[ui.repeat(items="boons", template=ui.icon(src="{icon}", tooltip="{desc}"))])


ICONS = ["mod:assets/ui/a.png", "game:Checkmark"]
'''


def png(w, h):
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    raw = b"".join(b"\x00" + b"\x00\x00\x00\x00" * w for _ in range(h))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def built(tmp_path, src=SRC, image=True):
    root = make_mod(tmp_path / "src", "boons", {"logic/ui.py": src})
    if image:
        (root / "assets" / "ui").mkdir(parents=True)
        (root / "assets" / "ui" / "a.png").write_bytes(png(48, 32))
    build(root, tmp_path / "out", compile_file=fake_compile)
    return json.loads((tmp_path / "out" / "boons" / "client.json").read_text(encoding="utf-8")), tmp_path / "out" / "boons"


def runtime_spec():
    spec = importlib.util.spec_from_file_location("rt_uispec", os.path.join(HERE, "..", "..", "runtime", "gfmod", "_uispec.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_client_json_ui(tmp_path):
    c, out = built(tmp_path)
    ui = c["ui"]
    pick = [s for s in ui["screens"] if s["id"] == "pick"][0]
    assert pick["modal"] is True and pick["esc_close"] is False and pick["defaults"] == {"title": {"SimpleCN": "选择"}}
    row = pick["layout"]["children"][0]
    assert row["layout"] == "h" and row["children"][0]["template"]["on_click"] == "choose"
    assert pick["layout"]["children"][2]["size"] == [300, 40] and pick["layout"]["children"][2]["color"] == "#f2cc75"
    hud = [s for s in ui["screens"] if s["id"] == "hud"][0]
    assert hud["modal"] is False and hud["dim"] == 0.0
    assert ui["sprites"]["game:UIbase"]["atlas"] == "Res/Atlas/Common/Common" and ui["sprites"]["game:UIbase"]["border"] == [5, 5, 5, 5]
    assert "game:Checkmark" in ui["sprites"] and "game:btn_common2" in ui["sprites"]          # 平台缺省皮肤总是登记
    assert ui["images"]["mod:assets/ui/a.png"] == {"path": "assets/ui/a.png", "w": 48, "h": 32}
    assert (out / "assets" / "ui" / "a.png").is_file()


def test_hash_matches_runtime(tmp_path):
    c, _ = built(tmp_path)
    R = runtime_spec()
    card = R.widget("card", title="{name}", desc="{desc}", icon="{icon}", color="{color}", on_click="choose", size=[360, 480])
    lay = R.widget("window", title="{title}", size=[1300, 700], children=[
        R.widget("row", id="cards", size=[0, 500], spacing=30, justify="center", children=[R.widget("repeat", items="cards", template=card)]),
        R.widget("button", id="reroll", text="重抽", on_click="reroll", anchor="bottom", pos=[0, 40], icon="game:UIbase"),
        R.widget("text", text="x", color="#f2cc75", size=[300, 40]),
    ])
    rt = R.check_screen("pick", {"id": "pick", "esc_close": False}, lay, {"title": {"SimpleCN": "选择"}})
    pick = [s for s in c["ui"]["screens"] if s["id"] == "pick"][0]
    assert rt == pick


def test_missing_method(tmp_path):
    src = SRC.replace("    def reroll(cls, ev):\n        pass\n", "")
    with pytest.raises(DeclarationError, match="reroll"):
        built(tmp_path, src)


def test_duplicate_sprite_names(tmp_path, capsys):
    # 1001 同时在 pet / monster / weaponicon 三个图集里：写了图集就按图集登记（加载器按"图集路径/名字"取），没写图集警告并列出候选
    from gfmod_sdk import ui as uimod
    e, problem = uimod.resolve_sprite("game:weaponicon/1001")
    assert problem is None and e["atlas"] == "Res/Atlas/Weaponicon/Weaponicon" and (e["w"], e["h"]) == (500, 500)
    e, problem = uimod.resolve_sprite("game:WeaponIcon/1001")                  # 图集名不分大小写
    assert problem is None and e["atlas"].endswith("/Weaponicon")
    e, problem = uimod.resolve_sprite("game:1001")
    assert problem[0] == "ambiguous" and set(problem[1]) == {"pet", "monster", "weaponicon"} and e["atlas"].lower().endswith("/pet")
    assert uimod.resolve_sprite("game:UIbase")[1] is None                      # 不重名：不警告
    capsys.readouterr()
    c, _ = built(tmp_path, SRC + '\nA = "game:1001"\nB = "game:1001"\nC = "game:monster/1001"\n')
    err = capsys.readouterr().err
    assert err.count("重名") == 1 and "game:pet/1001" in err and "game:weaponicon/1001" in err and "game:monster/1001" in err
    sp = c["ui"]["sprites"]
    assert sp["game:monster/1001"]["atlas"].lower().endswith("/monster") and sp["game:monster/1001"]["name"] == "1001"
    assert sp["game:1001"]["atlas"] != sp["game:monster/1001"]["atlas"]       # 两种写法是两个条目，各自带图集路径


def test_wrong_atlas_is_an_error(tmp_path):
    with pytest.raises(DeclarationError, match="图集 'common' 里没有 '1001'.*pet, monster, weaponicon"):
        built(tmp_path, SRC + '\nX = "game:common/1001"\n')
    with pytest.raises(DeclarationError, match="图集 'nosuch' 不存在.*weaponicon"):
        built(tmp_path / "b", SRC + '\nX = "game:nosuch/1001"\n')


def test_on_error_in_client_json(tmp_path):
    c, _ = built(tmp_path, SRC.replace('@ui.screen(id="pick", esc_close=False)', '@ui.screen(id="pick", esc_close=False, on_error="keep")'))
    pick = [s for s in c["ui"]["screens"] if s["id"] == "pick"][0]
    assert pick["on_error"] == "keep"
    c2, _ = built(tmp_path / "b")
    assert "on_error" not in [s for s in c2["ui"]["screens"] if s["id"] == "pick"][0]       # 缺省 close 不写进描述
    with pytest.raises(DeclarationError, match="on_error"):
        built(tmp_path / "c", SRC.replace('@ui.screen(id="pick", esc_close=False)', '@ui.screen(id="pick", on_error="ignore")'))


def test_unknown_sprite(tmp_path):
    with pytest.raises(DeclarationError, match="不在游戏精灵清单"):
        built(tmp_path, SRC + '\nX = "game:no_such_sprite_xyz"\n')
    with pytest.raises(DeclarationError, match="不在游戏精灵清单"):
        built(tmp_path / "b", SRC + '\nX = "game:panelsetting/UIbase"\n')            # 指定了图集但不在那个图集里


def test_missing_mod_image(tmp_path):
    with pytest.raises(DeclarationError, match="mod 图片不存在"):
        built(tmp_path, image=False)


def test_bad_layout_forms(tmp_path):
    p = tmp_path / "x.py"
    p.write_text('from gfmod import ui\n@ui.screen(id="a")\nclass A:\n    layout = ui.row(children=[ui.text(text=t) for t in "ab"])\n', encoding="utf-8")
    with pytest.raises(DeclarationError, match="repeat"):
        read_declarations(p)
    p.write_text('from gfmod import ui\n@ui.screen(id="a")\nclass A:\n    layout = ui.text(txt="x")\n', encoding="utf-8")
    with pytest.raises(DeclarationError, match="unknown parameter"):
        read_declarations(p)
    p.write_text('from gfmod import ui\n@ui.screen(id="a", modal=1)\nclass A:\n    layout = ui.text(text="x")\n', encoding="utf-8")
    with pytest.raises(DeclarationError, match="modal"):
        read_declarations(p)


def test_no_ui_no_key(tmp_path):
    root = make_mod(tmp_path / "src", "plain", None)
    build(root, tmp_path / "out", compile_file=fake_compile)
    assert "ui" not in json.loads((tmp_path / "out" / "plain" / "client.json").read_text(encoding="utf-8"))


def test_spec_identical():
    a = open(os.path.join(HERE, "..", "gfmod_sdk", "uispec.py"), "rb").read()
    b = open(os.path.join(HERE, "..", "..", "runtime", "gfmod", "_uispec.py"), "rb").read()
    assert a == b and "WIDGET_FUNCS" in U.__dict__
