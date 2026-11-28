# 示例：修改一把游戏原有的武器。和新增武器（@weapon）不同，这里不登记新编号，
# 而是就地改铁骑 (1002) 自己的配置；去掉这个 mod，铁骑就恢复原样。
from gfmod import patch_weapon


@patch_weapon(1002,
              name={"SimpleCN": "铁骑·改", "TraditionCN": "鐵騎·改", "English": "Iron Rider Mk.II"},
              desc={"SimpleCN": "GFMod 示例：弹匣加大到 60 发的铁骑。",
                    "English": "GFMod sample: an Iron Rider with a 60-round magazine."})
class IronRiderTweak:
    m_ComponentAttr = {'Bullet': {'MaxBullet': 60}}     # 只写要改的部分，其余保持原版
