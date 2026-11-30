# 拳师（英雄 540）第一人称手臂：资源管线

产物是 `../assets/pugilist/pugilist_arms.bundle`（入库）。里面有技能手预制体 `pugilist_hand`，资源包地址就是这个小写名。
它给游戏的 `modeldata.HandModelFile`（技能手）用，也是 `HandSkinModelFile`（换武器时手臂网格的来源）。

## 一条命令重建

```
modkit/examples/example_brawler/tools/build_arms.sh           # 已导出过技能手参考就复用
modkit/examples/example_brawler/tools/build_arms.sh --fresh   # 连 gfmod export hand 101 一起重做
```

整个流程约 1.5 分钟，其中 Unity 批处理约 1 分钟，Blender 约 4 秒。依次做这几步：

| 步 | 做什么 | 产物（`modkit/dev/build/pugilist_arms/` 下，不入库） |
|---|---|---|
| 0 | `gfmod export hand 101`：导出原版 101 技能手的骨架描述、参考姿态和 Blender 起始脚本 | `ref_hand101/` |
| 1 | `arms_textures.py`：程序生成贴图（漫反射 + 自发光） | `blender/pugilist_arms_c.png`、`blender/pugilist_arms_e.png` |
| 2 | `arms_blender.py`（Blender 无界面运行）：建骨架、网格和动作 | `blender/pugilist_arms.fbx`、`.blend`、`_truth.json`、`_build.json` |
| 3 | 把 `modkit/unity/GFModAssets` 和素材同步到 Windows 机，跑 `GFModHeroHandBuild.Run` | 远端 `out_pugilist_arms/` |
| 4 | 把包取回 | `../assets/pugilist/pugilist_arms.bundle` |
| 5 | `arms_check.py`：离线核对，不过就以非 0 退出 | 终端输出 |
| 6 | `arms_sheet.py bundle`：从包里渲染联系表 | `sheets/sheet_1..4.png` |

环境约定与 `example_temple/tools/unity_pack.sh` 相同：
- ssh 主机 `CFT-Win`；
- G 盘挂载在 `/Volumes/192.168.100.249`；
- Unity 2018.4.36f1 在 `G:\Program Files\Unity\Editor\Unity.exe`。

这些都可以用环境变量改：`GFMOD_UNITY_HOST / _SMB / _WIN / _EXE`、`BLENDER`、`PYTHON`。

远端工程目录默认是 `G:\gfmod_unity\hero_hand_proj`，即 `modkit/unity/GFModAssets` 的独立副本，避免和其它批处理抢同一个工程。用 `GFMOD_HAND_PROJ=GFModAssets` 可以改回正式工程。构建入口与脚本桩都在 `modkit/unity/GFModAssets` 里。

## 文件

| 文件 | 作用 |
|---|---|
| `arms_rig.py` | 骨架、FK、两段式 IK。纯 numpy，Blender 内外通用 |
| `arms_anim.py` | 动作：`POSES` 是关键姿势，`STATES` 是 16 个状态的时长、循环、关键帧、缓动和叠加晃动。另有渲染开关 |
| `arms_mesh.py` | 网格（原创设计，粗模）：`GLOVE` / `GAUNTLET` 参数，部件按骨骼局部空间定义，贴图格子 `CELLS` |
| `arms_textures.py` | 512×512、4×4 格子图集：深灰装甲、橙色发光条、手套、作战服、炮膛 |
| `arms_blender.py` | Blender 入口：调用上面三个模块，导出 FBX、真值和 Unity 构建描述 |
| `modkit/assets/gfassets/fpp_raster.py` | 第一人称机位的软件光栅化：FOV 45、近裁面 0.1、16:9、背面剔除 |
| `arms_sheet.py` | 联系表。`design` 直接渲染设计数据，改参数时用；`bundle` 从包里渲染 |
| `handbundle.py` | 从包里读出预制体、网格、clip 和贴图，做 FK 与蒙皮 |
| `arms_check.py` | 离线核对 |
| `build_arms.sh` | 一条命令重建 |

