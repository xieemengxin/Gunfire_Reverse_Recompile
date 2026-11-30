# mod 自定义界面（gfmod.ui）的逻辑层：界面登记、按玩家打开 / 更新 / 关闭、事件回传与分发、死亡时自动关闭。
#   * 逻辑层 -> 客户端：GS2CMonsterActionSM(目标英雄, 1, "gfmod:ui:<序号>:<片号>:<片数>:<base64 片>", 0) —— 与击飞 / 形态 / 资源条同一条通道；
#     Trigger 名长度只有 1 字节（CL/cl_duonet/dn_cl_cnetwar.py:73 PacketAddSL(.., 1)），所以 json -> zlib -> base64 后按 CHUNK 分片；
#     消息挂在目标英雄上，各客户端只处理本机英雄的（加载器 ModUi）。
#   * 客户端 -> 逻辑层：原版 C2S 包 C2GSClientEvent(iType=71, lstKey)（CL/cl_cnetwar.py:443 原版只处理 1 / 2）；包一层 cl_cnetwar.C2GSClientEvent，
#     who 是发包玩家的英雄（游戏按连接认人）。lstKey = [魔数, 字节数, 15 位一字...]，内容是事件 JSON。
#   * 界面状态挂在英雄对象上（_gfmod_ui）：英雄重建（换关）即作废；死亡时关掉 close_on_death 的界面。
#   * 作者回调抛异常：on_error="close"（缺省）关掉这个界面（下发 close）并回调 on_close(why="logic-error")——不让 esc_close=False 的模态界面卡住玩家；
#     "keep" 只记日志。玩家在客户端按住 Esc 强制关闭（加载器 Ui.ForceCloseKey）时逻辑层收到 __close，ev.why == "force"。
# 见 modkit/docs/mod_ui.md。
import base64
import json
import traceback
import zlib

from . import _log
from . import _registry
from . import _uispec as U

ATTR = '_gfmod_ui'
g_Screens = {}          # '<mod>.<id>' -> spec（本轮）
g_Seq = [0]
g_Token = [0]
g_Sent = []             # 测试 / 诊断用：最近发出的 (英雄 id, 片数, 字节数)


def _game(name):
    import importlib
    return importlib.import_module(name)


# ---- 登记 ----
def full_id(mod_id, sid):
    return '%s.%s' % (mod_id, sid)


def collect(decl):
    if 'spec' in decl:
        return decl['spec']
    cls = decl['cls']
    sId = decl['meta']['id']
    dMeta = dict((k, v) for k, v in decl['meta'].items() if v is not None)
    try:
        dSpec = U.check_screen(sId, dMeta, getattr(cls, 'layout', None), getattr(cls, 'defaults', None),
                               where='screen %s.%s' % (decl['mod_id'], sId))
    except U.SpecError as e:
        raise ValueError(str(e))
    for sEvent in sorted(U.events(dSpec['layout'])):
        if not callable(_handler(cls, sEvent)):
            raise ValueError('screen %s.%s: event %r has no method %s(cls, ev) in class %s'
                             % (decl['mod_id'], sId, sEvent, sEvent, cls.__name__))
    dSpec = dict(dSpec)
    dSpec['cls'] = cls
    dSpec['mod'] = decl['mod_id']
    dSpec['full'] = full_id(decl['mod_id'], sId)
    decl['spec'] = dSpec
    return dSpec


def apply_screen(decl):
    dSpec = collect(decl)
    g_Screens[dSpec['full']] = dSpec
    _log.write('GFDIAG ui register screen=%s modal=%s hash=%s events=%s' % (dSpec['full'], dSpec['modal'], dSpec['hash'],
                                                                           sorted(U.events(dSpec['layout']))))


def begin_round():
    g_Screens.clear()


def _handler(cls, sName):
    for oKlass in getattr(cls, '__mro__', (cls,)):
        if sName in oKlass.__dict__:
            oFn = oKlass.__dict__[sName]
            if isinstance(oFn, (classmethod, staticmethod)):
                return getattr(cls, sName)
            if callable(oFn):
                return lambda ev, _f=oFn: _f(cls, ev)
            return None
    return None


