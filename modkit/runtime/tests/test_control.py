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
    del snet.g_Sent[:]
    fn()
    assert st.g_Added == []                                              # 不再加原版禁锢状态（它带锁链表现）
    assert m.m_ImmobilizeSource.get('gfmod_stun') and m.timers['gfmod_stun_end'][1] == 22   # 定身 0.9 秒 = 22 帧
    assert ('ActionSM', 5, 1, 'gfmod:stun:0.90', 0.0) in snet.g_Sent     # 客户端画眩晕星星
    assert any(x[0] == 'Struck' for x in snet.g_Sent)                    # 通用受击动作
    m.timers['gfmod_stun_end'][0]()
    assert not m.m_ImmobilizeSource.get('gfmod_stun')
    boss = FakeMonster(iID=9, fight=importlib.import_module('cl_commondefines').WARRIOR_BOSS)
    skill.m_Game.objects[9] = boss
    assert fx.stun(skill, victim=9, time=0.9) is False
    with pytest.raises(ValueError):
        fx.stun(skill, time=0)
    with pytest.raises(ValueError):
        fx.stun(skill, time=0.9, style='chains')


def test_stun_style_none_and_knock_ends_stun(game):
    skill, m, snet = _knock_setup(game, pos=(2.0, 0.0, 0.0))
    fx = game.gfmod.fx
    assert fx.stun(skill, time=1.0, style='none', anim=False)
    assert m.m_ImmobilizeSource.get('gfmod_stun') and not [x for x in snet.g_Sent if x[0] == 'ActionSM']
    assert fx.knockback(skill, dir=(1, 0, 0), distance=6.0, time=0.4, stun=0.1)    # 击退打到眩晕中的怪：眩晕结束，照常推
    assert not m.m_ImmobilizeSource.get('gfmod_stun') and ('ActionSM', 5, 1, 'gfmod:stun:0.00', 0.0) in snet.g_Sent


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


def test_pellet_dirs_pattern(game):
    S = importlib.import_module('gfmod._skillspec')
    d = S.pellet_dirs((0, 0, 2), 12, 5.0)
    assert len(d) == 12 and d[0] == pytest.approx((0.0, 0.0, 1.0))
    import math
    ang = [math.degrees(math.acos(max(-1, min(1, v[2])))) for v in d]
    assert max(ang) == pytest.approx(5.0, abs=1e-6) and all(a <= 5.0 + 1e-6 for a in ang)
    assert d[5] == pytest.approx((0.04961, -0.03156, 0.99827), abs=1e-4)     # 与客户端 SkillMath.PelletDir 同一公式（loader.tests 用同一组数）
    assert S.cone_contains((0, 0, 0), (0, 0, 1), (0.5, 0, -1.0), 9.0, 120.0, 1.5)      # 近身圈（身后）
    assert S.cone_contains((0, 0, 0), (0, 0, 1), (2.0, 0, 8.0), 9.0, 120.0, 1.5)
    assert not S.cone_contains((0, 0, 0), (0, 0, 1), (6.0, 0, 1.0), 9.0, 120.0, 1.5)    # 半角外
    assert not S.cone_contains((0, 0, 0), (0, 0, 1), (0, 0, 9.5), 9.0, 120.0, 1.5)      # 太远


class RayGame(FakeGame):
    def __init__(self, hits):
        super().__init__()
        self.hits = hits
        self.rays = []

    def Scene_RaycastSingle(self, scene, a, b, mask, d):
        self.rays.append((a, b))
        return self.hits(len(self.rays) - 1, a, b)


