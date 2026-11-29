"""示例 example_ember（被动与状态的验收内容）：按 mod 的方式加载（_boot），再在假战场里走一遍：
建英雄（包过的 CBaseHero.InitHero）时三个被动授予原版英雄、命中概率上灼烧、暴击必上、叠层与周期伤害（来源 = 英雄）、受击后护体（减伤系数）、击杀回血（精英多回）。"""
import importlib
import os

from fakeworld import FakeGame, FakeUnit, damage_msg, send
from test_boot import session
from test_patch import add_mods

MODKIT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
EMBER = os.path.join(MODKIT, 'examples', 'example_ember')


def _files():
    with open(os.path.join(EMBER, 'logic', 'ember.py'), encoding='utf-8') as f:
        return {'ember.py': f.read()}


class Hero(FakeUnit):
    def GetInitWeaponSID(self):            # 假游戏的 CBaseHero.InitHero 要它（开局武器）
        return 1202


def test_example_ember(game, finder_mod, tmp_path):
    mods = add_mods(tmp_path, finder_mod, [('example_ember', _files())])
    st = game.gfmod._boot(session(mods))
    assert st['ok'], st['error']
    assert st['heroes'] == [] and 'cl_hero.CBaseHero.InitHero' in st['wraps']
    assert sorted(st['inspect_passives']) == ['18601', '18602', '18603'] and sorted(st['inspect_states']) == ['51001', '51002']
    assert st['inspect_states']['51001']['in_g_State'] and st['inspect_passives']['18601']['heroes'] == []

    w = FakeGame()
    hero = Hero(w, 1, 'hero', hp=10000, sid=205)
    mob = FakeUnit(w, 5, 'monster', pos=(3.0, 0.0, 0.0), hp=100000)
    elite = FakeUnit(w, 6, 'elite', pos=(4.0, 0.0, 0.0), hp=100000)
    game.cl_hero.CBaseHero.InitHero(hero, 1, 1, 205)      # 游戏建原版英雄 205：示例包的那一层在原函数之后 grant 三个被动
    assert sorted(hero.m_Perform.m_Perform) == [18601, 18602, 18603]
    assert hero.QueryAttr('HPMax') == 10800 and hero.QueryAttr('MoveSpeed') == 525

    S = importlib.import_module('gfmod._state')
    importlib.import_module('gfmod._effect').g_Rng.seed(3)
    for _ in range(20):
        send(hero, 'MSG_WAR_ATTACK', damage_msg(hero, mob, 1000), sub=1)
    n = S.stacks(mob, 51001)
    assert 1 <= n <= 5                                     # 30% 概率，夹到 5 层
    assert mob.QueryAttr('MoveSpeed') == 500 * (10000 - 500 * n) // 10000
    before = S.stacks(elite, 51001)
    send(hero, 'MSG_WAR_RECEIVEDAM', damage_msg(hero, elite, 1000, weak=True), sub=1)       # 打中弱点必上一层
    assert S.stacks(elite, 51001) == before + 1
    del mob.damage_taken[:]
    w.seconds(1.0)
    assert mob.damage_taken and mob.damage_taken[0][0] == 1 and mob.damage_taken[0][1] == 2000 * n     # 20 × 层数（面板）= 内部 ×100，伤害归英雄
    w.seconds(5.0)
    assert S.stacks(mob, 51001) == 0 and mob.QueryAttr('MoveSpeed') == 500                             # 到期，移速恢复

    send(hero, 'MSG_WAR_REVTOTALDAM', {'AID': 5, 'CurVID': 1, 'TotalDam': [0, 0, 300], 'ExcessChange': [], 'DeductionDamage': 0})
    assert S.stacks(hero, 51002) == 1 and list(hero.m_BaseRecvDamRatio.values()) == [(0, -2500, 0)] and hero.QueryAttr('RShield') == 15
    w.seconds(3.1)
    assert S.stacks(hero, 51002) == 0 and not hero.m_BaseRecvDamRatio

    hero.m_HP = 4000
    send(hero, 'MSG_WAR_KILL', {'VID': 5, 'AID': 1}, sub=1)
    assert hero.m_HP == 4540                               # 5% of 10800
    send(hero, 'MSG_WAR_KILL', {'VID': 6, 'AID': 1}, sub=1)
    assert hero.m_HP == 4540 + 540 + 1080                  # 精英：再回 10%
