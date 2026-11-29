"""被动 / 状态测试用的假战场：帧计时器、英雄 / 怪物（事件控制器、属性、技能容器、状态容器、伤害 / 治疗）。
照真游戏的语义精简：cl_world.Call_Out -> oGame.TimerCall；CWarrior.AddPerform -> 技能容器建实例并 Enable；属性 = (基础 + Σ加) × (1 + Σ万分比/10000)。"""
import importlib


class FakeGame(object):
    def __init__(self):
        self.frame = 0
        self.objects = {}
        self.timers = {}             # (对象, 标记) -> [到期帧, 函数]
        self._sid = 0
        self.m_LevelCtrl = Broadcaster(9001)
        self.m_WarMgr = Broadcaster(9002)

    def GetFrameNum(self):
        return self.frame

    def GetObject(self, iID, iFlag=None):
        return self.objects.get(iID)

    def NewStateID(self):
        self._sid += 11
        return self._sid

    def TimerCall(self, iObj, func, iDelay, sFlag):
        self.timers[(iObj, sFlag)] = [self.frame + max(1, iDelay), func]

    def RemoveTimerCall(self, iObj, sFlag):
        self.timers.pop((iObj, sFlag), None)

    def tick(self, frames=1):
        for _ in range(frames):
            self.frame += 1
            for key, (iAt, func) in sorted(self.timers.items(), key=lambda kv: kv[1][0]):
                if iAt <= self.frame and self.timers.get(key, [None])[0] == iAt:
                    del self.timers[key]
                    func()

    def seconds(self, s):
        self.tick(int(round(s * 25)))


class Broadcaster(object):
    """关卡控制器 / 战场管理器：只有事件控制器（清场 / 过关类消息的发送者）。"""
    def __init__(self, iID):
        import cl_msgcenter
        self.m_ID = iID
        self.m_EvtCtrl = cl_msgcenter.NewEventCtrl()


class PerformCon(object):
    def __init__(self, oOwner):
        self.m_Owner = oOwner
        self.m_Perform = {}
        self.cooldown = {}

    def AddPerform(self, oOwner, iPerform, iLevel, iEnable, iItem, iAttPerformIdx=255, iNotify=0, sSource=''):
        if iPerform in self.m_Perform:
            self.m_Perform[iPerform].SetLevel(oOwner, iLevel)
            return self.m_Perform[iPerform]
        cls = importlib.import_module('cl_perform').GetPerformModule(iPerform)
        if cls is None:
            return None
        oPf = cls(oOwner, iLevel)
        oPf.m_Container = self
        self.m_Perform[iPerform] = oPf
        if iEnable and oOwner.m_OnGame:
            oPf.Enable(oOwner)
        return oPf

    def RemovePerform(self, oOwner, iPerform):
        oPf = self.m_Perform.pop(iPerform, None)
        if oPf is not None:
            oPf.Disable(oOwner)
            oPf.Release()

    def GetPerform(self, iPerform):
        return self.m_Perform.get(iPerform)

    def ModifyColdTime(self, iPerform, iFrames):
        self.cooldown[iPerform] = self.cooldown.get(iPerform, 0) + iFrames


class Reason(object):
    def __init__(self, dInfo=None):
        self.m_Info = dict(dInfo or {})

    def Query(self, key, default=None):
        return self.m_Info.get(key, default)


