# 示例：换贴图和图标。
# 贴图是相对 mod 根目录的 PNG。textures 的键是原贴图的名字，"*" 表示"所有材质的主贴图"。
# 原贴图有哪些、叫什么名字，加载器会在第一次加载这把武器的模型时写进 BepInEx/LogOutput.log（"外观 … 的贴图"那一行）。
from gfmod import weapon


@weapon(sid=1903, base=1002,
        name={"SimpleCN": "试作三型", "TraditionCN": "試作三型", "English": "Prototype III"},
        desc={"SimpleCN": "GFMod 示例武器：换了贴图和图标的铁骑。",
              "English": "GFMod sample weapon: an Iron Rider with a new texture and icon."},
        look={"textures": {"*": "assets/proto3.png"}, "icon": "assets/proto3_icon.png"})
class Prototype3:
    pass
