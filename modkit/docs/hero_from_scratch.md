# 从零的英雄（`@hero` 不写 base）

来源：对 `decompiled_data1_full/clientlogic`（CL）、`decompiled_data3_full/scriptclient`（SC）与客户端二进制（IDA，`reverse_bin/GameAssembly.dll`；地址是 IDA 里的地址）的阅读，2026-11-29。
标【未实机】的是没进过游戏的结论，汇总在最后一节。克隆形态（`@hero(base=…)`）见 `hero_tables.md`，`@skill` / `@mode` / `@resource` 见 `skill_from_scratch.md`。

## 1. 是什么

不借任何原版英雄外壳的新英雄：自己的 SID、Career、模型号，自己的数值、开局武器、技能，自带第一人称技能手、第三人称身体、展示模型与图标。
局内对象的 `m_SID` 就是自己的号。逻辑层里约 140 处按英雄号写死的比较（`(…)_HERO`）都不会命中，它就是一个“没有 E / Q 的普通英雄”。

两种形态并存：写了 `base` 是克隆形态（`example_hero`、`example_cannon`），不写 `base` 是本文（`example_brawler`）。

## 2. 声明

```python
@hero(sid=540, name={"SimpleCN": "拳师", "English": "Pugilist"}, desc={...},
      model="assets/pugilist",                       # 必填：英雄模型目录（kind: hero 的 model.json，见第 7 节）
      slots={"Career": 9090, "Throw": 9084},         # 必填：选人 / 技能面板展示的两个技能位（@skill）
      attrs={"HPMax": 7000, "MoveSpeed": 500},       # 可选：覆盖属性模板（205 同款的键集合与缺省值）
      defend="shield",                               # shield / armor / none
      start_weapon=1202,                             # 缺省熔炉 1202
      career=None, shape=None,                       # 缺省 career = sid、shape = sid + 10000
      career_skills=[],                              # 可选：算作"职业技能"的 @skill（遗物 / 天赋"全部职业技能"加成与"使用职业技能时"触发）
      modes=["fist"], keys={"E": 9090, "Q": None}, extra_skills=[...])
class Pugilist:
    pass
```

- 号段：SID 500–999（网络 2 字节，与克隆形态共用）；Career ≥ 500，不能与原版（101–150、201）和其它 mod 英雄重复（Career 不进网络包）；
  模型号 8000–49999（原版 modeldata 最大 7065，怪物 mod 模型号 50010 起，网络 2 字节），不能被游戏或别的英雄占用。
- `skills=` / `replace=` 是“换 base 的技能位”，无 base 时报错；类体里不能写 `m_SID / m_Shape / m_Career / m_BaseAttr`（用 `career= / shape= / attrs=`）。
- `slots` 的两个技能只用于展示与逻辑层 `m_HeroPerform['Career']`；按键由 `keys / modes / extra_skills` 决定。
- 常量三处同值（测试断言）：SDK `gfmod_sdk.build`（`HERO_SHAPE_*`、`SCRATCH_BASE_ATTR` …）、运行时 `gfmod._hero`（`SHAPE_OFFSET`、`SCRATCH_*`）、加载器 `ModScanner`（`HeroShape*`）。

## 3. 逻辑层（运行时 `gfmod/_hero.py`）

**登记**（`apply_hero`）：`g_Hero / g_PutHero / g_InternalPutHero / g_FormalPutHero` 照克隆形态；`g_HeroCareer2Hero[career] = [sid]`；
另外显式写 ——
- `g_Hero2HeroCareer[sid] = career_skills`、`g_Hero2HeroThrow[sid] = []`：缺键直接 KeyError（`cl_action` CommonChange*PerformAttr :979/1004/1017、UpdatePerformCD 定时器 :7244、`bulletchange/action.py:526`）；
  `career_skills` 非空时同样写进 `g_Hero2SpecialCareer[sid]`（`CheckMainPerform`，`cl_evcon:397`）。
- `cl_modeldefine.g_ModelDefine[shape]` = 1001 那一项的深拷贝：按模型号取碰撞胶囊 / 寻路 / 跳跃（缺了 `clientctrl.InitParams:745` 崩）。原版 23 个英雄模型同值；模型号被游戏占用就报错，自己上一轮写的不算（`g_Models`）。

