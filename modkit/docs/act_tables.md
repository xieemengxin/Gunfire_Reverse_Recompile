# 自定义幕（新增一整幕）

`act(id, after, like, hall, slots, boss, name=None, grade_offset=0, require_unlocked=True)`。依据来自 `decompiled_data1_full/clientlogic`（CL）与 `decompiled_data3_full/scriptclient`（SC），2026-11-28；每局路线 2026-11-30。
**状态：逻辑层做完并在假游戏里测过；客户端按层号取资源的别名、文字横幅、自绘进度条已实现（未进游戏验证），见"客户端"。**

## 幕的数量与顺序

- 层号就是 `wm3001.CLevelCtrlElement.m_LevelCtrlConf` 的键（现有 1–5，`wm3001.py:661-`；第 5 层是特殊玩法）。顺序是数值顺序：`NextLevel` 进下一幕时取 `m_LevelCtrlConf.get(层号 + 1)['HallInfo']`（`levelctrl.py:445-453`）。
- **一局打几幕由"最大层数"决定，不是 `len(m_LevelCtrlConf)`**：`CWarManager.InitMaxLayer`（`cl_warmgr/mobject.py:838-852`）默认 3，玩家通过较高周目 / 进度才变 4；
  `CLevelCtrlElement.GetMaxLayer`（`levelctrl.py:776`）= `min(最大层数, len(m_LevelCtrlConf))`；通关判定 `CheckFinishWar`（`:740`）= 到达最大层数的最后一关。
  所以多一幕要改最大层数，否则原版最后一幕会被挤出这一局。**处理**：包装 `CWarManager.GetMaxLayer`，返回这一局路线的最后一层（`_act._w_max_layer`，见下面"每局的路线"）。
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
- `after`：`0` = 排在原版第 1 幕之前（原版各幕全部顺延，新开一局就在这一幕）；`k` = 原版第 k 幕之后；`"end"` = 这名玩家能打到的最后一幕之后。多个幕按 `(after, 声明顺序)` 排；
  层号表里 `"end"` 的排在原版全部层（含第 5 层）之后，每局的路线跳过锁着的原版层。其后的原版幕顺延。`after` 与 `like` 都用**原版层号**。
- `require_unlocked`（缺省 True）：前一幕（原版第 `after` 幕）这名玩家已解锁才进这一幕；False = 在最大层数之外也能进，路上锁着的原版层跳过、不解锁。`after=0` / `"end"` 不受它影响（总能进）。
- `like`：新幕的所有按层配置沿用这一幕。新幕的第 j 个关序取 like 幕第 `min(j, like 的关序数)` 个关序的池结构 / `BaseGrade` / `MonsterAttAdjust` / `EliteAttAdjust` / `LayerChoose` 权重。
- `hall`：准备关 id（`HallInfo`），可直接用原版大厅关（如 1100001）。
- `boss`：Boss 关 id，可用原版 Boss 关；`BossInfo` 其余字段沿用 like 幕，`BossExtra` 取 `(None, None)`（没有进入条件 / 强制进入函数）。Boss 就是怪物：`@monster` 派生的怪放进 Boss 关线路即可（`FightType` 的 Boss 位继承自 base）。
- `grade_offset`：`BaseGrade` 里所有"期望等级"加这个偏移（怪物等级整体偏移，含准备室与 Boss）。
- `insert_before=` 只作用于原版幕（按原版层号，先于 act 登记）；与 mod 幕并存时互不影响，`level(layer=, insert_before=)` 不能指向 mod 幕。

## 每局的路线（2026-11-30）

层号表（`m_LevelCtrlConf` 的重排）是全局的，一轮 mod 生效期间所有对局共用；"能打到第几层"却是每局的。所以平台按每局的最大层数算一条**路线**（`_act.route`）：

- 原版层 o：`o <= 最大层数` 才在路线上（最大层数是原版编号：3 / 4；第 5 层是无尽的最终层，只经 `NpcSetEndlessFinalLayer` 进，`npcaction.py:508-525`）。
- mod 幕：`after == 0` 或 `"end"`、或 `require_unlocked=False`、或 `after <= 最大层数`（前一幕已解锁）才在路线上。
- `CWarManager.GetMaxLayer` 返回路线的最后一层（实际层号）；`CLevelCtrlElement.GetTransferInfo`（Boss 关之后去"层号 + 1"的准备关，`levelctrl.py:444-453`）在下一层不在路线上时改去路线上的下一层
  （`_act._w_transfer`，日志 `GFDIAG act skip from= to= skipped=`）；已经是路线最后一层就照原样（之后由 `CheckFinishWar` 结束，与原版在最后一层时相同）。每局第一次算路线记 `GFDIAG act route max= layers= acts=`。
