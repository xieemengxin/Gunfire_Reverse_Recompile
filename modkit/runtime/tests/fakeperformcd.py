"""逻辑层技能容器的冷却 / 充能——逐行照搬真游戏 cl_container/performcon.py（:312-660、:753-768）的语义，只把消息中心 / 网络换成记录：
AddColdTime / InitPerformColdTimeData / SetColdTime / RefreshColdTime / ModifyColdTime / DelCoverColdTime / DelNowCoverColdTime / InColdTime / DelColdTime /
GetTotalColdTime / GetCacheColdTime / GetMaxColdTime / GetNowCoverRemainTime / GetColdTime / HasCover / GetCover /
RefreshColdTimeAttr / PerformColdTimeChange / PerformMaxCoverChange / GS2CColdTimeAdd / GS2CColdTimeDel；
技能侧照 cl_perform/mobject.py：CanUse 的冷却部分（:405-420：使用间隔、HasCover、AllowPreUse）与 UsePerform（:442-446）、GetCDTime / GetMaxCover（:261-281）。
GS2CColdTimeAdd 下发的三个量（秒）就是客户端 CDNode.Init 收到的：总剩余、缓存剩余、缓存总长。"""
GAME_FRAME = 25
GAME_FRAME_TIME = 100 // GAME_FRAME          # 每帧 = 4（1/100 秒）


class Perform(object):
    """一个技能的冷却属性：ColdTime（1/100 秒）、MaxCover、UseInterval（1/100 秒），可被觉醒改。"""
    def __init__(self, sid, attrs):
        self.m_SID = sid
        self.m_Attr = dict(attrs)

    def GetCDTime(self, oWarrior):
        return self.m_Attr.get('ColdTime', 0) // GAME_FRAME_TIME

    def GetMaxCover(self, oWarrior):
        return self.m_Attr.get('MaxCover', 1)

    def GetUseInterval(self, oWarrior):
        return self.m_Attr.get('UseInterval', 0) // GAME_FRAME_TIME


