# 在一幕的指定位置插入关序

`level(..., layer=1, insert_before=k)`：在第 `layer` 幕原第 `k` 关之前插入一个只含这一关的新关序（与 `slot=` 互斥）。
依据来自 `decompiled_data1_full/clientlogic`（下称 CL）与 `decompiled_data3_full/scriptclient`（下称 SC），2026-11-28。

## 结构

一幕的配置 `wm3001.CLevelCtrlElement.m_LevelCtrlConf[层]`（`CL/cl_wardata/wm3001.py:661-`）的键：`CtrlSize`（战斗关数）、`HallInfo`（关序 0，准备室）、
`CtrlInfo[1..CtrlSize]`（每个关序一个候选池）、`BossInfo`（关序 `CtrlSize+1`）、`NpcInfo`、`LayerChoose`、`BaseGrade`、`MonsterAttAdjust`、`EliteAttAdjust`、`ItemChoose`。
`LevelNum` 0 = 准备室，`1..CtrlSize` = 战斗关，`CtrlSize+1` = Boss（`levelctrl.py:721-735` `GetLevelInfo`）。插入 = 原关序 k.. 后移一位、`CtrlSize+1`。

## 按关序判断的位置与处理

**随 `CtrlSize` / `CtrlInfo` 自动正确**（只要把 `CtrlSize` 加上、`CtrlInfo` 重排）：
`GetTransferInfo`（`levelctrl.py:430-480`，`LevelNum == CtrlSize` 选 Boss、`== CtrlSize+1` 进下一幕、其余取 `CtrlInfo[LevelNum+1]`）、`NextLevel` / `InitLevelNode`（`:145-180`）、
`GetLevelInfo`（`:721`）、`CheckFinishWar` / `CheckLayerEndLevel` / `GetMaxLevel` / `GetFightMaxLevel` / `GetLevelLayerAndLevelNum`（`:740-820`，按 `CtrlSize`、遍历 `CtrlInfo`）、
`RoundLevelFilter`（`:708`）、`ChooseHideLevel`（`:270-290`，取 `CtrlInfo[LevelNum]['HideLevelStore']`）、`levelspawnaction.CheckSpawn`（`levelline/levelspawnaction.py:92`，取 `CtrlInfo[LevelNum]['NormalFilter']`）、
最后一关的特判（`mobject.py:2706`、`diceelement.py:663`、`monsterrelicelement.py:1287-1300`、`weaponstoreelement.py:341`、`snowmountainelement.py:75-79`，都用 `GetFightMaxLevel()` / `CtrlSize`）。
跨幕判断 `LevelNum == CtrlSize + 1`（`levelctrl.py:446`）同理。

**以关序为键的配置表，插入时一并平移**（`_insert.py`；平移规则：原关序 `s` → `s + (k <= s 的插入个数)`，插入的关序取它挤到后面的那一关（原第 `k` 关）的值）：

| 表 | 键 | 依据 | 插入关序的值 |
|---|---|---|---|
| `m_LevelCtrlConf[层]['CtrlInfo']` | 关序 | `levelctrl.py:463` | 一个只含 mod 关的新池（其余字段取原第 `k` 关的池） |
| `…['BaseGrade'][周目][FIGHT/HIDE]` | 关序 | `CLayerRandomChoose.GetMonsterBaseGrade`（`levelctrl.py:1071-1081`） | 原第 `k` 关的值 |
| `…['MonsterAttAdjust']` / `['EliteAttAdjust'][周目][FIGHT/HIDE]` | 关序 | `cl_monster/monsterattradjust.py:42-51` | 原第 `k` 关的值 |
| `…['LayerChoose'][回合][类型]` 的第 5、6 项 `{关序: 权重}`、`{关序: 上限}` | 关序 | `OnLayerStart`（`levelctrl.py:970-990`）：每类内容（隐藏关 / 挑战 / 事件 NPC / 商店 / 工匠 ……）在各关序上的随机分布 | **0**：插入的关序不额外出现隐藏关、挑战、NPC；其余关序的分布不变 |
| `CLevelCtrlElement.m_ChooseItem[…][(层, 关序)]` | (层, 关序) | `mainlevelnode.py:349-376`、`cl_playway/mobject.py:444-465`（本关的武器 / 遗物选择） | 原第 `k` 关的值 |
| `CMonsterSuperElement.m_SuperConfig[…][层]['LevelConfig'][关序]` | 关序 | `monsterspelement.py:186-187`（精英 / 强化怪数量上限） | 原第 `k` 关的值 |
| `CMonsterRelicElement.m_Config['LevelDropLimit']` | (层, 关序) | `monsterrelicelement.py:1245` | 原第 `k` 关的值 |
| `CConquerElement.m_Config['PlusLevel']` / `['EndlessLevel']` / `['LevelMonster']` | (层, 关序) / (版本, 层, 关序) | `conquer/conquerchallengemgr.py:83、746、843` | `LevelMonster` 取原第 `k` 关的，另两个没有 |
| `CRegroupRelicElement.m_Config['ExtLotteryNpc']` | [(层, 关序)] | `regrouprelicelement.py:167` | 没有 |
| `CBackpackElement.m_Config['ExtraS7ShopNpc']`、`CDiceElement.m_Config['ExtraDiceShop']` | {层: {关序}} | `backpackelement.py:161`、`diceelement.py:400` | 没有 |
| `CLevelCtrlElement.m_LayerAndLevelMap` | (层, 关序) → (层, 关序) | `levelctrl.py:892` `GetLayerAndLevelMap`：游戏自带的"实际位置 → 配置位置"映射，被 `cl_newformula.py:204、217、6440`、`CWarData.GetWeaponGrade`（`cl_wardata/__init__.py:167`）、`diceelement.py:685`、`s8element.py:511` 用 | 填成"新关序 → 原关序"（含插入的关序 → 原第 `k` 关），这些按位置查配置的地方不用逐个改 |

