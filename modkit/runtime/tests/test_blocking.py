# 技能之间的阻塞与打断：@skill(blocking=True|False|秒数, cancel_by=[...])
import importlib

import pytest

from test_mode import cast, hero_obj
from test_skill import FakeGame, apply, declare_skill, module


class ClockGame(FakeGame):
    def __init__(self):
        super().__init__()
        self.frame = 100

    def GetFrameNum(self):
        return self.frame


def setup(game, block_a=0.2, cancel_by=None):
    declare_skill(game, sid=9081, key='Z', nodes=[('W', 'Timer', {'time': 1.0})])
    game.gfmod._registry.g_Decls[-1]['meta'].update({'blocking': block_a, 'cancel_by': cancel_by})
    declare_skill(game, sid=9082, key='G', nodes=[('W', 'Timer', {'time': 1.0})])
    apply(game)
    oHero = hero_obj()
    oHero.m_Game = ClockGame()
    return oHero


def cast_at(game, sid, oHero):
    skill = cast(game, sid, oHero, end=False)
    skill.m_Game = oHero.m_Game
    return skill


def test_blocking_window_then_interrupt(game):
    oHero = setup(game, block_a=0.2)
    a = cast_at(game, 9081, oHero)
    importlib.import_module('gfmod._skill').g_Active[oHero.m_ID][id(a)] = (9081, 100, a)   # 开始帧 = 100
    b = game.cl_perform.GetPerformModule(9082)
    oHero.m_Game.frame = 102                                      # 0.08 秒：仍在阻塞窗口（0.2 秒 = 5 帧）
    assert b().CanUse(oHero, {}) == 0
    oHero.m_Game.frame = 106
    assert b().CanUse(oHero, {}) == 1
    cast_at(game, 9082, oHero)
    assert a.halted == ['gfmod-interrupt']                        # 新技能开始：旧技能走 Halt 收尾


def test_blocking_true_until_end_and_cancel_by(game):
    oHero = setup(game, block_a=True, cancel_by=[9082])
    a = cast_at(game, 9081, oHero)
    oHero.m_Game.frame = 475                                      # 19 秒后仍在放（没收到 End；收尾秒数 = max(1 + 2, 20)）
    b = game.cl_perform.GetPerformModule(9082)
    assert b().CanUse(oHero, {}) == 1                             # cancel_by 里的技能任何时候都能打断
    a2 = game.cl_perform.GetPerformModule(9081)
    assert a2().CanUse(oHero, {}) == 0                            # 其它技能（含自己）要等它结束
    module(game, 9081).End(a)
    assert a2().CanUse(oHero, {}) == 1


def test_blocking_false_never_blocks(game):
    oHero = setup(game, block_a=False)
    cast_at(game, 9081, oHero)
    assert game.cl_perform.GetPerformModule(9082)().CanUse(oHero, {}) == 1


@pytest.mark.parametrize('meta,msg', [({'blocking': 'yes'}, 'blocking'), ({'blocking': 99}, 'blocking'), ({'cancel_by': 9082}, 'cancel_by')])
def test_blocking_invalid(game, meta, msg):
    declare_skill(game)
    game.gfmod._registry.g_Decls[-1]['meta'].update(meta)
    with pytest.raises(ValueError, match=msg):
        apply(game)


def test_stale_active_record_expires(game):
    oHero = setup(game, block_a=True)
    a = cast_at(game, 9081, oHero)
    b = game.cl_perform.GetPerformModule(9082)
    oHero.m_Game.frame = 475
    assert b().CanUse(oHero, {}) == 0
    oHero.m_Game.frame = 25 * 21                                  # 收尾秒数（max(最长 1 秒 + 2, 20) = 20 秒）过了还没收到 End / Halt：当作技能对象已被回收
    assert b().CanUse(oHero, {}) == 1
    a.m_HaltRS = 'x'


def test_long_skill_times_out_after_its_own_max_time(game):
    # 审计 P0-4：以前两层各自写死（客户端 20 秒、逻辑层 30 秒）。现在按节点算出的最长时长：Timer 30 秒 -> 收尾秒数 32，两层同一个数
    declare_skill(game, sid=9081, key='Z', nodes=[('Hold', 'Timer', {'time': 30.0})])
    declare_skill(game, sid=9082, key='G', nodes=[('W', 'Timer', {'time': 1.0})])
    apply(game)
    sk = importlib.import_module('gfmod._skill')
    S = importlib.import_module('gfmod._skillspec')
    assert sk.max_time_of(9081) == 30.0 and sk.timeout_of(9081) == 32.0 and sk.timeout_of(9082) == S.SKILL_TIMEOUT_FLOOR
    oHero = hero_obj()
    oHero.m_Game = ClockGame()
    cast_at(game, 9081, oHero)
    b = game.cl_perform.GetPerformModule(9082)
    oHero.m_Game.frame = 25 * 31                                  # 31 秒：还在 Timer 里，仍然阻塞（旧的 30 秒会提前放行）
    assert b().CanUse(oHero, {}) == 0
    oHero.m_Game.frame = 25 * 33                                  # 33 秒：过了 32 秒，当作已失效
    assert b().CanUse(oHero, {}) == 1


def test_explicit_timeout_and_validation(game):
    declare_skill(game, sid=9081, key='Z', nodes=[('Hold', 'Timer', {'time': 30.0, 'times': 3})])
    game.gfmod._registry.g_Decls[-1]['meta'].update({'timeout': 45})
    apply(game)
    sk = importlib.import_module('gfmod._skill')
    assert sk.max_time_of(9081) == 90.0 and sk.timeout_of(9081) == 45.0       # 写了 timeout=：就在那时收尾


@pytest.mark.parametrize('meta,nodes,msg', [
    ({}, [('Hold', 'Timer', {'time': 30.0, 'times': 5})], 'timeout'),          # 150 秒 > 上限 120，又没写 timeout=
    ({'timeout': 0}, None, 'timeout'),
    ({'timeout': 'forever'}, None, 'timeout'),
])
def test_timeout_invalid(game, meta, nodes, msg):
    declare_skill(game, nodes=nodes)
    game.gfmod._registry.g_Decls[-1]['meta'].update(meta)
    with pytest.raises(ValueError, match=msg):
        apply(game)


@pytest.mark.parametrize('meta,msg', [
    ({'hold_exclusive': 'replace'}, 'hold_exclusive'),                     # 没有按住阶段
    ({'hold_exclusive': 'queue'}, 'hold_exclusive'),
])
def test_hold_exclusive_invalid(game, meta, msg):
    declare_skill(game)
    game.gfmod._registry.g_Decls[-1]['meta'].update(meta)
    with pytest.raises(ValueError, match=msg):
        apply(game)
