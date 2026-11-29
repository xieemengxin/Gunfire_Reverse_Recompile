from .mobject import CBaseCartoon


class TimerCartoon(CBaseCartoon):
    m_NeedCtrlNet = 0


class DirectPosCartoon(CBaseCartoon):
    pass


class WinkPosCartoon(CBaseCartoon):
    pass


class RayCastCartoon(CBaseCartoon):
    pass


class JumpCrashCartoon(CBaseCartoon):
    pass


class JumpAttackCartoon(CBaseCartoon):
    pass


class ThrowByPowerCartoon(CBaseCartoon):
    pass


class ChargeCartoon(CBaseCartoon):
    m_NeedCtrlNet = 0
    g_Arrived = []

    @classmethod
    def OnArrive(cls, oSkill, dCartoon):
        ChargeCartoon.g_Arrived.append((cls, dCartoon.get('ChargeLevel')))


class CastingRayCartoon(CBaseCartoon):
    pass


class MonsterDashCartoon(CBaseCartoon):
    pass
