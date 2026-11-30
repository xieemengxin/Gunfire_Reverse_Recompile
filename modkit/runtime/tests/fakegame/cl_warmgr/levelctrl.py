import importlib


class _Game(object):
    def __init__(self, oWarMgr):
        self.m_WarMgr = oWarMgr


class CLevelCtrlElement(object):
    # 幕的推进照 CL/cl_warmgr/levelctrl.py 抄：GetMaxLayer（:776-783）、CheckFinishWar（:739-748，不含无尽超时）、
    # GetTransferInfo（:435-470；战斗关序的候选只取第一个）。m_LevelCtrlConf 在建对象时取 wm3001 当时的类属性（:44，与游戏相同）。
    def __init__(self, oWarMgr=None):
        self.m_Saved = None
        self.m_Game = _Game(oWarMgr) if oWarMgr is not None else None
        self.m_LevelCtrlConf = importlib.import_module('cl_wardata.wm3001').CLevelCtrlElement.m_LevelCtrlConf
        self.m_LayerNum = 1
        self.m_LevelNum = 0

    def Load(self, dData):
        self.m_Saved = dData

    def GetMaxLayer(self):
        oWarMgr = self.m_Game.m_WarMgr
        iMax = oWarMgr.GetMaxLayer()
        if not oWarMgr.IsFinalLayer():
            iResult = min(iMax, len(self.m_LevelCtrlConf))
        else:
            iResult = iMax
        return iResult

    def CheckFinishWar(self):
        iMaxLayer = self.GetMaxLayer()
        if self.m_LayerNum >= iMaxLayer:
            dLayerData = self.m_LevelCtrlConf[self.m_LayerNum]
            iMaxLevel = dLayerData['CtrlSize']
            if dLayerData['BossInfo']['BossStore']:
                iMaxLevel += 1
            if self.m_LevelNum >= iMaxLevel:
                return True
        return False

    def GetTransferInfo(self, iNowLevelDiff=0):
        dTransfers = {}
        dWarData = self.m_LevelCtrlConf
        iLayerNum = self.m_LayerNum
        iLevelNum = self.m_LevelNum
        if iLayerNum not in dWarData:
            return dTransfers
        dLayerData = dWarData[iLayerNum]
        dNextLayerData = dWarData.get(iLayerNum + 1, {})
        iMaxLevel = dLayerData['CtrlSize']
        if iLevelNum == iMaxLevel + 1 and dNextLayerData:
            iLevel = dNextLayerData['HallInfo']
            if not iLevel:
                return dTransfers
            dTransfers[iLevel] = {'LevelID': iLevel, 'LayerNum': iLayerNum + 1, 'LevelNum': 0}
        elif iLevelNum == iMaxLevel:
            iLevel = sorted(dLayerData['BossInfo']['BossStore'])[0] if dLayerData['BossInfo']['BossStore'] else 0
            dTransfers[iLevel] = {'LevelID': iLevel, 'LayerNum': iLayerNum, 'LevelNum': iLevelNum + 1}
        elif iLevelNum < iMaxLevel:
            iLevel = dLayerData['CtrlInfo'][iLevelNum + 1]['NormalStore'][0]
            dTransfers[iLevel] = {'LevelID': iLevel, 'LayerNum': iLayerNum, 'LevelNum': iLevelNum + 1}
        return dTransfers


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
