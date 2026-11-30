# gfmod.csharp 与自定义节点（node.Custom）：规格、逻辑层的 Timer 载体、客户端上报命中的核对（范围 / 上限 / 每个受击者 / 过期）、
# 逻辑层 <-> C# 插件的消息（分片编码、C2GSClientEvent 类型 72 的分发、与界面类型 71 互不干扰）。
import base64
import importlib
import json
import zlib

import pytest

from test_skill import FakeGame, FakeMonster, FakeSkill, apply, module


class FakeHero(object):
    def __init__(self, iID=7, pos=(0.0, 0.0, 0.0), game=None):
        D = importlib.import_module('cl_commondefines')
        self.m_ID = iID
        self.m_FightType = D.WARRIOR_HERO
        self.pos = pos
        self.m_Game = game
        self.m_Scene = None

    def GetPos(self):
        return self.pos

    def IsDead(self):
        return False


def declare_custom(game, sid=9601, mod='alpha', name='orbit_shot', args=None, params=None, extra=None):
    gm = game.gfmod
    hits, events = [], []

    def Hit(cls, skill):
        hits.append((cls.m_SID, skill.m_Update['CurVID'], cls.args(skill).get('turns')))

    def CustomEvent(cls, skill, data):
        events.append(data)

    body = dict(params or {'time': 2.0}, Hit=classmethod(Hit), CustomEvent=classmethod(CustomEvent), __module__='gfmods.%s.x' % mod)
    body.update(extra or {})
    nodes = {'Orbit': type('Orbit', (gm.node.Custom(name, **(args if args is not None else {'turns': 2, 'speed': 14.0})),), body)}
    cls = type('Skill%d' % sid, (object,), dict(nodes, __module__='gfmods.%s.x' % mod))
    gm._registry.declare('skill', mod, sid, None, cls, {'key': 'Z', 'name': {'SimpleCN': 's'}, 'desc': None, 'icon': None,
                                                        'cooldown': 3.0, 'hold': False, 'charge_time': 1.0})
    return hits, events


def world(*monsters):
    g = FakeGame()
    hero = FakeHero(game=g)
    g.objects[hero.m_ID] = hero
    for m in monsters:
        g.objects[m.m_ID] = m
    return g, hero


def started(game, g, sid=9601):
    oMod = module(game, sid)
    skill = FakeSkill(game=g)
    oMod.Action(skill)
    return oMod, skill


def hit_words(payload):
    U = importlib.import_module('gfmod._uispec')
    return U.pack_event_bytes(json.dumps(payload).encode('utf-8'))


def test_spec_custom_params_and_args(game):
    S = importlib.import_module('gfmod._skillspec')
    fixed, _ = S.check_node('n', 'Custom', {'time': 1.5}, None)
    assert fixed['max_hits'] == 8 and fixed['max_range'] == 40.0 and fixed['per_victim'] == 1 and fixed['damage'] == 'skill'
    with pytest.raises(S.SpecError, match='缺少参数 time'):
        S.check_node('n', 'Custom', {}, None)
    assert S.check_custom('n', 'orbit_shot', {'a': [1, 2], 'b': {'c': 'x'}}) == ('orbit_shot', {'a': [1, 2], 'b': {'c': 'x'}})
    with pytest.raises(S.SpecError, match='名字'):
        S.check_custom('n', 'Orbit', {})
    with pytest.raises(S.SpecError, match='JSON'):
        S.check_custom('n', 'orbit', {'f': object()})
    with pytest.raises(S.SpecError, match='太大'):
        S.check_custom('n', 'orbit', {'s': 'x' * 3000})
    with pytest.raises(S.SpecError, match='怪物技能'):
        S.check_monster_primitive('n', 'Custom')


def test_custom_node_is_timer_carrier_with_same_args(game):
    declare_custom(game)
    apply(game)
    g, hero = world()
    oMod, skill = started(game, g)
    cls, args, kw = skill.m_Shown[0]
    assert cls is oMod.CCartoon0 and args == (200, 1)             # 载体 Timer：time × 100，一次
    assert issubclass(oMod.CCartoon0, importlib.import_module('cl_perform.cartoon.defines').TimerCartoon)
    assert oMod.CCartoon0._gf_custom == 'orbit_shot' and oMod.CCartoon0.args(skill) == {'turns': 2, 'speed': 14.0}
    assert importlib.import_module('gfmod._csharp').g_Live[(7, 9601, 0)][0]['skill'] is skill
    oMod.CCartoon0.End(skill)
    assert (7, 9601, 0) not in importlib.import_module('gfmod._csharp').g_Live


