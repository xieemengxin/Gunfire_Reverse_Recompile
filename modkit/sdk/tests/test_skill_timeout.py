"""技能的最长时长与超时：SDK 按节点算出 max_time 写进 client.json（含本 mod 觉醒 / 等级被动的修正），@skill(timeout="auto" | 秒数)，上限 120 秒。
审计 P0-4：客户端写死 20 秒超时、逻辑层写死 30 秒；Timer 30 秒 × 100 次、16 个节点都合法，按住超过 20 秒的光束被客户端切断。"""
import pytest

from gfmod_sdk import skillspec as S
from gfmod_sdk.extract import DeclarationError, read_declarations
from test_awaken import SRC as AWAKEN_SRC, build_src
from test_skill import PUNCH, build_mod, err, w


def skill_decl(tmp_path, src, name="a.py"):
    return [d for d in read_declarations(w(tmp_path, src, name)) if d["kind"] == "skill"][0]


# ---- 技能的最长时长与超时 ----

def test_max_time_written_to_client_json(tmp_path):
    d = skill_decl(tmp_path, PUNCH)
    assert d["max_time"] == 0.85 and d["timeout"] is None                               # 冲刺最远 12 米 / 最慢 22 米每秒 + Timer 0.3 秒
    c = build_mod(tmp_path / "b", {"logic/s.py": PUNCH})
    assert c["skills"][0]["max_time"] == 0.85 and "timeout" not in c["skills"][0]
    assert S.skill_timeout(0.85) == 20.0 and S.skill_timeout(25.5) == 27.5 and S.skill_timeout(None) is None and S.skill_timeout(3, 40) == 40.0


def test_long_skill_and_explicit_timeout(tmp_path):
    long_src = PUNCH.replace("        time = 0.3\n", "        time = 30.0\n        times = 3\n")
    c = build_mod(tmp_path / "a", {"logic/s.py": long_src})
    assert c["skills"][0]["max_time"] == 90.55                                          # 0.55 + 30 × 3：超过旧的 20 秒
    over = PUNCH.replace("        time = 0.3\n", "        time = 30.0\n        times = 5\n")
    assert "超过上限 120 秒" in err(tmp_path, over)
    ok = over.replace('desc="d")', 'desc="d", timeout=100)')
    c2 = build_mod(tmp_path / "b", {"logic/s.py": ok})
    assert c2["skills"][0]["timeout"] == 100.0 and c2["skills"][0]["max_time"] == 150.55   # 写了 timeout=：就在 100 秒收尾
    assert skill_decl(tmp_path, PUNCH.replace('desc="d")', 'desc="d", timeout="auto")'), "c.py")["timeout"] is None
    for bad in ("0", "121", '"forever"', "True"):
        assert "timeout" in err(tmp_path, PUNCH.replace('desc="d")', 'desc="d", timeout=%s)' % bad))


def test_held_weapon_skills_have_no_timeout(tmp_path):
    src = '''from gfmod import node, skill
@skill(sid=9861, kind="continuous", name={"SimpleCN": "光束"})
class Beam:
    class Ray(node.Beam):
        distance = 30.0

@skill(sid=9862, kind="charge", name={"SimpleCN": "弓"})
class Bow:
    class Pull(node.Charge):
        interval = 0.1
        max_level = 10
    class Arrow(node.Projectile):
        fuse = 4.0

@skill(sid=9863, kind="charge", name={"SimpleCN": "自动弓"})
class AutoBow:
    class Pull(node.Charge):
        interval = 0.2
        max_level = 5
        auto_end = True
    class Arrow(node.Projectile):
        fuse = 4.0
'''
    ds = {d["sid"]: d for d in read_declarations(w(tmp_path, src)) if d["kind"] == "skill"}
    assert ds[9861]["max_time"] is None and ds[9862]["max_time"] is None               # 按住多久就多久：跟着技能对象，不超时
    assert ds[9863]["max_time"] == 5.0                                                  # 蓄满自动发射：0.2 × 5 + 4
    assert S.skill_timeout(ds[9861]["max_time"]) is None


def test_monster_skill_max_time_includes_backswing():
    nodes = [("Wind", "Timer", {"time": 0.8, "times": 1}, {}), ("Ram", "MonsterDash", {"time": 0.0, "max_distance": 12.0, "speed": 15.0, "slide": 0.25}, {})]
    assert S.skill_max_seconds(46001, nodes, backswing=1.5) == 3.35                     # 0.8 + 12 / 15 + 0.25 + 1.5


def test_max_time_counts_awakens(tmp_path):
    c = build_src(tmp_path)
    by = {s["sid"]: s for s in c["skills"]}
    assert by[9081]["max_time"] == 1.26                                                 # 冲刺 12 米 × 1.5 × 1.4（两个觉醒满级都算上）/ 20 米每秒
    assert by[9091]["max_time"] == 0.12                                                 # 射线 60 米 / 500 米每秒
    long_src = AWAKEN_SRC.replace("        distance = 12.0\n", "        distance = 12.0\n    class Hold(node.Timer):\n        time = 25.0\n        times = 3\n", 1)
    long_src = long_src.replace('{"skill": 9081, "param": "cooldown", "add": -0.5},', '{"skill": 9081, "param": "cooldown", "add": -0.5}, {"skill": 9081, "param": "Hold.times", "add": 2},')
    with pytest.raises(DeclarationError, match="超过上限 120 秒"):                        # 声明 75 秒；满级觉醒让它到 125 秒
        build_src(tmp_path / "long", long_src)
