---
name: gfmod-modeling
description: 给 GFMod 英雄或怪物做模型、或向建模的人提要求、或验收别人交来的模型时使用——建模规范（单位与坐标、缩放、权重、法线与 UV、shader 限制、PBR 贴图命名、面数与尺寸、交付清单与自查）、第三人称全身的骨骼约定（Biped 命名 61 个节点、照模板英雄 110 的名字 / 父子关系 / 静止旋转、挂点 Prop1 / Prop2 / Footsteps）、第一人称双臂的骨骼约定（原版 101 技能手 68 根骨、拿枪手两块网格与每侧 17 根蒙皮骨、大件网格、不刷 Nub）、自制动作的规则，以及骨架不合规时的处理。英雄模型只收按游戏骨架绑定的，不做任意骨架导入、改绑或重定向；怪物可以用自有骨架与自有动作，但本体预制体要照怪物约定（根上 Animator / AnimCtrl / HitedShakeCtrl、MonsterHp 节点、层 11 的命中碰撞体与部位 tag、Animator 参数名、体型 body 与死亡方式 client）。
---

# 建模规范（英雄模型；怪物见末尾「怪物」）

先读 `gfmod-workflow`。路径相对 `modkit/skills/gfmod-modeling/`。把模型装进 mod、打包、核对、装机看 `gfmod-hero`（怪物看 `gfmod-monster`）；这里只管**模型本身要做成什么样**。

## 硬规则

1. **只收游戏骨架**。一个英雄交两套模型，分开做、分开交：第三人称全身、第一人称双臂。骨名、父子关系、静止姿态严格照模板，核对不过构建就失败（`gfassets.herocheck` / `gfassets.herocheck_body`）。
2. **平台不接任意骨架**，不做自动改绑、骨骼映射、运行时重定向或 IK 适配，也不要为某个素材去加。素材骨架不合规：退回给建模的人照本文改，不在工具这边绕。
3. 动作可以自制，也可以不做（用平台自带的）。自制动作做在同一副模板骨架上。
4. 用户提供的模型、贴图不入库；命名里不出现其它作品的角色名或素材名。

| | 第一人称双臂 | 第三人称全身 |
|---|---|---|
| 出现在 | 拿枪时的手、技能手 | 队友、组队大厅、结算、主界面、选人 |
| 骨架 | 原版 101 技能手的 68 根骨，**名字 / 层级 / 静止姿态全部照抄** | Biped 命名的 61 个节点，**名字 / 层级 / 静止旋转照抄，骨长按自己的模型** |
| 比例 | 模板比例（约真人的 1.7–1.8 倍），网格去贴骨架 | 真人比例，身高约 1.6–1.9 m |
| 严格程度 | 高：网格会被游戏按骨名搬到每一把枪上 | 中 |
| 骨架表 | [reference/fpp_arms.md](reference/fpp_arms.md) | [reference/tpp_skeleton.md](reference/tpp_skeleton.md) |

两副骨架都叫 `Bip001…`，但**不是同一副**：锁骨的父骨、手指节数、`Prop1 / Prop2` 的位置都不同，不能把一副直接当另一副用。

## 建模规范（两套通用）

