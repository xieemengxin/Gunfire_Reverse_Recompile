import copy
import importlib

import cl_hero.pc as _pc

g_HeroMoudleObj = {}


class CBaseHeroData(object):
    m_SID = 101
    m_HeroName = 'hero'
    m_Shape = 101
    m_Career = 150
    m_InitGrade = 1
    m_MaxGrade = 1
    m_InitWeapon = 0
    m_PerformList = ()
    m_HeroPerform = {}
    m_BaseAttr = {}
    m_StateUseTransFactor = ()

    def InitBaseAttr(self, oHero):
        oHero.m_ModHeroSeen = getattr(oHero, 'm_ModHero', 0)
        oHero.m_HeroName = self.m_HeroName
        oHero.m_Career = self.m_Career
        oHero.m_Shape = self.m_Shape
        oHero.m_PerformList = self.m_PerformList
        oHero.m_BaseAttr = copy.deepcopy(self.m_BaseAttr)
        oHero.m_HeroPerform = copy.deepcopy(self.m_HeroPerform)


class CBaseHero(object):
    def InitHero(self, iHeroGrade, iPlayerGrade, iHeroSID):
        self.m_SID = iHeroSID
        self.m_Grade = iHeroGrade
        GetHeroData(iHeroSID).InitBaseAttr(self)
        self.m_Given = self.GetInitWeaponSID()

    def GetInitWeaponSID(self):
        return GetHeroData(self.m_SID).m_InitWeapon

    # 进场（真实的在 cl_hero/__init__.py:1391，每次 Goto 都调）与复活后（:1806，CWarrior.Relife 解除死亡禁止后调）
    def EnterScene(self, iOldScene):
        self.m_Scene = getattr(self, 'm_Scene', 0) + 1
        return iOldScene

    def OnRelife(self):
        self.m_Dead = 0


def GetHeroData(iHeroSID):
    if iHeroSID not in _pc.g_Hero:
        return None
    if iHeroSID not in g_HeroMoudleObj:
        mod = importlib.import_module('cl_hero.pc.h%3d' % iHeroSID)
        g_HeroMoudleObj[iHeroSID] = mod.CHeroData()
    return g_HeroMoudleObj[iHeroSID]
