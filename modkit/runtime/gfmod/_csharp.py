# mod 的 C# 插件与逻辑层之间的通道（gfmod.csharp），以及自定义节点（node.Custom）逻辑层一半的命中核对。见 modkit/docs/csharp_plugins.md。
# 复用 gfmod.ui 调研过的两条通道（docs/mod_ui.md §1），不另造协议：
#   * 逻辑层 -> 客户端：GS2CMonsterActionSM(目标英雄, 1, "gfmod:cs:<序号>:<片号>:<片数>:<base64 片>", 0)，json -> zlib -> base64 分片（同 _ui.encode）；
#     内容 {"m": mod id, "c": 频道, "d": 数据, "to": "self" | "all"}：self 只有该英雄的本机客户端处理，all 每个客户端都处理。
#   * 客户端 -> 逻辑层：原版 C2S 包 C2GSClientEvent(iType=72, lstKey)（原版只处理 1 / 2，界面用 71），lstKey 编码同界面事件（魔数 + 15 位一字，_uispec.pack_event_bytes）；
#     who 是发包玩家的英雄（游戏按连接认人）。内容：
#       {"k": "msg", "m": mod, "c": 频道, "d": 数据}                                         -> @csharp.on(频道) 的处理函数
#       {"k": "hit", "m": mod, "s": 技能, "n": 节点, "p": [x, y, z], "r": 半径, "o": 对象号?, "g": tag?}  -> 自定义节点的命中（核对后调节点的 Hit）
#       {"k": "node", "m": mod, "s": 技能, "n": 节点, "d": 数据}                              -> 自定义节点类的 CustomEvent(cls, skill, data)
import base64
import json
import math
import sys
import traceback
import zlib

from . import _cast
from . import _ctx
from . import _log
from . import _skillspec as S
from . import _uispec as U

EVENT_TYPE = S.CSHARP_EVENT_TYPE
PREFIX = 'gfmod:cs:'
TO = ('self', 'all')
MAX_SEND_CHUNKS = 60
DIAG_MAX = 20

g_Handlers = {}     # (mod id, 频道) -> fn(ev)；同一个键再登记就替换（mod 模块每局重新导入）
g_Live = {}         # (英雄 id, 技能, 节点) -> [state]：正在跑的自定义节点实例（逻辑层的 Timer 载体存活期间）
g_Seq = [0]
g_Sent = []         # 测试 / 诊断：最近发出的 (英雄 id, 片数, 字节数)
g_DiagCount = {}


def _game(name):
    import importlib
    return importlib.import_module(name)


def diag(key, text, limit=DIAG_MAX):
    n = g_DiagCount.get(key, 0)
    if n >= limit:
        return
    g_DiagCount[key] = n + 1
    _log.write('GFDIAG csharp %s' % text)


def begin_round():
    g_Live.clear()


def _caller_mod(depth=2):
    try:
        sName = sys._getframe(depth).f_globals.get('__name__', '')
    except Exception:
        return None
    lParts = sName.split('.')
    return lParts[1] if len(lParts) >= 2 and lParts[0] == 'gfmods' else None


def _mod_or_caller(mod):
    sMod = mod or _caller_mod(3)
    if not sMod:
        raise ValueError('gfmod.csharp: cannot tell which mod this is (call it from a gfmods.<id> module, or pass mod="<id>")')
    return sMod


# ---- 逻辑层 -> 客户端 ----
def encode(payload):
    sJson = json.dumps(payload, ensure_ascii=False, separators=(',', ':'), sort_keys=True)
    sB64 = base64.b64encode(zlib.compress(sJson.encode('utf-8'), 9)).decode('ascii')
    lChunks = [sB64[i:i + U.CHUNK] for i in range(0, len(sB64), U.CHUNK)] or ['']
    if len(lChunks) > MAX_SEND_CHUNKS:
        raise ValueError('csharp.send: data too large: %d bytes compressed (limit %d chunks of %d)' % (len(sB64), MAX_SEND_CHUNKS, U.CHUNK))
    g_Seq[0] = (g_Seq[0] + 1) % 10000
    return ['%s%d:%d:%d:%s' % (PREFIX, g_Seq[0], i, len(lChunks), c) for i, c in enumerate(lChunks)], len(sJson)