改动作或造型时，用下面这条命令看效果，约 4 秒，不经过 Blender 和 Unity：

```
python3 arms_sheet.py design <ref_hand101>/skeleton.json <ref_hand101>/poses.json <输出目录> --tex <贴图.png>
```

## 预制体 `pugilist_hand`

结构照原版 101 技能手：
- 根节点挂三个组件：
  - `Animator`：Generic Avatar，AlwaysAnimate，不应用根运动，不 Optimize；
  - `SkillHandController`：`SimLineStart/SimLineMid` 指向根下的两个空节点，位置照原版；`ThrowLineStart/ThrowLineMid` 也指向这两个节点；
  - `MaterialCtrl`：`renderList` 是三块手臂网格，`OutLineInfluence=20`，`DefaultAlpha=1`。
- 子节点：
  - `Bip001`：68 根骨，局部 TRS 照原版 101；
  - `hero_fpp_540_A_L`、`hero_fpp_540_A_R`、`pugilist_gauntlet_R`：三块 SkinnedMeshRenderer，节点局部旋转照原版手臂节点（−90° X）；
  - `SimLineStart`、`SimLineMid`。
- 全部节点在第 8 层（WeaponCam 只渲染第 8 层）。
- 三块手臂网格：不投影，带切线。各蒙 17 根骨，骨骼名字和顺序与原版 `hero_fpp_101_A_L/R` 相同，rootBone 是 `Bip001 L|R Hand`。

三块网格的分工：
- `hero_fpp_540_A_L`、`hero_fpp_540_A_R`：普通手套加细护臂，左手另有一块前臂装甲板。
  - 换武器时，游戏的 `ChangeHandSkin` 按骨骼名字把这两块网格复制到每把武器的 `Home/Bip001` 上。所以它们只蒙武器骨架名单里的骨（`gfassets.handskel.WEAPON_FPP_BONES`）。
  - 包围盒不超出原版 101 手臂：武器上那个渲染器的 bounds 不会更新。
- `pugilist_gauntlet_R`：大号机械拳套，只在技能手里显示。
  - 组成：前臂护甲筒（两道发光环、四根液压杆）、腕口外翻环、手背装甲板（带发光嵌条）、四个指节块、拇指护块，拳面中央有炮口（八棱管，管口一圈发光，内膛黑）。
  - 整个拳刚性跟着 Hand 骨走，手指骨不参与。

材质两个，演示 shader 的两类（`modkit/docs/hero_from_scratch.md` 第 7 节）：
- `pugilist_fpp`（`hero_fpp_540_A_L/R`）：游戏的角色 shader `Lightweight Render Pipeline/M1/Character`。工程里用同名替身（属性表照抄游戏的），
  打包时替身丢弃，加载器按名字换回游戏的 shader。贴图 `_MainTex = pugilist_arms_c.png`、`_EmissionMap = pugilist_arms_e.png`（发光条两格照抄颜色、其余全黑，
  `arms_textures.py --emission` 生成），接了自发光贴图自动打开 `_EMISSION`、`_EmissionColor` 取白。
- `pugilist_gauntlet`（`pugilist_gauntlet_R`）：mod 自带的 `GFMod/example_brawler/GauntletPulse`（`tools/shaders/GauntletPulse.shader`，原创）——
  在游戏角色 shader 的接口之上让发光条的自发光在 `_PulseMin`–`_PulseMax` 之间按 `_PulseSpeed`（次/秒）脉动。它不进替身包，随材质原样打进
  `pugilist_arms.bundle`；`model.json` 的 arms 包条目注册它（`shaders`）并把材质指给它（`materials`），`gfmod build` 读包做匹配检查
  （游戏角色特效会写的参数 / 关键字都要在，见 `modkit/docs/character_shader_interface.md`）。

## Controller（16 个状态，无参数，无 AnyState）

加载器用 `Animator.CrossFadeInFixedTime(状态名, …)` 驱动。状态如下：

