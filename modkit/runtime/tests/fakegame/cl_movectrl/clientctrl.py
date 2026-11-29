# 测试用：逻辑层客户端移动校验的最小替身（只有 _movediag 包装的两个入口）


class CCtrlInterface(object):
    def CheckMoveAttr(self, oCtrl, oOwner, dCtrl):
        return getattr(oOwner, 'safe', True)


class CClientCtrlMgr(object):
    def __init__(self):
        self.stops = []

    def Stop(self, oOwner, sForceReason=''):
        self.stops.append(sForceReason)
        return True
