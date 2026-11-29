# 假的 CTalent（真游戏 cl_platformdata/pc/talent/__init__.py:6）：PF_TYPE_TALENT 的被动，每级一个生命周期
from cl_perform.commonative import CPerform

PF_TYPE_TALENT = 0x8004


class CTalent(CPerform):
    m_MaxUpgradeTimes = 0
    m_MaxLevel = 1
    m_Career = None
    m_PFType = PF_TYPE_TALENT

    @classmethod
    def GetMaxUpgradeLevel(cls):
        return cls.m_MaxUpgradeTimes + 1
