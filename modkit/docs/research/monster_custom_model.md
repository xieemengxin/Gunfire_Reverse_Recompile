# 调研：怪物使用任意模型（自有骨架 + 自有动作）

日期 2026-12-01。只读调研，没进游戏、没用测试机。

**来源**
- 客户端：IDA 库 `reverse_bin/GameAssembly.dll.i64`。这是**旧版二进制**（2026-09-16），与测试机当前版（2026-11-04）不同，见 [custom_skeleton.md](custom_skeleton.md) 第 13 节。
  - 正文的地址都是 IDA 库里的 VA。附录另列当前版同名方法的入口 VA，取自当前版 `modkit/dev/build/stubs/work/dump/script.json`；只按名字对上，没有逐条复核逻辑。
  - 调用序列与字符串引用用 `dev/client_calls.py` 同款读法整理（旧版 DLL + `script_map.pkl`）。
- 逻辑层：`decompiled_data1_full/clientlogic`，下称 CL。
- 资源：
  - 本地导出 `modkit/dev/build/assets/export/monster_2101/reference/`（预制体层级、controller）。
  - `modkit/dev/build/research_shell/ggm/globalgamemanagers`（TagManager 的 tag 与层名，UnityPy 读）。
  - `modkit/dev/build/tables/modeldata.json`（客户端 modeldata 导出表）。
- 平台代码：`modkit/loader`、`modkit/sdk/gfmod_sdk`、`modkit/runtime/gfmod`。

**标注**
- **[IDA]**：反编译 / 反汇编里看到的。
- **[dump]**：`dump.cs` 的类型与字段。
- **[资源]**：离线读资源得到的。
- **[CL]**：逻辑层反编译源码。
- **[平台]**：本仓库代码。
- **[推断]**：没有直接证据。
- **[待实机]**：必须进游戏确认。

---

## 0. 结论

### 0.1 怪物能不能用任意骨架：游戏本身允许，但预制体要满足一份"约定"

用户的判断基本成立。客户端没有任何机制按骨架去驱动怪物，也没有"按骨名把手搬到枪上"这类约束。怪物的表现由四样东西决定，都与骨架结构无关：

| 方面 | 游戏怎么认 | 依据 |
|---|---|---|
| 通用动作（移动、受击、死亡、出生、跳跃、转身、警戒） | 只按 **Animator 参数名**设 Bool / Float / Trigger | 1.5 节 |
| 命中与爆头 | 按**碰撞体的层与 tag**。tag 在 `Mon_Hit_Part.HPDict` 里的下标就是逻辑层的 `MONSTER_PART_*`，`Monster_Weakness` = 弱点 | 1.4 节 |
| 挂点（血条、瞄准、中心点、特效） | 按**节点名**找，多数找不到有退路 | 1.3 节 |
| 逻辑层（命中判定胶囊、寻路半径、出手时刻） | 按模型号查表、按技能配置的帧数计时，不读动画事件 | 2 节 |

不过"任意"有前提：作者的预制体必须照抄一份约定（第 6 节）。其中缺了会**空引用**的有：

- 根节点上的 `AnimCtrl`。
- 血条挂点 `MonsterHp`。
- `HitedShakeCtrl`（或 `HeadShakeCtrl`）。
- `RagdollModelFile` 非空时，`Bip001 Head`（或调用方传入的部位名）。

缺了会**静默失效**的有：

- 命中碰撞体（层 11 + tag）：没有就打不中、没有爆头。
- `MaterialCtrl`：没有就没有受击闪光、描边、溶解。
- Animator 参数名对不上：对应的动作不播。

真正写死**骨骼名**的地方只剩下面这些，大多有退路：

- `Bip001 Footsteps`：行走特效，找不到就不挂。
- `Bip001 Pelvis` → `Body`：消散特效，名字可由 `DisappearEffectPos` 指定，找不到就跳过。
- ragdoll 施力用的 `Bip001 *`：找不到就用根节点。
- `CreateNoColRagdoll` 的缺省部位 `Bip001 Head`：找不到会空引用，见 1.6 节。

### 0.2 现在差什么：都是工具链加的限制，不是游戏的

1. **模型被绑死在 `motion` 上。**
   - 客户端 modeldata 行整行克隆 `motion` 的行，只换预制体路径（`ClientTables.cs:218-247`、`Looks.cs:88-117`）。死亡方式 `DieInfo`、跳跃帧 `JumpInfo`、半径 / 高度、音效、特效、命中材质 `ModelMetal` 都照抄。
   - 逻辑层 `g_ModelDefine` 深拷贝 `motion` 的项（`runtime/gfmod/_monster.py:509-513`），碰撞胶囊、寻路半径、跳跃 / 躲避帧都照抄。
   - 作者模型的体型、死亡方式只要和 `motion` 不同，就对不上，而作者现在**改不了**这些。
2. **预制体只能顶替模板的同名预制体。**
   - `Looks.Template` 先按模板路径载入原版预制体，再整个换成资源包里的（`Looks.cs:137-187`）。
   - `motion` 的死亡方式要用到的附属预制体（碎尸 `_Ragdoll`、斩杀布娃娃 `_Slay_Ragdoll`、失衡布娃娃 `_Unbalance_Ragdoll`）如果不一并提供，死亡时会显示**原版怪的模型**。
3. **`monster_anim` 的 `trigger` 按 `motion` 的原版触发器词表核对**（`build.py:729-765`）。自有 controller 的触发器名会在构建期报错。只能用 `state=`，而它只在第 0 层 `CrossFade`（`MonsterSkillRun.cs:145-171`）。
4. **构建期不检查预制体约定。** SDK 只校验 bundle 文件头和键（`build.py:1103-1155`），不读包内容。缺节点 / 组件只会在实机空引用。
5. **Unity 工程只有部分游戏脚本桩。**
   - 现有：`AnimCtrl`、`MaterialCtrl`、`AkGameObj`、`AkEvent` 等。
   - 没有：`HitedShakeCtrl`、`FlawInfo`、`TransformAnimationMusicCtrl`、`RagdollCtrl`、`M1PositionConstraint`。可用 `stubs/gen_stubs.py --roots` 生成（`unity/README.md:12-20`）。
6. **原版怪物技能不适合配自有骨架。** AI 招式里写原版怪物技能号时，客户端的原版 `CAction` 会按原版触发器、原版骨名 / 节点名（`muzzle` 等）做表现，自有骨架上会错位或不播【推断】。只用 `@skill(host="monster")` 的 mod 技能就没有这个问题：位置词 `front / muzzle` 是脚下加偏移，不是骨骼（`skillspec.py` `MONSTER_DEFAULT_OFFSET`）。
7. **怪物本体的音效 / 特效字段改不了**（第 5 节）。

### 0.3 五个问题的一句话结论

| # | 结论 | 程度 |
|---|---|---|
| 1 | 客户端按组件 / 节点名 / 层 / tag / Animator 参数名认怪物，不按骨架。必需项与可选项见第 6 节 | IDA 已证实；个别调用方没查清（第 9 节） |
| 2 | `g_ModelDefine` 是按模型号的普通字典，作者完全可以自己给（键是自己的模型号，合规），现在由平台深拷贝 `motion`。<br>出手时刻、硬直时长由逻辑层技能配置与属性（`ThumpFrame` 等）决定，不读动画事件。<br>跳跃 / 躲避的帧数在 `g_ModelDefine` 里，和动画长度要匹配 | CL 已证实 |
| 3 | 加载器能把整个预制体换成自有骨架 + 自有 controller 的预制体。坏在：附属预制体、modeldata / `g_ModelDefine` 照抄 `motion`、`trigger` 词表、没有约定检查 | 代码已证实；**怪物资源包预制体从没实机跑过** |
| 4 | 能。SDK 与加载器走同一条路（`ModSkills.cs:1218` → `ModFire.cs:475` `ModEffect`），构建不拦 | 代码已证实；未实机 |
| 5 | 来自 modeldata 行的 `DisappearSound / MovementSound / ModelMetal / BornEffectID / WalkEffectID / DisappearEffect* / SoundEffectInfo`、预制体上的 `TransformAnimationMusicCtrl` 与 `Sound` 节点，以及逻辑层模板的 `m_CreateEffect / m_BornActionInfo`。现在都照抄 `motion` / 骨架，mod 不能改 | IDA + CL 已证实 |

