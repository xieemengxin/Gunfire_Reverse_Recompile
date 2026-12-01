# 怪物建模约定（自有骨架、自有动作）

给做怪物模型的人看：怪物可以用**自己的骨架和自己的动作**（骨骼的名字、数量、层级都自由），但本体预制体要照下面的约定挂组件、建节点、设层与 tag、起 Animator 参数名。
游戏不按骨架驱动怪物，它按**组件、节点名、碰撞体的层与 tag、Animator 参数名**认怪物。依据与地址见调研 [research/monster_custom_model.md](research/monster_custom_model.md)（下称"调研"）第 1、2、6 节。

> 验证进度（2026-12-01）：自有骨架 FBX 已用 Windows Unity 2018.4.36f1 打出真实 body 包，通过 `monstercheck` 和技能状态核对；测试机启动回报已登记自有种类、技能与关卡。**启动登记不等于局内加载本体**：只有进入房间后的资源命中、外观、命中和死亡表现才能验证第 9 节。

## 1. 怎么接进 mod

1. 用平台的 Unity 工程（`modkit/unity/GFModAssets`，Unity 2018.4.36f1）做预制体：工程里有游戏脚本的桩（`Assets/GameStubs`：`AnimCtrl`、`HitedShakeCtrl`、`MaterialCtrl`、`FlawInfo`……）和**游戏的 tag / 层表**（`ProjectSettings/TagManager.asset`）。在别的工程里设的 tag 序号和游戏对不上。
2. 打成资源包，在怪物模型目录的 `model.json` 里写 `bundle`。有两种写法：

   **从零的模型（推荐，不写 `motion`）**：不借任何原版怪物的模型。本体和附属预制体都按**角色**从自己的包里交出，客户端 modeldata 行与逻辑层体型都由 `body` / `client` 生成：

   ```json
   {
     "format": 1,
     "bundle": {"file": "my_monster.bundle",
                "prefabs": {"body": "my_monster", "dead": "my_monster_ragdoll"}},
     "body":   {"physx": [0.8, 2.4], "navmesh": [0.8, 2.4], "jump": [12.0, 1.4, [20, 30, 0]],
                "thump": [0.2, 1.0], "dodge": [11, 37, 52], "fixed_top_height": 0.6},
     "client": {"die_type": 1, "delay_die": 10, "delay_destroy": 400, "model_metal": "Flesh"}
   }
   ```

   必填项（`gfmod build` 与加载器扫描都按 `sdk/gfmod_sdk/monstermodel.py` 核对，缺了构建失败并说明缺什么）：

   | 项 | 必填的条件 | 为什么 |
   |---|---|---|
   | `bundle.prefabs.body` | 总要 | 本体（`ModelFile`）；`NewPlayerObject.CreateModel` 载入失败会空引用 |
   | `bundle.prefabs.dead` | `die_type` 是 1 或 2 | 死亡时实例化 `DeadModelFile`（`OCRagdollNormal.AddRagdoll` / `OCRagdollBreak.CreateBrokenRagdoll`）；空路径在资源入口的行为没核实 |
   | `body` 六项全写 | 总要 | 逻辑层 `g_ModelDefine[自己的模型号]` 整项由它生成；原版 655 项全有这六个键，取不到的调用方直接解包 |
   | `client.die_type / delay_die / delay_destroy` | 总要 | `DieInfo[0]`：按死亡方式选死亡组件、按 `delay_destroy` × 0.01 秒定销毁计时；没有原版行可照抄 |

   可选：`bundle.prefabs.gallery`（图鉴，mod 怪物不进图鉴）、`slay` / `unbalance`（斩杀 / 失衡布娃娃；给了的话本体要有 `Bip001 Head`，见第 5 节）、`client.model_metal`（不写是空串，原版 14 行怪物就是空）、
   材质声明（`bundle.shader` / `materials` / `outline_width` / `material_props` / …，键是角色名；坏掉的材质换成 `M1/Character`）。
   不适用（写了构建失败）：`client.ragdoll`（布娃娃由有没有 `slay` / `unbalance` 决定）、`client.disappear_effect_pos`（消散特效置空，挂点不起作用）、
   `materials` / `textures` / `meshes` / `mesh_origins` / `nodes` / `locators` / `bundle.animations`（这些是改原版模板用的）。
   角色名：`body`（本体）、`gallery`（`_model`）、`dead`（`_Ragdoll`）、`slay`（`_Slay_Ragdoll`）、`unbalance`（`_Unbalance_Ragdoll`）；游戏请求的路径是 mod 自己模型号的
   `Res/Characters/Monsters/Common/<模型号>/<模型号><后缀>`，加载器直接交出资源包里的预制体，**不载入任何原版模板**。

   **改原版模板（写 `motion`）**：`gfmod export monster <编号>` 导出原版怪物再改贴图 / 网格的那条路，也可以用 `bundle.prefabs` 整个替换模板的本体，**键是 `motion` 号**
   （与导出的 `<编号>/<编号>` 同一约定）。`body` / `client` 没写的项、音效、出生 / 消散特效、没替换的附属预制体照抄 `motion` 的（见第 7 节）：

   ```json
   {
     "format": 1,
     "motion": 2101,
     "bundle": {"file": "my_monster.bundle", "prefabs": {"2101": "my_monster"}},
     "body":   {"physx": [0.8, 2.4], "navmesh": [0.8, 2.4], "jump": [12.0, 1.4, [20, 30, 0]], "fixed_top_height": 0.6},
     "client": {"die_type": 0, "model_metal": "Flesh", "ragdoll": false}
   }
   ```