- 无尽（最大层数 999999）与最终层模式（`IsFinalLayer`：`m_MaxLayer` 已由游戏按实际层号设成"当前层 + 1"，`mobject.py:896-905`）不改，走游戏自己的。
- 结算 / 存档沿用原规则（下一节）：存档层一律丢掉 mod 内容、按 mod 幕名显示，不顶替原版层号；`InitMaxLayer` 读的 `MaxRoundInfo` 因此始终是原版编号，路线按它算。

**核实（P0-7）**：以前的包装无条件把最大层数加上 mod 幕总数。按 `InitMaxLayer` / `CLevelCtrlElement.GetMaxLayer` / `CheckFinishWar` / `GetTransferInfo` 抄成的假战场（`runtime/tests/fakegame/cl_warmgr/levelctrl.py`，5 层）
走一局（`test_act.py` 的 `play`）：`after="end"`（排在原版第 5 层之后）时，最大层数 3 的局走了原版 1–4 幕（**锁着的第 4 幕被打开**）、mod 幕到不了；最大层数 4 的局走了原版 1–5（**第 5 层这个特殊玩法被当成普通的一层**）、mod 幕到不了；
`after=4` 时最大层数 3 的局同样打开第 4 幕。`after` 落在玩家已解锁范围内（0 / 1 / 3）时没问题。现在的对照（O = 原版幕，A = mod 幕；`test_act_route_by_max_layer`）：

| `after` | `require_unlocked` | 最大层数 3 | 最大层数 4 |
|---|---|---|---|
| 0 | True | A O1 O2 O3 | A O1 O2 O3 O4 |
| 1 | True | O1 A O2 O3 | O1 A O2 O3 O4 |
| 3 | True | O1 O2 O3 A | O1 O2 O3 A O4 |
| 4 | True | O1 O2 O3 | O1 O2 O3 O4 A |
| `"end"` | （不看） | O1 O2 O3 A（跳过 O4、O5） | O1 O2 O3 O4 A（跳过 O5） |
| 4 | False | O1 O2 O3 A（跳过 O4） | O1 O2 O3 O4 A |

**没核实的（要实机看）**：Boss 房的传送门 NPC 按原版层配置——第 3 幕 Boss 房的 1031（`NpcSetTransferDir(PASS, {3: 1}, 4)`，最大层数 ≥ 4 时设成"通关"）与 1046（"继续"，可见条件 `NpcCheckUnlock4Layer`
= `GetMaxLayer() >= 4` 且 `NPCCheckLayerBoss` 按**实际层号** == 3，`cl_resmgr/npcconfig.py:48-50,86-89`、`npcaction.py:1253-1265,1464-1469,1501-1514`），第 4 幕 Boss 房的 1047（设成"通关"，`npcconfig.py:91-92`）。
处理传送交互的 `MSG_WARMGR_INTERACTTRANSFER` 不在反编译源码里，"通关"方向在 `CheckFinishWar` 为假时是不是直接结算没法离线确认。因此：路线在原版第 3 幕之后继续（`"end"`、`after=3/4` 的 mod 幕）时 Boss 房会有"通关 / 继续"两个口（同原版最大层数 4 的第 3 幕），
走"继续"进的是改过的 `m_CurTransfer`（路线上的下一层）；原版第 4 幕之后接 mod 幕时，1047 的"通关"是不是唯一出口、能不能进 mod 幕要实机确认；mod 幕排在原版第 3 幕之前时 1046 的"实际层号 == 3"不再成立（以前就如此）。
实机判据：`runtime.log` 有 `GFDIAG act route max=3 layers=[…]`，从第 3 幕 Boss 关走"继续"后有 `GFDIAG act skip from=3 to=…`、随后进的是 mod 幕的准备关（客户端 `幕别名：实际第 N 层（mod 幕 …）`）；最大层数 3 的玩家不应出现原版第 4 幕的场景。

## 按层号判断的位置与处理

