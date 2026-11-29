# 假游戏的武器实例类。Can* / Upgrade / FundamentalChangeWeapon 与真代码（clientlogic/cl_item/weapon.py）逐句相同，
# 只把消息系统换成"改等级时通知拥有者身上的基础武器"这一条（真代码里是 MSG_WAR_CHANGE_WEAPONGRADE 的订阅）。
import cl_formula
import cl_item.defines as itemdef
from cl_item.defines import EQUIP_TYPE_MAINWEAPON
from cl_item.component.cominscription import CInscriptionComponent, MAX_INSCRIPTION_NUM
from cl_item.component.comhold import CHoldComponent, CPlainComponent

MAX_ENHANCE_NUM = 1


class CEnhanceComponent(object):
    def __init__(self, oItem, dParser):
        self.m_Enhance = {}

    def GetAllEnhanceSID(self):
        return list(self.m_Enhance)


COMPONENT_CLASS = {'Bullet': CPlainComponent, 'Hold': CHoldComponent, 'Perform': CPlainComponent, 'Spoolup': CPlainComponent, 'Snipe': CPlainComponent,
                   'Inscription': CInscriptionComponent, 'Enhance': CEnhanceComponent}     # 真代码 component.g_ComponentClass


class CWeapon(object):
    m_Type = 0
    m_MaxGrade = 0

    def __init__(self, oGame, iTemp=0, iPointID=0, dTmp=None):
        self.m_Game = oGame
        self.m_ID = oGame.NewID()
        self.m_Owner = 0
        self.m_OwnerObj = None
        self.m_Grade = -1
        self.m_BaseGrade = -1
        self.m_TmpData = dTmp if dTmp else {}
        self.m_Component = {}
        self.m_Container = None
        self.m_Pos = -1
        self.m_UpgradeTimes = 0
        self.m_Data = {}

    def Init(self, iGrade=1):
        self.m_MaxGrade = self.m_Game.m_MaxGrade
        self.SetBaseGrade(iGrade)
        # 真代码 baseitem._InitComponent：按 m_ComponentAttr 的字典次序逐个建，认不得的名字跳过（CreateItemComponent 返回 None）
        for sCom, dParser in self.m_ComponentAttr.items():
            oCls = COMPONENT_CLASS.get(sCom)
            if oCls is not None:
                self.m_Component[sCom] = oCls(self, dParser)

    def GetComponent(self, sName):
        return self.m_Component.get(sName)

    def GetOwner(self):
        return self.m_OwnerObj

    def Query(self, sKey, default=0):
        return self.m_OwnerObj.Query(sKey, default) if self.m_OwnerObj else default

    def SetBaseGrade(self, iBaseGrade, iSendMsg=0):
        if iBaseGrade == self.m_BaseGrade:
            return None
        self.m_BaseGrade = iBaseGrade
        self.SetGrade(self.m_BaseGrade)

    def SetGrade(self, iGrade):
        if iGrade == self.m_Grade:
            return None
        if self.m_MaxGrade and iGrade > self.m_MaxGrade:
            iGrade = self.m_MaxGrade
        self.m_Grade = iGrade
        self.OnSetGrade()

    def OnSetGrade(self):
        # 真代码：SendMsg(MSG_WAR_CHANGE_WEAPONGRADE)，基础武器订阅了它
        if self.m_Owner:
            oFund = self.m_OwnerObj.m_WieldCon.GetItemByType(itemdef.EQUIP_TYPE_FUNDAMENTALWEAPON)
            if oFund is not None:
                oFund.OnGradeUp(self.m_OwnerObj, {})

    def Save(self):
        dCom = {}
        for sName, oCom in self.m_Component.items():
            if hasattr(oCom, 'Save'):
                dCom[sName] = oCom.Save()
        return {'SID': self.m_SID, 'BaseGrade': self.m_BaseGrade, 'Com': dCom, 'Upgrade': self.m_UpgradeTimes}

    def Load(self, dData):
        if not dData:
            return None
        self.SetBaseGrade(dData['BaseGrade'])
        for sName, dCom in dData.get('Com', {}).items():
            if sName in self.m_Component:
                self.m_Component[sName].Load(dCom)
        self.m_UpgradeTimes = dData.get('Upgrade', 0)

    def CanUpgrade(self):
        if self.m_Type & EQUIP_TYPE_MAINWEAPON != EQUIP_TYPE_MAINWEAPON:
            return 0
        if self.m_MaxGrade and self.m_Grade >= self.m_MaxGrade:
            return 0
        return 1

    def CanRecastGemini(self):
        if self.m_Type & EQUIP_TYPE_MAINWEAPON != EQUIP_TYPE_MAINWEAPON:
            return 0
        oInscriptionCom = self.GetComponent('Inscription')
        if not oInscriptionCom:
            return 0
        iGemini = oInscriptionCom.m_Type2Num.get(3, 0)
        return iGemini > 0

    def CanRecast(self):
        if self.m_Type & EQUIP_TYPE_MAINWEAPON != EQUIP_TYPE_MAINWEAPON:
            return 0
        oInscriptionCom = self.GetComponent('Inscription')
        if oInscriptionCom.GetInscriptionNum() == 0:
            return 0
        return 1

    def CanUpgradeInscription(self, dArgs):
        if self.m_Type & EQUIP_TYPE_MAINWEAPON != EQUIP_TYPE_MAINWEAPON:
            return 0
        oInscriptionCom = self.GetComponent('Inscription')
        if len(oInscriptionCom.m_Inscription) == 0:
            return 0
        return 1

    def CanExtraInscription(self):
        if self.m_Type & EQUIP_TYPE_MAINWEAPON != EQUIP_TYPE_MAINWEAPON:
            return 0
        oOwner = self.GetOwner()
        if not oOwner:
            return 0
        if not oOwner.Query('ExtraInscription', 0) and not oOwner.Query('SuitExtraInscription', 0):
            return 0
        if self.Query('UnWarWeapon', 0):
            return 0
        return 1

    def CanEnhance(self):
        if self.m_Type & EQUIP_TYPE_MAINWEAPON != EQUIP_TYPE_MAINWEAPON:
            return 0
        oEnhanceCom = self.GetComponent('Enhance')
        if not oEnhanceCom:
            return 0
        lstEnhance = oEnhanceCom.GetAllEnhanceSID()
        if len(lstEnhance) > MAX_ENHANCE_NUM:
            return 0
        return 1

    def ExtraInscription(self):
        oInscriptionCom = self.GetComponent('Inscription')
        if not oInscriptionCom:
            return None
        if oInscriptionCom.m_InscriptionNum >= MAX_INSCRIPTION_NUM:
            return None
        oOwner = self.GetOwner()
        if not oOwner:
            return None
        oInscriptionCom.ExtraInscription()

    def Upgrade(self, iLevel=1, iNotify=1):
        self.m_UpgradeTimes += 1
        oOwner = self.GetOwner()
        if iLevel == 1:
            iLevel = oOwner.Query('ForceSetWeaponUpgradeLevel', 1) if oOwner else 1
        if self.m_MaxGrade and self.m_Grade + iLevel > self.m_MaxGrade:
            iLevel = self.m_MaxGrade - self.m_Grade
        self.SetBaseGrade(self.m_BaseGrade + iLevel, iSendMsg=1)


class CGun(CWeapon):
    m_Type = EQUIP_TYPE_MAINWEAPON


class CFundamentalWeapon(CWeapon):
    m_Type = itemdef.EQUIP_TYPE_FUNDAMENTALWEAPON

    def __init__(self, oGame, iTemp=0, iPointID=0, dTmp=None):
        super().__init__(oGame, iTemp, iPointID, dTmp)
        self.m_GradeFormula = lambda oOwner: min([w.m_BaseGrade for w in oOwner.m_WieldCon.GetAllItemByType(EQUIP_TYPE_MAINWEAPON)] or [0])

    def OnGradeUp(self, oTarget, dInfo):
        self.FundamentalChangeWeapon(oTarget)

    def FundamentalChangeWeapon(self, oOwner):
        iGrade = cl_formula.GetResultByData(oOwner, self.m_GradeFormula, {})
        self.SetBaseGrade(iGrade)
