# 示例：以"铁骑"(1002) 为基础的一把新步枪。
# 外观、图标、手感沿用 1002；只写与它不同的数值。
from gfmod import weapon


@weapon(sid=20001, base=1002,
        name={"SimpleCN": "试作一型", "TraditionCN": "試作一型", "English": "Prototype I"},
        desc={"SimpleCN": "GFMod 示例武器：射速更快、弹匣更大的铁骑改型。",
              "English": "GFMod sample weapon: a faster Iron Rider with a bigger magazine."})
class Prototype1:
    m_ItemAttr = {'Att': 16000, 'AttSpeed': 200}
    m_ComponentAttr = {'Bullet': {'MaxBullet': 60}}
    m_ShopCash = 200
