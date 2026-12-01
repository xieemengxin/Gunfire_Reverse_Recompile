<!-- 从仓库根 AGENTS.md 移来（单一来源：替换英雄模型的流程只写在这里）。路径相对仓库根。 -->
# 替换英雄模型（以示例拳师为例）

## 边界（先看）

- 替换模型**只改模型资源与模型目录**：用户自己的素材、`modkit/dev/build/` 下的产物、`assets/pugilist/` 下的可选包、本地 `model.json` 里登记可选包的条目（不提交）。
- **不改平台代码**：`modkit/loader/`、`modkit/runtime/`、`modkit/sdk/`、`modkit/unity/` 的构建入口、`modkit/assets/` 的工具。遇到看起来是平台的问题（加载失败、shader、骨架核对过不了、构建入口报错），**停下来报告现象与日志**，交给平台维护者修，不要自己绕。
- 材质的 shader 不需要在材质上做任何标记：加载器按 `model.json` 包条目的 `shader` / `materials` 换（缺省角色 shader）。`Material.GetTag` 在游戏里被裁剪了，用材质 tag 带信息的方案不可行。
  只能写游戏 shader 表（`modkit/sdk/gfmod_sdk/data/game_shaders.json`）里的名字；要自己的 shader 走注册（`modkit/docs/hero_from_scratch.md` 第 7 节「材质与 shader」），那属于平台 / 示例层面的工作，不在替换模型的范围内。

## 0. 先读这些

**模型必须按游戏骨架做**：第三人称全身、第一人称双臂各一套，骨骼绑定严格照模板；平台不接任意骨架，不做自动改绑或重定向。素材不符合 `modkit/docs/modeling_requirements.md` 的，退回给建模的人改，不在这边绕。动作可以自制（第 2、3 节的 `--anim` / `--fbx`）。

| 文件 | 内容 |
|---|---|
| `modkit/docs/modeling_requirements.md` | 给建模的人的要求：两套骨架、shader 限制、贴图、交付清单 |
| `modkit/docs/hero_from_scratch.md` 第 7–9、12 节 | 模型目录 `model.json`、技能手、第三人称与展示模型、选人界面 |
| `modkit/examples/example_brawler/tools/README_body.md` | 第三人称身体与 4 种展示模型的构建管线 |
| `modkit/examples/example_brawler/tools/README_arms.md` | 第一人称手臂（技能手）的构建管线、状态机、关键约定 |
| `modkit/examples/example_brawler/assets/pugilist/model.json` | 拳师现在用的模型目录 |
| `modkit/examples/example_brawler/logic/brawler.py` | 英雄声明（`model="assets/pugilist"`）、技能里用到的手部动作状态名 |

## 1. 要换的是两样东西

拳师（英雄号 540、职业号 540、模型号 10540）的外观由一个模型目录 `modkit/examples/example_brawler/assets/pugilist/` 提供，里面是两类资源包：

| 资源包 | 预制体（包内地址） | 游戏里在哪出现 |
|---|---|---|
| 手臂包 `pugilist_arms.bundle` | `pugilist_hand`（技能手） | 第一人称：变身后的拳套与动作；平时拿枪时的手也从这里复制网格 |
| 身体包（`pugilist_body_basic.bundle`，可选的 `body/pugilist_ybot.bundle`） | `pugilist_teammate` / `_body` / `_show` / `_show_home` / `_selecthome` | 第三人称：联机队友、组队大厅、结算、主界面、选人界面 |

两类可以分开换。只换身体不影响手臂，反之亦然。

**不要改** `brawler.py` 里的技能逻辑和 `model.json` 里 `hand.states` 的状态名：技能通过这些状态名驱动手部动作。新手臂必须提供同名的 16 个状态，可选的 `SlamDive` 可提供也可不提供（见第 3 节）。

## 2. 换第三人称身体

要求：身体网格已经绑在 Biped 模板骨架上（61 个节点，名字 / 父子关系 / 静止局部旋转照模板英雄 110，骨长按模型自己的；`modeling_requirements.md` 第 2.2 节）。
管线：构建规格（`body.json` + 网格，`tools/bodyspec.py`）→ 搬原版 110（千岁）的动作（只搬旋转）或用作者自制的动作（`--anim` / `--anim-dir`）→ Unity 生成 5 个预制体 → 打包 → `herocheck_body` 核对。

**入口现状**：把"按模板骨架绑好的 FBX"直接转成构建规格的通用入口还没有做。示例自带的两个规格来源是脚本生成的人偶（`--basic`）和 Mixamo 人偶的转换脚本（`--ybot`，`tools/bl_ybot_rebind.py`，只认 Mixamo 骨名，是示例自己出素材用的，不是给任意模型的入口）：
```
modkit/examples/example_brawler/tools/build_body.sh --ybot <模型.fbx>
```
下面几条是 `--ybot` 这条路的说明：

1. 输入可以是 `.blend`：先在 Blender 里打开，确认是一个人形网格 + 一套骨架（armature），删掉无关物体（灯光、相机、场景道具、额外的展示用对象），应用缩放，导出 FBX（只导出网格和骨架）。
2. 骨骼命名不是 Mixamo 的，二选一：
   - 在 Blender 里把骨骼改名成 Mixamo 的名字（脊柱、四肢、手指逐根对应），再导出；
   - 或者在 `bl_ybot_rebind.py` 的对应表（`MAP` / `WMAP` / `JMAP` / `AMAP` / `CHILD`，约第 86–125 行）里加一套这个骨架的名字。改脚本的话要保持对 Y Bot 的行为不变。