- **单位与变换**：单位米；导出前对骨架和网格 Apply All Transforms，所有骨和网格节点的缩放都是 1。
- **坐标**：Unity `(x, y, z)` 对应 Blender `(−x, −z, y)`；FBX 导出 `axis_forward=-Z`、`axis_up=Y`、比例 1。人物脸朝 Unity 的 +Z，左臂在 −X 一侧。
- **文件内容**：只留一个骨架和要用的网格。删掉灯光、相机、道具、控制骨、IK 骨、物理骨。
- **权重**：每个顶点最多 4 个骨权重；末端 `…Nub` 骨和挂点不刷权重。
- **法线与 UV**：带法线和 UV0；法线在硬边、UV 缝处保持连续（平滑或加权法线），否则描边会断成一段一段。UV 在 0–1 以内，一个材质一套 UV0，不用 UDIM。
- **不支持**：形态键（blend shape）、布料 / 物理骨、额外的骨。披风、头发、裙摆的权重刷到最近的身体骨上，或者不做。
- **shader**：不用自己写，材质用 Blender Principled BSDF 或 Unity Standard 接好贴图即可，平台换成游戏的角色 shader。由此带来的限制：
  - 没有法线贴图（细节做进模型或画进底色；一定要的材质指定用 `M1/TempCharacter`）；
  - 没有 alpha 裁剪（头发、睫毛、镂空做成实体，不用透明贴片）；
  - 自发光没有自己的颜色（颜色 = 底色 × 发光遮罩）；
  - 描边沿法线外扩：身体 0.015 m、第一人称手臂 0.004 m，薄片和内凹尖角处法线要平滑；
  - 用金属度 / 粗糙度流程。
- **贴图**：每个材质交常规 PBR 贴图，文件名带类型（`<材质名>_basecolor.png`、`_metallic`、`_roughness`、`_ao`、`_emission`、`_normal`；也认 ORM / MRA / MaskMap），PNG 或 TGA，边长是 2 的幂。只有底色必需。
  手臂 1024、身体 2048（建议值）。材质越少越好：身体 1–3 个，手臂每块网格 1 个。
- **面数**：身体建议 3 万三角形以内。

shader 接口、贴图来源命名表、材质预设的完整说明：[modeling_requirements.md](../../docs/modeling_requirements.md) 第 3、4 节，[gfmod-hero 的 replace_model.md「2.1 材质」](../gfmod-hero/reference/replace_model.md)。

## 第三人称骨骼约定

完整的 61 个节点（名字、父节点、静止局部旋转）：[reference/tpp_skeleton.md](reference/tpp_skeleton.md)。

- **层级**：`All_Root` → `Bip001` → `Bip001 Pelvis` → 两条腿 + `Bip001 Spine` → `Bip001 Spine1` → 两条手臂 + `Bip001 Neck` → `Bip001 Head`。
- **照抄的**：61 个节点的名字、父子关系、每根骨的静止局部旋转（动作从模板 110 只搬旋转，静止旋转不对动作就歪）。
- **按自己模型的**：骨长（局部位置）。110 是 Q 版比例，不要照它的骨长。身高按真人，脚底在原点。
- **与常见人形骨架（Mixamo、Rigify、UE Mannequin）的差别**，建模时就按游戏的来：

  | 部位 | 游戏骨架 |
  |---|---|
  | 脊柱 | 只有两节 `Spine`、`Spine1`，再接 `Neck`、`Head` |
  | 手指 | 四根：拇指 `Finger0`、食指 `Finger1`、中指 `Finger2`、无名指 `Finger3`；每根两节（`Finger0`、`Finger01`）加末端 `Finger0Nub`。没有小指，权重并到无名指 |
  | 脚 | `Foot` → `Toe0` → `Toe0Nub`，脚趾只有一根 |
  | 扭转骨 | 前臂 `ForeTwist` → `ForeTwist1`（挂在上臂下）；上臂 `LUpArmTwist` → `LUpArmTwist1`（挂在锁骨下，名字里 `L` / `R` 后没有空格） |
  | 锁骨 | `L/R Clavicle` 挂在 `Spine1` 下 |

- **挂点**（不刷权重，位置和轴向照模板）：
  - `Bip001 Prop1`：右手武器，在 `Bip001 R Hand` 下，局部位置 0；
  - `Bip001 Prop2`：左手，在 `Bip001 L Hand` 下，局部位置 0；
  - `Bip001 Footsteps`：在 `Bip001` 下。
  mod 英雄不在游戏的握持修正表里，武器直接按预制体的局部变换挂在 `Prop1` 上，所以 `Prop1 / Prop2` 的轴向错了枪就拿歪（依据：`modkit/docs/hero_from_scratch.md` 第 9 节）。