| 位置 | 处理 |
|---|---|
| `m_LevelCtrlConf` 的层号键 | 重排：原版幕顺延，新幕占一个层号（`finalize_acts`） |
| `CLevelCtrlElement.m_ChooseItem[…][(层, 关序)]`（`mainlevelnode.py:349-376`） | 顺延幕的键平移；mod 幕查不到时回退 `GetBaseLayer` = like |
| `CMonsterSuperElement.m_SuperConfig[…][层]`（精英数量上限，`monsterspelement.py:186`） | 键平移；mod 幕经 `GetBaseLayer` 取 like（该处用 `GetBaseLayer`，`:176`） |
| `CMonsterRelicElement.m_Config['LevelDropLimit']`、`CConquerElement` 的 `PlusLevel / EndlessLevel / LevelMonster`、`CRegroupRelicElement['ExtLotteryNpc']`、`CBackpackElement['ExtraS7ShopNpc']`、`CDiceElement['ExtraDiceShop']` | 键里的层号平移；mod 幕没有条目（不触发这些赛季特例） |
| 层配置自己的 `BaseGrade` / `MonsterAttAdjust` / `EliteAttAdjust` / `LayerChoose` / `NpcInfo` / `ItemChoose` | 随层配置一起搬；新幕按 like 构造 |
| `g_RoundMonsterConfig[周目][幕]`、`g_EliteMonsterInLayer`（刷怪池、精英池） | **不动**：按关 id 第 2 位 / `GetBaseLayer` 取，不按实际层号 |
| `GetMaxLayer`（最大层数）、`GetBaseLayer`、`CLevelCtrlElement.GetTransferInfo`（Boss 关之后去哪一层） | 包装，见上与"每局的路线" |
| `cl_formula.py:805-977`、`cl_newformula` 里用 `m_LayerNum` 线性系数的公式（金币 / 掉落数量等） | **不处理**：顺延幕与 mod 幕的层号比原版大，数值略高（与 `insert_before` 对关序的限制同类） |
| `warreport` / `bigdataanalyse` 的层统计、`s8element.py:407`、`s9element.py:186`（`min(层, MAX_LAYER + 1)`） | 只是统计 / 封顶，不处理 |
| 赛季 / 轮回的其它按层表（`wm3001` 里 `m_Config` 内以层号为键的 `DiceRewardConfig`、`DropDiceConfig`、`TempPointRange`、`MonsterUseRelicCnt`、`PlayerChooseCnt`、`DropCrystalTotalPointWeight`、`KillLayerBossUnlockConEquipAreaSize` 等） | **不处理**：这些表的键在 1–4（`min(层, MAX_LAYER)` 封顶），顺延幕 / mod 幕超出时按第 4 层取，轮回玩法里幕的遗物数量 / 骰子奖励会与原版对应幕有差异 |
| 其它模式（`wm3002…wm3030`） | 不处理 |

## 存档、解锁与成就

存档里层号出现的地方（SC）：存档点 `SaveLevelInfo`（`saveelement.py:488-498`，`LayerNum`）、结束战报里的 `Layer` / `LayerLv` / `CurLv`（`warresultcon.py:395-416`、`:1521`，进"最高通关层 `MaxRoundInfo`"、各幕通关次数、近期战绩）、
`InitMaxLayer` 读 `MaxRoundInfo` 决定下一局最大层数（`mobject.py:838`）。
- **存档点**：写入前把层号换回原版（顺延的原版幕：层号 − 幕数；`DealRecordReport` 包装）；**正在 mod 幕里不写存档点**（不论这一关是 mod 关还是原版关，上一个存档点保留），
  之后同一局只带 `Hero` / `Drop` 的部分更新（`UPDATE_RECORD_HERO / DROP`，`saveelement.py:456,485,567,644`）也不写，直到下一个写进去的完整存档点。读档（`CLevelCtrlElement.Load` 包装）把原版层号换成这一局的。卸掉 mod 后旧存档只含原版层号，不会崩。
- **结束战报**（`WarEndReport` 包装）：原版幕的 `Layer` / `LayerLv` 换回原版层号。mod 幕在原版里没有编号，不写成任何原版幕的位置（以前记成"前一幕的 Boss 位"，已删）：
  `Report` 的 `Layer` / `Level` 是必填（`ParserReport` `warresultcon.py:280-282`、`CheckInvalidWar` `:249`、赛季解锁 `season/mobject.py:1176-1178,2766` 直接取），删字段会抛 KeyError，
  所以改写成每一局都到过的起点 `(1, 0)`（`LayerLv` 同）：过关层数算 0（`UpGradeRound` 不加进度）、按层解锁不触发、`CheckInvalidWar` 当作无效局。近期战绩那一条整条不写（见 `hero_tables.md` 存档表）。
  所以打通 mod 追加的幕**不会**算成"通关第 N 幕"，也不会提前解锁第 4 层 / 周目进度；代价是结束在 mod 幕里的那一局不计它之前原版幕的通关进度（整局通关 `SETTLE_FINISHWAR` 的周目提升照常）。
  通关判定本身（`CheckFinishWar`）在逻辑层按实际最大层数走，通关结算的 `Type` 照原样上报。