3. 对应关系的要点（来自现有表）：骨盆 → `Bip001 Pelvis`；三段脊柱并成 `Bip001 Spine`/`Spine1`；肩/上臂/前臂/手 → `Clavicle`/`UpperArm`/`Forearm`/`Hand`；大腿/小腿/脚/脚趾 → `Thigh`/`Calf`/`Foot`/`Toe0`；手指 1–3 节对 `Finger0..3`，小指并入无名指；没有对应的骨（扭转骨、配饰骨）的权重并到最近的父骨。
4. 模型若带不随骨架走的配件（武器、背饰、披风物理骨），要么删掉，要么把它们的顶点权重刷到最近的身体骨上。
5. 贴图：构建规格（`tools/bodyspec.py`）的材质 `texture` 是底色，另可带 `textures: [{slot, file}]` 放常规 PBR 贴图（金属度、粗糙度、AO、自发光、ORM……，
   槽名或文件名按下面「2.1 材质」的来源表认），`build_body.sh` 会先跑 `gfassets.pbr convert` 转成游戏要的打包贴图。多材质的模型要么在 Blender 里合并成一张图集，要么在规格里写多个材质。
6. 面数：身体建议控制在 3 万三角形以内（原版英雄量级），多了在 Blender 里减面。

产物：`assets/pugilist/body/pugilist_ybot.bundle`。`model.json` 里它是 `"optional": true` 的一项，存在时优先于基础版，不存在时回退到基础版；可选包**不计入 mod 指纹**，所以不用入库。如果要换一个文件名，在 `model.json` 里加一项同样结构的可选条目。

核对：
- `python3 -m gfassets.herocheck_body <包> pugilist`（构建脚本会自动跑）；
- 预览图：`modkit/dev/build/pugilist_body/renders/<版本>_stand.png`、`_poses.png`。**看图**确认站立、跑、倒地、爬、救人、结算动作没有严重扭曲，比例正常，人物朝向正确。

已知限制：站位按角色在 `gfassets.herobody.ROLE_SPECS` 里对齐；新模型身高差别大时，主界面/选人的站位可能要在那里微调。

## 2.1 材质：只给常规 PBR 贴图（或只给底色），平台自动转换

作者不需要懂游戏的 shader：照常导出底色贴图，有金属度 / 粗糙度 / AO / 自发光 / 法线贴图就一起带上，没有也行。平台分两层处理，规则只有一份
（`modkit/sdk/gfmod_sdk/data/material_rules.json`，构建期、加载器、Unity 入口、离线预览同读，测试核对）。

**游戏角色 shader 实际读什么**（`modkit/docs/character_shader_interface.md` 第 2 节「前向 pass 的颜色」）：底色 `_MainTex` × `_Color`；
一张打包贴图 `_OcclusionMap`——**R 金属度、G 遮蔽、B 自发光遮罩、A 光滑度**，关键字 `_METALLICSPECGLOSSMAP + _OCCLUSIONMAP`（原版把同一张也接在 `_MetallicGlossMap` 上）；
自发光 = 底色 × B 遮罩 × `_EmissionColor` 的 b。`_MetallicGlossMap`、`_EmissionMap` 不被采样；`M1/Character` 没有法线贴图槽（`M1/TempCharacter` 有 `_BumpMap`）。

**构建期**（`python3 -m gfassets.pbr convert <构建描述>`；`build_body.sh`、`build_arms.sh`、`build_arms_external.sh` 已自动跑，`inspect` 只列不改）：

| 来源（槽名或文件名，大小写 / 下划线不敏感） | 转成 |
|---|---|
| 底色 `_MainTex` `_BaseMap` `_BaseColor(Map)` `_Albedo(Map)` `_Diffuse(Map)` `_MainTexture` `_BaseTexture`；文件名 `basecolor` `albedo` `diffuse` `color`、末段 `_c` | `_MainTex`（sRGB） |
| 金属度 `_Metallic` `_Metalness` `_MetallicMap`；`metal`、末段 `_m` | 打包贴图 R |
| 粗糙度 `_Roughness`；`rough`、末段 `_r` | 打包贴图 A = 1 − 粗糙度 |
| 光滑度 `_Smoothness` `_Glossiness` `_Gloss(Map)` | 打包贴图 A |
| 高光 `_Specular` `_SpecGlossMap` `_SpecularMap` | 没有光滑度来源时按亮度近似成 A、金属度 0（给提示，有金属 / 粗糙贴图更准） |
| 遮蔽 `_OcclusionMap` `_AO` `_Occlusion` `_AmbientOcclusion` | 打包贴图 G（`_OcclusionStrength` 1；没有 AO 时 G 白、强度 0） |
| 自发光 `_EmissionMap` `_Emission` `_Emissive(ColorMap)` `_EmissionTex`；`glow`、末段 `_e` | 打包贴图 B = 亮度归一化的遮罩，开 `_EMISSION`、`_EmissionColor` 白（颜色取底色，贴图自己的颜色不保留，给提示） |
| Unity Standard `_MetallicGlossMap`（R 金属 A 光滑） | 打包贴图 R / A |
| `ORM`（R 遮蔽 G 粗糙 B 金属）、`MRA`（R 金属 G 粗糙 B 遮蔽）、HDRP `_MaskMap` / `mask`（R 金属 G 遮蔽 A 光滑） | 按通道重排进打包贴图 |
| 法线 `_BumpMap` `_NormalMap` `_Normal` `_Bump`；`nrm`、末段 `_n` | `TempCharacter`：`_BumpMap` + `_NORMALMAP`；按 OpenGL 约定，文件名带 `dx` / `directx` 或材质写 `"normal_green": "directx"` 时绿通道取反；`M1/Character` 没有槽，提示后不用 |

打包贴图写在构建描述旁边（`<材质>_packed.png`），Unity 入口按数据贴图（线性）导入；注册的 mod 自带 shader（`GFMod/…`）的材质不转。

