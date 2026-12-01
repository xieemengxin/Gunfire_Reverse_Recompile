# 英雄动作：脚本生成与做好的骨骼动画

从零英雄有两套动作：

- 第一人称技能手：16 个状态的 Animator（状态名 = `model.json` 的 `hand.states`），由技能的 `hand_anim` 表现步骤切换；另可提供技能里标了 `optional` 的可选状态（示例拳师的 `SlamDive`，见 1.5 节）；
- 第三人称身体：5 个预制体（队友、大厅、结算、主界面、选人）共用一副 Biped 骨架，用 29 个 clip 键（填进 5 个 controller 共 31 处）。

两套都有两种来源，**可以混用**。产物格式一样，Unity 构建、离线核对和联系表都走同一条路：

| | 脚本生成 | 做好的骨骼动画 |
|---|---|---|
| 技能手 | `arms_anim.py` 的关键姿势与缓动（`build_arms.sh`） | 动画师在 Blender 里对着 68 根骨的参考骨架做，导出 FBX（`build_arms.sh --fbx`） |
| 身体 | 从原版英雄 110 的 clip 转换（`gfassets.herobody clips`） | 在起始场景里按 clip 键做动作导出 FBX（`build_body.sh --anim`），或在 Unity 2018.4 里做 `.anim`（`build_body.sh --anim-dir`） |

缺的部分照旧用脚本版：

- 技能手：用 `--fill-missing script` 补齐；
- 身体：没给的键直接用转换的 clip。

示例拳师（`modkit/examples/example_brawler/`）入库的动作都是脚本版；外部来源的产物是可选包，不入库。

坐标约定两边相同：

- Unity 点 `(x, y, z)` 对应 Blender `(−x, −z, y)`。FBX 导出用 `axis_forward=-Z`、`axis_up=Y`，比例 1。
- Blender 里骨骼的朝向（尾巴指哪、roll）随意。工具只认两样东西：**骨骼名**和**静止姿态的关节位置**。

  动作按"相对静止姿态的世界变换"搬回 Biped 的局部轴：`W_Unity = C⁻¹ · (B_世界 · B_静止⁻¹) · C · W_静止`，其中 C 是上面的坐标换算。所以用 Rigify、自己建的骨架都行，只要名字和关节对得上。

---

## 1. 第一人称技能手

### 1.1 拿骨架

```
modkit/sdk/gfmod export hand 101 -o <参考目录>
```

产出 `skeleton.json`、`poses.json`、`blender_skeleton.py`，以及原版手臂网格（仅作参照）。

在 Blender 里运行 `blender_skeleton.py`，得到骨架 `HandRig`：

- 有界面：在文本编辑器里打开它，点"运行脚本"；
- 无界面：`Blender -b --factory-startup -P blender_skeleton.py -- skeleton.json --poses poses.json --pose ready --save start.blend`。

这副骨架有 68 根骨，名字和静止关节位置与原版技能手一致。`--pose ready` 会把它摆成举手的待机姿势，方便对齐。

### 1.2 外部 FBX 的约定

**骨架**
- 68 根骨齐全，骨骼名不改，静止姿态不动。
- 构建时会核对静止关节：与 `skeleton.json` 的偏差上限 2 mm（世界空间）。缺骨或偏差超限时报错，并给出骨骼名。
- 多出来的骨（IK 目标、末端骨等）会被忽略。

**动作**
- 每个状态一个 Action（FBX 里的一个 take）。名字等于状态名；不同名的话，在构建描述的 `controller.states[].take` 里写映射。
- 帧率 60 fps。别的帧率按时间重采样，并给出警告。
- Action 的帧范围就是状态长度，从首帧到末帧。
- 循环状态的首末帧要一致。
- 扭转骨（`ForeTwist` / `UpArmTwist` 及其 1 号）要跟着前臂 / 上臂打帧：手臂网格蒙在扭转骨上。
- **手臂骨（肩 `Clavicle` 以下）只能转，不能移动、不能缩放**：骨长与缩放始终是模板的。
  原因：持枪时游戏把手臂网格交给武器骨架，武器动作（约 80 根骨都带位置 / 缩放曲线，值恒为模板骨长与 ±1，例 `1002` 的 5 个 clip）把这些骨固定成模板值；
  技能手里拉长 / 放大的手臂在变身时伸得远、拿枪时变短变细。`arms_external.py` 把外部动作里手臂骨的骨长 / 缩放换回模板的（只留旋转），
  偏差超过 2 mm / 2% 时给 `warn: <状态> 的动作改了手臂骨的骨长 …` 警告；`gfmod build` 的离线核对对包里的技能手 clip 做同一检查，超了构建失败。

