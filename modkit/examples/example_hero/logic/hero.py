# 示例：原创近战英雄"拳师"。以苍玦（220）为底：模型、职业（觉醒 / 祝福 / 升华）、专属机制都沿用它，
# 换上自己的三个技能和一把开局手炮（顶替"熔炉"）。
from gfmod import hero, weapon


# 开局武器：基础武器类型（以熔炉 1202 为 base，类型随之继承：固定装备位 3、无限备弹、不掉落、不进商店）。
# 弹匣小（4 发）、单发伤害高、爆炸带溅射（Radius）。
@weapon(sid=1950, base=1202,
        name={"SimpleCN": "震地手炮", "TraditionCN": "震地手炮", "English": "Quake Cannon"},
        desc={"SimpleCN": "GFMod 示例开局武器：弹匣只有 4 发，每发都是带溅射的爆炸弹。",
              "English": "GFMod sample starting weapon: 4 rounds per magazine, each one an explosive shell with splash."},
        skills={0: {"skill": 9063, "trigger": "TRIGGER_SINGLE"}},
        effects=1404,       # 爆炸特效沿用狂鲨的
        inscribable=True, start_inscriptions=2)     # 初始武器位也能带铭刻、被工匠升级与蚀刻
class QuakeCannon:
    m_ItemAttr = {'Att': 30000, 'AttSpeed': 120, 'Radius': 4, 'BulletSpeed': 35}
    m_ComponentAttr = {'Bullet': {'MaxBullet': 4}}


@hero(sid=501, base=220,
      name={"SimpleCN": "拳师", "TraditionCN": "拳師", "English": "Brawler"},
      desc={"SimpleCN": "GFMod 示例英雄：以拳立身，蓄力冲拳、裂地重击与冲天拳一气呵成。",
            "English": "GFMod sample hero: a fist fighter with a charged punch, a ground smash and a rising uppercut."},
      # 全部技能位都是拳师自己的编号：E / Q、姿态内的 Left / Right / Space / Reload 与退出姿态（''）
      skills={"Career": 9064, "Throw": 9065, "Left": 9062, "Right": 9068, "Space": 9061, "Reload": 9060, "": 9067},
      # 不占技能位的技能（姿态内的投掷位、附带链里的技能、被动）也换成自己的；1310（冲刺）是所有英雄共用的，不换
      replace={1435: 9066, 1335: 9069, 1681: 9070, 1337: 9071, 1439: 9072, 8020: 9073, 5327: 9074, 5337: 9075},
      start_weapon=1950)
class Brawler:
    m_BaseAttr = {'HPMax': 10000, 'MoveSpeed': 580}       # 与苍玦的 m_BaseAttr 递归合并：只写不同的
