"""拳师手炮 9091（4 格充能、每格 1.6 秒、最小间隔 0.33 秒）的逻辑层时间线：按 mod 的方式加载拳师，取生成的技能的冷却属性，
放进照搬真游戏 performcon 的技能容器（fakeperformcd），断言"打空 -> 逐格恢复、有一格就能打一格"，以及觉醒对充能的修改
（扩容弹仓：打空后下一发恢复减半；余弹回填：返还一发 / 推进恢复进度；速装：冷却中改每格时长；充能 +1）。
每个冷却包（GS2CColdTimeAdd）下发的总剩余 / 缓存剩余 / 缓存总长，按客户端的读法（加载器 SkillMath.ChargesAvailable 的同一公式、
总剩余按收包后经过的时间递减——客户端 CDNode.RemainTime / GetCD）在每一帧算出的格数都与逻辑层 GetCover 一致。"""
import importlib
import math

from fakeperformcd import CoverCon, GAME_FRAME
from fakeworld import FakeGame, FakeUnit
from test_example_brawler import _boot
from test_skill import module

SID = 9091


def F():
    return importlib.import_module('gfmod._fx')


def client_left(packet, elapsed, per, max_cover):
    """客户端：收包后 elapsed 秒的可用格数（SkillMath.ChargesAvailable 的同一公式；总剩余 / 缓存剩余都随时间递减）。"""
    _, _, total, cache, _ = packet
    total -= elapsed
    cache -= elapsed
    if total <= 0.01:
        return max_cover
    if cache > 0.01:
        used = int(math.floor(max(0.0, total - cache) / per + 1e-6)) + 1
    else:
        used = int(math.ceil(total / per - 1e-6))
    return max(0, min(max_cover, max_cover - used))


class Timeline(object):
    def __init__(self, attrs):
        self.w = FakeGame()
        self.hero = FakeUnit(self.w, 1, 'hero')
        self.con = CoverCon(self.w, 1)
        self.hero.m_Perform = self.con
        self.pf = self.con.add(SID, attrs)
        self.packet, self.packet_frame = None, 0
        self.mismatch = []
        self.fired = []

    def per(self):
        return self.pf.GetCDTime(None) / float(GAME_FRAME)

    def fire(self):
        if not self.con.can_use(SID):
            return False
        self.con.use(SID)
        self.fired.append(self.w.GetFrameNum())
        self._sync()
        return True

    def _sync(self):
        if self.con.sent and self.con.sent[-1] is not self.packet:
            self.packet, self.packet_frame = self.con.sent[-1], self.w.GetFrameNum()

    def step(self, frames=1):
        """推进 frames 帧，返回每帧的 GetCover；顺带核对客户端按冷却包算出的格数。"""
        out = []
        for _ in range(frames):
            self.w.tick()
            self._sync()
            iCover = self.con.GetCover(SID)
            out.append(iCover)
            if self.packet is not None:
                iClient = client_left(self.packet, (self.w.GetFrameNum() - self.packet_frame) / float(GAME_FRAME), self.per(), self.pf.GetMaxCover(None))
                if iClient != iCover:
                    self.mismatch.append((self.w.GetFrameNum(), iCover, iClient, self.packet))
        return out


def changes(seq):
    out = [seq[0]]
    for x in seq[1:]:
        if x != out[-1]:
            out.append(x)
    return out


def at_changes(seq, base):
    return [base + i + 1 for i in range(1, len(seq)) if seq[i] != seq[i - 1]]


def brawler_attrs(game, finder_mod, tmp_path):
    _boot(game, finder_mod, tmp_path)
    d = dict(module(game, SID).CPerform.m_BaseAttrData)
    return {k: d[k] for k in ('ColdTime', 'MaxCover', 'UseInterval')}


def empty(t):
    """按最小间隔连发直到打空，返回发数。"""
    n = 0
    for _ in range(200):
        if t.con.GetCover(SID) == 0:
            break
        if t.fire():
            n += 1
        t.step()
    return n


def test_hand_cannon_attrs(game, finder_mod, tmp_path):
    assert brawler_attrs(game, finder_mod, tmp_path) == {'ColdTime': 160, 'MaxCover': 4, 'UseInterval': 33}


def test_empty_then_recovers_one_by_one(game, finder_mod, tmp_path):
    t = Timeline(brawler_attrs(game, finder_mod, tmp_path))
    assert empty(t) == 4 and t.con.GetCover(SID) == 0 and not t.con.can_use(SID)
    assert [p[2] for p in t.con.sent] == sorted(p[2] for p in t.con.sent)            # 每发总剩余 + 一格
    base = t.w.GetFrameNum()
    seq = t.step(200)
    assert changes(seq) == [0, 1, 2, 3, 4]
    at = at_changes(seq, base)
    assert [b - a for a, b in zip(at, at[1:])] == [40, 40, 40]                       # 每格 1.6 秒 = 40 帧
    assert t.mismatch == []