def send(who, channel, data=None, to='self', mod=None):
    """发给 C# 插件（ctx.Logic.On(channel) 的处理函数）。who：英雄（对象 / Unit / 技能对象的施放者）；to="self" 只有这个英雄的本机客户端收到，
    "all" 场景里每个客户端都收到（消息仍挂在这个英雄上）。data 要能 json.dumps。返回片数。"""
    sMod = _mod_or_caller(mod)
    if not isinstance(channel, str) or not channel:
        raise ValueError('csharp.send: channel must be a non-empty string')
    if to not in TO:
        raise ValueError('csharp.send: to must be "self" or "all", got %r' % (to,))
    oHero = _ctx.raw_of(who)
    if oHero is not None and hasattr(oHero, 'm_Update') and hasattr(oHero, 'GetAttack'):
        oHero = oHero.GetAttack()       # 技能对象 -> 施放者
    if oHero is None:
        raise ValueError('csharp.send: no hero given')
    lMsgs, iBytes = encode({'m': sMod, 'c': channel, 'd': data, 'to': to})
    oNet = _game('cl_snetwar')
    for sMsg in lMsgs:
        oNet.GS2CMonsterActionSM(oHero, 1, sMsg, 0.0)
    g_Sent.append((getattr(oHero, 'm_ID', None), len(lMsgs), iBytes))
    del g_Sent[:-50]
    diag('send-%s-%s' % (sMod, channel), 'send mod=%s channel=%s hero=%s to=%s bytes=%d chunks=%d' % (sMod, channel, getattr(oHero, 'm_ID', '?'), to, iBytes, len(lMsgs)))
    return len(lMsgs)


# ---- 客户端 -> 逻辑层 ----
class Message(object):
    """@csharp.on 处理函数的参数：ev.player（发包玩家的英雄）、ev.mod、ev.channel、ev.data；ev.reply(数据) 发回这名玩家的插件（同一频道）。"""

    def __init__(self, oHero, sMod, sChannel, data):
        self.player = oHero
        self.mod = sMod
        self.channel = sChannel
        self.data = data

    def reply(self, data, channel=None):
        return send(self.player, channel or self.channel, data, 'self', self.mod)

    def __repr__(self):
        return 'csharp.Message(mod=%r, channel=%r, data=%r)' % (self.mod, self.channel, self.data)


def on(channel, mod=None):
    """@csharp.on("频道")：登记处理 C# 插件 ctx.Logic.Send(频道, json) 的函数 fn(ev)。同一 (mod, 频道) 只有一个处理函数（再登记就替换）。"""
    sMod = _mod_or_caller(mod)

    def deco(fn):
        g_Handlers[(sMod, channel)] = fn
        return fn
    return deco


def decode_event(lstKey):
    bData = U.unpack_event_bytes(lstKey)
    if bData is None:
        return None
    try:
        dMsg = json.loads(bData.decode('utf-8'))
    except Exception:
        return None
    return dMsg if isinstance(dMsg, dict) else None


def handle_event(oHero, lstKey):
    dMsg = decode_event(lstKey)
    iHero = getattr(oHero, 'm_ID', '?')
    if dMsg is None:
        diag('event-bad', 'event-bad hero=%s words=%d' % (iHero, len(lstKey or ())))
        return
    sKind = dMsg.get('k')
    sMod = dMsg.get('m')
    if sKind == 'msg':
        fn = g_Handlers.get((sMod, dMsg.get('c')))
        if fn is None:
            diag('msg-nohandler-%s-%s' % (sMod, dMsg.get('c')), 'msg-nohandler mod=%s channel=%s hero=%s（逻辑层没有 @csharp.on(%r)）' % (sMod, dMsg.get('c'), iHero, dMsg.get('c')))
            return
        try:
            fn(Message(oHero, sMod, dMsg.get('c'), dMsg.get('d')))
        except Exception:
            _log.write('GFDIAG csharp logic-error mod=%s channel=%s\n%s' % (sMod, dMsg.get('c'), traceback.format_exc()))
        return
    if sKind == 'hit':
        node_hit(oHero, dMsg)
        return
    if sKind == 'node':
        node_event(oHero, dMsg)
        return
    diag('event-unknown-%s' % sKind, 'event-unknown kind=%r hero=%s' % (sKind, iHero))


def _on_client_event(orig, who, iType, lstClientKey, *args, **kwargs):
    if iType != EVENT_TYPE:
        return orig(who, iType, lstClientKey, *args, **kwargs)
    try:
        handle_event(who, list(lstClientKey or ()))
    except Exception:
        _log.write('GFDIAG csharp event-error\n' + traceback.format_exc())
    return None


def install():
    from . import _hooks
    _hooks.wrap('cl_cnetwar', 'C2GSClientEvent')(_on_client_event)


# ---- 自定义节点（node.Custom）----
def _hero_id(oSkill):
    from . import _skill
    return _skill._hero_id(oSkill)