- 已玩关卡 / 最远到达（`RecordHistoryLevel` / `UpdateVisit`，`warresultcon.py:307-331,383-416`）：mod 幕里打的关（含原版关）不记——游戏会按 `GetBaseLayer` 把它记在 like 幕的位置上。
- 成就 / 图鉴 / 解锁进度按层统计的地方（`SC/achievement`、`unlockprogresscon` 的 `KMI`）没有按层号取值的写入点；mod 怪物的击杀在按 DataSID 记账前跳过（见 `monster_tables.md`）。

## 客户端（2026-11-28，已实现；未进游戏验证）

**取层号的地方**（`client_*.py` 反汇编扫描 `WarCache` 静态字段里的 `LevelInfo` 之后读 `+0x20 / +0x24 / +0x28`，约 90 个函数，清单见下）。`WarLevelInfo` 的三个层字段：`CurLayer`（+0x20）、`CurResLayer`（+0x24）、`CurTotalLayer`（+0x28）；进关包（`s2cwarop.GS2CMapSceneEnter`）里的 `CurLayer` / `CurBaseLayer` 读进它们（反汇编里 `CurLayer` 与 `CurResLayer` 来自同一个源，`CurBaseLayer` 具体进哪个字段没能确定，所以别名按"哪个字段等于实际层号就换哪个"处理）。绝大多数读取是**"按层选资源"**，没有一处按层号查"这一幕的关数"：

| 类别（函数举例） | 读的字段 | 层号缺行 / 不对时 | 处理 |
|---|---|---|---|
| 加载界面：`LoadingSetPrefab.SetCurBG`（→ `GetLoadingBGPath` 选 `lay_N` / `lay_N_BOSS_*`）、`SceneProNew_logic.LoadScene`、`LoadingPanelNew_logic.GetProgress/IsInMainScene`、旧 `ScenePro_logic` | CurLayer | 取到错的幕的背景 / 取不到（字典键缺则无背景） | 别名（顺延幕 = 原幕背景；mod 幕 = like 幕背景） |
| 进关横幅：`PCScenePerformanceManager.AddInStageTitle`（→ `ThreeDObjData.GetPrefabInfo(.., 幕)` → `levelnotifydata_3001[幕]`，`Fight[关序]` 缺项就不出横幅） | CurLayer、CurLevel | 缺行 = 不显示；层号错 = 显示别的幕的"第 X-Y 关" | 别名（顺延幕显示原样）；**mod 幕：`GetPrefabInfo` 返回空（拿掉原版横幅），改出自绘文字横幅"幕名 · 第 k 关"**（`ActClient.cs`，渐入 0.4 / 停留 2.2 / 渐出 0.8 秒，屏幕上方居中） |
| BGM / 战斗音效：`SoundEffectManager.CheckWarlevelInfo` / `CheckSpecialMonster2DSound`（→ `LevelInfoData.GetLayerMusicEffect(战场, 层)`）、`ResetBattleState`、`OCMonsterSound.*StepRTPC` | CurLayer、CurLevel | 缺行 = 无音乐状态切换 | 别名 |
| 场景渲染按层变体：`OctopusLayerCtrl`、`WeaponLayerCtrl`（光照探针）、`MaterialModifyCtrl`、`MatAlphaCtrl`、`SkinMeshMaterialModify`、`ParticleSystemModify`、`RendererPropCtrl`、`CameraSetting` | CurLayer | 光照 / 材质变体取错 | 别名 |
| 资源变体：`MainManager.ServerSendLoadScene`、`OCMonster.BornView/startDissolve/endDissolve`、`Weapon1516_view`、`WeaponMatCtr`、`S6Tool.HandleChallengeStr` | CurResLayer | 变体取错 | 别名 |
| 技能 / 特效按层变体：`CArgBase.GetNowLayer/SpecialChoose`、`CActionBase.AddHitEffect`、`SkillFunction.GetMonsterSkillView`、`OCServerMoveNS.*MoveTrack`、`ServerMoveOptimize.SetGroundPos` | CurLayer、CurTotalLayer | 取不到则用默认 | 别名 |
| 流程判断：`WarCache.CheckLayer / IsLayer / IsResLayer / EnterNextLayer / CheckEnterEndless / WarFinishView / LevelNodeLoadStart`、`WP_Minimap_logic.SetLevelName/SetEndlessInfo`、`SaveGameManager.IsRecordInReadyRoom`、`PCWP_WarPanelEsc_Logic.IsRestRoom/OnExit` | CurLayer、CurTotalLayer | 与原版第几幕的判断一致才不出岔子 | 别名（mod 幕等同 like 幕、顺延幕等同原幕，客户端流程判断与没装 mod 时一样） |
| 统计 / 杂项：`FPSBigData`、`FlawManager`、`OneBeacon`、`TraceGunMono`、`OwlQManager`、`PeakMonitor`、`S7_ModuleDrop_Desc`、`SuitInfoManager` 等 | 各字段 | 不影响显示 | 别名（顺带） |