**数据类**：`cl_hero.pc.h<sid>.CHeroData` 直接继承 `CBaseHeroData`（基类缺 `m_InitWeapon`、`m_StateUseTransFactor`，其余缺省值也不能用），缺省值：
`m_InitGrade = m_MaxGrade = 0`、`m_GradeInfo = {}`（没有英雄等级；客户端见第 4 节）、`m_InitWeapon = 1202`、`m_StateUseTransFactor = ()`、
`m_PerformList = (1310 冲刺, 4249 英雄通用被动, Career 位, Throw 位, 形态 / 按键 / 额外技能…)`、`m_HeroPerform = {'Career': slots['Career']}`、`m_BaseAttr` = 205 同款模板 + `attrs`。

`m_HeroPerform` 只给 Career 位：
- 不判空就读 `GetCareerPerform().m_SID` 的地方有遗物 5865（`cl_evcon.CheckFromCareerPerform`）、幸存者模式选奖励（`survivorelement.Open/CloseChooseReward`）；
- Throw 位不给：遗物 5762 的 `ev_passive.PassiveCBChangeBulletWieldType` 要 `GetThrowPerform().CalAttr('BulletSID')`，@skill 没有这个属性。
- 这三处另加了判空包装（`_hero.NULL_GUARDS`）：对任何没有该技能的英雄，CheckFromCareerPerform 返回 False、子弹银行跳过、幸存者模式用 1310 作替身暂停 / 恢复冷却。诊断 `GFDIAG hero-scratch-guard`。

**局内**：`_init_hero` 不换 SID，但在调用原函数**之前**设 `m_ModHero = sid`（`_init_weapon_sid`、战报、资源都靠它认出 mod 英雄）。外壳拦截（`shell_blocked`）与技能别名层对它不适用。

**存档 / 战绩**：容器加入与剥离、空统计、图鉴剥离、DLC 不登记沿用克隆形态。近期战绩（`hero_for_record`）里**记成 205**（`RECORD_HERO`）：
不丢这条记录（战绩页条数不变），卸载 mod 后客户端按英雄号查表也不会出错。成就按 `CheckHero(…, 205)` 这类写死号判断，自己的号不会算到任何原版英雄头上。

## 4. 客户端表（加载器 `HeroScratch.cs`、`ModIcons.cs`）

全部从无参构造开始填（这些类都有 `.ctor()`），不克隆任何英雄行。