**网格**（可以和动作在同一个 FBX，也可以是另一个 FBX）
- 每个渲染器一个网格物体。物体名等于渲染器名，或者在构建描述的 `renderers[].mesh` 里写。
- 蒙皮只能用该渲染器 `bones_like` 名单里的骨：手臂 17 根，拳套 5 根。用到名单外的骨时报错，并列出允许的骨。
- 只用一个材质，贴图写在构建描述的 `material.textures` 里。

**导出**
- 可以在 `blender_skeleton.py` 建的场景里调用 `blender_skeleton.export_fbx`：参数固定，会自动加静止 take `0Rest`，并删掉不属于骨架的动作。
- 也可以用 Blender 自带的 FBX 导出，设置如下：
  - 前 −Z、上 Y，比例 1；
  - 不勾 Add Leaf Bones；
  - 勾 Bake Animation → All Actions。
- 外部入口不依赖 `0Rest`：静止参考取自 FBX 骨架本身。

### 1.3 构建描述

```
modkit/examples/example_brawler/tools/build_arms.sh --emit-build <描述.json> [--career 540] [--texture <贴图>]
```

这条命令写出模板，等价于 `arms_build.py template <参考目录> -o <描述.json>`。模板的包名是 `pugilist_ext_arms`，与入库的脚本版 `pugilist_arms` 区分。

作者通常只改这几处：

- `controller.states[].take`：对上 FBX 里的动作名；
- `renderers[].mesh`：对上网格物体名；
- `material.textures`：路径相对描述文件；
- `bundle`：包名。

字段的完整说明见 `tools/README_arms.md`「Unity 构建入口」。每个状态的长度取 FBX 动作的实际长度；循环、下一状态和渲染开关以描述为准，渲染开关不用在 FBX 里打。

**循环标志**：Unity 2018.4 在同一进程里新建 `AnimationClip` 并设 `loopTime` 后，编辑器里 `isLooping` 是 true，打出的包却可能仍不循环（对照实验：`ForceImport` 无效；保存、`Resources.UnloadAsset` 后用 `AssetDatabase.LoadAssetAtPath` 重读的 clip，包里才循环）。
技能手构建器（`GFModHeroHandBuild.cs`）在建 controller 之前统一保存、卸载、重读自己新建的 clip。核对循环要读实际包里 clip 的 `m_LoopTime`，构建日志的 `loop=True` 不算证据。

### 1.4 构建与核对

```
build_arms.sh --fbx <动作.fbx> [--mesh <网格.fbx> | --mesh script] [--build <描述.json>] [--fill-missing script] [--dest <目录>] [--skip-unity]
build_arms.sh --mesh <网格.fbx> [--build <描述.json>]            # 只换网格，动作全用脚本版
```

- 不写 `--mesh` 时，网格取动作 FBX 里的。`--mesh script` 表示用脚本版粗模。
- FBX 里缺状态时，默认报错并列出缺哪些；加 `--fill-missing script` 后用 `arms_anim.py` 补齐。
- 外部素材当不可信数据处理：先拷进 `modkit/dev/build/pugilist_arms/external/input/`，再用 Blender `--factory-startup --disable-autoexec` 读。
- 步骤：
  1. `arms_external.py`（Blender 无界面）：核对骨架，把每个状态逐帧搬到标准骨架上，网格接上标准骨架，导出与脚本版同格式的 FBX、真值和描述；
  2. Unity `GFModHeroHandBuild`，远端工程默认 `G:\gfmod_unity\hero_hand_ext`；
  3. 取回包，默认放在工作目录 `modkit/dev/build/pugilist_arms/external/`（不入库），`--dest <目录>` 改位置；
  4. `arms_check.py` 核对；
  5. 联系表：`modkit/dev/build/pugilist_arms/sheets_external/`。