class CoverCon(object):
    def __init__(self, game, owner=None):
        self.m_Game = game
        self.m_Owner = owner
        self.m_PlayerID = 1
        self.m_Perform = {}
        self.m_ColdTime, self.m_CacheColdTime, self.m_CacheSumColdTime, self.m_LastAttrValue = {}, {}, {}, {}
        self.m_PauseColdTime, self.m_UseIntervalTime = {}, {}
        self.sent = []                       # [('add', 技能, 总剩余秒, 缓存剩余秒, 缓存总长秒) | ('del', 技能)]

    def add(self, sid, attrs):
        self.m_Perform[sid] = Perform(sid, attrs)
        return self.m_Perform[sid]

    def GetOwnerID(self):
        return self.m_Owner

    def GetPerform(self, idx):
        return self.m_Perform.get(idx)

    def GetCDPerform(self, idx):
        return idx

    # ---- 技能侧（mobject） ----
    def can_use(self, idx, oWarrior=None):
        """mobject.CanUse 的冷却部分：使用间隔内不行；没有可用格且不能预用不行。"""
        if self.InUseInterval(idx):
            return False
        if not self.HasCover(idx) and not self.AllowPreUse(idx):
            return False
        return True

    def AllowPreUse(self, idx):
        if self.GetColdTime(idx) <= 2:
            self.DelNowCoverColdTime(idx)
            return 1
        return 0

    def use(self, idx, oWarrior=None):
        """mobject.UsePerform：先 AddColdTime（一格冷却），再记使用间隔。"""
        oPerform = self.GetPerform(idx)
        self.AddColdTime(idx, oPerform.GetCDTime(oWarrior))
        self.AddUseInterval(idx, oPerform.GetUseInterval(oWarrior))

    def AddUseInterval(self, idx, iRemainTime):
        if iRemainTime <= 0:
            return None
        self.m_UseIntervalTime[idx] = self.m_Game.GetFrameNum() + iRemainTime

    def InUseInterval(self, idx):
        if idx in self.m_UseIntervalTime:
            if self.m_UseIntervalTime[idx] > self.m_Game.GetFrameNum():
                return 1
            self.m_UseIntervalTime.pop(idx)
        return 0

    # ---- performcon ----
    def ModifyColdTime(self, idx, iTime):
        idx = self.GetCDPerform(idx)
        if idx not in self.m_ColdTime:
            return None
        iCacheRemainTime = self.GetCacheColdTime(idx)
        if iCacheRemainTime > 0:
            iNowRemainTime = iCacheRemainTime
            iRealTime = max(-iNowRemainTime, iTime)
            self.m_CacheColdTime[idx] += iRealTime
        else:
            iNowRemainTime = self.GetNowCoverRemainTime(idx)
            iRealTime = max(-iNowRemainTime, iTime)
        if iTime > 0:
            iMaxColdTimeFrame = self.GetMaxColdTime(idx)
            if iMaxColdTimeFrame < iNowRemainTime + iTime:
                iRealTime = iMaxColdTimeFrame - iNowRemainTime
        self.SetTotalColdTime(idx, self.m_ColdTime[idx] + iRealTime)
        self.GS2CColdTimeAdd(idx)

    def GetPerformCDAndMaxCover(self, idx):
        oPerform = self.GetPerform(idx)
        if not oPerform:
            return (999, 1)
        return (oPerform.GetCDTime(None), oPerform.GetMaxCover(None))

    def InitPerformColdTimeData(self, idx, iRemainTime):
        (iPerformCD, iPerformMaxCover) = self.GetPerformCDAndMaxCover(idx)
        self.m_CacheColdTime[idx] = self.m_Game.GetFrameNum()
        self.m_CacheSumColdTime[idx] = 0
        self.m_LastAttrValue[idx] = {'ColdTime': iPerformCD, 'MaxCover': iPerformMaxCover}
        self.SetTotalColdTime(idx, self.m_Game.GetFrameNum() + iRemainTime)

    def AddColdTimeNoSend(self, idx, iRemainTime):
        if iRemainTime <= 0:
            return None
        if self.InColdTime(idx):
            self.SetTotalColdTime(idx, self.m_ColdTime[idx] + iRemainTime)
        else:
            self.InitPerformColdTimeData(idx, iRemainTime)

    def AddColdTime(self, idx, iRemainTime, iSend=1, iActNum=0):
        if iRemainTime <= 0:
            return None
        if self.InColdTime(idx):
            self.SetTotalColdTime(idx, self.m_ColdTime[idx] + iRemainTime)
        else:
            self.InitPerformColdTimeData(idx, iRemainTime)
        self.GS2CColdTimeAdd(idx, iActNum)

    def SetColdTime(self, idx, iRemainTime, iSumTime):
        if iRemainTime <= 0 or iRemainTime > iSumTime:
            return None
        (iPerformCD, iPerformMaxCover) = self.GetPerformCDAndMaxCover(idx)
        iCover = self.GetCover(idx)
        iWaitCover = iPerformMaxCover - iCover - 1
        self.m_CacheColdTime[idx] = self.m_Game.GetFrameNum() + iRemainTime
        self.m_CacheSumColdTime[idx] = iSumTime
        self.SetTotalColdTime(idx, self.m_CacheColdTime[idx] + iWaitCover * iPerformCD)
        self.GS2CColdTimeAdd(idx)

    def DelColdTime(self, idx, iForce=1):
        if idx not in self.m_ColdTime:
            return None
        self.m_ColdTime.pop(idx)
        self.m_CacheColdTime.pop(idx)
        self.m_CacheSumColdTime.pop(idx)
        self.m_LastAttrValue.pop(idx)
        if iForce == 1:
            self.GS2CColdTimeDel(idx)

    def DelNowCoverColdTime(self, idx):
        if idx not in self.m_ColdTime:
            return None
        self.SetTotalColdTime(idx, self.m_ColdTime[idx] - self.GetColdTime(idx))

    def InColdTime(self, idx):
        if idx in self.m_ColdTime:
            if self.m_ColdTime[idx] > self.m_Game.GetFrameNum():
                return 1
            self.DelColdTime(idx, 0)
        return 0

    def GetNowCoverRemainTime(self, idx):
        (iPerformCD, iPerformMaxCover) = self.GetPerformCDAndMaxCover(idx)
        iColdTime = 0
        if idx in self.m_ColdTime:
            iRemainTime = self.GetTotalColdTime(idx)
            if iRemainTime > 0:
                iCacheRemainTime = self.GetCacheColdTime(idx)
                iCover = self.GetCover(idx)
                if iCacheRemainTime > 0:
                    iColdTime = iCacheRemainTime
                else:
                    iFirstRemainTime = iRemainTime - iPerformCD * (iPerformMaxCover - 1 - iCover)
                    if iFirstRemainTime > 0:
                        iColdTime = iFirstRemainTime
            else:
                self.DelColdTime(idx, 0)
        return iColdTime

    def GetColdTime(self, idx):
        if idx in self.m_PauseColdTime:
            return self.m_PauseColdTime[idx]
        (iPerformCD, iPerformMaxCover) = self.GetPerformCDAndMaxCover(idx)
        iColdTime = 0
        if idx in self.m_ColdTime:
            iRemainTime = self.GetTotalColdTime(idx)
            if iRemainTime > 0:
                iCacheRemainTime = self.GetCacheColdTime(idx)
                iCover = self.GetCover(idx)
                if iCacheRemainTime > 0:
                    if iCover == 0:
                        iColdTime = iCacheRemainTime
                else:
                    iFirstRemainTime = iRemainTime - iPerformCD * (iPerformMaxCover - 1)
                    if iFirstRemainTime > 0:
                        iColdTime = iFirstRemainTime
            else:
                self.DelColdTime(idx, 0)
        return iColdTime

    def GetTotalColdTime(self, idx):
        iColdTime = 0
        if idx in self.m_ColdTime:
            iRemainTime = self.m_ColdTime[idx] - self.m_Game.GetFrameNum()
            if iRemainTime > 0:
                iColdTime = iRemainTime
            else:
                self.DelColdTime(idx, 0)
        return iColdTime

    def GetCacheColdTime(self, idx):
        iColdTime = 0
        if idx in self.m_CacheColdTime:
            iCacheRemainTime = self.m_CacheColdTime[idx] - self.m_Game.GetFrameNum()
            if iCacheRemainTime > 0:
                iColdTime = iCacheRemainTime
        return iColdTime

    def GetMaxColdTime(self, idx):
        if not self.InColdTime(idx):
            return 0
        iPerformCD = self.GetPerform(idx).GetCDTime(None)
        if self.GetCacheColdTime(idx) > 0:
            return self.m_CacheSumColdTime[idx]
        return iPerformCD

    def HasCover(self, idx):
        return self.GetCover(idx) > 0

    def GetCover(self, idx):
        if idx in self.m_PauseColdTime:
            return 0
        (_, iPerformMaxCover) = self.GetPerformCDAndMaxCover(idx)
        if not self.InColdTime(idx):
            return iPerformMaxCover
        iPerformCD = self.m_LastAttrValue[idx]['ColdTime']
        if iPerformCD == 0:
            return iPerformMaxCover - 1
        iPerformMaxCover = self.m_LastAttrValue[idx]['MaxCover']
        iRemainTime = self.GetTotalColdTime(idx)
        iCacheRemainTime = self.GetCacheColdTime(idx)
        if iCacheRemainTime > 0:
            iWaitRemainTime = iRemainTime - iCacheRemainTime
            iCover = iPerformMaxCover - iWaitRemainTime // iPerformCD - 1
        else:
            iCover = iPerformMaxCover - (iRemainTime + iPerformCD - 1) // iPerformCD
        return max(0, iCover)

    def RefreshColdTimeAttr(self, idx, sAttr):
        if sAttr == 'ColdTime':
            self.PerformColdTimeChange(idx, sAttr)
        elif sAttr == 'MaxCover':
            self.PerformMaxCoverChange(idx, sAttr)

    def PerformColdTimeChange(self, idx, sAttr):
        (iPerformCD, iPerformMaxCover) = self.GetPerformCDAndMaxCover(idx)
        if not self.InColdTime(idx):
            return None
        iLastPerformCD = self.m_LastAttrValue[idx][sAttr]
        iCover = self.GetCover(idx)
        iCacheRemainTime = self.GetCacheColdTime(idx)
        iWaitCover = iPerformMaxCover - iCover - 1
        if iCacheRemainTime <= 0:
            self.m_CacheColdTime[idx] = self.m_ColdTime[idx] - iWaitCover * iLastPerformCD
            self.m_CacheSumColdTime[idx] = iLastPerformCD
        self.SetTotalColdTime(idx, self.m_CacheColdTime[idx] + iWaitCover * iPerformCD)
        if idx in self.m_LastAttrValue:
            self.m_LastAttrValue[idx][sAttr] = iPerformCD
        self.GS2CColdTimeAdd(idx)

    def PerformMaxCoverChange(self, idx, sAttr):
        iPerformMaxCover = self.GetPerform(idx).GetMaxCover(None)
        if self.InColdTime(idx):
            iCover = self.GetCover(idx)
            iLastPerformMaxCover = self.m_LastAttrValue[idx][sAttr]
            self.m_LastAttrValue[idx][sAttr] = iPerformMaxCover
            if iLastPerformMaxCover > iPerformMaxCover and iCover >= iPerformMaxCover:
                self.DelColdTime(idx)
            elif iLastPerformMaxCover > iPerformMaxCover and iCover < iPerformMaxCover:
                iTotalColdTime = self.m_ColdTime[idx] - self.m_LastAttrValue[idx]['ColdTime'] * (iLastPerformMaxCover - iPerformMaxCover)
                self.SetTotalColdTime(idx, iTotalColdTime)
                self.GS2CColdTimeAdd(idx)
            else:
                self.GS2CColdTimeAdd(idx)
        else:
            self.GS2CColdTimeAdd(idx)

    def DelCoverColdTime(self, iPerform):
        iColdTime = self.GetMaxColdTime(iPerform)
        if not iColdTime:
            return None
        if iPerform not in self.m_ColdTime:
            return None
        iAllColdTime = self.m_ColdTime[iPerform]
        iTotalColdTime = iAllColdTime - iColdTime if iAllColdTime > iColdTime else 0
        self.SetTotalColdTime(iPerform, iTotalColdTime, iIsDel=1)
        self.GS2CColdTimeAdd(iPerform)

    def SetTotalColdTime(self, idx, iFrame, iIsDel=0):
        self.m_ColdTime[idx] = iFrame

    def GS2CColdTimeAdd(self, idx, iActNum=0):
        iCacheSumTime = self.m_CacheSumColdTime[idx] if idx in self.m_ColdTime else 0
        iRemainTime = self.GetTotalColdTime(idx)
        iCacheRemainTime = self.GetCacheColdTime(idx)
        f = GAME_FRAME_TIME / 100.0
        self.sent.append(('add', idx, iRemainTime * f, iCacheRemainTime * f, iCacheSumTime * f))

    def GS2CColdTimeDel(self, idx):
        self.sent.append(('del', idx))
