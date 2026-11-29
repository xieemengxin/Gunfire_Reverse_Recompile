# 拳师第三人称身体与展示模型

一个资源包里 5 个预制体（地址即名字），供英雄模型目录（`model.json`，`kind: "hero"`）按角色登记：

| 地址 | 角色 | 游戏里谁用 | 结构要点 |
|---|---|---|---|
| `pugilist_teammate` | `teammate` | 队友模型；本地主控的隐藏子节点 `TPSModel` | 根 [Animator, AnimCtrl(Center=Spine1, WeightOffset 0.05), MaterialCtrl, Rigidbody(kinematic, 75, drag 10, constraints 122), CapsuleCollider(r 0.5, h 1.6, y 0.83)]，layer 13，tag "Third person"(20022)；子节点 `LookWarPivot` `LookRoot` `TeamIcon` `All_Root`(→`Bip001`…，含 `Prop1/Prop2/Head/Spine1`) 与身体 SMR |
| `pugilist_body` | `body` | 组队大厅 / 赛季页 | 根 [Animator(默认待机), MaterialCtrl, CapsuleCollider(h 2), AniHeroRandomStateCtrl(trigger/action/type)]，根绕 Y 180°，layer 9 |
| `pugilist_show` | `show` | 结算 | 根（无 Animator）→ 第 0 个子节点 [Animator：Trigger `Win`/`Lose`；Idle→Win(循环) / Lose→LoseLoop] |
| `pugilist_show_home` | `show_home` | 主界面 | 根 → 第 0 个子节点 [Animator，单状态循环]，子节点是酒馆里的世界坐标（照 110）；站位对齐 110 在主界面实际站的地方 |
| `pugilist_selecthome` | `selecthome` | 选人 | 根 [Animator，单状态循环]，根是单位变换；脚点在根原点、脸朝根的 +Z（槽位由加载器建） |

骨架是 3ds Max Biped 命名（`All_Root`(绕 Z -90°) / `Bip001` / …），每骨局部旋转（绑定姿势）照抄模板英雄 110 千岁，骨长是自己的。
动画是 110 的原版 clip 转换来的："只搬旋转"——保留全部旋转曲线，`Bip001` 的位置乘骨盆高度比 k，`Prop1/Prop2` 与 `All_Root` 的位置原样保留，
其余位置（= 110 的 Q 版骨长）和全部缩放丢掉（依据见 `modkit/dev/build/research_shell/body/NOTES.md`）。

队友 controller：原版队友 controller 的 31 个参数（名字 / 类型 / 默认值照抄，`WeaponType` 默认 1201，`IsAlive` 默认 true），两层：
- `GunPose`：`Pistol`（默认）/ `AR` / `SwordMove`，各是 `MoveDirX`/`MoveDirY` 的 2D 混合树（跑 F/R/B/L + 站立，位置照 110）；AnyState 按 `WeaponType` 切换（1201 手枪、1001 步枪、>1600 近战；弓 1505/1510/1516、矛 1213 没转换专用动作，用 AR）。
- `All Override_Die`：`null` → `down`（`IsAlive` 为否）→ `dying`（循环）⇄ `crawl`（`IsMove`，四向混合树）→ `ReliveHelp`（`IsAlive` 为是）→ `null`；`Rescuing` → 救人 start/loop/end。转换时长、exit time、Write Defaults 照 110_teammate。

两个版本，同一套构建脚本、同名预制体，只有身体网格不同：

| 版本 | 身体 | 产物 | 入库 |
|---|---|---|---|
| 基础版 | `body_mannequin.py` 生成的原创简易人偶：各骨刚性绑定的方块，深灰 + 橙色；骨长是手写的通用 1.8 m 人体比例 | `assets/pugilist/pugilist_body_basic.bundle` | 是 |
| Y Bot 版 | mixamo 的 Y Bot 改绑到同一套 Biped 骨架（`bl_ybot_rebind.py`） | `assets/pugilist/body/pugilist_ybot.bundle` | 否 |

