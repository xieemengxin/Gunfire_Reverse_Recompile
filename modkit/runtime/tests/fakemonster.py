"""怪物 AI 测试用的假怪物与假技能。
FakeMonster：照真游戏 CMonster.InitMonster / InitPhasePerform / SetPhase（cl_monster/mobject.py:117-279）与 CWarrior 的血量阈值
（AddHPThreshold / ClearHPThreshold / RefreshHPThreshold，cl_warrior.py:1129-1213，只做 HP 的"下降"方向）精简。
AIOwner：喂给原版 CBasePerformAI.ChoosePFGroup 的怪物（距离 / 血量 / 阶段 / 技能可用性）。"""
import types

import fakeworld

MSG_WAR_SWITCH_PHASE = 235      # 真游戏 cl_msgcenter/defines.py:140


class FakeMonsterSkill(object):
    """原版怪物技能的最小替身（cl_perform.monsterpf.CPerform：m_PFType = PF_TYPE_MONSTERACT）。"""
    m_SID = 0
    m_PFType = 0
    m_CheckForbid = 0
    m_PassRule = 0
    m_AttDistance = 5.0

    def __init__(self, oOwner, iLevel):
        self.m_Owner = oOwner.m_ID
        self.m_Level = iLevel
        self.m_Enable = 0
        self.m_Item = 0

    def Enable(self, oWarrior, iNotify=0):
        self.m_Enable = 1

    def Disable(self, oWarrior, iNotify=1, iReleaseFlag=0):
        self.m_Enable = 0

    def SetLevel(self, oWarrior, iLevel):
        self.m_Level = iLevel

    def Release(self):
        pass

    def GetAttDistance(self):
        return self.m_AttDistance


def install_monster_skills(sids, pf_type=None):
    """把假的原版怪物技能放进游戏的技能模块缓存（cl_perform.g_PerformModule），像 cl_platformdata.pc.monsterpf.p<号> 那样被 GetPerformModule 找到。"""
    import cl_commondefines as D
    import cl_perform
    for iSid in sids:
        oMod = types.ModuleType('cl_platformdata.pc.monsterpf.p%d' % iSid)
        oMod.CPerform = type('CPerform', (FakeMonsterSkill,), {'m_SID': iSid, 'm_PFType': D.PF_TYPE_MONSTERACT if pf_type is None else pf_type})
        cl_perform.g_PerformModule[iSid] = oMod


