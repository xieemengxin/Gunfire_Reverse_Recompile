from cl_perform.cartoon.mobject import CBaseCartoon


class CCartoon1(CBaseCartoon):
    m_SID = 1

    @classmethod
    def Hit(cls, skill):
        return CCartoon3.Init(skill, 3)


class CCartoon2(CBaseCartoon):
    m_SID = 2

    @classmethod
    def Hit(cls, skill):
        return 'orig-hit-2'


class CCartoon3(CBaseCartoon):
    m_SID = 3

    @classmethod
    def Hit(cls, skill):
        return 'orig-hit-3'


def Action(skill):
    CCartoon1.Init(skill, 1)
    CCartoon2.Init(skill, 2)


class CPerform(object):
    m_SID = 9404
    m_Name = 'Shark'
    m_ActionInfo = {1: Action}
    m_BaseAttrData = {'ColdTime': 1, 'ChargeTime': 2}
    m_BulletUse = 1
