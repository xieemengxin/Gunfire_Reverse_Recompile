# 技能归类（`@skill(category=)`）——让原版秘卷 / 祝福认出 mod 的"主要技能"

约定：`CL/` = `decompiled_data1_full/clientlogic/`。实现：`runtime/gfmod/_category.py`；测试：`runtime/tests/test_skill_category.py`、`test_example_brawler.py`。

```python
@skill(sid=9082, name=..., cooldown=7.0, category="career")     # 主要技能（职业技能、E）
class GroundSlam: ...
```

`category`：`skill`（缺省，普通英雄技能）/ `career`（算作英雄的主要技能）。只用于 `kind="active"`。
"技能伤害"类加成不看归类：伤害走 `cl_action.PerformDamage`（节点 `damage="skill"` 的 `cls.deal`）就带 `DAM_TYPE_PERFORM`、发 `MSG_WAR_PERFORM`，两种归类都吃。

## 原版怎么认"主要技能"

四种依据彼此独立，秘卷各用各的：

| 依据 | 读的地方 | 例子 |
|---|---|---|
| (a) 英雄 `m_HeroPerform['Career']` 那**一个**技能 | `CommonChangeCareerPerformAttr`（`CL/cl_action/__init__.py:974`，不带 iAllCareer）、`CommonSubCareerPerformColdTime`（:2291）、`EventCBSubCareerPerformColdTime`（`CL/cl_evact/__init__.py:1490`）、`CheckFromCareerPerform`（`CL/cl_evcon/__init__.py:2996`） | 储能核心 5812、时光如水 5757、殊途同归 5865 |
| (a') 按英雄 SID 查的 `g_Hero2HeroCareer` / `g_Hero2SpecialCareer` | iAllCareer=1 的改属性（:979）、积少成多的 `UpdatePerformCD`（:7244）、`CheckMainPerform`（`cl_evcon:375`） | 陈年沙漏 5843、积少成多 13727 |
| (b) 技能类的 `m_PFType == PF_TYPE_CAREERPF`（32769） | `CheckPerformType`（`cl_evcon:351`，`pfid` → 技能模块的 m_PFType，或 `Skill.m_Base['PFType']`） | 魔术怀表 5751 |
| (c) `PERFORM_START` 的子消息 = 类字段 `m_SubMsg`（`CL/cl_perform/mobject.py:453`）；技能 Action 自己发的 `MSG_WAR_USE_CAREERPF`（`ac_pfative.py:8002`，原版职业技能 p1301 发） | 监听 `PF_SUBMSG_CAREERPF` / `MSG_WAR_USE_CAREERPF` 的脚本 | 金质徽章 5733、趁势而为 5869、心无二用 5871 |

次数 / 冷却只读技能自己的属性（`GetCDTime` → `CalAttr('ColdTime')`、`GetMaxCover` → `MaxCover`，`cl_perform/mobject.py:261-280`），英雄身上没有"所有职业技能共用"的属性。

## `category="career"` 做了什么

- `m_SubMsg = PF_SUBMSG_CAREERPF`；施放时 `cl_action.SendUseCareerPFMsg(skill)`。
- 英雄的**职业技能集合** = Career 槽的技能 + 英雄技能列表里所有 `category="career"` 的 `@skill`（+ `@hero(career_skills=)`），写进 `g_Hero2HeroCareer` / `g_Hero2SpecialCareer`（覆盖 (a')）。
- (a) 那几个只认 Career 槽的函数包一层：对集合里的每个技能各跑一遍原函数（跑的时候英雄实例的 `GetCareerPerform` / `GetCareerPerformID` 临时指向那个技能，跑完还原）。
  次数 / 冷却改动因此走技能自己的 `AttrChange` / `ModifyColdTime`——与觉醒修正（`_awaken` 的 `oPf.AttrChange`）同一条管线：`RefreshAttr` → `GS2CItemPropChange` + `GS2CColdTimeAdd`，客户端技能栏同步。
  生命周期停用时游戏按 `m_PerformApply` 逐个撤销（每个技能各记一条）。`CheckFromCareerPerform` 对集合里的技能也成立。
- (b) `CheckPerformType(PF_TYPE_CAREERPF)` 对 `category="career"` 的 mod 技能也成立。**`m_PFType` 不改**：客户端 `OCPlayerBase.AddPerform` 对 32769 走 `CreateCareerAttInfo`
  （按 SID 查 careerpfdata，查不到抛异常；查到会建原版职业技能的输入对象、顶掉 E 键），所以只在逻辑层的判断上认它。
- 每局重新登记，出错时随 `_round` 的快照回滚（`g_CareerSet` / `g_ModCareer`）。

Career 槽的技能本身（拳师是崩拳 9081，本来就是 `category="career"`）也在集合里——与原版一致（`g_Hero2HeroCareer[205] = [1302]` 就是它的 E）。

## 秘卷 / 祝福（离线测试覆盖的是机制；按机制归类）

现在对 `category="career"` 生效：

| 机制 | 秘卷 / 祝福 |
|---|---|
| (a) 次数 / 冷却改 Career 槽 → 集合里每个都改 | 5812 储能核心（次数 +1/+2、冷却 +30%）、5956（冷却 +30%）、5884 争分夺秒（-40%）、5824 亦正亦邪 2 级（-30%）、5757 时光如水（-1 秒）、13716 超前消费 |
| (a') 表 | 5843 陈年沙漏的"主要技能冷却 -50%"、13727 积少成多 |
| (a) `CheckFromCareerPerform` | 5865 殊途同归（使用主要技能后技能伤害 +50%） |
| (b) `CheckPerformType(CAREERPF)` | 5751 魔术怀表（重置冷却） |
| (c) `MSG_WAR_USE_CAREERPF` | 5733 金质徽章（回盾）、5869 趁势而为、5871 心无二用、5813 / 5814 的"使用技能"部分 |
| 技能伤害（两种归类都吃） | 5827 灵蕴宝典等监听 `MSG_WAR_PERFORM` 的、5849 / 5867（状态监听）、13722 战斗法师；5701 野蛮拳套等全部伤害加成 |

做不到的：

- **次要技能（投掷）类全部**：原版次要技能的次数是背包弹药 4508（`CL/cl_perform/throw.py:36-54` 的 CanUse / CostBullet 用 `BulletSID`），监听 THROW 子消息的 114 个脚本大多按 4508 / `BulletSID` 改
  （`CheckThrowBullet` 直接 `CalAttr('BulletSID')`，没有就 KeyError）：5718 双倍惊喜、5790、5799 背水之战、5810、5811、5834 交叉火力、5858 水满则溢、5878、5949、13702 无限火力、13705 技高一筹、5843 的次要部分。
  `@skill` 的充能模型对不上，所以**没有** `category="throw"`。
- 5719 回光返照的"临时次数"（状态 33700 加 MaxCover，按 Career 槽扣）只对 Career 槽；重置冷却部分走 (a) 生效。
- 写死原版技能号 / 英雄号的：冲刺 1310 相关（5760、5761、5770、5774、5777、5793、5818、15902）、5828 元素弹夹、5791 无情连击；英雄专属灵佑（13502→1301 等）与觉醒里 71 处同类写法。
- `m_UnCrtByOwnerSign`：`@skill` 继承 commonative 的 1（`CL/cl_perform/commonative.py:13`），交叉火力 5834 / 魔术怀表 2 级的 `CheckPerformUnCrtByOwner == 0` 条件不成立。
