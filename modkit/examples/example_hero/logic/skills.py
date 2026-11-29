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


# ---- 其余技能位 / 姿态用到的技能：数值不改，但都是拳师自己的编号（派生自苍玦对应的技能） ----
# 游戏里按苍玦技能编号写死的地方（变身状态里的 E/Q 位切换、遗物 / 天赋对 1330 等的加成……）由技能别名层把它们换成这里的编号。

@attack(sid=9064, base=1329, name={"SimpleCN": "拳意化形", "English": "Fist Form"})
class FistForm:                  # E：进入拳法姿态
    pass


@attack(sid=9065, base=1434, name={"SimpleCN": "缚影诀", "English": "Shadow Bind"})
class ShadowBind:                # Q：投掷
    pass


@attack(sid=9066, base=1435, name={"SimpleCN": "拳势", "English": "Fist Surge"})
class FistSurge:                 # 姿态内的投掷位技能
    pass


@attack(sid=9067, base=1334, name={"SimpleCN": "收势", "English": "Release"})
class Release:                   # 姿态内 E 位：退出姿态
    pass


@attack(sid=9068, base=1336, name={"SimpleCN": "进阶拳", "English": "Advanced Combo"})
class AdvancedCombo:             # 右键：进阶式
    pass


# ---- 附带技能链与被动：原版苍玦的 1334 带着 1330/1331/1335/1336/1681/1337/1332（附带位置，客户端据此建各技能位的输入对象），
# 1434 带着 1439/8020，1329 带着被动 5327，另有通用被动 5337。拳师身上不留任何 base 技能：附带链由英雄的技能别名换成下面这些自己的编号。

@attack(sid=9069, base=1335)
class SkillFrom1335:
    pass


@attack(sid=9070, base=1681)
class SkillFrom1681:
    pass


@attack(sid=9071, base=1337)
class SkillFrom1337:
    pass


@attack(sid=9072, base=1439)
class SkillFrom1439:
    pass


@attack(sid=9073, base=8020)
class SkillFrom8020:
    pass


@attack(sid=9074, base=5327)
class PassiveFrom5327:
    pass


@attack(sid=9075, base=5337)
class PassiveFrom5337:
    pass
