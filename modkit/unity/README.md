# GFMod Unity 工程

用 Unity 做 mod 资源包（AssetBundle）：自定义动画 clip、带游戏脚本组件的预制体、网格/材质/贴图。
工程在 `GFModAssets/`，打包入口是 `build_bundle.sh`。

## 版本要求

必须使用 **Unity 2018.4.36f1**（与游戏一致）。资源包的序列化格式随版本变化，不向前兼容，换版本打出的包游戏读不了。
默认路径 `/Applications/Unity/Hub/Editor/2018.4.36f1/Unity.app/Contents/MacOS/Unity`，可用环境变量 `UNITY_PATH` 覆盖。
打包目标固定 StandaloneWindows64。

## 游戏脚本桩（Assets/GameStubs）

游戏自己的脚本（`KeepRotationCtrl`、`LightCtrl`、`WeaponNormalCtrl` ……）在工程里以"桩"的形式存在：只有 Unity 序列化字段，
类名/命名空间/字段顺序与游戏一致，没有逻辑。预制体挂上桩组件、打进包，游戏加载后按名字解析到真实脚本，字段值保留。

- 桩是生成的：`stubs/build_dummy.sh`（需要游戏目录）-> `stubs/gen_stubs.py` -> `modkit/dev/build/stubs/out/`。
- 同步进工程：`./sync_stubs.sh`（只拷 `.cs`，保留已有 `.meta`）。桩纳入版本库，一般不用重新生成。
- 桩必须编进 `Assembly-CSharp`：放在 `Assets/` 下即可，**不要放进 asmdef**。
- 不要手改桩的字段。字段布局验证见 `stubs/verify_layout.py`（`--weapons` 按武器取包，`--dirs res/characters/monsters/common/2101` 按资源目录取包）。
- 要生成哪些类在 `stubs/gen_stubs.py` 的 `DEFAULT_ROOTS` 里登记（`sync_stubs.sh` 会删掉不在生成结果里的桩）。怪物预制体用的 `HitedShakeCtrl / HeadShakeCtrl / FlawInfo / TransformAnimationMusicCtrl /
  M1PositionConstraint / M1RotationConstraint / RandomPoint / RagdollCtrl` 已用原版 2101 的实例核对过布局（约定见 `modkit/docs/monster_modeling.md`）；FinalIK 的 `AimIK` 没有桩。
  新桩的 `.meta`（固定 GUID）是按 MonoImporter 的格式写的，GUID = md5("gfmod-stub:" + 相对路径)。
- Odin 的 `SerializedMonoBehaviour` 也是桩（`Sirenix/`）。

## 打包

```
./build_bundle.sh <Assets 下的目录> <输出目录> <包名>
./build_bundle.sh Samples/TestCube out testcube
./build_bundle.sh Samples/Proto3  out proto3
```

- 目录下每个资源（非 .cs，`Source/` 子目录除外）都进包，地址 = 相对该目录的路径去掉扩展名。**地址一律小写、无空格**（避免游戏侧大小写/空格问题）。
- 产物：`out/<包名>`（bundle）和 `out/<包名>.json`（清单：地址、类型、来源；材质列出 shader；预制体列出脚本类）。
- 失败时看 `logs/build_<包名>.log`。`out/`、`logs/` 不入库。
- 示例资源由 Editor 脚本生成（幂等）：`-executeMethod GFModSampleGen.Generate`（TestCube）、`-executeMethod GFModProto3Gen.Generate`（Proto3，
  含铁骑开火动画 `proto3_fire` / `proto3_fire_l`（在原版开火动画上改） 和带脚本的 `proto3_marker`）。

```
UNITY=/Applications/Unity/Hub/Editor/2018.4.36f1/Unity.app/Contents/MacOS/Unity
"$UNITY" -batchmode -nographics -quit -projectPath GFModAssets -executeMethod GFModProto3Gen.Generate -logFile logs/gen_proto3.log
```

## 替身 shader