- **游戏按名字找的节点**：`Bip001 Prop1`、`Bip001 Prop2`、`Bip001 Head`、`Bip001`；名字以 `_Alpha` 结尾的网格进半透明分组。其余预制体节点（`LookRoot`、`TeamIcon`、胶囊体、Animator）由构建入口生成，建模不用做。

## 第一人称手臂约定

完整的 68 根骨（名字、父骨、静止局部位置与旋转、哪些蒙皮）：[reference/fpp_arms.md](reference/fpp_arms.md)。起点不要自己建骨架，用导出的参考：

```bash
modkit/sdk/gfmod export hand 101 -o <目录>    # skeleton.json、poses.json、blender_skeleton.py、原版手臂网格
```

- **骨架**：68 根骨全部照抄，静止关节位置与 `skeleton.json` 的偏差不超过 2 mm；骨的朝向 / roll 不限。它是一副完整的 Biped（有腿、有头），但只有手臂这一段会被蒙皮。
- **手臂去贴骨架**：模板上臂 0.552 m、前臂 0.448 m。比例不同的手臂缩放**网格**去对齐手腕和指根，不改骨长。
  原因：持枪时武器动作给手臂骨打了恒为模板骨长、缩放 1 的曲线，自己骨架上的缩放到武器上会被还原，手就变细或错位。
- **手指**：四根，每根三节（`Finger0 / 01 / 02` + `Finger0Nub`）。没有小指骨，小指并到无名指，或做成连指手套。
- **三块蒙皮网格**，都是根节点的直接子节点：
  - `hero_fpp_<Career>_A_L`、`hero_fpp_<Career>_A_R`：平时拿枪看到的手，游戏按骨名把它们搬到每一把武器上。只蒙每侧 17 根骨：手、12 根指骨、4 根扭转骨（上臂 / 前臂的蒙皮分给 `UpArmTwist / UpArmTwist1`、`ForeTwist / ForeTwist1`）。
    只放手套和细臂，外形不要比原版手臂大多少，否则在武器上会被视锥剔除或穿模。
  - 大件（拳套、臂甲、护盾）单独一块网格，名字自定，只在技能手里显示，不会上到武器。
- **只切前臂到手指这一段**，第一人称看不到别的。几何离相机原点 0.1 m 以上（近裁面）。
- **`…Nub` 不刷权重**：有的武器骨架没有它，带了权重骨骼数组会错位。

## 自制动作

- **技能手**：每个状态一个 Action，名字等于状态名；状态清单、时长、接谁由 mod 的 `model.json` 的 `hand.states` 和构建描述定。手臂骨（肩以下）只打旋转帧，不移动、不缩放；循环状态首末帧一致（手的位置差 ≤ 1 mm、朝向差 ≤ 0.5°）。
  持枪时的手部动作是每把武器自带的，不用做也改不了。
- **身体**：可以不交，缺省从 110 转 29 个动作。自己做的 Action 名用 clip 键或 `<角色>.<键>`；只能覆盖现有的 29 个键，不能加状态或层；只保留旋转（加根的位移），骨骼缩放与骨长变化会被丢掉；循环动作首末帧一致、原地不位移。
- 步骤、键表、检查项：[gfmod-hero 的 animation.md](../gfmod-hero/reference/animation.md)、[hero_animation.md](../../docs/hero_animation.md)。

## 交付与自查

交付：手臂一个 FBX（68 骨骨架 + 2 块拿枪手网格 + 可选大件网格 + 各状态的 Action）与贴图；身体一个 FBX（Biped 骨架 + 身体网格，可选自己的动作）与贴图；可选的图标 PNG；一张说明（每个材质用哪几张贴图、哪个材质要法线贴图或自己的 shader、哪块网格是大件）。