| 状态 | 时长 | 循环 | 结束后 |
|---|---|---|---|
| `Hidden`（默认，同 `101_default`，手在相机后下方） | 1/60 s | 是 | |
| `Enter`（举起拳套） | 0.3 | | → FormIdle |
| `FormIdle`（呼吸晃动） | 2.0 | 是 | |
| `CannonFire`（拳面开火后坐） | 0.25 | | → FormIdle |
| `ChargeStart`（右拳后拉） | 0.15 | | → ChargeLoop |
| `ChargeLoop`（后拉保持 + 抖动） | 0.5 | 是 | |
| `Punch`（前冲直拳，0.1 s 时手到 z≈1.24） | 0.35 | | → FormIdle |
| `Uppercut`（先沉后自下而上） | 0.45 | | → FormIdle |
| `SlamRaise`（双拳举过头） | 0.25 | | → SlamHold |
| `SlamHold` | 0.6 | 是 | |
| `SlamLand`（自上而下砸到前下方） | 0.35 | | → FormIdle |
| `UltRise`（拳套收到肩上、左手张开） | 0.5 | | → UltHover |
| `UltHover`（悬停，慢速浮动） | 1.0 | 是 | |
| `UltDive`（俯冲：双拳朝前下 + 风抖） | 0.4 | 是 | |
| `UltLand`（落地冲击） | 0.5 | | → FormIdle |
| `Exit`（收起） | 0.3 | | → Hidden |

各状态的设置：
- 一次性状态：exit time 为 1，固定时长 0.06 s 转到下一个状态。
- 循环状态：`loopTime=1`，首帧与末帧相同。
- 全部状态都打开 WriteDefaults。

每个 clip 的内容：
- 68 根骨全打 pos/rot/scale，60 fps，线性切线。
- 两条 `m_Enabled` 常量曲线：
  - `Hidden`：拳套 0，普通右手 1；
  - 其余状态：拳套 1，普通右手 0。
- 预制体里拳套渲染器默认关闭，同 Hidden。

### 可选状态 `SlamDive`（示例手臂不带，自己的手臂可以提供）

`brawler.py` 砸地 9082 的 `Dive` 节点（扑向落点）开始时写了 `{"do": "hand_anim", "state": "SlamDive", "fade": 0.05, "optional": True}`。
本目录生成的手臂只有上表 16 个状态、`model.json` 的 `hand.states` 里也没有它，所以客户端跳过（`GFDIAG hand-anim skip-missing state=SlamDive at=skill9082-node1`），
扑向落点期间保持 `SlamHold`（`Hop` 起跳时切的），落地播 `SlamLand`。自己的手臂提供它时的约定：

| 项 | 约定 |
|---|---|
| 登记 | `model.json` 的 `hand.states` 加 `"SlamDive"`；自己的手臂包登记在示例手臂之后（`optional`）。`gfmod build` 只核对生效的技能手包（最后一个文件存在、登记了 `hand` 的）有全部状态，被覆盖的示例手臂不查 |
| 谁播 | 砸地 `Dive` 节点 `start`，`fade` 0.05 s，从 `SlamHold` 淡入；`Dive` 最长 0.6 s（25 米约 0.55 s），撞到地面 / 敌人即停 |
| 循环 | 是（`loopTime=1`，首末帧一致），无 exit time、无"结束后"——一直循环，直到 `Impact` 节点 `start` 的 `SlamLand`（0.03 s 交叉淡入） |
| 时长 | 一个循环周期，建议 0.3–0.4 s；可能只播一小段，关键姿势放在开头 |
| 姿势 | 双拳朝前下方压住的下砸姿势；首帧接 `SlamHold`，任意一帧接得上自己的 `SlamLand` 首帧（`SlamLand` 要从这个姿势开始砸，否则拳头会先弹回头顶） |
| 其它 | 渲染开关同其它可见状态（拳套 1、普通右手 0）；68 根骨全打；手臂骨只转不移不缩放 |

