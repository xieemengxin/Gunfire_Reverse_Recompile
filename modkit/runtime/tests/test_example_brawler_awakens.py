"""示例 example_brawler 的 18 个觉醒（三棵树 × 2 个一级新机制 + 2 个三级带满级质变 + 2 个三级纯数值），每个觉醒在每一级上的效果。
按 mod 的方式加载（_boot）；等级走真的 awaken_level（英雄的觉醒容器）；技能回调里用到的 fx 换成记录调用的替身（平台函数本身另有测试：
test_fx_cooldown / test_fx_defense / test_weapon_damage），mods 走真的 _awaken 修正（与客户端同一公式）；硬气功护盾相关的几条用真的 fx 跑一遍。"""
import importlib
import sys
import types

import pytest

from fakeworld import FakeGame, FakeUnit, damage_msg, send
from test_example_brawler import _boot

GUARD_BASE = (20, 4.0)                 # 硬气功：每命中一个敌人 20 点、4 秒（PASSIVE）


def M():
    return [m for n, m in sys.modules.items() if n.startswith('gfmods.example_brawler') and hasattr(m, 'AWK_VAL')][0]


def A():
    return importlib.import_module('gfmod._awaken')


class Talents(object):
    """英雄的觉醒容器（awaken_level 读 m_TalentCon.GetPerform(sid).m_Level）。"""
    def __init__(self, levels):
        self.d = dict(levels)

    def GetPerform(self, sid):
        lv = self.d.get(sid, 0)
        return types.SimpleNamespace(m_Level=lv) if lv else None


def hero_with(levels, w=None):
    w = w or FakeGame()
    hero = FakeUnit(w, 1, 'hero', sid=540)
    hero.m_ModHero = 540
    hero.m_Grade = 5                                      # mod 英雄始终满级：等级被动全部生效
    hero.m_TalentCon = Talents(levels)
    return hero


def lv(key, level):
    return {M().AWK[key]: level} if level else {}


class Sk(object):
    def __init__(self, hero, sid, att=60000):
        self.m_Cache, self.m_Update = {'Att': att}, {}
        self.m_Base = {'AID': hero.m_ID, 'pfid': sid}
        self.m_Game, self.m_HaltRS, self._h = hero.m_Game, None, hero
        self.dealt = []

    def GetAttack(self):
        return self._h


class Node(object):
    """节点类的替身：满蓄力、朝 +x；deal / deal_to 记在技能对象上。"""
    @classmethod
    def charge(cls, sk):
        return 1.0

    @classmethod
    def direction(cls, sk):
        return (1.0, 0.0, 0.0)

    @classmethod
    def origin(cls, sk):
        return (0.0, 0.0, 0.0)

    @classmethod
    def gauge(cls, sk, name):
        return 1.0          # 仪表量（砸地的浮空加成）：在地面上放 = 1 倍（高度换算见 test_example_brawler）

    @classmethod
    def deal(cls, sk, mult=None, explosion=None):
        sk.dealt.append(('deal', round(mult, 6)))

    @classmethod
    def deal_to(cls, sk, victim, att=None, explosion=None):
        sk.dealt.append(('deal_to', getattr(victim, 'm_ID', victim), round(att, 6), explosion))


class FakeFx(object):
    """技能回调用到的 fx 的替身：查询类按构造参数回答，效果类记下调用。"""
    def __init__(self, victim=None, controlled=None, left=0.0, charges=None, roll=True, icd=True, once=True, near=()):
        self.v, self.controlled, self.left, self.charges = victim, controlled, left, dict(charges or {})
        self.roll, self.icd, self.once, self.near = roll, icd, once, list(near)
        self.calls = []

    def _rec(self, name, *a, **k):
        self.calls.append((name, a, k))
        return True

    def victim(self, sk):
        return self.v

    def is_controlled(self, v):
        return self.controlled

    def airborne(self, sk):
        return False

    def overshield(self, who, amount, time, source=None, on_expire=None, on_break=None):
        self._rec('overshield', amount, time, source=source)
        return amount

    def overshield_left(self, who, source=None):
        return self.left

    def charges_left(self, who, sid=None):
        return self.charges.get(sid, 1)

    def internal_cooldown(self, who, key, seconds):
        self._rec('icd', key, seconds)
        return self.icd

    def once_per_control(self, v, key):
        return self.once

    def chance(self, p):
        self._rec('chance', p)
        return self.roll

    def enemies_near(self, who, radius, center=None, exclude=()):
        self._rec('near', radius)
        return list(self.near)

    def area(self, who, radius, amount):
        self._rec('area', radius, amount)
        return list(self.near)

    def __getattr__(self, name):                     # knockback / stun / launch / refund_* / advance_recharge / invulnerable / untargetable …
        if name.startswith('_'):
            raise AttributeError(name)
        return lambda *a, **k: self._rec(name, *a, **k)

    def named(self, name):
        return [c for c in self.calls if c[0] == name]


