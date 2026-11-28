# 示例：换贴图和图标。
# 贴图是相对 mod 根目录的 PNG。textures 的键是要被替换的原贴图的名字。
# 原贴图有哪些、叫什么名字，加载器会在第一次给这把武器换贴图时写进 BepInEx/LogOutput.log
#（"外观 … 所用模型的贴图"那一行，格式是 shader:属性=贴图名）。
# 也可以用 "*" 表示"所有材质的主贴图"，但第一人称模型里还包含手臂，会一起被换掉。
from gfmod import weapon


@weapon(sid=1903, base=1002,
        name={"SimpleCN": "试作三型", "TraditionCN": "試作三型", "English": "Prototype III"},
        desc={"SimpleCN": "GFMod 示例武器：换了贴图和图标的铁骑。",
              "English": "GFMod sample weapon: an Iron Rider with a new texture and icon."},
        look={"textures": {"weapon_1002_c": "assets/proto3.png"}, "icon": "assets/proto3_icon.png"})
class Prototype3:
    pass