---

## 1. 客户端对怪物预制体的要求

### 1.1 创建链与组件

**模型创建：`NewPlayerObject.CreateModel` [IDA 0x181379a30]**
- 怪物走最后一支：`ObjectPoolManager.CreateGameObjectByPrefab(modelData.ModelFile, true)`，实例名改成 ObjectID 的字符串（0x18137a8c8）。
- 然后 `GOUtility.GetTransformByName(gameTrans, "CenterPoint")` 取中心点，找不到就用根（0x18137a92c–0x18137a971）。
- 再登记 `Ins2PidDict[根实例号] = ObjectID`（0x18137a9e0）。
- `ModelFile` 为空只打 `modelPath is null` 的错误日志。载入失败（实例为空）会空引用。

**组件挂载：`PlayerFactory.PFMonster.InitMonsterCom` [IDA 0x181014720]**
- 依次挂 `OCModel`、`OCFindBug`、移动组件（普通怪是 `OCServerMoveNS.NMCom`，几个 Boss / 飞行怪按 SID 特判）、`InitRagdollCom`、`OCState`、`OCBloodBar`、`OCMonsterEffect`、`OCMonsterSound`、`OCBehavior`、`OCMsgPanel`、`OCSign`、`OCBodyPart`、`OCHitedShake`、`OCMonster`、`OCScale`、`OCGMInfo`、`OCMonsterBeAim`、`OCColliderCtrl`（生存模式另挂 `OCSwitchMonsterCollider`）。
- `NewPlayerObject.InitAllCom` [IDA 0x18137c3f0] 另挂 `OCShieldCal / OCArmorCal / OCEnergyCal / OCAni / OCMat`。
- 这些组件只在构造时读预制体。下面各节是它们读的东西。

### 1.2 根节点上的组件

| 组件 | 谁读 | 缺了会怎样 | 依据 |
|---|---|---|---|
| `Animator` | `OCMonster` 构造取 `GetComponent<Animator>`；`AnimCtrl.Awake` 取同一节点的 Animator | 缺了 `AnimCtrl.hasAnimator = false` 并打错误日志，所有动作不播 | [IDA 0x1808000a9、0x181467680] |
| `AnimCtrl` | `NMCom` 构造取 `GetComponent<AnimCtrl>`；为空打 `MonsterModelError` 后**马上解引用** `Ani.HasTurnParam` | **空引用**，移动组件构造失败 | [IDA 0x1818108cc–0x1818109ee] |
| `MaterialCtrl` | `OCMat`、`OCColliderCtrl`、`ServerMoveBase` 构造 | `OCMat` 判空（[IDA 0x1807fafe8]），`OCMat.SetFloat` 也判空（[IDA 0x1807f9fa2]）。缺了不崩，但受击闪光 / 描边 / 溶解全部无效 | IDA |
| `HitedShakeCtrl` 或 `HeadShakeCtrl` | `OCHitedShake.HitedShake`：两者都取不到时走到空引用 | 受击晃动时**空引用** | [IDA 0x1807f5c00，0x1807f5d06 → 0x1807f5d5b] |
| `AimIK` | `AnimCtrl.Start` 有才配置 | 可省 | [IDA 0x181469fd0] |
| `TransformAnimationMusicCtrl` | 按 Animator 状态名播 Wwise 声音（字段 `m_AnimatorStateinfo / m_AniLoop`） | 没有就没有动作音效 | [dump] |

`AnimCtrl.HasTurnParam` 是序列化字段：
- 为真时用 `TurnHeavyDirCtrl`，会设 `Turn / TurnDir` 两个参数（[IDA 0x181810a37]、`TurnDirCtrl.SetTurnDir` 0x181822d60）。
- 为假时用 `TurnSimpleDirCtrl`。

### 1.3 按名字找的节点

`GOUtility.GetTransformByName` 先找直接子节点，再深度优先找第一个同名节点；结果按"根 + 名字"缓存，**找不到的 null 也缓存**（custom_skeleton.md 第 4 节）。所以节点必须在打包时就放进预制体。

| 节点 | 谁找（IDA） | 方式 | 缺了会怎样 |
|---|---|---|---|
| `MonsterHp` | `OCBloodBar.InitTransCom` 0x180e3d480（先 `Find`，再递归）；`OCMsgPanel.GetMsgPanel` 0x180802640 | 直接子节点 / 递归 | **血条每帧空引用**：`IsUpdatePos` 0x180e3d7d0 拿 `m_CalposTran.position` 不判空 |
| `CenterPoint` | `CreateModel`；状态特效、锁定 UI、复活特效等 | 递归 | 退到根 |
| `aimat`（2101：层 17 `AimatCollider`，tag `AccAim`，下挂 `point1 / point2`） | `OCMonster` 构造 `Find("aimat")` 并取它的碰撞体；`AimAssistCtrl.GetTargetTransform` 0x180fd6860；`NormalAbsordCom.GetTargetTransform` 0x180e1f8a0（吸附取 `aimat` 的前两个子节点中更靠近准星的那个） | 直接子节点 / 递归 | 退到 `Root` 节点，再退到碰撞体本身 |
| `All_Root` | `OCMonster` 构造 `Find`（[IDA 0x1807fffe0]）；`HitEffectManager.SetHitEffect`；若干原版技能 Cartoon | 直接子节点 | `OCMonster.allRoot` 为空。`SetAllRootActive` 走 `ChangeLayer`，没发现不判空的用法【推断：无害】 |
| `move`（2101：层 15 `MoveCollider`，胶囊） | `NMCom` 构造 `Find("move")` 取胶囊半径 × lossyScale 作 `transRadius` | 直接子节点 | 有判空，`transRadius` 保持缺省 |
| `ShowShield / DestoryShield / Shield_Barriar / Armor / Body` | 护盾 / 破甲表现（`OCMonster.SwitchShieldBarriar`、`OCRagdollNormal.SetShieldActive`、`OCBloodBar.CreateBloodUI` 里 `ArmorMax > 0` 时） | 递归 | 只有带护盾 / 护甲的怪用到；缺了打日志（`没有 Shield_Barriar 节点`） |
| `Bip001 Footsteps` | `OCMonsterEffect.CreateMoveEffect` 0x1807fc3f0（行走特效 `WalkEffectID`） | 递归 | 找不到就不挂 |
| `Bip001 Pelvis` → `Body`，或 `DisappearEffectPos` 指定的名字 | `OCRagdollBase.AddDisappearEffect` 0x181903be0（死亡消散特效） | 递归 | 都找不到就跳过 |
| `CenterPoint_1 / CenterPoint_2` | `OCBodyPart.GetCenterTrans` 0x180efe320（移动状态 1 / 2 时） | 递归 | 返回 null，调用方 `FlawManager.AddFlaw` 判空后不加破绽 |
| `All_Root/Bip001` | `OCMonsterSound.DeadView` 0x1818188f0 | 路径 | 只对 `followMonster` 名单里的模型号用。mod 模型号不在名单里，走不到 |

### 1.4 命中：层、tag 与部位

**命中对象怎么归到怪物**
- `SkillFunction.GetRaycastID` [IDA 0x1816ee490] 取碰撞体的 `Transform.GetRoot()`，按根实例号查 `Ins2PidDict`。查不到就把根的名字转成 ObjectID。
- 所以碰撞体只要在怪物根下面，任何深度都行。