| 表 | 内容 | 依据 |
|---|---|---|
| `herodata[sid]` | `ID / Name / HeroBrief / Career / Shape / DefendTrend / StartGun`；`Skill = {"Career", "Throw", "": 1310}`；`BaseAttr`（Hp / Shield / ShieldRate / ShieldInterval / MoveSpeed / Armor，来自 attrs）；`HeroGradeInfo` 1–5 级都指向自己的 herogradepfdata 行，`CostNeed 999999 / LevelNeed 999`（等级面板按 1–5 直接取，缺键 KeyNotFound；需求达不到 = 不出可升级提示）；`TalentIconInfo` 1–3；图标号；`Showable = 1`；`DefaultLock / CanGold / Gold / CanGSCashUnlock / GSCashConsume = 0` | `Skill` 三个键：选人 `PCCharaterPanel_Logic.SetHeroInfo`、技能说明 `ShowByType`、技能视频 `GetMainAndMinorClip`、背包技能页 `PC_SkillInfo_Logic.InitSkillInfo` 都 `get_Item`；`BaseAttr.MoveSpeed` 是 `GetSpeedMul`（0x180ff12e0）/ `SetTpsAni`（0x18151c1b0）的除数；`Showable` 是 `HeroData.UpdateAvaibleData` 的 `cmp [rax+0x7c],1` |
| `modeldata[shape]` | 路径一律 `Res/Characters/Hero/<shape>/<shape>[后缀]`：`HandModelFile = HandSkinModelFile = …/<shape>`、`TeamModelFile = _Teammate`、`ModelFile = _Body`、`GalleryModelFile = _Show`；`_Show_Home` / `_Selecthome` 由游戏在 HandModelFile 后面拼。音效、死亡计时（`DieInfo`）、跳跃、布娃娃模板路径、半径 / 高度共用 1001 那一行的（所有英雄模型共用的数据，不是外观） | `NewPlayerObject.CreateModel`（0x181379a30）、`ShowCurHeroModel`（0x180cc6650）、`InitHeroList`（0x180c8fe00）、`ShowModelOnWarEnd`（0x180bc4cd0）、`CreateTeamHero3DModel`（0x1811c56f0）；`OCRagdollPlayAni.CreateRagdoll` 用 `get_Item` 取 `DieInfo[0]` |
| `herogradepfdata` | 键 `9000000 + sid × 10 + 级`，`Name "-"` | `GetHeroGradepfData`（0x1809f2e10）缺行返回 null，调用方直接用 |
| `throwdata` | Throw 位 @skill 的行（careerpfdata 的行 @skill 本来就有） | 选人 / 技能页按 `Skill["Throw"]` 取 throwdata |
| `icondata` | 每个 @skill 一行（键 `9100000 + 技能号`；@skill 表行的 `IconID` 指向它），每个从零英雄最多 6 行（键 `9200000 + sid × 10 + k`：0 头像四种、1 附加、2 祝福、3–5 觉醒）。从原版 3002 行复制（借它的图集路径），给了 PNG 的字段把路径最后一段换成 `gfmodicn_<键>_<字段>`，`LoadSubSprite / LoadSubSpriteInAtlas` 前缀据此交出 mod 的图；没给的保留原版路径 | `InitSkillInfo` 等按 `IconID` 取行后直接读 `IconPath`，缺行空引用 |
| `newseasondata.HeroIDLst` | 每个赛季（含经典模式）都补进去 | 不在白名单里选人界面提示“当前赛季无法使用” |
| `herorelevancedata` / `heroaudiodata` | 不补 | `GetShopRelID`（0x1809f34b0）、`GetHeroVoice`（0x1809f2070）缺行返回 0 / ""；201–217 本来就没有 heroaudiodata 行 |

诊断：`GFDIAG hero-scratch herodata …`、`… modeldata …`、`… herogradepfdata …`、`… icondata …`。

## 5. 加载器里对它关掉的路径

- 编号别名：`SidScope`（创建期把 SID 临时换成 base）只认克隆英雄（`HeroAlias.FindClone`）。无 base 时 base = 0，换进去会让 `HeroHandSkinCtrl.Init` 落进 `SID 0 -> hero_fpp_101_A` 的分支；`HeroAlias.BaseOf` 对它返回自己。
- 原版 E / Q / 单位技能的按键入口：`InputGate` 对它一律拦下（`PCWarPanelManager.OnStartActiveSkills / OnButtonUpActiveSkills / OnThrowGrenadeDown / OnThrowGrenadeUP / OnStartUnitSkills / OnEndUnitSkills`；键盘、手柄、缓存操作、测试机器人都经过这一层）。诊断 `GFDIAG hero-scratch gate-…`。
- 原版 E / Q 的 HUD（`hero_skill_1`、`button_grenade`）一律隐藏（不管声明里有没有占 E / Q）。
- `SetHeroCtrl` 抛异常时同克隆英雄一样记日志并吞掉（`GFDIAG hero-scratch SetHeroCtrl-exception`）。

## 6. E / Q 输入位为空

`@skill` 是非生涯类型（`PF_TYPE_COMMON`），客户端 `OCPlayerBase.AddPerform` 不为它建原版输入对象，所以这个英雄的
`PlayerSkillAttInfo`（+0x98，E）、`PlayerUnitSkillInfo`（+0xA0，单位）、`ThrowAttInfo`（+0xA8，Q）、`DepThrowAttInfo`（+0xB0）整局为空。
对“读 `PlayerCom+0x98 / +0xA8 / +0xB0`”的指令做了全量二进制扫描（90 个函数），逐个反编译核对（另补查了经缓存字段读 OCPlayerBase 的路径）。两条前提：
- `ScriptEventManager.ExecEvent*` 没有 try/catch：监听者空引用会让同一事件后面的监听者全部跳过，并抛回发事件的地方（`SetHeroCtrl` 发 `Hero_Change/ChangeHero`、换弹发 `Item_Event/RefreshBullet`、`showUI` 发 `QuitFPS`）。
- 原版 E 面板逻辑 `PCWP_NewActiveSkill_logic` 挂在 `hero_skill_1` 的上层节点，隐藏 `hero_skill_1` 挡不住它；它的 Awake 按 `CurWarHeroSID` 选子类（201/207/208/211–223 用专属子类），其它号用基类 `HeroSKillLogicBase`。

