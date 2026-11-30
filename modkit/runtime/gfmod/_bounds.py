# 受控位移期间跳过逻辑层的"场景边界"拦截，结束时保证人回到场景盒内（docs/skill_from_scratch.md「位移被拉回」）。
#
# 场景边界（m1logic4，RVA 相对模块基址）：逻辑层 PhysX 场景 PxAdapter::CPaScene 里的一个轴对齐盒（+44 最大角、+56 最小角），
#   初值 (0,0,0)（构造 0x757F60），加载时对每个载入的区域（pxscene 的 Area.bounds）取并集（0x758B70）；
#   Scene_IsSafePos(场景, 点[, 位移]) = 点与"点 + 位移"都在盒内（0xAD880 -> 0xCCD70），Scene_GetSize 返回同一个盒（0xAD5A0），
#   即 cl_scene CVirtualScene.m_BoundMax / m_BoundMin（cl_scene/mobject.py:197）；Scene_Walk 不看它（0xA9BC0）。
#   不是碰撞体，客户端看不到：盒顶 = 区域里最高的碰撞体顶（gfmaps 自建地图是几何包围盒 + 1 米，build_map.py build_pxsc）。
# 逻辑层拿它拦玩家（clientlogic）：
#   CCtrlInterface.CheckMoveAttr（cl_movectrl/clientctrl.py:52）：起点或终点出盒 -> 这段移动包被丢掉（不 Stop，逻辑位置停住）；
#   net.C2GSMove（cl_movectrl/net.py:90）：包的起点 ValidWarningPos 不过（出盒；向下多留 30 米）-> WalkTo(出生点) + 停止包；
#   CPushStatus.ServerUpdate（clientctrl.py:300）：被推（PushHeroVictim）期间出盒 -> Stop('invalidpos') + WalkTo(出生点)。
#   位移节点进行中逻辑位置停住 / 被挪走 -> 状态切换 -> CDashStatus.OnExit -> ExitDashCheck -> Halt('ServerStop')（crt_winkpos.py:274）。
# 本模块：英雄处在"受控位移窗口"里时，在这三个入口处理它的移动期间，两个盒判断（Scene_IsSafePos / ValidWarningPos）对它答"在盒内"；
#   窗口由 @skill 的位移节点（DISPLACEMENT_KINDS）打开、技能结束 / 打断（含死亡、换场景）时关闭；fx.launch / knockback 打英雄时也开，被推结束时关。
#   同一技能的节点之间（如终结技的悬停）不关；新技能在旧技能收尾前加入就接着用同一个窗口。
#   关闭时人不在盒内 -> 拉回到路径上最后一个在盒内的点（再往回 RESTORE_MARGIN 米），写法同原版 invalidpos：Stop + WalkTo + Stop。
from . import _log

DISPLACEMENT_KINDS = ('WinkPos', 'JumpAttack', 'JumpCrash')   # 与 _skillspec.DISPLACEMENT_KINDS 同值
OWNER_MAX_SECONDS = 30.0      # 技能一直没收到 End / Halt（对象被游戏直接回收）时，窗口最长保留多久（同 _skill.ACTIVE_MAX_SECONDS）
PUSH_GRACE_SECONDS = 1.0      # fx.launch / knockback：被推时长之外再留多久（推动结束 CPushStatus.OnExit 时正常关）
ACK_MAX_SECONDS = 3.0         # 拉回后等客户端回 MoveBack 的最长时间：期间 C2GSMove 的出盒检查仍放过（这些包本来就被丢掉，cl_movectrl clientctrl.py:615）
RESTORE_MARGIN = 0.25         # 拉回点比盒边界再往回多少米（下一包接着往外走一点也不会立刻被拒）
BISECT_STEPS = 12
FINISH_KEY = 'gfmod_bounds_finish'
SKIP_DIAG_MAX = 40

g_Windows = {}      # 英雄 ID -> _Window
g_Movers = []       # 正在处理哪个英雄的移动（三个入口的包装压栈）
g_Raw = [0]         # > 0：本模块自己在问真实答案，不放过
g_Acks = {}         # 英雄 ID -> (MoveBackCheck 帧, 截止帧)
g_Count = {'skip': 0}


def _frames(seconds):
    try:
        import cl_only
        return max(1, int(round(seconds * cl_only.GAME_FRAME)))
    except Exception:
        return max(1, int(round(seconds * 25)))