**射线打得到哪些层**
- 游戏射线掩码 `0xC0111811`，即层 0 / 4 / 11 / 12 / 16 / 20 / 30 / 31（平台已有记录：`loader/ModSkills.cs:814`、`docs/skill_from_scratch.md:107`）。
- 2101 的命中碰撞体都在层 11 `Monster`；`aimat`（层 17）、`move`（层 15）不在掩码里，打不中 [资源]。
- 因此**命中碰撞体放在层 11**【推断：这是射线掩码与 2101 资源的交叉结论，各种武器的命中检测没有逐一核对】。

**部位怎么认**
- `Mon_Hit_Part..cctor` [IDA 0x1810ff850] 建的 `HPDict` 是一个 tag 名数组，下标就是部位号。
- 下标与逻辑层 `MONSTER_PART_*` 一一对应（[CL] `cl_cscommondef/cs_fight.py:700-727`）。
- 伤害类型映射 `g_HitPartToType`（同文件 `:733-743`）：`Monster_Weakness`(2)、`Flaw`(22)、`Weakness_Flaw`(23) 是 `DAM_TYPE_WEAKNESS`（弱点伤害）；`Monster_Shield`(8) 等是护盾类。

| 下标 | tag（TagManager 序号） | 逻辑层 |
|---|---|---|
| 1 | `Untagged`（0） | `MONSTER_PART_UNTAGGED` |
| 2 | `Monster_Weakness`（20010） | 弱点（暴击） |
| 3 / 4 / 5 / 6 / 7 | `Monster_UpperLeft / UpperRight / UpperBody / UnderLeft / UnderRight`（20011–20015） | 普通部位 |
| 8 / 13 | `Monster_Shield`（20008）/ `Monster_Hardness`（20039） | 护盾 / 硬化 |
| 其余 | `Monster_Boom / ElbowLeft / ElbowRight / Stomach / LeftGun / RightGun / PartAttach / PartWeakness / Water / PartHardness / PartSeckill / Barriar / Flaw / Weakness_Flaw / EnergyShield* / S6ChallangePfShield` | 见 `cs_fight.py` |

- 2101 [资源]：
  - `Bip001 Head` 的胶囊 tag 20010（弱点）。
  - 四肢与 `Spine1` 的胶囊 tag 20013（`UpperBody`）。
  - `aimat`、`freemat` 是 tag 20020（`AccAim`）。
- tag 名来自 `globalgamemanagers` 的 TagManager（序号 = 20000 + 下标，与 `gfassets/herobody.py:99` 的约定一致）。
- 部位还决定**受击动作**：`ServerMoveBase.ServerBeHitShow` [IDA 0x18181fe80] 用 `GetPartNameByIndex` → `GetHitTriggerName` 把部位换成触发器名（表在 1.5 节）。
- 碎尸 / 布娃娃的施力骨由 `GetHitPartObjectName` 决定：弱点 → `Bip001 Head`，左上 → `Bip001 L UpperArm`，其余 → `Bip001 Pelvis`。找不到就对根施力（见 1.6 节）。
- 死后 `OCRagdollBase.DeadView` [IDA 0x181904af0] 把根下所有 `CapsuleCollider` 的 `isTrigger` 设为 false。作者骨上的胶囊死后会变成实体碰撞，与原版相同。

### 1.5 Animator 参数约定（代码写死的名字）

参数都经 `AnimatorInterface.Set*WithAnimCtrl` → `AnimCtrl.Set*ByID(哈希)`（[IDA 0x18096ecf0]）。`AnimCtrl.Awake` 关掉了 `logWarnings`（[IDA 0x1814677a2]），controller 里没有的参数只是不生效，不报错。

| 名字 | 类型 | 谁设 | 用途 |
|---|---|---|---|
| `IsMove` | Bool | `NMMoveState.Enter` [IDA 0x181815010]、`NMIdleState.Update / StandStop` | 移动 / 站立 |
| `Speed` | Float（`PlayerProp.Speed / 100`） | 同上、`ServerMoveBase.PropSpeedChange`、`PropFightStatus` | 移速混合 |
| `MoveDir`、`MoveDirX`、`MoveDirY` | Float | `ServerMoveDataBase.UpdateMoveDir` 0x1818217a0、`ClearAniMoveArg` 0x181820f30 | 方向混合 |
| `Patrol`、`Run`、`Sprint` | Bool | `ServerMoveBase.ChangeMoveStatus` [IDA 0x18181ec00]：MoveStatus 1 / 2 / 3 | 巡逻 / 跑 / 冲刺 |
| `IsWarning` | Bool | `ServerMoveBase.PropFightStatus` [IDA 0x18181f770]：战斗状态 2 → true，1 → false（同时 `Speed` = 0） | 警戒 / 战斗待机 |
| `Turn`、`TurnDir` | Bool、Float（角度 + 180） | `TurnDirCtrl.SetTurnDir` [IDA 0x181822d60]，只在 `HasTurnParam` 时 | 原地转身 |
| `Jump` | Bool | `NMJumpState.Enter / Update / Exit` | 跳跃（时长见 2.2 节） |
| `LightHit` | Trigger | `ServerBeHitShow` shtype = 0 | 轻受击 |
| `HitWeakness`、`HitUpperBody`、`HitUpperLeft`、`HitUpperRight`、`HitUnderLeft`、`HitUnderRight` | Trigger | `ServerBeHitShow` shtype = 1 / 2，按部位（`Mon_Hit_Part.GetHitTriggerName` 0x1810ff4b0；未知部位 → `HitUpperBody`） | 重受击（硬直）。shtype = 1 时随后切回 `SMIdleState` |
| `RepelBack` | Trigger | `NMData.BeatBack` 0x1818128e0 | 击退 |
| `IsAlive` 等 6 个 Bool | Bool = false | `OCRagdollBase.DeadView`：`Patrol / Sprint / IsWarning / Jump / Run / IsAlive` | 死亡时清移动状态 |
| `Die` | Trigger | `OCMonster.BeKillView` 只对 `Boss_Wind` 直接设（[IDA 0x1807fd76d]）。普通怪的死亡表现走 Bolt 行为节点 9（`BehaviorMannager.InitBehaviorNode(ObjectID, ActionID, 9, …)`，0x1807fd60c） | 死亡动作。Bolt 行为里具体设什么没有逐个查【推断：英雄的 Bolt 1005 设的是 `Die / IsAlive`，custom_skeleton.md 5.3】 |
| `Show`（或模板 `m_BornActionInfo` 的键） | Trigger | 逻辑层 `GS2CMonsterActionSM(怪, 1, 动作名)`（[CL] `cl_monster/mobject.py:128-137`），客户端类型 1 = `OCAni.SetTrigger` | 出生动作。时长由逻辑层的 `STATE_MONSTERBORN` 控制 |
| 状态表的 `AnimatorType` | Bool = true | `OCState.AddStateEff` [IDA 0x180987540]：客户端 `statedata` 行的 `AnimatorType` 非空就设 | 原版眩晕 / 冰冻等状态动作。具体名字没查清（第 9 节） |
| `Unbalance`、`Slay` 等 | 见调用方 | Bolt `CAction8123`、`CartoonAction3274300 / 01`（失衡）；英雄 218 的 Cartoon 1324xx / 1328xx（斩杀） | 特定玩法的动作，可选 |
| `Hatch` | Bool | `OCMonster.start / finish / failHatchView` | 只对孵化类怪 |

**状态名**
- 代码不按状态名播怪物的通用动作，只设参数。
- 2101 每层都有一个 `DefaultResetState` [资源]；代码里有取它哈希的函数 `EngineAnimatorInterface.GetDefaultResetStateHash` [IDA 0x181805cb0]，但调用方没查清（第 9 节）。照抄更稳。