| 函数（IDA 地址） | 空的时候 | 何时走到 | 处理（`EqGuards.cs`） |
|---|---|---|---|
| `HeroAttackCtrl.BreakPower`（0x1811cd220） | E、Q 不判空 | 切枪（`ASSwitchWeapon.OnClick`）、打开任何要鼠标指针的界面（`FPSCall("QuitFPS")`）、取消键 259 / 手柄取消、行为节点 `BreakCommonOp` | 输入位作用域 |
| `HeroSKillLogicBase.RefreshHasHero`（0x181444fb0） | E、Q、U 不判空 | HUD 的 OnEnable；`Hero_Change/ChangeHero`（中断 SetHeroCtrl 后半段：`Hero_FinishInit`、属性 / 状态事件注册） | 当作没有英雄：`bHasHero = false` |
| `HeroEquipWeapon.RefreshGrenadeNumber`（0x180dfb4e0） | Q | 每次换弹 / 子弹刷新（`RefreshBullet`），抛回换弹流程 | 输入位作用域 |
| `OCPlayerBase.Destroy`（0x181901120） | E、U、Q（及药、救援、观战）无条件 `Destroy` | 英雄销毁（离开关卡、回城、重开） | 输入位作用域（每次新建惰性对象） |
| `PCWP_Throw_logic.RefreshHasHero`（0x180eda740） | Q | Start 与 `Hero_Change` | 当作没有英雄 |
| `PCWarPanelManager.OnStartActiveSkills / OnButtonUpActiveSkills`（0x180c357c0 / 0x180c34a50）、`OnThrowGrenadeDown/UP` | E 传给 `NeedCheckCD` | E / Q 键、手柄、缓存操作 1013 / 1010、Robot | `InputGate` 拦下 |
| `HeroAttackCtrl.BreakSkillByOtherWay`（0x1811cd800） | E、Q | 取消键 259 / 手柄取消 | 输入位作用域 |
| `PC_SkillInfo_Logic.InitSkillInfo`（0x180ab2410） | 先按 `herodata.Skill` 取 careerpfdata / throwdata / icondata 行，再读 E / Q 的 `PerformID`（元素误差显示） | 背包技能页 OnEnable / Start | 表行与图标行由第 4 节补齐 + 输入位作用域（惰性对象 PerformID 0：误差栏隐藏） |
| `PackageBulletInfo_Logic.ShowBulletPanel`（0x180f8bbd0） | Q | 背包弹药面板的投掷物格（节点名 `skill_section`） | 跳过这一格 |
| `HeroAttackCtrl.EndSkillCharge / OnPCEndSkillCharge / StartAutoPunch / IsUnitSkillsStart`、`CFormula.PerformFunc343`、`CArgBase.CheckPointSkillIsEnable` | 各自不判空 | 原版蓄力 E 的标志、状态 32774、公式 343 的子弹规则、技能图条件 1311、单位技能键 261 | 输入位作用域 |
| `ThrowPathSign.SetOpen`（0x1812369b0） | `isopen = true` 时读 Q | 装置类（`ASDeviceMove`）与 S8 赛季玩法 | 打开时跳过（不画投掷路径） |
| `WP_Throw_logic.Start / InitWeaponItemPanel / RefreshHasGrenadeLogo` | Q | 另一套投掷 HUD（PC 版是否在场没确认） | 跳过 |

