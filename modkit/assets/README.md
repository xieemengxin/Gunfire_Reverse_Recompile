# gfassets：离线资源索引与武器资源导出

只读取游戏的 AssetBundle 文件，不修改游戏、不写网络盘。依赖：Python 3.9+、UnityPy（开发时用 1.25.4，自带 lz4、Pillow）。

## 用法

```
python3 modkit/assets/gfassets.py index  [--bundles 目录] [--only 子串] [--workers 16]
python3 modkit/assets/gfassets.py export weapon <外形号> [-o 模型目录]
python3 modkit/assets/gfassets.py export monster <模型号> [-o 模型目录]
modkit/sdk/gfmod export weapon <外形号> -o <模型目录>      # 作者用的入口，同一个导出
modkit/sdk/gfmod export monster <模型号> -o <模型目录>
python3 -m pytest modkit/assets/tests
PYTHONPATH=modkit/assets python3 -m gfassets.pbr convert|inspect <构建描述.json> [--shader character|tempcharacter] [--normal-green opengl|directx]
PYTHONPATH=modkit/assets python3 -m gfassets.matpreview <资源包> <预制体名> -o <图.png> [--entry '<包条目 JSON>'] [--vanilla <原版预制体路径>|none]
```

- `gfassets/pbr.py`：构建期把常见来源的 PBR 贴图（金属度 / 粗糙度 / 光滑度 / 高光 / AO / 自发光 / ORM / MRA / MaskMap / Unity `_MetallicGlossMap` / 法线）
  转成游戏角色 shader 的槽（打包贴图 `_OcclusionMap`：R 金属、G 遮蔽、B 自发光遮罩、A 光滑），就地改写构建描述（技能手 `_build.json`、身体规格 `body.json`）。
  来源命名在 `sdk/gfmod_sdk/data/material_rules.json` 的 `pbr_sources`，通道在 `packed_map`。来源表与转换规则：`skills/gfmod-hero/reference/replace_model.md`「2.1 材质」。
- `gfassets/matpreview.py`：按游戏前向 pass 的公式在近似的大厅 / 局内光照下软件渲染资源包里的预制体，和原版 101 并排；`gfmod build --preview-materials` 调它。近似程度写在模块说明里。

代码结构：`gfassets/export_core.py` 是通用的导出器（`Exporter` 基类：预制体层级、网格 glb、贴图、材质、动画、`model.json`）；`export_weapon.py` / `export_monster.py` 是它的子类，
只给出各自的资源目录、哪些预制体要导、有没有图标、要不要识别定位点。`gfassets/glb.py` 是只依赖标准库的 glb 读写与坐标系转换（SDK 的 `gfmod_sdk/mesh.py` 复用它）；`gfassets/meshdata.py` 负责从 UnityPy 的 Mesh 取数据与网格键分配。`tests/test_mesh_roundtrip.py` 是依赖真实游戏文件的回环测试（导出 1002 -> glb -> gfmesh -> 与 UnityPy 原始数据比较；本机有 Blender 时再做一次无界面导入导出冒烟）。

- `index`：扫描资源包，写 `modkit/dev/build/assets/index.json`。增量、可中断续跑（每 300 个包落盘一次；大小/mtime 未变的包跳过）。全量约 4 分钟（零售版 3535 个包，16 线程；网络盘延迟是瓶颈，所以用线程池）。
- `--only 子串`：只保留 container 路径含子串的包的详情，其余记为“跳过桩”（下次不带 `--only` 或换条件会重读）。注意：要知道某包的 container 就必须读它的头部，所以 `--only` 并不比全量快多少，主要用来得到更小的索引。
- `export monster <模型号>`：模型号是 `modeldata` 里 `ModelFile` 所在目录的编号（如 2101 -> `Res/Characters/Monsters/Common/2101/2101`）。在索引里找 `res/characters/monsters/<类别>/<编号>/<编号>`
  （类别 common / elite / boss 等；多个类别都有会报错），导出目录里名字等于编号或以 `<编号>_` 开头的全部预制体（2101：`2101` 本体、`2101_model` 图鉴、`2101_Ragdoll`、`2101_Slay_Ragdoll`、`2101_Unbalance_Ragdoll`；
  同目录里别的模型号的预制体如 `2117` 不导）。产出与武器同结构的模型目录，区别：没有 `icon.png`（`model.json` 的 `icon` 为 null）、不识别定位点（没有 `locators`）。
  作者在 `@monster(..., model="<目录>")` 里声明；`model.json` 的 `motion` 是原版模型号（打包时要求 2001–7999；不写就是从零的模型，见下「model.json 的 bundle」），声明了 `model` 的怪物自己的模型号是 `sid + 10000`。
  网格的键规则同武器：2101 的蒙皮身体 `monster_body_2002_11` 同时被主 / 图鉴 / 两种 ragdoll 预制体用到（一个键），`_Ragdoll` 里的碎块是各自的静态网格（`名字@2101_Ragdoll`）。