def node_started(cls, oSkill):
    tKey = (_hero_id(oSkill), cls._gf_sid, cls.m_SID)
    dState = {'skill': oSkill, 'cls': cls, 'hits': 0, 'victims': {}}
    g_Live.setdefault(tKey, []).append(dState)
    diag('node-start-%s-%s' % (cls._gf_sid, cls.m_SID), 'node-start mod=%s sid=%s node=%s name=%s hero=%s live=%d'
         % (cls._gf_mod, cls._gf_sid, cls.m_SID, cls._gf_custom, tKey[0], len(g_Live[tKey])))


def node_ended(cls, oSkill):
    tKey = (_hero_id(oSkill), cls._gf_sid, cls.m_SID)
    lStates = g_Live.get(tKey)
    if not lStates:
        return
    for dState in list(lStates):
        if dState['skill'] is oSkill:
            lStates.remove(dState)
            diag('node-end-%s-%s' % (cls._gf_sid, cls.m_SID), 'node-end sid=%s node=%s hero=%s hits=%d' % (cls._gf_sid, cls.m_SID, tKey[0], dState['hits']))
    if not lStates:
        g_Live.pop(tKey, None)


def _live(oHero, dMsg):
    try:
        tKey = (getattr(oHero, 'm_ID', None), int(dMsg.get('s')), int(dMsg.get('n')))
    except (TypeError, ValueError):
        return None
    lStates = [d for d in g_Live.get(tKey) or () if not getattr(d['skill'], 'm_HaltRS', None)]
    if not lStates:
        return None
    dState = lStates[-1]          # 同一节点同时有几个实例（武器连发）时取最近建的
    return dState if dState['cls']._gf_mod == dMsg.get('m') else None


def _vec(v):
    if not isinstance(v, (list, tuple)) or len(v) != 3:
        return None
    try:
        t = tuple(float(x) for x in v)
    except (TypeError, ValueError):
        return None
    return t if all(x == x and abs(x) < 1e6 for x in t) else None


def _dist(a, b):
    return math.sqrt(sum((float(a[i]) - float(b[i])) ** 2 for i in range(3)))


def node_hit(oHero, dMsg):
    """客户端（C# 插件 ReportHit / ReportHitObject）上报的命中：核对后对每个受击者调一次节点的 Hit（m_Update['CurVID'] 换成受击者，同 deal_to）。
    核对（逻辑层权威）：节点实例还活着且属于发包的玩家；本实例累计不超过 max_hits；命中点离施放者不超过 max_range；半径不超过 hit_radius；
    受击者是游戏取目标认的敌人（_cast.targets_in，同 fx.area），活着，同一个受击者不超过 per_victim 次。"""
    iHero = getattr(oHero, 'm_ID', '?')
    dState = _live(oHero, dMsg)
    if dState is None:
        diag('hit-stale-%s' % dMsg.get('s'), 'hit-stale hero=%s sid=%s node=%s（节点已结束或不是这名玩家的）' % (iHero, dMsg.get('s'), dMsg.get('n')))
        return 0
    cls, oSkill = dState['cls'], dState['skill']
    dVals = cls._gf_fixed
    iLeft = int(dVals['max_hits']) - dState['hits']
    if iLeft <= 0:
        diag('hit-cap-%s-%s' % (cls._gf_sid, cls.m_SID), 'hit-cap sid=%s node=%s max_hits=%s' % (cls._gf_sid, cls.m_SID, dVals['max_hits']))
        return 0
    vPoint = _vec(dMsg.get('p'))
    try:
        vSelf = tuple(oHero.GetPos())
    except Exception:
        vSelf = None
    if vPoint is None or vSelf is None or _dist(vPoint, vSelf) > dVals['max_range'] + 0.5:
        diag('hit-range-%s-%s' % (cls._gf_sid, cls.m_SID), 'hit-reject sid=%s node=%s reason=range point=%s self=%s max_range=%s'
             % (cls._gf_sid, cls.m_SID, vPoint, vSelf, dVals['max_range']))
        return 0
    iObj = dMsg.get('o')
    if iObj is not None:
        # 按对象号：直接按号取对象核对（活着、是怪物、离施放者不超过 max_range），不再走一遍物理查询（实机：物理球查询对客户端报的点取不到目标）
        oV = _object(oHero, iObj)
        sWhy = _victim_problem(oHero, oV, dVals['max_range'] + 0.5)
        lVictims = [oV] if sWhy is None else []
        sHow = 'object=%s%s' % (iObj, '' if sWhy is None else ' rejected=' + sWhy)
    else:
        try:
            fR = float(dMsg.get('r', 0))
        except (TypeError, ValueError):
            fR = 0.0
        fR = max(0.1, min(fR, dVals['hit_radius']))
        lVictims = _cast.targets_in(oHero, fR, vPoint)
        lVictims.sort(key=lambda o: _dist(tuple(o.GetPos()), vPoint))
        sHow = 'radius=%.2f' % fR
    iDone = 0
    from . import _skill
    _skill._cache(oSkill)['custom_hit'] = {'point': vPoint, 'tag': dMsg.get('g'), 'node': cls.m_SID}     # Hit 回调里可读：这一击的上报点与 tag
    for oV in lVictims:
        if iDone >= iLeft:
            break
        iVid = getattr(oV, 'm_ID', None)
        iSeen = dState['victims'].get(iVid, 0)
        if iSeen >= dVals['per_victim']:
            continue
        dState['victims'][iVid] = iSeen + 1
        dState['hits'] += 1
        iDone += 1
        oOld = oSkill.m_Update.get('CurVID', _MISSING)
        oSkill.m_Update['CurVID'] = iVid
        try:
            cls.Hit(oSkill)
        except Exception:
            _log.write('GFDIAG csharp logic-error sid=%s node=%s Hit\n%s' % (cls._gf_sid, cls.m_SID, traceback.format_exc()))
        finally:
            if oOld is _MISSING:
                oSkill.m_Update.pop('CurVID', None)
            else:
                oSkill.m_Update['CurVID'] = oOld
    diag('hit-%s-%s' % (cls._gf_sid, cls.m_SID), 'hit sid=%s node=%s hero=%s %s candidates=%d dealt=%d total=%d/%s tag=%s point=%s self=%s nearest=%s'
         % (cls._gf_sid, cls.m_SID, iHero, sHow, len(lVictims), iDone, dState['hits'], dVals['max_hits'], dMsg.get('g'),
            _fmt(vPoint), _fmt(vSelf), _nearest(oHero, vPoint, dVals['max_range'] + 0.5)), 60)
    return iDone