**运行时**（加载器 `ModMaterials`；自己 Unity 工程打的包、旧包也生效）：`_BaseMap` 等改名搬到游戏槽；只有 `_MetallicGlossMap` 时接到 `_OcclusionMap`、`_OcclusionStrength` 写 0；
开着 `_EMISSION` 却没有打包贴图时关掉；没有打包贴图时 `_Metallic` / `_Glossiness` 按材质预设；英雄的光照档位取原版 101 那一档；渲染器关光照探针（同原版）；`_EnableShield` 写 0；
网格的着色法线通道（M1/Character 读切线、TempCharacter 读顶点色，不读 NORMAL）没有或不像法线时写一份平滑法线（常见问题 1c）；
最后把关键字补齐到 shader 编进去的组合（不在表里的组合 Unity 会退到别的变体；例如 `TempCharacter` 的打包贴图要连 `_EMISSION` 一起开，补开的 `_EMISSION` 把 `_EmissionColor` 写黑）。
分开的金属 / 粗糙 / AO 贴图运行时合并不了（游戏里贴图不可读），要走构建期。

**材质预设**（只在没有打包贴图时用；`material_props` 的值里写 `"profile"` 覆盖，缺省 `auto` 按材质名猜：依次找 metal、glossy、cloth、skin 的关键词）：

| 预设 | `_Metallic` | `_Glossiness` | 材质名关键词 | 依据 |
|---|---|---|---|---|
| `default` | 0 | 0.5 | （都没命中） | 原版身体打包贴图在网格 UV 处的平均：`101_Body` R 0.162（sRGB 存储，金属度 ≈ 0.02）/ A 0.519，`103_body` R 0–0.075 / A 0.510–0.557 |
| `skin` | 0 | 0.45 | skin body face head | 经验值 |
| `cloth` | 0 | 0.3 | cloth fabric cape cloak shirt pants coat scarf hood robe | 经验值 |
| `metal` | 0.8 | 0.6 | metal armor armour steel iron gauntlet plate gun blade weapon | 经验值 |
| `glossy` | 0 | 0.75 | glass gem crystal lens visor eye | 经验值 |

**`normalize`**（包条目里写，都可省略）：`shield_off` true（缺省）；`pbr_defaults` true（缺省，按预设写金属度 / 光滑度）；
`lighting` `vanilla`（英雄缺省：`_MainLightIntensity` 0.83、`_ReflectionRatio` 1.3、`_RECEIVE_SHADOWS_OFF` + `_ReceiveShadows` 0——14 个原版英雄身体有一半是这一档、一半是 1 / 1，取参考英雄 101 的）/ `keep`；
`light_probes` `off`（缺省，原版英雄 / 武器 / 怪物的渲染器几乎全关）/ `keep`；`shading_normals` `auto`（缺省）/ `keep`（自己在切线 / 顶点色里烘了着色法线时）。`material_props` 里写了的属性和关键字，缺省规范化一律不碰。

**贴图导入**（平台的 Unity 入口）：底色 / 自发光 sRGB，数据贴图（打包、法线、AO）线性；与原版一致的压缩（DXT1 / DXT5，法线 DXT5nm）、生成 mip、Repeat、双线性。
只有不超过 64 像素的色板贴图按点采样、不压缩、不要 mip、Clamp（以前身体入口一律按色板导入，2048 的身体贴图成了 RGB24 / Clamp / 无 mip，现已改）。
自己的 Unity 工程打的包，`gfmod build` 对按色板方式导入的大底色贴图、线性导入的底色贴图给提示。

**离线预览**：不进游戏看出发白 / 发黑 / 过亮——按游戏前向 pass 的公式在近似的大厅 / 局内光照下软件渲染，与原版 101 并排：

```
modkit/sdk/gfmod build <mod 目录> --preview-materials        # 每个英雄的展示预制体一张：<产物>/preview/<mod id>/hero_<号>_show_home.png
PYTHONPATH=modkit/assets python3 -m gfassets.matpreview <包> <预制体名> -o <图.png> [--entry '<包条目 JSON>'] [--vanilla none]
```

近似程度：着色公式照抄（金属 / 光滑 / 遮蔽 / 自发光 / 护盾边缘、半兰伯特主光、BRDF2 高光、按 `_ReflectionRatio` 的环境反射），光照是近似的（大厅 = 弱方向光 + 暖色主光 + 冷色补光 + 半球环境光，
局内 = 白色方向光 + 环境光；没有阴影、雾、泛光 / 色调映射），绑定姿势、正交投影、不画法线贴图和描边。看的是相对原版的亮暗，不是实机截图。需要 numpy、UnityPy，并排原版还需要 `gfassets index`。

**诊断**：`GFDIAG mat owner=hero:<号> role=<角色> … light_probes_off=N profile=[skinx1] normalized=[body._Glossiness:0.8->0.45,…] converted=[body:_MetallicGlossMap->_OcclusionMap] shading_normals=[body:tangent(none->smooth)]`。

## 3. 换第一人称手臂

这一块比身体严格，因为游戏会把手臂网格**按骨骼名字复制到每一把武器上**。

**硬性规格**（详见 `README_arms.md`、`hero_from_scratch.md` 第 8 节）：
- 骨架：原版 101 技能手的 68 根 `Bip001…` 骨，名字、层级、静止姿态一律照抄。用
  ```
  modkit/sdk/gfmod export hand 101 -o modkit/dev/build/pugilist_arms/ref_hand101
  ```
  导出 `skeleton.json`、`poses.json`、Blender 起始脚本 `blender_skeleton.py` 和原版手臂网格（参照）。
- 三块蒙皮网格，都是技能手根节点的**直接子节点**：
  - `hero_fpp_540_A_L`、`hero_fpp_540_A_R`：平时拿枪时看到的手（会被复制到武器上）。只能蒙武器骨架名单里的骨（`skeleton.json` 的 `weapon_bones`），通常是 17 根：扭转骨、手、手指。**包围盒不要超出原版手臂太多**，否则在武器上会被视锥剔除。大拳套之类的东西不要放在这两块里，会套在枪上穿模。
  - `pugilist_gauntlet_R`（名字可以换，但要同步构建描述）：只在技能手里显示的大块部件（拳套、护甲）。
