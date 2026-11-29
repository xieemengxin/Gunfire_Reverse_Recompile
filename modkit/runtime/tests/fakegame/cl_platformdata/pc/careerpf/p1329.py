from cl_perform.cartoon.mobject import CBaseCartoon


class CCartoon6(CBaseCartoon):
    m_SID = 6

    @classmethod
    def Hit(cls, skill):
        return 'dmg-%d' % skill


class CCartoon4(CBaseCartoon):
    m_SID = 4

    @classmethod
    def Hit(cls, skill):
        return CCartoon6.Hit(skill)


def Action(skill):
    CCartoon4.Init(skill, 4)


class CPerform(object):
    m_SID = 1329
    m_Name = 'Stance'
    m_ActionInfo = {1: Action}
    m_BaseAttrData = {'ColdTime': 4, 'Att': 30000, 'Radius': 5}
    m_BaseArgData = {'L3Mul': 3}