- `export weapon`：先要有索引。`-o` 就是模型目录本身（默认 `modkit/dev/build/assets/export/weapon_<外形号>`）；`gfmod export weapon` 要求目标目录不存在或为空，导入 gfassets 失败（缺 UnityPy）时给出中文提示。需要的包会被整包拷到 `modkit/dev/build/assets/cache/`（已存在且大小一致则复用）再处理。1002 约 28 MB，首次拷贝约 40 秒，之后 1~2 秒。

## 资源包格式

每个 `data<N>` = 50 字节前缀 + 标准 UnityFS（Unity 2018.4.36f1，LZ4HC 分块，块目录紧跟头部）。前 9 字节恒为 `7c 6d 79 72 27 7a 73 78 3f`，偏移 50 起是 `UnityFS`；前缀不符会抛 `BundleFormatError`。`assetbundles` 是主清单（AssetBundleManifest），同样带前缀。

container 路径有三种写法并存：`res/characters/weapons/1002/1002`（Res 下：全小写、无 `assets/`、无扩展名）、`assets/arts/artres/...xxx.fbx`（带 `assets/` 和扩展名）、少量 `Assets/...`（大写）。索引键统一为：小写、去 `assets/` 前缀、去扩展名（`paths.normalize_path`）。同键不同扩展名的资源（如 .fbx 的多个子对象）共用一个键，键冲突只在跨包时记入 `collisions`。

## 索引：依赖怎么来

每个包的 `deps` 取自包内 AssetBundle 对象的 `m_Dependencies`（包名列表）。核对过：它与包内序列化文件的 externals（CAB 引用）解析出的包一致，而主清单 `assetbundles` 的依赖与之在约 1700 个包上不同（多或少，疑似清单与实际包不同批构建），所以不采用主清单。导出时按 PPtr 的 externals（CAB 名 → 包，用索引里每包的 `cabs`）解析，这是运行时真正的解析途径。

索引读取是轻量的：只读头部 + 块目录 + 前若干数据块，解出序列化文件元数据和 AssetBundle 对象（通常每包只读几十到几百 KB）。落在很后面（>64 块）或非 LZ4 的包回退整包读取（零售版有 28 个，均为 7~50 MB 的大包）。

`index.json` 含：`bundles`（包名 -> size/mtime_ns/container/deps/cabs/mode）、`path_to_bundle`、`dir_to_bundles`（目录 -> 包，对应游戏“按目录小写找包”）、`collisions`。

## 导出目录结构（模型目录）

`gfmod export weapon <外形号> -o <目录>` 把原版武器的外观导出成一个“模型目录”，作者改里面的图片，再用 `@weapon(..., model="<目录>")` 声明。

```
<目录>/
  model.json          模型目录的描述（见下）
  textures/*.png      材质用到的贴图（文件名取贴图名；同名不同内容追加 __<哈希前8位>）
  meshes/<网格键>.glb  网格（glTF 二进制，可在 Blender 里打开编辑；带骨骼与蒙皮权重）
  icon.png            武器图标
  reference/          参考资料，不参与打包
    manifest.json  materials.json  animations.json  meshes/*.obj  prefabs/<根节点名>.json  animations/*.anim
```

### model.json（format 1）