- 全部节点在第 8 层（第一人称武器相机只渲染这一层），几何离相机要超过 0.1 米。
- 缩放：`hero_fpp_540_A_L/R` 的节点与它们蒙的骨在静止姿态的世界缩放必须是 1（导出前对骨架与网格 Apply Scale）；动作里手臂骨（肩以下）只转、不移动、不缩放。
  持枪时武器动作把这些骨固定成模板骨长与缩放 1，违反的话拿枪时手变细 / 变粗、变身时手伸得远（见「常见问题」3、4）。`gfmod build` 两条都查。
- 材质换成哪个游戏 shader 由 `model.json` 的包条目决定：缺省 `Lightweight Render Pipeline/M1/Character`；个别材质要别的，写 `"materials": {"<材质名>": "<shader 名>"}`（名字要在游戏 shader 表里）。
  工程里材质用同名替身（`Assets/Shaders/Placeholders/`，属性表照抄游戏的）；构建描述 `materials[]` 的 `textures` 放常规 PBR 贴图即可，构建脚本先跑 `gfassets.pbr convert`（见「2.1 材质」），写法见 `README_arms.md`「Unity 构建入口」。
- 状态机：16 个状态，名字必须和 `model.json` 的 `hand.states` 一致：
  `Hidden`（默认，手在相机后下方，看不见）、`Enter`、`FormIdle`、`CannonFire`、`ChargeStart`、`ChargeLoop`、`Punch`、`Uppercut`、`SlamRaise`、`SlamHold`、`SlamLand`、`UltRise`、`UltHover`、`UltDive`、`UltLand`、`Exit`。各状态时长、是否循环、下一个状态见 `README_arms.md` 的表。每个 clip 要打满 68 根骨，并带渲染器开关曲线（`Hidden` 里拳套关、普通右手开；其余状态相反）。
- 可选状态（技能里 `hand_anim` 标了 `"optional": True`，不提供就跳过）：

  | 状态 | 谁播 | 循环 | 时长 | 结束后 | 要点 |
  |---|---|---|---|---|---|
  | `SlamDive` | 砸地 9082 `Dive` 节点 `start`（扑向落点，`fade` 0.05 s，最长 0.6 s，撞地即停） | 是（首末帧一致） | 一个周期，建议 0.3–0.4 s | 无（一直循环，直到 `Impact` 的 `SlamLand` 0.03 s 淡入） | 双拳朝前下方压住；首帧接 `SlamHold`，任意帧接得上自己的 `SlamLand` 首帧 |

  提供时在本地 `model.json` 的 `hand.states` 里加 `"SlamDive"`（构建只核对生效的技能手包——最后一个文件存在、登记了 `hand` 的——有全部状态，被覆盖的示例手臂不查）；
  不提供时扑向落点期间保持 `SlamHold`（日志 `hand-anim skip-missing state=SlamDive`）。
  约定全文：`README_arms.md`「可选状态 SlamDive」、`modkit/docs/hero_animation.md` 1.5 节。

**做法**：现有的 `tools/build_arms.sh` 第 1–2 步是"脚本生成网格和动作"（`arms_mesh.py`、`arms_anim.py`、`arms_blender.py`）。换成外部模型时，替换这两步，第 0 步和第 3–6 步保留：

1. 第 0 步：导出 101 技能手参考（上面的命令）。
2. 在 Blender 里用 `blender_skeleton.py` 建出 68 根骨的骨架（可以 `--poses poses.json --pose ready` 摆成举手姿势方便对齐）。用 `check_joints` 确认关节位置与 `skeleton.json` 一致。
3. 从用户模型里把**前臂到手指**这一段网格切出来（第一人称只看得到这一段），对齐到骨架上（手腕、指根对上关节点），分成上面三块网格，刷权重，只用允许的骨。
4. 在这套骨架上做 16 个状态的动作（可以参考 `arms_anim.py` 里 `POSES`/`STATES` 的关键姿势，它们是现成能用的；最省事的做法是**保留 `arms_anim.py` 的动作，只换网格**）。
5. 用 `blender_skeleton.export_fbx` 导出 FBX（它会自动加 `0Rest` take、删掉不属于骨架的动作；导出参数固定，不要改）。
6. 写构建描述 `<名字>_build.json`：字段见 `README_arms.md` 的"Unity 构建入口"一节；照 `arms_blender.py` 生成的那份改 `fbx`、`renderers`、`material`、`controller.states[].take`。
7. 第 3–6 步：同步到 Windows 机跑 `GFModHeroHandBuild.Run`，取回包，`arms_check.py` 离线核对（不过就是 0 以外的退出码），`arms_sheet.py bundle` 渲染联系表。
8. **看联系表**（`modkit/dev/build/pugilist_arms/sheets/sheet_1..4.png`）：每个状态的手都在画面内，方向对（出拳朝画面深处、上勾自下而上、砸地自上而下），没有翻转、没有穿到相机后面。

`arms_check.py` 里有几条是针对现有动作的数值抽查（Punch 时拳的 z 范围等）。换了动作后这些条目可能需要放宽，改的时候说明理由，不要直接删掉检查。

坐标与轴的约定（不注意会出现镜像或扭转）：Unity `(x,y,z)` 对应 Blender `(−x,−z,y)`；手的局部轴 −X 指向手指、+Y 是掌心；扭转骨同位同父。详见 `README_arms.md` 的"关键约定"。

用户模型如果太大，手臂包请做成可选包（同身体的做法：`model.json` 里加 `"optional": true` 的条目），不入库。

## 3.1 常见问题（现象 → 原因 → 改法 → 判据）

