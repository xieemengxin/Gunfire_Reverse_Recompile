import importlib

import pytest


def boot(game, fp='aaa', mods=(('alpha', '1.0'), ('beta', '2.0'))):
    nc = importlib.import_module('gfmod._netcheck')
    hooks = importlib.import_module('gfmod._hooks')
    nc.configure(fp, [{'id': i, 'version': v} for i, v in mods])
    hooks.install_game_hooks()
    return nc, hooks


def players(nc, other_tag, **extra):
    info = {1: {'Name': 'Host', 'IsMaster': 1, nc.KEY: nc.local_tag()},
            2: {'Name': 'Guest'}}
    if other_tag is not None:
        info[2][nc.KEY] = other_tag
    info[2].update(extra)
    return {'PlayerInfo': info, 'WarInfo': {}}


def test_fightdata_is_tagged(game):
    nc, _ = boot(game)
    player = importlib.import_module('player')
    data = player.CPlayer().GetFightData(2, 3001, 1, 0, [], {})
    assert data[nc.KEY] == {'fp': 'aaa', 'mods': ['alpha@1.0', 'beta@2.0']}
    assert data['Name'] == 'P'


def test_same_fingerprint_creates_game(game):
    nc, _ = boot(game)
    out = game.cl_interface.CreateLogicGame(7, 1, players(nc, nc.local_tag()))
    assert out.m_GameID == 7
    assert [c[0] for c in game.cl_interface.g_Calls] == ['create']


def test_single_player_is_not_checked(game):
    nc, _ = boot(game)
    data = {'PlayerInfo': {1: {'Name': 'Solo'}}}          # 没有标记也放行：只有自己
    assert game.cl_interface.CreateLogicGame(1, 1, data).m_GameID == 1


@pytest.mark.parametrize('tag,expect', [
    (None, 'no GFMod'),
    ({'fp': 'bbb', 'mods': ['alpha@1.0']}, 'peer lacks: beta@2.0'),
    ({'fp': 'bbb', 'mods': ['alpha@1.0', 'beta@2.0', 'gamma@1']}, 'peer has extra: gamma@1'),
    ({'fp': 'bbb', 'mods': ['alpha@1.0', 'beta@2.0']}, 'mod files differ'),
])
def test_mismatch_refuses_and_notifies(game, tag, expect):
    nc, _ = boot(game)
    notify = importlib.import_module('notify')
    rpc = importlib.import_module('rpc')
    with pytest.raises(nc.ModMismatch) as err:
        game.cl_interface.CreateLogicGame(7, 1, players(nc, tag))
    assert expect in str(err.value) and 'Guest' in str(err.value)
    assert game.cl_interface.g_Calls == []                  # 原函数没有被调用：战斗没创建
    assert notify.g_Sent == [(1, str(err.value))]           # 主机本地提示
    assert rpc.g_Calls == [(2, 'notify.R_GS2CNotify', [2, str(err.value)])]


def test_notify_failure_still_refuses(game, monkeypatch):
    nc, hooks = boot(game)
    notify = importlib.import_module('notify')
    monkeypatch.setattr(notify, 'GS2CNotify', lambda *a: 1 / 0)
    with pytest.raises(nc.ModMismatch):
        game.cl_interface.CreateLogicGame(7, 1, players(nc, None))
    assert game.cl_interface.g_Calls == []
    assert any('ZeroDivisionError' in e for e in hooks.g_Errors)


def test_method_wrap_survives_reinstall_and_replacement(game):
    nc, hooks = boot(game)
    player = importlib.import_module('player')
    hooks.reinstall()
    hooks.reinstall()
    assert player.CPlayer().GetFightData(1, 1, 1, 0, [], {})[nc.KEY]['fp'] == 'aaa'
    player.CPlayer.GetFightData = lambda self, *a: {'Name': 'patched'}   # 模拟热更新换掉方法
    hooks.reinstall()
    data = player.CPlayer().GetFightData(1, 1, 1, 0, [], {})
    assert data['Name'] == 'patched' and data[nc.KEY]['fp'] == 'aaa'