**动画事件**：`AnimCtrl.AniCallBackFunc` [IDA 0x181467460] 只把"参数名_类型"形式的事件转成对自己 Animator 的 `SetX`，不影响逻辑。

### 1.6 死亡、布娃娃与附属预制体

`NewPlayerObject.InitRagdollCom` [IDA 0x18137c720] 按 modeldata `DieInfo[0].DieType` 选死亡组件。几个特殊 SID 另有专用组件：雪山 Boss → `FourBoss`，UFO → `UFO`。

| DieType（`Monster_Die_Type..cctor` 0x181100af0） | 组件 | 用到的附属预制体与节点 | 原版怪物行数 [资源] |
|---|---|---|---|
| 0 `ANIMATOR_TYPE` | `OCRagdollPlayAni` | 不用。播死亡动作后溶解：`OCMonster.startDissolve` 写材质属性 `_DissolveAmount / _DissolveNoise / _DissolveEdgeTex…` 与关键字 `ENABLE_DISSOLVE`，经 `MaterialCtrl` | 55 |
| 1 `RAGDOLL_TYPE` | `OCRagdollNormal`（生存模式另有 `Survivor`） | `AddRagdoll` [IDA 0x181907bb0] 在原位置 / 朝向实例化 `DeadModelFile`（不拷姿态），隐藏原模型。<br>`AddRagdollForce` 0x1819077f0 按命中部位找 `Bip001 *`，找不到就用根；有 `Rigidbody` 且非 kinematic 才施力。<br>`DeadModelFile` 载不到就把原模型当布娃娃 | 103 |
| 2 `BROKEN_TYPE` | `OCRagdollBreak` | `CreateBrokenRagdoll` 用 `DeadModelFile`（碎块）与 `Armor / Body` 节点 | 33（含 2101） |

`RagdollModelFile`（斩杀用，如 `2101_Slay_Ragdoll`）与 `UnbalanceRagdollModelFile`（失衡用）只被 `OCRagdollBase.CreateNoColRagdoll` [IDA 0x181904170] 读：
- 字段为空就直接返回。
- 非空时实例化它，并在原模型上 `GetTransformByName(part)`（缺省参数 `part = "Bip001 Head"`，[dump] `dump.cs:1163109`），**找不到会空引用**（0x1819045ba 之后的分支）。
- 调用方经虚表调用，没查清【推断：英雄 218 的斩杀 / 失衡机制】。
- 结论：自有骨架的怪要么提供同名部位节点，要么让这两个字段为空。现在平台照抄 `motion` 的行，2101 两个字段都非空。

`GalleryModelFile`（`_model`）：
- 图鉴由 `monstergallerydata` 驱动（`CollectionMonsterPanel_logic` 等读 `MonsterGalleryData`）。
- mod 怪物不进图鉴，击杀统计在逻辑层就被拦掉（monster_tables.md「存档过滤」）。
- 所以 mod 模型号的 `GalleryModelFile` 不会被读到【推断：没逐一排查所有读者】。

### 1.7 材质

- `MaterialCtrl` 是受击闪光（状态 shader / 菲涅尔）、描边、隐身透明、死亡溶解的唯一入口（`OCMat` 的方法都转给它）。
- `MaterialCtrl` 只认序列化的 `renderList`（custom_skeleton.md 5.3）：作者必须把全部渲染器列进去。
- 溶解要求材质 shader 支持 `_Dissolve*` 与 `ENABLE_DISSOLVE / ENABLE_DIR_DISSOLVE`。
  - 平台的 `ModMaterials` 会把资源包材质换成游戏的 `M1/Character`（assets/README.md「model.json 的 bundle」）。
  - 换过之后满足这个要求【推断：M1/Character 带这组属性，没逐项核对 shader 属性表】。

### 1.8 状态特效、元素特效、出生特效

| 特效 | 挂在哪 | 依据 |
|---|---|---|
| 状态特效（`statedata.EffectPath`） | 挂在**根**上（取根的位置与朝向） | `OCState.AddStateEff` [IDA 0x180987540] |
| 元素状态特效（`ClientStateView.createEffect`） | 按配置的 `parentnode` 找节点；找不到退到 `centerPointTrans` | [IDA 0x181d21f30] |
| 出生特效 | 客户端 `OCMonster.BornView` 读 `EffectData`，在原位置实例化 | [IDA 0x1807fd970] |
| 平台自己的眩晕星星 `DizzyFx`、击飞 `LaunchFx` | 只用渲染器包围盒与子节点，不按骨名 | `loader/LaunchFx.cs:197` 起；`skill_from_scratch.md:938-950` |

逻辑层的生成特效 `m_CreateEffect` 见第 5 节。

### 1.9 破绽（`FlawInfo`）

- 这是英雄 218 的机制。
- `FlawManager.AddFlaw` [IDA 0x1810e0be0] 在 `OCBodyPart.GetCenterTrans`（通常是 `CenterPoint`）上取 `FlawInfo` 组件（序列化的破绽位置列表）；没有就不加破绽。
- 2101 的 `CenterPoint` 挂着 `FlawInfo / RandomPoint / M1RotationConstraint` [资源]。
- 可选。不加的话 218 打这只怪没有破绽。

### 1.10 按模型号写死的客户端名单

`MonsterDefine.Shape2EffectPath`、`SpecailHVShapeLst`、`OCMonsterSound.followMonster`、`LayerTwoBossShape` 等名单都按原版模型号写死 [dump]。mod 模型号（SID + 10000）不在任何名单里，一律走缺省分支。`GetMonsterModelType` 按 FightType 分档，不看模型 [IDA 0x181371ff0]。

### 1.11 原版 2101 预制体（参照）

```
2101 (L11)  Animator, MaterialCtrl, AnimCtrl, AimIK, TransformAnimationMusicCtrl, HitedShakeCtrl
  ShowShield / DestoryShield      护盾表现
  move (L15, CapsuleCollider)     移动半径
  aimat (L17, tag AccAim, Capsule) / point1, point2 (M1PositionConstraint)   瞄准、吸附
  MonsterHp                       血条挂点
  All_Root / Bip001 / …           骨架。胶囊：Head = Monster_Weakness，四肢 / Spine1 = Monster_UpperBody，均在 L11
       … Spine1 / CenterPoint (M1RotationConstraint, RandomPoint, FlawInfo)
  monster_body_2002_11 (SkinnedMeshRenderer)
  Sound (L0, AkGameObj, AkEvent)
  freemat (L2, tag AccAim, Capsule)   标记射线（MarkSystemManager.RayCheck）
```

controller `2101` 的层：`Base Layer / Move / Weapon_Up / LightHit_FullAdditive / Hit（UpperBody, Weakness） / Weapon_Hands / FullOverride / Slay / Unbalance` [资源]。

---

## 2. 逻辑层的约束

### 2.1 `cl_modeldefine.g_ModelDefine`

按模型号的字典，655 个键（`cl_modeldefine.py:6`）。`GetModelDefine` 取不到返回 None（`:668-673`），多数调用方直接解包，取不到会抛异常。

| 键 | 含义 | 主要读者 |
|---|---|---|
| `Physx` (半径, 高) | 服务器的碰撞胶囊，**也是服务器技能命中判定的形状** | `cl_warrior.py:245`（`SkillCheckArgs`）、`cl_modeldata.py:127`（`CCtrlCapsuleModel`） |
| `NavMesh` (半径, 高) | 寻路代理；半径上限 `g_MaxNavMeshRadius = 5.0` | `cl_movectrl/crowdctrl.py:568,885`、`flyctrl.py:134`、`cl_scene/mobject.py:191` |
| `Jump` (速度, 高度, (起跳缓冲, 落地缓冲, 上升) 帧) | 跳跃速度 / 高度与时间配置（帧 × 0.01 秒）。**要与跳跃动作长度匹配**：2101 为 (26, 50, 0)，与客户端 modeldata `JumpInfo` 的 `JumpPrepareTime 26 / JumpDownTime 50` 同值 | `crowdctrl.py:573-575,785,888` |
| `Thump` (秒, 最远距离) | 重击时的推移 | `cl_monster/mobject.py:436-447` |
| `Dodge` (前, 中, 后) 帧 | 躲避时长（AI 躲避组用） | `cl_monster/mobject.py:92` |
| `FixedTopHeight` | 头顶高度（飘字等） | `cl_world.py:436`、`cl_action/ac_pfative.py:808` |
| `Box` | 只有 28 个障碍物 / 建筑模型有 | `resdata.py:333` 等 |

