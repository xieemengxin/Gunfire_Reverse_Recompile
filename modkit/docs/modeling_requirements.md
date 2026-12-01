# 英雄模型的建模要求（骨骼 / shader / 贴图）

给建模的人看。**这是硬性要求**：平台只收按游戏骨架绑定的模型，不接任意骨架，也不做自动改绑、骨骼映射或重定向；骨名、父子关系、静止姿态与模板不一致的，构建时核对失败（`herocheck` / `herocheck_body`）。
动作可以自己做（第 2.1、2.2 节的「动作」），也可以不做、用平台自带的。
两副骨架的完整骨表（名字、父骨、静止变换）：[第三人称 61 节点](../skills/gfmod-modeling/reference/tpp_skeleton.md)、[第一人称 68 骨](../skills/gfmod-modeling/reference/fpp_arms.md)。
依据见 [hero_from_scratch.md](hero_from_scratch.md) 第 7–9、12 节、[replace_model.md](../skills/gfmod-hero/reference/replace_model.md)、[character_shader_interface.md](character_shader_interface.md)、[hero_animation.md](hero_animation.md)。

一个英雄要交两套模型，分开做、分开交：

| | 第一人称手臂 | 第三人称身体 |
|---|---|---|
| 出现在 | 拿枪时的手、技能手 | 队友、组队大厅、结算、主界面、选人 |
| 骨架 | 原版 101 技能手的 68 根骨，原样照抄 | Biped 命名的 61 个节点，骨长按自己的模型 |
| 严格程度 | 高（网格会被游戏按骨名搬到每一把枪上） | 中 |

## 1. 通用

- 单位米，导出前对骨架和网格 Apply All Transforms，任何骨和网格节点的缩放都是 1。
- 坐标：Unity `(x, y, z)` 对应 Blender `(−x, −z, y)`；FBX 导出 `axis_forward=-Z`、`axis_up=Y`、比例 1。人物脸朝 Unity 的 +Z，左臂在 −X 一侧。
- 文件里只留一个骨架和要用的网格，删掉灯光、相机、道具、控制骨、IK 骨、物理骨。
- 每个顶点最多 4 个骨权重。
- 网格带法线和 UV0；法线在硬边、UV 缝处保持连续（平滑或加权法线），否则描边会断成一段一段。
- 命名里不出现其它作品的角色名或素材名。

## 2. 骨骼

### 2.1 第一人称手臂

起点不要自己建骨架，用导出的参考：

```bash
modkit/sdk/gfmod export hand 101 -o <目录>    # skeleton.json、poses.json、blender_skeleton.py、原版手臂网格
```

- **骨架**：68 根 `Bip001…` 骨，名字、父子关系、静止姿态全部照抄；静止关节位置与 `skeleton.json` 的偏差不超过 2 mm。骨的朝向 / roll 不限。
- **手臂去贴骨架，不是骨架去贴手臂**：模板上臂约 0.552 m、前臂约 0.448 m。比例不同的手臂缩放网格去对齐手腕和指根，不改骨长。
- **四根手指**：拇指 `Finger0`、食指 `Finger1`、中指 `Finger2`、无名指 `Finger3`，各三节。模板没有小指骨，小指的权重刷到无名指上（或者做成连指手套）。
- **扭转骨**：`ForeTwist / ForeTwist1`、`UpArmTwist / UpArmTwist1` 都在，前臂和上臂的权重要分给它们。
- **三块蒙皮网格**，都是根节点的直接子节点：
  - `hero_fpp_<Career>_A_L`、`hero_fpp_<Career>_A_R`：平时拿枪看到的手，会被搬到每一把武器上。只放手套和细臂，外形不要比原版手臂（参考目录里的网格）大多少，否则在武器上会被视锥剔除或穿模。
  - 大件（拳套、臂甲、护盾）单独一块网格，名字自定，只在技能手里显示。