```json
{
  "format": 1,
  "motion": 1002,
  "icon": "icon.png",
  "materials": {"1002": {"textures": {"_MainTex": "textures/weapon_1002_c.png"}}},
  "textures": {"textures/weapon_1002_c.png": {"srgb": true, "origin": "<导出时该文件的 sha1>"},
               "icon.png": {"srgb": true, "origin": "<sha1>"}},
  "meshes": {"weapon_1002": "meshes/weapon_1002.glb", "weapon_1002@1002_Show": "meshes/weapon_1002@1002_Show.glb"},
  "mesh_origins": {"meshes/weapon_1002.glb": "<导出时该文件的 sha1>", "meshes/weapon_1002@1002_Show.glb": "<sha1>"}
}
```

- `motion`：动作、骨架、持握沿用哪个原版外形号（1001–1999）。新武器自己的外形号是它的 `sid`。
- `materials`：材质名 -> `textures`（贴图槽即 shader 属性名 -> 模型目录内的 PNG 相对路径）。导出时取全部材质，只列有贴图的槽。
- `textures`：每个文件的元信息。`srgb` 取自 Texture2D 的 `m_ColorSpace`（1 为 sRGB，0 为线性）；取不到时 `_MainTex`/`_EmissionMap` 槽用到的贴图视为 sRGB，其余线性，并在 `reference/manifest.json` 的 `problems` 记一条。`origin` 是导出时文件内容（PNG 字节）的 sha1。
- `meshes`：网格键 -> 模型目录内的 glb 路径。键就是模板预制体里网格的名字，打包后加载器替换模板里同名网格。同名不同内容的网格（1002 有两个都叫 `weapon_1002`：蒙皮的那个和 `1002_Show` 预制体用的静态的那个）用键区分：蒙皮的 / 主要的那个键是 `<网格名>`，另一个是 `<网格名>@<所在预制体名>`（如 `weapon_1002@1002_Show`）；每个键对应哪些预制体的哪个渲染器节点，见 `reference/manifest.json` 的 `mesh_keys`。
- `mesh_origins`：glb 路径 -> 导出时文件内容的 sha1。打包时内容 sha1 与它相同表示“没改”，该网格不进入 mod；没有 `mesh_origins` 条目的 glb 一律视为已改。
- 打包规则：文件内容的 sha1 与 `origin` 相同表示“没改”，该槽 / 图标不进入 mod，加载时保持模板原样；`textures` 条目缺省或没有 `origin` 时，视为已改（`srgb` 缺省为 true）。`materials` / 槽 / `icon` 可以删掉不打算改的条目，没列出的一律保持原样。
- `locators`：定位点（枪口等）的换算关系，见下面“定位点”一节。
- `reference/` 内的文件、没被保留的文件不会被复制进产物。
- 保留下来的网格由 `gfmod build` 转成 `.gfmesh`（路径 = glb 路径换扩展名，`.glb` 不进产物），`client.json` 的 `model.meshes` 为 `{键: "assets/.../x.gfmesh"}`。格式见 `modkit/docs/gfmesh_format.md`。

### model.json 的 bundle（自带的 Unity 资源包）

整个预制体或动画用自己打的资源包（Unity 2018.4.36f1，目标 Windows）时写 `bundle`：

```json
"bundle": {
  "file": "g.bundle",
  "prefabs": {"1002": "my_gun_fpp", "1002_TPP": "my_gun_tpp"},
  "animations": {"1002_Fire": "my_fire"},
  "shader": "Lightweight Render Pipeline/M1/TempCharacter",
  "materials": {"glow": "Lightweight Render Pipeline/M1/Character"},
  "outline_width": {"1002": 0.004},
  "material_props": {"*": {"_Glossiness": 0.4}, "glow": {"keywords": {"_EMISSION": true}}},
  "effect_textures": "game",
  "normalize": {"shield_off": true, "pbr_defaults": true, "light_probes": "off"}
}
```

