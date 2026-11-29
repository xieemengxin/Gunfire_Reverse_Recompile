# 每局重新 apply 的"全有或全无"：中途出错时回到上一轮结束时的完整状态（实机：形态规则号没登记、资源没登记的半套状态）
import importlib
import json

import pytest

from test_mode import cast, hero_obj
from test_resource import setup


def _boom(*a, **k):
    raise RuntimeError('boom in round')


def test_failed_round_keeps_previous_complete_state(game, monkeypatch):
    oHero = setup(game)                        # 第 1 轮成功：形态 + 资源 + 英雄 + 终结技花费
    M = importlib.import_module('gfmod._mode')
    R = importlib.import_module('gfmod._resource')
    forbid = importlib.import_module('cl_forbid')
    before = (dict(M.g_Rules), dict(M.g_Enter), {k: set(v) for k, v in M.g_SkillModes.items()}, dict(R.g_Hero), sorted(R.g_Specs))
    rule_row = dict(forbid.g_Rule2Forbid[19000])
    # 第 2 轮：资源登记之后、关卡之前出错
    monkeypatch.setitem(importlib.import_module('gfmod._apply').HANDLERS, 'resource', _boom)
    with pytest.raises(RuntimeError, match='boom in round'):
        game.gfmod._registry.apply()
    after = (dict(M.g_Rules), dict(M.g_Enter), {k: set(v) for k, v in M.g_SkillModes.items()}, dict(R.g_Hero), sorted(R.g_Specs))
    assert after == before and dict(forbid.g_Rule2Forbid[19000]) == rule_row
    assert importlib.import_module('gfmod._skill').g_ModeHooks['enter'] is M.g_Enter        # 别的模块持有的引用仍指向同一个对象
    # 形态与资源仍然完整可用
    cast(game, 9090, oHero)
    assert M.mode_of(oHero) == 'fist' and oHero.m_ForbidRuleInfo == {19000: {'gfmod_mode_fist': 1}}
    importlib.import_module('cl_msgcenter').SendMsg(2051, oHero, {'TotalDam': [500000], 'ExcessChange': [], 'DeductionDamage': 0})
    assert R.value(oHero, 'rage') == pytest.approx(10.0)
    # 第 3 轮恢复正常
    monkeypatch.undo()
    game.gfmod._registry.apply()
    assert M.g_Rules == {'fist': 19000} and R.g_Hero == {540: ['rage']}


def test_failed_round_keeps_previous_patches(game, monkeypatch):
    from test_patch import rifle
    cls = type('P', (object,), {'__module__': 'gfmods.alpha.p', 'm_Type': 4})
    game.gfmod._registry.declare('patch_weapon', 'alpha', 1002, None, cls, {'name': 'Boot'})
    game.gfmod._registry.apply()
    assert rifle(game).m_Type == 4
    monkeypatch.setitem(importlib.import_module('gfmod._apply').HANDLERS, 'patch_weapon', _boom)
    with pytest.raises(RuntimeError):
        game.gfmod._registry.apply()
    assert rifle(game).m_Type == 4             # begin_round 撤销上一轮补丁的写入也在日志里，一起回滚


def test_snapshot_covers_existing_state(game):
    snap = importlib.import_module('gfmod._round').snapshot()
    assert len(snap['state']) == sum(len(n) for _, n in importlib.import_module('gfmod._round').STATE)


def test_create_hook_reports_round_status(game, tmp_path, monkeypatch):
    log = importlib.import_module('gfmod._log')
    monkeypatch.setattr(log, 'g_Path', str(tmp_path / 'runtime.log'))
    h, ci = game.gfmod._hooks, game.cl_interface
    h.install_game_hooks()
    ci.CreateLogicGame(1, 1, {})
    st = json.loads((tmp_path / 'round_status.json').read_text(encoding='utf-8'))
    assert st['ok'] is True and st['error'] == ''
    monkeypatch.setattr(game.gfmod._registry, 'apply', _boom)
    ci.CreateLogicGame(2, 1, {})               # 失败也照常开局（上一轮的完整状态），但要醒目
    st2 = json.loads((tmp_path / 'round_status.json').read_text(encoding='utf-8'))
    assert st2['ok'] is False and 'boom in round' in st2['error'] and st2['seq'] == st['seq'] + 1
    assert 'GFDIAG round apply-failed' in (tmp_path / 'runtime.log').read_text(encoding='utf-8')


def test_every_kind_reapplies_in_the_same_process(game, finder_mod, tmp_path):
    # 真游戏里逻辑层进程常驻，每局开始都重新 apply；表里留着上一轮我们自己写的东西。夹具每个测试都是新表，所以要显式连跑几轮。
    from test_boot import session
    from test_patch import add_mods
    from test_skill import _brawler_files
    mods = add_mods(tmp_path, finder_mod, [('example_brawler', _brawler_files())])
    st = game.gfmod._boot(session(mods))
    assert st['ok'], st['error']
    for _ in range(3):
        game.gfmod._registry.apply()
    M = importlib.import_module('gfmod._mode')
    R = importlib.import_module('gfmod._resource')
    assert M.g_Rules == {'fist': 19000} and R.g_Hero == {540: ['rage']}