- 只切前臂到手指这一段，第一人称看不到别的。几何离相机原点 0.1 m 以上。
- 末端 `…Nub` 骨不刷权重（有的武器骨架没有它，带了权重会错位）。
- **动作（自制）**：在这副 68 骨骨架上做，手臂骨（肩以下）只打旋转帧，不移动、不缩放。每个状态一个 Action，名字等于状态名，状态清单由 mod 的 `model.json` 的 `hand.states` 定（有哪些状态、多长、接谁由 mod 自己定）；循环状态首末帧一致（手的位置差 ≤ 1 mm、朝向差 ≤ 0.5°）。
  持枪时的手部动作是每把武器自带的，不用做也改不了。制作与导出步骤见 [hero_animation.md](hero_animation.md) 第 1 节。

### 2.2 第三人称身体

- **骨架**：`All_Root` → `Bip001` → …，共 61 个节点，名字和父子关系照模板英雄 110；每根骨的静止局部旋转照 110，**骨长按自己的模型**（110 是 Q 版比例，不要照它的骨长）。
  模板骨表：`PYTHONPATH=modkit/assets python3 -m gfassets.herobody template`；Blender 起始场景：`python3 -m gfassets.herobody start`。
- **身高**按真人比例，约 1.6–1.9 m，脚底在原点。
- 与常见人形骨架的差别，建模时就按这个来：
  - 脊柱只有两节 `Spine`、`Spine1`，再接 `Neck`、`Head`；
  - 手指四根（同手臂），每根只有两节（`Finger0`、`Finger01` …）；
  - 脚趾一根 `Toe0`；
  - 扭转骨与手臂同名；
  - `Bip001 Prop1`（右手武器）、`Bip001 Prop2`（左手）、`Bip001 Footsteps` 是挂点，位置和轴向照模板，不刷权重。
- 披风、头发、裙摆、背饰没有自己的骨：权重刷到最近的身体骨上，或者不做。
- 身体三角形数建议 3 万以内。
- 要半透明分组的部件，网格名以 `_Alpha` 结尾。
- **动作（自制，可选）**：不交就从 110 转 29 个动作（只搬旋转）。要自己做的，在自己这副身体骨架上做（起始场景 `gfassets.herobody start`），Action 名用 clip 键或 `<角色>.<键>`，骨架静止关节与身体一致（偏差 5 mm 以内），循环动作首末帧一致、原地不位移。
  只能覆盖现有的 29 个键，不能加新状态或新层；只保留旋转（加根的位移），骨骼缩放和骨长变化会被丢掉。键表与检查项见 [hero_animation.md](hero_animation.md) 第 2 节。

## 3. Shader

- **不用自己写 shader，也不用在材质上做标记。** 缺省全部换成游戏的角色 shader `Lightweight Render Pipeline/M1/Character`。工程里材质用 Blender Principled BSDF 或 Unity Standard 即可，接好贴图。
- 这个 shader 决定了建模时的几条限制：
  - **没有法线贴图**：细节做进模型或画进底色。一定要法线贴图的材质，指定用 `M1/TempCharacter`（有 `_BumpMap`）。
  - **没有 alpha 裁剪**：头发、睫毛、镂空不要用透明贴片，做成实体模型。只支持不透明和整体半透明。
  - **自发光没有自己的颜色**：发光颜色 = 底色 × 发光遮罩，要发什么颜色，就把那块底色画成什么颜色。
  - **描边**：沿法线外扩，身体 0.015 m、第一人称手臂 0.004 m，和模型缩放无关。薄片、内凹的尖角处法线要平滑。
  - 高光用金属度 / 粗糙度流程，不用高光 / 光泽度流程。
- 着色用的平滑法线由平台自动生成，不用管。想控制脸部明暗的，把自己的着色法线烘进切线，并在 `model.json` 写 `"normalize": {"shading_normals": "keep"}`。
- 材质上不要开护盾（`_EnableShield` 保持 0）、底色乘色不超过 1、没有发光贴图就不要开自发光。
- 必须用自己的 shader（硬裁剪头发、特殊效果）时走注册：名字 `GFMod/<mod id>/<名字>`，Unity 2018.4.36f1、Direct3D 11，有 `LightweightForward` pass，属性和关键字对齐 [character_shader_interface.md](character_shader_interface.md)，`gfmod build` 逐项检查，缺一项就失败。这是程序的工作，建模只需要说明哪个材质要它。