def test_shotgun_pellets_logic(game):
    from test_skill import apply, declare_skill, module
    declare_skill(game, nodes=[('Shot', 'RayCast', {'pellets': 12, 'spread': 5.0, 'falloff': 0.5, 'distance': 40.0})])
    apply(game)
    oMod = module(game, 9081)
    near, far = FakeMonster(iID=11), FakeMonster(iID=12)
    g = RayGame(lambda k, a, b: (11, (0, 0, 4.0), (0, 1, 0)) if k < 8 else ((12, (0, 0, 40.0), (0, 1, 0)) if k < 10 else (-1, None, None)))
    g.objects.update({11: near, 12: far})
    skill = FakeSkill(net={0: {'Start': (0, 0, 0), 'End': (0, 0, 40)}}, game=g)
    skill.m_Base = {'AID': 7, 'Scene': 1}
    oCls = oMod.CCartoon0

    oMod.Action(skill)
    del skill.m_NetReceive[0]                             # 实机：节点结束时节点数据已经不在了，要用 InitSuccess 时记下的起点
    S = importlib.import_module('gfmod._skill')
    skill.m_Update['CurVID'] = 11
    oCls.Hit(skill)                                        # 游戏自己的中心射线命中：霰弹模式下不算
    assert S._cache(skill)['hits'].get(0, 0) == 0
    oCls.End(skill)
    assert len(g.rays) == 12
    assert S._cache(skill)['hits'][0] == 10               # 逐发结算：8 发打中近处的、2 发打中远处的
    assert S._cache(skill)['pellet_scale'] == 1.0


def test_air_flag_scales_logic_speed(game):
    from test_skill import apply, declare_skill, module
    declare_skill(game, nodes=[('Dash', 'WinkPos', {'distance': 6.0, 'speed': 30.0, 'air_speed_scale': 1.3})])
    apply(game)
    oMod = module(game, 9081)
    S = importlib.import_module('gfmod._skillspec')
    skill = FakeSkill(net={0: {'End': (0, 0, 6), 'Dict': {S.AIR_KEY: 1}}})
    oMod.Action(skill)
    assert skill.m_Shown[0][1][1] == pytest.approx(39.0)  # 30 x 1.3：两层同一个速度


def test_move_diag_logs_stop_and_reject(game, tmp_path):
    hooks = importlib.import_module('gfmod._hooks')
    md = importlib.import_module('gfmod._movediag')
    log = importlib.import_module('gfmod._log')
    assert md.install()
    hooks.reinstall()
    cc = importlib.import_module('cl_movectrl.clientctrl')
    lines = []
    orig = log.write
    log.write = lambda s: lines.append(s)
    try:
        class Owner:
            m_PlayerID = 3
            m_Scene = 1
            safe = False

            class m_Game:
                @staticmethod
                def Scene_IsSafePos(scene, a, b):
                    return False

            def GetPos(self):
                return (1.0, 2.0, 3.0)

        mgr = cc.CClientCtrlMgr()
        assert mgr.Stop(Owner(), 'startfail (1,2,3) (9,9,9)')
        assert mgr.stops == ['startfail (1,2,3) (9,9,9)']
        assert cc.CCtrlInterface().CheckMoveAttr(mgr, Owner(), {'Pos': (0, 0, 0), 'TotDisp': (0, 5, 0)}) is False
    finally:
        log.write = orig
    assert any('GFDIAG move stop player=3 reason=startfail' in s for s in lines)
    assert any('GFDIAG move reject player=3 status=CCtrlInterface safe=False' in s for s in lines)