- 要让游戏用上这个包，把它拷进模型目录（例如 `assets/pugilist/arms/`；第三方素材做的包不要入库，按需加进 `.gitignore`），
  并在 `model.json` 的 `bundles` 末尾加一项（后登记的覆盖前面的同名角色，包不存在就跳过）：

  ```json
  {"file": "arms/pugilist_ext_arms.bundle", "optional": true, "prefabs": {"hand": "pugilist_hand"}}
  ```

`arms_check.py` 对每个状态都做下面这些检查，不管动作来自哪里：

- 渲染开关正确；
- 手在画面内：可见状态的每个抽样帧都画出了像素。Enter 只看末帧，Exit 只看首帧，Hidden 要求什么都看不见；
- 没有三角形穿过近裁面；
- 相邻帧（1/60 s）手的朝向转角不超过 45°；
- 循环状态首末帧一致：手的位置差 ≤ 1 mm，朝向差 ≤ 0.5°。

另有一组按 `arms_anim.py` 设计值的数值抽查：Punch 向前推出、Uppercut 自下而上、SlamLand 自上而下。这组只查脚本版的状态。外部动作的时机与幅度由动画决定，不按这些数值卡，靠上面的检查与联系表。真值文件的 `source.states` 记着每个状态的来源。

自测（不经 Unity）：`python3 tools/arms_external_selftest.py`。它造一份骨骼朝向完全不同、动作名映射过、缺 3 个状态的"外部" FBX，验证四件事：

- 13 个外部状态的逐帧骨骼世界矩阵与脚本版一致（< 1e-4 m）；
- 不加 `--fill-missing` 时报出缺的状态；
- 只换网格时，动作全部来自脚本版；
- 外部动作把右手整段前推 12 cm（骨长被拉长）时，输出换回模板骨长、与脚本版一致，每个拉长的状态一条警告。

### 1.5 动画师清单：16 个状态

时刻都从状态开始算，单位秒。"播放"一列写的是 `examples/example_brawler/logic/brawler.py` 里哪一步 `hand_anim` 切到这个状态。

`hand_anim` 是表现步骤：它在所属阶段开始的那一刻 CrossFade，淡入时长是各步骤的 `fade`（0.02–0.1 s）。伤害由技能节点判定，不等动画。

- `DirectPos`（范围检测）在节点开始当场判定；
- 冲刺 / 突进（`WinkPos` / `JumpAttack`）在撞到敌人或到点时结束。

所以下表的"关键时刻"要和伤害对齐：一次性状态的"命中帧"要尽量靠前。