class Damage(object):
    """cl_action 的替身：PerformDamage 记下 Att；kill=True 时这一下打死受击者。"""
    def __init__(self, victim=None, kill=False):
        self.calls, self.victim, self.kill = [], victim, kill

    def PerformDamage(self, sk, d):
        self.calls.append(d['Att'])
        if self.kill and self.victim is not None:
            self.victim.dead = True


@pytest.fixture
def brawler(game, finder_mod, tmp_path, monkeypatch):
    _boot(game, finder_mod, tmp_path)
    mod = M()

    def setup(levels=None, rage=0.0, **fxkw):
        hero = hero_with(levels or {})
        mob = FakeUnit(hero.m_Game, 5, 'monster', hp=100000)
        fxkw.setdefault('victim', mob)
        kill = fxkw.pop('kill', False)
        f = FakeFx(**fxkw)
        dmg = Damage(fxkw['victim'], kill=kill)
        monkeypatch.setattr(mod, 'fx', f)
        monkeypatch.setattr(mod, 'cl_action', dmg)
        if rage:
            importlib.import_module('gfmod._resource').set_value(hero, 'rage', rage, 'test')
        return hero, mob, f, dmg
    return mod, setup


def hit(owner, name, node, sk):
    """作者写的节点 / 技能回调（classmethod）用替身节点类调。"""
    return owner.__dict__[name].__func__(node, sk)


# ---- 结构：每棵树 2A + 2B + 2C ----

def test_layout_three_classes_per_tree(game, finder_mod, tmp_path):
    _boot(game, finder_mod, tmp_path)
    mod = M()
    specs = A().g_Specs
    assert sorted(specs) == sorted(mod.AWK.values()) and len(specs) == 18
    assert not {18503, 18508, 18521, 18531} & set(specs)                     # 停用的号不复用；不碰等级被动 / 自带被动的号
    for tree in (1, 2, 3):
        mine = [s for s in specs.values() if s['tree'] == tree]
        kinds = sorted((s['max_level'], s['weight']) for s in mine)
        assert kinds == [(1, 6), (1, 6), (3, 9), (3, 9), (3, 10), (3, 10)], (tree, kinds)
    assert A().choose_weights(540)[1][18513] == 6


# ---- 树 1 拳劲 ----

@pytest.mark.parametrize('level', [0, 1])
def test_leverage_collisions_and_wall(brawler, level):
    mod, setup = brawler
    hero, mob, f, dmg = setup(lv('leverage', level))
    sk = Sk(hero, 9081)
    mod._fist_strike(Node, sk)
    att = dmg.calls[0]
    assert att == int(60000 * 2.0)                                          # 满蓄力拳击 = 技能 Att × 2.0
    kw = f.named('knockback')[0][2]
    if level:
        assert kw['hit_others'] == {'att': att * 0.5, 'stun': 0.6, 'radius': 2.5} and kw['wall_att'] == 60000
    else:
        assert kw['hit_others'] is None and kw['wall_att'] == 30000


@pytest.mark.parametrize('level,dead,refund', [(0, True, False), (1, True, True), (1, False, False)])
def test_rebound_resets_fist_on_kill(brawler, level, dead, refund):
    mod, setup = brawler
    hero, mob, f, dmg = setup(lv('rebound', level), kill=dead)
    mod._fist_strike(Node, Sk(hero, 9081))
    assert [c[1][1] for c in f.named('refund_charge')] == ([9081] if refund else [])
    assert bool(f.named('icd')) == refund