不用处理：34 个 `OC*` 方法的命中是静态字段 / 栈变量（误报）；`OnEndFire`、`OnPCRepeatingFire`、`StartActiveSkills`、`Ready/Stop/ThrowGrenade`、`TriggerCareerSkill*`、`TriggerThrowSkill`、`HeroSkillReady`、`CreateCareerAttInfo / CreateThrowAttInfo / SwitchThrowAttInfo` 等已判空；
按英雄号建的 HUD 子类（Dog 201、MagicStar 211、FireWizard 215、Gardener 221、YouLie 223 …）、`HubForRageLogic`、`PCMagicEvolution_Logic`、`GardenerESign`、`DoubleClickUseCartoon`（只被几个英雄 E 的演出类用）、`SetUnbalanceMonster`（行为 32741/32743）、新手引导 `Guide.Spe*`：新英雄号碰不到。
**约束**：从零英雄不要用 201/207/208/211–223 这些号（SID 段 500–999 已保证），不要让它进新手引导，mod 技能不要复用原版英雄 E 的 Cartoon。

**输入位作用域**（`NullSlots`）：函数执行期间，本地英雄为空的 E / U / Q 临时填一个惰性的 `AttackSkillBase`（基类的 `OnBreakPower / BreakSkillByOtherWay / OnDown` 返回 false，`EndFire / OnUp` 什么也不做，`PerformID / BulletSID` 为 0；构造只建两个字典，不注册事件、不建 UI；基类 `Destroy` 安全），返回后还原成空。原函数照原逻辑走完。
所有这些补丁都带 Finalizer：对从零英雄，原函数里仍有异常就记 `GFDIAG hero-scratch guard-error …` 并吞掉。

**为什么不长期放占位输入对象**（`ASCareerNormal` / `ASImmiedThrow` 填进去）：U 位也得放；careerpfdata / throwdata / 图标行照样要补；`InitSkillInfo` 照样要补丁；
更大的问题是原版输入链会变成“能用”——E / Q 经 `OnClick → SkillManager.InitSkill` 按原版方式再放一次 mod 技能，被禁止时 `SaveOp(1013/1010)` 缓存后回放，绕过按键层；原版 HUD、天赋和冷却表也会把它当成职业技能 / 投掷物。
后续：`PlayerUnitSkillInfo`（+0xA0）另有 19 处读取，已知 `IsUnitSkillsStart` 一处（已在作用域里），其余没逐个核对。

## 7. 模型目录（`model.json`，`kind: "hero"`）

```json
{"format": 1, "kind": "hero",
 "bundles": [{"file": "pugilist_arms.bundle", "prefabs": {"hand": "pugilist_hand"}},
             {"file": "pugilist_body_basic.bundle", "prefabs": {"teammate": "…", "body": "…", "show": "…", "show_home": "…", "selecthome": "…"}},
             {"file": "body/pugilist_ybot.bundle", "optional": true, "prefabs": {"teammate": "…", "…": "…"}}],
 "hand": {"states": ["Hidden", "Enter", "FormIdle", "…"], "default": "Hidden", "form_idle": "FormIdle"},
 "icons": {"head": "icons/head.png", "head_big": "…", "head_shop": "…", "head_locked": "…", "addition": "…", "benediction": "…", "talent": ["…", "…", "…"]}}
```

- 角色：`hand`（技能手，必需）、`teammate`（第三人称，必需）、`body`（组队大厅 / 赛季主页）、`show`（结算 Win / Lose）、`show_home`（主界面）、`selecthome`（选人）。
- 包按顺序登记，后面的包覆盖前面的同名角色；`optional` 的包不存在就跳过（例如不入库、由使用者自己转换的 Y Bot 身体包）。
  `optional` 的包只影响外观，不进 mod 指纹（`ModScanner.Fingerprint`）：联机双方一个有、一个没有也能进同一局。
- `gfmod build` 把存在的包和图标复制进产物，`client.json` 的英雄项带上整理后的 `model`；并跑离线核对（`modkit/assets/gfassets/herocheck.py`，需要 UnityPy），有错整个构建失败：
  技能手的骨名都在武器骨架内、bindpose 自洽、`hero_fpp_<Career>_A_L/R` 是根的直接子节点、clip 路径是骨架路径的子集、状态齐全、层；第三人称的 Biped 挂点、`CapsuleCollider`、`GetChild(0)` 的 Animator、层 / tag 等（`herocheck_body.py`）。
- 技能 / 形态里 `hand_anim` 用到的状态必须在 `hand.states` 里（`gfmod build` 核对）。

### 纯 mod 路径资源（`HeroAssets.cs`）