下面四条都是实机反馈过的现象。先分清是平台问题还是素材问题：平台问题已经在加载器 / 构建核对里修了，素材问题按"改法"改模型，改完用"判据"确认。

### 1. 大厅（主界面 / 选人）里模型是白色的

- **原因**：材质的底色贴图没有落在游戏角色 shader 认的 `_MainTex` 上。加载器把材质换成 `M1/Character`，换完只保留这个 shader 声明过的属性名；
  `M1/Character` 的底色 = `_MainTex` × `_Color`，`_MainTex` 空着时用缺省白贴图，`_Color` 缺省白色，于是整个模型是白的（光照照常，所以是"亮白"）。常见来源：
  - 工程里材质用的是 URP / HDRP Lit（底色在 `_BaseMap` / `_BaseColor`）或导出器的 `_Albedo` / `_Diffuse` / `_MainTexture`；
  - 构建描述 `materials[].textures` 的槽名写成了这些名字（旧版构建入口整条跳过）；
  - 贴图被打进了别的包（给贴图单独设了 AssetBundle 名、几个包共用一张贴图），运行时引用是断的；
  - 身体走 `build_body.sh --ybot` 改绑：那条路给身体上的是两色色板（深灰 / 橙），不带模型自己的贴图和 UV（`bl_ybot_rebind.py`），要原贴图得自己在规格里接。
  大厅与局内用的是同一套材质（原版 101 的 `101_Body` 同时用于队友、主界面、选人），大厅没有额外的关键字、光照探针、`_Alpha` 命名或渲染队列要求；在大厅先发现只是因为那里看得最清楚。
- **平台已修**：加载器换 shader 前按同义表（`_BaseMap` / `_BaseColorMap` / `_Albedo` / `_Diffuse` / `_MainTexture` … → `_MainTex`，`_BaseColor` → `_Color`，
  `_EmissiveColor(Map)` → `_EmissionColor` / `_EmissionMap`，`_NormalMap` → `_BumpMap`）读出源 shader 的值、换完写过去——只在源 shader 随包打进来、运行时还在时有效；
  用替身 shader 打的包（平台的构建入口）源 shader 已丢弃，靠构建期：Unity 构建入口按同一张表改槽名；`gfmod build` 对 `_MainTex` 为空的材质给提示，贴图在包外的报错。
- **改法**：让每个材质的底色贴图接在 `_MainTex` 上——构建描述里写 `"textures": {"_MainTex": "<贴图>"}`（身体规格写 `texture`）；自己的 Unity 工程里给材质用游戏 shader 的替身
  （`gfassets.shaderinfo placeholder` 生成）或 Standard，把贴图拖到 Albedo（`_MainTex`）。贴图与材质打在同一个包里。
- **判据**：`gfmod build` 没有"没有底色贴图 / 底色贴图在 _BaseMap 上 / 贴图不在这个包里"的提示或报错；Unity 构建日志没有 `WARN material … _MainTex is empty`；
  游戏日志没有 `GFDIAG hero-scratch material-no-maintex`，若有 `shader-props … moved=_BaseMap->_MainTex` 说明是加载器搬过来的（能用，但最好在素材里接对）。
  `res-hit-<角色> … shaders_fixed=N` 只说明 shader 换上了，不说明贴图在。

#### 1b. 底色贴图在，模型仍是一层发亮的白色剪影（脚下渐暗、自发光的小点还看得见）

- **游戏没有给展示模型加剪影效果**（IDA 只读核对）：主界面 `PC3DModeTransManager.ShowCurHeroModel`（0x180cc6650）只实例化 `<HandModelFile>_Show_Home` 再 `SetActive`；
  组队大厅 `UIModelCtrl.CreateTeamHero3DModel`（0x1811c56f0）实例化 `ModelFile`（`_Body`）、整树设第 9 层；唯一的材质操作是"预备队友"
  `PCTeamerInfo_Logic.ShowPreTeamerInfo`（0x180c30d30）的 `MaterialCtrl.AddAlphaReason(0.5)`，正式入队 `ShowTeamerInfo`（0x180c310c0）撤掉，`SetAlpha`（0x1807de200）只改 `_Color` 的 alpha。
  `MaterialCtrl` 的边缘光 / 护盾 / 菲涅尔 / 状态效果的调用方全在战斗里（`OCMat`、`Weapon`、Bolt 行为），游戏里也没有任何代码写 `_OverlayColor`。所以白色来自**材质自己的取值**。
- **原因**：`M1/Character` 前向 pass 的片元程序（`data468` 的 D3D11 字节码反汇编，见 `modkit/docs/character_shader_interface.md` 第 2 节「前向 pass 的颜色」）：
  颜色 = 光照(`_MainTex` × `_Color`) + `_EnableShield` × `_EdgeColor` ×（1 + 边缘）× `_FresnelAniTex`，开 `_EMISSION` 时再加 `_EmissionMap` × `_EmissionColor`。会让模型整体发白的取值：
  - `_EnableShield` 不为 0：护盾边缘光常开，整个模型叠一层 `_EdgeColor`（缺省是很亮的 HDR 蓝白），不受光照影响——最像"剪影"。原版材质全是 0，护盾时才由游戏打开；
  - `_Color` 超过 1（HDR）；
  - 开了 `_EMISSION`、`_EmissionColor` 很亮却没接 `_EmissionMap`（缺省白贴图 × 颜色 = 整体自发光）；
  - 底色贴图按线性导入（sRGB 关）：游戏按线性空间渲染，颜色整体发白发灰；
  - 网格的 UV 对到了贴图的空白处，或贴图本身是白底 / 只有遮蔽图。
