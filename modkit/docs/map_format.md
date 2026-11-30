# 自带地图：`map.json` 与产物格式

mod 用 `game_map(id=<地图号>, dir="<地图目录>")` 声明一张自己的地图，再用 `level(map=<地图号>, …)` 把关卡放上去（见 `examples/example_stage`）。

## 地图号

7 位整数，**8000000–8999999**（SDK `MAP_ID_RANGE`、运行时 `MAP_ID_MIN/MAX`、加载器 `MapIdMin/Max` 同值）。依据：
原版 150 个地图号首位只有 1、2、9（`extracted/levelconf`），104 个场景包 `data<N>`（N>=100000）也全在这三类里；逻辑层没有任何按地图号数位判断的代码；
网络字段 4 字节足够；客户端 `DYSceneManager.GetABName` 只对字符串 `loading`、`home` 有特例（`data100001`/`data100000`），数字名不受影响。
注意关卡 id 与地图号是两个独立编号：关 id 的百位必须是游戏类型（1=歼灭），例如 8100102。

## 地图目录

```
maps/room/
  map.json              必需：地图描述（下）
  mapinfo.json          可选：缺省按 map.json 生成（每个有可行走区域的 area 一个 eventpos / bossrewardpos，位置取该区域里能走的点）
  client/scene.bundle   必需：Unity 工具打出的场景包（只含场景）
  client/assets.bundle  必需：Unity 工具打出的资源包（预制体及其依赖）
  client/map_client.json   Unity 工具的输出清单（场景名、预制体路径、各预制体碰撞体数），供核对，不进产物
```

`map.json`（format 1）：