游戏请求 `Res/Characters/Hero/<shape>/<shape>[后缀]` 时，直接交出 mod 资源包里的预制体，不经任何原版模板：
`DYResourceManager.Load`（`ObjectPoolManager.CreatePersistGameObject / CreateGameObjectByPrefab*` 都经它取预制体）、`LoadAsync`（回调立即给）、`CreateGameObject`、`CreateObjectAsync`（同步实例化后返回）、`IsAssetExists`（true）。
`CreateObjectAsyncRight` 的返回值不便构造，命中时只记诊断（没查到英雄资源走它）。
资源包与预制体整局常驻（`DontUnloadUnusedAsset`，挂在 `DontDestroyOnLoad` 的未激活节点下），不进 `DYResourceManager` 的池，`ClearResourcePool` 不会动它们；`ObjectPoolManager` 按预制体实例号建池，复用正常。
材质的替身 shader 按名字换成游戏的（`Shader.Find`；技能手 / 身体用 `Lightweight Render Pipeline/M1/Character`，`MaterialCtrl` 只认这个名字）。
诊断：`GFDIAG hero-scratch res-roles / res-hit-<角色> / res-<入口>-<角色> / res-missing-… / shader-missing / bundle-failed`。

## 8. 第一人称技能手

- `HeroHandSkinCtrl.Init`（0x1817c76e0）：节点名 SID 201 → `hero_fpp_102_A_L/R`，205 或 0 → `hero_fpp_101_A_L/R`，其它 → `hero_fpp_<herodata.Career>_A_L/R`，在 HandModelFile 实例的**直接子节点**里 `Find`。
- 换武器时 `ChangeWeaponHand / ChangeHandSkin`（0x1817c6b00 / 0x1817c6710）把这两个 SMR 的网格与材质复制到武器自己的 `Home/hero_fpp_101_A_L/R` 上，骨骼**按名字**在武器 `Home/Bip001` 子树里找（找不到的骨被跳过，骨数组变短、与 bindposes 错位）；不改 rootBone / bounds。
  所以 `hero_fpp_<C>_A_L/R` 只放普通手套与细臂（会上到所有武器），骨名必须是武器骨架里有的；大拳套另起一个 SMR，只在技能手里，用 clip 的渲染器开关控制（形态内拳套开、普通右手关）。
- 层 8（Weapon，WeaponCam FOV 45、near 0.1 只渲染这一层）；手的大小只由 WeaponCam 决定。
- Animator：状态机不靠参数，加载器 CrossFade 到状态名（`hand_anim` 步骤）；一次性状态在 controller 里按 exit time 回 `FormIdle`。
- 按住蓄力 / 瞄准的阶段：`@skill` 的 `show` 可写 `hold` 时间线（按下开始蓄力 / 瞄准时执行，技能对象还没建，只能用 `hand_anim` / `fov`）；按住时被取消，技能手复位。
- 再播同一个状态（手炮连发）从头播（`Animator.Play(状态, 0, 0)`），否则 `CrossFade(状态, 归一化时长, 0, 0)`。
- 复位：技能正常结束时以作者的时间线为准；被打断 / 超时 / 离开战斗时回到形态待机（形态里）或缺省状态（形态外）；形态进出没写 `hand_anim` 时自动切到 `form_idle` / `default`；死亡 / 复活 / 换关回到缺省状态（不淡入）。
- 诊断：`GFDIAG hand …`（每次换手 / 换武器，`leftSmr / rightSmr` 是否找到）、`GFDIAG hand-anim …`（bind / play / skip / inactive）。

示例拳师的技能手（`examples/example_brawler/tools/README_arms.md`）：`hero_fpp_540_A_L/R` 是战术手套 + 细护臂（包围盒在原版 101 手臂以内），
`pugilist_gauntlet_R` 是右手大机械拳套（前臂护甲筒、手背装甲板、指节块、拳面炮口）；16 个状态全部打满 68 根骨，拳套与普通右手用渲染器开关切换；预制体里拳套默认关（与 `Hidden` 一致）。

## 9. 第三人称与展示模型