- **平台已加的检查**：`gfmod build` 读包里的材质与贴图（在网格实际用到的 UV 处取底色贴图的平均色），上面五种情况各给一条提示（`材质 … 的 _EnableShield=…`、`… 超过 1（HDR）`、
  `… 开了 _EMISSION … 却没有自发光贴图`、`… 是按线性导入的（sRGB 关）`、`… 平均颜色是 …（几乎白色）`）。游戏日志记下模型显示出来那一刻的实例材质：
  `GFDIAG hero-scratch show-home hero=… renderer=… material=… shader=… main=<贴图>:<宽>x<高>:<格式> color=… shield=… edge=… emission=… emission_map=… surface=… kw=… rq=…`
  （主界面），`team-body …`（组队大厅），`mat-<角色> …`（换完 shader 的预制体材质）。
- **平台已修**：`_EnableShield` 缺省由加载器写 0（包条目 `normalize.shield_off`，缺省 true：原版材质全是 0，游戏在护盾时才打开），这一种不用改素材；
  日志 `GFDIAG mat owner=hero:540 role=show_home … shield_off=N`，N > 0 就是材质上原来开着。
- **改法**：不用回 Unity 重新打包，直接在本地 `model.json` 的身体包条目里写 `material_props` 覆盖（`hero_from_scratch.md` 第 7 节「材质声明」），例如
  `"material_props": {"*": {"_Color": [1, 1, 1, 1], "keywords": {"_EMISSION": false}}}`——`_Color` 回到 (1,1,1)、关掉整体自发光；属性名写错 `gfmod build` 会报错。
  贴图本身的问题（线性导入、UV 对到空白处）仍要改素材：底色 / 自发光贴图导入时勾 sRGB（Color Texture），核对 UV 与贴图。
  重新做材质时用游戏 shader 的替身（`gfassets.shaderinfo placeholder`）最省事：缺省值与原版一致。
- **上面几项都排除了（底色贴图在、`color=1/1/1/1`、`shield=0`、没有 `_EMISSION`）还是白**：看进大厅后的三组诊断（`ShowHomeDiag.cs`，只读、只输出数字）：
  - `GFDIAG mat-sample role=show_home|body renderer=… vertices=… uv=[minU,minV..maxU,maxV] distinct=N outside01=… main=<贴图>:<wrap> avg=r/g/b white_frac=… texture_avg=r/g/b`：
    网格用到的 UV 处底色贴图的平均色。`distinct` 只有个位数 = UV 被压成了几个点（`build_body.sh --ybot` 改绑会把 UV 换成色板中心、丢掉模型自己的 UV，
    这时整张模型只取贴图上一两个像素的颜色）；`outside01` 大于 0 且 wrap 是 `Clamp` = 出界的 UV 全取贴图边缘（身体构建入口按色板导入贴图：点过滤、不生成 mip、Clamp）；
    `avg` 接近白而 `texture_avg` 不白 = UV 对到了贴图的空白处。改法：身体网格保留自己的 UV（不要用色板改绑的那条路出最终身体），贴图按普通贴图导入。
  - `GFDIAG mat-diff role=… prop=… lit=yes|no ours=… vanilla=…`：我们的材质与原版 101 同角色身体材质（`101_Show_Home` / `101_Body` 里的 `101_Body`）全部 shader 属性、关键字、渲染队列逐项对比，只列不同的；
    `lit=yes` 是前向 pass 光照真正读的（`_MainTex`、`_Color`、`_Glossiness`、`_Metallic`、`_ReflectionRatio`、`_MainLightIntensity`，`_METALLICSPECGLOSSMAP` 变体的 `_GlossMapScale`，
    `_OCCLUSIONMAP` 变体的 `_OcclusionMap` / `_OcclusionStrength`，自发光，护盾边缘光四项）。原版接了而我们是缺省值的 `lit=yes` 项，在 `material_props` 里照原版写。
  - `GFDIAG mat-lit role=… material=… vanilla=… (ours|vanilla) _Glossiness=0.5|0.5 _Metallic=0|0 …`：前向 pass 光照读的属性的完整取值（相同的也列）。
    注意无关键字变体读 `_Metallic` / `_Glossiness`，原版的 `_METALLICSPECGLOSSMAP + _OCCLUSIONMAP` 变体改读打包贴图（R / A）× `_GlossMapScale`，两边的浮点相同不代表结果相同。
  - `GFDIAG mat-mesh role=… zero_normals=… normal_len=[..] outward=… winding_ok=… tangents=…`：法线长度为 0 的比例（着色时 normalize(0) 出 NaN）、绕序与法线是否同向（接近 0 = 绕序整个反了）。
  - `GFDIAG mat-env role=… layer=… light=… camera=… vanilla_in_scene=…`：渲染器的层、场景里的灯、渲染这一层的相机；同场景有原版英雄时再对比一次。
    渲染器的光照探针 / 反射探针 / 接收阴影、环境光设置在游戏里被裁剪了读不到（setter 在，平台照原版写）。

#### 1c. 贴图和 UV 都正常（`mat-sample` 的 avg 不白、distinct 很多）、材质取值也对得上原版，整体还是一层平的亮色

- **原因：着色法线不在网格的 NORMAL 里。** 游戏角色 shader 的前向 pass 不用 NORMAL 打光（`data468` 顶点程序反汇编，`character_shader_interface.md` 第 2 节「着色法线」）：
  `M1/Character` 取**切线** xyz（按法线变换、归一化后用于主光 / 球谐 / 反射，NORMAL 只用于边缘光），`M1/TempCharacter` 取**顶点色** rgb × 2 − 1；描边 pass 用 NORMAL。
  原版英雄网格的切线里存的是平滑过的法线（101 身体 cos(切线, 法线) 平均 0.805，103 / 110 / 116 是 0.77–0.82）。
  Unity 导入的切线与法线垂直（示例手臂 cos = 0.00），没导入切线时（示例身体、实机日志 `mat-mesh … tangents=0`）整个模型用同一个缺省方向打光——光照没有明暗，一层平的亮色剪影。