def resolve(screen):
    """界面类 / '<id>' / '<mod>.<id>' -> spec。"""
    if isinstance(screen, str):
        if screen in g_Screens:
            return g_Screens[screen]
        lHit = [s for s in g_Screens.values() if s['id'] == screen]
        if len(lHit) == 1:
            return lHit[0]
        raise ValueError('ui screen %r is not registered this round%s' % (screen, ' (ambiguous, write <mod>.<id>)' if lHit else ''))
    for s in g_Screens.values():
        if s['cls'] is screen:
            return s
    raise ValueError('ui screen %r is not a @ui.screen registered this round' % (screen,))


# ---- 下发 ----
def encode(payload):
    sJson = json.dumps(payload, ensure_ascii=False, separators=(',', ':'), sort_keys=True)
    sB64 = base64.b64encode(zlib.compress(sJson.encode('utf-8'), 9)).decode('ascii')
    lChunks = [sB64[i:i + U.CHUNK] for i in range(0, len(sB64), U.CHUNK)] or ['']
    if len(lChunks) > U.MAX_CHUNKS:
        raise ValueError('ui data too large: %d bytes compressed (limit %d chunks of %d)' % (len(sB64), U.MAX_CHUNKS, U.CHUNK))
    g_Seq[0] = (g_Seq[0] + 1) % 10000
    iSeq = g_Seq[0]
    return ['%s%d:%d:%d:%s' % (U.UI_PREFIX, iSeq, i, len(lChunks), c) for i, c in enumerate(lChunks)], len(sJson)


def _send(oHero, payload):
    lMsgs, iBytes = encode(payload)
    oNet = _game('cl_snetwar')
    for sMsg in lMsgs:
        oNet.GS2CMonsterActionSM(oHero, 1, sMsg, 0.0)
    g_Sent.append((getattr(oHero, 'm_ID', None), len(lMsgs), iBytes))
    del g_Sent[:-50]
    return len(lMsgs), iBytes


def _raw(who):
    from . import _ctx
    oHero = _ctx.raw_of(who)
    if oHero is None:
        raise ValueError('ui: no player hero given')
    return oHero


def _states(oHero):
    d = getattr(oHero, ATTR, None)
    if not isinstance(d, dict):
        d = {}
        setattr(oHero, ATTR, d)
    return d


def _check_data(sWhere, data):
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ValueError('%s: data must be a dict' % sWhere)
    try:
        json.dumps(data)
    except (TypeError, ValueError) as e:
        raise ValueError('%s: data must contain only str / number / bool / None / list / dict (%s)' % (sWhere, e))
    return data


def open(who, screen, data=None):
    """给这名玩家打开界面（已开着就整体换成新数据）。返回打开令牌。"""
    oHero = _raw(who)
    dSpec = resolve(screen)
    dData = dict(_check_data('ui.open %s' % dSpec['full'], data))
    g_Token[0] = g_Token[0] % 65535 + 1
    iToken = g_Token[0]
    _states(oHero)[dSpec['full']] = {'token': iToken, 'data': dData}
    iChunks, iBytes = _send(oHero, {'o': 'open', 's': dSpec['full'], 't': iToken, 'h': dSpec['hash'], 'd': dData})
    _log.write('GFDIAG ui open screen=%s hero=%s token=%d bytes=%d chunks=%d' % (dSpec['full'], getattr(oHero, 'm_ID', '?'), iToken, iBytes, iChunks))
    return iToken


def update(who, screen, data):
    """改已打开界面的部分数据（浅合并）。没打开返回 False。"""
    oHero = _raw(who)
    dSpec = resolve(screen)
    dState = _states(oHero).get(dSpec['full'])
    if dState is None:
        return False
    dPatch = _check_data('ui.update %s' % dSpec['full'], data)
    dState['data'].update(dPatch)
    iChunks, iBytes = _send(oHero, {'o': 'update', 's': dSpec['full'], 't': dState['token'], 'd': dPatch})
    _log.write('GFDIAG ui update screen=%s hero=%s keys=%s bytes=%d chunks=%d' % (dSpec['full'], getattr(oHero, 'm_ID', '?'), sorted(dPatch), iBytes, iChunks))
    return True