`slot=` 的关卡仍按**原版关序编号**登记（先登记再平移），所以同一个 mod 里 `insert_before=1` 与 `slot=2` 并存时，`slot=2` 指的是原第 2 关，平移后它的池在第 3 个关序。

多个插入：同一幕按 `(k, 声明顺序)` 排序，依次生成新关序；`k` 一律指**原版**的关序（`insert_before=1` 与 `insert_before=2` 并存 → 新、原 1、新、原 2）；`k` 相同的按声明顺序紧挨着排在原第 `k` 关之前。多个 mod 的声明顺序就是 mod 加载顺序（依赖在前、同级按 id）。
`k` 必须在 `1..CtrlSize`（不能插在 Boss 之后；插在 Boss 之前请写 `k = CtrlSize` 之后——暂不支持）。

**没法完全平移的项与玩家可见差异**

1. **写死 / 按位置的公式**：`cl_formula.py:805、820、892、925、947、977` 把 `m_LevelNum` 当线性系数（金币 / 部分掉落数量等），插入之后后面每一关的 `LevelNum` 比原版大 1，对应数值略高（不是怪物强度——怪物成长走 `BaseGrade` 与 `m_LayerAndLevelMap`）。`ev_passive.py:1797`、`evcon/__init__.py:1897`（"第几关触发"的被动条件，参数来自被动数据）、`newbietutorialelement.py:276`（新手引导的关序限制）、`mobject.py:2691`（赛季挑战：第 1 幕第 1 关的特例）认的是**绝对关序**：插在第 1 关之前时，这些"第 1 关"的效果落在插入的那一关上，而不是原第 1 关。
2. **赛季 / 轮回之外的模式**（`wm3002…wm3030`）有各自的关序配置，本功能只处理主线 `wm3001`（`3001`）。
3. **客户端显示**（2026-11-28 查清，未在游戏里验证）：包 64 `GS2CMapSceneEnter` 的 `MaxLevel`（= 小关数 + Boss）/ `CurLevel` 写进客户端 `WarCache.LevelInfo`（`MaxLevelCnt`/`CurLevel`/`CurLayer`），插入后已是新编号。
   - **加载界面进度条**（进关 / 切幕时）：`UIScript.SceneProNew_logic`，预制体 `res/uipc/loading/new/lay_N`（包 data1667）里的 `SceneProNew/point_schedule/bar/point/<0..n-1>`，**节点写死在预制体里**（第 1 幕 6 个 = 准备关 + 4 小关 + Boss，第 2、3 幕 5 个，第 4 幕 4 个）。`Awake` 按子节点名（`int.Parse`）与位置算每个节点的进度（0 号 = 0，最后一个 = 1，中间 = x/总宽）；`LoadScene` 用 `CurLevel`（超出就取最后一个）取进度并点亮 `i <= CurLevel` 的节点。所以 `CurLevel` 已对，只是节点少 1 个。
   - **可见图标的真实结构（离线从预制体与精灵图确认，图在 `modkit/dev/build/research_ui/`）**：进度条的圆点/图标**画在背景图里**。`point_schedule` 自己的 `Image` 用 `bar_bg_loading_shenhe*`（第 1 幕 `shenhe0`，925x59：准备关图标 + 4 个小关图标 + Boss 图标，中间是连线），`point/<n>` 只是叠在上面的"亮起"覆盖层（`icon_begin` / `icon_normal2` 着青色，`point_light` 是当前关的高亮 `icon_normal_loading1` / `icon_boss_current1`；默认全部关闭，到了才点亮）。填充条 `bar` 是 `Filled` 图（`bar_loading_shenhe1`），滑块 `Slider`（`fillRect=bar`）。所以只补节点对象，画面上不会多出第 5 个小关——背景里灰色图标仍是 4 个（实测日志：节点已补到 7 个但画面不变）。背景图按预制体不同：`shenhe0`（第 1 幕，Boss 画在图里）、`shenhe1`（第 1 幕 Boss 关加载，不画 Boss，Boss 只靠节点覆盖层）、`shenhe2_0`、`shenhe3`、`shenhe3_0`、`shenhe4`（后三幕与赛季变体）；图标在图里的位置与节点 x 相差约 342 像素（点位容器坐标系的偏移）。
   - **做法：屏蔽原版，用自绘的**（2026-11-28 改；之前"重画背景图 + 补节点"的做法依赖原贴图与节点细节，已删除）。入口 `LevelBarView.Refresh`（`loader/LevelBarView.cs`），在 `SceneProNew_logic.LoadScene` 之后调用（对象池复用的界面每次显示都会走到）：
     1. 屏蔽：给原版 `point_schedule` 挂 `CanvasGroup` 并把 alpha 设 0（不销毁、不改激活，原脚本照常运行、取组件不会报空）。
     2. 自绘：在同一个 `SceneProNew` 下、拷贝 `point_schedule` 的版面（同一块区域）、排在最后（盖在背景之上）建 `gfmod_levelbar`：连线（纯色矩形，已走过的变青色）+ 各节点图标（游戏自己的 `icon_begin` / `icon_normal2` / `icon_boss0`，未到灰色、已过青色，当前关再叠 `icon_*1` 高亮光圈）+ mod 关用橙色并加小菱形角标。精灵优先取原面板节点上 `Image` 的引用，取不到再按"图集路径/名字"从游戏图集取（`icon_normal` 在 PanelWarend，其余在 PanelLoading；不按名字在已加载 Sprite 里找：`icon_begin` 两个图集重名，见 mod_ui.md §4），再取不到退成纯色方块（日志写缺哪个）。
     3. 数据模型 `LevelBarModel.cs`（纯逻辑，离线测试）：节点 = 准备关 → N 个小关 → Boss；N = `WarCache.LevelInfo.MaxLevelCnt - 1`（服务端实际关数），当前位置 = `CurLevel`；`level_inserts` 与服务端关数一致时用其 `inserted` 标记 mod 关；节点等距、总宽取原 `point_schedule` 的宽，间距小于 96 像素时图标按比例缩小（下限 0.35）。绘制用的 UGUI 小工具在 `UiKit.cs`（建 Rect/Image/Text、拷贝版面、按名取 Sprite/字体），以后其它自绘 UI 复用。
     4. 显示规则沿用原版 `LoadScene` 的条件（反汇编）：幕号 <= 0 不显示；非"结算中"时新旧任一关是隐藏关（`LevelType==3`）不显示。
     5. 启用方式：BepInEx 配置 `LevelBar.Mode`：`auto`（缺省，仅当本局有插入关序或自定义幕 `custom_layers` 时用自绘）/ `always`（总是自绘，便于与原版对照）/ `off`（总是原版）。
   - **原版"进第一小关时不显示"的原因（推测，待日志确认）**：`LoadScene` 开头有三道门——`warRoot`（`Awake` 里按 `GameSceneManager` 某个静态值 `== 0xbc3`(3011) 时不取 `point_schedule`，对象池里的实例 `Awake` 只跑一次，之后永远是空）为空就整个返回；`LevelInfo.CurLayer <= 0` 隐藏；非结算时新旧关任一是隐藏关隐藏。没能证明哪一道在起作用。已加诊断：日志 `进度面板[加载刷新] 原脚本 warRoot=…` 会直接写出 `warRoot` 是否为空、`结算中`、新旧 `LevelType`、幕号。自绘进度条不依赖 `warRoot`，只依赖上面第 4 条的显示规则。
   - **其它候选界面**（未逐个确认）：`UIScript.ScenePro_logic`（旧版加载进度，`point_schedule2/3/4` 与 `point_schedule2_<n>`；当前 `PC_Panel_LoadingNew` 用的是 `SceneProNew_logic`）；`WP_Minimap_logic`、`WarEndPanel_logic`、`Team_Map_logic` 等未查是否画关序。
   - **截图诊断**：`BepInEx/gfmod/shot` 存在时（内容可选，每隔多少秒截一张，缺省 2 秒）把画面周期性存到 `BepInEx/gfmod/shots/<时间戳>.png`，只留最近 40 张；进度面板刷新后 0.5 秒强制截一张（文件名带 `_loading` / `_levelbar`，日志 `截图 shots/…`）。同时日志里记一次该面板运行时的子树（节点名、是否激活、位置、`Image` 的 sprite 名与颜色），行首 `进度面板[加载] 实例 … 子树：`。
   - **进关"第 X-Y 关"横幅**：`levelnotifydata_3001`（`ThreeDObjData.m_LevelNotify`，`GetPrefabInfo(.., 幕)` 返回的 `Fight[关序]` = mapeffect 号，缺项就不显示横幅）。后置补上新关序缺的项：优先取 `Boss号-(6-k)` 且其图确为"第 幕 第 k 关"，否则沿用前一关。第 1、2 幕有第 5 关的图；第 3、4 幕没有，会重复前一关的图。
   - **战斗内进度牌** `WarLevelInfo_logic`（子节点 `point_1..point_N`，各含 `normal`/`over`，`now` 标记按 `iFinish+1` 摆位；循环到 `MaxLevelCnt`，缺的节点被跳过）：没能在资源里找到它的预制体，只做了"缺的 point_i 复制前一个并外推位置"，需游戏里确认。
   - 诊断：启用 mod 且有插入时，日志出现 `进度面板[加载]` / `进度面板[加载刷新]` / `进度面板[战斗内]` / `进关横幅` 各行（面板名、节点、幕、当前关、服务端关数、是否调整）。定位不准时在 `BepInEx/gfmod/trace_res` 写 `loading/new`、`leveltips` 复现一次进关，看资源请求路径。
