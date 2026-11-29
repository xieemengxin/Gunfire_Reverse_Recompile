# 假游戏的手持组件：只留铭刻组件构造时要用的 IsHold（真代码 cl_item/component/comhold.py）
class CHoldComponent(object):
    def __init__(self, oItem, dParser):
        self.m_Item = oItem
        self.m_Hold = 0

    def IsHold(self):
        return self.m_Hold


class CPlainComponent(object):
    """Bullet / Perform / Snipe / Spoolup 的替身：构造时不依赖别的组件（与真代码一致），这里只记下参数。"""

    def __init__(self, oItem, dParser):
        self.m_Item = oItem
        self.m_Parser = dParser