3. `gfmod build` 读资源包核对本体预制体（从零的是 `body` 角色，写了 `motion` 的是 `motion` 号那个；`gfassets.monstercheck`，需要 UnityPy；没装时构建失败并提示，与英雄模型核对同一约定）：**必需项缺失构建失败**并逐条说明，建议项与 Animator 参数缺项只提示。
   单独对着包跑：`PYTHONPATH=modkit/assets python3 -c "from gfassets import monstercheck as m; print(m.check_monster_prefab('<包>', '<预制体名>'))"`。

**还剩什么来自原版**（从零的模型）：模型、表行、体型都是自己的；逻辑层的**种类号**也是自己的 sid（加载器 0.10.0：按种类的规则按档位 `tier` 自动登记，破绽 `flaw` 由作者声明，
见 [monster_from_scratch.md](monster_from_scratch.md)「档位、种类规则与破绽」）。`skeleton=` / `base=` 那只原版怪还提供模板数值（`m_BanPF` 等）与没写 `tier` 时的缺省档位。
另外怪物身上会出现的原版**状态 / 命中**特效与声音是游戏按状态表、命中材质放的，不属于模型。

### 怎么打怪物资源包

单时间轴 FBX 可以直接用 `modkit/unity/build_monster.sh <规格目录> <模型目录/model.json>` 生成死亡方式 0 的本体；[构建描述示例、贴图转换与打包步骤](../unity/README.md#怎么打怪物资源包单时间轴-fbx)。该工具生成本体和 controller，不生成 mod 技能；技能的时间线必须与切片内的动作帧对齐。

## 2. 预制体结构（照原版 2101 的布局，骨架部分自由）

```
my_monster (层 11)            Animator（自己的 controller）、AnimCtrl、HitedShakeCtrl、MaterialCtrl
  MonsterHp                   血条挂点：空节点，放在头顶上方
  aimat (层 17, tag AccAim)   CapsuleCollider；前两个子节点是辅助瞄准 / 吸附点
  move (层 15)                CapsuleCollider，半径 = 移动半径
  All_Root / <你的骨架…>       命中碰撞体挂在骨骼上（层 11，tag 按部位）；胸口放 CenterPoint
  <网格>                      SkinnedMeshRenderer / MeshRenderer，都列进 MaterialCtrl.renderList
```

## 3. 必需（缺了构建失败）

| 项 | 为什么 | 依据（调研） |
|---|---|---|
| 根上 `Animator`，带 controller | `OCMonster` 构造、`AnimCtrl.Awake` 都取根上的 Animator；没有就所有动作不播 | 1.2 |
| 根上 `AnimCtrl` | 移动组件 `NMCom` 构造取它，为空打 `MonsterModelError` 后马上解引用 → 空引用 | 1.2 |
| 根上 `HitedShakeCtrl`（或 `HeadShakeCtrl`） | `OCHitedShake.HitedShake` 两者都取不到时空引用 | 1.2 |
| `MonsterHp` 节点 | 血条每帧取它的位置，不判空 | 1.3 |
| 至少一个**层 11（Monster）**的碰撞体 | 射线掩码含层 11；没有就打不中、没有爆头 | 1.4 |
| 所有节点的 tag 在游戏 TagManager 里 | tag 按序号存；序号对不上，部位就认错 | 1.4、6.3 |

## 4. 建议（缺了只提示，对应表现缺失）

- `MaterialCtrl`，`renderList` 列全部渲染器：受击闪光、描边、隐身、**死亡溶解**都走它（死亡方式 0 靠溶解消失）。材质由加载器换成游戏的 `M1/Character`（`ModMaterials`），换过之后支持溶解【推断：没逐项核对 shader 属性表】。
- `HitedShakeCtrl.Head` 指向头骨或胸骨（晃动转的节点）【推断】。
- `MonsterHp` 作为根的**直接子节点**（游戏先找直接子节点再递归）。
- `CenterPoint`（胸口）：状态特效、锁定界面用，缺了退到脚下；可挂 `FlawInfo`（英雄 218 的破绽）。
- `aimat`：根的直接子节点，层 17 `AimatCollider`、tag `AccAim`、`CapsuleCollider`；缺了辅助瞄准退到根。
- `move`：根的直接子节点，层 15 `MoveCollider`、`CapsuleCollider`；缺了用缺省移动半径。
- 至少一个 tag `Monster_Weakness` 的命中碰撞体（弱点 / 爆头）。
- 每个 controller 层有一个 `DefaultResetState` 状态（原版每层都有；读取方没查清，照抄更稳）。
- 不要勾 Animator 的 **Optimize Game Objects**：会剥掉骨骼节点，按名字找节点会落空【推断：Unity 行为】。

## 5. 可选

- `AimIK`（FinalIK 的组件，没有桩）、`TransformAnimationMusicCtrl`（按状态播原版声音事件）、`Sound` 子节点。
- `Bip001 Footsteps`：行走特效挂点（找不到就不挂）。
- 斩杀 / 失衡布娃娃：非空时（写了 `motion` 且没写 `client.ragdoll: false`，或从零的模型给了 `slay` / `unbalance`）本体上要有 **`Bip001 Head`**（`CreateNoColRagdoll` 按它找部位，找不到空引用）；
  不需要的话，写了 `motion` 的写 `"client": {"ragdoll": false}`，从零的不给这两个角色（字段就是空串，`CreateNoColRagdoll` 直接返回）。
- 死亡布娃娃 / 碎块（`dead` 角色，死亡方式 1 / 2）：布娃娃的骨骼带 `Rigidbody + Collider + CharacterJoint`（施力找 `Bip001 *`，找不到对根施力）；碎块含 `Armor / Body` 节点（调研 6.5）。这个预制体构建期不核对。

## 6. 层、tag 与 Animator 参数

**命中部位的 tag**（`Mon_Hit_Part.HPDict`，下标 = 逻辑层 `MONSTER_PART_*`）：弱点 `Monster_Weakness`、躯干 `Monster_UpperBody`、四肢 `Monster_UpperLeft / UpperRight / UnderLeft / UnderRight`、
护盾 `Monster_Shield`、硬化 `Monster_Hardness`；`Untagged` 算普通部位。部位还决定重受击播哪个触发器（下表）。

**Animator 参数**（名字一字不差；不需要的可以不建，只是对应动作不播）：

| 用途 | 参数 |
|---|---|
| 移动 | `IsMove`(Bool)、`Speed`(Float)、`MoveDirX` / `MoveDirY` / `MoveDir`(Float) |
| 移动状态 | `Patrol` / `Run` / `Sprint`(Bool)、`IsWarning`(Bool) |
| 转身 | `Turn`(Bool) / `TurnDir`(Float)：只在 `AnimCtrl.HasTurnParam` 勾上时 |
| 跳跃 | `Jump`(Bool)，时长要与 `body.jump` 的时间对得上 |
| 受击 | `LightHit`、`HitWeakness`、`HitUpperBody`(Trigger)，按需 `HitUpperLeft / HitUpperRight / HitUnderLeft / HitUnderRight`；击退 `RepelBack`(Trigger) |
| 死亡 | `Die`(Trigger)【推断：普通怪的死亡由 Bolt 行为节点 9 设，没逐个查】、`IsAlive`(Bool，死亡时置 false) |
| 出生 | 模板 `m_BornActionInfo` 非空时的触发器（多为 `Show`，沿用骨架） |
| 技能 | 自己的 Trigger 或状态名，由 mod 的 `monster_anim` 步骤设（见第 8 节） |

## 7. 体型与死亡方式：`model.json` 的 `body` / `client`

写了 `motion` 时，不写的项一切照抄 `motion`；从零的模型（不写 `motion`）没有可照抄的，必填项见第 1 节，不写的 `model_metal` 是空串。
写了的项只作用于自己的模型号（SID + 10000），原版的表行不动。键与值域只在 `sdk/gfmod_sdk/monstermodel.py` 一份，SDK 构建期与加载器扫描都按它校验。

| 键 | 写法 | 作用 |
|---|---|---|
| `body.physx` | `[半径, 高]` 米（0.05–20 / 0.1–50） | 服务器碰撞胶囊与技能命中判定；客户端模型半径 / 高 |
| `body.navmesh` | `[半径, 高]`（半径 ≤ 5，游戏 `g_MaxNavMeshRadius`） | 寻路代理 |
| `body.jump` | `[速度, 高度, [起跳缓冲, 落地缓冲, 上升]]`（时间 0.01 秒，整数） | 逻辑层跳跃与客户端 `JumpInfo` 同一份 |
| `body.thump` | `[秒, 最远距离]` | 重击推移（两项都非 0 才推） |
| `body.dodge` | `[前, 中, 后]`（0.01 秒） | 躲避三段时长 |
| `body.fixed_top_height` | 米 | 模型高度以上的额外偏移，不是从脚底量的高度（`cl_world.py:434–438`：脚底 Y + 模型号高度 + 此值），客户端同值 |
| `client.die_type` | `0` / `1` / `2` | 死亡方式：0 死亡动作 + 溶解（不需要附属预制体）、1 布娃娃、2 碎块（实例化 `DeadModelFile`：写了 `motion` 的是 `motion` 的，从零的是 `dead` 角色） |
| `client.delay_die` / `delay_destroy` | 整数 0–10000 | 死亡延时：`delay_destroy` 是 0.01 秒（`OCRagdollPlayAni.CreateRagdoll` 0x181909030 乘 0.01 作销毁计时；原版 0–1000）；`delay_die` 的单位没核实（原版 0–883） |
| `client.model_metal` | `Flesh` / `Flesh_terracotta` / `shield` / `wall4` / `""` | 命中材质（命中特效与声音） |
| `client.disappear_effect_pos` | 节点名 | 死亡消散特效挂点（缺省 `Bip001 Pelvis`，找不到退 `Body`，再找不到不挂）。只用于写了 `motion` 的 |
| `client.ragdoll` | `false` | 斩杀 / 失衡布娃娃置空（不再要求 `Bip001 Head`，也不会冒出原版怪的布娃娃）。只用于写了 `motion` 的 |

- 原版 191 行怪物里客户端的半径 / 高、头顶高度、跳跃时间与逻辑层逐行相等，所以平台只让作者写 `body` 一处、两层同时写。
- 写了 `motion` 的自有骨架建议 `die_type: 0`：1 / 2 会实例化 `motion` 的布娃娃 / 碎块预制体，资源包没映射（`bundle.prefabs` 的 `<motion>_Ragdoll`）就显示原版怪；构建会提示。
  从零的模型用 1 / 2 时 `dead` 角色必填，不会冒出原版怪。
- 动作长度要和数值对得上（对不上不会坏，只是动作与判定不同步）：技能动作 vs 技能节点时长，受击动作 vs 属性 `ThumpFrame`，跳跃动作 vs `body.jump`。
- 没开放：出生 / 行走 / 消散特效号（离线核对不了号是否存在）、本体音效。写了 `motion` 的照抄 `motion`；**从零的模型一律置空**（`DisappearSound / MovementSound / SoundEffectInfo[0]` 空串，
  `BornEffectID / WalkEffectID / DisappearEffectID` 为 0——原版怪物里都有这样配的行，读到它们的代码遇空跳过）。
- 从零的行里声明之外、读者没确认的字段取原版怪物的多数值（`AdsorbRange` 1：只找到它乘在一个状态特效的缩放上；`RagdollTime` 2、`Showable` 1：没找到读者），依据在 `loader/MonsterModelSpec.cs`，待实机。

## 8. 技能动作：`monster_anim` 改读自己的 controller

换了本体预制体的怪物（含从零的模型），`monster_anim` 不再按 `motion` 的原版触发器词表核对：

- `trigger`：必须是资源包 controller 的 **Trigger 参数**；
- `state`：必须是 controller 里的状态；状态只在一层时 SDK 自动写上 `layer`（加载器在那一层 CrossFade），在几层都有时要写 `"layer": 层号`。
- 原版怪物技能号（AI 招式里写原版技能）在自有骨架上会按原版触发器 / 节点名表现，可能错位或不播【推断】；用 `@skill(host="monster")`。

## 9. 没查清 / 待实机

- 资源包预制体在怪物的全部创建入口（同步、异步、对象池复用）都交得出：写了 `motion` 的顶替模板、从零的直接交出（入口逐个核对见 `loader/MonsterAssets.cs` 文件头），启动回报没有触发这些创建入口，局内仍待验证。
- 层 11 的命中碰撞体对各种武器（射线、弹道、霰弹、近战、爆炸）都按 tag 判部位。
- 普通怪死亡动作由 Bolt 行为节点 9 设什么参数（`Die` 是否足够）；原版眩晕 / 冰冻状态的 `AnimatorType` 参数名。
- `DefaultResetState` 的读取方；`CreateNoColRagdoll` 的调用方（推断是英雄 218 的斩杀 / 失衡）。
- `delay_die` 的单位。
- 从零的模型：同一局多只、反复刷 / 死 / 回收（对象池按路径缓存）不出错；进局预载（`LoadAsyncObjectList`、`PreCreateModelAndEffect`）里出现 mod 路径时没有"资源缺失"提示；换局后不残留；
  音效 / 特效置空、`AdsorbRange` / `RagdollTime` / `Showable` 取多数值没有副作用。

实机验证点（做一个简单的自有骨架怪物：一根胶囊加三节骨，`die_type: 0`，只用 `state=` 技能；先用从零的写法）：能刷出且日志没有 `MonsterModelError` / 空引用；血条位置对；子弹能打中、打头算弱点；移动 / 受击 / 死亡动作按参数播；死后溶解；
`body` 改大后英雄的范围技能命中范围与模型一致、寻路不卡墙。客户端日志看 `GFDIAG monster model-row sid=… model=… motion=none(scratch) … radius= …`、
`GFDIAG monster-scratch model-row monster=… body=Res/Characters/Monsters/Common/<模型号>/<模型号> …`、`GFDIAG monster-scratch res-hit-body … <- <包>:<预制体> shaders_missing=0`、
`GFDIAG monster-scratch res-Load-body … -> mod prefab`（异步 / 预载入口是 `res-CreateObjectAsyncRight-…`、`res-LoadAsyncObjectList-…`），不应出现 `res-missing-` / `bundle-failed` / `res-error`；
`GFDIAG mat owner=monster:<模型号> role=body …`；`GFDIAG skill monster_anim … state= layer=`。死亡方式 1 / 2 再看 `res-Load-dead`。