`Assets/Shaders/Placeholders/` 下的 shader 与游戏里的 shader **同名**（如 `Lightweight Render Pipeline/M1/Character`），
只是让材质在编辑器里有东西可引用。它们被打进单独的包并在打包时丢弃，mod 包里只留对名字的引用；
游戏加载时由加载器按名字把材质的 shader 换成游戏自己的。所以材质请只用这些替身 shader，属性名按游戏 shader 的来。

## 动画 clip 约定

- 必须是非 legacy（Generic）的 AnimationClip。
- 曲线路径**相对 Avatar 根（`Home`）**，不含 `Home` 自身。例：铁骑枪根骨骼的路径写 `1102_Bone007`（不是 `Home/1102_Bone007`，更不是 `1002_Right/Home/1102_Bone007`）；主手 `1002_Right` 与副手 `1002_Left` 路径相同。`weapon_1002`、`Bip001` 同理。
- **替换 clip 必须覆盖原 clip 的全部曲线**：没打到的节点在该状态下会回到预制体默认姿态。所以不要从零造 clip，用 `gfassets.py export weapon <id>` 导出的 `reference/animations/<clip 名>.anim` 做起点（复制全部曲线，只改想改的）。
- 示例：`Samples/Proto3/Source/` 放两份导出的原版开火 `.anim`（该子目录不参与打包），`GFModProto3Gen.cs` 读入后复制全部 240 条绑定，只在 `1102_Bone007` 的旋转上叠加"绕局部 X 轴转一整圈"。
- 覆盖原版动画靠 clip 名对应 AnimatorOverrideController 里的片段名（如 `(1002_Fire)--1002_Fire`），映射由 mod 声明/加载器处理，不在这个工程里。

## 已知限制

- 没有逻辑：桩只保字段。脚本组件的行为全是游戏原有的。
- 桩里的对象引用字段（指向场景内其它节点）在预制体里按普通 Unity 引用保存，需在预制体内自洽。
- 没有 Unity 安装就无法打包；资源包不能在别的 Unity 版本下生成。

## 地图（GFModMapGen）

由 gfmod 的地图描述 `map.json` 生成地图的客户端部分（场景 + 预制体）并打成两个包，格式见 `modkit/docs/map_format.md`：

```
rsync -a --exclude Library --exclude Temp --exclude Logs --exclude obj modkit/unity/GFModAssets/ <Windows 机>/gfmod_unity/GFModAssets/
Unity.exe -batchmode -nographics -quit -projectPath <GFModAssets> -executeMethod GFModMapGen.Run \
    -gfmodMapJson <map.json 绝对路径> -gfmodMapId <地图号> -gfmodOut <输出目录> -logFile <日志>
```

输出 `scene.bundle`（只含场景 `<地图号>.unity`）、`assets.bundle`（预制体及依赖）、`map_client.json`。拷到地图目录的 `client/` 下即可。
场景节点布局、`ScenePrefabComponent` 的字段值、层（地面/墙/掩体 0，AirWall 24）、光照与雾的数值都照原版 1230111。`Assets/GFMapGen/` 是生成物（每次重建）。
`map.json` 里的 `meshes`（OBJ 网格碰撞）生成 `MeshFilter` + `MeshRenderer` + `MeshCollider`（OBJ 按 `gfmaps/meshio.py` 的约定读：X 取反、绕序反向）。

`map.json` 里的 `visuals` + `materials`（`.gfvm` 渲染网格与贴图，格式见 `modkit/docs/map_format.md`）生成带贴图材质的 `MeshRenderer`（挂在对应 `Area<N>` 预制体下）；贴图复制进工程、导入成压缩纹理（<= 1024、带 mipmap）。
碰撞体写 `"render": false` 则只生成碰撞体不生成占位渲染器。生成的网格 > 65000 顶点时用 32 位索引。输出的 `map_client.json` 带 `visuals`（渲染器 / 三角面 / 子网格 / 材质 / 贴图数）。

### 从场景导出（GFModMapExport）

