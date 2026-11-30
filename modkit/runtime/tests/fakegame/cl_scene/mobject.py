# 测试用：cl_scene/mobject.py 的场景对象。m_BoundMax / m_BoundMin 是逻辑层场景盒（真代码来自 Scene_GetSize）；
# ValidWarningPos 照抄真代码（mobject.py:304：x / z 出盒、y 高过盒顶或低于盒底 30 米 -> 假）。


class CVirtualScene(object):
    def __init__(self, iID, tMin, tMax, born=(1.0, 0.0, 1.0)):
        self.m_ID = iID
        self.m_BoundMin = tuple(tMin)
        self.m_BoundMax = tuple(tMax)
        self.born = born

    def ValidWarningPos(self, pos):
        tMin = self.m_BoundMin
        tMax = self.m_BoundMax
        if pos[0] < tMin[0] or pos[0] > tMax[0]:
            return False
        if pos[1] < tMin[1] - 30.0 or pos[1] > tMax[1]:
            return False
        if pos[2] < tMin[2] or pos[2] > tMax[2]:
            return False
        return True

    def IsInSceneBound(self, pos):
        tMin = self.m_BoundMin
        tMax = self.m_BoundMax
        return all(tMin[k] <= pos[k] <= tMax[k] for k in range(3))


class CSceneManager(object):
    def __init__(self):
        self.scenes = {}

    def GetScene(self, iScene):
        return self.scenes.get(iScene)
