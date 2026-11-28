# GFMod 第三阶段：怪物、关卡、地图、幕

日期：2026-11-28　状态：设计（用户已定顺序：关卡地图/幕/怪物 → 英雄与天赋 → 验收英雄 → 游戏内 UI）

## 1. 事实（2026-11-28 调研，逻辑层读源码、客户端读资源与反汇编、原生数据全量解析）

**一局的结构**：幕(Layer) → 关(Level) → 房间(area) → 线路(line，每房间按权重抽一条) → 波次(group)。
- 关卡是数据：`cl_wardata.levelconf.load.g_LevelConfig[关id] = {map, arealine, topology, roundfilter}`；地图的线路在
  `g_MapConfig[map] = {'map', 'level', 'line'}`，线路是 JSON（`SpawnRule` 条件→动作、`monsterconf` 怪物摆放、`bornpos`、
  `linegoal`、`lineob` 动态障碍…）。各幕各关序的关卡池在 `cl_wardata.wm3001.CLevelCtrlElement.m_LevelCtrlConf`。
  官方热更函数 `cl_wardata.R_OperateLevel` 就是往池里加关 id。`load.Init()` 会整表重建。
- 关 id 7 位，第 2 位是幕号（`//100000%10`），`//100%10` 是游戏类型。地图号 7 位，经 4 字节字段发给客户端。
- 怪物三层：实例 `cl_wardata.w3001.CWarData.m_MonsterData[SID]`（数值、奖励）；模板
  `cl_platformdata.g_MonsterConfigModule[DataSID]`（`m_Shape`、技能、行为树、`m_AIConfig`）；技能与武器同一套 perform，
  技能选择表 `pfai`。实例 SID 5 位（10221–39992），`DataSID = SID//10`；网络里 SID 4 字节、Shape 2 字节。
- 存档会记下怪物 SID（击杀统计、图鉴）、关 id（存档点）、层数。

**客户端**：
- 地图 = 场景包 `data<地图号>`（经 `DYSceneManager.GetABName` → `GetAssetBundlePath` → `LoadFromFileAsync`，不走
  `DYResourceManager.Load`）+ 三类按地图号命名的预制体（`Res/ArtMapRootPrefab/<id>/AreaN`、`Res/MapRootPrefab/<id>/…`、
  `Res/SceneEffects/<id>/EffectRoot`），由场景里 `MapRoot/Area*`、`AirWall`、`EffectRoot` 上的 `ScenePrefabComponent` 指向。
  场景里没有出生点/刷怪点标记；只有动态障碍按数字 id 对应 `dynob-*` 下的同名节点。
- 怪物：`monsterdata_<模式>[SID].ModelID` → `modeldata[ModelID].ModelFile` → 预制体；动画由逻辑层下发参数；技能表现走
  `CSkillLoad`（与武器相同）。客户端对怪物 SID、模型号、地图号没有范围判断；怪/精英/Boss 由 `FightType` 位掩码决定。

**地图原生数据**（`mdata*.fls` 里，按 `<地图号>.<扩展名>`；解析器在 `modkit/maps/gfmaps/`，150 张图读写逐字节回环）：
- `.map3dnavmesh`：protobuf 头 + DetourTileCache 层 + Detour v7 瓦片（64 位 polyref，offmesh 结构 40 字节）。
  瓦片 7.2m、体素 0.1、agent 高 1.8 / 半径 0.6 / 爬升 0.5。`RecastTool64.dll`（只依赖系统库）导出
  `initCookNavMesh/addStaticObjData/addAreaBound/cookNavMesh`，输出即此格式。
- `.pxsc`：protobuf；盒/球/胶囊是参数，三角网格/凸包是 PhysX 4.0 cooked 流。碰撞体带 mode（BLOCK/AIRWALL/IMPENETRABLE）。
  坐标系与 Unity 完全一致。
- `.hidepos`（掩体点，可为空）、`.flynav`（飞行寻路体素，只有 33 张图有）。

## 2. 分步

**A 怪物。** `@monster(sid, base, name, model=None)`：`base` 是一个原版实例 SID；类体覆盖实例层属性，嵌套类 `Config`
覆盖模板层（技能、行为树、AI 表）。平台登记：实例表、模板模块缓存、（技能用已有的 `@attack` 机制）；客户端补
`monsterdata_<各模式>` 与 `modeldata` 行。外观沿用武器的"模型目录"思路：新怪有自己的模型号，模型取自模板怪的预制体再换
贴图/网格（`gfmod export monster <模型号>`）。SID 用游戏未占用的区间，加载时检查占用。存档过滤：mod 怪物 SID 不进击杀
统计与图鉴。

**B 现有地图上的新关卡。** `gfmod export level <关id>` 导出关卡记录与它用到的线路 JSON；作者改线路（波次、怪物摆放、
通关条件），声明 `level(id, map, rooms, layer, slot, weight)`；平台把它登记进关卡表与指定幕、关序的池子，并在
`load.Init()` 重建后恢复。存档点里的 mod 关 id 需要处理（读档时关不存在要能安全回退）。

**C 新地图。** 作者在 Unity 里搭场景与预制体（含碰撞体），工具从碰撞体生成 `.pxsc`，在 Windows 上调用 `RecastTool64.dll`
生成 `.map3dnavmesh`；加载器拦截场景包路径与预制体路径，逻辑层通过资源索引找到 mod 的原生文件。先用"最小房间"
（平地 + 四面墙，纯盒子碰撞）验证逻辑层能加载、怪物能走；网格碰撞需要 PhysX 4.0 cooking，作为后续。

**D 新幕。** 层数上限、结算、UI 多处写死，靠实验逐个定位；放在 C 之后。

## 3. 风险

- C：逻辑层如何定位地图的原生文件（资源索引 residx、`C_frscene.SetMapResPath/ReadFile`）还没在原生代码里确认；
  自造瓦片/缓存层的细节未经游戏验证；`RecastTool64` 的参数含义要靠试验。
- 存档：关 id、层数进入存档点；mod 被移除后读档的行为要专门处理。
- 联机：双方必须装同样的 mod（已有握手）；怪物/关卡的网络字段位宽足够。
