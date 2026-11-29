g_Calls = []


class CBaseCartoon(object):
    m_SID = 0
    m_NeedCtrlNet = 1

    @classmethod
    def Init(cls, skill, cartoon, casting=1, index=0, **kw):
        g_Calls.append((cls, skill, cartoon))
        if getattr(skill, 'm_FakeDrive', False):
            # 测试驱动的假技能：照真游戏 CBaseCartoon.Init 的次序分配节点号、入栈，然后直接 InitSuccess（视为客户端数据已到）
            iID = (cls.m_SID << 8) + skill.GetCartoonIndex(cls.m_SID)
            cartoon['ID'] = iID
            cartoon['cls'] = cls
            cartoon['Casting'] = casting
            skill.m_Stack.append(cartoon)
            skill.m_TempInitCrt = cartoon
            cls.InitSuccess(skill, index, cartoon)
        return cls

    @classmethod
    def InitSuccess(cls, oSkill, index, cartoon):
        pass

    @classmethod
    def EnableShow(cls, oSkill, *args, **kwargs):
        oSkill.m_Shown.append((cls, args, kwargs))

    @classmethod
    def EnableCtrl(cls, oSkill, *args, **kwargs):
        oSkill.m_Ctrl.append((cls, args, kwargs))

    @classmethod
    def Hit(cls, oSkill):
        pass

    @classmethod
    def End(cls, oSkill):
        pass

    @classmethod
    def Trigger(cls, oSkill):
        pass

    @classmethod
    def Active(cls, oSkill):
        pass
