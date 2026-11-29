# 示例：拳师的三个派生技能，以苍玦（英雄 220）的技能为基础。
# 英雄技能（cl_platformdata.pc.careerpf / throw 目录）与武器技能走同一套 perform 登记，所以直接用 @attack 派生：
# 客户端的动作、特效与 base 完全相同（别名），逻辑层是一份独立的副本，类体里的 m_BaseAttrData / m_BaseArgData 与 base 递归合并。
import cl_action

from gfmod import attack, node


@attack(sid=9060, base=1331, name={"SimpleCN": "崩山拳", "English": "Mountain Breaker"})
class ChargePunch:
    # 蓄力冲拳：基础伤害 3.0 -> 3.6 倍攻击，蓄满的额外倍率 0.6 -> 1.0（见下面 Node4）
    m_BaseAttrData = {'Att': 36000}

    class Node4:       # 射线命中点：原版 SkillAtt = Att * (蓄力等级 * 0.6 + 1)
        @classmethod
        def Hit(cls, skill):
            cl_action.SetSkillServerCache(skill, 'SkillAtt', skill.m_Cache['Att'] * (
                (cl_action.GetCartoonChargeLevel(skill, 0) * 1.0 if cl_action.GetChargeCartoonTime(skill, 0) >= 20 else 0) + 1))
            node(cls, 6).Init(skill, {}, casting=0, index=0)      # 同一个技能里的伤害节点（克隆出来的那份）

        @classmethod
        def HitStatic(cls, skill):
            cls.Hit(skill)


@attack(sid=9061, base=1332, name={"SimpleCN": "裂地击", "English": "Earthsplitter"})
class GroundSmash:
    # 砸地：落地球形范围 5 -> 7 米，基础伤害 3.0 -> 4.0 倍攻击（落地节点 Node5 的伤害是 Att 的 50%，同步放大）
    m_BaseAttrData = {'Att': 40000, 'Radius': 7}


@attack(sid=9062, base=1330, name={"SimpleCN": "冲天拳", "English": "Skyward Fist"})
class Uppercut:
    # 上勾拳：以"基础式"（1330，左键四连）为底。第三式是带最大击退与重击硬直的收招，伤害倍率由参数 L3Mul 决定（原版 3 倍），
    # 这里只做数值派生：基础伤害 3.0 -> 3.6 倍攻击，收招倍率 3 -> 4
    m_BaseAttrData = {'Att': 36000}
    m_BaseArgData = {'L3Mul': 4}


@attack(sid=9063, base=9404, name={"SimpleCN": "炸裂弹", "English": "Burst Shell"})
class BurstShell:
    # 开局手炮的开火技能：以"狂鲨"的弹跳榴弹（9404）为底，落地与直接命中的爆炸都固定 400% 伤害；溅射半径由武器的 Radius 决定
    class Node2:
        @classmethod
        def Hit(cls, skill):
            cl_action.PushVictim(skill, cl_action.GetEndPositionInCrt(skill, 2), 20, 3, 10000, angle=0,
                                 iCartoonSID=-1, iIgnoreStruckCD=0, iClient=0, iFace2Dir=False)
            cl_action.WeaponDamage(skill, {'Att': 400}, {}, sendPFMsg=True)

    class Node3:
        @classmethod
        def Hit(cls, skill):
            cl_action.PushVictim(skill, cl_action.GetEndPositionInCrt(skill, 3), 20, 3, 10000, angle=0,
                                 iCartoonSID=-1, iIgnoreStruckCD=0, iClient=0, iFace2Dir=False)
            cl_action.WeaponDamage(skill, {'Att': 400}, {}, sendPFMsg=True)
