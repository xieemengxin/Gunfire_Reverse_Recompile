class CLevelCtrlElement(object):
    def __init__(self):
        self.m_Saved = None

    def Load(self, dData):
        self.m_Saved = dData


class CLayerRandomChoose(object):
    # 只模拟"没有可选关序时抽取结果是 None"这一点（游戏里 InitRandom 遇空表不建抽取器，ChooseKey 返回 None）

    def __init__(self):
        self.m_LayerComonChoose = {}

    def OnLayerStart(self, dChooseData, dBaseGrade, iLayerNum):
        self.m_LayerComonChoose = dict(dChooseData)

    def GetMainLevelChallengeCnt(self, iLevelNum):
        if 'layerchallenge' in self.m_LayerComonChoose and iLevelNum in self.m_LayerComonChoose['layerchallenge']:
            return self.m_LayerComonChoose['layerchallenge'][iLevelNum]
        return 0