def close(who, screen=None, why='author'):
    """关一个界面（screen=None 关这名玩家的全部）。不调 on_close（那是玩家 / 平台关掉时的回调）。"""
    oHero = _raw(who)
    dStates = _states(oHero)
    if screen is None:
        if dStates:
            dStates.clear()
            _send(oHero, {'o': 'close_all'})
            _log.write('GFDIAG ui close-all hero=%s why=%s' % (getattr(oHero, 'm_ID', '?'), why))
        return
    dSpec = resolve(screen)
    dState = dStates.pop(dSpec['full'], None)
    if dState is not None:
        _send(oHero, {'o': 'close', 's': dSpec['full'], 't': dState['token']})
        _log.write('GFDIAG ui close screen=%s hero=%s why=%s' % (dSpec['full'], getattr(oHero, 'm_ID', '?'), why))


def is_open(who, screen):
    return resolve(screen)['full'] in _states(_raw(who))


def data_of(who, screen):
    dState = _states(_raw(who)).get(resolve(screen)['full'])
    return None if dState is None else dState['data']


# ---- 事件 ----
class UiEvent(object):
    """回调参数：player（发事件的玩家英雄，游戏对象）、hero（门面 Unit）、screen、event、widget、index、value、data、item、why。"""

    def __init__(self, oHero, dSpec, dState, dMsg):
        from . import _ctx
        self.player = oHero
        self.hero = _ctx.unit(oHero)
        self.screen = dSpec['full']
        self.event = dMsg.get('e')
        self.widget = dMsg.get('w')
        self.index = dMsg.get('i', -1)
        self.value = dMsg.get('v')
        self.why = dMsg.get('why')
        self.data = dState['data'] if dState else {}
        self.item = None
        sList = dMsg.get('l')
        if isinstance(sList, str) and isinstance(self.data.get(sList), list) and isinstance(self.index, int) and 0 <= self.index < len(self.data[sList]):
            self.item = self.data[sList][self.index]
        self._spec = dSpec

    def update(self, data=None, **kw):
        d = dict(data or {})
        d.update(kw)
        return update(self.player, self._spec['full'], d)

    def close(self):
        close(self.player, self._spec['full'], why='handler')

    def __repr__(self):
        return 'UiEvent(%s %s widget=%s index=%s value=%r)' % (self.screen, self.event, self.widget, self.index, self.value)


def decode_event(lstKey):
    bData = U.unpack_event_bytes(lstKey)
    if bData is None:
        return None
    try:
        dMsg = json.loads(bData.decode('utf-8'))
    except Exception:
        return None
    return dMsg if isinstance(dMsg, dict) else None


def on_error_of(dSpec):
    return dSpec.get('on_error', 'close')


def _call(dSpec, sName, ev, oHero=None, dState=None):
    """调作者回调；异常记 logic-error。事件回调（给了 oHero / dState）出错且 on_error="close" 时关掉这个界面并回调 on_close。"""
    fn = _handler(dSpec['cls'], sName)
    if fn is None:
        return False
    try:
        fn(ev)
    except Exception:
        bClose = oHero is not None and dState is not None and on_error_of(dSpec) == 'close'
        _log.write('GFDIAG ui logic-error screen=%s event=%s on_error=%s\n%s' % (dSpec['full'], sName, on_error_of(dSpec), traceback.format_exc()))
        if bClose:
            _close_after_error(oHero, dSpec, dState)
    return True


def _close_after_error(oHero, dSpec, dState):
    """on_error="close"：回调出错的那一次打开（同一个状态对象）还开着就关掉、下发 close，再回调 on_close(why="logic-error")。
    回调里已经 ev.close() 或重开过（状态对象换了）就不动——新开的那一个与这次出错无关。"""
    sFull = dSpec['full']
    dStates = _states(oHero)
    if dStates.get(sFull) is not dState:
        return
    dStates.pop(sFull, None)
    try:
        _send(oHero, {'o': 'close', 's': sFull, 't': dState['token']})
    except Exception as e:
        _log.write('GFDIAG ui close-error screen=%s: %s' % (sFull, e))
    _log.write('GFDIAG ui close screen=%s hero=%s why=logic-error' % (sFull, getattr(oHero, 'm_ID', '?')))
    _call(dSpec, 'on_close', UiEvent(oHero, dSpec, dState, {'e': '__close', 'why': 'logic-error'}))