交之前逐条查：

1. 所有缩放是 1；骨名和层级与骨架表逐个一致，没有多余的骨。
2. 身体：静止局部旋转照表，脚底在原点，脸朝 +Z，`Prop1 / Prop2` 在手骨下且没有权重。
3. 手臂：静止关节与 `skeleton.json` 偏差 ≤ 2 mm；拿枪的两块手只蒙了每侧那 17 根骨，没有 Nub 权重。
4. 手臂动作只有旋转帧；循环动作首末帧一致。
5. 每个材质有底色贴图，没有透明贴片，没有形态键。

平台的核对在构建时自动跑，也可以单独对着包跑（需要 UnityPy）：

```bash
PYTHONPATH=modkit/assets python3 -m gfassets.herocheck_body <身体包> <预制体名前缀>
modkit/sdk/gfmod build <mod 目录>            # 英雄模型目录的全部核对；--preview-materials 另出材质对比图
```

## 怪物（自有骨架、自有动作）

怪物和英雄不同：游戏不按骨架驱动怪物，骨骼的名字、数量、层级都自由，动作也可以全是自己的。**约定只管本体预制体**，正文在 [monster_modeling.md](../../docs/monster_modeling.md)（不另抄一份）。要点：

- 用平台的 Unity 工程（`modkit/unity/GFModAssets`，带游戏脚本桩与游戏的 tag / 层表）做预制体。推荐**从零的模型**：`model.json` 不写 `motion`，`bundle.prefabs` 按角色给预制体（`body` 本体必填，死亡方式 1 / 2 要 `dead` 布娃娃 / 碎块，可选 `gallery` / `slay` / `unbalance`），不借任何原版怪物的模型；也可以写 `motion`、以 `motion` 号为键替换原版模板的本体（没写的照抄 `motion`）。
- **必需**（`gfmod build` 读包核对，缺了构建失败）：根上 `Animator`（带 controller）、`AnimCtrl`、`HitedShakeCtrl`（或 `HeadShakeCtrl`）；`MonsterHp` 节点；至少一个层 11（Monster）的命中碰撞体；tag 都在游戏 TagManager 里。
- **建议**（只提示）：`MaterialCtrl` 列全渲染器（受击闪光、死亡溶解）、`CenterPoint`、`aimat`（层 17、tag AccAim）、`move`（层 15）、弱点碰撞体 `Monster_Weakness`、每层一个 `DefaultResetState`、游戏按名字设的 Animator 参数（`IsMove`、`Speed`、`LightHit`、`HitWeakness`……）。
- 体型（碰撞胶囊、寻路半径、跳跃 / 躲避时间、头顶高度）写 `model.json` 的 `body`，死亡方式 / 命中材质写 `client`；从零的模型 `body` 六项与 `client.die_type / delay_die / delay_destroy` 必填。`die_type: 0`（死亡动作 + 溶解）不用附属预制体；写了 `motion` 的建议再加 `"ragdoll": false`。
- 动作长度要与数值对得上：技能动作 vs 技能节点时长、受击 vs `ThumpFrame`、跳跃 vs `body.jump`。

## 现状（如实）

- 本文的模板格式是示例拳师在用、进过游戏的路径；发白、描边粗、拿枪手变细、手伸太远的处理见 [replace_model.md](../gfmod-hero/reference/replace_model.md) 的常见问题。
- 把"按本文骨架绑好的身体 FBX"直接转成构建规格的通用入口还没有做；现有的身体规格来源只有示例的脚本人偶和 Mixamo 人偶转换脚本（`build_body.sh --basic / --ybot`）。
- 自制动作只离线核对过，没进游戏看过。面数与贴图尺寸是建议值，没有做过性能实测。
- 怪物的预制体约定与核对只离线通过；自有骨架的怪物资源包从没进过游戏（实机要看的见 monster_modeling.md 第 9 节）。
