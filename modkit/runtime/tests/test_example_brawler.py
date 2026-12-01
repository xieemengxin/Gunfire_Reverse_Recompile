"""示例 example_brawler 的实机第一轮订正：按 mod 的方式加载（_boot），再检查——
自带被动（硬气功：受伤后临时护盾 + 内置冷却；乘势：打受控的敌人增伤）、技能归类（崩拳 / 砸地 / 冲天拳是主要技能）、
手炮按武器伤害结算、等级被动的属性单位（内部 = 面板 ×100）。觉醒见 test_example_brawler_awakens。"""
import importlib

from fakeworld import FakeGame, FakeUnit, damage_msg, send
from test_boot import session
from test_boot import add_mods
from test_skill import _brawler_files, module


def _boot(game, finder_mod, tmp_path):
    mods = add_mods(tmp_path, finder_mod, [('example_brawler', _brawler_files())])
    st = game.gfmod._boot(session(mods))
    assert st['ok'], st['error']
    return st


def test_brawler_tables_categories_and_units(game, finder_mod, tmp_path):
    st = _boot(game, finder_mod, tmp_path)
    assert sorted(st['inspect_passives']) == ['18531', '18532'] and st['inspect_passives']['18531']['heroes'] == [540]
    data = game.cl_hero.GetHeroData(540)
    assert {18531, 18532} <= set(data.m_PerformList)
    lCareer = list(game.hero_pc.g_Hero2HeroCareer[540])
    assert lCareer[0] == 9081 and sorted(lCareer) == [9081, 9082, 9083]               # Career 槽（崩拳，本身就是主要技能，不重复）+ 另两个主要技能
    D = importlib.import_module('cl_commondefines')
    assert [getattr(module(game, s).CPerform, 'm_SubMsg', None) == D.PF_SUBMSG_CAREERPF for s in (9081, 9082, 9083, 9084, 9091)] == [True] * 3 + [False] * 2
    assert module(game, 9091).CPerform.m_UseCurWeapon == 1 and not getattr(module(game, 9084).CPerform, 'm_UseCurWeapon', 0)
    src = _brawler_files()['brawler.py']
    assert '"HPMax", "add": 3000' in src and '"ShieldMax", "add": 2000' in src          # 面板 +30 / +20（内部 ×100）


def test_brawler_fist_mode_allows_switching_weapons_only(game, finder_mod, tmp_path):
    # 拳法形态：切枪不禁（手炮按当前那把算），开火 / 装填 / 开镜 / 武器技能 / 投掷 / 丢枪仍禁
    _boot(game, finder_mod, tmp_path)
    M = importlib.import_module('gfmod._mode')
    F = importlib.import_module('cl_forbid')
    S = importlib.import_module('gfmod._skillspec')
    banned = set(F.g_Rule2Forbid[M.g_Rules['fist']])
    assert not banned & set(S.MODE_FORBID['switch_weapon'])
    for name in ('fire', 'reload', 'aim', 'weapon_skill', 'grenade', 'drop_weapon'):
        assert set(S.MODE_FORBID[name]) <= banned, name


def test_brawler_iron_shirt_and_press(game, finder_mod, tmp_path):
    _boot(game, finder_mod, tmp_path)
    w = FakeGame()
    hero = FakeUnit(w, 1, 'hero', sid=540)
    hero.m_Shield = 5000
    mob = FakeUnit(w, 5, 'monster', hp=100000)
    for iSid in (18531, 18532):
        hero.AddPerform(iSid, 1)
    hurt = {'AID': 5, 'CurVID': 1, 'TotalDam': [0, 0, 300], 'ExcessChange': [], 'DeductionDamage': 0}
    send(hero, 'MSG_WAR_REVTOTALDAM', dict(hurt))
    assert hero.ExcessShield() == 0                          # 缺省 guard_on="none"：受伤不触发；硬气功走技能命中（下面）
    # 技能命中给的那份（每命中一个敌人、同一次施放同一个敌人一次）见 test_example_brawler_awakens.test_guard_once_per_enemy_per_cast
    send(hero, 'MSG_WAR_DEALTOTALDAM', {'AID': 1, 'VID': 5, 'TotalDam': [0, 0, 300]}, sub=1)   # 缺省只在受伤时触发
    fx = importlib.import_module('gfmod._fx')
    D = importlib.import_module('cl_commondefines')
    d = send(hero, 'MSG_WAR_RECEIVEDAM', damage_msg(hero, mob, 1000), sub=1)
    assert d['DamFactor'][D.OBJ_ATTACK] == {}                # 没受控：不加
    st, _ = fx.plan_control(None, 'stun', w.GetFrameNum(), 0, 50)
    setattr(mob, fx.CTRL_ATTR, st)
    d = send(hero, 'MSG_WAR_RECEIVEDAM', damage_msg(hero, mob, 1000), sub=1)
    assert list(d['DamFactor'][D.OBJ_ATTACK].values()) == [(0, 3000, 0)]      # 乘势：+30%