def test_cone_filter_near_ring_and_front_fan(game):
    from test_skill import apply, declare_skill, module
    declare_skill(game, nodes=[('Cone', 'DirectPos', {'shape': 'cone', 'near': 1.8, 'radius': 9.5, 'angle': 150.0})])
    apply(game)
    oMod = module(game, 9081)
    skill = FakeSkill(net={0: {'Start': (0, 0, 0), 'End': (0, 0, 1)}})
    behind_near = FakeMonster(iID=11, pos=(0.5, 0, -1.2))      # 落点身后 1.3 米：近身圈内
    behind_far = FakeMonster(iID=12, pos=(0.0, 0, -3.0))       # 身后 3 米：不在
    front_far = FakeMonster(iID=13, pos=(2.0, 0, 9.0))         # 前方 9.2 米、偏 12.5 度：在扇形内
    side = FakeMonster(iID=14, pos=(6.0, 0, -0.5))             # 正侧面 6 米：超出 75 度半角
    skill.m_Game.objects.update({11: behind_near, 12: behind_far, 13: front_far, 14: side})
    oMod.Action(skill)
    assert skill.m_Shown[0][1] == ([9.5],)                        # cone 两层按球（半径 = 长度）检测，形状由逻辑层筛
    S = importlib.import_module('gfmod._skill')
    S._cache(skill)['geo'][0] = ((0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
    hits = S._cache(skill)['hits']
    got = []
    for vid in (11, 12, 13, 14):
        before = hits.get(0, 0)
        skill.m_Update['CurVID'] = vid
        oMod.CCartoon0.Hit(skill)
        if hits.get(0, 0) > before:
            got.append(vid)
    assert got == [11, 13]


def test_shotgun_falls_back_to_attacker_center_and_facing(game):
    from test_skill import apply, declare_skill, module
    declare_skill(game, nodes=[('Shot', 'RayCast', {'pellets': 4, 'spread': 3.0, 'distance': 30.0})])
    apply(game)
    oMod = module(game, 9081)
    S = importlib.import_module('gfmod._skill')
    g = RayGame(lambda k, a, b: (11, (a[0], a[1], a[2] + 5), (0, 1, 0)))
    g.objects[11] = FakeMonster(iID=11)
    skill = FakeSkill(net={}, game=g, complete=False)
    skill.m_Base = {'AID': 7, 'Scene': 1}

    class Attack:
        m_ID = 7

        def GetCenterPosition(self):
            return (1.0, 1.0, 1.0)

        def GetFacing(self):
            return (0.0, 0.0, 1.0)

    skill.GetAttack = lambda: Attack()
    assert S.pellet_ray(skill, 0)[2] == 'attacker-facing' and S.pellet_ray(skill, 0)[0] == (1.0, 1.2, 1.0)
    S._cache(skill)['nodes'][0] = {'pellets': 4, 'spread': 3.0, 'distance': 30.0, 'falloff': 1.0}
    S._fire_pellets(oMod.CCartoon0, skill, 9081)
    assert len(g.rays) == 4 and S._cache(skill)['hits'][0] == 4


def test_static_hit_blocks_pellet(game):
    from test_skill import apply, declare_skill, module
    declare_skill(game, nodes=[('Shot', 'RayCast', {'pellets': 3, 'distance': 30.0})])
    apply(game)
    oMod = module(game, 9081)
    S = importlib.import_module('gfmod._skill')
    g = RayGame(lambda k, a, b: (0, (0, 0, 2.0), (0, 0, -1)))          # 先打到墙：ID 0
    skill = FakeSkill(net={0: {'Start': (0, 0, 0), 'End': (0, 0, 30)}}, game=g)
    skill.m_Base = {'AID': 7, 'Scene': 1}
    oMod.Action(skill)
    oMod.CCartoon0.End(skill)
    assert S._cache(skill)['hits'].get(0, 0) == 0


def test_node_nodata_halts_cleanly(game):
    from test_skill import apply, declare_skill, module
    declare_skill(game, nodes=[('Rise', 'JumpAttack', {'toward': 'up', 'speed': 20.0, 'time': 0.2})])
    apply(game)
    oMod = module(game, 9081)
    log = importlib.import_module('gfmod._log')
    lines = []
    orig = log.write
    log.write = lambda s: lines.append(s)
    try:
        skill = FakeSkill(net={0: {'Dict': {}}}, complete=False)          # 客户端只写了蓄力，没调 EnableCtrl：缺 Direction
        oMod.Action(skill)
    finally:
        log.write = orig
    assert any('node-nodata sid=9081 node=0 kind=JumpAttack missing=[\'Direction\']' in s for s in lines), lines
    assert skill.halted == ['gfmod-nodata'] and not skill.m_Shown


@pytest.mark.parametrize('value', [0.0, 1.5, True, 'slow'])
def test_hold_move_scale_validated(game, value):
    from test_skill import declare_skill
    declare_skill(game, hold=True)
    game.gfmod._registry.g_Decls[-1]['meta']['hold_move_scale'] = value
    with pytest.raises(ValueError) as e:
        game.gfmod._skill.collect(game.gfmod._registry.g_Decls[-1])
    assert 'hold_move_scale' in str(e.value)


def test_hold_move_scale_kept_in_spec(game):
    from test_skill import declare_skill
    declare_skill(game, hold=True)
    game.gfmod._registry.g_Decls[-1]['meta']['hold_move_scale'] = 0.45
    assert game.gfmod._skill.collect(game.gfmod._registry.g_Decls[-1])['hold_move_scale'] == 0.45
