"""表现层的持有者（fov 的 until、@skill(hold_exclusive=)）：提取、校验、client.json。
审计 P0-5：hold / 形态里的 fov 0.4 秒后被硬撤；同时按住两个技能时落点串了。"""
import pytest

from gfmod_sdk import skillspec as S
from gfmod_sdk.extract import DeclarationError, read_declarations
from test_skill import MODE_SRC, PUNCH, build_mod, err, w


def skill_decl(tmp_path, src, name="a.py"):
    return [d for d in read_declarations(w(tmp_path, src, name)) if d["kind"] == "skill"][0]


# ---- fov 的 until ----

def test_fov_until_per_timeline(tmp_path):
    src = PUNCH.replace('"start": [{"do": "weapon_down"}]',
                        '"hold": [{"do": "fov", "delta": 6, "until": "end"}, {"do": "fov", "delta": 3, "until": 1.5}], '
                        '"start": [{"do": "fov", "delta": 10, "until": "end"}]')
    show = skill_decl(tmp_path, src)["show"]
    assert show["hold"][0] == {"do": "fov", "delta": 6.0, "time": 0.1, "back": 0.0, "until": "end", "delay": 0.0}
    assert show["hold"][1]["until"] == 1.5 and show["start"][0]["until"] == "end"
    plain = PUNCH.replace('"start": [{"do": "weapon_down"}]', '"hold": [{"do": "fov", "delta": 6}]')
    assert "until" not in skill_decl(tmp_path, plain, "b.py")["show"]["hold"][0]          # 没写不进产物（按时间线取缺省）
    assert S.FOV_UNTIL == ("end", "release", "exit")
    assert S.fov_until_allowed(S.SHOW_EVENTS_SKILL, "hold") == ("release", "end")
    assert S.fov_until_allowed(S.MODE_SHOW_EVENTS, "enter") == ("exit",) and S.fov_until_allowed(S.MODE_SHOW_EVENTS, "exit") == ()
    assert S.fov_until_allowed(S.SHOW_EVENTS_NODE, "hit") == ("end",) and S.fov_until_allowed(S.SHOW_EVENTS_SKILL, "halt") == ()


@pytest.mark.parametrize("show,msg", [
    ('"start": [{"do": "fov", "until": "release"}]', "until 不能是 'release'"),     # 施放里只有 end / 秒数
    ('"hold": [{"do": "fov", "until": "exit"}]', "until 不能是 'exit'"),
    ('"halt": [{"do": "fov", "until": "end"}]', "until 不能是 'end'"),             # 收尾只能写秒数
    ('"start": [{"do": "fov", "until": 31}]', "超出范围"),
    ('"start": [{"do": "fov", "until": "end", "back": 0.2}]', "同时写了 until 与 back"),
])
def test_fov_until_rejected(tmp_path, show, msg):
    assert msg in err(tmp_path, PUNCH.replace('"start": [{"do": "weapon_down"}]', show))


def test_fov_until_in_mode(tmp_path):
    ok = MODE_SRC.replace('show={"enter": [{"do": "weapon_down"}]}', 'show={"enter": [{"do": "fov", "delta": -4, "until": "exit"}], "exit": [{"do": "fov", "until": 0.2}]}')
    m = [d for d in read_declarations(w(tmp_path, ok)) if d["kind"] == "mode"][0]
    assert m["show"]["enter"][0]["until"] == "exit" and m["show"]["exit"][0]["until"] == 0.2
    bad = MODE_SRC.replace('show={"enter": [{"do": "weapon_down"}]}', 'show={"exit": [{"do": "fov", "until": "exit"}]}')
    assert "until 不能是 'exit'" in err(tmp_path, bad)


# ---- @skill(hold_exclusive=) ----

def test_hold_exclusive(tmp_path):
    assert skill_decl(tmp_path, PUNCH)["hold_exclusive"] == "refuse"
    src = PUNCH.replace('desc="d")', 'desc="d", hold_exclusive="replace")')
    assert skill_decl(tmp_path, src, "b.py")["hold_exclusive"] == "replace"
    c = build_mod(tmp_path / "b", {"logic/s.py": src})
    assert c["skills"][0]["hold_exclusive"] == "replace"
    c2 = build_mod(tmp_path / "c", {"logic/s.py": PUNCH})
    assert "hold_exclusive" not in c2["skills"][0]                                       # 缺省 refuse 不写（客户端缺省同值）
    assert "hold_exclusive" in err(tmp_path, PUNCH.replace('desc="d")', 'desc="d", hold_exclusive="queue")'))
    no_hold = PUNCH.replace("hold=True, ", "").replace('charge = {"distance": [4.0, 12.0], "speed": [22, 32]}', "distance = 4.0")
    assert "不会有按住的阶段" in err(tmp_path, no_hold.replace('desc="d")', 'desc="d", hold_exclusive="replace")'))
    assert S.HOLD_EXCLUSIVE == ("refuse", "replace")
