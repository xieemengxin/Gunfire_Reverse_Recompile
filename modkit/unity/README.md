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
- 不要手改桩的字段。字段布局验证见 `stubs/verify_layout.py`。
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

场景脚本桩 `ScenePrefabComponent`（`GameStubs/`，字段 `PrefabPath`、`AreaID`）由 `stubs/gen_stubs.py --roots ScenePrefabComponent` 生成。