def test_brawler_hand_cannon_scales_with_main_weapon(game, finder_mod, tmp_path, monkeypatch):
    # 手炮：一发（12 颗全中）= 当前手持主武器 1.4 秒的输出（W("DPS")），每颗 = 一发 / 12 × 距离衰减；没有主武器时 = 技能 Att 40000 × 6；形态内切枪后下一发按新的那把
    from test_weapon_damage import FakeHero, FakeWeapon, _fire
    _boot(game, finder_mod, tmp_path)
    oMod = module(game, 9091)
    assert oMod.CPerform.m_UseCurWeapon == 1 and oMod.CPerform._gf_wdamage
    assert oMod.CCartoon0._gf_fixed['damage'] == {'kind': 'weapon', 'base': 'dps', 'scale': 1.4, 'fallback': 6.0}
    A = importlib.import_module('cl_action')
    out = []
    monkeypatch.setattr(A, 'WeaponDamage', lambda oSkill, dW, dA, sendPFMsg=False: out.append((oSkill.m_Cache.get('Att'), oSkill.m_Base.get('Weapon'))))
    gun = FakeWeapon(501)                                    # 1002 铁骑同数值：DPS 80000
    hero = FakeHero(gun)
    M = importlib.import_module('gfmod._mode')
    M.enter(hero, 'fist', 'test')
    _fire(oMod, hero, at=0.0, n=12)
    assert out == [(int(round(80000 * 1.4 / 12)), 501)] * 12
    del out[:]
    gun.attrs['Att'] = 2 * 12800                             # 铭刻把武器攻击翻倍：手炮跟着翻倍
    _fire(oMod, hero, at=0.0, n=1)
    assert out == [(int(round(160000 * 1.4 / 12)), 501)]
    del out[:]
    other = FakeWeapon(502, att=6400)                        # 形态内切到另一把（攻击是 1002 的一半）：下一发就按它
    hero.m_WieldCon.items.append(other)
    hero.m_WieldCon.held = other
    _fire(oMod, hero, at=0.0, n=1)
    assert out == [(int(round(40000 * 1.4 / 12)), 502)]
    del out[:]
    hero.m_WieldCon.held = None                              # 手里没有主武器：固定伤害（技能 Att × 6）
    _fire(oMod, hero, at=0.0, n=1)
    assert out == [(int(round(40000 * 6.0 / 12)), None)]
    M.leave(hero, 'test')


# ---- 毁天灭地：升空 + 悬停期间慢慢回护盾（fx.every_during），悬停结束 / 打断即停；"天崩"延长悬停回得更多 ----

class _UltSkill(object):
    def __init__(self, hero):
        self.m_Cache = {'Att': 60000}
        self.m_Update = {}
        self.m_Base = {'AID': hero.m_ID, 'pfid': 9084}
        self.m_End = []
        self._hero = hero

    def GetAttack(self):
        return self._hero

    def AddEndFunc(self, f):
        self.m_End.append(f)

    def end(self):
        for f in self.m_End:
            f(self)
        self.m_Base = {}


def _ult(game):
    S = importlib.import_module('gfmod._skill')
    d = S.find_decl(9084)
    return d['cls'], d['cls'].__dict__['Aim']