**能不能由作者给：能。**
- 这是普通字典，键是 mod 自己的模型号（SID + 10000）。写自己的值不算顶替原版 ID。
- 从零英雄也已经这么做了，照抄 1001 的定义：`runtime/gfmod/_hero.py:39,413`。
- 现在怪物是 `copy.deepcopy(g_ModelDefine[motion])`（`runtime/gfmod/_monster.py:509-513`），`motion` 必须是原版模型号（`:201-205`）。这是平台加的限制。

### 2.2 时长与出手时刻：逻辑层定时，不读动画事件

| 项 | 由谁决定 | 依据 |
|---|---|---|
| 技能出手时刻 | 技能节点的计时帧。原版例：`p21822.CCartoon0.InitSuccess` 里 `EnableCtrl(skill, 25, 0)`，0.25 秒后进下一个节点打伤害 | [CL] `cl_platformdata/pc/monsterpf/p21822.py:41-43` |
| mod 怪物技能出手时刻 | 平台 `@skill(host="monster")` 节点的 `time`（monster_from_scratch.md） | — |
| 重受击硬直 | 属性 `ThumpFrame`，`StruckIgnoreFrame` 是之后的免疫帧。两者都在 `g_MonsterAttr` 里，作者已经能用 `attrs` 改 | [CL] `cl_monster/mobject.py:404-437`、`cl_formula.py:414` |
| 出生动作时长 | 模板的 `m_BornActionInfo = {'Show': 时长}`：逻辑层发触发器，再加同样时长的 `STATE_MONSTERBORN` | [CL] `cl_monster/mobject.py:128-137`。2101 为空，188 个模板为空 |
| 跳跃 / 躲避帧 | `g_ModelDefine` 的 `Jump / Dodge`（2.1 节） | — |

客户端动画事件只转 Animator 参数（1.5 节末），逻辑层收不到。

**作者要保证的**：自有动作的长度和这些数值对得上（攻击动作 vs 节点时长、受击动作 vs `ThumpFrame`、跳跃 / 出生动作 vs 配置）。对不上不会坏，只是动作和判定不同步。

### 2.3 命中部位

客户端把命中碰撞体的 tag 下标作为 `HitArea` 报给逻辑层（1.4 节）。逻辑层按 `g_HitPartToType` 定伤害类型。与骨架无关，只要 tag 写对。

---

## 3. 现有平台能力的真实边界

### 3.1 能做到的

**资源包预制体整个顶替**
- `Looks.Template`（`loader/Looks.cs:137-187`）：请求路径换回模板路径、载入原版预制体之后，`model.prefabs` 里有这个模板预制体名，就从 mod 资源包载入同名映射的预制体，用它代替模板（`source = mine`），再做副本。
- 资源包预制体的骨架、`Animator.runtimeAnimatorController`、作者挂的游戏脚本桩都原样保留。
- `ApplyAnimations` 只在声明了 `bundle.animations` 时才改 controller（`:308-325`）；`ApplyMeshes` 只在有 `meshes` 时才换网格。
- 材质走 `ModMaterials`，坏掉的换成模板的主 shader（`:197-211`）。

**其它**
- 武器和怪物用同一套代码，加载器读 `model.bundle.prefabs` 的逻辑也是共用的（`ModScanner.cs:556,843,874`）。
- 所以**资源包里放一个完全自有骨架、自有 controller 的预制体，加载器层面能装上**。
- SDK 允许 `model.json` 只有 `bundle` 没有网格（`build.py:1103-1155`、`:1361-1372`）。

### 3.2 哪一步会坏

| # | 坏在哪 | 依据 | 属于 |
|---|---|---|---|
| 1 | 预制体没满足 1.2 / 1.3 节的约定（缺 `AnimCtrl`、`MonsterHp`、`HitedShakeCtrl`）→ 实机空引用；没有层 11 + tag 的碰撞体 → 打不中、没有爆头 | 第 1 节 | 游戏的约定；SDK 不检查是工具链的缺口 |
| 2 | 死亡 / 斩杀 / 失衡预制体：`ModelPaths.Plan` 把 `DeadModelFile / RagdollModelFile / UnbalanceRagdollModelFile` 都改成自己的路径（`ModelPaths.cs:53-93`），实际取的仍是模板的。资源包没映射这些模板预制体名时，死亡时显示**原版怪**的碎尸 / 布娃娃；`CreateNoColRagdoll` 在原模型上找 `Bip001 Head`，找不到空引用 | 1.6 节 | 工具链 |
| 3 | modeldata 行整行照抄 `motion`（`ClientTables.cs:235`）：`DieInfo`（死亡方式）、`JumpInfo`、`ModelRadius / ModelHight / FixedTopHight`、音效、特效、`ModelMetal`、`DisappearEffectPos` 都改不了 | — | 工具链 |
| 4 | `g_ModelDefine` 照抄 `motion`（`_monster.py:509-513`）：体型不同时服务器的命中胶囊、寻路半径、跳跃时间不对 | — | 工具链 |
| 5 | `monster_anim` 的 `trigger`：有 `model` 的怪按 `motion` 的原版触发器词表核对，词表外的名字**构建报错**（`build.py:729-765`）。自有 controller 的触发器（如 `Slam`）用不了 | — | 工具链 |
| 6 | `monster_anim` 的 `state=`：只给警告（`build.py:763-765`）。运行时取 `NewPlayerManager.GetPlayer(AttID).AniCom.Ani.m_AniCtr`（`MonsterSkillRun.cs:223-238`），`CrossFade(state, 换算比例, 层 0)` / `Play(state, 0, 0)`（`:166-169`）。**能对自有 controller 用，但状态只能在第 0 层**；淡入时长按当前状态长度换算（`CrossFadeInFixedTime` 被裁剪） | — | 工具链（层固定为 0） |
| 7 | 预加载：`monsterconfig_16[DataSID].Shape` 预载的是骨架的原模型，mod 模型第一次出现时才同步加载（monster_tables.md:123） | — | 工具链（只影响卡顿） |
| 8 | 原版技能号当招式：原版 `CAction` 按原版触发器 / 节点名表现，自有骨架上错位或不播【推断】 | — | 游戏 |
| 9 | Unity 桩：`HitedShakeCtrl / FlawInfo / TransformAnimationMusicCtrl / RagdollCtrl / M1PositionConstraint / M1RotationConstraint / RandomPoint` 不在 `unity/GFModAssets/Assets/GameStubs`，作者现在挂不上 | `unity/README.md:12-20` | 工具链 |

**怪物资源包预制体这条路从没实机跑过**：仓库里没有怪物 `bundle.prefabs` 的示例，`example_stage/assets/grunt` 只换贴图。

---

## 4. 怪物技能的 `effect` 能不能用 mod 资源包

**结论：能，与英雄 / 武器技能是同一条路，构建不拦。**【代码已证实，未实机】