def test_reported_hits_are_checked_then_dealt(game):
    C = importlib.import_module('gfmod._csharp')
    hits, _ = declare_custom(game, params={'time': 2.0, 'max_hits': 3, 'max_range': 20.0, 'hit_radius': 2.0})
    apply(game)
    near1, near2 = FakeMonster(iID=11, pos=(5.0, 0.0, 0.0)), FakeMonster(iID=12, pos=(5.5, 0.0, 0.0))
    far = FakeMonster(iID=13, pos=(30.0, 0.0, 0.0))
    dead = FakeMonster(iID=14, pos=(5.2, 0.0, 0.0), dead=True)
    g, hero = world(near1, near2, far, dead)
    oMod, skill = started(game, g)
    base = {'k': 'hit', 'm': 'alpha', 's': 9601, 'n': 0}
    C.handle_event(hero, hit_words(dict(base, p=[5.0, 0, 0], r=9.0)))          # 半径夹到 hit_radius=2：near1、near2（不含死的）
    assert sorted(v for _, v, _ in hits) == [11, 12] and all(t == 2 for _, _, t in hits)
    C.handle_event(hero, hit_words(dict(base, p=[5.0, 0, 0], r=1.0)))          # per_victim=1：同一批不再结算
    assert len(hits) == 2
    C.handle_event(hero, hit_words(dict(base, p=[30.0, 0, 0], r=1.0)))         # 离施放者 30 米 > max_range
    assert len(hits) == 2
    near3 = FakeMonster(iID=15, pos=(-5.0, 0.0, 0.0))
    g.objects[15] = near3
    C.handle_event(hero, hit_words(dict(base, p=[-5.0, 0, 0], o=15)))          # 按对象号
    assert [v for _, v, _ in hits][-1] == 15
    g.objects[16] = FakeMonster(iID=16, pos=(-6.0, 0.0, 0.0))
    C.handle_event(hero, hit_words(dict(base, p=[-6.0, 0, 0], o=16)))          # max_hits=3 用完
    assert len(hits) == 3
    assert 'CurVID' not in skill.m_Update                                       # 换回原值（原来没有）
    assert skill.m_Cache['_gfmod']['hits'][0] == 3                             # 走的是节点自己的 Hit：命中计数照常（after_hit 等规则一致）


def test_object_reports_checked_by_id_not_physics(game):
    # 按对象号上报：直接按号取对象核对（实机：物理球查询在客户端报的点取不到目标，candidates=0）；负坐标、小数经 15 位打包往返不变
    C = importlib.import_module('gfmod._csharp')
    hits, _ = declare_custom(game, params={'time': 2.0, 'max_hits': 10, 'max_range': 20.0, 'per_victim': 1})
    apply(game)
    far = FakeMonster(iID=31, pos=(-30.0, 0.0, 0.0))
    dead = FakeMonster(iID=32, pos=(-3.0, 0.0, 0.0), dead=True)
    ok = FakeMonster(iID=33, pos=(-4.25, 1.5, -2.75))
    g, hero = world(far, dead, ok)
    mate = FakeHero(iID=34, pos=(1.0, 0.0, 0.0), game=g)
    g.objects[34] = mate
    oMod, skill = started(game, g)
    base = {'k': 'hit', 'm': 'alpha', 's': 9601, 'n': 0}
    for vid in (31, 32, 34, 99, 7):
        C.handle_event(hero, hit_words(dict(base, p=[-4.25, 1.5, -2.75], o=vid)))
    assert hits == []                                   # 超出 max_range / 死了 / 不是怪物 / 不存在 / 自己
    words = hit_words(dict(base, p=[-4.25, 1.5, -2.75], o=33, g='shot'))
    assert json.loads(importlib.import_module('gfmod._uispec').unpack_event_bytes(words).decode('utf-8'))['p'] == [-4.25, 1.5, -2.75]
    C.handle_event(hero, words)
    assert [v for _, v, _ in hits] == [33]


def test_stale_wrong_player_and_wrong_mod_are_ignored(game):
    C = importlib.import_module('gfmod._csharp')
    hits, events = declare_custom(game)
    apply(game)
    m = FakeMonster(iID=11, pos=(1.0, 0.0, 0.0))
    g, hero = world(m)
    oMod, skill = started(game, g)
    other = FakeHero(iID=8, game=g)
    C.handle_event(other, hit_words({'k': 'hit', 'm': 'alpha', 's': 9601, 'n': 0, 'p': [1, 0, 0], 'r': 1}))   # 不是施放者
    C.handle_event(hero, hit_words({'k': 'hit', 'm': 'beta', 's': 9601, 'n': 0, 'p': [1, 0, 0], 'r': 1}))    # 别的 mod
    assert hits == []
    C.handle_event(hero, hit_words({'k': 'node', 'm': 'alpha', 's': 9601, 'n': 0, 'd': {'phase': 'launch'}}))
    assert events == [{'phase': 'launch'}]
    oMod.CCartoon0.End(skill)
    C.handle_event(hero, hit_words({'k': 'hit', 'm': 'alpha', 's': 9601, 'n': 0, 'p': [1, 0, 0], 'r': 1}))    # 节点已结束
    assert hits == []