| 键 | 含义 |
|---|---|
| `like` | 必需。一张原版地图的地图号：客户端各表里按地图/场景名查的行克隆它的（目前是 `layerculldistancedata`） |
| `name` | 可选。str 或 `{语言: 文本}` |
| `areas` | 区域号列表，缺省 = walkable / boxes / meshes 里出现的 area + 99。场景里每个 area 对应 `MapRoot/Area<N>`，逻辑层 `Scene_Load` 的 `Areas` 取自关卡的 `arealine`（地图声明的、没有线路的区域如 99 会自动补成空占位） |
| `walkable` | `[{area, rect:[x0,z0,x1,z1], y}]`：可行走的矩形，只用于 `nav.mode = "flat"`。所有矩形的 `y` 必须相同（单层平面导航）；矩形小于 `2*0.6+0.1` 米会报错 |
| `meshes` | `[{name, file, area, kind, mode, position, rotation, scale, nav}]`：三角网格碰撞体（任意模型：斜坡、高低差、不规则几何）。`file` 是地图目录里的 OBJ（相对路径，不能出目录）；`position` / `rotation`（Unity 欧拉角）/ `scale`（数或 3 个数，必须为正）缺省为 0 / 0 / 1；`mode`、`area`、`kind`、`nav` 同盒子。需要 `nav.mode = "bake"` |
| `nav` | `{mode, areas, settings}`。`mode`：`"flat"`（缺省，上面的平面生成）或 `"bake"`（把 boxes + meshes 的碰撞几何交给游戏自带的 `RecastTool64.dll` 烘焙，可以有斜坡与高低差；此时不写 `walkable`）。`areas`：`{"99": [x0,y0,z0,x1,y1,z1]}` 给没有几何的区域（如 99）指定包围盒，缺省取全图包围盒。`settings`：覆盖烘焙参数（`agentMaxSlope` 等，见 `maps/tools/navbake/README.md`）。`keep_connected_from`：`[[x,y,z], ...]` 种子点（出生点），烘焙后只保留从这些点走得到的连通块，其余孤岛（摆件 / 屋顶 / 墙顶的可走表面）连同缓存层一起删掉（`navgraph.prune_unreachable`；种子必须落在导航多边形里，否则报错）；只用于 `bake`，进 `prebuilt` 的指纹 |
| `prebuilt` | 相对目录。里面有预先生成好的 `map.pxsc`、`map.map3dnavmesh`、`prebuilt.json`（`gfmod build-map <地图目录> <地图号> --prebuilt` 生成）。有它时 `gfmod build` 不需要 cooking / 烘焙工具，直接用这些文件（pxsc 内嵌的地图号改写成实际地图号）；`prebuilt.json` 里存着 map.json 几何部分与网格文件的指纹，作者改了几何却没重新生成会报"预构建文件已过期" |
| `visuals` | `[{name, area, file, shadows}]`：只画不碰的渲染网格。`file` 是地图目录里的 `.gfvm`（`gfmaps/visual.py`：Unity 局部坐标的顶点 / 法线 / UV + 按材质名分的子网格，坐标不做 OBJ 的 X 取反）；`area` 决定挂在哪个 `Area<N>` 预制体下；`shadows` 缺省 true（false = 不投影，地面 / 水面用）。每项生成一个 `MeshFilter` + `MeshRenderer`（光照探针 Off、接收阴影开、静态）。大场景要自己把同一区域内的网格按空间格 / 材质合并成少量大块（绘制调用数 = 各块的子网格数之和），见 `examples/example_temple/tools/build_scene.py` |
| `materials` | `{材质名: {texture, color}}`：`.gfvm` 子网格引用的材质。`texture`：地图目录里的图片（jpg / png，缩到 <= 1024 再给；Unity 里导入成压缩纹理）；`color`：RGBA（缺省白）。材质用替身 shader `Lightweight Render Pipeline/M1/Scene`，贴图同时写进 `_MainTex` 与 `_BaseMap`，加载器换成游戏的同名 shader 后按名字保留 |
| `boxes` | `[{name, area, kind, mode, center:[x,y,z], size:[x,y,z], rotation:[x,y,z]}]`：盒子碰撞体。`mode`：`BLOCK`（缺省，进 `Area<N>` 预制体，层 0）、`AIRWALL`（进 `AirWall` 预制体，层 24，不画）、`IMPENETRABLE`；`kind`：`floor/wall/cover`，只决定颜色；`rotation` 是 Unity 欧拉角（度）；`nav:false` 让它不参与导航；`render:false` 不生成占位渲染器（视觉由 `visuals` 提供；`meshes` 项同样支持） |
| `scene` | 可选。`colors:{floor,wall,cover}`、`light_color`、`light_intensity`、`ambient_sky/equator/ground`、`ambient_intensity`、`fog_color/fog_start/fog_end`。缺省取原版 1230111 的光照与雾 |
| `client` | 可选。`{scene, assets}` 改包的路径 |
| `bounds` | 可选。逻辑层安全盒的余量 `{margin, bottom_margin, top_margin, top}`，见下文「逻辑层的场景边界（安全盒）与 `bounds`」 |

顶层键只有 `gfmaps/build_map.py` 的 `MAP_KEYS` 一份（还有 `format`，以及早期允许、现在不读的 `levelinfo`）：`gfmod build` 按它拒收不认识的键，`platform_spec.json` 也从它导出；新增键只改那里。

### 网格碰撞与烘焙导航（`nav.mode = "bake"`）