## 重建

```
tools/build_body.sh --basic
tools/build_body.sh --ybot "<下载的 Y Bot.fbx>"
```

选项：`--hero-sid N`（`AniHeroRandomStateCtrl` 的 actionSID，默认 0；我们的 `_body` controller 默认状态就是待机，这一项只是占位）、`--no-render`、`--skip-unity`。

需要：
- 本地游戏资源包索引（`python3 modkit/assets/gfassets.py index`）与 UnityPy：clip 与模板骨架从本地游戏文件读，每次重建现转；
- Blender（Y Bot 版改绑与预览渲染）；
- 装了 Unity 2018.4.36f1 的 Windows 机：默认 ssh 主机 `CFT-Win`、G 盘共享挂在 `/Volumes/192.168.100.249`、工程副本 `G:\gfmod_unity\hero_body_proj`、任务目录 `G:\gfmod_build\pugilist_body_<版本>`。
  用环境变量 `GFMOD_UNITY_HOST` / `GFMOD_UNITY_SMB` / `GFMOD_UNITY_WIN` / `GFMOD_UNITY_EXE` / `GFMOD_BODY_PROJ` 改。

步骤（脚本里依次做）：
1. `python3 -m gfassets.herobody template` → `modkit/dev/build/pugilist_body/template.json`：110 的骨架（`All_Root` 及以下 61 个 `Bip001*` 节点的局部变换）、骨盆高度、5 种预制体的摆放（根 / Animator 节点变换、层、tag；选人的根换成单位变换，队友的根位置清零）。
2. 身体规格目录 `modkit/dev/build/pugilist_body/<版本>/spec/`（格式见 `bodyspec.py`）：`body.json`（骨架局部 TRS、网格元信息、材质）、`mesh.bin`、贴图、`layout.json`。
3. `python3 -m gfassets.herobody clips` → `spec/clips/<名字>_<角色>_<键>.anim` 与 `manifest.json`（31 个 clip：队友 25 个——手枪 / 步枪 / 近战的站立与四向跑、倒地 / 濒死 / 爬 / 起身 / 救人；结算 win / lose / lose 循环；大厅、主界面、选人各一份待机）。每个角色的站位修正叠在该角色全部 clip 的 `All_Root` 曲线上（见下节），`manifest.json` 的 `placement` 记修正前后的脚点与朝向。
4. 同步 Unity 工程与规格目录到 Windows 机，跑 `-executeMethod GFModHeroBodyBuild.Run -gfmodBodySpec … -gfmodOut … -gfmodName …`（`modkit/unity/GFModAssets/Assets/Editor/GFModHeroBodyBuild.cs`）：
   按规格建 Transform 树、网格（bindpose 在 Unity 里由骨骼世界矩阵求逆）、材质（替身 shader `Lightweight Render Pipeline/M1/Character`，打包时丢弃，加载器按名字换回）、5 个 controller、generic Avatar、5 个预制体，打包。
   生成物在工程的 `Assets/GFModHeroBodyGen/`（每次重建；只该出现在 Windows 上的工程副本里）。工程的 `ProjectSettings/TagManager.asset` 带游戏的整份 tag 列表，"Third person" 才会是 20022。
5. `python3 -m gfassets.herocheck_body <包> pugilist`：离线核对（`check_body_prefab`）。
6. `body_preview.py`：从包里读骨架、网格、bindpose 与 clip，按 clip 摆姿势做蒙皮，Blender 渲正面 / 侧面（开背面剔除），拼成
   `modkit/dev/build/pugilist_body/renders/<版本>_stand.png`（绑定姿势 + 持枪站立）与 `<版本>_poses.png`（跑、倒地、濒死、爬、救人、待机、结算）。

## 站位

