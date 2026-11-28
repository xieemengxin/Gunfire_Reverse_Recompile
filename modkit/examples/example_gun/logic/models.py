# 示例：给武器换一套自己的外观（模型目录）。
#
# 流程：
#   1. 导出：  gfmod export weapon 1002 -o assets/proto3
#      把原版 1002（铁骑）的外观导出成一个模型目录：model.json、textures/*.png、icon.png，
#      其余参考资料（网格、预制体、材质清单……）在 reference/ 下，不参与打包。
#   2. 改图：  直接改目录里的 PNG（保持尺寸与格式），贴图槽和图标都可以改。
#   3. 声明：  @weapon(..., model="assets/proto3")，路径相对 mod 根目录。
#
# 没改过的图（内容与 model.json 里 textures 的 origin 一致）不会被打进 mod，加载时保持原样；
# model.json 里没列出的材质 / 贴图槽 / 图标同样保持原样，可以删掉不打算改的条目。
# 声明了 model 的武器有自己的外形号（= sid）；motion 指明动作、骨架、持握沿用哪个原版外形号。
from gfmod import weapon


@weapon(sid=1903, base=1002,
        name={"SimpleCN": "试作三型", "TraditionCN": "試作三型", "English": "Prototype III"},
        desc={"SimpleCN": "GFMod 示例武器：换了贴图和图标的铁骑。",
              "English": "GFMod sample weapon: an Iron Rider with a new texture and icon."},
        model="assets/proto3")
class Prototype3:
    pass