外部动作入口：构建描述 `controller.states[]` 加 `{"name": "SlamDive", "take": "SlamDive", "loop": true, "next": null, "length": <秒>, "renderers": <同 SlamHold>}`，FBX 里放这个 take
（脚本版没有这个状态，`--fill-missing script` 补不上）。细节见 `modkit/docs/hero_animation.md` 1.5 节。

## 关键约定（细节见 `modkit/dev/build/research_shell/arm_test/NOTES.md`）

- **坐标**：Unity 点 `(x,y,z)` 对应 Blender `(−x,−z,y)`，这是一个镜像变换，面的顶点顺序要反过来。FBX 导出参数是固定的，见 `blender_skeleton.export_fbx`。
- **Blender 里的骨骼**：用"自然"朝向，只要求骨骼名和静止关节位置与 `skeleton.json` 一致。Unity 侧换回 Biped 局部轴：
  - 先用 FBX 的 `0Rest` take 取静止参考系，`ofs = FBX 静止世界⁻¹ · Biped 静止世界`；
  - 逐帧计算 `Biped 世界 = FBX 世界 · ofs`。
  - 不用 Unity 对无权重骨算出的 bindpose，它会有约 1.3° 的偏差。
- **IK**（`arms_rig.Poser`）：
  - 肘是绕 UpperArm 局部 Z 的铰链，原版 Forearm 的局部旋转只有 Z 分量。
  - 扭转骨（`UpArmTwist`、`ForeTwist`）同位同父，按静止相对关系跟着 UpperArm / Forearm 走；1 号扭转骨保持静止局部。
  - 手的局部轴：−X 指向手指，+Y 是掌心，+Z 朝食指一侧（左手镜像到 −Z）。
  - 手指绕局部 Z 负方向弯，朝掌心收。
- **骨长与缩放**：手臂骨（肩 `Clavicle` 以下）在全部状态里只转、不移、不缩放，与武器动作一致（武器 clip 把这些骨的位置 / 缩放写成模板值）。
  外部动作里的骨长 / 缩放变化由 `arms_external.py` 换回模板的并警告；包里的 clip 由 `gfmod build` 的离线核对（`herocheck`）查，超过 2 mm / 2% 构建失败。
  手臂网格的渲染器节点与它蒙的骨在静止姿态的世界缩放必须是 1（同一核对），否则持枪时手按缩放的倒数变细或变粗。
- **材质的贴图槽**：`materials[].textures` 的槽名写游戏角色 shader 的（`_MainTex`、`_EmissionMap` …）。写成 `_BaseMap` / `_BaseColor` 一类别的 shader 的名字时，
  构建入口按同义表（`GFModMaterials.SlotAliases`）改成对应的槽并记 `slot _BaseMap -> _MainTex`；`_MainTex` 最后为空时日志有 `WARN material … _MainTex is empty`。
- **描边**：技能手材质的 `_OutlineWidth` 由加载器设成原版第一人称的 0.004（`model.json` 包条目 `outline_width` 可改，0 = 不画）；材质上的值不用管。
- **插值**：手的朝向在关键帧之间做四元数球面插值，角速度均匀。
- **采样率**：60 fps。全部时长都是 1/60 s 的整数倍，所以 0.25、0.15、0.35 这类时长都精确。

## `gfmod export hand <模型号>`

```
modkit/sdk/gfmod export hand 101 -o <目录>
```

模型号是 `modeldata.HandModelFile` 所在目录的编号，例如 101 对应 `res/characters/hero/101/101`。输出：

- `skeleton.json`（format 1）：
  - `nodes`：全部节点，先序，不含根。每个节点有 `path/parent`（相对根）、`position/rotation[xyzw]/scale`、`layer`、`bone`（是否 Bip001 骨）。
  - `attach`：挂点，如 `SimLineStart`、`SimLineMid`。
  - `renderers`：原版手臂渲染器的 `bones`（骨序）、`root_bone`、是否根的直接子节点、对应的参照 glb。
  - `components`：根上的组件。`SkillHandController` 的字段已解析成节点路径，`MaterialCtrl` 的字段解析成值。
  - `animator.states`：每个状态播放的 clip、速度、是否默认状态。
  - `weapon_bones`：68 根武器骨名单。