def _now(oGame):
    try:
        return oGame.GetFrameNum()
    except Exception:
        return 0


def _pos(v):
    try:
        return '(%.1f, %.1f, %.1f)' % (v[0], v[1], v[2])
    except Exception:
        return repr(v)


def real_safe(oGame, iScene, vPos, vDisp=None):
    """逻辑层场景盒的真实答案（不受窗口影响）。"""
    g_Raw[0] += 1
    try:
        return bool(oGame.Scene_IsSafePos(iScene, vPos) if vDisp is None else oGame.Scene_IsSafePos(iScene, vPos, vDisp))
    finally:
        g_Raw[0] -= 1


def _lerp(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)


def _dist(a, b):
    return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2) ** 0.5


class _Window(object):
    def __init__(self, oHero):
        self.hero = oHero.m_ID
        self.player = getattr(oHero, 'm_PlayerID', '?')
        self.game = oHero.m_Game
        self.scene = oHero.m_Scene
        self.owners = {}          # 键 -> (技能 SID, 截止帧)
        self.active = False       # 当前是否放过边界检查（位移节点打开；bounds_check=True 的节点关上）
        self.sid = None
        self.node = None
        self.skipped = 0
        self.last_safe = None     # 路径上最后一个在盒内的点
        self.after_safe = None    # 它之后第一个出盒的点（拉回时在这两点之间二分出盒边界）
        self.why = None
        self.sample(oHero)

    def sample(self, oHero):
        vPos = tuple(oHero.GetPos())
        if real_safe(self.game, self.scene, vPos):
            self.last_safe, self.after_safe = vPos, None
        elif self.after_safe is None:
            self.after_safe = vPos
        return vPos

    def prune(self):
        iNow = _now(self.game)
        for k in [k for k, (_s, iEnd) in self.owners.items() if iNow > iEnd]:
            self.owners.pop(k, None)
            self.why = 'stale'

    def restore_point(self):
        a, b = self.last_safe, self.after_safe
        if a is None or b is None:
            return a
        lo, hi = a, b
        for _ in range(BISECT_STEPS):     # 盒是凸的：从盒内点到盒外点的线段只穿出一次
            mid = _lerp(lo, hi, 0.5)
            if real_safe(self.game, self.scene, mid):
                lo = mid
            else:
                hi = mid
        d = _dist(a, b)
        if d < 1e-6:
            return lo
        k = RESTORE_MARGIN / d          # 沿来路（b -> a 的方向）往回 RESTORE_MARGIN 米，可以越过 a（凸盒：来路在盒内）
        vBack = (lo[0] + (a[0] - b[0]) * k, lo[1] + (a[1] - b[1]) * k, lo[2] + (a[2] - b[2]) * k)
        return vBack if real_safe(self.game, self.scene, vBack) else lo


def window_of(iHero):
    return g_Windows.get(iHero)


def join(oHero, key, sid, seconds, active=None, node=None):
    """把一个"受控位移来源"（一次技能施放 / 一次被推）登记到英雄的窗口；没有窗口就开一个（记下起点）。"""
    if oHero is None or getattr(oHero, 'm_ID', None) is None or getattr(oHero, 'm_Game', None) is None:
        return None              # 不在对局里的对象没有场景盒
    w = g_Windows.get(oHero.m_ID)
    if w is None or w.scene != getattr(oHero, 'm_Scene', None):
        w = g_Windows[oHero.m_ID] = _Window(oHero)
    try:
        oHero.Remove_Call_Out(FINISH_KEY)      # 旧来源刚走、收尾还没跑：接着用这个窗口
    except Exception:
        pass
    w.owners[key] = (sid, _now(w.game) + _frames(seconds))
    if active is not None:
        w.active = active
        w.sid, w.node = sid, node
    return w


def node_start(iHero, key, sid, node, kind, check):
    """某个来源的节点开始：位移节点按 bounds_check 放过 / 不放过；其它节点写了 bounds_check=True 就不放过，没写保持。"""
    w = g_Windows.get(iHero)
    if w is None or key not in w.owners:
        return
    if check:
        w.active = False
    elif kind in DISPLACEMENT_KINDS:
        w.active = True
    else:
        return
    w.sid, w.node = sid, node