- `prefabs`：{模板预制体名: 资源包里的预制体名}，整个替换模板的预制体（从零的怪物模型是 {角色: 资源包里的预制体名}，见下）；`animations`：{模板里实际播放的片段名: 资源包里的片段名}。两者至少一个。
- 材质（只作用于 `prefabs` 里的预制体，加载器 `ModMaterials`，规则与英雄同一份，见 `modkit/docs/hero_from_scratch.md` 第 7 节「材质声明」）：
  - `shader` / `materials`：目标游戏 shader（包的 / 按材质名），名字必须在游戏 shader 表里（`sdk/gfmod_sdk/data/game_shaders.json`）。不写时 shader 可用的材质保留，
    坏掉的（工程里的替身没进包、引用断开）换成**模板预制体的主 shader**（武器 1002 是 `M1/TempCharacter`、怪物 2101 是 `M1/Character`）。
    不再按材质上的名字 `Shader.Find`：替身丢弃后名字读不到，找到的是错误 shader，会显示成粉红。
  - `outline_width`：数或 {模板预制体名: 数}（世界米，0 = 不画描边）；不写不动材质上的值（原版武器 0.005、怪物 0.005 / 0.015）。
    同一个包里别的预制体取值不同时，加载器给该预制体的副本克隆材质，共享材质不改。
  - `material_props`、`effect_textures`、`normalize`：同英雄（`normalize.lighting` 对武器 / 怪物缺省 `keep`，写 `vanilla` 才取英雄那一档）。属性名按目标 shader 的属性表核对；没写 `shader` 时按两种模板 shader（`M1/Character`、`M1/TempCharacter`）的并集。
  - 角色 shader 只采样打包贴图 `_OcclusionMap`（R 金属、G 遮蔽、B 自发光遮罩、A 光滑）：打包前用 `gfassets.pbr convert` 转；渲染器关光照探针（同原版）；
    光照法线取切线（M1/Character）/ 顶点色（TempCharacter），网格的这个通道不像法线时加载器写平滑法线（网格要可读）。
- **从零的怪物模型**（`model.json` 不写 `motion`，加载器 0.9.0）：`bundle.prefabs` 的键是**角色名** `body`（本体，必填）/ `gallery` / `dead`（死亡方式 1 / 2 必填）/ `slay` / `unbalance`，
  不借任何原版模板：加载器按 mod 自己模型号的路径直接交出这些预制体，modeldata 行与逻辑层体型由 `body`（六项必填）/ `client`（`die_type / delay_die / delay_destroy` 必填）生成；
  `materials` / `textures` / `meshes` / `mesh_origins` / `nodes` / `locators` / `bundle.animations`、`client.ragdoll / disappear_effect_pos` 不适用（构建失败）；材质声明的键也是角色名。
  产物里写成 `bundle.roles`。规格在 `sdk/gfmod_sdk/monstermodel.py`，写法与必填项见 `modkit/docs/monster_modeling.md` 第 1 节。
- **怪物的本体预制体**（写了 `motion` 的键 = `motion` 号；从零的是 `body` 角色）：`gfmod build` 读包核对怪物约定（`gfassets/monstercheck.py`：根上 `Animator` / `AnimCtrl` / `HitedShakeCtrl`、`MonsterHp`、层 11 的命中碰撞体、tag 在游戏 TagManager 内，缺了构建失败；
  `MaterialCtrl`、`CenterPoint`、`aimat`、`move`、Animator 参数名等只提示），并读出 controller 的 Trigger 参数与各状态的层给 `monster_anim` 核对。约定见 `modkit/docs/monster_modeling.md`。
  tag / 层的名字表取 `modkit/unity/GFModAssets/ProjectSettings/TagManager.asset`（游戏的 tag / 层表）。读预制体复用 `herocheck_body.read_prefab`。
- 怪物的 `model.json` 另有可选的 `body`（自己模型号的体型：`physx / navmesh / jump / thump / dodge / fixed_top_height`，逻辑层与客户端同一份）与 `client`（自己 modeldata 行：
  `die_type / delay_die / delay_destroy / model_metal / disappear_effect_pos / ragdoll`），没写的照抄 `motion`（从零的模型没有可照抄的，必填项见上）；键与值域见 `sdk/gfmod_sdk/monstermodel.py`，用法见 `monster_modeling.md` 第 7 节。
- 加载：`Load` 交出处理好的副本；`CreateGameObject` / `CreateObjectAsync` 直接实例化副本，`CreateObjectAsyncRight` 把副本放进 `gameObjectPool[原路径]`，
  `LoadAsync` 同步交出副本（这些入口原先按改写后的路径实例化原版模板，资源包预制体会静默变回原版）。缺 shader 的副本标成待修，下次取用时重试。
