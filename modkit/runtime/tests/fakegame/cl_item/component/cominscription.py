# 假游戏的铭刻组件：构造时按真代码的顺序决定条数（InitInscriptionNum 逐句照抄）并随机（这里按池的顺序取）；
# GetAnotherWeaponInscriptionCom / GetRestTypeNum 照抄真代码里与第 3 位有关的部分。
from cl_commondefines import INSCRIPTION_TYPE_GEMINI

MAX_INSCRIPTION_NUM = 6


class CInscriptionComponent(object):
    def __init__(self, oItem, dParser):
        self.m_Item = oItem
        self.m_Inscription = []
        self.m_Type2Num = {}
        self.m_InscriptionNum = 0
        self.m_ExtraInscriptionTimes = 0
        self.InitInscriptionNum()
        self.ResetInscription()

    def InitInscriptionNum(self):
        dTmpData = self.m_Item.m_TmpData
        if 'NotInitInscription' in dTmpData:
            return None
        iNum = dTmpData.get('InscriptionNum', 0)
        if not iNum:
            iNum = self.m_Item.m_Game.GetInscriptionNum()
        self.m_InscriptionNum = iNum

    def GetDisableInscription(self):
        # 真代码 cominscription.py:1093：要手持组件已经建好（物品按字典次序建组件，Hold 必须排在 Inscription 前面）
        return [] if self.m_Item.GetComponent('Hold').IsHold() is None else []

    def ResetInscription(self):
        self.GetDisableInscription()          # 真代码 ResetInscription -> GetAllInscription -> GetDisableInscription
        for iSID, iType in self.m_Item.m_Game.m_InscriptionPool:
            if len(self.m_Inscription) >= self.m_InscriptionNum:
                break
            if self.GetRestTypeNum(iType) < 1 or iSID in self.m_Inscription:
                continue
            self.m_Inscription.append(iSID)
            self.m_Type2Num[iType] = self.m_Type2Num.get(iType, 0) + 1

    def GetRestTypeNum(self, iType):
        iRest = MAX_INSCRIPTION_NUM
        if iType == INSCRIPTION_TYPE_GEMINI:
            iRest = self.m_Item.m_Game.m_WarMgr.Query('AdditionalGemini', 0) - self.m_Type2Num.get(INSCRIPTION_TYPE_GEMINI, 0)
        return iRest

    def GetInscriptionNum(self):
        return self.m_InscriptionNum

    def GetExtraInscriptionTimes(self):
        return self.m_ExtraInscriptionTimes

    def ExtraInscription(self):
        self.m_ExtraInscriptionTimes += 1
        self.m_InscriptionNum += 1
        self.ResetInscription()

    def Save(self):
        return {'Inscription': list(self.m_Inscription), 'ExtraTimes': self.m_ExtraInscriptionTimes}

    def Load(self, dData):
        self.m_Inscription = list(dData.get('Inscription', []))
        self.m_InscriptionNum = len(self.m_Inscription)
        self.m_ExtraInscriptionTimes = dData.get('ExtraTimes', 0)

    def GetAnotherWeaponInscriptionCom(self):
        oItem = self.m_Item
        oCon = oItem.m_Container
        if not oCon:
            return None
        lstPos = oCon.m_Type2Pos[16]
        for iPos in lstPos:
            if oItem.m_Pos != iPos:
                oOtherItem = oCon.GetItemByPos(iPos)
                if oOtherItem:
                    return oOtherItem.GetComponent('Inscription')
        return None
