"""示例 example_boons（自定义界面 + 被动）：按 mod 的方式加载（_boot），在假战场里走一遍——
建英雄授予引导被动、清两个房间弹出三选一（界面消息经 GS2CMonsterActionSM 分片下发给这名玩家）、客户端点卡片（C2GSClientEvent 类型 71）授予秘纹、
重抽、HUD、稀有度规则（金纹从第 2 次起）、伪造的选择（下标越界）被拒、换关重建英雄时重新授予。"""
import importlib
import json
import os

from fakeworld import FakeGame, FakeUnit, send
from test_boot import session
from test_patch import add_mods
from test_ui import U, sent_payloads

MODKIT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BOONS = os.path.join(MODKIT, 'examples', 'example_boons')


class Hero(FakeUnit):
    m_PlayerID = 77

    def GetInitWeaponSID(self):
        return 1202


def click(hero, payload):
    words = U().pack_event_bytes(json.dumps(payload).encode('utf-8'))
    importlib.import_module('cl_cnetwar').C2GSClientEvent(hero, 71, words)


def boot(game, finder_mod, tmp_path):
    with open(os.path.join(BOONS, 'logic', 'boons.py'), encoding='utf-8') as f:
        mods = add_mods(tmp_path, finder_mod, [('example_boons', {'boons.py': f.read()})])
    st = game.gfmod._boot(session(mods))
    assert st['ok'], st['error']
    return importlib.import_module('gfmods.example_boons.boons')


def test_example_boons(game, finder_mod, tmp_path):
    B = boot(game, finder_mod, tmp_path)
    B.g_Rand.seed(5)
    snet = importlib.import_module('cl_snetwar')
    del snet.g_Sent[:]
    w = FakeGame()
    w.m_ID = 31
    hero = Hero(w, 1, 'hero', hp=10000, sid=205)
    game.cl_hero.CBaseHero.InitHero(hero, 1, 1, 205)
    assert B.DIRECTOR in hero.m_Perform.m_Perform

    send(w.m_LevelCtrl, 'MSG_LEVEL_ROOMGOAL', {'Room': 1})
    assert sent_payloads(snet) == []                          # 第 1 个房间：还没到
    send(w.m_LevelCtrl, 'MSG_LEVEL_ROOMGOAL', {'Room': 2})
    [(obj, p)] = sent_payloads(snet)
    assert obj == 1 and p['o'] == 'open' and p['s'] == 'example_boons.pick'
    cards = p['d']['cards']
    assert len(cards) == 3 and len({c['sid'] for c in cards}) == 3
    assert all(B.BOONS[c['sid']]['rarity'] != 'legendary' for c in cards)          # 金纹从第 2 次抉择起
    assert p['d']['can_reroll'] is True
    token = p['t']

    # 伪造：下标越界（ev.item 只从逻辑层自己的数据取）-> 不授予
    click(hero, {'t': token, 's': 'example_boons.pick', 'e': 'choose', 'i': 7, 'l': 'cards'})
    hand = list(B.progress(hero)['hand'])
    assert hand == [c['sid'] for c in cards]
    # 重抽：新的三张不与旧的重复，重抽次数用完
    click(hero, {'t': token, 's': 'example_boons.pick', 'e': 'reroll'})
    up = sent_payloads(snet)[-1][1]
    assert up['o'] == 'update' and up['d']['can_reroll'] is False
    new = [c['sid'] for c in up['d']['cards']]
    assert not set(new) & set(hand)
    # 选第 2 张
    click(hero, {'t': token, 's': 'example_boons.pick', 'e': 'choose', 'i': 1, 'l': 'cards'})
    picked = new[1]
    assert B.progress(hero)['boons'] == {picked: 1} and picked in hero.m_Perform.m_Perform
    last = sent_payloads(snet)[-2:]
    assert last[0][1]['o'] == 'close' and last[1][1]['o'] == 'open' and last[1][1]['s'] == 'example_boons.hud'
    assert last[1][1]['d']['boons'][0]['icon'] == B.BOONS[picked]['icon']

    # 换关：英雄重建，秘纹按等级重新授予
    hero2 = Hero(w, 2, 'hero', hp=10000, sid=205)
    game.cl_hero.CBaseHero.InitHero(hero2, 1, 1, 205)
    assert picked in hero2.m_Perform.m_Perform