- 日志：`GFDIAG mat owner=weapon:<外形号> role=<模板预制体名> shaders=[…] fixed= kept= missing= moved= keywords= render= effects= shield_off= props= outline= cloned= no_maintex=
  light_probes_off= profile=[…] normalized=[…] converted=[…]`；
  细节 `GFDIAG mat shader-missing / shader-load / shader-props / mat-note …`。

### 网格 glb

- 内容：位置、法线、切线（有则）、UV0/UV1（有则）、顶点色（有则，浮点）、每个子网格一个 primitive（共用同一份顶点属性）、蒙皮（JOINTS_0/WEIGHTS_0、skin、inverseBindMatrices）。没有蒙皮的网格是普通网格节点。
- 坐标系：Unity 左手系 -> glTF 右手系，沿 X 镜像（位置/法线/切线 x 取反，切线 w 取反，三角形 (a,b,c)->(c,b,a)，UV 的 v -> 1-v，节点平移 x 取反，四元数 (x,y,z,w)->(x,-y,-z,w)，矩阵 S·M·S）。打包时用同一组对合变换转回。
- 节点层级：骨骼节点名取该网格在第一人称预制体（名字等于外形号；没有则任一用到它的预制体）里 SkinnedMeshRenderer 的 bones 对应节点名，按预制体的父子关系与局部变换建节点，包含全部骨骼及其到预制体根的祖先链（比“到公共祖先”多几层：这样 `节点世界矩阵 × inverseBindMatrix` 对所有骨骼等于渲染器世界矩阵，Blender 里骨架与蒙皮位置一致；导出测试里有校验）。骨骼名对应 gfmesh 里的骨骼名，加载时按名字对应模板的骨骼，所以不要改骨骼名。
- 在 Blender 里：导入这个 glb、改网格、导出 glb（勾选法线；切线/顶点色/UV 按需）。Blender 会按法线/UV 接缝拆顶点、重排骨骼顺序、把网格空间转成 Z 向上再转回，这些不影响蒙皮结果：打包器取 glb 里的 inverseBindMatrices，骨骼局部空间里的顶点位置不变（冒烟测试验证：1002 经 Blender 无界面导入再导出后，骨骼局部顶点集合与三角形完全一致）。不要改骨骼的朝向/父子关系。

### 定位点（枪口等）

模板预制体里有些小节点（枪口 `muzzle`，枪口火焰从这里出）不属于网格也不是骨骼，网格改了形状后它们要跟着挪。导出时把它们放进网格的 glb，作者在 Blender 里拖就行，打包时由工具换算成每个预制体里该节点的新局部坐标，写进 `client.json` 的 `model.nodes`（加载器按 `nodes` 在动画之后写回）。

**作者怎么用**：在 Blender 里导入 `meshes/weapon_1002.glb`，会看到一个名为 `locator_muzzle` 的空物体（Empty），就在枪口处。改完网格后把它拖到新枪口位置（只移动位置，别改名、别删、别加父级），再导出 glb（保持原文件名与目录）。`gfmod build` 发现它相对导出时的位置动了，就给每个用到这张网格的预制体里的 `muzzle` 生成 `nodes`。没动、或 glb 整个没改，什么都不生成。想自己指定某个节点时，在 `model.json` 的 `nodes` 里显式写同一路径的 `position`，显式的优先。

**识别规则**（导出时）：对每张网格，在每个用到它的预制体里，取含根骨骼（静态网格取渲染器节点）的那个预制体根的直接子节点之下（该节点本身就是直接子节点时取整个预制体）的节点，排除骨骼、任何渲染器、名字以 `Bip` 或 `hero_` 开头的节点及它们的子孙、以及它们的祖先（`Home`、`1002_Skin` 这类纯容器），再只留顶层的（`muzzle` 的子节点 `FireLight` 跟着走）。1002 上得到第一人称主手/副手的 `1002/1002_Right|Left/Home/muzzle` 和第三人称 `1002_TPP/Pos/muzzle`；同名的归为同一个逻辑定位点。