4. **关 id 里的关序**：`1101xxx / 1102xxx / 1103xxx / 1105xxx` 里的百位 / 千位只是命名惯例——全部逻辑层源码里关 id 只被取第 2 位（幕号，`levelctrl.py:737`）和百位（游戏类型，`:806`），没有按它取关序的代码。

## 存档

存档点 `SaveLevelInfo`（`saveelement.py:488-498`）写 `{LevelID, LayerNum, LevelNum}` 加 `LevelCtrl.Save()`（`levelctrl.py:98-103`：各类 `{关序: 数量}`，键 `layerhide`、`layerele`、`layerchallenge`、`layershop` 等）。
读档时 `InitLevelNode`（`levelctrl.py:145-156`）直接用存档里的 `LevelNum` 调 `GetLevelInfo` / `CreateMainLevel`。如果插了关序的局写进去的是平移后的关序，卸掉 mod 后读档，`LevelNum`（如 5）会被当成 Boss 位（`== CtrlSize+1`），类型与 `LevelID` 对不上，关卡创建出错。
**处理**：写入存档点之前（`warrecordcon.DealRecordReport` 的包装）把 `LevelNum` 与各类数量字典的键换回**原版关序**；插入的关序在原版里没有位置（`_insert.level_to_orig` 返回 `None`）：
数量字典里去掉它，存档点本身落在插入的关序上时**不写这个存档点**（上一个存档点保留，之后同一局的部分更新也不写），不记成它沿用的原第 `k` 关；
mod 关的 `LevelID` 同样不写（存档点在 mod 关上就不写，见 `level_tables.md`）。读档时（`levelctrl.CLevelCtrlElement.Load` 的包装）再按当前这一局的平移换回去。
取配置 / 客户端显示用的"照抄哪个原关序"（回报里的 `to_orig`、`m_LayerAndLevelMap`）是 `_insert.slot_template`，与存档无关。
所以存档里永远是原版编号：装着 mod 存、不装读，读到的是原版里对应的位置；不装存、装着读，也能读回。结算 / 战绩里的 `Level`（第几关）只是显示用的数字，不用它取表（`warreport.py:623、924`、`warresultcon.py`），不处理。
组队存档（`teamsaveelement.py:176`）写同样的字段，本次没有包装（联机本来要求双方 mod 一致）。

## 运行时

- `apply`：先把按 `slot` 的池都改好，再在 `finalize_inserts`（终结器）里对每个有插入的幕做一次整体重排；所有写表都在事务里，出错整轮还原。
- `begin_round`：先把平移过的表和层配置换回原对象，再还原池；去掉声明后下一轮就是原版。表被游戏重建后每局创建前重新 `apply`。