## 4. 贴图

每个材质交常规 PBR 贴图，平台在构建时转成游戏要的格式。

| 贴图 | 必需 | 颜色空间 | 说明 |
|---|---|---|---|
| 底色 basecolor / albedo | 是 | sRGB | 不要大面积纯白；UV 不要落在贴图空白处 |
| 金属度 metallic | 否 | 线性 | 没有就按材质名给预设 |
| 粗糙度 roughness | 否 | 线性 | 光滑度贴图也认 |
| 环境遮蔽 AO | 否 | 线性 | |
| 自发光 emission | 否 | sRGB | 只取亮度当遮罩，颜色不保留 |
| 法线 normal | 否 | 线性 | 只有 `TempCharacter` 用；OpenGL 约定，DirectX 的文件名带 `dx` |

- 也可以交合并好的 ORM（R 遮蔽 G 粗糙 B 金属）、MRA（R 金属 G 粗糙 B 遮蔽）、MaskMap（R 金属 G 遮蔽 A 光滑），按文件名识别。
- **文件名带类型**：`<材质名>_basecolor.png`、`_metallic`、`_roughness`、`_ao`、`_emission`、`_normal`。PNG 或 TGA。
- 尺寸：手臂 1024，身体 2048，边长是 2 的幂。
- UV 在 0–1 以内，一个材质一套 UV0，不用 UDIM。
- 材质越少越好：身体 1–3 个，手臂每块网格 1 个。多个小材质合成一张图集。
- 没有金属度 / 粗糙度贴图时，材质名里带类型词，平台按词给预设：`metal / armor / steel`（金属）、`skin / face / head`（皮肤）、`cloth / coat / pants`（布料）、`glass / gem / eye`（光亮）。
- 贴图跟模型一起交，不要引用别处的文件。

## 5. 交付清单

- 手臂：一个 FBX（68 骨骨架 + 2 块拿枪手网格 + 可选大件网格 + 各状态的 Action），贴图。
- 身体：一个 FBX（Biped 骨架 + 身体网格，可选自己的动作），贴图。
- 图标 PNG（可选）：头像、选人大图、锁定图、祝福图标、三棵觉醒树图标，尺寸照 `examples/example_brawler/assets/pugilist/icons/`。
- 一张说明：每个材质用哪几张贴图、哪个材质要法线贴图或自己的 shader、哪块网格是大件。

交之前自查：

1. 所有缩放是 1，骨名和层级与模板一致。
2. 拿枪的两块手只蒙了手、手指和扭转骨，没有小指骨、没有 Nub 权重。
3. 手臂动作只有旋转帧。
4. 每个材质有底色贴图，没有透明贴片。
5. 身体脚底在原点、脸朝 +Z。

## 6. 验证状态

- 模板格式（本文的要求）是示例拳师实际在用、进过游戏的路径；发白、描边粗、拿枪手变细、手伸太远这几条都来自实机反馈（replace_model.md 第 3.1 节）。
- 身体：把"按本文骨架绑好的 FBX"转成构建规格的通用入口还没有做，按本文骨架直接建的外部身体没有端到端跑过；现有的规格来源只有示例的脚本人偶和 Mixamo 人偶转换脚本（`build_body.sh --basic / --ybot`），起始场景 `herobody start` 依赖已有的身体规格目录。
- 任意骨架导入（自动改绑、保留作者骨架的重定向）做过一版，只离线通过、没有实机验证，已移除，不再支持。
- 自制动作（技能手外部 FBX、身体 `--anim` / `--anim-dir`）只离线核对过，没进游戏看过。
- 尺寸与面数是建议值：3 万三角形来自原版英雄量级，1024 / 2048 来自构建入口缺省与原版身体贴图，没有做过性能实测。