- **OBJ 约定**：与 Blender / Maya 的 Y 向上右手系 OBJ 导出一致——文件里的 `(x, y, z)` 是 Unity 局部坐标 `(-x, y, z)`，三角形绕序反向（和 Unity 自己导入 OBJ 的结果一致）。`gfmaps/meshio.py` 与 Unity 工具 `GFModMapGen` 用同一约定，所以两边几何一致（`sdk/tests/test_example_map_bundles.py` 用包里网格的包围盒核对）。
- **pxsc**：每个不同的 OBJ 文件 cook 成一个 `TriangleMeshPrefab`（`gfcook`，PhysX 4.0，BVH33 / RTree，`eFORCE_32BIT_INDICES`，与原版 cooked 流逐字节同一套参数，见 `maps/tools/gfcook/README.md`），每个 `meshes` 项一个 `TriangleMeshCollider`（type 5，位置、缩放、四元数、材质 2）。`hashid` 取 cooked 流的内容哈希。
- **导航**：boxes（12 个三角形）+ meshes（按位姿缩放）按区域分组交给 `RecastTool64.dll`（`gfmaps/bake.py` → `tools/navbake`）：agent 1.8 / 0.6 / 0.5、最大坡度 45°、体素 0.1、瓦片 7.2m，与原版头部一致；AIRWALL 与 `nav:false` 的碰撞体不参与；网格原点 = 参与烘焙的几何的最小角；`areaindex` 每个区域一张表，另外每个区域（99 除外）补一张 区域+1000 的表。
  可行走面 = 法线与 +Y 夹角不超过最大坡度的面，在 agent 半径 0.6 内缩；斜坡、台阶（爬升 ≤ 0.5m）、多层都能走。**顶面 y 相差 > 0.5m 的相邻表面不连通**——高台要靠斜坡上去（示例就是这样）。
  掩体、墙顶这类"够不到的高处表面"也会被烘成独立的可行走块（连通块数在自检里以警告提示，线路里的出生点 / 刷怪点应放在主连通块里）；
  要删掉它们就在 `nav` 里写 `keep_connected_from`（见上表），只留出生点可达的那一块。烘焙偶尔多产出一个没有对应导航瓦片的缓存层（该层没有可走多边形），`bake` 模式下自动去掉，使缓存层与瓦片一一对应。
- 自检（`gfmod build-map`）：解析回来并回环、链接对称、瓦片数；线路里的出生点 / 刷怪点 / NPC 要落在导航多边形里（xz 在多边形内、高度与多边形相差 ≤ 1m）。

### 从 Unity 场景导出

`Assets/Editor/GFModMapExport.cs`（菜单 `GFMod/Export Map From Open Scene`；批处理 `-executeMethod GFModMapExport.Run -gfmodScene <.unity> -gfmodOut <目录> [-gfmodLike <原版地图号>] [-gfmodName <名字>]`）：
把场景里的碰撞体导出成 `map.json` + `meshes/*.obj`。BoxCollider → `boxes`；MeshCollider → `meshes`；Sphere / Capsule → 内置球 / 胶囊网格加缩放（近似）；层 24 → AIRWALL，其它 BLOCK；触发器忽略；
沿父节点找名为 `Area<N>` 的节点定区域（缺省 1）；名字含 floor / cover 的标对应 kind（只影响占位外观的颜色）。导出的 `map.json` 默认 `nav.mode = "bake"`，补上 `prebuilt` 与 `like` 即可 `gfmod build-map`。
`GFModMapExport.SelfTest` 在代码里搭一个带各类碰撞体的场景再导出，`maps/tests/fixtures/export_scene` 就是它在 Unity 2018.4 里的输出。

### 平面导航（`nav.mode = "flat"`，纯 Python，不需要外部工具）

导航由 boxes + walkable 生成（`gfmaps/build_map.py`）：竖直范围与 `[地面+0.5, 地面+1.8]` 相交的盒子挡路（地面盒子顶面正好在地面上，不挡）；
可行走格 = 矩形内、不在挡路盒子投影里、且离它们与矩形边缘不到 agent 半径 0.6 的格子（0.1m 格，方形腐蚀）。旋转盒子：只绕 Y 轴旋转时按有向矩形，
其它旋转按外接矩形（保守）。非 90° 的偏航盒子会产生阶梯状多边形，数量变多但正确。`gfmod build-map <地图目录> <地图号> -o <目录>` 只生成三个逻辑层文件并打印自检报告（`--prebuilt` 写预构建文件，`--game-dir` 指游戏目录）。

## 产物（`<mod>/maps/<地图号>/`）与 `client.json`

