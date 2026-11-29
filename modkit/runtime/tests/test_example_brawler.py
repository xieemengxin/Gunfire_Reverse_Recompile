import sys
"""示例 example_brawler 的实机第一轮订正：按 mod 的方式加载（_boot），再检查——
自带被动（硬气功：受伤后临时护盾 + 内置冷却；乘势：打受控的敌人增伤）、技能归类（崩拳 / 砸地 / 冲天拳是主要技能）、
手炮按武器伤害结算、等级被动的属性单位（内部 = 面板 ×100）。"""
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
    assert lCareer[0] == 9090 and sorted(lCareer[1:]) == [9081, 9082, 9083]           # Career 槽（变身）+ 三个主要技能
    D = importlib.import_module('cl_commondefines')
    assert [getattr(module(game, s).CPerform, 'm_SubMsg', None) == D.PF_SUBMSG_CAREERPF for s in (9081, 9082, 9083, 9084, 9091)] == [True] * 3 + [False] * 2
    assert module(game, 9091).CPerform.m_UseCurWeapon == 1 and not getattr(module(game, 9084).CPerform, 'm_UseCurWeapon', 0)
    src = _brawler_files()['brawler.py']
    assert '"HPMax", "add": 3000' in src and '"ShieldMax", "add": 2000' in src          # 面板 +30 / +20（内部 ×100）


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
    mod = [m for n, m in sys.modules.items() if n.startswith('gfmods.example_brawler') and hasattr(m, '_on_hit')][0]
    fxm = mod.fx

    class Skill(object):
        def __init__(self):
            self.m_Cache = {}
    seen = []
    old_v, old_o = fxm.victim, fxm.overshield
    try:
        cur = [mob]
        fxm.victim = lambda sk: cur[0]
        fxm.overshield = lambda sk, amount, time: seen.append((amount, time))
        sk = Skill()
        mod._on_hit(sk); mod._on_hit(sk)                     # 同一次施放打同一个敌人两下（霰弹）：只给一次
        cur[0] = FakeUnit(w, 6, 'monster', hp=100000)
        mod._on_hit(sk)                                      # 另一个敌人：再给一次
        mod._on_hit(Skill())                                 # 下一次施放：重新算
        mod._on_hit(Skill(), guard=False)                    # 手炮（武器）：不算
        assert seen == [(20, 4.0)] * 3
    finally:
        fxm.victim, fxm.overshield = old_v, old_o
    send(hero, 'MSG_WAR_DEALTOTALDAM', {'AID': 1, 'VID': 5, 'TotalDam': [0, 0, 300]}, sub=1)   # 缺省只在受伤时触发
    fx = importlib.import_module('gfmod._fx')
    D = importlib.import_module('cl_commondefines')
    d = send(hero, 'MSG_WAR_RECEIVEDAM', damage_msg(hero, mob, 1000), sub=1)
    assert d['DamFactor'][D.OBJ_ATTACK] == {}                # 没受控：不加
    st, _ = fx.plan_control(None, 'stun', w.GetFrameNum(), 0, 50)
    setattr(mob, fx.CTRL_ATTR, st)
    d = send(hero, 'MSG_WAR_RECEIVEDAM', damage_msg(hero, mob, 1000), sub=1)
    assert list(d['DamFactor'][D.OBJ_ATTACK].values()) == [(0, 3000, 0)]      # 乘势：+30%