_MISSING = object()


def _fmt(v):
    return '(%s)' % ','.join('%.2f' % float(x) for x in v) if v else '-'


def _object(oHero, iObj):
    try:
        oGame = getattr(oHero, 'm_Game', None)
        return oGame.GetObject(int(iObj)) if oGame is not None else None
    except Exception:
        return None


def _victim_problem(oHero, oV, fRange):
    """按对象号上报的受击者能不能结算：None = 可以，否则是原因。"""
    if oV is None:
        return 'no-such-object'
    if oV is oHero:
        return 'self'
    D = _game('cl_commondefines')
    if not getattr(oV, 'm_FightType', 0) & D.WARRIOR_MONSTER:
        return 'not-monster'
    try:
        if oV.IsDead():
            return 'dead'
        if _dist(tuple(oV.GetPos()), tuple(oHero.GetPos())) > fRange:
            return 'out-of-range'
    except Exception:
        return 'no-position'
    return None


def _nearest(oHero, vPoint, fRange):
    """诊断：施放者 max_range 内离上报点最近的敌人（对象号 / 距离 / 位置）。"""
    try:
        lNear = _cast.targets_in(oHero, fRange)
    except Exception as e:
        return 'error:%s' % e
    if not lNear or vPoint is None:
        return 'none'
    o = min(lNear, key=lambda x: _dist(tuple(x.GetPos()), vPoint))
    return '%s@%.2f%s' % (getattr(o, 'm_ID', '?'), _dist(tuple(o.GetPos()), vPoint), _fmt(tuple(o.GetPos())))


def node_event(oHero, dMsg):
    dState = _live(oHero, dMsg)
    if dState is None:
        diag('node-event-stale-%s' % dMsg.get('s'), 'node-event-stale hero=%s sid=%s node=%s' % (getattr(oHero, 'm_ID', '?'), dMsg.get('s'), dMsg.get('n')))
        return
    cls = dState['cls']
    oEntry = cls._gf_custom_event
    if oEntry is None:
        diag('node-event-nohandler-%s-%s' % (cls._gf_sid, cls.m_SID), 'node-event-nohandler sid=%s node=%s（节点类没有 CustomEvent(cls, skill, data)）' % (cls._gf_sid, cls.m_SID))
        return
    fn, bStatic = oEntry
    try:
        if bStatic:
            fn(dState['skill'], dMsg.get('d'))
        else:
            fn(cls, dState['skill'], dMsg.get('d'))
    except Exception:
        _log.write('GFDIAG csharp logic-error sid=%s node=%s CustomEvent\n%s' % (cls._gf_sid, cls.m_SID, traceback.format_exc()))


def inspect():
    return {'handlers': sorted('%s:%s' % k for k in g_Handlers), 'live': dict(('%s/%s/%s' % k, len(v)) for k, v in g_Live.items())}