def test_messages_both_ways(game):
    C = importlib.import_module('gfmod._csharp')
    got = []

    class Handlers:
        __module__ = 'gfmods.alpha.x'

    def handler(ev):
        got.append((ev.player.m_ID, ev.mod, ev.channel, ev.data))
        ev.reply({'ok': True})

    C.on('ping', mod='alpha')(handler)
    g, hero = world()
    snet = importlib.import_module('cl_snetwar')
    del snet.g_Sent[:]
    C.handle_event(hero, hit_words({'k': 'msg', 'm': 'alpha', 'c': 'ping', 'd': {'n': 1}}))
    assert got == [(7, 'alpha', 'ping', {'n': 1})]
    msgs = [r[3] for r in snet.g_Sent if r[0] == 'ActionSM']
    assert msgs and all(s.startswith('gfmod:cs:') and len(s.encode('utf-8')) <= 255 for s in msgs)
    parts = [s[len('gfmod:cs:'):].split(':', 3)[3] for s in msgs]
    assert json.loads(zlib.decompress(base64.b64decode(''.join(parts))).decode('utf-8')) == {'m': 'alpha', 'c': 'ping', 'd': {'ok': True}, 'to': 'self'}
    big = {'s': 'x' * 3000}
    lMsgs, _ = C.encode({'m': 'alpha', 'c': 'big', 'd': big, 'to': 'all'})
    assert len(lMsgs) >= 1
    with pytest.raises(ValueError, match='to must be'):
        C.send(hero, 'x', 1, to='team', mod='alpha')
    with pytest.raises(ValueError, match='which mod'):
        C.send(hero, 'x', 1)          # 测试模块不在 gfmods.<id> 下，又没给 mod=


def test_client_event_type_routing(game):
    C = importlib.import_module('gfmod._csharp')
    seen = []

    def orig(who, iType, lst, *a, **k):
        seen.append(iType)

    C._on_client_event(orig, None, 71, [])          # 界面事件交给下一层（_ui），不在这里吃掉
    C._on_client_event(orig, None, 1, [])
    C._on_client_event(orig, None, 72, [1, 2, 3])   # 类型 72 自己处理（坏数据只记日志）
    assert seen == [71, 1]


def test_custom_event_only_on_custom_nodes(game):
    gm = game.gfmod

    def CustomEvent(cls, skill, data):
        pass

    body = {'__module__': 'gfmods.alpha.x', 'Wait': type('Wait', (gm.node.Timer,), {'time': 0.2, 'CustomEvent': classmethod(CustomEvent), '__module__': 'gfmods.alpha.x'})}
    cls = type('Skill9602', (object,), body)
    gm._registry.declare('skill', 'alpha', 9602, None, cls, {'key': 'Z', 'name': {'SimpleCN': 's'}, 'desc': None, 'icon': None, 'cooldown': 3.0, 'hold': False, 'charge_time': 1.0})
    with pytest.raises(ValueError, match='CustomEvent'):
        apply(game)


def test_example_csharp_boots_and_settles_reported_hits(game, finder_mod, tmp_path):
    import os
    import sys
    from test_boot import add_mods, session
    here = os.path.dirname(os.path.abspath(__file__))
    ex = os.path.join(os.path.dirname(os.path.dirname(here)), 'examples', 'example_csharp')
    with open(os.path.join(ex, 'logic', 'orbit.py'), encoding='utf-8') as f:
        mods = add_mods(tmp_path, finder_mod, [('example_csharp', {'orbit.py': f.read()})])
    st = game.gfmod._boot(session(mods))
    assert st['ok'], st['error']
    oMod = module(game, 9871)
    sdk = os.path.join(os.path.dirname(os.path.dirname(here)), 'sdk')
    sys.path.insert(0, sdk)
    try:
        d = [x for x in importlib.import_module('gfmod_sdk.extract').read_declarations(os.path.join(ex, 'logic', 'orbit.py')) if x['kind'] == 'skill'][0]
    finally:
        sys.path.remove(sdk)
    assert oMod.CCartoon0._gf_fixed == d['nodes'][0]['params'] and oMod.CCartoon0._gf_args == d['nodes'][0]['args']      # 两层参数同一份
    C = importlib.import_module('gfmod._csharp')
    acts = importlib.import_module('cl_action')
    del acts.g_Calls[:]
    m = FakeMonster(iID=21, pos=(2.0, 1.0, 0.0))
    g, hero = world(m)
    skill = FakeSkill(game=g)
    oMod.Action(skill)
    base = {'m': 'example_csharp', 's': 9871, 'n': 0, 'k': 'hit'}
    C.handle_event(hero, hit_words(dict(base, p=[2.0, 1.0, 0.0], r=0.7, g='orbit')))
    C.handle_event(hero, hit_words(dict(base, p=[2.0, 1.0, 0.0], r=0.7, g='shot')))
    C.handle_event(hero, hit_words(dict(base, p=[2.0, 1.0, 0.0], r=0.7, g='shot')))     # per_victim=2：第三次不结算
    pcts = [c[2]['Att'] for c in acts.g_Calls if c[0] == 'WeaponDamage']
    assert pcts == [30, 100]
    snet = importlib.import_module('cl_snetwar')
    del snet.g_Sent[:]
    C.handle_event(hero, hit_words({'k': 'msg', 'm': 'example_csharp', 'c': 'stats', 'd': {'hits': 2}}))
    assert any(r[0] == 'ActionSM' and r[3].startswith('gfmod:cs:') for r in snet.g_Sent)     # @csharp.on("stats") 回了 stats_ack