- 队友：`TeamModelFile` 整个就是队友的 gameTrans；本地：`Common/HeroNew` 下再实例化它作为子节点 `TPSModel`（`SetActive(false)`、关 Collider），技能切第三人称时显示。
- 代码按名字找的节点：`OC3rdPlayer.InitTransCom` 递归找 `Bip001 Prop1`（右手武器）、`Bip001 Prop2`、`Bip001 Head`、`Bip001`，`Find("HookRopeRoot")`，SMR 名以 `_Alpha` 结尾的进透明列表；
  `OC3rdMove.InitTransCom` 要 `CapsuleCollider`（读 height / radius）、`AnimCtrl`、`LookRoot`；`NewPlayerManager` 找 `TeamIcon`；`CenterPoint` 没有就用根。骨架用 Biped 命名。
- 根：层 13、tag “Third person”（tag 序号 20022，打包时复制游戏的 TagManager）；`Animator` + `AnimCtrl`（Awake 里 `logWarnings = false`，缺参数不报警）+ `MaterialCtrl`；`AimIK` 可省（Start 里有才配置）。
- `ShowModelOnWarEnd` 取 `GalleryModelFile` 实例的 `GetChild(0)` 的 Animator 设 Trigger `Win` / `Lose`：`_Show` 必须是“根 → 子节点（Animator）”两层，没有子节点空引用。
- `CreateTeamHero3DModel` 要 `ModelFile`（`_Body`）根上有 `CapsuleCollider`；赛季主页取 `AniHeroRandomStateCtrl`（可省）。原版 `_Body` 的 controller 写死了 `action == 205`，要用自己的。
- 选人场景按 `CharaterHeroModel_3D/<sid>` 子节点放 `_Selecthome`，新 SID 没有这个槽位：选人界面不显示 3D 模型、镜头不移动、不报错。
- 第三人称武器握持表 `ThirdPlayerWeaponConfig` 按 `"{武器}_{英雄}"` 查，查不到就不调整：武器挂在 `Prop1` 的默认局部变换上。
- 示例的做法（`examples/example_brawler/tools/README_body.md`）：模板英雄 110 的 Biped 骨架与 controller 参数（31 个，`WeaponType` 缺省 1201、`IsAlive` 缺省 true）照抄；
  `GunPose` 层按 `WeaponType` 切手枪 / 步枪 / 近战三组 `MoveDirX/MoveDirY` 混合树，`All Override_Die` 层做倒地 / 濒死 / 爬 / 起身 / 救人；clip 从 110 转换（保留旋转，`Bip001` 位置按骨盆高度比放大）。
  已知：身体在根节点后方偏得比原版多（`Bip001` 水平位置也一起放大了），与胶囊 / 名字标记错开；没有开火后坐、换弹、跳跃与近战 / 弓 / 矛的攻击层；没有 `AimIK`、没有 `_Alpha` 第二渲染器。

## 10. 诊断关键字（ASCII，可 grep）

`GFDIAG hero-scratch-register / hero-scratch-init / hero-scratch-guard`（运行时 `runtime.log`）；
`GFDIAG hero-scratch war-begin / herodata / modeldata / herogradepfdata / icondata / res-… / gate-… / hud-e / hud-q / slots-… / guard-error-… / SetHeroCtrl-exception`、`GFDIAG hand`、`GFDIAG hand-anim`（客户端 `LogOutput.log`）。
自检脚本：`gfmod run examples/dev_scripts/check_scratch_hero.py`（逻辑层登记是否齐全、本地英雄的技能表与形态 / 资源状态）。

## 11. 未实机验证的点

- 选人界面 / 背包技能页 / 结算 / 主界面对从零构造的行的实际表现（等级面板在 `m_MaxGrade = 0` 时的显示、空觉醒面板、技能视频面板 `VideoPath` 为空）。
- 纯 mod 路径：`ObjectPoolManager` 的池对 mod 预制体的复用与回收、异步入口的调用方是否接受同步返回的实例。
- 输入位作用域里惰性对象的实际行为（基类虚方法的返回值来自反编译，没有逐个跑过）。
- `PlayerUnitSkillInfo`（+0xA0）其余 18 处读取。
- 技能手 SMR 超出原版包围盒时被剔除（武器 SMR 不更新 bounds）。
- 第三人称握持偏差、选人场景没有 3D 模型。