def test_one_charge_back_means_one_shot(game, finder_mod, tmp_path):
    t = Timeline(brawler_attrs(game, finder_mod, tmp_path))
    empty(t)
    back = t.fired[0] + 40                                                           # 第一发的那一格恢复的帧
    while not t.fire():
        t.step()
    # 回来一格就能打一发（英雄可提前 2 帧预用：mobject.AllowPreUse），打完又空；不必等四格全满
    assert back - 2 <= t.fired[-1] <= back and t.con.GetCover(SID) == 0
    seq = t.step(250)
    assert changes(seq) == [0, 1, 2, 3, 4] and t.mismatch == []


def test_partial_use_recovers_one_by_one(game, finder_mod, tmp_path):
    t = Timeline(brawler_attrs(game, finder_mod, tmp_path))
    assert t.fire()
    t.step(10)
    assert t.fire()
    seq = t.step(120)
    assert changes(seq) == [2, 3, 4] and t.mismatch == []


def test_magazine_half_and_refills(game, finder_mod, tmp_path):
    fx = F()
    t = Timeline(brawler_attrs(game, finder_mod, tmp_path))
    empty(t)
    fx.advance_recharge(t.hero, SID, 0.5)                                            # 扩容弹仓满级：打空后下一发恢复减半
    t._sync()
    base = t.w.GetFrameNum()
    seq = t.step(200)
    at = at_changes(seq, base)
    # 正在恢复的那一格推进半格（夹到它的剩余：连发打空时它已恢复了 24 帧、只剩 16 帧，于是当场回来），之后每格 40 帧
    assert changes(seq) == [1, 2, 3, 4] and [b - a for a, b in zip(at, at[1:])] == [40, 40]
    assert t.mismatch == []

    t2 = Timeline(dict(t.pf.m_Attr))
    for _ in range(4):                                                               # 连着打 4 发（同一帧内不受间隔限制的写法：直接 use）
        t2.con.use(SID)
    t2._sync()
    fx.advance_recharge(t2.hero, SID, 0.5)
    t2._sync()
    base = t2.w.GetFrameNum()
    seq = t2.step(200)
    at = at_changes(seq, base)
    assert changes(seq) == [0, 1, 2, 3, 4] and at[0] - base == 20 and [b - a for a, b in zip(at, at[1:])] == [40, 40, 40]   # 下一发恢复减半
    assert t2.mismatch == []

    empty(t)
    t.step(8)                                                                        # 过了最小间隔（0.33 秒）
    assert fx.refund_charge(t.hero, SID) == 1 and t.con.GetCover(SID) == 1           # 余弹回填：击杀返还一发
    t._sync()
    assert t.fire() and t.con.GetCover(SID) == 0
    fx.advance_recharge(t.hero, SID, 0.15)                                           # 余弹回填：推进恢复进度
    t._sync()
    c = changes(t.step(200))
    assert c == list(range(c[0], 5)) and c[0] <= 1 and t.mismatch == []              # 逐格（推进后正在恢复的那格可能当场回来）


def test_cooldown_and_charges_change_while_cooling(game, finder_mod, tmp_path):
    t = Timeline(brawler_attrs(game, finder_mod, tmp_path))
    empty(t)
    t.step(10)
    t.pf.m_Attr['ColdTime'] = 144                                                    # 速装（×0.9）在冷却中生效：缓存冷却
    t.con.RefreshColdTimeAttr(SID, 'ColdTime')
    t._sync()
    assert t.packet[3] > 0 and t.packet[4] == 1.6                                     # 下发了缓存剩余 / 缓存总长（正在恢复的那格仍按旧时长）
    base = t.w.GetFrameNum()
    seq = t.step(200)
    at = at_changes(seq, base)
    assert changes(seq) == [0, 1, 2, 3, 4] and [b - a for a, b in zip(at, at[1:])] == [36, 36, 36]
    assert t.mismatch == []

    empty(t)
    t.pf.m_Attr['MaxCover'] = 5                                                      # 充能 +1
    t.con.RefreshColdTimeAttr(SID, 'MaxCover')
    t._sync()
    seq = t.step(250)
    assert changes(seq)[-1] == 5 and changes(seq) == list(range(changes(seq)[0], 6)) and t.mismatch == []