原版每种预制体的根 / Animator 节点偏移，是和该英雄**自己这个角色的 clip** 里的位移配套的：例如 110 的选人根偏移 (-1.282, -0.304, 0.137) yaw -90°
配合 `110_Select_Home+` 里 `Bip001` 的补偿位移，把千岁放回槽位；主界面子节点 (28.844, 1.525, 26.144) 配合 `110_Show_Home` 里 `Bip001` 的常量位移，
把千岁放到 (26.98, 1.93, 24.29)（离子节点 2.8 m、高 0.4 m）。我们的大厅 / 主界面 / 选人用的是同一份待机（`110_Show_02` 转来），没有这些位移；
另外 `Bip001` 位置按 k 放大，水平偏移也跟着放大。所以每个角色单独对齐站位（`gfassets.herobody.ROLE_SPECS`）：

- 站位 = 参考 clip 第 0 帧的脚点（双脚踝与脚趾关节的水平中点、地面高度）与朝向（头骨的正前方）；
- 目标：队友 / 大厅 / 结算 / 主界面 = 110 用它自己这个角色的 clip 时在预制体父节点下的站位（队友按"相对根"取，根位置由代码定）；
  选人 = 根原点、朝 +Z（加载器自己建槽位，把预制体根放在脚点、朝向镜头），根是单位变换；
- 修正是一个常量刚体变换（绕脚点转 + 平移），叠进该角色全部 clip 的 `All_Root` 曲线（原版结算 clip 本来就用 `All_Root` 摆放角色），
  同一 controller 内各 clip 之间的衔接不变；预制体节点的变换照 layout。

基础版的修正量（Y Bot 版相近）：

| 角色 | 参考 | 修正前脚点 / 朝向 | 目标脚点 / 朝向 |
|---|---|---|---|
| teammate | 手枪站立 | (0.028, -0.036, -0.615) / -1.5° | (0.017, -0.007, -0.281) / -1.5°（110 站在根后方 0.28 m） |
| body | 待机 | (0.184, -0.027, 0.133) / 173.1° | (0.092, -0.001, 0.060) / 173.1° |
| show | 结算 win | (0.626, -0.794, 4.109) / 168.5° | (0.524, -0.809, 4.030) / 168.5° |
| show_home | 待机 | (29.049, 1.498, 26.242) / -176.7° | (26.981, 1.926, 24.285) / 48.6° |
| selecthome | 待机 | (-0.184, -0.027, -0.133) / -6.9°（根照抄 110 时：(-1.15, -0.26, -0.05) / 约 -97°） | (0, 0, 0) / 0° |

`herocheck_body` 对选人另查：根（以及带 Animator 的第 0 个子节点）是单位变换，默认 clip 第 0 帧脚点离原点不超过 5 cm、头朝向偏离 +Z 不超过 5°。
预览 `renders/<版本>_selecthome.png` 按预制体自己的根变换摆放，地上红十字是根原点、蓝箭头是 +Z（俯视图画面上方 = +Z）。

图标：`python3 tools/make_icons.py`（Pillow，原创，拳套剪影）→ `assets/pugilist/icons/`。

## 外部动作（覆盖同名 clip）

动画师在我们的 Biped 骨架上做的动作按 clip 键覆盖转换来的 clip，没给的键照旧用转换的。约定、29 个键的清单、Unity 里怎么做见
[`modkit/docs/hero_animation.md`](../../../docs/hero_animation.md) 第 2 节。

```
PYTHONPATH=modkit/assets python3 -m gfassets.herobody start --body <spec>/body.json -o <目录>   # 起始素材：body_start.blend、键表、参考 .anim
tools/build_body.sh --basic --anim <body_anim.fbx>          # Blender 起始场景里做的（每个键一个 Action）
tools/build_body.sh --basic --anim-dir <目录>               # 现成的 .anim（<键>.anim 或 <角色>.<键>.anim，例如 Unity 2018.4 里做的）
```

