# GFMod 第二阶段 A：武器攻击行为

日期：2026-11-28　状态：实现中（用户已要求直接推进；本文记录结构事实与我做的决定）

## 1. 意图

第一阶段的新武器只能改数值，开火方式和弹道沿用 base。这一阶段让 mod 能给武器换**攻击行为**：
换触发方式、换弹道类型、改命中后发生什么。资源（贴图、模型、动画）是第二阶段 B，单独设计。

## 2. 结构事实（2026-11-28 实测与阅读）

武器的一次攻击由"技能"实现，技能的编号就是逻辑层的 perform SID（如铁骑 9002、狂鲨 9404）。

**逻辑层**（`decompiled_data1_full/clientlogic`）

- 武器 `m_ComponentAttr['Perform']['AttPerform'] = {槽: (技能SID, 连发数, 连发间隔, 元素)}`，槽就是攻击形态。
- 技能是一个模块 `cl_platformdata/pc/attack/p<SID>.py`：若干 cartoon 节点类（`CCartoon<N>`，`m_SID=N` 是模块内的
  节点号）+ 模块级 `Action/Halt/End` + 一个 `CPerform` 类。节点类型就是它的基类（`RayCastCartoon`、
  `ThrowByPowerCartoon`、`DirectPosCartoon`、`ChargeCartoon`、`CastingRayCartoon`… 共 85 种）。
- 查找：`cl_perform.GetPerformModule(sid)` 先查缓存 `cl_perform.g_PerformModule[sid]`（模块对象，取 `.CPerform`），
  再查 `cl_perform.load.g_PerformPath`（普通 dict，值是完整包名），最后查平台表。
- **玩家武器的命中由客户端计算并上报**，逻辑层只校验状态、扣弹、算伤害；几何校验在游戏进程里是空函数。
  所以弹道怎么飞由客户端决定，逻辑层决定"命中之后发生什么"（节点的 `Hit/HitStatic/Trigger/End` 回调）。
- 技能 SID 在网络包里是 2 字节。9000–9999 里逻辑层未占用的号有 774 个。

**客户端**（Unity IL2CPP）

- 武器表行的 `ItemSkillInfo[槽]`：`HitSkill`（技能 SID）、`HitSkillType`（触发方式，字符串）、`ContMaxCnt/ContCD`
  （连发）、`InscriptionSkill` 等。`SkillSlotBase.createAttInfo` 用写死的分支把 `TRIGGER_SINGLE / TRIGGER_AUTO /
  TRIGGER_CONTINUE / TRIGGER_SINGLE_CHARGE / TRIGGER_AUTO_CHARGE / TRIGGER_FLYSWORD / …` 对应到 46 个触发类。
- 技能参数行在 `attackdata[SID]`（`PerformType`、`EatBullet`、`CanHitFlaw`、`HitExtraSkill`…）和 `skillinfo[SID]`。
- 每个技能在客户端是**生成的代码**：`SkillBolt.CAction<SID>.Action(skill)` 建节点（`Cartoon<..>` 类，内部持有
  `RayCastCartoon` 等对象并挂回调）。它们注册在静态字典里：
  `CSkillLoad.m_SkillAction / m_SkillEnd / m_SkillHalt / m_SkillCacheIndex : Dictionary<int SID, 委托>`。
  往这些字典里加一项，客户端就认识一个新的技能 SID。
- 节点对象（`CCartoonBase` 及子类）是普通对象，回调是委托。也就是说以后可以由插件用托管委托组装全新的
  节点图，不需要往游戏里注入新类（本阶段不做）。

逻辑层和客户端的技能代码显然出自同一份源：节点号、节点类型两边一致。

## 3. 目标与范围

**本阶段做**（"第一档：在现有技能的基础上派生"）

- 声明一个新技能：以某个现有技能为 base，客户端沿用 base 的节点图（弹道、特效、音效都跟 base 一样），
  逻辑层得到一份独立的副本，可以覆盖 `CPerform` 的属性和任意节点的回调。