def leave(oHero, key, why):
    """一个来源结束；窗口没有来源了就在下一帧收尾（这一帧里加入的新技能可以接着用）。"""
    iHero = getattr(oHero, 'm_ID', oHero)
    w = g_Windows.get(iHero)
    if w is None or key not in w.owners:
        return
    w.owners.pop(key, None)
    w.why = why
    if not w.owners:
        _schedule(w)


def leave_all(oHero, prefix, why):
    w = g_Windows.get(getattr(oHero, 'm_ID', None))
    if w is None:
        return
    for k in [k for k in w.owners if isinstance(k, tuple) and k[0] == prefix]:
        leave(oHero, k, why)


def _schedule(w):
    oHero = w.game.GetObject(w.hero) if w.game is not None else None
    if oHero is None:
        g_Windows.pop(w.hero, None)
        return
    try:
        oHero.Remove_Call_Out(FINISH_KEY)
        oHero.Call_Out(lambda: finish(w.hero), 1, FINISH_KEY)
    except Exception:
        finish(w.hero)


def finish(iHero):
    """窗口收尾：人在盒内就结束；不在就拉回路径上最后一个在盒内的点。"""
    w = g_Windows.get(iHero)
    if w is None or w.owners:
        return
    g_Windows.pop(iHero, None)
    try:
        oHero = w.game.GetObject(iHero)
        if oHero is None or getattr(oHero, 'm_Scene', None) != w.scene:
            return                     # 换了场景（换关、离开）：原场景的盒不再相关
        vPos = w.sample(oHero)
        if real_safe(w.game, w.scene, vPos):
            if w.skipped:
                _log.write('GFDIAG move bounds-end player=%s sid=%s why=%s pos=%s safe=True' % (w.player, w.sid, w.why, _pos(vPos)))
            return
        vTo = w.restore_point()
        if vTo is None:
            _log.write('GFDIAG move bounds-restore-fail player=%s sid=%s why=%s pos=%s: no safe point on the path' % (w.player, w.sid, w.why, _pos(vPos)))
            return
        _pull_back(oHero, vTo)
        _log.write('GFDIAG move bounds-restore player=%s sid=%s node=%s why=%s from=%s to=%s top=%s'
                   % (w.player, w.sid, w.node, w.why, _pos(vPos), _pos(oHero.GetPos()), _top(w)))
    except Exception:
        import traceback
        _log.write('GFDIAG move bounds-error hero=%s finish\n%s' % (iHero, traceback.format_exc()))


def _top(w):
    try:
        return '%.1f' % w.game.m_SceneMgr.GetScene(w.scene).m_BoundMax[1]
    except Exception:
        return '?'


def _pull_back(oHero, vTo):
    # 同原版 CPushStatus.ServerUpdate 的 invalidpos（clientctrl.py:309-312）：Stop 进服务器停止状态、WalkTo 挪过去（Scene_Walk + GS2CMapGoto）、
    # 再 Stop 一次把新位置用 GS2CMapBackCtrl 发给客户端（客户端回 MoveBack 之前逻辑层丢掉它的移动包）
    oCtrl = getattr(oHero, 'm_MoveCtrl', None)
    bStop = oCtrl is not None and hasattr(oCtrl, 'Stop')
    if bStop:
        oCtrl.Stop(oHero, 'gfmod-bounds-restore')
    oHero.WalkTo(vTo)
    if bStop:
        oCtrl.Stop(oHero, 'gfmod-bounds-restore')
        iBack = getattr(oCtrl, 'm_MoveBackCheck', 0)
        if iBack:
            g_Acks[oHero.m_ID] = (iBack, _now(oHero.m_Game) + _frames(ACK_MAX_SECONDS))


def _acking(oMover):
    t = g_Acks.get(getattr(oMover, 'm_ID', None))
    if t is None:
        return False
    iBack, iEnd = t
    if _now(oMover.m_Game) > iEnd or getattr(getattr(oMover, 'm_MoveCtrl', None), 'm_MoveBackCheck', 0) != iBack:
        g_Acks.pop(oMover.m_ID, None)
        return False
    return True


