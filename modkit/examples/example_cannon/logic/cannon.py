# 示例：可带铭刻的开局武器 + 用它开局的英雄，方便单独测试"初始武器位的武器也能铭刻 / 升级 / 蚀刻"。
# 武器以熔炉（1202）为底，是基础武器类型（装备位 3、无限备弹、不掉落、不进商店）；inscribable=True 把原版对基础武器的几处限制放开：
#   * 有铭刻组件：开局随机 start_inscriptions 条（缺省按游戏对"此刻新造的武器"的规则；0 表示开局空白）；
#   * 工匠 NPC 的列表里出现它（与一号位、二号位并列）：可升级、可蚀刻（需要英雄有蚀刻能力）、可重铸；
#   * 等级 = 两把主武器里较低的等级 + 在工匠处累计升的级数。
# 双子铭刻不参与第 3 位。铭刻适用哪些标签取决于 m_ClassifyTag（缺省沿用熔炉的），也可以 tags=[...] 另写。
from gfmod import hero, weapon


@weapon(sid=1960, base=1202,
        name={"SimpleCN": "铭刻手炮", "TraditionCN": "銘刻手炮", "English": "Etched Cannon"},
        desc={"SimpleCN": "GFMod 示例开局武器：和熔炉一样无限备弹，但可以带铭刻，也能在工匠处升级、蚀刻。",
              "English": "GFMod sample starting weapon: infinite ammo like the Furnace, but it can carry inscriptions and be upgraded or etched at the smith."},
        inscribable=True, start_inscriptions=2)
class EtchedCannon:
    m_ItemAttr = {'Att': 18000}


# 以原版默认英雄（205）为底：模型、技能、职业都沿用，只换开局武器。
@hero(sid=560, base=205,
      name={"SimpleCN": "炮手", "TraditionCN": "砲手", "English": "Gunner"},
      desc={"SimpleCN": "GFMod 示例英雄：开局携带可带铭刻的手炮。", "English": "GFMod sample hero: starts with an inscribable cannon."},
      start_weapon=1960)
class Gunner:
    pass