**别名在数据入口做**：`SeverLoadSceneManager.startLoad(info)` 前缀（`ActClient.Alias`，仅主线 `warno == 3001`、且回报里有自定义幕时）：把 `info.levelInfo` 的 `CurLayer / CurResLayer / CurTotalLayer` 中等于实际层号的换成 `ActLayers.Alias(实际层号)`（mod 幕 → `like`，被顺延的原版幕 → 原层号）。之后所有读取处自然取原版层号，不逐处补丁。真实层号按对象指针另存（`ActClient.RealLayerOf`），自绘进度条 / 文字横幅用它。包里 `CurBaseLayer` 本来就是 like / 原版层号，已是原版编号的字段不会被再换一次。
**回报**：运行时 `_act.report()` → `report.json` 的 `act_layers`：`{layer_count, layers: {实际层号: {mod, id, name, like, orig, after}}}`（顺延的原版幕只有 `mod=false, orig=原层号`）；加载器读入 `ActLayers`。

**幕名与加载界面**：原版加载界面没有"第几幕 / 共几幕"，只有关名（按 `LevelID` 取 `levelconfigdata`）与提示文字，所以不加幕号。mod 幕在自绘进度条上方用小字显示幕名（`name` 的当前语言 → English → SimpleCN → 幕标识）。幕名只进这里与文字横幅；游戏自己的"关名"文本仍由各关的 `level(..., name=)` 决定。
**自绘进度条**：有自定义幕或关序插入的局（`LevelBar.Mode=auto`）整局用自绘条；小关数来自服务端 `MaxLevelCnt - 1`（所以任意关数的 mod 幕都对）；mod 幕不查关序插入回报（插入回报按原版层号键）。

**没处理 / 已知差异**
- 结算：结束战报包 `netwarreward_GS2CRewardFinishWar` 里的 `CurLayer`（战报的 `Layer`，存档层写成 (1, 0)）**客户端界面不读**（IDA：`WarCache.ReportData` 上只有 `LevelID` 被结算页读取），所以存档层写 (1, 0) 不会让结算显示"第 1 幕"；显示按下面"结算界面"处理。打通 mod 追加的最后一幕时，客户端按 like 幕的流程判断"是否通关 / 是否进下一幕"（`WarCache.EnterNextLayer/WarFinishView`）可能与逻辑层的通关判定不一致，需游戏内确认。
- 第 3、4 幕以外 mod 幕的"关名 / 小地图名称"取自各关的 `levelconfigdata` 行，没有别名。
- 其它模式（`warno != 3001`）不做别名。
- `levelnotifydata_3001` 的 `FightNew`（新模型变体）与 `GetIsNewLayer` 用别名后的层号，顺延幕与原版一致；mod 幕不出原版横幅，无影响。

## 结算界面显示 mod 幕名（用户决定：按 mod 定义的幕名称结算）

**写进存档 / 战报的仍是 (1, 0)（`_savefilter._end_report_layers`），只改显示。** 客户端不需要逻辑层另给标记：本局最后一个 `WarLevelInfo` 的真实层号（`ActClient` 在 `startLoad` 时记下）就是"结束位置"，是 mod 幕就替换。
依据（IDA，`GameAssembly.dll`；入口在 `modkit/loader/SettleView.cs`）：结算面板 `UIScript.WarEndPanel_logic`（预制体 `res/uisteam/panel_prefabs/warend/pc_panel_warend`，包 data1331）里和幕 / 关有关的显示只有两处，都不读战报的 `Layer / LayerLv`：