- **排除过的**（游戏资源普查与实机日志）：金属度 / 光滑度（原版打包贴图平均 ≈ 0.02 / 0.52，和无贴图时的 0 / 0.5 一样）、光照档位（14 个原版英雄一半是 1 / 1）、
  底色亮度（原版 0.39–0.76，多数 ≈ 0.5）、渲染器光照探针（原版几乎全关；平台已照原版关掉，实机关掉后仍然发白）、组件树（原版 `101_Show_Home` 只多两盏子节点点光源，选人 / 组队预制体与我们的组件相同）。
- **平台已改**：加载器对 mod 模型的每个渲染器，按它的材质 shader 要的通道（M1/Character 切线、TempCharacter 顶点色）检查网格：没有，或与法线的平均余弦低于 0.5，
  就复制网格、写入平滑法线（同一位置的顶点法线取平均）换到渲染器上（`normalize.shading_normals`，缺省 `auto`；`keep` 给自己在这个通道里烘了着色法线的作者）。
  网格要可读（导入时开 Read/Write；平台的构建入口打的包都是可读的）。平台的身体构建入口直接把平滑法线写进切线。`gfmod build` 对每个缺着色法线的网格给提示。
  对照实验：加载器配置 `[Diag] ModShadingNormals = false` 时不写（其余照旧）。
- **判据**：`GFDIAG mat owner=hero:<号> role=show_home … shading_normals=[<网格>:tangent(none->smooth)]`；进大厅后 `mat-mesh … tangent_cos=0.9x`（≥ 0.5）；模型有明暗、和原版英雄并排时亮度相当。
- **给模型作者的建议**：什么都不用做（平台写）；想要特定的明暗（例如脸部的平滑法线），把着色法线烘进切线（M1/Character）或顶点色（TempCharacter），并写 `"normalize": {"shading_normals": "keep"}`。
  材质贴图照常导出（金属度 / 粗糙度 / AO，「2.1 材质」）。
- **判据**：`gfmod build` 没有上面五类提示（json 里已经覆盖了的、缺省会关掉的 `_EnableShield` 不再提示）；日志的 `show-home` 行里 `shield=0`、`color=1/1/1/1`、`main=` 是你的贴图、`kw=` 里没有不需要的 `_EMISSION`。

### 2. 第一人称（变身形态）模型边缘有很厚的黑边

- **原因**：`M1/Character` 的 `OutLine` pass 把顶点沿世界法线外扩 `_OutlineWidth` **米**（与模型 / 骨骼缩放无关，依据见 `modkit/docs/character_shader_interface.md` 第 2 节「描边」）。
  原版第一人称手臂材质是 0.004，第三人称身体 0.015；替身 shader 与游戏 shader 的缺省值是 0.015。离相机 0.1–1 米的手臂用 0.015，黑边比原版粗近 4 倍。
  这是平台问题（以前没有给技能手设第一人称的值），不是素材问题；平台自带的示例手臂也一样粗。
- **平台已修**：加载器给技能手预制体里所有带 `_OutlineWidth` 的材质（游戏 shader 与注册的 mod shader）设 0.004；`model.json` 包条目可写 `"outline_width": <米>` 或 `{"<角色>": <米>}` 覆盖，0 = 不画描边。
  手臂与身体打在同一个包里时，技能手用克隆的材质，0.004 不会写进队友 / 展示模型（`hero_from_scratch.md` 第 7 节「材质声明」）。
- **改法**：素材不用改。想要更细 / 不要描边，在本地 `model.json` 的手臂包条目里加 `"outline_width": 0.002`（或 0）。描边断成一段一段的，是网格法线在硬边 / UV 缝处不连续，在 Blender 里把这些边设平滑（或用加权法线）再导出。
- **判据**：`GFDIAG mat owner=hero:540 role=hand … outline=0.004xN cloned=…`，N 等于手臂包里带描边属性的材质数；手臂和身体打在同一个包里时 `cloned=yes`，队友 / 展示模型那一行的 `outline=-`（不动）。

### 3. 拿枪时手变得很细

- **原因**：持枪时游戏把 `hero_fpp_540_A_L/R` 的网格和 bindpose 原样交给武器骨架（按骨名），武器动作给手臂骨都打了位置和缩放曲线，值恒为模板骨长与缩放 1（例：`1002` 的 5 个 clip 各 80 条缩放曲线，全是 ±1）。
  手臂在自己的骨架上带缩放时——静止姿态里骨骼 / 渲染器节点缩放 s ≠ 1，或者动作里把手臂骨放大了 s 倍——在技能手里被 s 撑起来、看着正常，到了武器上就只剩 1/s：s > 1 的手持枪时变细变小。
  常见来源：Blender 里没 Apply Scale（骨架或网格物体带 0.01 / 100 或别的缩放）；为了让手臂"粗壮"去缩放了骨骼；动作是从别的比例的骨架搬来的。这是素材问题，平台补的是检查。
- **平台已修**：`gfmod build` 的离线核对报错——`hero_fpp_<C>_A_L/R … 蒙的骨在静止姿态里带缩放`、`渲染器节点的世界缩放是 …`、`clip …：骨 … 的缩放偏离 …`；
  外部动作入口（`build_arms.sh --fbx`）把动作里手臂骨的缩放与骨长换回模板的并警告（`warn: <状态> 的动作改了手臂骨的骨长 … / 缩放 …`）。
- **改法**：Blender 里选骨架与手臂网格，Ctrl+A → All Transforms（至少 Scale），骨骼在姿态模式下缩放清零（Alt+S）；手臂的粗细做在网格上，不要用骨骼缩放；
  动作只 key 旋转。改完重新导出、重新构建。
- **判据**：`gfmod build` 通过、没有上面三类报错；实机拿几把不同的枪，手的粗细与建模时一致、与原版英雄拿同一把枪时的手相当；`GFDIAG hand … leftSmr=True rightSmr=True`。

