# 自定义幕（新增一整幕）

`act(id, after, like, hall, slots, boss, name=None, grade_offset=0)`。依据来自 `decompiled_data1_full/clientlogic`（CL）与 `decompiled_data3_full/scriptclient`（SC），2026-11-28。
**状态：逻辑层做完并在假游戏里测过；客户端按幕取资源的部分只查了表结构、没有做别名，见"客户端"。**

## 幕的数量与顺序

- 层号就是 `wm3001.CLevelCtrlElement.m_LevelCtrlConf` 的键（现有 1–5，`wm3001.py:661-`；第 5 层是特殊玩法）。顺序是数值顺序：`NextLevel` 进下一幕时取 `m_LevelCtrlConf.get(层号 + 1)['HallInfo']`（`levelctrl.py:445-453`）。
- **一局打几幕由"最大层数"决定，不是 `len(m_LevelCtrlConf)`**：`CWarManager.InitMaxLayer`（`cl_warmgr/mobject.py:838-852`）默认 3，玩家通过较高周目 / 进度才变 4；
  `CLevelCtrlElement.GetMaxLayer`（`levelctrl.py:776`）= `min(最大层数, len(m_LevelCtrlConf))`；通关判定 `CheckFinishWar`（`:740`）= 到达最大层数的最后一关。
  所以多一幕必须把最大层数 +1，否则原版最后一幕会被挤出这一局。**处理**：包装 `CWarManager.GetMaxLayer`，非无尽时 + 幕数（`_act._w_max_layer`）。
- `MAX_LAYER = 4`（`cl_cscommondef/cs_playmode.py:29`）：怪物属性调整 `min(MAX_LAYER, 层)`（`monsterattradjust.py:116`）、背包 / 赛季若干 `min(层, MAX_LAYER)`。层号超过 4 的幕被当第 4 幕处理（按层取值的这些地方）。
- **层号与"基础层"**：`CWarManager.GetBaseLayer`（`mobject.py:2345`）正常模式原样返回层号，无尽模式把层号映射回基础层（`endlesselement.GetBaseLayer`）。`ChooseItem` 查不到 `(层, 关序)` 时用它回退（`mainlevelnode.py:358-361`），
  `cl_newformula` 等也用。**这是现成的"实际层 → 配置层"映射**：包装它，mod 幕返回 `like`，被顺延的原版幕返回原层号（`_act._w_base_layer`）。
- **关 id 第 2 位**（一位数，幕号）：只在 `GetLevelLayer`（`levelctrl.py:737`）里取，用途是**怪物刷怪池所在的幕**——`linenewmonsterctrl.py:136` 用它查 `g_RoundMonsterConfig[周目][幕]`、`monsterstele.py:297`、`cl_newformula.py:562`。
  它不是实际层号。所以 mod 幕里的关，id 的第 2 位写"刷怪池取哪一幕"（1–9），与幕在第几层无关；`level()` 不写 `layer` 就是"只由 act 引用、不放进任何池"的关。层号本身可以大于 9（层号是字典键）。

## 声明语义

```python
level(id=8100103, map=..., rooms=[...])                 # 不写 layer / slot：只给 act 引用；第 2 位 = 刷怪池所在的幕
act(id="trial", after=1, like=1, hall=1100001,
    slots=[[8100102], [1101177, (1101178, 5)]],          # 每个关序一项：关 id 或 (关 id, 权重)，缺省权重 10；mod 关与原版关都行
    boss=1101009, name={...}, grade_offset=0)
```
- `after`：原版第几幕之后（`1` = 原版第 1 幕之后），或 `"end"` 追加为最后一幕。多个幕按 `(after, 声明顺序)` 排；`"end"` 的排在最后。其后的原版幕顺延。`after` 与 `like` 都用**原版层号**。
- `like`：新幕的所有按层配置沿用这一幕。新幕的第 j 个关序取 like 幕第 `min(j, like 的关序数)` 个关序的池结构 / `BaseGrade` / `MonsterAttAdjust` / `EliteAttAdjust` / `LayerChoose` 权重。
- `hall`：准备关 id（`HallInfo`），可直接用原版大厅关（如 1100001）。
- `boss`：Boss 关 id，可用原版 Boss 关；`BossInfo` 其余字段沿用 like 幕，`BossExtra` 取 `(None, None)`（没有进入条件 / 强制进入函数）。Boss 就是怪物：`@monster` 派生的怪放进 Boss 关线路即可（`FightType` 的 Boss 位继承自 base）。
- `grade_offset`：`BaseGrade` 里所有"期望等级"加这个偏移（怪物等级整体偏移，含准备室与 Boss）。
- `insert_before=` 只作用于原版幕（按原版层号，先于 act 登记）；与 mod 幕并存时互不影响，`level(layer=, insert_before=)` 不能指向 mod 幕。

## 按层号判断的位置与处理