@pytest.mark.parametrize('level,knock,pierce', [(0, 1.0, False), (1, 1.1, False), (2, 1.2, False), (3, 1.35, True)])
def test_mountain_step_each_level(brawler, level, knock, pierce):
    mod, setup = brawler
    hero, mob, f, dmg = setup(lv('mountain_step', level))
    sk = Sk(hero, 9081)
    hit(mod.CollapsingFist.Dash, 'Hit', Node, sk)                           # 冲刺命中：只有满级（贯穿）才在冲刺里出拳
    assert bool(dmg.calls) == pierce and (5 in sk.m_Cache.get('gf_pierced', ())) == pierce
    hit(mod.CollapsingFist.Punch, 'Hit', Node, sk)                          # 拳击：贯穿时已经打过的不再打
    assert len(dmg.calls) == 1
    assert f.named('knockback')[-1][2]['distance'] == pytest.approx(14.0 * knock)
    vals = A().adjust_node(hero, 9081, 'Dash', {'distance': 18.0, 'stop_on_hit': True})   # mods（两层同一公式）
    assert vals['distance'] == pytest.approx(18.0 * [1, 1.15, 1.3, 1.5][level]) and vals['stop_on_hit'] is (not pierce)


@pytest.mark.parametrize('level', [0, 1, 2, 3])
def test_chain_force_each_level(brawler, level):
    mod, setup = brawler
    hero, mob, f, dmg = setup(lv('chain_force', level), controlled='knock', charges={9083: 0})
    sk = Sk(hero, 9082)
    mod._on_hit(sk, 9082)
    mod._on_hit(sk, 9082)                                                   # 同一次施放打第二个：不再减
    cut = [None, 0.4, 0.7, 1.0][level]
    got = [(c[2]['sid'], c[1][1]) for c in f.named('refund_cooldown')]
    assert got == ([(9081, cut), (9083, cut)] if level else [])            # 其余两个主要技能
    assert [c[1][1] for c in f.named('refund_charge')] == ([9083, 9083] if level == 3 else [])   # 满级刷新冲天拳（内置冷却由 fx 管：替身总说好了）
    hero, mob, f, dmg = setup(lv('chain_force', level), controlled=None)
    mod._on_hit(Sk(hero, 9081), 9081)
    assert f.named('refund_cooldown') == [] and f.named('refund_charge') == []          # 没受控：不触发
    hero, mob, f, dmg = setup(lv('chain_force', level), controlled='stun', charges={9083: 1})
    mod._on_hit(Sk(hero, 9084), 9084)                                       # 终结技命中：三个主要技能都减；冲天拳没在冷却：不刷新
    assert [c[2]['sid'] for c in f.named('refund_cooldown')] == ([9081, 9082, 9083] if level else []) and f.named('refund_charge') == []


@pytest.mark.parametrize('level,mul', [(0, 1.0), (1, 0.85), (2, 0.7), (3, 0.55)])
def test_single_breath_charge_time(brawler, level, mul):
    mod, setup = brawler
    hero, _, _, _ = setup(lv('single_breath', level))
    t = A().totals_of(hero).get(('skill', 9081, 'charge_time'))
    assert importlib.import_module('gfmod._skillspec').mod_value(1.0, t) == pytest.approx(mul)


@pytest.mark.parametrize('level', [0, 1, 2, 3])
def test_earth_split_each_level(brawler, level):
    mod, setup = brawler
    hero, mob, f, dmg = setup(lv('earth_split', level))
    hit(mod.GroundSlam.Impact, 'Hit', Node, Sk(hero, 9082, att=50000))
    assert f.named('stun')[0][2]['time'] == pytest.approx(0.9 + [0, 0.3, 0.6, 0.9][level])
    vals = A().adjust_node(hero, 9082, 'Impact', {'radius': 9.5, 'near': 1.8})
    assert vals['radius'] == pytest.approx(9.5 * [1, 1.1, 1.2, 1.3][level]) and vals['near'] == pytest.approx(1.8 * [1, 1.1, 1.2, 1.3][level])


# ---- 树 2 炮火 ----