class FakeUnit(object):
    """英雄 / 怪物。kind：hero / monster / elite / boss。"""
    def __init__(self, game, iID, kind='hero', pos=(0.0, 0.0, 0.0), hp=10000, attrs=None, sid=None):
        import cl_commondefines as D
        import cl_msgcenter
        import cl_state
        self.m_Game = game
        self.m_ID = iID
        self.m_SID = sid if sid is not None else (540 if kind == 'hero' else 2101)
        self.m_FightType = {'hero': D.WARRIOR_HERO, 'monster': D.WARRIOR_MONSTER | 4096, 'elite': D.WARRIOR_ELITE, 'boss': D.WARRIOR_BOSS}[kind]
        self.m_EvtCtrl = cl_msgcenter.NewEventCtrl()
        self.m_OnGame = 1
        self.m_Scene = 1
        self.m_Pos = tuple(pos)
        base = {'HPMax': hp, 'ShieldMax': 5000, 'MoveSpeed': 500, 'RShield': 10}
        base.update(attrs or {})
        self.m_FakeAttr = {k: {'base': v, 'mods': {}} for k, v in base.items()}
        self.m_HP = hp
        self.m_Shield = 0
        self.m_ExcessShield = 0              # 过量护盾（cl_warrior：护盾上限 = 基础 + 过量）
        self.m_MaxExcessAttr = 100000
        self.dead = False
        self.m_BaseDamRatio = {}
        self.m_BaseRecvDamRatio = {}
        self.m_Perform = PerformCon(self)
        self.m_State = cl_state.CStateContainer(self)
        self.damage_taken = []        # [(攻击者 ID, 内部伤害, 原因 / 状态)]
        self.cured = []
        self.m_WieldCon = None
        game.objects[iID] = self

    # 属性
    def HasAttr(self, sAttr):
        return sAttr in self.m_FakeAttr

    def QueryAttr(self, sAttr):
        a = self.m_FakeAttr[sAttr]
        iMul = sum(m for m, _ in a['mods'].values())
        iAdd = sum(x for _, x in a['mods'].values())
        iVal = (a['base'] + iAdd) * (10000 + iMul) // 10000
        return iVal + (self.m_ExcessShield if sAttr == 'ShieldMax' else 0)

    def ExcessShield(self):
        return self.m_ExcessShield

    def TrueModifyExcessAttr(self, sAttr, iChange, iHPModify=1, iAttackPlayer=0):
        # 真代码 cl_warrior.py:671 的护盾部分：过量夹到 [0, m_MaxExcessAttr]；上限随之变；加且 iHPModify 时当前护盾同加；当前护盾夹到新上限
        assert sAttr == 'Shield'
        if not iChange or (iChange <= 0 and self.m_ExcessShield <= 0):
            return iChange
        iOldMax, iOldVal = self.QueryAttr('ShieldMax'), self.m_Shield
        self.m_ExcessShield = max(0, min(self.m_MaxExcessAttr, self.m_ExcessShield + iChange))
        iCurMax = self.QueryAttr('ShieldMax')
        self.m_Shield = min(self.m_Shield, iCurMax)
        if iChange > 0 and iHPModify:
            self.m_Shield += iCurMax - iOldMax - (self.m_Shield - iOldVal)
        return iChange

    def AttrChange(self, sAttr, iMul, iAdd, sKey, iRefresh=1, iSave=0, iPreExclude=0):
        self.m_FakeAttr[sAttr]['mods'][sKey] = (iMul, iAdd)       # 真游戏：KeyError（属性不存在）

    def AttrClear(self, sAttr, sKey, iRefresh=1):
        self.m_FakeAttr[sAttr]['mods'].pop(sKey, None)

    def ChangeBaseDamRatio(self, sKey, iAdd, iMul, iMask=0):
        self.m_BaseDamRatio[sKey] = (iAdd, iMul, iMask)

    def ClearBaseDamRatioByKey(self, sKey):
        self.m_BaseDamRatio.pop(sKey, None)

    def ChangeBaseRecvDamRatio(self, sKey, iAdd, iMul, iMask=0):
        self.m_BaseRecvDamRatio[sKey] = (iAdd, iMul, iMask)

    def ClearBaseRecvDamRatioByKey(self, sKey):
        self.m_BaseRecvDamRatio.pop(sKey, None)

    # 生死与数值
    def IsDead(self):
        return self.dead

    def HP(self):
        return self.m_HP

    def Shield(self):
        return self.m_Shield

    def GetPos(self):
        return self.m_Pos

    def ReceiveCure(self, iAttack, dCure, iSendMsg=1):
        if self.dead:
            return 0
        iVal = sum(v for v, _ in dCure['MainCure'])
        iNew = min(self.QueryAttr('HPMax'), self.m_HP + iVal)
        iDone, self.m_HP = iNew - self.m_HP, iNew
        self.cured.append((iAttack, iDone))
        return iDone

    def HPDirectModify(self, sAttr, iAttack, iChange, oReason, iOldMax=0, iCalExcess=1):
        if sAttr == 'Shield':
            self.m_Shield += iChange

    def ReceiveDamage(self, iAttack, dDamage, iSendMsg=1):
        if self.dead:
            return 0
        iVal = sum(v for v, _ in dDamage['MainDam'])
        self.damage_taken.append((iAttack, iVal, dDamage['RS']))
        self.m_HP -= iVal
        return iVal

    def ReceiveState(self, iAttack, dState):
        if self.dead:
            return 0
        iVal = sum(v for v, _ in dState['MainDam'])
        self.damage_taken.append((iAttack, iVal, ('state', dState.get('SourceState'), dState.get('Element'))))
        self.m_HP -= iVal
        return iVal

    def die(self):
        """死亡：移除 m_DieRemove 的状态、停用 m_DieDisable 的被动（cl_warrior.DieClearEffect / DieDisablePassive）。"""
        self.dead = True
        for oState in self.m_State.Values():
            if oState.m_DieRemove:
                self.m_State.RemoveItem(oState.m_ID)
        self.die_disabled = [p for p in self.m_Perform.m_Perform.values() if p.m_Enable and getattr(p, 'm_DieDisable', 0)]
        for p in self.die_disabled:
            p.Disable(self)

    def relife(self):
        self.dead = False
        for p in getattr(self, 'die_disabled', []):
            p.Enable(self)
        self.die_disabled = []

    # 计时器（cl_world.Call_Out）
    def Call_Out(self, func, iDelay, sFlag):
        self.m_Game.TimerCall(self.m_ID, func, iDelay, sFlag)

    def Remove_Call_Out(self, sFlag):
        self.m_Game.RemoveTimerCall(self.m_ID, sFlag)

    # 技能容器（cl_warrior.AddPerform 等）
    def AddPerform(self, iPerform, iLevel, iItem=0, iEnable=1, sSource=''):
        return self.m_Perform.AddPerform(self, iPerform, iLevel, iEnable, iItem, sSource=sSource)

    def RemovePerform(self, iPerform):
        self.m_Perform.RemovePerform(self, iPerform)

    def GetPerform(self, iPerform, iItemID=0, iOwnPfid=0):
        return self.m_Perform.GetPerform(iPerform)

    def GetPerformIfNoThenNew(self, iPerform):
        return self.GetPerform(iPerform) or self.AddPerform(iPerform, 1)


def send(owner, msg_name, dInfo, sub=-1):
    """按游戏的方式发一条消息给 owner（cl_msgcenter.SendMsg）。"""
    import cl_msgcenter
    cl_msgcenter.SendMsg(getattr(cl_msgcenter, msg_name), owner, dInfo, iSub=sub)
    return dInfo


def damage_msg(attacker, victim, amount, weak=False, dam_type=None, skill=None, item=None):
    """RECEIVEDAM 一类消息的字典（cl_warrior.ReceiveDamage:2051 的键）。amount 是内部数。"""
    import cl_commondefines as D
    iType = dam_type if dam_type is not None else (D.DAM_TYPE_WEAPON | D.DAM_USE_ALL | D.DAM_TYPE_NORMAL)
    if weak:
        iType |= D.DAM_TYPE_WEAKNESS
    rs = Reason({'DamType': iType})
    d = {'AID': attacker.m_ID, 'CurVID': victim.m_ID, 'MainDam': [[amount, rs]], 'FlowDam': [], 'RS': rs,
         'DamFactor': {D.OBJ_ATTACK: {}, D.OBJ_VICTIM: {}}}
    if skill is not None:
        d['Skill'] = skill
    if item is not None:
        d['ItemID'] = item
    return d