class FakeMonster(fakeworld.FakeUnit):
    def __init__(self, game, iID, clsData, hp=10000):
        fakeworld.FakeUnit.__init__(self, game, iID, kind='monster', hp=hp, sid=clsData.m_SID)
        import cl_commondefines as D
        clsData.InitBaseData()
        self.m_DataSID = clsData.m_DataSID
        self.m_FightType = clsData.m_FightType
        self.m_AttPerform = clsData.m_AttPerform
        self.m_PerformList = clsData.m_PerformList
        self.m_PhasePF = dict(clsData.m_PhasePF)
        self.m_DefaultPhase = clsData.m_DefaultPhase
        self.m_Phase = 0
        self.m_ThresholdDict = {D.HP_RADIO_SUB: []}
        self.m_Props = {'Scale': 100}             # InitMonster: Set('Scale', 100)
        self.scales = []
        self.switches = []
        # InitMonster：InitWarValue -> InitPerform（m_AttPerform + m_PerformList，启用）-> InitPhasePerform（阶段被动，不启用）
        if self.m_AttPerform:
            self.AddPerform(self.m_AttPerform, 1)
        for iPerform in self.m_PerformList:
            self.AddPerform(iPerform, 1)
        for iPerform in self.m_PhasePF.values():
            self.AddPerform(iPerform, 1, iEnable=0)

    # 进场景：EnterScene 里 SetPhase(m_DefaultPhase)；MSG_WAR_ENTERSCENE
    def enter_scene(self):
        import cl_msgcenter
        if not self.m_Phase:
            self.SetPhase(self.m_DefaultPhase)
        cl_msgcenter.SendMsg(cl_msgcenter.MSG_WAR_ENTERSCENE, self, {'Scene': 1})

    def Phase(self):
        return self.m_Phase

    def SetPhase(self, iPhase):
        import cl_msgcenter
        if iPhase == self.m_Phase:
            return None
        if self.m_Phase in self.m_PhasePF:
            oPerform = self.m_Perform.GetPerform(self.m_PhasePF[self.m_Phase])
            if oPerform:
                oPerform.Disable(self)
        iOldPhase = self.m_Phase
        self.m_Phase = iPhase
        if self.m_Phase in self.m_PhasePF:
            oPerform = self.GetPerform(self.m_PhasePF[self.m_Phase])
            if oPerform:
                oPerform.Enable(self)
                self.switches.append((iOldPhase, self.m_Phase))
                cl_msgcenter.SendMsg(MSG_WAR_SWITCH_PHASE, self, {'OldPhase': iOldPhase, 'NewPhase': self.m_Phase})

    # 血量阈值（只做 HP 下降）
    def AddHPThreshold(self, iThreshold, iDirect, sKey, func):
        if iDirect not in self.m_ThresholdDict:
            return None
        self.m_ThresholdDict[iDirect].append((iThreshold, sKey, func))
        self.m_ThresholdDict[iDirect].sort(key=lambda t: -t[0])
        self.Remove_Call_Out('HPThreshold')
        self.Call_Out(lambda: self.RefreshHPThreshold(-1, -1, 100), 1, 'HPThreshold')     # 下一帧按"原来 100%"补判一次

    def ClearHPThreshold(self, iClearThreshold, iDirect, sClearKey):
        if iDirect not in self.m_ThresholdDict:
            return None
        self.m_ThresholdDict[iDirect] = [t for t in self.m_ThresholdDict[iDirect] if not (t[0] == iClearThreshold and t[1] == sClearKey)]

    def RefreshHPThreshold(self, iOldVal, iNowVal, iOldRatio=-1):
        import cl_commondefines as D
        self.Remove_Call_Out('HPThreshold')
        iMax = self.QueryAttr('HPMax')
        if iNowVal == -1:
            iNowVal = self.m_HP
        if iOldRatio == -1:
            iOldRatio = iOldVal * 100 // iMax
        iNowRatio = iNowVal * 100 // iMax
        if iOldRatio <= iNowRatio:
            return None
        for iThreshold, _, func in self.m_ThresholdDict[D.HP_RADIO_SUB]:
            if iNowRatio > iThreshold or iOldRatio <= iThreshold:
                continue
            func(self, {'Threshold': iThreshold, 'Direct': D.HP_RADIO_SUB, 'OldVal': iOldVal, 'NowVal': iNowVal})

    def set_hp(self, iNew):
        iOld, self.m_HP = self.m_HP, iNew
        self.RefreshHPThreshold(iOld, iNew)

    # 体型（cl_monster/mobject.py:187 SetModelScale）
    def Set(self, sKey, value):
        self.m_Props[sKey] = value

    def Query(self, sKey, default=None):
        return self.m_Props.get(sKey, default)

    def SetModelScale(self, iScale, iChangeClientMode=1):
        if iChangeClientMode:
            self.Set('Scale', iScale)
        self.scales.append(iScale)


class FakeRandomGame(object):
    """ChooseByWeight 用 oOwner.m_Game.Random(总权重)：按 rolls 依次返回（没有了返回 0）。"""
    def __init__(self, rolls=()):
        self.rolls = list(rolls)
        self.asked = []

    def Random(self, n):
        self.asked.append(n)
        return self.rolls.pop(0) if self.rolls else 0


class SkillBag(object):
    """怪物的技能容器（ChoosePFGroup 用到的几个查询）。"""
    def __init__(self, sids, cooling=()):
        self.m_Perform = dict((s, types.SimpleNamespace(m_SID=s, m_CheckForbid=0, m_PassRule=0, GetAttDistance=lambda: 5.0)) for s in sids)
        self.cooling = set(cooling)

    def GetPerform(self, iPerform):
        return self.m_Perform.get(iPerform)

    def IsEnabled(self, iPerform):
        return iPerform in self.m_Perform

    def HasCover(self, iPerform):
        return iPerform not in self.cooling

    def InColdTime(self, iPerform):
        return iPerform in self.cooling


class AIOwner(object):
    def __init__(self, skills, dist=1.0, hp_ratio=1.0, phase=1, rolls=(), cooling=()):
        self.m_ID = 7
        self.m_Game = FakeRandomGame(rolls)
        self.m_Phase = phase
        self.m_Agent = types.SimpleNamespace(GetData=lambda k, d=None: d)
        self.m_Perform = SkillBag(skills, cooling)
        self.m_HP = int(10000 * hp_ratio)
        self.m_Pos = (0.0, 0.0, 0.0)
        self.target = types.SimpleNamespace(m_ID=8, GetPos=lambda: (dist, 0.0, 0.0))

    def QueryBitAttr(self, sKey):
        return 0

    def GetPos(self):
        return self.m_Pos

    def HP(self):
        return self.m_HP

    def Armor(self):
        return 0

    def QueryAttr(self, sAttr):
        return {'HPMax': 10000, 'ArmorMax': 0}[sAttr]

    def IsForbid(self, iCheck, iPass):
        return False