@pytest.mark.parametrize('level,controlled,once,boom', [(0, 'knock', True, False), (1, None, True, False), (1, 'stun', False, False), (1, 'launch', True, True)])
def test_detonate(brawler, level, controlled, once, boom):
    mod, setup = brawler
    w = FakeGame()
    near = [FakeUnit(w, 11, 'monster'), FakeUnit(w, 12, 'monster')]
    hero, mob, f, dmg = setup(lv('detonate', level), controlled=controlled, once=once, near=near)
    sk = Sk(hero, 9091)
    hit(mod.HandCannon.Shot, 'Hit', Node, sk)
    blasts = [d for d in sk.dealt if d[0] == 'deal_to']
    assert blasts == ([('deal_to', 11, 3.0, True), ('deal_to', 12, 3.0, True)] if boom else [])     # 一发全中的 25% = 3 颗，按爆炸结算
    assert [c[1][0] for c in f.named('near')] == ([3.5] if boom else [])


@pytest.mark.parametrize('level', [0, 1])
def test_scavenge(brawler, level):
    mod, setup = brawler
    hero, mob, f, dmg = setup(lv('scavenge', level))
    mob.dead = True
    hit(mod.HandCannon.Shot, 'Hit', Node, Sk(hero, 9091))                   # 手炮击杀：返还 1 发
    assert [c[1][1] for c in f.named('refund_charge')] == ([9091] if level else [])
    sk = Sk(hero, 9083)
    mod._on_hit(sk, 9083)
    mod._on_hit(sk, 9083)                                                   # 主要技能命中：推进手炮正在恢复的那一发，每次施放一次
    mod._on_hit(Sk(hero, 9091), 9091, guard=False)                         # 手炮自己的命中不算
    assert [(c[1][1], c[1][2]) for c in f.named('advance_recharge')] == ([(9091, 0.15)] if level else [])


@pytest.mark.parametrize('level', [0, 1, 2, 3])
def test_magazine_each_level(brawler, level):
    mod, setup = brawler
    hero, mob, f, dmg = setup(lv('magazine', level), charges={9091: 0})
    t = A().totals_of(hero).get(('skill', 9091, 'charges'))
    assert importlib.import_module('gfmod._skillspec').mod_value(4, t) == 4 + level
    hit(mod.HandCannon, 'Start', Node, Sk(hero, 9091))                      # 打空了：满级下一发恢复减半
    assert [c[1][2] for c in f.named('advance_recharge')] == ([0.5] if level == 3 else [])
    hero, mob, f, dmg = setup(lv('magazine', level), charges={9091: 2})
    hit(mod.HandCannon, 'Start', Node, Sk(hero, 9091))                      # 没打空：不推进
    assert f.named('advance_recharge') == []


@pytest.mark.parametrize('level', [0, 1, 2, 3])
def test_gun_kinship_each_level(brawler, level):
    mod, setup = brawler
    hero, mob, f, dmg = setup(lv('gun_kinship', level))
    sk = Sk(hero, 9091)
    sk.m_Cache['DebuffFactor'] = 100
    hit(mod.HandCannon.Shot, 'Hit', Node, sk)
    hit(mod.HandCannon.Shot, 'Hit', Node, sk)                               # 第二颗：元素累积只提高一次（这次施放）
    assert sk.dealt == [('deal', [1.0, 1.15, 1.3, 1.45][level])] * 2
    assert sk.m_Cache['DebuffFactor'] == [100, 120, 140, 160][level]
    hit(mod.HandCannon, 'Start', Node, Sk(hero, 9091))                      # 满级：25% 几率这一发不耗充能（替身的骰子总中）
    assert [c[1][0] for c in f.named('chance')] == ([0.25] if level == 3 else [])
    assert [c[1][1] for c in f.named('refund_charge')] == ([9091] if level == 3 else [])


@pytest.mark.parametrize('level,mul', [(0, 1.0), (1, 0.9), (2, 0.8), (3, 0.7)])
def test_quick_reload(brawler, level, mul):
    mod, setup = brawler
    hero, _, _, _ = setup(lv('quick_reload', level))
    t = A().totals_of(hero).get(('skill', 9091, 'cooldown'))
    S = importlib.import_module('gfmod._skillspec')
    assert S.mod_value(0.8, t) == pytest.approx(0.8 * mul * 0.9)            # 等级被动"炮膛精修"（满级英雄全部生效）再乘 0.9