def test_cataclysm_air_shield(game, finder_mod, tmp_path, monkeypatch):
    _boot(game, finder_mod, tmp_path)
    w = FakeGame()
    hero = FakeUnit(w, 1, 'hero', sid=540)                    # ShieldMax 5000（面板 50）
    cls, aim = _ult(game)
    mod = importlib.import_module(cls.__module__)
    cfg = mod.FINALE
    sk = _UltSkill(hero)
    cls.Start.__func__(cls, sk)
    w.seconds(1.0)
    per_sec = 5000 * cfg["air_shield_pct"] / 100.0
    assert abs(hero.Shield() - per_sec) <= 1                  # 一秒回 12%：600（面板 6）
    w.seconds(3.4)                                           # 升空 0.4 + 悬停 4 秒 ≈ 回满 53%
    assert abs(hero.Shield() - per_sec * 4.4) <= 5
    aim.End.__func__(aim, sk)                                # 悬停结束（超时或左键确认）：俯冲开始，停
    before = hero.Shield()
    w.seconds(1.0)
    assert hero.Shield() == before
    hero.m_Shield = 0
    sk2 = _UltSkill(hero)
    cls.Start.__func__(cls, sk2)
    w.seconds(0.5)
    sk2.end()                                                # 被打断 / 死亡：技能对象回收即停
    got = hero.Shield()
    w.seconds(1.0)
    assert got > 0 and hero.Shield() == got


def test_cataclysm_air_shield_longer_with_skyfall(game, finder_mod, tmp_path, monkeypatch):
    # "天崩"把悬停延长（Aim.time 修正）：回盾一直到悬停结束，所以总量更多；这里按悬停时长推进时间，直到 Aim.End
    _boot(game, finder_mod, tmp_path)
    w = FakeGame()
    cls, aim = _ult(game)
    mod = importlib.import_module(cls.__module__)
    cfg = mod.FINALE
    totals = []
    for hover in (cfg["hover_time"], cfg["hover_time"] + mod.AWK_VAL["skyfall"]["hover"][2]):
        hero = FakeUnit(w, len(totals) + 1, 'hero', sid=540, attrs={'ShieldMax': 20000})
        sk = _UltSkill(hero)
        cls.Start.__func__(cls, sk)
        w.seconds(cfg["rise_time"] + hover)
        aim.End.__func__(aim, sk)
        sk.end()
        totals.append(hero.Shield())
    assert totals[1] > totals[0]
    assert abs(totals[0] / 20000.0 - (cfg["rise_time"] + cfg["hover_time"]) * cfg["air_shield_pct"] / 100.0) < 0.02


# ---- 砸地：不击退，原地短暂挑起 + 落地后眩晕（裂地加时） ----

def test_ground_slam_launches_in_place_then_stuns(game, finder_mod, tmp_path, monkeypatch):
    from test_skill import FakeGame as SkillGame, FakeMonster, FakeSkill, module
    _boot(game, finder_mod, tmp_path)
    S = importlib.import_module('gfmod._skill')
    mod = importlib.import_module(S.find_decl(9082)['cls'].__module__)
    fx = importlib.import_module('gfmod._fx')
    snet = importlib.import_module('cl_snetwar')
    for lvl in (0, 3):
        monkeypatch.setattr(mod, 'awaken_level', lambda skill, sid, _l=lvl: _l if sid == mod.AWK["earth_split"] else 0)
        g = SkillGame()
        m = FakeMonster(5, pos=(3.0, 0.0, 0.0))
        g.objects[5] = m
        skill = FakeSkill(game=g)
        skill.m_Update['CurVID'] = 5
        del snet.g_Sent[:]
        module(game, 9082).CCartoon2.Hit(skill)            # Impact
        assert m.pushes == []                              # 没有水平位移（不再 fx.knockback）
        h, t = mod.SLAM["launch_height"], mod.SLAM["launch_time"]
        assert ('ActionSM', 5, 1, 'gfmod:launch:%.2f:%.2f' % (h, t), 0.0) in snet.g_Sent     # 原地短暂挑起（客户端演出浮空）
        assert fx.is_controlled(m) in ('launch', 'stun')   # 受控：乘势 / 连环劲 / 引爆照认
        fn, wait = m.timers['gfmod_stun_start']            # 落地后再晕：等浮空结束
        assert wait >= fx._frames(t)
        fn()
        stun = mod.SLAM["stun"] + (mod.AWK_VAL["earth_split"]["stun"][2] if lvl == 3 else 0.0)
        assert m.timers['gfmod_stun_end'][1] == fx._frames(stun)      # 裂地 3 级 +0.9 秒


