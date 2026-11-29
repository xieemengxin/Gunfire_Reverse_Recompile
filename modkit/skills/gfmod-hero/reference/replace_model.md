<!-- 从仓库根 AGENTS.md 移来（单一来源：替换英雄模型的流程只写在这里）。路径相对仓库根。 -->
# 替换英雄模型（以示例拳师为例）

## 边界（先看）

- 替换模型**只改模型资源与模型目录**：用户自己的素材、`modkit/dev/build/` 下的产物、`assets/pugilist/` 下的可选包、本地 `model.json` 里登记可选包的条目（不提交）。
- **不改平台代码**：`modkit/loader/`、`modkit/runtime/`、`modkit/sdk/`、`modkit/unity/` 的构建入口、`modkit/assets/` 的工具。遇到看起来是平台的问题（加载失败、shader、骨架核对过不了、构建入口报错），**停下来报告现象与日志**，交给平台维护者修，不要自己绕。
- 材质的 shader 不需要在材质上做任何标记：加载器按 `model.json` 包条目的 `shader` / `materials` 换（缺省角色 shader）。`Material.GetTag` 在游戏里被裁剪了，用材质 tag 带信息的方案不可行。
  只能写游戏 shader 表（`modkit/sdk/gfmod_sdk/data/game_shaders.json`）里的名字；要自己的 shader 走注册（`modkit/docs/hero_from_scratch.md` 第 7 节「材质与 shader」），那属于平台 / 示例层面的工作，不在替换模型的范围内。

## 0. 先读这些

| 文件 | 内容 |
|---|---|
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

**不要改** `brawler.py` 里的技能逻辑和 `model.json` 里 `hand.states` 的状态名：技能通过这些状态名驱动手部动作。新手臂必须提供同名的 16 个状态（见第 3 节）。

## 2. 换第三人称身体

管线：用户模型 → Blender 改绑到 Biped 命名的骨架 → 搬原版 110（千岁）的动作（只搬旋转） → Unity 生成 5 个预制体 → 打包。

一条命令：
```
modkit/examples/example_brawler/tools/build_body.sh --ybot <模型.fbx>
```
`--ybot` 这条路由 `tools/bl_ybot_rebind.py` 完成改绑，它**按 Mixamo 的骨骼命名**（`mixamorig:Hips`、`mixamorig:LeftArm`……）做对应。用户的模型如果是别的骨架：

1. 输入可以是 `.blend`：先在 Blender 里打开，确认是一个人形网格 + 一套骨架（armature），删掉无关物体（灯光、相机、场景道具、额外的展示用对象），应用缩放，导出 FBX（只导出网格和骨架）。
2. 骨骼命名不是 Mixamo 的，二选一：
   - 在 Blender 里把骨骼改名成 Mixamo 的名字（脊柱、四肢、手指逐根对应），再导出；
   - 或者在 `bl_ybot_rebind.py` 的对应表（`MAP` / `WMAP` / `JMAP` / `AMAP` / `CHILD`，约第 86–125 行）里加一套这个骨架的名字。改脚本的话要保持对 Y Bot 的行为不变。
3. 对应关系的要点（来自现有表）：骨盆 → `Bip001 Pelvis`；三段脊柱并成 `Bip001 Spine`/`Spine1`；肩/上臂/前臂/手 → `Clavicle`/`UpperArm`/`Forearm`/`Hand`；大腿/小腿/脚/脚趾 → `Thigh`/`Calf`/`Foot`/`Toe0`；手指 1–3 节对 `Finger0..3`，小指并入无名指；没有对应的骨（扭转骨、配饰骨）的权重并到最近的父骨。
4. 模型若带不随骨架走的配件（武器、背饰、披风物理骨），要么删掉，要么把它们的顶点权重刷到最近的身体骨上。
5. 多张贴图：构建规格（`tools/bodyspec.py`）的材质 `texture` 是漫反射（`_MainTex`），另可带 `textures: [{slot, file}]` 接游戏角色 shader 的其余贴图槽
   （`_EmissionMap` 自发光、`_MetallicGlossMap`、`_OcclusionMap`；只接规格目录里存在的文件，接了自动开对应关键字，规则见 `GFModAssets/Assets/Editor/GFModMaterials.cs`）。
   `M1/Character` 没有法线贴图槽（`TempCharacter` 有 `_BumpMap`）。多材质的模型要么在 Blender 里合并成一张图集，要么在规格里写多个材质。
6. 面数：身体建议控制在 3 万三角形以内（原版英雄量级），多了在 Blender 里减面。

产物：`assets/pugilist/body/pugilist_ybot.bundle`。`model.json` 里它是 `"optional": true` 的一项，存在时优先于基础版，不存在时回退到基础版；可选包**不计入 mod 指纹**，所以不用入库。如果要换一个文件名，在 `model.json` 里加一项同样结构的可选条目。

核对：
- `python3 -m gfassets.herocheck_body <包> pugilist`（构建脚本会自动跑）；
- 预览图：`modkit/dev/build/pugilist_body/renders/<版本>_stand.png`、`_poses.png`。**看图**确认站立、跑、倒地、爬、救人、结算动作没有严重扭曲，比例正常，人物朝向正确。

已知限制：站位按角色在 `gfassets.herobody.ROLE_SPECS` 里对齐；新模型身高差别大时，主界面/选人的站位可能要在那里微调。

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
- 材质换成哪个游戏 shader 由 `model.json` 的包条目决定：缺省 `Lightweight Render Pipeline/M1/Character`；个别材质要别的，写 `"materials": {"<材质名>": "<shader 名>"}`（名字要在游戏 shader 表里）。
  工程里材质用同名替身（`Assets/Shaders/Placeholders/`，属性表照抄游戏的），贴图槽名与游戏 shader 一致（`_MainTex`，自发光 `_EmissionMap`）；构建描述 `materials[]` 的写法见 `README_arms.md`「Unity 构建入口」。
- 状态机：16 个状态，名字必须和 `model.json` 的 `hand.states` 一致：
  `Hidden`（默认，手在相机后下方，看不见）、`Enter`、`FormIdle`、`CannonFire`、`ChargeStart`、`ChargeLoop`、`Punch`、`Uppercut`、`SlamRaise`、`SlamHold`、`SlamLand`、`UltRise`、`UltHover`、`UltDive`、`UltLand`、`Exit`。各状态时长、是否循环、下一个状态见 `README_arms.md` 的表。每个 clip 要打满 68 根骨，并带渲染器开关曲线（`Hidden` 里拳套关、普通右手开；其余状态相反）。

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
- `GFDIAG hand-anim no-animator` / `inactive` 不应出现。

游戏启动后会停在公告页，需要用户手动点"确认"进大厅；之后的实机检查（第一人称手、变身动作、选人界面、结算、主界面）交给用户。截图诊断：在 `BepInEx/gfmod/` 下建空文件 `shot`，游戏会定时存图到 `BepInEx/gfmod/shots/`。

## 6. 完成标准

- 身体：预览图正常，选人界面、主界面、结算能看到新模型，站位不偏。
- 手臂：联系表正常，`arms_check.py` 通过；实机里拿各种枪时手没有错位、拉伸或消失；变身后各技能的手部动作正常，打断后能复位。
- 离线测试不退化：`python3 -m pytest modkit/runtime/tests -q`、`cd modkit/sdk && python3 -m pytest tests -q`、`modkit/loader/build.sh`（`0 Error(s)`）、`cd modkit/loader.tests && dotnet run`（`ALL PASSED`）。
- 改了工具脚本（`bl_ybot_rebind.py`、`bodyspec.py`、构建入口等）的话，同步更新对应的 README。
