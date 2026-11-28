# 示例：派生一个攻击技能，并做一把用它开火的武器。
# 技能 9050 以"狂鲨"的弹跳榴弹 (9404) 为基础：客户端的弹道、特效与 9404 完全相同，
# 逻辑层是一份独立的副本，这里改掉两个爆炸节点命中后的结算。
import cl_action

from gfmod import attack, weapon


@attack(sid=9050, base=9404, name={"SimpleCN": "试爆弹", "English": "Test Bomb"})
class TestBomb:

    class Node2:        # 落地爆炸：原版每次弹跳后伤害递减，这里固定 250%
        @classmethod
        def Hit(cls, skill):
            cl_action.PushVictim(skill, cl_action.GetEndPositionInCrt(skill, 2), 20, 3, 10000, angle=0,
                                 iCartoonSID=-1, iIgnoreStruckCD=0, iClient=0, iFace2Dir=False)
            cl_action.WeaponDamage(skill, {'Att': 250}, {}, sendPFMsg=True)

    class Node3:        # 直接命中的爆炸
        @classmethod
        def Hit(cls, skill):
            cl_action.PushVictim(skill, cl_action.GetEndPositionInCrt(skill, 3), 20, 3, 10000, angle=0,
                                 iCartoonSID=-1, iIgnoreStruckCD=0, iClient=0, iFace2Dir=False)
            cl_action.WeaponDamage(skill, {'Att': 250}, {}, sendPFMsg=True)


# 铁骑的外形，两个开火模式都改成单发打出试爆弹。
@weapon(sid=1902, base=1002,
        name={"SimpleCN": "试作二型", "TraditionCN": "試作二型", "English": "Prototype II"},
        desc={"SimpleCN": "GFMod 示例武器：铁骑的外形，打出的是会弹跳的爆炸弹。",
              "English": "GFMod sample weapon: looks like an Iron Rider, fires bouncing bombs."},
        skills={0: {"skill": 9050, "trigger": "TRIGGER_SINGLE"},
                1: {"skill": 9050, "trigger": "TRIGGER_SINGLE"}},
        effects=1404)     # 命中/爆炸特效沿用狂鲨的（它才是打榴弹的武器）
class Prototype2:
    m_ItemAttr = {'Att': 20000, 'AttSpeed': 150, 'Radius': 4, 'BulletSpeed': 35}
    m_ComponentAttr = {'Bullet': {'MaxBullet': 12}}