# ---- 砸地的浮空加成：松开释放那一刻的离地高度 -> 伤害倍数（gauges 曲线；loader.tests 的 GaugeMath 用同一张表） ----
# (离地高度, 倍数)：地面 1 倍，线性，5 米及以上封顶 1.5 倍；None = 25 米内没有地面（按最远 24.8 米算，封顶）
SLAM_TABLE = [(0.0, 1.0), (1.25, 1.125), (2.5, 1.25), (4.0, 1.4), (5.0, 1.5), (8.0, 1.5), (None, 1.5)]


class _Hero(object):
    def __init__(self, y):
        self.m_ID = 7
        self.y = y

    def GetPos(self):
        return (1.0, self.y, 2.0)


def test_ground_slam_height_bonus_interpolates_and_caps(game, finder_mod, tmp_path, monkeypatch):
    from test_skill import FakeGame as SkillGame, FakeMonster, FakeSkill
    _boot(game, finder_mod, tmp_path)
    S = importlib.import_module('gfmod._skill')
    decl = S.find_decl(9082)
    mod = importlib.import_module(decl['cls'].__module__)
    A = importlib.import_module('cl_action')
    monkeypatch.setattr(mod, 'awaken_level', lambda skill, sid: 0)
    assert (mod.SLAM["air_full"], mod.SLAM["air_max"]) == (5.0, 1.5)
    desc = decl['meta']['desc']                                # 说明写明加成与封顶（数与 SLAM 一致）
    assert "1.5 倍" in desc["SimpleCN"] and "5 米" in desc["SimpleCN"] and "1.5x" in desc["English"] and "5 m" in desc["English"]
    for height, want in SLAM_TABLE:
        ground = 3.0
        monkeypatch.setattr(A, 'g_GroundY', None if height is None else ground)
        g = SkillGame()
        hero = _Hero(ground + (height or 0.0))
        g.objects[7] = hero
        g.objects[5] = FakeMonster(5, pos=(3.0, ground, 0.0))
        skill = FakeSkill(game=g)
        skill.m_Base['pfid'] = 9082
        del A.g_Calls[:]
        module(game, 9082).Action(skill)                       # 松开释放：技能放出的那一刻量高度
        hero.y = ground                                       # 扑向落点、落到地面上之后才结算（用放出时的高度）
        skill.m_Update['CurVID'] = 5
        module(game, 9082).CCartoon2.Hit(skill)                # Impact
        dmg = [c for c in A.g_Calls if c[0] == 'PerformDamage']
        assert dmg and dmg[-1][2]['Att'] == int(1000 * mod.SLAM["att"] * want), (height, want, dmg)
        assert abs(game.gfmod.gauge(skill, 'slam_mult') - want) < 1e-9


def test_gauge_curve_and_probe_shared_rules(game):
    # 两层同一套规则（加载器 GaugeMath 的测试用同一组数）：折线插值两端封顶 / 保底；离地高度 = 向下找到地面的距离 - 0.2（找不到按 25 米）
    Sp = importlib.import_module('gfmod._skillspec')
    curve = [[0.0, 1.0], [5.0, 1.5]]
    for h, want in SLAM_TABLE:
        hh = Sp.height_from_probe(None) if h is None else h
        assert abs(Sp.curve_value(curve, hh) - want) < 1e-12
    assert Sp.curve_value([[0.0, 0.8], [0.5, 1.0], [1.0, 2.0]], 0.75) == 1.5 and Sp.curve_value([[0.0, 0.8], [1.0, 2.0]], -3) == 0.8
    assert [Sp.height_from_probe(d) for d in (0.2, 5.2, 0.0, None, 99.0)] == [0.0, 5.0, 0.0, 24.8, 24.8]