**SDK**
- `MONSTER_STEPS['effect']['path']` 的类型是 `'fx'`（`skillspec.py:1637-1639`）。
- `check_show` 对怪物用 `MONSTER_STEPS`，但值的校验与英雄同一段代码：`fx` 类型允许 `mod:<相对路径>.bundle#<资源名>`（`skillspec.py:760-806`，`visual_ok` / `mod_bundle_of` 在 `:1207-1220`）。
- `_collect_skill_bundles` 对所有 `kind == "skill"` 的声明（含 `host="monster"`）收集 `effect` 步骤里的资源包，检查文件在 mod 目录内并带进产物（`build.py:331-355`，调用处 `:1706`）。

**加载器**
- 怪物技能的表现与英雄技能同一个 `SkillRun.Do`（`ModSkills.cs:1183` 起）。
- `case "effect" when … SkillMath.ModRef(mp) != null: ModEffect(st, where)`（`:1218-1219`）。
- `ModEffect`（`ModFire.cs:475-490`）：`FireVisuals.FromBundle(Row.ModDir, 包, 资源)`（`:571` 起，材质走 `ModMaterials`）实例化，放到 `StepPositions`，`time` 秒后销毁。
- `Row.ModDir` 对所有技能行都赋值（`ModScanner.cs:679`）。
- 怪物技能的执行规则 `MonsterSkillMath.StepRuns`（`MonsterSkill.cs:131-138`）不跳过 `effect`。

**限制（与资源包无关）**
- 怪物的 `effect` 只能 `at = self / end`（`skillspec.py:1638`），没有 `muzzle / hits`。
- `sound` 的 `path` 类型是 `'str'`，只收别名或 `Res/` 路径，不支持 `mod:`。

**文档缺口**：`skill_from_scratch.md`「怪物技能」与 `gfmod-monster` skill 没写这一点（武器在 `weapon_fire.md:124` 写了）。

---

## 5. 怪物本体的音效与特效

| 来源 | 字段 / 组件 | 作用 | 依据 |
|---|---|---|---|
| 客户端 modeldata | `DisappearSound` | 死亡声（声音预制体路径） | `OCMonsterSound.DeadView` [IDA 0x1818188f0]；为空跳过 |
| | `MovementSound` | 脚步循环（`walk / patrol / dash` 开关、RTPC `mst_footsteps_speed`） | `OCMonsterSound..ctor / SetCurrentMovingSwitch / UpdateStepRTPC` |
| | `SoundEffectInfo`（`ModelJumpUp / ModelJumpDown` …） | 跳跃声 | [dump] |
| | `ModelMetal` | 命中材质（`Flesh / Flesh_terracotta / shield …`），决定命中特效与命中声。碰撞体 tag 优先（`HitMetalDefine.Tag2Metal`） | [dump] `HitMetalDefine`；[资源] 191 行怪物：146 个 `Flesh` |
| | `BornEffectID` | 出生特效（`effectdata` 号 → 路径） | `OCMonster.BornView` |
| | `WalkEffectID` | 行走特效（挂 `Bip001 Footsteps`） | `OCMonsterEffect.CreateMoveEffect` |
| | `DisappearEffectID / DisappearEffectTime / DisappearEffectPos` | 死亡消散特效；`Pos` 是挂点**节点名**，缺省 `Bip001 Pelvis` | `OCRagdollBase.AddDisappearEffect` [IDA 0x181903be0] |
| | `DieInfo`（`DieType / DelayDie / DelayDestory`） | 死亡方式与时间 | 1.6 节 |
| 预制体 | 根上的 `TransformAnimationMusicCtrl` | 按 Animator 状态播 Wwise 事件 | [dump]、[资源] |
| | `Sound` 子节点（`AkGameObj + AkEvent`） | 常驻声音 | [资源] |
| 逻辑层模板 | `m_CreateEffect` | 刷怪时在出生点放的特效（`GS2CAddEffect`；12 个模板用 1012 等，181 个为 0） | [CL] `linenewmonsterctrl.py:383-386` |
| | `m_BornActionInfo` | 出生动作（2.2 节） | — |

**mod 现在能不能改：不能。**
- modeldata 行照抄 `motion`（`ClientTables.cs:235`）。
- `m_CreateEffect / m_BornActionInfo` 照抄骨架模板（`runtime/gfmod/_monster.py:47-48` `SKELETON_TPL_COPY`）。

**要改需要什么**

1. **借原版音效 / 特效**（规则允许借用表现资源）
   - 作者在 `model.json` 写原版的声音预制体路径、`effectdata` 号、`ModelMetal` 名、`DisappearEffectPos` 节点名。
   - 加载器在自己那一行（键 = 自己的模型号）上覆盖这些字段。
   - 逻辑层把 `m_CreateEffect / m_BornActionInfo` 从声明里取。
   - 新增 client.json 字段与 `@monster` 参数要按「版本与功能表」递增 `loader_version`。
2. **mod 自带特效**
   - 出生 / 行走 / 消散特效都经 `effectdata` 号查路径，要用 mod 资源包的预制体，需要：
     - 给 `effectdata` 补 **mod 自己号段的行**，路径写成一个 mod 路径；
     - 再让 `ModResources`（`loader/ModResources.cs`，现在只服务从零英雄与地图的路径）认这类路径，从资源包交出预制体。
   - 不能把 mod 特效塞进原版 `effectdata` 号。
3. **mod 自带声音**
   - 游戏声音全走 Wwise（`AkEvent` / 声音库）。
   - 打包自己的 Wwise 库没有调研；资源包里用 Unity `AudioSource` 播 `AudioClip` 能不能出声、受不受游戏音量控制，都没有证据【待实机】。

---

## 6. 怪物建模约定草案

结论是"任意骨架可行"，下面是预制体必须满足的约定。骨骼的名字、数量、层级都自由。

### 6.1 根节点（资源包里映射到模板预制体名，如 `"2101": "my_monster"`）

**必需**
- `Animator`：自己的 controller；Generic 或 Humanoid 都可以。
  - **不要勾 Optimize Game Objects**，否则骨骼被剥离，按名字找节点会落空【推断：Unity 行为】。
- `AnimCtrl`（桩已有）。
- `HitedShakeCtrl`（要生成桩）：`Head` 字段指向作者的头骨或胸骨。或者挂 `HeadShakeCtrl`。

**强烈建议**
- `MaterialCtrl`（桩已有）：`renderList` 列出全部渲染器。不挂的话没有受击闪光、溶解，DieType 0 的死亡溶解也无效。

**可选**
- `AimIK`。
- `TransformAnimationMusicCtrl`（按状态配原版声音事件）。

### 6.2 节点

**必需**
- `MonsterHp`：根的直接子节点，放在头顶上方。

**建议**
- `CenterPoint`：胸口，状态特效与锁定 UI 用；可挂 `FlawInfo` 支持英雄 218。
- `aimat`：根的直接子节点，层 17，tag `AccAim`，带 `CapsuleCollider`。前两个子节点是辅助瞄准 / 吸附点（2101 用 `M1PositionConstraint` 跟随骨骼；不挂约束就是固定点）。
- `move`：根的直接子节点，层 15，`CapsuleCollider`，半径 = 移动半径。

**可选**
- `Bip001 Footsteps`：行走特效挂点。
- `All_Root`：作者骨架的父节点。
- `Bip001 Head`：若沿用了非空的 `RagdollModelFile / UnbalanceRagdollModelFile`，则**必需**；平台做到第 1 阶段后可把这两个字段置空。

### 6.3 命中碰撞体

- 挂在骨骼（或任意子节点）上的 `Collider`，**层 11 `Monster`**。
- tag 按部位：
  - 弱点 `Monster_Weakness`；
  - 躯干 `Monster_UpperBody`；
  - 四肢 `Monster_UpperLeft / UpperRight / UnderLeft / UnderRight`；
  - 护盾 `Monster_Shield`；
  - 硬化 `Monster_Hardness`。
- 没有 tag（`Untagged`）算普通部位。
- 所有 tag 都必须是游戏 TagManager 里的（打包时复制游戏的 TagManager，同英雄的做法）。