```
logic.<指纹8位>.fls   FLS 包：<id>.pxsc / .map3dnavmesh / .hidepos（包名带内容指纹：同名包会被逻辑层进程缓存）
map.json              运行时清单：id、areas、like、pack、entries、mapinfo
mapinfo.json          逻辑层 mapinfo（运行时直接提供给 load.LoadMapResource，不放进包）
scene.bundle          场景包，前面补了 50 字节前缀（游戏用 LoadFromFileAsync(路径, 0, 50) 加载场景包；原版包都带这个前缀）
assets.bundle         资源包，原样（加载器用 AssetBundle.LoadFromFile）
```

`client.json` 增加 `"maps": [{id, like, name, areas, scene, assets, prefabs}]`，没有地图的 mod 不写这一项。`prefabs` 是资源包提供的路径
（`Res/ArtMapRootPrefab/<id>/Area<N>`、`Res/MapRootPrefab/<id>/AirWall/AirWall`、`Res/SceneEffects/<id>/EffectRoot`），资源包里的地址是它们的小写。

## 打包时的检查

地图号区间与重复、两个客户端包存在且是 UnityFS、`like` 是整数；`level` 在 mod 地图上必须写 `like`（一个原版关）、房间区域必须在地图的 `areas` 里；
线路 JSON 里的 `bornpos`、`relifepos`、`monsterspawn[].SpawnPos`、`scenenpc.npc/transfer` 的坐标必须落在导航多边形里、高度与地面差不超过 1m。
生成结果自检：解析回来、导航不变量、链接对称、盒子与可行走区域不相交、连通块（多块给警告）。

## 运行时（`runtime/gfmod/_map.py`）

- 资源包表：按 `lib_load.SetResourcePath` 的做法重建原表（`{'residx.txt':'data0'}` + residx 各项，键里 `/`→`.`、`json`→`txt`）→ 加上各 mod 地图的条目（值是相对 `lib_load.g_ResourcePath` 的包路径，不带 `.fls`）
  → `C_logic.SetResourcePackage` → `ClearResourceCache('map')`。内容没变不重做；移除地图后下一轮还原；出错回滚；包住 `lib_load.SetResourcePath`，游戏再次重置表时补回。
- `load.LoadMapResource` / `LoadLevelResource` 对 mod 地图不读资源：mapinfo 来自产物，levelinfo 单元与线路来自 `level` 的登记。`LoadBaseResource` 只读全局 levelconf，不受影响。
- mod 地图上的关：`arealine` = rooms + 地图声明的空区域；`like` 必须是原版关；不写 `info=` 时 levelinfo 取 like 关记录里去掉位置类键（`TriEvt`/`WayPt`/`goalpos`）、`SpawnRule` 清空后的内容。
- 启动回报 `report.json` 的 `maps` 与 `inspect_maps`（含包路径、是否已装入表、三个文件经 `C_frscene.ReadFile` 读到的长度）。

## 客户端（加载器）

- `DYResourceManager.GetAssetBundlePath("data<地图号>")` 的返回值换成 mod 目录里的 `scene.bundle`（场景包在字典里按名缓存，名字不变所以没问题）。
- `DYResourceManager.Load` / `IsAssetExists` 对 mod 地图的预制体路径直接从 `assets.bundle` 取（`ScenePrefabComponent.CreateAsset` → `IsAssetExists` + `Utility.CreateGameObjectByPrefab_Parent` → `DYResourceManager.Load`，确认）。
  进局预载入 `WarSceneManager.PrefabAllRes` 把 `ScenePrefabComponent.PrefabPathDict`（各区域的 `AreaN` / `EffectRoot`）交给 `DYResourceManager.LoadAsyncObjectList`，它按路径找包、找不到就
  `LoseResource`（大厅"检测到资源缺失"）后从列表去掉——原版地图缺路径时就是这样，不影响进图（之后 `Load` 取到 null 跳过）。mod 地图声明的预制体在这里先放进 `gameObjectPool`，
  原版当作已载入（`ModResources.cs`；`CreateObjectAsyncRight` 同理）。其余加载入口（`LoadAsync / CreateGameObject / CreateObjectAsync`）也对这些路径直接交出预制体。
  材质的替身 shader 换成游戏的 `Lightweight Render Pipeline/M1/Scene`（找不到依次退到 Simple Lit、Unlit、Standard）。