| 显示 | 函数 / 地址 | 数据来源 | 结束在 mod 幕时 |
|---|---|---|---|
| 页一"最终关卡"标签 `Finalgroud_name`（右上） | `WarEndPanel_logic.ShowPageOne`（0x180BC54F0） | `levelconfigdata[战报.LevelID].Name`，格式 `{名}[{周目名}]`（`LevelID` = 战报 `CurLv`，不是层号） | 改成 `幕名 · 第 k 关`（k = mod 幕内关序，Boss 写 Boss；中文语言用"第 k 关"，其它语言 `Stage k`），原文字末尾的 `[周目]` 后缀保留 |
| 进度条 `panel_schedule`（脚本 `ScenePro_logic`；结算时用 `point_schedule2`，含各幕 Boss 图标） | `ScenePro_logic.LoadScene`（0x180B9F170）、`GetWarRoot`（0x180B9EE70） | `WarCache.LevelInfo.CurLayer / CurLevel` 与 `levelchoosedata_3001` 各层关数累加（已被幕别名换成 like 层） | 原版条按 like 幕的整局进度画，落点没意义：屏蔽（`CanvasGroup` alpha 0），改画本幕自己的进度条（`LevelBarModel`，小关数 = 服务端 `MaxLevelCnt - 1`，当前 = `CurLevel`）+ 条上方的幕名小字 |

结算页没有"到达第 N 幕"的文字（页一的 `CommonnotifyData` 文本只有 1319 解锁周目、9450 / 9452 无尽、7054 / 7055 回合）；近期战绩里 mod 幕的局整条不写（`_savefilter.py`），没有显示。
结束在原版幕（含顺延后的原版幕）时两处都不动（`Schedule` 里若对象之前被我们屏蔽过会恢复）。幕名取 `act(name=)` 的当前语言 → English → SimpleCN → 幕标识（与进关横幅同一来源 `ActLayers`）。
诊断：`GFDIAG act-settle label layer=… act=… level=k/max type=… source=act_layers.name replaced="原文字" with="新文字"`、`GFDIAG act-settle schedule layer=… original-hidden=… 节点…`（`sprites-missing=` 列出取不到的精灵）、`label=missing`（找不到标签）；`act-settle` 截图在 `shot` 开启时自动留。
实机判据：结束在 mod 幕——结算页右上标签是"幕名 · 第 k 关"、进度条是自绘的（有幕名小字）；结束在原版幕——与未装 mod 时一致（日志没有 `act-settle` 行）。

## 运行时

与关序插入相同：两阶段（先校验再写表）、写表有事务、出错整轮还原；`begin_round` 先撤销幕的重排再撤销其它；表被游戏重建后每局创建前重新 `apply`。回报新增键 `acts`、`inspect_acts`（层号、like、after、require_unlocked、关序数、最大层数 3 / 4 时的路线 `routes`）。

## after=0（排在最前）

- 开局的准备关是实际第 1 层的 `HallInfo`（`InitLevelNode`，`levelctrl.py:166-168`），即 mod 幕的 `hall`。开局流程（出生、初始武器、引导判断）读的是大厅关本身与 `CheckFirstHall`（`m_LayerNum == min(m_LevelCtrlConf) and m_LevelNum == 0`，`levelctrl.py:760`），
  不依赖"第 1 层的大厅必须是 1100001"；但 mod 幕换一个别的大厅关时，大厅里的 NPC / 引导以那个关的线路为准。示例沿用 1100001，开局与原版相同。
- 存档：开局就在 mod 幕里时"在 mod 幕不写存档点"没有可丢的旧存档点，`DealRecordReport` 直接丢弃，不出错；换算后的原版幕层号照常。
- 结束战报：与其它位置的 mod 幕相同，记成起点 `(1, 0)`（第 1 幕的准备关，每一局都满足，不触发任何通关 / 最高层 / 解锁）。
- 回报 `act_layers` / `report()`：实际第 1 层是 mod 幕（`like` 仍是原版层号），原版第 1 幕是实际第 2 层，`orig` 记原版层号。
- 与 `insert_before` 并存：`insert_before` 按原版层号先登记再随层顺延，互不影响（有测试）。
- `like` 与 `after=0` 无关：新幕仍按 `like` 取配置；`grade_offset=0` 时与 like 幕同强度。
