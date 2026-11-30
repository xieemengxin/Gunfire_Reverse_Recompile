# 测试用：逻辑层游戏对象。真代码 CLFrameGame 继承原生 C_frgame.CFrameGame，Scene_IsSafePos 是原生方法（m1logic4 RVA 0xAD880）：
# 点与"点 + 位移"都在场景盒（Scene_GetSize 的同一个盒）内才为真。这里的 _NativeFrameGame 代替原生基类。
from cl_scene.mobject import CSceneManager, CVirtualScene


class _NativeFrameGame(object):
    def Scene_IsSafePos(self, iScene, vPos, vDisp=None):
        oScene = self.m_SceneMgr.GetScene(iScene)
        if oScene is None:
            raise ValueError('Scene Error')
        if not oScene.IsInSceneBound(vPos):
            return False
        if vDisp is not None and not oScene.IsInSceneBound((vPos[0] + vDisp[0], vPos[1] + vDisp[1], vPos[2] + vDisp[2])):
            return False
        return True


class CLFrameGame(_NativeFrameGame):
    def __init__(self):
        self.frame = 100
        self.objects = {}
        self.m_SceneMgr = CSceneManager()

    def add_scene(self, iScene, tMin, tMax, born=(1.0, 0.0, 1.0)):
        self.m_SceneMgr.scenes[iScene] = CVirtualScene(iScene, tMin, tMax, born)
        return self.m_SceneMgr.scenes[iScene]

    def GetFrameNum(self):
        return self.frame

    def GetObject(self, iID, iFlag=0):
        return self.objects.get(iID)
