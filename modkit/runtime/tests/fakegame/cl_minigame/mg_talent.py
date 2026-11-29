# 假的金杯三选一（真游戏 cl_minigame/mg_talent.py）：实例上的 m_ChooseWeight 是类表的深拷贝；职业不在表里就空池
import copy

import cl_perform


class CRewardChooseTalentGame(object):
    m_ChooseWeight = {}

    def __init__(self, oGame, iPlayer, dClassWeight=None):
        self.m_Game = oGame
        self.m_Player = iPlayer
        self.m_ChooseWeight = copy.deepcopy(dClassWeight if dClassWeight is not None else self.m_ChooseWeight)
        self.m_Reward = None

    def OnInit(self):
        self.m_Reward = self.GetRewardInfo()

    def GetRewardInfo(self):
        oPlayer = self.m_Game.GetObject(self.m_Player)
        iCareer = oPlayer.m_Career
        if iCareer not in self.m_ChooseWeight:
            return {}
        dOut = {}
        for iTree, dW in self.m_ChooseWeight[iCareer].items():
            for iSid, iWeight in dW.items():
                oPf = oPlayer.m_TalentCon.GetPerform(iSid)
                if oPf is not None and oPf.m_Level >= cl_perform.GetPerformModule(iSid).GetMaxUpgradeLevel():
                    continue
                dOut[iSid] = iWeight
        return dOut