```
Unity.exe -batchmode -nographics -quit -projectPath <GFModAssets> -executeMethod GFModMapExport.Run \
    -gfmodScene Assets/MyScene.unity -gfmodOut <输出目录> [-gfmodLike 1230111] [-gfmodName 名字] -logFile <日志>
```

菜单 `GFMod/Export Map From Open Scene` 同样。导出规则见 `modkit/docs/map_format.md`「从 Unity 场景导出」；`-executeMethod GFModMapExport.SelfTest -gfmodOut <目录> -gfmodObj <OBJ>` 是自测。

场景脚本桩 `ScenePrefabComponent`（`GameStubs/`，字段 `PrefabPath`、`AreaID`）由 `stubs/gen_stubs.py` 生成（在 `DEFAULT_ROOTS` 里）。

## 怎么打怪物资源包（单时间轴 FBX）

从仓库根执行 `modkit/unity/build_monster.sh <规格目录> <mod 的模型目录/model.json>`。构建器只生成 **body**（从零模型、死亡方式 0），不打布娃娃或图鉴附件。
先在 Blender 将静止姿势设为脚底原点，动画烘焙成**一条时间轴**的 Generic FBX；不要剥离骨骼。Unity 按帧切片，所有状态在第 0 层。技能的实际位移由游戏逻辑结算，动画可以移动骨架、不要移动 FBX 对象根。

规格目录含 `monster.json`、一个 FBX、材质引用的贴图。与发布用的 `model.json` 分开：本体地址和包名取自后者的 `bundle.prefabs.body / bundle.file`，辅助瞄准与移动胶囊取自它的 `body.physx / navmesh`，不重复填写。构建描述例：

```json
{
  "fbx":"body.fbx", "head":"Head", "centerBone":"Chest", "centerHeight":1.05, "hpHeight":2.1,
  "clips":[{"name":"Idle","role":"idle","first":0,"last":30},
           {"name":"Walk","role":"move","first":32,"last":52},
           {"name":"Hit","role":"hit","first":54,"last":60},
           {"name":"Die","role":"die","first":64,"last":90},
           {"name":"Strike","role":"skill","first":94,"last":130}],
  "hits":[{"bone":"Head","tag":"Monster_Weakness","center":[0,1.55,0],"radius":0.23,"height":0.5},
          {"bone":"Chest","tag":"Monster_UpperBody","center":[0,0.88,0],"radius":0.35,"height":0.85}],
  "materials":[{"name":"Hide","shader":"Lightweight Render Pipeline/M1/Character",
                "texture":"hide_basecolor.png","textures":[{"slot":"roughness","file":"hide_roughness.png"}]}]
}
```

- 名称与 FBX 里的骨骼、材质一一匹配；四种通用动作各一个，`skill` 可多个。帧号取导出时间轴，不是秒；`idle/move` 循环，受击与技能播完回待机、死亡停在末帧。预警、命中和后摇各自对应哪一帧由 mod 作者定。
- `center` 为 **Unity 根空间、静止姿势、米** 的坐标，胶囊沿竖轴。生成后挂到对应骨上，随动作移动。`centerHeight / hpHeight` 是胸口、头顶挂点的根空间高度。
- 贴图与 FBX 只接受规格目录中的普通数据文件名（不带路径）。从常规 PBR 起步时先运行 `PYTHONPATH=modkit/assets python3 -m gfassets.pbr convert <规格目录>/monster.json`（会改写材质描述、生成打包贴图；重新转换须用原始描述）。shader 在模型的 `bundle.shader / materials` 中要与打包时一致。
- 本机驱动只同步工程源码与列出的数据文件；每次新建一对 Windows 专用目录（`G:\gfmod_unity\monster_* / G:\gfmod_build\monster_*`），运行 `GFModMonsterBuild.Run`，成功才取回包。日志路径在输出第一行。默认主机 CFT-Win、G 盘 SMB 挂载、Unity 安装路径同英雄构建驱动，可用 `GFMOD_UNITY_HOST / GFMOD_UNITY_SMB / GFMOD_UNITY_EXE` 指定。最后用 `gfmod build` 读回真实资源包核对本体与技能状态。
