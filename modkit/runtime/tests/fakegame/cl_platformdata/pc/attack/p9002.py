from cl_perform.cartoon.mobject import CBaseCartoon


class CCartoon1(CBaseCartoon):
    m_SID = 1

    @classmethod
    def Hit(cls, skill):
        return 'orig-hit-1'


def Action(skill):
    CCartoon1.Init(skill, 1)


class CPerform(object):
    m_SID = 9002
    m_Name = 'Ironhorse'
    m_ActionInfo = {1: Action}
    m_BaseAttrData = {'ColdTime': 0, 'ChargeTime': 0}
    m_BulletUse = 1