| 状态 | 长度 | 循环 | 结束后 | 播放（技能 / 阶段） | 关键时刻（脚本版的设计值） |
|---|---|---|---|---|---|
| Hidden | 1/60 | 是 | — | 默认状态；形态外、死亡 / 换关复位 | 手在画面外。只显示普通右手，拳套关 |
| Enter | 0.3 | 否 | FormIdle | 形态进入 `@mode(fist)` 的 `enter` | 0 低位（画面外）→ 0.3 举到待机，末帧要等于 FormIdle 首帧 |
| FormIdle | 2.0 | 是 | — | 形态待机；一次性状态播完回到这里 | 轻微起伏，首末帧一致 |
| CannonFire | 0.25 | 否 | FormIdle | 手炮 9091 `start`（开火当帧判定；连发时从头再播） | 0.035 后坐到底 → 0.25 回待机 |
| ChargeStart | 0.15 | 否 | ChargeLoop | 崩拳 9081 `hold`（按住开始蓄力，技能还没建） | 0.15 拳套后拉到蓄力位 |
| ChargeLoop | 0.5 | 是 | — | 蓄力保持 | 蓄力位小幅颤动，首末帧一致 |
| Punch | 0.35 | 否 | FormIdle | 崩拳 9081 `start`（松开）：先冲刺（6–18 m，32–48 m/s，约 0.13–0.38 s），撞到第一个敌人时 `Punch` 节点出伤害 | 0.08 拳推到最远（snap），保持到 0.16，0.35 回待机。最远帧要早：短冲刺 0.13 s 就命中 |
| Uppercut | 0.45 | 否 | FormIdle | 冲天拳 9083 `Uppercut` 节点 `start`（同一时刻判定挑飞），之后 0.18 s 升空 | 0.12 拳在低位 → 0.24 勾到最高（snap），保持到 0.30，0.45 回待机 |
| SlamRaise | 0.25 | 否 | SlamHold | 砸地 9082 `hold`（按住瞄准） | 0.25 双拳举过头顶 |
| SlamHold | 0.6 | 是 | — | 瞄准期间（SlamRaise 播完接上）；砸地 `Hop` 节点 `start`（起跳，0.15 s）；没有 SlamDive 时一直保持到落地 | 举拳颤动，首末帧一致 |
| SlamDive（可选） | 0.3–0.4（建议） | 是 | — | 砸地 `Dive` 节点 `start`（扑向落点，到地 / 撞到敌人或 0.6 s 即停，25 米约 0.55 s），`fade` 0.05 s；一直循环到 `Impact` 的 SlamLand | 双拳朝前下方压住的下砸姿势，首末帧一致；任意一帧都要接得上 SlamLand 的首帧 |
| SlamLand | 0.35 | 否 | FormIdle | 砸地 `Impact` 节点 `start`（落地当刻判定伤害、挑起） | 0.09 双拳砸到底（落地帧），保持到 0.20，0.35 回待机 |
| UltRise | 0.5 | 否 | UltHover | 毁天灭地 9084 `Rise` 节点 `start`（升空约 0.4 s） | 0.5 拳套收到右上蓄势 |
| UltHover | 1.0 | 是 | — | `Aim` 节点（悬停选点，最长 4 s） | 举拳待落，起伏，首末帧一致 |
| UltDive | 0.4 | 是 | — | `Dive` 节点（俯冲，到地即停） | 双拳朝下，颤动，首末帧一致 |
| UltLand | 0.5 | 否 | FormIdle | `Impact` 节点 `start`（落地当刻判定伤害） | 0.07 砸地帧（snap），保持到 0.20，0.5 回待机 |
| Exit | 0.3 | 否 | Hidden | 形态退出 `exit` | 待机 → 0.3 落到画面外，首帧要等于 FormIdle |

除 Hidden 外，所有状态都显示拳套（`pugilist_gauntlet_R`）、关掉普通右手（`hero_fpp_540_A_R`），左手始终显示。

一次性状态播到末帧后，固定按 0.06 s 过渡到"结束后"那一列的状态。所以末帧姿势要接得上下一状态的首帧。

改了状态长度不用改技能：表现层只负责切状态。要改命中时机，改 `brawler.py` 里的节点参数。

#### 可选状态 `SlamDive`（作者自己的手臂提供）

技能里写成 `{"do": "hand_anim", "state": "SlamDive", "fade": 0.05, "optional": True}` 的步骤：状态在 `hand.states` 里就播，不在就跳过（日志 `GFDIAG hand-anim skip-missing state=SlamDive at=skill9082-node1`），
`gfmod build` 不查。示例自带的手臂（`pugilist_arms.bundle`，16 个状态）**没有**它：扑向落点时技能手保持 SlamHold，落地播 SlamLand，与以前一样。自己的手臂要提供时：

- `model.json` 的 `hand.states` 里加上 `"SlamDive"`；自己的手臂包照常登记在示例手臂之后（`{"file": "arms/<包>.bundle", "optional": true, "prefabs": {"hand": "pugilist_hand"}}`）。
  `gfmod build` 只按 `hand.states` 核对**生效的**技能手包（最后一个文件存在、登记了 `hand` 的包，加载器同一规则 `HeroModelSpec.Resolve`）的 controller，
  被它覆盖的示例手臂不查缺状态；自己的手臂包不在时示例手臂生效，就会报 `controller 缺少状态: SlamDive`——这时把 `"SlamDive"` 从 `hand.states` 拿掉。
