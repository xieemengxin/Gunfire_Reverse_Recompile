# gfmod.ui：规格（控件校验、事件 / 引用收集、哈希）、通道编码（分片、15 位打包）、打开 / 更新 / 关闭、事件分发、死亡自动关闭。
import base64
import importlib
import json
import os
import zlib

import pytest

from test_hero import apply, install
from test_mode import hero_obj

HERE = os.path.dirname(os.path.abspath(__file__))


def U():
    # 纯规格模块，不依赖假游戏：直接按文件加载
    import importlib.util
    spec = importlib.util.spec_from_file_location('gfmod_uispec_under_test', os.path.join(HERE, '..', 'gfmod', '_uispec.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def decode(msgs):
    """把一组 Trigger 名还原成 payload（与加载器 UiAssembler 同一算法）。"""
    parts = {}
    for m in msgs:
        assert m.startswith('gfmod:ui:') and len(m.encode('utf-8')) <= 255
        seq, i, n, data = m[len('gfmod:ui:'):].split(':', 3)
        parts[int(i)] = data
        assert len(parts) <= int(n)
    s = ''.join(parts[k] for k in sorted(parts))
    return json.loads(zlib.decompress(base64.b64decode(s)).decode('utf-8'))


def sent_payloads(snet):
    out = []
    cur = []
    for rec in snet.g_Sent:
        if rec[0] == 'ActionSM' and rec[3].startswith('gfmod:ui:'):
            cur.append(rec[3])
            _, i, n, _ = rec[3][len('gfmod:ui:'):].split(':', 3)
            if int(i) == int(n) - 1:
                out.append((rec[1], decode(cur)))
                cur = []
    return out


def declare(game, mod='alpha', sid='pick', **meta):
    ui = game.gfmod.ui
    calls = []

    class Pick:
        __module__ = 'gfmods.%s.x' % mod
        defaults = {'title': 'T'}
        layout = ui.window(title='{title}', children=[
            ui.row(id='cards', children=[ui.repeat(items='cards', template=ui.card(title='{name}', icon='{icon}', on_click='choose'))]),
            ui.button(id='reroll', text='R', on_click='reroll'),
            ui.checkbox(id='auto', text='A', value='{auto}', on_change='toggle'),
        ])

        def choose(cls, ev):
            calls.append(('choose', ev.index, ev.item, ev.hero.id))
            ev.close()

        def reroll(cls, ev):
            calls.append(('reroll',))
            ev.update(cards=[{'name': 'z'}])

        def toggle(cls, ev):
            calls.append(('toggle', ev.value))

        @classmethod
        def on_close(cls, ev):
            calls.append(('close', ev.why))

    ui.screen(id=sid, **meta)(Pick)
    return Pick, calls


def client_event(hero, payload):
    words = U().pack_event_bytes(json.dumps(payload).encode('utf-8'))
    importlib.import_module('cl_cnetwar').C2GSClientEvent(hero, 71, words)


def test_spec_files_identical():
    a = open(os.path.join(HERE, '..', 'gfmod', '_uispec.py'), 'rb').read()
    b = open(os.path.join(HERE, '..', '..', 'sdk', 'gfmod_sdk', 'uispec.py'), 'rb').read()
    assert a == b


def test_widget_validation(game):
    ui = game.gfmod.ui
    w = ui.button(text={'SimpleCN': '确定'}, on_click='ok', size=(200, 60))
    assert w == {'type': 'button', 'text': {'SimpleCN': '确定'}, 'on_click': 'ok', 'size': [200, 60]}
    assert ui.row(children=[])['layout'] == 'h'
    with pytest.raises(ui.SpecError, match='unknown parameter'):
        ui.text(txt='x')
    with pytest.raises(ui.SpecError, match='game:'):
        ui.image(src='btn_common2')
    with pytest.raises(ui.SpecError, match='method'):
        ui.button(on_click='Bad Name')
    with pytest.raises(ui.SpecError, match='repeat'):
        ui.repeat(items='x')
    assert ui.checkbox(value='{on}')['value'] == '{on}'          # 绑定：任意参数可写 {键}
    o = ui.radio(options=['a', {'value': 'k', 'text': 'B'}])
    assert o['options'] == [{'value': 0, 'text': 'a'}, {'value': 'k', 'text': 'B'}]


def test_events_refs_hash():
    S = U()
    lay = S.widget('panel', bg='game:UIbase', children=[S.widget('button', on_click='a', icon='mod:assets/x.png'),
                                                        S.widget('repeat', items='l', template=S.widget('card', on_click='b', icon='{icon}'))])
    assert S.events(lay) == {'a', 'b'}
    assert S.refs(lay) == {'game:UIbase', 'mod:assets/x.png'}
    s1 = S.check_screen('x', {}, lay)
    s2 = S.check_screen('x', {}, lay)
    assert s1['hash'] == s2['hash'] and len(s1['hash']) == 8
    assert S.check_screen('x', {'modal': False}, lay)['hash'] != s1['hash']
    assert S.check_screen('x', {'modal': False}, lay)['esc_close'] is False


@pytest.mark.parametrize('n', [0, 1, 2, 7, 15, 100, 470])
def test_event_packing_roundtrip(n):
    S = U()
    data = bytes((i * 37 + 11) % 256 for i in range(n))
    words = S.pack_event_bytes(data)
    assert len(words) <= 255 and all(0 <= w < 32768 for w in words)
    assert S.unpack_event_bytes(words) == data
    assert S.unpack_event_bytes([w - 65536 if w >= 32768 else w for w in words]) == data     # 有符号读法也能还原
    assert S.unpack_event_bytes([1, 2, 3]) is None


def test_event_too_large():
    S = U()
    with pytest.raises(S.SpecError):
        S.pack_event_bytes(b'x' * 500)


def test_open_update_close_and_events(game):
    Pick, calls = declare(game)
    apply(game)
    install(game)
    snet = importlib.import_module('cl_snetwar')
    del snet.g_Sent[:]
    hero = hero_obj(7)
    ui = game.gfmod.ui
    cards = [{'name': '甲' * 80, 'icon': 'game:UIbase'}, {'name': 'b'}, {'name': 'c'}]
    token = ui.open(hero, Pick, {'cards': cards, 'auto': True})
    assert ui.is_open(hero, 'pick') and ui.is_open(hero, 'alpha.pick')
    [(obj, p)] = sent_payloads(snet)
    assert obj == 7 and p['o'] == 'open' and p['s'] == 'alpha.pick' and p['t'] == token and p['d']['cards'] == cards
    assert p['h'] == importlib.import_module('gfmod._ui').g_Screens['alpha.pick']['hash']
    # 客户端点第 2 张卡
    client_event(hero, {'t': token, 's': 'alpha.pick', 'e': 'choose', 'w': None, 'i': 1, 'l': 'cards'})
    assert calls == [('choose', 1, {'name': 'b'}, 7)]
    assert not ui.is_open(hero, Pick)
    payloads = sent_payloads(snet)
    assert payloads[-1][1] == {'o': 'close', 's': 'alpha.pick', 't': token}
    # 令牌过期的事件丢弃
    client_event(hero, {'t': token, 's': 'alpha.pick', 'e': 'reroll'})
    assert calls[-1][0] == 'choose'
    # 重开、更新、勾选、Esc 关闭
    token = ui.open(hero, Pick, {'cards': cards})
    client_event(hero, {'t': token, 's': 'alpha.pick', 'e': 'reroll'})
    assert sent_payloads(snet)[-1][1] == {'o': 'update', 's': 'alpha.pick', 't': token, 'd': {'cards': [{'name': 'z'}]}}
    assert ui.data_of(hero, Pick)['cards'] == [{'name': 'z'}]
    client_event(hero, {'t': token, 's': 'alpha.pick', 'e': 'toggle', 'w': 'auto', 'v': False})
    assert calls[-1] == ('toggle', False)
    client_event(hero, {'t': token, 's': 'alpha.pick', 'e': '__close', 'v': 'esc'})
    assert calls[-1] == ('close', 'esc') and not ui.is_open(hero, Pick)
    # 其它类型照常交给原版
    cn = importlib.import_module('cl_cnetwar')
    assert cn.g_Calls == []
    cn.C2GSClientEvent(hero, 1, [4])
    assert cn.g_Calls == [(7, 1, [4])]


def test_large_data_is_chunked(game):
    Pick, _ = declare(game)
    apply(game)
    install(game)
    snet = importlib.import_module('cl_snetwar')
    del snet.g_Sent[:]
    hero = hero_obj(9)
    data = {'cards': [{'name': ''.join(chr(0x4e00 + (i * 7919 + k * 104729) % 20000) for k in range(60))} for i in range(20)]}
    game.gfmod.ui.open(hero, Pick, data)
    msgs = [r[3] for r in snet.g_Sent if r[0] == 'ActionSM']
    assert len(msgs) > 3
    assert decode(msgs)['d'] == data


def test_die_closes_screens(game):
    Pick, calls = declare(game)
    apply(game)
    install(game)
    hero = hero_obj(7)
    game.gfmod.ui.open(hero, Pick, {})
    hero.Die(1, None)
    assert calls == [('close', 'death')] and not game.gfmod.ui.is_open(hero, Pick)


def test_missing_handler_fails_round(game):
    ui = game.gfmod.ui

    class Bad:
        __module__ = 'gfmods.alpha.x'
        layout = ui.button(on_click='nope')

    ui.screen(id='bad')(Bad)
    with pytest.raises(ValueError, match='nope'):
        apply(game)


def test_bad_data_rejected(game):
    Pick, _ = declare(game)
    apply(game)
    with pytest.raises(ValueError, match='data'):
        game.gfmod.ui.open(hero_obj(1), Pick, {'x': object()})
    with pytest.raises(ValueError, match='not registered'):
        game.gfmod.ui.open(hero_obj(1), 'nothing')


def declare_faulty(game, sid='faulty', **meta):
    ui = game.gfmod.ui
    calls = []

    class Faulty:
        __module__ = 'gfmods.alpha.y'
        layout = ui.window(children=[ui.button(id='boom', on_click='boom'), ui.button(id='late', on_click='late'),
                                     ui.button(id='again', on_click='again'), ui.button(id='fine', on_click='fine')])

        def boom(cls, ev):
            calls.append('boom')
            raise RuntimeError('author bug')

        def late(cls, ev):                 # 先自己关掉再出错：平台不再关、不回调 on_close
            ev.close()
            raise RuntimeError('after close')

        def again(cls, ev):                # 重开之后出错：新开的那一次与这次出错无关，不动它
            ui.open(ev.player, sid, {})
            raise RuntimeError('after reopen')

        def fine(cls, ev):
            calls.append('fine')

        @classmethod
        def on_close(cls, ev):
            calls.append(('close', ev.why))

    ui.screen(id=sid, esc_close=False, **meta)(Faulty)
    return Faulty, calls


def logged(monkeypatch):
    lines = []
    monkeypatch.setattr(importlib.import_module('gfmod._log'), 'write', lines.append)
    return lines


def test_logic_error_closes_screen_by_default(game, monkeypatch):
    # esc_close=False 的模态界面：作者回调抛异常时缺省关掉（不然玩家既动不了也关不掉），记 logic-error，回调 on_close(why="logic-error")
    Faulty, calls = declare_faulty(game)
    apply(game)
    install(game)
    lines = logged(monkeypatch)
    snet = importlib.import_module('cl_snetwar')
    del snet.g_Sent[:]
    hero = hero_obj(7)
    ui = game.gfmod.ui
    token = ui.open(hero, Faulty, {})
    client_event(hero, {'t': token, 's': 'alpha.faulty', 'e': 'boom', 'w': 'boom'})
    assert calls == ['boom', ('close', 'logic-error')] and not ui.is_open(hero, Faulty)
    assert sent_payloads(snet)[-1][1] == {'o': 'close', 's': 'alpha.faulty', 't': token}
    assert any('logic-error screen=alpha.faulty event=boom on_error=close' in s and 'author bug' in s for s in lines)
    assert any('close screen=alpha.faulty hero=7 why=logic-error' in s for s in lines)
    client_event(hero, {'t': token, 's': 'alpha.faulty', 'e': 'fine'})                 # 之后到的同一令牌的事件已过期
    assert calls[-1] == ('close', 'logic-error')
    assert game.gfmod._ui.inspect_screen('alpha.faulty')['on_error'] == 'close'


def test_logic_error_keep(game, monkeypatch):
    Faulty, calls = declare_faulty(game, on_error='keep')
    apply(game)
    install(game)
    lines = logged(monkeypatch)
    hero = hero_obj(7)
    ui = game.gfmod.ui
    token = ui.open(hero, Faulty, {})
    client_event(hero, {'t': token, 's': 'alpha.faulty', 'e': 'boom'})
    assert calls == ['boom'] and ui.is_open(hero, Faulty)
    assert any('logic-error screen=alpha.faulty event=boom on_error=keep' in s for s in lines)
    client_event(hero, {'t': token, 's': 'alpha.faulty', 'e': 'fine'})                 # 界面照常可用
    assert calls[-1] == 'fine'


def test_logic_error_after_close_or_reopen(game):
    Faulty, calls = declare_faulty(game)
    apply(game)
    install(game)
    snet = importlib.import_module('cl_snetwar')
    hero = hero_obj(7)
    ui = game.gfmod.ui
    token = ui.open(hero, Faulty, {})
    client_event(hero, {'t': token, 's': 'alpha.faulty', 'e': 'late'})
    assert calls == [] and not ui.is_open(hero, Faulty)                                 # 回调自己关了：不再回调 on_close
    token = ui.open(hero, Faulty, {})
    del snet.g_Sent[:]
    client_event(hero, {'t': token, 's': 'alpha.faulty', 'e': 'again'})
    assert calls == [] and ui.is_open(hero, Faulty)                                     # 重开的那一次留着
    [(_, p)] = sent_payloads(snet)
    assert p['o'] == 'open' and p['t'] != token


def test_error_in_on_close_is_only_logged(game, monkeypatch):
    ui = game.gfmod.ui
    seen = []

    class Twice:
        __module__ = 'gfmods.alpha.z'
        layout = ui.button(id='b', on_click='b')

        def b(cls, ev):
            raise ValueError('first')

        @classmethod
        def on_close(cls, ev):
            seen.append(ev.why)
            raise ValueError('second')

    ui.screen(id='twice', esc_close=False)(Twice)
    apply(game)
    install(game)
    lines = logged(monkeypatch)
    hero = hero_obj(3)
    token = ui.open(hero, Twice, {})
    client_event(hero, {'t': token, 's': 'alpha.twice', 'e': 'b'})
    assert seen == ['logic-error'] and not ui.is_open(hero, Twice)
    assert sum('logic-error screen=alpha.twice' in s for s in lines) == 2                # 两次异常各记一次，不递归


def test_force_close_from_client(game):
    # 玩家按住 Esc 强制关闭（加载器 Ui.ForceCloseKey）：客户端本地已关，发 __close v="force"；逻辑层清状态并回调 on_close(why="force")
    Faulty, calls = declare_faulty(game)
    apply(game)
    install(game)
    hero = hero_obj(7)
    ui = game.gfmod.ui
    token = ui.open(hero, Faulty, {})
    client_event(hero, {'t': token, 's': 'alpha.faulty', 'e': '__close', 'v': 'force'})
    assert calls == [('close', 'force')] and not ui.is_open(hero, Faulty)


def test_on_error_spec():
    S = U()
    lay = S.widget('button', on_click='a')
    base = S.check_screen('x', {}, lay)
    assert 'on_error' not in base and S.check_screen('x', {'on_error': 'close'}, lay) == base     # 缺省值不进描述：老构建的哈希不变
    keep = S.check_screen('x', {'on_error': 'keep'}, lay)
    assert keep['on_error'] == 'keep' and keep['hash'] != base['hash']
    with pytest.raises(S.SpecError, match='on_error'):
        S.check_screen('x', {'on_error': 'ignore'}, lay)
