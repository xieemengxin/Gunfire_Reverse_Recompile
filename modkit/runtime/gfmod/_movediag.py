# 逻辑层移动校验的诊断：玩家被逻辑层拉回时记下原因（runtime.log 里的 GFDIAG move ...）。
# 依据（cl_movectrl/clientctrl.py，USE_MOVETO = 0）：客户端每段位移包先过 CCtrlInterface.CheckMoveAttr ——
#   Scene_IsSafePos(场景, 起点, 位移) 为假：这段被丢掉（不 Stop，但逻辑位置不再跟着走）；
#   起点与逻辑位置相差超过 m_MoveTolerance（1.5 米）：Stop('startfail ...')；
# 之后 Scene_Walk 到客户端位置（逻辑层自己的 PhysX 场景，挡人的掩码含空气墙层 PXLAYER_AIRWALL）；
# 人在空中、约 15 帧 + 往返延迟没有可用的包：Stop('noclient')；冲刺状态还有 'no dash data' / 'dashtime'。
# Stop 进入服务器停止状态，客户端被拉回逻辑位置。
# Scene_IsSafePos 是逻辑层场景盒（区域包围盒的并集）的判断；@skill 的受控位移期间由 _bounds 放过，结束时不在盒内就拉回（GFDIAG move bounds-*）。
from . import _log

DIAG_MAX = 60
g_Count = {'n': 0}


def _pos(v):
    try:
        return '(%.1f, %.1f, %.1f)' % (v[0], v[1], v[2])
    except Exception:
        return repr(v)


def _write(sText):
    if g_Count['n'] >= DIAG_MAX:
        return
    g_Count['n'] += 1
    _log.write('GFDIAG move %s' % sText)


def _on_stop(orig, self, oOwner, sForceReason='', *args, **kwargs):
    try:
        if sForceReason:
            _write('stop player=%s reason=%s pos=%s' % (getattr(oOwner, 'm_PlayerID', '?'), sForceReason, _pos(oOwner.GetPos())))
    except Exception:
        pass
    return orig(self, oOwner, sForceReason, *args, **kwargs)


def _on_check(orig, self, oCtrl, oOwner, dCtrl, *args, **kwargs):
    bOk = orig(self, oCtrl, oOwner, dCtrl, *args, **kwargs)
    if not bOk:
        try:
            vStart, vDisp = dCtrl.get('Pos'), dCtrl.get('TotDisp')
            from . import _bounds
            bSafe = _bounds.real_safe(oOwner.m_Game, oOwner.m_Scene, vStart, vDisp)     # 真实答案（受控位移窗口放过的不算）
            _write('reject player=%s status=%s safe=%s start=%s disp=%s logic=%s' % (
                getattr(oOwner, 'm_PlayerID', '?'), type(self).__name__, bSafe, _pos(vStart), _pos(vDisp), _pos(oOwner.GetPos())))
        except Exception:
            pass
    return bOk


def begin_round():
    g_Count['n'] = 0


def install():
    from . import _hooks
    try:
        __import__('cl_movectrl.clientctrl')
    except Exception:
        _log.write('GFDIAG move diag not installed (cl_movectrl.clientctrl unavailable)')
        return False
    _hooks.wrap('cl_movectrl.clientctrl', 'CClientCtrlMgr.Stop')(_on_stop)
    _hooks.wrap('cl_movectrl.clientctrl', 'CCtrlInterface.CheckMoveAttr')(_on_check)
    return True