- controller：循环状态（`loopTime=1`、首末帧一致），**不设 exit time**、没有"结束后"——一直循环，直到 `Impact` 节点的 `SlamLand` 以 0.03 s 交叉淡入把它切走；
  进入时从 SlamHold（`Hop` 起跳时切的，或瞄准时 SlamRaise 接上的）以 0.05 s 淡入，所以首帧要接得上 SlamHold。
- 时长：一个循环周期，建议 0.3–0.4 s。`Dive` 节点最长 0.6 s（`SLAM["dive_time"]`，25 米约 0.55 s），撞到地面 / 敌人即停，所以可能只播一小段——不要把关键姿势放在后半段。
- 姿势：双拳朝前下方压住、带一点风抖；落地瞬间直接切 SlamLand（脚本版 SlamLand 从双拳举过头顶开始砸，0.09 s 砸到底），所以**自己的 SlamLand 要从 SlamDive 的姿势开始**，
  否则 0.03 s 内拳头会先弹回头顶。
- 渲染开关、骨骼与其它可见状态相同（拳套开、普通右手关；68 根骨全打；手臂骨只转不移不缩放）。
- 外部动作入口：在构建描述的 `controller.states[]` 里加一项 `{"name": "SlamDive", "take": "SlamDive", "loop": true, "next": null, "length": <秒>, "renderers": <与 SlamHold 相同>}`，FBX 里放这个 take；
  脚本版没有这个状态，`--fill-missing script` 补不上（缺了报"既不在 FBX 里，也没有脚本版"）。

---

## 2. 第三人称身体

### 2.1 起始素材

```
PYTHONPATH=modkit/assets python3 -m gfassets.herobody start --body <规格目录>/body.json -o <目录> [--refs pistol_stand,pistol_run_f] [--no-blender]
```

需要本地游戏资源包索引。规格目录由 `build_body.sh` 生成，示例是 `modkit/dev/build/pugilist_body/basic/spec/`。命令产出：

| 文件 | 内容 |
|---|---|
| `body_start.blend` | 骨架 `BodyRig`：骨骼名与静止关节等于 `body.json`；Blender 里用自然朝向，头在关节、尾指向子骨。另有参考网格 `body_reference`（不可选中，只看蒙皮效果），以及参考动作 `ref_<键>`（默认持枪站立和向前跑，30 fps） |
| `blender_body.py` | 同一个脚本也存进了 .blend 的文本块：导出、烘焙、起始场景都在里面 |
| `clip_keys.json` | 键表：角色、循环、时长、站位参考、含义 |
| `anim/<键>.anim` | 每个键转换好、**未做站位修正**的 clip（30 fps）。这是 Unity 作者的起点，也是 `--anim-dir` 的格式。原样放回去，结果与不覆盖时语义一致 |

在 Blender 里做动作的流程：

1. 复制一份参考动作，改名成 clip 键（例如把 `ref_pistol_stand` 复制成 `pistol_stand`），在它上面改；也可以从静止姿态新建 Action。`ref_` 开头的动作在烘焙时会被忽略。
2. 每个 clip 键一个 Action。名字写 `<键>` 表示用到这个键的所有角色；写 `<角色>.<键>` 只覆盖一个角色，例如 `show.show_win`，它优先于 `<键>`。
3. 做完后在文本编辑器里打开 `blender_body.py`，点"运行脚本"，导出 `<.blend 所在目录>/body_anim.fbx`。参数固定：只导骨架和动作，自动加 `0Rest`。无界面导出：`Blender -b body_start.blend -P blender_body.py -- export <输出.fbx>`。

### 2.2 动作约定

- 动作做在**我们的骨架和比例**上：身高约 1.8 m，`Bip001` 是重心，`All_Root` 是根。工具不再按 k 缩放。
- **原地动作**：角色的移动由游戏负责，clip 里不要带位移。检查项与上限：
  - `Bip001` 离第 0 帧的水平距离：循环 clip ≤ 1.0 m，一次性 clip ≤ 3.0 m；
  - 循环 clip 一圈的水平净位移 ≤ 0.10 m。