| 位置 | 处理 |
|---|---|
| `m_LevelCtrlConf` 的层号键 | 重排：原版幕顺延，新幕占一个层号（`finalize_acts`） |
| `CLevelCtrlElement.m_ChooseItem[…][(层, 关序)]`（`mainlevelnode.py:349-376`） | 顺延幕的键平移；mod 幕查不到时回退 `GetBaseLayer` = like |
| `CMonsterSuperElement.m_SuperConfig[…][层]`（精英数量上限，`monsterspelement.py:186`） | 键平移；mod 幕经 `GetBaseLayer` 取 like（该处用 `GetBaseLayer`，`:176`） |
| `CMonsterRelicElement.m_Config['LevelDropLimit']`、`CConquerElement` 的 `PlusLevel / EndlessLevel / LevelMonster`、`CRegroupRelicElement['ExtLotteryNpc']`、`CBackpackElement['ExtraS7ShopNpc']`、`CDiceElement['ExtraDiceShop']` | 键里的层号平移；mod 幕没有条目（不触发这些赛季特例） |
| 层配置自己的 `BaseGrade` / `MonsterAttAdjust` / `EliteAttAdjust` / `LayerChoose` / `NpcInfo` / `ItemChoose` | 随层配置一起搬；新幕按 like 构造 |
| `g_RoundMonsterConfig[周目][幕]`、`g_EliteMonsterInLayer`（刷怪池、精英池） | **不动**：按关 id 第 2 位 / `GetBaseLayer` 取，不按实际层号 |
| `GetMaxLayer`（最大层数）、`GetBaseLayer` | 包装，见上 |
| `cl_formula.py:805-977`、`cl_newformula` 里用 `m_LayerNum` 线性系数的公式（金币 / 掉落数量等） | **不处理**：顺延幕与 mod 幕的层号比原版大，数值略高（与 `insert_before` 对关序的限制同类） |
| `warreport` / `bigdataanalyse` 的层统计、`s8element.py:407`、`s9element.py:186`（`min(层, MAX_LAYER + 1)`） | 只是统计 / 封顶，不处理 |
| 赛季 / 轮回的其它按层表（`wm3001` 里 `m_Config` 内以层号为键的 `DiceRewardConfig`、`DropDiceConfig`、`TempPointRange`、`MonsterUseRelicCnt`、`PlayerChooseCnt`、`DropCrystalTotalPointWeight`、`KillLayerBossUnlockConEquipAreaSize` 等） | **不处理**：这些表的键在 1–4（`min(层, MAX_LAYER)` 封顶），顺延幕 / mod 幕超出时按第 4 层取，轮回玩法里幕的遗物数量 / 骰子奖励会与原版对应幕有差异 |
| 其它模式（`wm3002…wm3030`） | 不处理 |

## 存档、解锁与成就

存档里层号出现的地方（SC）：存档点 `SaveLevelInfo`（`saveelement.py:488-498`，`LayerNum`）、结束战报里的 `Layer` / `LayerLv` / `CurLv`（`warresultcon.py:395-416`、`:1521`，进"最高通关层 `MaxRoundInfo`"、各幕通关次数、近期战绩）、
`InitMaxLayer` 读 `MaxRoundInfo` 决定下一局最大层数（`mobject.py:838`）。
- **存档点**：写入前把层号换回原版（顺延的原版幕：层号 − 幕数；`DealRecordReport` 包装）；**正在 mod 幕里不写存档点**（上一个存档点保留）。读档（`CLevelCtrlElement.Load` 包装）把原版层号换成这一局的。卸掉 mod 后旧存档只含原版层号，不会崩。
- **结束战报**（`WarEndReport` 包装）：原版幕的 `Layer` / `LayerLv` 换回原版层号；mod 幕算"它前面那一幕的 Boss 位"`(after, CtrlSize + 1)`。所以打通 mod 追加的幕**不会**算成"通关第 N 幕"，也不会提前解锁第 4 层 / 周目进度（`InitMaxLayer` 的 `iLayer >= 3` 判断读的是换算后的值）。
  通关判定本身（`CheckFinishWar`）在逻辑层按实际最大层数走，通关结算的 `Type` 照原样上报。
- 成就 / 图鉴 / 解锁进度按层统计的地方（`SC/achievement`、`unlockprogresscon` 的 `KMI`）没有按层号取值的写入点；与怪物的关系同"怪物变体"：按 DataSID 记，算在 base 种类上。

## 客户端（未做）

- 包 63 的 `CurLayer` 占 2 字节（`cl_duonet/dn_cl_scene.py:44`），层号大于 4 本身不越界；`CurBaseLayer` 1 字节发的是 `GetBaseLayer(层)`（= like），客户端凡是用它的地方自然取到 like 幕。
- 用 `CurLayer` 的地方（加载界面按幕选背景 `lay_N`、进关横幅 `levelnotifydata_3001`（按战场号 → 层号）、幕名文本、BGM、结算的幕进度）：层号 > 现有幕数或被顺延时会取错 / 缺行。**本次没有查完客户端侧，也没有加别名**；需要游戏内确认缺行时的表现，再按"把新层号映射到 like 层"补表。
- 已知：顺延后原版第 2 幕变成第 3 层，客户端按层号取的资源会取到错的幕（背景 / 横幅）——这是目前最大的玩家可见差异。

## 运行时

与关序插入相同：两阶段（先校验再写表）、写表有事务、出错整轮还原；`begin_round` 先撤销幕的重排再撤销其它；表被游戏重建后每局创建前重新 `apply`。回报新增键 `acts`、`inspect_acts`（层号、like、关序数、最大层数增量）。