def _skip(oMover, iScene, sCheck, vPos, vDisp=None):
    """正在处理 oMover 的移动、真实答案是"出盒"：在窗口里就放过。"""
    w = g_Windows.get(getattr(oMover, 'm_ID', None))
    if w is not None:
        w.prune()
        if not w.owners:
            _schedule(w)
            return False
        if w.active and w.scene == iScene:
            if not w.skipped and g_Count['skip'] < SKIP_DIAG_MAX:      # 每个窗口记一条
                g_Count['skip'] += 1
                _log.write('GFDIAG move bounds-skip sid=%s node=%s player=%s check=%s pos=%s disp=%s top=%s'
                           % (w.sid, w.node, w.player, sCheck, _pos(vPos), _pos(vDisp) if vDisp is not None else '-', _top(w)))
            w.skipped += 1
            return True
    return False


# ---- 包装 ----
def _on_is_safe(orig, oGame, iScene, vPos, *rest):
    bOk = orig(oGame, iScene, vPos, *rest)
    if bOk or g_Raw[0] or not g_Movers:
        return bOk
    return _skip(g_Movers[-1], iScene, 'IsSafePos', vPos, rest[0] if rest else None) or bOk


def _on_valid_warning(orig, oScene, vPos, *rest):
    bOk = orig(oScene, vPos, *rest)
    if bOk or g_Raw[0] or not g_Movers:
        return bOk
    oMover = g_Movers[-1]
    return _skip(oMover, getattr(oScene, 'm_ID', None), 'ValidWarningPos', vPos) or _acking(oMover) or bOk


def _as_mover(oMover, orig, args, kwargs):
    g_Movers.append(oMover)
    try:
        return orig(*args, **kwargs)
    finally:
        g_Movers.pop()


def _on_check_move(orig, self, oCtrl, oOwner, *args, **kwargs):
    return _as_mover(oOwner, orig, (self, oCtrl, oOwner) + args, kwargs)


def _on_client_move(orig, oTarget, *args, **kwargs):
    return _as_mover(oTarget, orig, (oTarget,) + args, kwargs)


def _on_push_update(orig, self, oCtrl, oOwner, *args, **kwargs):
    return _as_mover(oOwner, orig, (self, oCtrl, oOwner) + args, kwargs)


def _on_push_exit(orig, self, oOwner, *args, **kwargs):
    r = orig(self, oOwner, *args, **kwargs)
    try:
        leave_all(oOwner, 'push', 'push-end')
    except Exception:
        _log.write('GFDIAG move bounds-error push-exit')
    return r


def _on_update_frame(orig, self, oOwner, *args, **kwargs):
    r = orig(self, oOwner, *args, **kwargs)
    w = g_Windows.get(getattr(oOwner, 'm_ID', None))
    if w is not None and getattr(oOwner, 'm_Scene', None) == w.scene:
        try:
            w.sample(oOwner)          # 每帧记路径（拉回时往回找）
            w.prune()
            if not w.owners:
                _schedule(w)
        except Exception:
            import traceback
            _log.write('GFDIAG move bounds-error sample\n%s' % traceback.format_exc())
    return r


def begin_round():
    g_Windows.clear()
    g_Acks.clear()
    del g_Movers[:]
    g_Raw[0] = 0
    g_Count['skip'] = 0


TARGETS = (
    ('cl_framegame', 'CLFrameGame.Scene_IsSafePos', _on_is_safe),          # 原生方法（C_frgame.CFrameGame），包在 Python 子类上
    ('cl_scene.mobject', 'CVirtualScene.ValidWarningPos', _on_valid_warning),
    ('cl_movectrl.clientctrl', 'CCtrlInterface.CheckMoveAttr', _on_check_move),
    ('cl_movectrl.net', 'C2GSMove', _on_client_move),                        # DN_C2GSMove 按模块属性调用（dn_cl_movectrl_net.py:226）
    ('cl_movectrl.clientctrl', 'CPushStatus.ServerUpdate', _on_push_update),
    ('cl_movectrl.clientctrl', 'CPushStatus.OnExit', _on_push_exit),
    ('cl_movectrl.clientctrl', 'CClientCtrlMgr.UpdateCtrlFrame', _on_update_frame),
)


def install():
    import importlib
    from . import _hooks
    lMissing = []
    for sModule, sAttr, fn in TARGETS:
        try:
            oOwner = importlib.import_module(sModule)
            for sPart in sAttr.split('.'):
                oOwner = getattr(oOwner, sPart)
        except Exception:
            lMissing.append('%s.%s' % (sModule, sAttr))
            continue
        _hooks.wrap(sModule, sAttr)(fn)
    if lMissing:
        _log.write('GFDIAG move bounds not installed for %s' % ', '.join(lMissing))
    return not lMissing