### 4. 砸地时手臂向前伸出很多、悬在空中，而不是往下砸

- **原因**（两层，先看第一层）：
  - 示例的砸地动作就是这么设计的。技能手的动作是 Animator 状态（`SlamRaise` → `SlamHold` → `SlamLand`），clip 由 `arms_anim.py` 的关键姿势经 IK 烘成骨骼动画：
    关键姿势写的是相机空间里手腕的目标位置（`POSES["slam_down"]` 是左右各 `(±0.16, -0.31, 1.02)`：眼睛下方 31 cm、前方 1 米），IK 用模板骨长解出肩 / 肘 / 腕。
    解出来肘在腕的下方（肘 y≈-0.52，腕 y=-0.31）、腕向下折 88°，看起来就是"拳头伸在前面、手臂悬空"。这与换不换模型无关；模型的拳头 / 前臂比模板粗大时更显眼。
  - 动作里手臂骨被拉长时（外部动作带了骨长变化），手会再往前甩出去；这一层与第 3 条同源，构建核对会报错、外部入口会改回模板骨长。
  动作已经是"按模板骨长"写的：替换模型时手臂骨架必须是模板的（68 根骨、静止关节与 `skeleton.json` 偏差 ≤ 2 mm，构建时核对），网格贴合这副骨架；比例不同的手臂要缩放网格去贴骨架，而不是改骨架。
- **平台已修**：骨长变化的检查与改回（同第 3 条）。砸地的姿势是示例的设计，没有改（改了要重新在测试机打手臂包）。
- **改法**：要"用手肘往下砸"，改 `examples/example_brawler/tools/arms_anim.py` 的 `POSES["slam_down"]`（以及 `SlamLand` 的关键帧）：手腕目标的 y 往下（如 -0.6 以下）、z 拉近，
  拳的朝向 `fist` 朝下，`pole` 控制肘的朝向；或者自己做 `SlamRaise` / `SlamHold` / `SlamLand` 三个动作走 `build_arms.sh --fbx`（只 key 旋转），
  扑向落点期间要换成往下砸的姿势就再做可选的 `SlamDive`（第 3 节的可选状态表）。改完跑 `build_arms.sh` 重打手臂包，看联系表。
- **判据**：联系表 `modkit/dev/build/pugilist_arms/sheets/` 里 `SlamLand` 的末段手在画面下方、自上而下；`arms_check.py` 通过（脚本版状态的数值抽查里"SlamLand 自上而下"仍要满足）；
  外部动作构建时没有 `warn: … 改了手臂骨的骨长` 警告。

## 4. 图标（可选）

头像、选人大图、锁定图、祝福图标、三棵觉醒树的图标在 `assets/pugilist/icons/`，路径登记在 `model.json` 的 `icons`。PNG，尺寸照现有文件。

## 5. 构建、安装、验证

在仓库根执行（装机助手，见 `gfmod-workflow`；它做的就是"构建 → `win.sh kill` 等游戏退出 → `gfmod install` → 删 `report.json` → `win.sh launch` → 等回报 → 查判据"）：
```
modkit/skills/gfmod-workflow/scripts/deploy.sh --keep modkit/dev/build/logs modkit/examples/example_brawler
```

前三条判据 `deploy.sh` 自动查；其余用 `python3 modkit/skills/gfmod-debug/scripts/grep_diag.py modkit/dev/build/logs/LogOutput.log -k hand -k hero-scratch` 看（读日志用 `modkit/dev/win.sh cat <相对路径>`，SMB 有缓存；`findstr` 匹配不了中文，用 ASCII 关键字）：
- `BepInEx/gfmod/report.json` 出现且 `ok` 为 true；
- `BepInEx/LogOutput.log` 里没有 `PATCHFAIL`、`[Error`；
- `GFDIAG hand ... leftSmr=True rightSmr=True`（武器上的手找到了）；
- `GFDIAG hero-scratch res-hit-hand` / `res-hit-teammate` / `res-hit-selecthome`（资源从 mod 包里取到了）；
- `GFDIAG hero-scratch shader-missing` / `mod-shader-broken` 不应出现；`res-hit-<角色> … shaders_fixed=N mod_shaders=M` 的 N + M 应等于该预制体的材质数；`shader-load … via=table`（按表从游戏 shader 包取到）；
- `GFDIAG res-miss` 不应出现带 `owner=example_brawler` 的条目；
- `GFDIAG hand-anim no-animator` / `inactive` 不应出现；
- `GFDIAG hero-scratch material-no-maintex` 不应出现；`GFDIAG mat owner=hero:540 role=hand … missing=0 … outline=0.004x…`（或 `model.json` 写的值），各角色的 `GFDIAG mat` 行 `missing=0`。

游戏启动后会停在公告页，需要用户手动点"确认"进大厅；之后的实机检查（第一人称手、变身动作、选人界面、结算、主界面）交给用户。截图诊断：在 `BepInEx/gfmod/` 下建空文件 `shot`，游戏会定时存图到 `BepInEx/gfmod/shots/`。

## 6. 完成标准

- 身体：预览图正常，选人界面、主界面、结算能看到新模型，站位不偏。
- 手臂：联系表正常，`arms_check.py` 通过；实机里拿各种枪时手没有错位、拉伸或消失；变身后各技能的手部动作正常，打断后能复位。
- 离线测试不退化：`python3 -m pytest modkit/runtime/tests -q`、`cd modkit/sdk && python3 -m pytest tests -q`、`modkit/loader/build.sh`（`0 Error(s)`）、`cd modkit/loader.tests && dotnet run`（`ALL PASSED`）。
- 改了工具脚本（`bl_ybot_rebind.py`、`bodyspec.py`、构建入口等）的话，同步更新对应的 README。