- `poses.json`：参考姿态，每根骨的 Unity 局部 TRS。
  - `poses.hide`：默认状态 clip 在 t=0 的姿态（101 上是 `101_default`）。
  - `poses.ready`：举手静止姿态，取所有技能手 controller 都有的 `52009_charge` 状态，101 上是 `112_skill_pre_loop_0` 的 t=0。
  - `clips`：controller 里每个 clip 在 t=0 的姿态。
- `blender_skeleton.py`：Blender 起始脚本。
  - 无界面运行：`Blender -b -P blender_skeleton.py -- skeleton.json [--poses poses.json --pose ready] [--save x.blend]`。
  - 有界面时，在文本编辑器里直接运行。
  - 也可以当模块用：`build_armature`、`check_joints`、`set_pose_world`、`key_action`、`export_fbx`（自动加 `0Rest` take，删掉不属于骨架的动作）。
- `meshes/hero_fpp_<N>_A_L|R.glb`：原版手臂网格，作参照。
- `textures/`：原版贴图。
- `reference/`：预制体层级、`.anim`、清单，以及武器式的 `model_export.json`，仅供参考。

## Unity 构建入口 `GFModHeroHandBuild`

```
Unity.exe -batchmode -nographics -quit -projectPath <GFModAssets> -executeMethod GFModHeroHandBuild.Run \
    -gfmodHandJson Assets/<目录>/<名字>_build.json -gfmodOut <输出目录> -logFile <日志>
```

构建描述（`arms_blender.py` 生成）与 FBX、`skeleton.json`、贴图放在同一个 `Assets/` 子目录里，生成物放在它的兄弟目录 `Gen/`。描述里的字段：

| 字段 | 含义 |
|---|---|
| `prefab`、`bundle` | 预制体名（= 包内地址）、包名 |
| `fps` | clip 采样率 |
| `fbx`、`skeleton` | FBX 与骨架描述的文件名 |
| `layer` | 全部节点的层，默认 8 |
| `renderers[]` | 每块网格：`name`；`bones_like` 指定照抄哪个原版渲染器的骨序、rootBone 和节点变换；`enabled` 是默认开关；单材质用 `material`（缺省第一个），多材质用 `materials: [名字...]`（与源子网格一一对应，不再压成一个子网格） |
| `materials[]` | 每个材质：`name`、`shader`（游戏 shader 用替身；mod 自带的写在 `shader_sources` 里）、`textures`（槽 → 文件；数据贴图线性导入，接了 `_EmissionMap` / `_MetallicGlossMap` / `_OcclusionMap` 自动开对应关键字）、`colors`、`floats`、`keywords`、`texture_size`（默认 1024）。旧描述的单个 `material` 照样认 |
| `shader_sources` | mod 自带 shader 的源文件（与描述同目录）：名字必须是 `GFMod/<mod id>/...`，原样打进包里（不进替身包） |
| `material_ctrl` | `OutLineInfluence`、`DefaultAlpha` |
| `skill_hand` | SkillHandController 各字段指向的节点路径 |
| `controller` | `default`；`transition`（一次性状态转下一个的固定过渡时长）；`states[]`，每项有 `name`、`take`、`loop`、`next`、`length`、`renderers`（渲染器名 → m_Enabled 常量） |

输出：`<bundle>.bundle`、`<bundle>_build_log.txt`、`<bundle>_manifest.json`。

脚本桩 `GameStubs/SkillHandController.cs` 由 `stubs/gen_stubs.py --roots SkillHandController` 生成。

## 核对（`arms_check.py`，以及 `gfassets.herocheck`）

- `herocheck.check_hero_model`：模型目录里有 `model.json` 就用它，否则只核对 hand。技能手的检查项：
  - 预制体存在；
  - 根有 Animator，controller 含全部状态；
  - `hero_fpp_540_A_L/R` 是根的直接子节点，并且有 SMR；
  - 骨骼都在武器骨名单里；
  - 每块网格的 bindpose 与预制体静止姿态自洽；
  - 全部节点在第 8 层；
  - clip 曲线路径都能对应到预制体节点；
  - 根上有 MaterialCtrl 和 SkillHandController。