- **循环 clip 首末帧一致**：任一骨的局部旋转差 ≤ 2°，`Bip001` 位置差 ≤ 1 cm。

  注意：原版 110 的部分循环 clip 本身就没闭合，例如 `pistol_run_r` 差 24°、`help_loop` 差 30°。从参考 `.anim` 改的时候要把首末帧对齐，否则通不过。
- **只搬旋转**：每根骨的局部旋转都会用上。位置只保留 `Bip001`（重心）、`Bip001 Prop1/Prop2`（武器握持偏移）和 `All_Root`；骨长和缩放丢掉。
- **`All_Root` 不用动**：它按身体静止姿态算。工具会给每个角色叠上站位修正（脚点与朝向对齐模板 110，见 `tools/README_body.md`「站位」），和转换的 clip 一样。

  站位参考键被覆盖时，站位按作者 clip 的第 0 帧对齐。各角色的站位参考：队友 = `pistol_stand`，大厅 / 主界面 / 选人 = `idle`，结算 = `show_win`。
- 循环与否照模板的这个键：作者 clip 自己的 `m_LoopTime` 不生效，不同时会给出提示。帧率任意，按时间重采样到 30 fps。
- controller 里的过渡用的是归一化退出时间，例如 `down` 播到 75.8% 接 `dying`。clip 长度变了，过渡点按比例跟着变。

### 2.3 29 个 clip 键

时长是模板 110 转换版的时长，作参考；作者可以改。

| 键 | 用在 | 循环 | 时长 | 含义 / 关键帧 |
|---|---|---|---|---|
| `pistol_stand` | 队友 | 是 | 2.0 | 持手枪站立（GunPose 层 Pistol 混合树的中心）。第 0 帧是队友的站位参考 |
| `pistol_run_f` / `_r` / `_b` / `_l` | 队友 | 是 | 1.0 | 持手枪向前 / 右 / 后 / 左跑（混合树按 MoveDirX/Y），原地 |
| `ar_stand` | 队友 | 是 | 2.0 | 持步枪（双手武器）站立。弓、矛也用这一组 |
| `ar_run_f` / `_r` / `_b` / `_l` | 队友 | 是 | 1.0 | 持步枪四向跑，原地 |
| `melee_stand` | 队友 | 是 | 2.667 | 近战武器站立（WeaponType > 1600） |
| `melee_run_f` / `_r` / `_b` / `_l` | 队友 | 是 | 1.0 | 近战四向移动，原地 |
| `down` | 队友 | 否 | 1.033 | 倒地。播到 75.8% 过渡到 `dying`，末帧要接 `dying` 第 0 帧 |
| `dying` | 队友 | 是 | 2.0 | 濒死趴地。被救时过渡到 `rise`，移动时过渡到 `crawl_*` |
| `rise` | 队友 | 否 | 1.033 | 被救起身。起点接 `dying`，播到 75% 回到持枪层 |
| `crawl_f` / `_b` / `_r` / `_l` | 队友 | 是 | 1.0 | 濒死四向爬，原地 |
| `help_start` | 队友 | 否 | 0.8 | 救人：蹲下伸手。播到 97.9% 接 `help_loop` |
| `help_loop` | 队友 | 是 | 2.533 | 救人中 |
| `help_end` | 队友 | 否 | 0.8 | 救人结束起身。播到 85.7% 回到持枪层 |
| `idle` | 大厅、主界面、选人 | 是 | 1.667 | 待机展示，三个预制体共用。第 0 帧是它们的站位参考 |
| `show_win` | 结算 | 是 | 2.0 | 结算展示 / 胜利。第 0 帧是结算的站位参考 |
| `show_lose` | 结算 | 否 | 3.267 | 结算失败。播到 95.9% 接 `show_lose_loop` |
| `show_lose_loop` | 结算 | 是 | 1.6 | 失败后的循环 |

### 2.4 在 Unity 里做

适用于 Unity 2018.4 的 GFModAssets 工程。