- 给武器的各个槽指定技能和触发方式。
- 两层登记由平台完成：逻辑层的模块缓存与路径表；客户端的 `attackdata`、`skillinfo`、武器行的
  `ItemSkillInfo`、`CSkillLoad` 的四张字典。

**本阶段不做**

- 全新的节点图（新的弹道组合）。客户端需要用委托现场组装节点，逻辑层要有对应的节点类，两边由同一份声明
  生成——这是下一步，等第一档在游戏里验证过再设计。
- 全新的触发类、新动画、新特效。

## 4. 声明方式

```python
import cl_action
from gfmod import weapon, attack

@attack(sid=9050, base=9404, name={"SimpleCN": "试爆弹"})
class TestBomb:
    m_BulletUse = 1                     # 覆盖 CPerform 的属性；dict 与 base 递归合并

    class Node2:                        # 覆盖 base 里节点号为 2 的节点
        @classmethod
        def Hit(cls, skill):
            cl_action.WeaponDamage(skill, {'Att': 250}, {}, sendPFMsg=True)

@weapon(sid=1902, base=1002, name={...},
        skills={0: {"skill": 9050, "trigger": "TRIGGER_SINGLE"}})
class Prototype2:
    pass
```

- `@attack` 的 `sid` 取 9000–9999 里游戏没占用的号（与官方攻击技能同一区间；客户端是否对技能 SID 有范围
  判断还没查到，先取同区间最稳）。加载时检查占用。
- `Node<N>` 里写的东西覆盖 base 模块里 `m_SID == N` 的节点类；没写的节点原样保留。节点号必须在 base 里存在。
- `skills` 的键是槽号，必须是 base 武器已有的槽；`trigger` 省略则沿用 base 该槽的。
  逻辑层那一侧只替换 `AttPerform[槽]` 元组里的技能 SID，连发参数沿用 base。

## 5. 实现要点

**逻辑层：克隆模块。** 节点类之间、`Action` 与节点类之间靠模块全局名互相引用，所以不能只继承 `CPerform`——
要把 base 模块的代码在一个新的模块名字空间里重新执行一遍（`loader.get_code` 取代码对象，`exec` 进新模块），
得到互不影响的副本，再在副本里把被覆盖的节点类和 `CPerform` 按原名重绑。这样 `Action` 和其它节点引用到的
就是覆盖后的类。副本登记到 `cl_perform.g_PerformModule[sid]`、`cl_perform.load.g_PerformPath[sid]` 和
`sys.modules`。

**客户端：别名。** `attackdata`、`skillinfo` 两张表在取表函数返回时补入从 base 行克隆的行；武器行的
`ItemSkillInfo` 整个字典和被改的槽都要克隆后再改（克隆出来的武器行与 base 行共享子对象）；
`CSkillLoad.Init` 之后把四张委托字典里 base 的项复制到新 SID。

**应用顺序。** 技能先于武器（武器引用技能）。

**已知的局限。** base 技能通过 `m_ExtPerform` 带出的被动（如铁骑的"第三发爆头" 4054）会一起带到新技能上，
但那些被动如果按 base 的技能 SID 判断来源，对新 SID 不会触发。客户端生成代码里如果有按技能 SID 查资源的
地方，新 SID 可能查不到——加载器的查表诊断会记下来。

## 6. 验收

- 自动化：逻辑层克隆与覆盖、占用检查、武器槽替换的单元测试；打包工具对 `@attack` 与 `skills` 的提取与校验；
  加载器对技能 SID 冲突的检查。
- 启动级（远程）：逻辑层回报新技能可查、节点类已覆盖、武器的 `AttPerform` 已替换；客户端日志显示三张表补行、
  委托字典已加项。
- 实机（用户）：示例武器"试作二型"——铁骑的外形，单发打出弹跳榴弹，爆炸伤害按声明生效。