**换算**：网格空间 -> 目标节点父节点局部空间的矩阵 `M = (父节点世界)^-1 × 根骨骼世界 × bindpose[根骨骼]`（静态网格：`(父节点世界)^-1 × 渲染器节点世界`），世界姿态取参考姿态：目标所在预制体里带 Animator 时，取其 controller 第 0 层默认状态（1002 第一人称是 `stand`/`LeftHold`）的 clip 在 t=0 的姿态（override controller 按覆盖对照取原版 clip 的替换者：`(1002_Pose)--1002_Pose`、`(1002_L_Pose)--1002_L_Pose`），否则用预制体里的静态变换。定位点在网格空间的位置 = `M^-1 × 节点局部位置`，各目标算出的位置应基本重合（导出时取均值作 `origin`；相差超过 1e-3 记入 `problems`，各目标的值与相差记在 `reference/manifest.json` 的 `locators`）。

```json
"locators": {
  "muzzle": {
    "mesh": "weapon_1002",
    "origin": [x, y, z],
    "targets": [
      {"node": "1002/1002_Right/Home/muzzle", "local": [x, y, z], "matrix": [9 个数]},
      {"node": "1002/1002_Left/Home/muzzle", "local": [...], "matrix": [...]},
      {"node": "1002_TPP/Pos/muzzle", "local": [...], "matrix": [...]}
    ]
  }
}
```

- `mesh`：网格键（`meshes` 里的键）；`origin`：导出时定位点的网格空间位置（Unity 坐标系，与 `.gfmesh` 顶点同一空间）；`local`：目标节点导出时的局部位置；`matrix`：行主序 3x3，网格空间位移 -> 该节点父节点局部空间位移。
- 打包：读 glb 里的 `locator_<名字>` 节点，换回网格空间位置 `p`，`delta = p - origin`，`|delta| < 1e-5` 视为没动；否则每个目标 `nodes[node].position = local + matrix × delta`。glb 的 sha1 等于 `mesh_origins`（没改）或 glb 里没有该节点时视为没动，不报错。结构/数值类型不对报 `DeclarationError`。
- glb 里的写法：`locator_<名字>` 是场景根下的空节点（无网格），位置 = 在“蒙皮后顶点所在世界”里的位置。蒙皮网格的顶点世界位置是 `(关节世界 × inverseBindMatrix) × 顶点`，取第 0 个关节算出矩阵 C，节点位置 = C × 网格空间位置（再做 Unity -> glTF 的 x 取反）。读回时用 `C^-1 × 节点世界位置`，所以 Blender 导出时给场景/网格加的整体旋转（Z 向上）会同时作用在顶点和定位点上，结果不变。静态网格 C 为单位阵。Blender 往返后节点名 `locator_muzzle` 保持不变。

### reference/ 内容

- `manifest.json`：用到的包、声明的依赖、两个目录（`res/characters/weapons/<id>`、`arts/artres/characters/weapons/<id>`）下的全部资源、预制体入口与层级缩略、贴图/网格/材质/controller/clip 清单、`problems`。其中贴图与图标的 `file` 相对模型目录，网格与预制体的 `file` 相对 `reference/`。
- `prefabs/<根节点名>.json`：完整层级。节点：name/path/active/layer/tag/local(position, rotation[xyzw], scale)/components/children。组件：MeshFilter(mesh)、MeshRenderer(materials)、SkinnedMeshRenderer(mesh, materials, bones 路径, root_bone)、Animator(controller, avatar)、MonoBehaviour(script.class/namespace/assembly + data_size)、其它只记类型。`data_size` 是对象头之后序列化数据的字节数，不解析字段。
- `meshes/*.obj`：UnityPy 导出（只作参考）；同名不同内容追加 `__<哈希前8位>`。清单里有顶点数、子网格数、bindpose 数、蒙皮骨骼路径，以及对应的网格键 `key` 与 glb 路径 `glb`。`manifest.json` 的 `mesh_keys` 记每个网格键的 glb、是否蒙皮、顶点/三角形数、骨骼名，以及用到它的 `usages`（预制体、渲染器节点路径、组件类型）。
- `materials.json`：shader 名（取 Shader 解析形式的 `m_Name`，如 `Lightweight Render Pipeline/M1/Character`；解析不到记 path_id 与外部文件）、贴图槽（属性 -> 贴图名；`texture_files` 为属性 -> 模型目录内文件）含 scale/offset、floats、colors、关键字。
- `animations.json`：AnimatorController（clip 列表、层与状态名）、AnimatorOverrideController（基 controller 与 clip 覆盖对照）、AnimationClip（名字、长度、legacy、采样率，以及导出的 `.anim` 文件名 `file`、绑定数 `bindings`、覆盖的路径 `paths`、各类曲线条数 `kinds`；反查不到路径的绑定列在 `unresolved_paths`，没能写进 `.anim` 的列在 `not_exported`）。
- `animations/<clip 名>.anim`：原版动画的**曲线数据**，Unity 2018.4 的 AnimationClip YAML（Generic、非 legacy），可直接拖进 Unity 工程，在它上面改。