1. 跑一次 `GFModHeroBodyBuild`。`build_body.sh` 第 4 步就是它，工程里会留下 `Assets/GFModHeroBodyGen/<名字>_selecthome.prefab` 等预制体。
2. 把 `pugilist_selecthome` 拖进场景：它的根是单位变换，骨架是 Biped 局部轴。
3. 在 Animation 窗口里，对带 Animator 的节点新建 clip，或者打开起始素材里的 `anim/<键>.anim` 改。曲线路径必须相对 Animator 节点、从 `All_Root` 开始；路径对不上时报错，并列出路径。
4. 保存的 `.anim` 文件名写 `<键>.anim` 或 `<角色>.<键>.anim`，放进一个目录，然后跑 `build_body.sh … --anim-dir <目录>`。

其余说明：

- Animation 窗口录的欧拉曲线（`m_EulerCurves`）会按 Unity 的 `Quaternion.Euler`（先 Z、再 X、再 Y）采样换成四元数；
- 开关、材质这类非 Transform 曲线会被丢掉，并给出提示；
- 事件不保留。

### 2.5 构建与核对

```
build_body.sh --basic --anim <body_anim.fbx>                       # Blender 做的
build_body.sh --basic --anim-dir <.anim 目录>                       # Unity 做的 / 现成的
build_body.sh --ybot <Y Bot.fbx> --anim <body_anim.fbx> --anim-dir <目录>   # 可以一起给；同一个键只能出现一次
```

也可以只转 clip，不打包：

```
python3 -m gfassets.herobody clips --body <spec>/body.json -o <spec>/clips --anim <fbx> --anim-dir <目录> [--blender <Blender>]
```

处理过程：

- FBX 由 Blender 无界面烘焙（`--factory-startup --disable-autoexec`），逐帧求出 Biped 局部变换。
- 动作 FBX 的骨架也要核对：骨骼名与静止关节等于 `body.json`，偏差上限 5 mm。
- 不认识的 Action 名（既不是键也不是 `<角色>.<键>`）会报错，并列出全部键。
- 输入先拷进 `<工作目录>/<版本>/anim_input/`。
- 每个覆盖都打印来源、长度、`Bip001` 最远距离和首末帧差。`clips/manifest.json` 里对应项带 `"override": true`，`source` 为 `fbx:<动作>` 或 `anim:<文件>`；`overrides` 段列出全部覆盖。
- 打包后照常跑 `herocheck_body`（预制体、clip 路径对得上骨架节点）和预览联系表（`renders/<版本>_*.png`）。

注意：`build_body.sh --basic` 会覆盖入库的 `assets/pugilist/pugilist_body_basic.bundle`。带外部动作试验时，用 `GFMOD_BODY_WORK=<别的工作目录>`，事后把入库的包还原。外部动作的身体包同样建议以 `optional` 包的形式登记。

自测：`python3 tools/body_anim_selftest.py`，需要游戏资源包索引与 Blender。它造的"动画师作品"是：

- `pistol_stand` = 参考动作原样复制；
- `idle` = 右上臂多抬 25°；
- 再加一个目录里的 `show.show_win.anim`。

验证结果：

- 整条链（起始场景 → FBX → 烘焙 → .anim）与转换的 clip 逐帧一致，误差 1.2e-5；
- 没覆盖的 clip 语义不变，误差 3e-6；
- `idle` 覆盖到三个展示角色；
- 同一个键给两份、Action 名不对，都会报错。

单元测试：`modkit/assets/tests/test_herobody_anim.py`。

---

## 3. 没做的 / 限制

- 都没进游戏看过，只在离线渲染与核对里看过。
- 技能手：
  - 渲染开关只能按状态设常量（描述里的 `renderers`），不能在动作里逐帧开关；
  - 网格只支持一个材质，不支持形态键；
  - 外部动作不做数值抽查，只做通用检查。
- 身体：
  - 只能覆盖现有的 29 个键，不能加新状态、新层（开火后坐、换弹、跳跃、近战攻击层都没有）；
  - 骨骼缩放、骨长变化会被丢掉；
  - clip 事件不保留；
  - 身体网格的外部来源走 Y Bot 改绑那条路（`bl_ybot_rebind.py`），不在本文范围。
