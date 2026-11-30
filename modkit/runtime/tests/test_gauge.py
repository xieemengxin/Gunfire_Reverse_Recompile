"""技能的仪表量（@skill(gauges=)）：校验、按蓄力 / 离地高度取值、放出时量一次高度、节点类与 gfmod.gauge 两种读法。
客户端（加载器 GaugeMath / ClientGauges）用同一条曲线显示，见 loader.tests 的 CrosshairTests。"""
import importlib

import pytest

from test_skill import FakeGame, FakeSkill, apply, charge_net, declare_skill, module


class _Hero(object):
    def __init__(self, y):
        self.m_ID = 7
        self.y = y

    def GetPos(self):
        return (0.0, self.y, 0.0)


def _declare(game, gauges, hold=False):
    declare_skill(game, hold=hold, nodes=[('Wait', 'Timer', {'time': 0.2})])
    game.gfmod._registry.g_Decls[-1]['meta']['gauges'] = gauges
    apply(game)
    return game.gfmod._registry.g_Decls[-1]


def test_gauges_normalized_into_spec(game):
    d = _declare(game, {'mult': {'from': 'height', 'curve': [[0, 1], [5, 1.5]]}, 'power': {'from': 'charge', 'curve': [(0, 0.8), (1, 2)]}})
    assert d['spec']['gauges'] == {'mult': {'from': 'height', 'curve': [[0.0, 1.0], [5.0, 1.5]]},
                                   'power': {'from': 'charge', 'curve': [[0.0, 0.8], [1.0, 2.0]]}}


def test_no_gauges_is_empty(game):
    declare_skill(game)
    apply(game)
    assert game.gfmod._registry.g_Decls[-1]['spec']['gauges'] == {}


@pytest.mark.parametrize('gauges,msg', [
    ('x', 'gauges 必须是'),
    ({}, 'gauges 必须是'),
    ({'Mult': {'from': 'height', 'curve': [[0, 1], [5, 1.5]]}}, '名字'),
    ({'m': {'from': 'speed', 'curve': [[0, 1], [5, 1.5]]}}, 'from'),
    ({'m': {'from': 'height', 'curve': [[0, 1]]}}, '2–8'),
    ({'m': {'from': 'height', 'curve': [[0, 1], [0, 1.5]]}}, '严格递增'),
    ({'m': {'from': 'height', 'curve': [[0, 1], [5, 'x']]}}, '每个点'),
    ({'m': {'from': 'height'}}, '正好这两项'),
    (dict(('g%d' % i, {'from': 'charge', 'curve': [[0, 0], [1, 1]]}) for i in range(5)), '最多 4'),
])
def test_gauges_invalid(game, gauges, msg):
    declare_skill(game)
    game.gfmod._registry.g_Decls[-1]['meta']['gauges'] = gauges
    with pytest.raises(ValueError, match=msg):
        apply(game)


def test_height_measured_once_when_cast(game, monkeypatch):
    _declare(game, {'mult': {'from': 'height', 'curve': [[0, 1], [5, 1.5]]}})
    A = importlib.import_module('cl_action')
    monkeypatch.setattr(A, 'g_GroundY', 0.0)
    g = FakeGame()
    hero = _Hero(2.5)
    g.objects[7] = hero
    skill = FakeSkill(game=g)
    skill.m_Base['pfid'] = 9081
    module(game, 9081).Action(skill)            # 放出的那一刻量：2.5 米
    hero.y = 0.0                                # 之后落到地面上
    node = module(game, 9081).CCartoon0
    assert node.gauge(skill, 'mult') == 1.25 and game.gfmod.gauge(skill, 'mult') == 1.25
    with pytest.raises(ValueError, match='no gauge'):
        game.gfmod.gauge(skill, 'nope')


def test_height_measured_lazily_without_cast(game, monkeypatch):
    _declare(game, {'mult': {'from': 'height', 'curve': [[0, 1], [5, 1.5]]}})
    A = importlib.import_module('cl_action')
    monkeypatch.setattr(A, 'g_GroundY', None)    # 25 米内没有地面：按最远算，封顶
    g = FakeGame()
    g.objects[7] = _Hero(100.0)
    skill = FakeSkill(game=g)
    assert module(game, 9081).CCartoon0.gauge(skill, 'mult') == 1.5


def test_charge_gauge_uses_charge_ratio(game):
    _declare(game, {'power': {'from': 'charge', 'curve': [[0, 0.8], [1, 2.0]]}}, hold=True)
    skill = FakeSkill(charge_net(0, 500))
    oMod = module(game, 9081)
    oMod.Action(skill)                           # 建第一个节点时读到客户端报的蓄力比例 0.5
    assert abs(oMod.CCartoon0.gauge(skill, 'power') - 1.4) < 1e-9