@pytest.mark.parametrize('level', [0, 1, 2, 3])
def test_dense_barrage(brawler, level):
    mod, setup = brawler
    hero, _, _, _ = setup(lv('dense_barrage', level))
    vals = A().adjust_node(hero, 9091, 'Shot', {'pellets': 12, 'spread': 4.5})
    assert vals['pellets'] == 12 + 2 * level and vals['spread'] == pytest.approx(4.5 * [1, 0.9, 0.8, 0.7][level])


# ---- 树 3 怒意 ----

@pytest.mark.parametrize('level', [0, 1, 2, 3])
def test_iron_cloth_shield_and_shockwave(brawler, level):
    mod, setup = brawler
    w = FakeGame()
    hero, mob, f, dmg = setup(lv('iron_cloth', level), near=[FakeUnit(w, 11, 'monster')])
    sk = Sk(hero, 9081)
    mod._on_hit(sk, 9081)
    amount, time = f.named('overshield')[0][1]
    assert (amount, time) == (20 + [0, 5, 10, 15][level], 4.0 + [0, 1, 2, 3][level]) and f.named('overshield')[0][2]['source'] == 'iron_shirt'
    mod._guard_broken(hero)                                                 # 满级：被打光时冲击波（伤害 + 向外震退）
    assert [c[1] for c in f.named('area')] == ([(6, 400)] if level == 3 else [])
    assert [c[2]['victim'].m_ID for c in f.named('knockback')] == ([11] if level == 3 else [])


@pytest.mark.parametrize('level', [0, 1])
def test_golden_bell_with_real_shield(game, finder_mod, tmp_path, level):
    # 真的 fx：硬气功护盾（source="iron_shirt"）在身上时受伤 -20%（take_damage 的受击方系数）；到期时没打掉部分的一半转拳意（每次最多 15）
    _boot(game, finder_mod, tmp_path)
    mod = M()
    hero = hero_with(lv('golden_bell', level))
    hero.m_Shield = 5000
    hero.AddPerform(18531, 1)
    R = importlib.import_module('gfmod._resource')
    D = importlib.import_module('cl_commondefines')
    mob = FakeUnit(hero.m_Game, 5, 'monster')
    d = send(hero, 'MSG_WAR_RECEIVEDAMED', damage_msg(mob, hero, 1000))
    assert d['DamFactor'][D.OBJ_VICTIM] == {}                               # 没有护盾：不减
    sk = Sk(hero, 9082)
    hero.m_Game.objects[6] = FakeUnit(hero.m_Game, 6, 'monster')
    for vid in (5, 6):                                                       # 一次施放打中两个敌人：两份，同一帧到期（平台合成一份）
        sk.m_Update['CurVID'] = vid
        mod._on_hit(sk, 9082)
    assert mod.fx.overshield_left(hero, 'iron_shirt') == 40
    d = send(hero, 'MSG_WAR_RECEIVEDAMED', damage_msg(mob, hero, 1000))
    assert list(d['DamFactor'][D.OBJ_VICTIM].values()) == ([(0, -2000, 0)] if level else [])
    hero.TrueModifyExcessAttr('Shield', -1000, 0)                           # 被打掉 10
    hero.m_Game.seconds(4.1)
    assert R.value(hero, 'rage') == (15.0 if level else 0.0)               # 剩 30 的一半 = 15（封顶 15）
    assert hero.ExcessShield() == 0


@pytest.mark.parametrize('level,mode,rage,left,grant', [(1, 'fist', 100, 0, True), (0, 'fist', 100, 0, False), (1, None, 100, 0, False),
                                                        (1, 'fist', 99, 0, False), (1, 'fist', 100, 5, False)])
def test_embers_conditions(brawler, level, mode, rage, left, grant):
    mod, setup = brawler
    hero, mob, f, dmg = setup(lv('embers', level), rage=rage, left=left)
    if mode:
        setattr(hero, importlib.import_module('gfmod._mode').ATTR, mode)
    ctx = types.SimpleNamespace(owner=importlib.import_module('gfmod._ctx').Unit(hero))
    mod.IronShirt.__dict__['embers'].fn(mod.IronShirt, ctx)
    assert [c[1][:2] for c in f.named('overshield')] == ([(40, 4)] if grant else [])