- `DataHelper.LayerCullDistanceData.GetSceneData(场景名)`：mod 地图没有行时取 `like` 地图的。
- 其它按地图号 / 场景名查的表：`levelnotify`（按线路名取提示位置，mod 线路没有行；取用处 `ThreeDObjData.Init` 只在初始化时读表，缺行的行为需游戏内确认）、
  `mapeffectdata`（按 id 不按地图）；后处理 / 背景音在 TableData 里没有按场景名的表。

## 光照与渲染设置（对齐原版 1230111）

场景与预制体的设置逐项对照原版 1230111（及带光照贴图的 1210303）：实时 GI、烘焙 GI 的运行时部分关闭（没有光照贴图、光照探针、占用剔除数据）；
默认反射 Custom/256（不挂 cubemap）；雾线性 20–150；三色环境光；唯一的方向光阴影 Hard、分辨率 High、强度 0.5、bias 0.13、normalBias 0、近平面 0.1；
预制体里 MeshRenderer 的光照探针 Off、反射探针 Blend、投影与接收阴影开、无光照贴图；材质无关键字、不开 GPU instancing。
`m_EnvironmentLightingMode` 与 `m_UseShadowmask` 经 Unity 编辑器 API 没能改成原版值（保存场景时被重新写成 0 / true），对只含实时灯的场景没有运行时影响。
加载器在进入 mod 地图场景约 3 秒后记一组 `[场景诊断]` 日志（平均帧时间、渲染器与灯、阴影与质量设置）；放一个空文件 `BepInEx/gfmod/diag_scene` 则对任何场景都记，用来和原版地图对照。

## 逻辑层的场景边界（安全盒）与 `bounds`

逻辑层有一个看不见的轴对齐盒 = 载入的各区域 pxsc 包围盒（`Area.bounds`）的并集（`Scene_GetSize`，`cl_scene/mobject.py:197` 的 `m_BoundMax / m_BoundMin`）；`Scene_IsSafePos` 要求点与"点 + 位移"都在盒内。
出盒的后果：移动包被静默丢掉（`clientctrl.py:55`）、`C2GSMove` 起点非法 → `WalkTo(出生点)`（`net.py:90`）、被推期间出盒 → 送回出生点（`clientctrl.py:300`）、位移状态被切断导致技能 `Halt`。
盒的其它使用者：掉落点修正（`cl_cnetwar.py:148`）、传送类动作的合法性（`ac_pfative.py:2870、7694、8699`）、`IsInSceneBound`；寻路用导航网格，不看盒。放大顶部只会让更多点合法，没有副作用。

原版地图的盒贴着几何走并带余量（抽查的 3 张样本：区域包围盒高 25 / 44 / 130 米）。**自建地图的盒**由 `map.json` 的可选 `bounds` 决定（`build_map.py` 的 `MapSpec.safe_box`）：

| 键 | 含义 | 缺省 |
|---|---|---|
| `margin` | 水平方向（及未单独指定时向下）在几何包围盒外扩的米数 | 1 |
| `bottom_margin` | 向下外扩 | = `margin` |
| `top_margin` | 盒顶 = 几何最高点 + 这个值 | **30**（英雄跳跃、技能升空、被击飞的高度都在这之内；不应小于 20） |
| `top` | 盒顶的绝对高度（与 `top_margin` 二选一；不得低于几何最高点） | 无 |

水平方向保持贴近几何（防止走出地图），只放宽顶部。`bounds` 参与预构建文件的指纹，改了要重新 `gfmod build-map --prebuilt`。