### 6.4 Animator 参数

参数**名字必须一字不差**；不需要的可以不建（只是对应动作不播）。

| 用途 | 参数 |
|---|---|
| 移动 | `IsMove`(Bool)、`Speed`(Float)、`MoveDirX` / `MoveDirY` / `MoveDir`(Float) |
| 移动状态 | `Patrol` / `Run` / `Sprint`(Bool)、`IsWarning`(Bool) |
| 转身 | `Turn`(Bool) / `TurnDir`(Float)：仅当 `AnimCtrl.HasTurnParam = true` |
| 跳跃 | `Jump`(Bool) |
| 受击 | `LightHit`、`HitWeakness`、`HitUpperBody`(Trigger)，按需加 `HitUpperLeft / HitUpperRight / HitUnderLeft / HitUnderRight`；击退 `RepelBack`(Trigger) |
| 死亡 | `Die`(Trigger)【推断】、`IsAlive`(Bool，死亡时被置 false) |
| 出生 | `Show`(Trigger)：模板的 `m_BornActionInfo` 非空时 |
| 技能 | 自己的 Trigger / 状态名（`monster_anim`，见第 7 节第 1 阶段） |
| 状态动作 | 原版 `statedata.AnimatorType` 的名字（没查清，第 9 节） |

每层建一个 `DefaultResetState`（照抄原版，原因见第 9 节）。

### 6.5 附属预制体（按 DieType）

| DieType | 要提供的预制体 |
|---|---|
| 0 | 不需要附属预制体；做死亡动作，材质支持溶解 |
| 1 | `DeadModelFile`：作者自己的布娃娃预制体，骨骼带 `Rigidbody + Collider + CharacterJoint` |
| 2 | `DeadModelFile`：碎块，含 `Armor / Body` 节点 |

- 在平台能改 `DieType` 之前，DieType 跟随 `motion`：选一个 DieType 0 的 `motion`（55 个原版模型）最省事。
- 不过 `motion` 同时决定体型数据（第 3.2 节第 4 条），两者可能顾此失彼。

---

## 7. 分阶段方案

### 第 0 阶段：约定 + 构建期检查 + 桩

**交付**
1. 本文第 6 节整理成 `docs/monster_modeling.md` 与 `gfmod-monster` skill 的一节。
2. `gfassets` 新增离线检查（UnityPy 读作者资源包），`gfmod build` 对 `bundle.prefabs` 的怪物预制体：
   - 检查根上的 `Animator / AnimCtrl / HitedShakeCtrl`、`MonsterHp`；
   - 检查至少一个层 11 的碰撞体，tag 在 TagManager 内；
   - 列出 controller 的参数与各层状态，对 6.4 节报告缺项（警告）。
3. `gen_stubs.py --roots` 生成并同步 `HitedShakeCtrl / FlawInfo / TransformAnimationMusicCtrl / M1PositionConstraint / M1RotationConstraint / RandomPoint`。
4. 补文档：怪物技能 `effect` 支持 `mod:` 资源包（第 4 节）。

| 项 | 内容 |
|---|---|
| 成本 | 中：UnityPy 读 controller 参数已有基础（`gfassets` 导出 `animations.json`） |
| 风险 | 低；桩字段布局要用 `verify_layout.py` 核对 |
| 实机验证点 | 做一个简单的自有骨架怪物（比如一根胶囊加三节骨），`motion` 选 DieType 0 的模型，只用 `state=` 技能：<br>1. 能刷出，日志没有 `MonsterModelError`、没有空引用；<br>2. 血条位置对；<br>3. 子弹能打中，打头算弱点（看伤害数字颜色 / 逻辑层日志）；<br>4. 移动 / 受击 / 死亡动作按参数播放；<br>5. 死后溶解 |

### 第 1 阶段：解除和 `motion` 的绑定（作者自己给体型、死亡、表现数据）

**交付**
1. `model.json` 新增可选段，例如：
   - `body`：`physx / navmesh / jump / thump / dodge / fixed_top_height`，写进逻辑层 `g_ModelDefine[自己的模型号]`，缺省仍照抄 `motion`；
   - `client`：`die_type / delay_die / delay_destroy / jump_info / radius / height / fixed_top / model_metal / disappear_effect_pos / born_effect / walk_effect / disappear_effect / sounds`，加载器在自己那一行上覆盖。
2. 声明为不需要的附属预制体字段可以置空：如 `ragdoll: false` → `RagdollModelFile / UnbalanceRagdollModelFile` 写空串，`CreateNoColRagdoll` 直接返回。
3. `monster_anim`：
   - `trigger` 的词表改为读作者资源包 controller 的 Trigger 参数（第 0 阶段的检查已经读出来了），不再按 `motion`；
   - `state` 增加 `layer`（或按资源包 controller 解析出所在层）。
4. `@monster` 的 `born=`（`m_BornActionInfo`）、`create_effect=`（`m_CreateEffect`）。
5. 以上都是新的 client.json 字段 / `model.json` 键：按「版本与功能表」递增并登记。

| 项 | 内容 |
|---|---|
| 成本 | 中 |
| 风险 | 中：`g_ModelDefine` 的值域，如 NavMesh 半径不超过 5（`cl_modeldefine.py:666`）；`Jump` 帧与动作不匹配会出现滑步 |
| 实机验证点 | 1. 体型明显大于 / 小于 `motion` 时，服务器范围技能（英雄的爆炸）命中范围与模型一致；<br>2. 寻路不卡墙；<br>3. DieType 改成 0 后死亡不再出现模板碎尸；<br>4. 自有触发器能播；<br>5. 出生动作与 `STATE_MONSTERBORN` 时长一致 |

### 第 2 阶段：从零怪物模型（不再借模板预制体）

> 状态（2026-12-01）：已实现，只离线通过、未实机（加载器 0.9.0；`model.json` 不写 `motion`，按角色给预制体）。实现与入口核对见 [monster_tables.md](../monster_tables.md)「从零的模型」，写法见 [monster_modeling.md](../monster_modeling.md) 第 1 节。

**交付**
1. 怪物模型像从零英雄一样走 mod 自己的资源路径：比照 `ModResources` / `HeroAssets` 直接从资源包交出预制体（`loader/ModResources.cs` 文件头的入口清单），不再需要先载入原版模板。
2. modeldata 行由加载器从声明生成（比照 `HeroScratch.NewModelRow`，`loader/HeroScratch.cs:197` 起），`motion` 变成可选（只给缺省值）。

| 项 | 内容 |
|---|---|
| 成本 | 中到高：要处理对象池路径、预载列表、异步入口，`ModResources` 已覆盖英雄的这些入口，可以复用 |
| 风险 | 中：怪物的创建入口（`ObjectPoolManager.CreateGameObjectByPrefab` → `DYResourceManager.Load`，monster_tables.md:100-107）与英雄不完全相同，要逐个核对 |
| 实机验证点 | 1. 同一局多只、反复刷 / 死 / 回收（对象池）不出错；<br>2. 关卡预载列表里出现 mod 路径时没有"资源缺失"提示；<br>3. 换局后不残留 |

### 第 3 阶段：mod 自带特效 / 声音

**交付**
1. `effectdata` 补 mod 自己号段的行（号段要新登记），路径由 `ModResources` 交出资源包预制体，供出生 / 行走 / 消散特效用。
2. 声音先只做"借原版声音事件"；自带声音单独调研 Wwise 或 Unity `AudioSource`。

| 项 | 内容 |
|---|---|
| 成本 | 中 |
| 风险 | 中：`effectdata` 号在网络里的宽度要查；声音方案未知 |
| 实机验证点 | 1. 出生 / 消散特效出现在正确位置；<br>2. 联机双方都能看到；<br>3. 声音在游戏音量设置下正常 |

---

## 8. 待实机确认