### 在原版动画上做自己的动画

1. 把要改的 `.anim` 复制进 Unity 工程（见 `modkit/unity/README.md`），在 Animation 窗口里改，或像 `GFModProto3Gen.cs` 那样用脚本读入、复制全部曲线、只改想改的几条。
2. **曲线路径相对 Avatar 根（`Home`）**，不含 `Home` 自身，也不含 Animator 所在节点：枪根骨骼是 `1102_Bone007`，不是 `Home/1102_Bone007`。导出的 `.anim` 已经是这个写法；自己新加曲线时照着 `paths` 列表写。写错的曲线绑不到骨骼，不会报错，只是不生效。
3. **替换的 clip 必须覆盖原 clip 的全部曲线。** 原版开火 clip 给 80 个节点的位置/旋转/缩放共 240 条绑定都打了关键帧；替换它的 clip 没打到的节点，在该状态下会回到预制体默认姿态（枪和手臂会跳走）。所以从原 clip 复制出发，只改要改的那几条。
4. 打出的包用解码器自检：`gfassets.animclip.load_clips(包路径)` 读回各 clip，`compare_clips(原版, 新版)` 比较绑定集合与逐帧采样。

曲线解码在 `gfassets/animclip.py`：streamed（三次多项式系数，按时间帧）/ dense（等间隔采样）/ constant（常量）三段合并成每条绑定的关键帧（时间、值、入/出切线，阶梯用无穷切线）。路径只存了 crc32 哈希，用 Avatar 的 `m_TOS` 与预制体层级里的节点路径反查。

已知限制：
- 极个别绑定的节点不在导出的预制体/Avatar 里（例如 `(1002_Reload)--1002_Reload+` 里有两个节点，各是一条不变的常量姿态曲线），哈希反查不到，没法写成 `.anim`（Unity 的 `.anim` 只存路径字符串）。它们记在 `unresolved_paths`；这两个节点在导出的预制体里本来就不存在，不影响表现。
- 非 Transform 的曲线（如 `GetAmmo`/`OutOfAmmo` 里的属性曲线）只在属性名能反查到时才写出，否则记入 `not_exported`。PPtr 曲线不导出。
- dense 段按线性插值还原。
- `icon.png`（模型目录根下）：取自 `res/atlas/weaponicon/weaponicon` 所在包里名为 `<外形号>` 的 Sprite（图集是逐图打包的，每个子图有自己的 Texture2D；输出为 UnityPy 按 Sprite 渲染的结果，可能是裁掉透明边的尺寸）。

## 已知限制

- 第一人称预制体里的手臂 SkinnedMeshRenderer（`hero_fpp_*`）网格和材质引用为空，应是运行时由代码赋值，导出里没有手臂模型。
- 只导出预制体直接引用到的网格/材质/贴图；脚本字段里引用的资源（MonoBehaviour 序列化数据）没有解析，因此看不到脚本引用的特效、音频等。
- AnimationClip 的长度取自 `m_MuscleClip.m_StopTime`，legacy 剪辑可能为 0 或不准。
- 网格 glb 的子网格一律按三角形列表导出（条带/四边形拓扑由 UnityPy 展开成三角形）。网格读不出顶点数据时在 `problems` 里记一条并且不导出 glb。
- 外观（Prefab Variant / 嵌套预制体）未做特殊处理；预制体层级只沿 Transform 树展开。
- 不要用 UnityPy 的 `env.container`：它对外部引用会在当前工作目录里满盘搜索（在仓库根目录下一次要 40 秒），本工具自己读 AssetBundle 对象的 `m_Container`。
- 未处理 LZMA 压缩的包、块目录在文件末尾的包（零售版没有）；会回退到整包读取。