- `--anim` 与 `--anim-dir` 可以一起给，同一个键只能出现一次；名字写 `<角色>.<键>` 只覆盖那个角色。
- 覆盖的 clip 与转换的走同一条路：只搬旋转（位置只留 `Bip001` / `Prop1` / `Prop2` / `All_Root`），循环设置照模板，最后叠该角色的站位修正（`All_Root` 不用动）。
- 检查：曲线路径都在骨架里；循环 clip 首末帧一致（≤ 2°、1 cm）；`Bip001` 原地（循环一圈净位移 ≤ 0.1 m，离第 0 帧 ≤ 1 m，一次性 ≤ 3 m）。
- `manifest.json` 里覆盖的项 `"override": true`，`source` 是 `fbx:<动作>` / `anim:<文件>`。
- `--basic` 会覆盖入库的基础版包：试验时用 `GFMOD_BODY_WORK=<别的目录>`，事后还原入库的包。
- 自测：`python3 tools/body_anim_selftest.py`（不经 Unity；需要游戏资源包索引与 Blender）。

## 为什么 Y Bot 版不入库

Y Bot 是 Adobe Mixamo 的第三方素材。它可以用在作品里，但不能把模型本身（包括转换后的网格、打进资源包的网格）当素材再分发。
所以仓库里只放转换脚本：使用者自己从 Mixamo 下载 Y Bot（FBX），本地跑 `build_body.sh --ybot` 生成 `assets/pugilist/body/pugilist_ybot.bundle`；
`body/` 目录不入库，模型目录里这个包登记为 `optional`，不存在就只用基础版。读 FBX 时按不可信数据处理：先拷进工作目录，Blender 用 `-b --factory-startup` 打开。
基础版人偶不从 Y Bot 派生任何数据（骨长是手写的），只用了模板 110 的骨骼局部朝向。

## 已知问题

- 跑步是 110 原版的"弹跳跑"：原版 clip 里跑步周期中段双脚离地约 0.24（110 自身尺寸），按 k≈2.4 放大后约 0.55 m。原版英雄本身就这样，不是转换造成的。
- `Bip001` 的位置整体按 k 放大，clip 内的水平位移也跟着放大（例如结算 lose、倒地向前扑的幅度）。站位已按上节对齐到 110，但同一 controller 里不同 clip 的水平偏移原本就不一致（110：站立 -0.23、近战 / 爬 0、濒死 -0.5），放大后差得更多：持枪站立对齐后，近战站立的身体会比它靠前约 0.5 m。
- 基础版材质只带 `_MainTex`（色块贴图）和 `_Color`。替身 shader 的属性表照抄游戏的 `M1/Character`（`gfassets.shaderinfo placeholder` 生成），
  规格里材质另写 `textures: [{slot, file}]`（如 `_EmissionMap`）、`colors`、`floats` 就会随材质带进包里（只接存在的文件，接了自发光贴图自动开 `_EMISSION`）；
  `shader` 可写别的游戏 shader 或 mod 自带的（`shader_sources` 列源文件），两类 shader 见 `modkit/docs/hero_from_scratch.md` 第 7 节。
- 结算 clip 用 `All_Root` 把角色摆到结算场景里的位置（对齐 110 的脚点）；身高 1.8 m 比 110 高，镜头构图可能切到头。主界面同理（站在 110 的位置，人比 110 高）。
- 没挂 AimIK（瞄准时不扭脊柱）；没有原版的第二渲染器 `_Alpha`（`M1/Depth`，穿墙描边），工程里没有它的替身 shader。
- clip 的事件（脚步声等）丢掉了：接收函数在原版预制体的其它组件上（MAEvent 等），新预制体没有时会报 "no receiver"。
- 弓 / 矛没有专用的移动动作（用 AR 的）；开火后坐、换弹、跳跃、近战 / 弓 / 矛的攻击层没做。
- 没在游戏里看过；结构按 IDA 里确认过的查找规则与 110 原版预制体对齐，离线核对通过。