1. 资源包预制体顶替模板（`Looks.Template` 的 `source = mine`）在怪物上的全部创建入口都生效：同步、异步、对象池复用。
2. 命中碰撞体放在层 11 时，**各种**武器（射线、弹道、霰弹、近战、爆炸）都按 tag 正确判部位；放在其它层的效果。
3. 缺 `HitedShakeCtrl` 时空引用的触发场景（哪些攻击会调 `OCHitedShake.HitedShake`）。
4. DieType 0 怪的死亡动作由什么触发（Bolt 行为节点 9 设的参数）：`Die` 触发器是否足够。
5. 原版眩晕、冰冻等状态在自有 controller 上的表现：`AnimatorType` 参数不存在时只是不播，还是会卡住状态。
6. `Optimize Game Objects` 关闭对性能的影响（作者骨数多时）。
7. `monster_anim state=` 在非第 0 层状态上无效（预期如此），以及淡入比例换算的观感。
8. 自有骨架的 `DeadModelFile`（DieType 1）布娃娃在 `AddRagdollForce` 找不到 `Bip001 *` 时对根施力的效果。
9. 原版怪物技能号用在自有骨架怪上时实际的表现，用来决定 SDK 是否要对此告警。

## 9. 不确定 / 没查清

- **IDA 版本**：正文地址来自旧版 IDA 库（2026-09-16），当前版是 2026-11-04（custom_skeleton.md 第 13 节）。附录的当前版地址只按方法名对上。
  - 旧版里 `modeldataclass` 缺 `BornBehaviorID`（IDA 结构体查不到这个字段，当前版 `dump.cs` 有，偏移 0xB4），所以 IDA 伪代码里按字段名读 modeldata 的地方（如 `OCMonster.BeKillView` 读到的 `RagdollTime`）可能错位。凡涉及 modeldata 字段的结论都以字段**用途**为准，不以伪代码里的字段名为准。
- **原版状态的 `AnimatorType` 值**：客户端 `statedata` 表没有导出到本地（`dev/build/tables` 只有 7 张表），没列出原版眩晕 / 冰冻等状态设的参数名。
- **`DefaultResetState` 的读取方**：有 `EngineAnimatorInterface.GetDefaultResetStateHash` [IDA 0x181805cb0]，但没有直接调用方（可能是内联或经虚表调用），作用没查清。
- **`CreateNoColRagdoll` 的调用方**：经虚表调用，没找到具体调用点；推断是英雄 218 的斩杀 / 失衡。
- **普通怪死亡动作的来源**：Bolt 行为节点 9 的内容没查。
- **哪些原版 Bolt / Cartoon 会对任意怪物按骨名找节点**：custom_skeleton.md 统计过 572 个 Bolt 类引用骨名，大多属于原版英雄 / 怪物专属技能，这里没有逐个排查"对任意目标怪物生效"的那部分（如英雄技能命中怪物时挂在 `Bip001 Head` 的特效）；按 `GetTransformByName` 的常见写法多会退到根或跳过，但没有逐个核实。
- **射线掩码的来源**：`0xC0111811` 来自平台之前对 `RayCastCartoon.UpdateCheckRay` 的记录，这次没有对各种开火方式重新核对掩码。
- **`MaterialCtrl` 与 `OCColliderCtrl`**：`OCColliderCtrl` 构造对 `MaterialCtrl` 为空的处理没有反编译核对。

---

## 附：地址与依据索引

方法入口：IDA 旧库 VA / 当前版 VA（当前版 VA 取自 `dump/script.json`，只按名字对上）。

| 方法 | IDA 旧库 | 当前版 |
|---|---|---|
| `NewPlayerObject.CreateModel` | 0x181379a30 | 0x18473f630 |
| `NewPlayerObject.InitRagdollCom` | 0x18137c720 | 0x184742320 |
| `PlayerFactory.PFMonster.InitMonsterCom` | 0x181014720 | 0x1844eb300 |
| `OCMonster..ctor` | 0x1807ffe50 | 0x1843b4400 |
| `OCMonster.BeKillView / startDissolve / ChangeLayer` | 0x1807fd4b0 / 0x180800dd0 / 0x1807fde20 | 0x1843b1920 / 0x1843b5380 / 0x1843b2300 |
| `OCServerMoveNS.NMCom..ctor` | 0x181810630 | 0x181ae49a0 |
| `ServerMoveBase.ServerBeHitShow / ChangeMoveStatus / PropFightStatus` | 0x18181fe80 / 0x18181ec00 / 0x18181f770 | 0x181aecaf0 / 0x181aeb870 / 0x181aec3e0 |
| `NMMoveState.Enter` | 0x181815010 | 0x181ae93c0 |
| `TurnDirCtrl.SetTurnDir` | 0x181822d60 | 0x181aef8e0 |
| `ServerMoveDataBase.UpdateMoveDir / ClearAniMoveArg` | 0x1818217a0 / 0x181820f30 | 0x181aee320 / — |
| `OCBloodBar.InitTransCom / IsUpdatePos / CreateBloodUI` | 0x180e3d480 / 0x180e3d7d0 / 0x180e3be90 | 0x180be5dd0 / 0x180be6120 / 0x180be47d0 |
| `OCHitedShake.HitedShake` | 0x1807f5c00 | 0x1843ab510 |
| `OCMat..ctor / SetFloat` | 0x1807faef0 / 0x1807f9f40 | 0x1843af370 / — |
| `Mon_Hit_Part..cctor / GetHitTriggerName / GetHitPartObjectName` | 0x1810ff850 / 0x1810ff4b0 / 0x1810ff350 | 0x1843e3c50 / 0x1843e38b0 / 0x1843e3750 |
| `SkillFunction.GetRaycastID` | 0x1816ee490 | 0x1810d3e30 |
| `OCRagdollBase.DeadView / CreateNoColRagdoll / AddDisappearEffect` | 0x181904af0 / 0x181904170 / 0x181903be0 | 0x184647ed0 / 0x184647550 / — |
| `OCRagdollNormal.AddRagdoll / AddRagdollForce` | 0x181907bb0 / 0x1819077f0 | 0x18464af90 / 0x18464abd0 |
| `Monster_Die_Type..cctor` | 0x181100af0 | 0x1843e4ef0 |
| `OCState.AddStateEff` | 0x180987540 | 0x1845e1060 |
| `ClientStateView.createEffect` | 0x181d21f30 | 0x1811092f0 |
| `OCMonsterEffect.CreateMoveEffect` | 0x1807fc3f0 | 0x1843b0870 |
| `OCSound.OCMonsterSound.DeadView` | 0x1818188f0 | 0x1845db390 |
| `AimAssistCtrl.GetTargetTransform / NormalAbsordCom.GetTargetTransform` | 0x180fd6860 / 0x180e1f8a0 | 0x1844d7590 / 0x180cffda0 |
| `FlawManager.AddFlaw / OCBodyPart.GetCenterTrans` | 0x1810e0be0 / 0x180efe320 | 0x18437d420 / 0x180bea4b0 |
| `AnimCtrl.Awake / AnimatorInterface.SetTriggerWithAnimCtrl` | 0x181467680 / 0x18096ecf0 | 0x180f364d0 / 0x18078dd20 |

**其它依据**

- TagManager / 层名：`modkit/dev/build/research_shell/ggm/globalgamemanagers`（UnityPy 读 `TagManager.tags`、`layers`）。
- 2101 预制体 / controller：`modkit/dev/build/assets/export/monster_2101/reference/prefabs/2101.json`、`animations.json`。
- modeldata 统计：`modkit/dev/build/tables/modeldata.json`。191 行怪物（`ModelFile` 以 `Res/Characters/Monsters` 开头）：DieType 1 / 0 / 2 分别为 103 / 55 / 33；`RagdollModelFile` 与 `UnbalanceRagdollModelFile` 各有 89 行为空。