def test_closed_without_choosing_is_owed_not_lost_or_free(game, finder_mod, tmp_path, monkeypatch):
    # 选牌界面 esc_close=False：玩家按住 Esc 强制关闭（why="force"）或 choose 回调出错（平台 on_error="close"，why="logic-error"）时，
    # 这次抉择欠着：下一个房间原样再发同一手牌（不白送重抽、不吞奖励）；出错那次什么都没记，修好后照常选、只给一次
    B = boot(game, finder_mod, tmp_path)
    B.g_Rand.seed(7)
    snet = importlib.import_module('cl_snetwar')
    del snet.g_Sent[:]
    w = FakeGame()
    w.m_ID = 32
    hero = Hero(w, 1, 'hero', hp=10000, sid=205)
    game.cl_hero.CBaseHero.InitHero(hero, 1, 1, 205)
    ui = game.gfmod.ui

    def opened():
        return [p for _, p in sent_payloads(snet) if p['o'] == 'open' and p['s'] == 'example_boons.pick']

    send(w.m_LevelCtrl, 'MSG_LEVEL_ROOMGOAL', {'Room': 1})
    send(w.m_LevelCtrl, 'MSG_LEVEL_ROOMGOAL', {'Room': 2})
    [first] = opened()
    hand = [c['sid'] for c in first['d']['cards']]
    # 强制关闭
    click(hero, {'t': first['t'], 's': 'example_boons.pick', 'e': '__close', 'v': 'force'})
    st = B.progress(hero)
    assert not ui.is_open(hero, B.Pick) and st['pending'] == 1 and st['hand'] == hand and st['boons'] == {}
    send(w.m_LevelCtrl, 'MSG_LEVEL_ROOMGOAL', {'Room': 3})                          # 下一个房间：同一手牌、同样的重抽次数
    again = opened()[-1]
    assert [c['sid'] for c in again['d']['cards']] == hand and again['d']['can_reroll'] is True and st['pending'] == 0
    # choose 回调出错：平台关掉界面、回调 on_close("logic-error")，什么都没记
    real_grant = B.grant

    def broken(*a, **k):
        raise RuntimeError('grant failed')

    monkeypatch.setattr(B, 'grant', broken)
    click(hero, {'t': again['t'], 's': 'example_boons.pick', 'e': 'choose', 'i': 0, 'l': 'cards'})
    assert not ui.is_open(hero, B.Pick) and sent_payloads(snet)[-1][1] == {'o': 'close', 's': 'example_boons.pick', 't': again['t']}
    assert st['boons'] == {} and st['hand'] == hand and st['pending'] == 1
    monkeypatch.setattr(B, 'grant', real_grant)
    send(w.m_LevelCtrl, 'MSG_LEVEL_ROOMGOAL', {'Room': 4})                          # 第 4 个房间本来就该抉择：先发欠着的那一手
    third = opened()[-1]
    assert [c['sid'] for c in third['d']['cards']] == hand and st['pending'] == 1
    click(hero, {'t': third['t'], 's': 'example_boons.pick', 'e': 'choose', 'i': 0, 'l': 'cards'})
    assert st['boons'] == {hand[0]: 1} and st['picks'] == 1 and st['pending'] == 0
    fourth = opened()[-1]                                                            # 选完接着发这个房间本来的那一次（新抽的牌）
    assert fourth['t'] != third['t'] and ui.is_open(hero, B.Pick)


def test_roll_rules(game, finder_mod, tmp_path):
    B = boot(game, finder_mod, tmp_path)
    st = {'boons': {s: b['max'] for s, b in B.BOONS.items() if s != 18712}, 'picks': 3, 'pending': 0, 'hand': [], 'rerolls': 0, 'rooms': 0}
    assert B.roll(st) == [18712]                               # 满级的不再出
    st['boons'] = {}
    st['picks'] = 0
    for _ in range(50):
        h = B.roll(st)
        assert len(h) == 3 and len(set(h)) == 3 and all(B.BOONS[s]['rarity'] != 'legendary' for s in h)