def test_embers_with_real_timer(game, finder_mod, tmp_path):
    # 真的被动周期（@every 1 秒）+ 真的临时护盾：拳意满、拳法形态、身上没有硬气功护盾 -> 补 40 点（铁布衫 3 级再 +15 点、+3 秒）
    _boot(game, finder_mod, tmp_path)
    mod = M()
    hero = hero_with({**lv('embers', 1), **lv('iron_cloth', 3)})
    hero.AddPerform(18531, 1)
    setattr(hero, importlib.import_module('gfmod._mode').ATTR, 'fist')
    importlib.import_module('gfmod._resource').set_value(hero, 'rage', 100, 'test')
    hero.m_Game.seconds(1.1)
    assert mod.fx.overshield_left(hero, 'iron_shirt') == 55
    hero.m_Game.seconds(3.0)
    assert mod.fx.overshield_left(hero, 'iron_shirt') == 55                 # 还有：不叠
    hero.m_Game.seconds(5.0)                                               # 7 秒到期后下一次检查又补上
    assert mod.fx.overshield_left(hero, 'iron_shirt') == 55 and hero.ExcessShield() == 5500


@pytest.mark.parametrize('level', [0, 1, 2, 3])
def test_seething_each_level(brawler, level):
    mod, setup = brawler
    hero, mob, f, dmg = setup(lv('seething', level))
    assert A().resource_gain_mul(hero, 'rage') == pytest.approx([1.0, 1.25, 1.5, 1.8][level])
    hit(mod.Cataclysm, 'Start', Node, Sk(hero, 9084))                       # 满级：放出后保留 30 点（花费在 Start 之前已扣）
    assert importlib.import_module('gfmod._resource').value(hero, 'rage') == (30.0 if level == 3 else 0.0)


@pytest.mark.parametrize('level', [0, 1, 2, 3])
def test_skyfall_each_level(brawler, level):
    mod, setup = brawler
    hero, mob, f, dmg = setup(lv('skyfall', level))
    hit(mod.Cataclysm, 'Start', Node, Sk(hero, 9084))
    assert f.named('invulnerable')[0][1][1] == pytest.approx(6.0 + [0, 1.0, 1.5, 2.0][level])     # 悬停加长，免伤跟着
    hit(mod.Cataclysm.Impact, 'Hit', Node, Sk(hero, 9084))
    assert dmg.calls == [int(60000 * 4.0 * [1, 1.2, 1.4, 1.6][level])]
    vals = A().adjust_node(hero, 9084, 'Aim', {'mark': 7.0, 'time': 4.0})
    assert vals['mark'] == pytest.approx(7.0 * [1, 1.15, 1.3, 1.45][level]) and vals['time'] == pytest.approx(4.0 + [0, 1.0, 1.5, 2.0][level])


@pytest.mark.parametrize('level', [0, 1, 2, 3])
def test_overflow_each_level(brawler, level):
    mod, setup = brawler
    hero, mob, f, dmg = setup(lv('overflow', level), rage=100)
    assert mod._overflow(Sk(hero, 9081)) == pytest.approx([1.0, 1.1, 1.2, 1.3][level])
    hero, mob, f, dmg = setup(lv('overflow', level), rage=99)
    assert mod._overflow(Sk(hero, 9081)) == 1.0                              # 拳意不满：没有


def test_guard_once_per_enemy_per_cast(brawler):
    # 硬气功：同一次施放对同一个敌人只给一次；另一个敌人再给；下一次施放重新算；手炮（guard=False）不给
    mod, setup = brawler
    hero, mob, f, dmg = setup()
    sk = Sk(hero, 9081)
    mod._on_hit(sk, 9081)
    mod._on_hit(sk, 9081)
    f.v = FakeUnit(hero.m_Game, 6, 'monster')
    mod._on_hit(sk, 9081)
    mod._on_hit(Sk(hero, 9081), 9081)
    mod._on_hit(Sk(hero, 9091), 9091, guard=False)
    assert [c[1] for c in f.named('overshield')] == [GUARD_BASE] * 3
