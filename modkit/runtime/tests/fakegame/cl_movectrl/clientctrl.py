# 测试用：逻辑层客户端移动校验的最小替身，判断次序照真代码 cl_movectrl/clientctrl.py（USE_MOVETO = 0）：
#   CheckMoveAttr：Scene_IsSafePos(场景, 起点, 位移) 为假 -> 丢掉这段（不 Stop）；起点离逻辑位置超过 1.5 米 -> Stop('startfail')；
#   CPushStatus.ServerUpdate：被推的人出盒（ValidWarningPos）-> Stop('invalidpos') + WalkTo(出生点) + Stop；
#   CClientCtrlMgr.UpdateCtrlFrame：逐包 CheckMoveAttr，过了就走到客户端位置；服务器更新的状态（推）每帧 ServerUpdate。


def _add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _near(a, b, tol):
    return sum((a[k] - b[k]) ** 2 for k in range(3)) <= tol * tol


class CCtrlInterface(object):
    m_MoveTolerance = 1.5
    m_ServerUpdate = False

    def OnCheckMoveAttr(self, oCtrl, oOwner, dCtrl):
        return True

    def CheckMoveAttr(self, oCtrl, oOwner, dCtrl):
        (vStart, vDisp) = dCtrl['Pos'], dCtrl['TotDisp']
        vCurPos = oOwner.GetPos()
        if not oOwner.m_Game.Scene_IsSafePos(oOwner.m_Scene, vStart, vDisp):
            return False
        if not _near(vStart, vCurPos, self.m_MoveTolerance):
            oCtrl.Stop(oOwner, 'startfail')
            return False
        return self.OnCheckMoveAttr(oCtrl, oOwner, dCtrl)


class CDashStatus(CCtrlInterface):
    pass


class CJumpStatus(CCtrlInterface):
    pass


class CPushStatus(CCtrlInterface):
    m_ServerUpdate = True

    def __init__(self):
        self.vel = (0.0, 0.0, 0.0)
        self.exits = 0

    def OnExit(self, oOwner):
        self.exits += 1

    def ServerUpdate(self, oCtrl, oOwner, iFrame):
        oScene = oOwner.m_Game.m_SceneMgr.GetScene(oOwner.m_Scene)
        vPos = oOwner.GetPos()
        if not oScene.ValidWarningPos(vPos):
            oCtrl.Stop(oOwner, 'invalidpos')
            oOwner.WalkTo(oScene.born)
            oCtrl.Stop(oOwner, 'invalidpos')
            return False
        oOwner.pos = _add(vPos, self.vel)
        return True


class CClientCtrlMgr(object):
    def __init__(self, status=None):
        self.stops = []
        self.m_MoveBackCheck = 0
        self.m_Buffer = []
        self.rejected = 0
        self.status = status or CDashStatus()

    def Stop(self, oOwner, sForceReason=''):
        self.stops.append(sForceReason)
        if isinstance(self.status, CPushStatus):
            self.status.OnExit(oOwner)
        self.status = CCtrlInterface()
        oGame = getattr(oOwner, 'm_Game', None)
        if sForceReason and hasattr(oGame, 'GetFrameNum'):
            self.m_MoveBackCheck = oGame.GetFrameNum() or 1      # 服务器停止状态的 Force：等客户端回 MoveBack
        return True

    def Move(self, oOwner, iFrame, vStart, lstDisp):
        if self.m_MoveBackCheck:
            return None                                          # 真代码 'client pass1'：等回包期间丢掉
        self.m_Buffer.append((vStart, lstDisp))

    def MoveBackAnswer(self, oOwner, iFrame):
        self.m_MoveBackCheck = 0

    def UpdateCtrlFrame(self, oOwner, iServerFrame):
        for vStart, lstDisp in self.m_Buffer:
            vDisp = tuple(sum(d[0][k] for d in lstDisp) for k in range(3))     # lstDisp：[(位移, 状态)]
            if not self.status.CheckMoveAttr(self, oOwner, {'Pos': vStart, 'TotDisp': vDisp}):
                self.rejected += 1
                break
            oOwner.pos = _add(vStart, vDisp)
        self.m_Buffer = []
        if self.status.m_ServerUpdate:
            self.status.ServerUpdate(self, oOwner, iServerFrame)
