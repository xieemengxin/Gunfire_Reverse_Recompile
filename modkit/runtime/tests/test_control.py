# 受控状态机：击飞 / 击退 / 击晕的叠加规则（纯函数）与它们在 fx 里的接管
import importlib

import pytest

from test_skill import FakeGame, FakeMonster, FakeSkill, _knock_setup


def F():
    return importlib.import_module('gfmod._fx')


def test_plan_control_rules(game):
    fx = F()
    s1, src = fx.plan_control(None, 'launch', 100, 25, 30, 6.0)
    assert src is None and s1 == {'kind': 'launch', 'land': 125, 'until': 130, 'height': 6.0, 'start': 100}
    s2, src = fx.plan_control(s1, 'knock', 110, 10, 20)          # 击退接管击飞：位移按本次、控制取较长
    assert src == 'launch' and s2['land'] == 120 and s2['until'] == 130 and s2['height'] == 6.0
    s3, src = fx.plan_control(s2, 'stun', 115, 0, 40)            # 击晕不产生位移，保留位移结束帧
    assert src == 'knock' and s3['land'] == 120 and s3['until'] == 155
    s4, src = fx.plan_control(s3, 'launch', 500, 25, 30, 3.0)    # 过期后重新开始
    assert src is None and s4['until'] == 530
    assert fx.stun_start(s1, 110) == 125 and fx.stun_start(s1, 130) == 130 and fx.stun_start(None, 7) == 7


def test_knock_takes_over_launch(game):
    skill, m, snet = _knock_setup(game, pos=(2.0, 0.0, 0.0))
    fx = game.gfmod.fx
    m.m_Game = skill.m_Game
    assert fx.launch(skill, height=6.0, time=1.2)
    assert fx.airborne(skill) and 'gfmod_launch' in m.m_ImmobilizeSource
    del snet.g_Sent[:]
    assert fx.knockback(skill, dir=(1, 0, 0), distance=8.0, time=0.4, stun=0.3, airborne_scale=1.25)
    assert 'gfmod_launch' not in m.m_ImmobilizeSource                  # 击飞的定身先解除，才推得动
    assert m.pushes[0][1] == pytest.approx(25.0)                        # 浮空加成：8 x 1.25 / 0.4
    assert snet.g_Sent[0] == ('ActionSM', 5, 1, 'gfmod:launch:0.60:0.50:k', 0.0)   # 客户端从当前高度重新起弧
    assert fx.ctrl_of(m)['kind'] == 'knock'


def test_stun_waits_for_landing_and_immunity(game):
    skill, m, snet = _knock_setup(game, pos=(2.0, 0.0, 0.0))
    fx = game.gfmod.fx
    st = importlib.import_module('cl_state')
    del st.g_Added[:]
    assert fx.knockback(skill, dir=(1, 0, 0), distance=6.0, time=0.4, stun=0.1)
    assert fx.stun(skill, time=0.9)
    assert st.g_Added == [] and 'gfmod_stun_start' in m.timers           # 还在被推：落地后才晕
    fn, wait = m.timers['gfmod_stun_start']
    assert wait == 10
    fn()
    assert st.g_Added[0][:4] == (5, 33504, 1, 22)                        # 33504 通用限时禁锢，0.9 秒 = 22 帧
    boss = FakeMonster(iID=9, fight=importlib.import_module('cl_commondefines').WARRIOR_BOSS)
    skill.m_Game.objects[9] = boss
    assert fx.stun(skill, victim=9, time=0.9) is False
    with pytest.raises(ValueError):
        fx.stun(skill, time=0)


def test_arc_inner_filter_and_pierce_default(game):
    from test_skill import apply, declare_skill, module
    declare_skill(game, nodes=[('Ray', 'RayCast', {}), ('Arc', 'DirectPos', {'shape': 'arc', 'inner': 1.5, 'radius': 6.0, 'angle': 180.0})])
    apply(game)
    oMod = module(game, 9081)
    skill = FakeSkill(net={0: {'Start': (0, 1, 0), 'End': (0, 1, 10)}, 256: {'Start': (0, 0, 0), 'End': (0, 0, 1)}})
    near, far = FakeMonster(iID=11, pos=(0.5, 0, 0.5)), FakeMonster(iID=12, pos=(0, 0, 4.0))
    skill.m_Game.objects.update({11: near, 12: far})
    oMod.Action(skill)
    assert skill.m_Shown[0][1][0] == 1                                   # 射线缺省能命中 1 个（0 时两层都不处理命中）
    oMod.CCartoon0.End(skill)
    assert skill.m_Shown[1][1] == ([6.0, 2.0, 180.0],)                    # 环扇按扇形检测
    oMod.CCartoon1.InitSuccess(skill, 0, {'ID': 256}) if hasattr(oMod.CCartoon1, 'InitSuccess') else None
    importlib.import_module('gfmod._skill')._cache(skill)['geo'][1] = ((0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
    hits = importlib.import_module('gfmod._skill')._cache(skill)['hits']
    skill.m_Update['CurVID'] = 11
    oMod.CCartoon1.Hit(skill)
    assert hits.get(1, 0) == 0                                           # 内半径以内：不算命中
    skill.m_Update['CurVID'] = 12
    oMod.CCartoon1.Hit(skill)
    assert hits.get(1, 0) == 1