- **端到端**：用包里的 clip 在包里的预制体上做 FK，与 Blender 侧真值对比。目前位置最大误差 2.2e-5 m，旋转矩阵元素最大误差 1.9e-5。
- **通用检查**（每个状态，动作来自哪里都查）：渲染开关；手在画面内（Enter 只看末帧、Exit 只看首帧、Hidden 要求看不见）；
  近裁面；相邻帧转角；循环状态首末帧一致（手 ≤ 1 mm / 0.5°）。
- **动作抽查**（只查来自 `arms_anim.py` 的状态，真值的 `source.states` 记着来源；外部动作不按这些数值卡）：
  - Punch 峰值时，拳套的拳（蒙在 R Hand 上的顶点）z 在 1.21–1.59 之间，手从 z 0.58 推到 1.24；
  - Uppercut 在 0.12–0.24 s 内，右手 y 从 −0.48 单调升到 0.02；
  - SlamLand 在 0–0.09 s 内，双手 y 从 0.15 单调降到 −0.215；
  - 各状态的渲染开关正确；
  - 可见状态里没有三角形穿过近裁面；
  - 相邻帧（1/60 s）手的朝向最大转角 33°（砸地最快一帧），阈值 45°。

## 外部动作（动画师做好的骨骼动画 / 用户的网格）

动作和网格都可以来自外部 FBX，也可以和脚本版混用（缺的状态用脚本版补、只换网格、只换动作）。约定、16 个状态的动画师清单、导出参数见
[`modkit/docs/hero_animation.md`](../../../docs/hero_animation.md) 第 1 节。

```
tools/build_arms.sh --emit-build <描述.json>                                   # 构建描述模板（包名 pugilist_ext_arms）
tools/build_arms.sh --fbx <动作.fbx> [--mesh <网格.fbx>|script] [--build <描述.json>] [--fill-missing script]
tools/build_arms.sh --mesh <网格.fbx>                                           # 只换网格
```

- 带 `--fbx` / `--mesh` / `--emit-build` 时 `build_arms.sh` 转给 `build_arms_external.sh`：`arms_external.py`（Blender）把外部骨架每帧"相对静止姿态的世界变换"
  搬到按 `skeleton.json` 重建的标准骨架上（与骨骼朝向无关），网格接到标准骨架，导出与脚本版同格式的 FBX / 真值 / 描述，之后 Unity、核对、联系表不变。
- 外部骨架：68 根骨，名字与静止关节同 `skeleton.json`（偏差 ≤ 2 mm）；每个状态一个动作（名字 = 状态名，或描述的 `controller.states[].take`）；60 fps。
- 缺状态默认报错并列出；`--fill-missing script` 用脚本版补。网格只能蒙在 `bones_like` 名单的骨上。
- 产物与包都在 `modkit/dev/build/pugilist_arms/external/`（`--dest` 改包的位置）；拷进模型目录、在 `model.json` 登记成 `optional` 的包才会被用上。
- 自测：`python3 tools/arms_external_selftest.py`（不经 Unity）。

## 已知限制

- 粗模：网格刚性蒙皮，每个部件整块跟一根骨，关节处靠部件重叠遮挡。
  - 手指是六棱柱。
  - 左手握拳时拇指略外翻。
- 贴图只有 `_MainTex`。原版手臂另有 `_MetallicGlossMap/_OcclusionMap`，替身 shader 没声明这两个槽，游戏 shader 用默认值。
  - 发光条只是亮橙色，没有自发光贴图。
- 1 号扭转骨（`ForeTwist1`、`UpArmTwist1`）不分担手腕的扭转。手的滚转很大时，前臂护甲的棱面不会跟着转。
- 只在离线渲染里看过，没进游戏。以下几点都待进游戏确认：
  - 武器相机的实际画面比例和 FOV；
  - 换武器后武器手上的样子；
  - 加载器的交叉淡入时长。