def handle_event(oHero, lstKey):
    dMsg = decode_event(lstKey)
    if dMsg is None:
        _log.write('GFDIAG ui event-bad hero=%s words=%d' % (getattr(oHero, 'm_ID', '?'), len(lstKey or ())))
        return
    sScreen = dMsg.get('s')
    dSpec = g_Screens.get(sScreen)
    dStates = _states(oHero)
    dState = dStates.get(sScreen)
    if dSpec is None or dState is None or dState['token'] != dMsg.get('t'):
        _log.write('GFDIAG ui event-stale hero=%s screen=%s token=%s open=%s event=%s' % (getattr(oHero, 'm_ID', '?'), sScreen, dMsg.get('t'),
                                                                                         dState['token'] if dState else None, dMsg.get('e')))
        return
    sEvent = dMsg.get('e')
    _log.write('GFDIAG ui event hero=%s screen=%s event=%s widget=%s index=%s value=%r' % (getattr(oHero, 'm_ID', '?'), sScreen, sEvent, dMsg.get('w'),
                                                                                          dMsg.get('i'), dMsg.get('v')))
    if sEvent in U.BUILTIN_EVENTS:
        dStates.pop(sScreen, None)        # 客户端已经关掉（Esc / 关闭钮 / 按住 Esc 强制关闭 v="force" / 渲染出错）
        if sEvent == '__error':
            _log.write('GFDIAG ui client-error screen=%s hero=%s detail=%s' % (sScreen, getattr(oHero, 'm_ID', '?'), dMsg.get('v')))
        dMsg.setdefault('why', 'error' if sEvent == '__error' else dMsg.get('v') or 'closed')
        _call(dSpec, 'on_close', UiEvent(oHero, dSpec, dState, dMsg))
        return
    if sEvent not in U.events(dSpec['layout']):
        _log.write('GFDIAG ui event-unknown screen=%s event=%s' % (sScreen, sEvent))
        return
    _call(dSpec, sEvent, UiEvent(oHero, dSpec, dState, dMsg), oHero, dState)


def _on_client_event(orig, who, iType, lstClientKey, *args, **kwargs):
    if iType != U.EVENT_TYPE:
        return orig(who, iType, lstClientKey, *args, **kwargs)
    try:
        handle_event(who, list(lstClientKey or ()))
    except Exception:
        _log.write('GFDIAG ui event-error\n' + traceback.format_exc())
    return None


def _on_die(orig, self, *args, **kwargs):
    oRet = orig(self, *args, **kwargs)
    dStates = getattr(self, ATTR, None)
    if dStates:
        for sFull in sorted(dStates):
            dSpec = g_Screens.get(sFull)
            if dSpec is None or not dSpec['close_on_death']:
                continue
            dState = dStates.pop(sFull)
            try:
                _send(self, {'o': 'close', 's': sFull, 't': dState['token']})
            except Exception as e:
                _log.write('GFDIAG ui close-error screen=%s: %s' % (sFull, e))
            _log.write('GFDIAG ui close screen=%s hero=%s why=death' % (sFull, getattr(self, 'm_ID', '?')))
            _call(dSpec, 'on_close', UiEvent(self, dSpec, dState, {'e': '__close', 'why': 'death'}))
    return oRet


def install():
    from . import _hooks
    _hooks.wrap('cl_cnetwar', 'C2GSClientEvent')(_on_client_event)
    _hooks.wrap('cl_warrior', 'CWarrior.Die')(_on_die)


def inspect_screen(sFull):
    dSpec = g_Screens.get(sFull)
    if dSpec is None:
        return {'found': False}
    return {'found': True, 'modal': dSpec['modal'], 'hash': dSpec['hash'], 'events': sorted(U.events(dSpec['layout'])), 'on_error': on_error_of(dSpec)}


def _declare(mod_id, sid, cls, meta):
    return _registry.declare('ui_screen', mod_id, full_id(mod_id, sid), None, cls, meta)
