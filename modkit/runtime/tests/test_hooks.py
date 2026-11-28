from test_registry import declare_weapon


def test_create_applies_then_calls_then_callbacks(game):
    h, ci = game.gfmod._hooks, game.cl_interface
    seen = []
    h.on_game_start(lambda g: seen.append(('start', g.m_GameID, 20001 in game.pc.g_ItemPath)))
    declare_weapon(game)
    h.install_game_hooks()
    assert 20001 not in game.pc.g_ItemPath
    g = ci.CreateLogicGame(7, 1, {})
    assert g.m_GameID == 7
    assert ci.g_Calls == [('create', 7, 1, {})]
    assert seen == [('start', 7, True)]
    assert game.cl_item.GetItemCls(20001) is not None


def test_end_callbacks_and_errors_isolated(game):
    h, ci = game.gfmod._hooks, game.cl_interface
    got = []

    def bad(x):
        raise RuntimeError('cb-fail')

    h.on_game_start(bad)
    h.on_game_start(lambda g: got.append('start'))
    h.on_game_end(bad)
    h.on_game_end(lambda i: got.append(('end', i)))
    h.install_game_hooks()
    assert ci.CreateLogicGame(3, 1, {}).m_GameID == 3
    assert ci.ReleaseLogicGame(3, 'x') == 'released'
    assert got == ['start', ('end', 3)]
    assert len(h.g_Errors) == 2 and all('cb-fail' in e for e in h.g_Errors)


def test_reinstall_after_hot_update_and_no_stacking(game):
    h, ci = game.gfmod._hooks, game.cl_interface
    got = []
    h.on_game_start(got.append)
    h.install_game_hooks()
    wrapped = ci.CreateLogicGame
    h.reinstall()
    h.reinstall()
    h.install_game_hooks()
    assert ci.CreateLogicGame is wrapped

    def fresh(iGameID, iRandSeed, dData):
        return ('fresh', iGameID)

    ci.CreateLogicGame = fresh
    h.reinstall()
    assert ci.CreateLogicGame is not fresh and ci.CreateLogicGame is not wrapped
    assert ci.CreateLogicGame(9, 0, {}) == ('fresh', 9)
    assert got == [('fresh', 9)]
    again = ci.CreateLogicGame
    h.reinstall()
    assert ci.CreateLogicGame is again


def test_wrap_decorator_generic(game):
    h, ci = game.gfmod._hooks, game.cl_interface

    @h.wrap('cl_interface', 'ReleaseLogicGame')
    def w(orig, iGameID, sReason):
        return orig(iGameID, sReason + '!') + '+'

    h.reinstall()
    assert ci.ReleaseLogicGame(1, 'r') == 'released+'
    assert ci.g_Calls[-1] == ('release', 1, 'r!')
