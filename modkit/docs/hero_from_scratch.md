# 从零的英雄（`@hero`）

来源：对 `decompiled_data1_full/clientlogic`（CL）、`decompiled_data3_full/scriptclient`（SC）与客户端二进制（IDA，`reverse_bin/GameAssembly.dll`；地址是 IDA 里的地址）的阅读，2026-11-29。
标【未实机】的是没进过游戏的结论，汇总在最后一节。所有 mod 英雄共用的登记表、Career 使用点与存档处理见 `hero_tables.md`，`@skill` / `@mode` / `@resource` 见 `skill_from_scratch.md`。
mod 英雄只有这一种：克隆形态（`@hero(base=…)`，以原版英雄为底、顶替原版英雄的号）已删除，写了在构建与运行时都报错（`hero_tables.md`「克隆形态已删除」）。

## 1. 是什么

不借任何原版英雄外壳的新英雄：自己的 SID、Career、模型号，自己的数值、开局武器、技能，自带第一人称技能手、第三人称身体、展示模型与图标。
局内对象的 `m_SID` 就是自己的号。逻辑层里约 140 处按英雄号写死的比较（`(…)_HERO`）都不会命中，它就是一个“没有 E / Q 的普通英雄”。

示例：`example_brawler`。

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

- 号段：SID 500–999（网络 2 字节）；Career ≥ 500，不能与原版（101–150、201）和其它 mod 英雄重复（Career 不进网络包）；
  模型号 8000–49999（原版 modeldata 最大 7065，怪物 mod 模型号 50010 起，网络 2 字节），不能被游戏或别的英雄占用。
- 类体里不能写 `m_SID / m_Shape / m_Career / m_BaseAttr`（用 `career= / shape= / attrs=`）。
- `slots` 的两个技能只用于展示与逻辑层 `m_HeroPerform['Career']`；按键由 `keys / modes / extra_skills` 决定。
- 常量三处同值（测试断言）：SDK `gfmod_sdk.build`（`HERO_SHAPE_*`、`SCRATCH_BASE_ATTR` …）、运行时 `gfmod._hero`（`SHAPE_OFFSET`、`SCRATCH_*`）、加载器 `ModScanner`（`HeroShape*`）。

## 3. 逻辑层（运行时 `gfmod/_hero.py`）

**登记**（`apply_hero`）：`g_Hero / g_PutHero / g_InternalPutHero / g_FormalPutHero`（`hero_tables.md`）；`g_HeroCareer2Hero[career] = [sid]`；
另外显式写 ——
- `g_Hero2HeroCareer[sid] = career_skills`（有 `@skill(category="career")` 或 `career_skills` 时 = Career 槽 + 它们，见 `skill_category.md`）、`g_Hero2HeroThrow[sid] = []`：缺键直接 KeyError（`cl_action` CommonChange*PerformAttr :979/1004/1017、UpdatePerformCD 定时器 :7244、`bulletchange/action.py:526`）；
  `career_skills` 非空时同样写进 `g_Hero2SpecialCareer[sid]`（`CheckMainPerform`，`cl_evcon:397`）。
- `cl_modeldefine.g_ModelDefine[shape]` = 1001 那一项的深拷贝：按模型号取碰撞胶囊 / 寻路 / 跳跃（缺了 `clientctrl.InitParams:745` 崩）。原版 23 个英雄模型同值；模型号被游戏占用就报错，自己上一轮写的不算（`g_Models`）。

**数据类**：`cl_hero.pc.h<sid>.CHeroData` 直接继承 `CBaseHeroData`（基类缺 `m_InitWeapon`、`m_StateUseTransFactor`，其余缺省值也不能用），缺省值：
`m_InitGrade = m_MaxGrade = 0`、`m_GradeInfo = {}`（没有英雄等级；客户端见第 4 节）、`m_InitWeapon = 1202`、`m_StateUseTransFactor = ()`、
`m_PerformList = (1310 冲刺, 4249 英雄通用被动, Career 位, Throw 位, 形态 / 按键 / 额外技能…)`、`m_HeroPerform = {'Career': slots['Career']}`、`m_BaseAttr` = 205 同款模板 + `attrs`。

`m_HeroPerform` 只给 Career 位：
- 不判空就读 `GetCareerPerform().m_SID` 的地方有遗物 5865（`cl_evcon.CheckFromCareerPerform`）、幸存者模式选奖励（`survivorelement.Open/CloseChooseReward`）；
- Throw 位不给：遗物 5762 的 `ev_passive.PassiveCBChangeBulletWieldType` 要 `GetThrowPerform().CalAttr('BulletSID')`，@skill 没有这个属性。
- 这三处另加了判空包装（`_hero.NULL_GUARDS`）：对任何没有该技能的英雄，CheckFromCareerPerform 返回 False、子弹银行跳过；幸存者模式选奖励（`survivorelement.py:840-842、873-875` 取 `m_SID` 后 `PauseColdDown / ReStartColdDown`）**跳过暂停 / 恢复职业技能冷却**——这一次调用里 `GetCareerPerform` 给出 `m_SID` 为 `None` 的空结果、英雄技能容器的这两个方法收到 `None` 就跳过，其余步骤照原版（不拿 1310 冲刺之类的原版技能当替身）。诊断 `GFDIAG hero-scratch-guard`。

**局内**：`_init_hero` 不换 SID，但在调用原函数**之前**设 `m_ModHero = sid`（局内存档点、资源、觉醒都靠它认出 mod 英雄）。

**存档 / 战绩**：容器加入与剥离、空统计、图鉴剥离、DLC 不登记见 `hero_tables.md`。近期战绩**不写**（以前记成 205，属于拿原版英雄号顶替，已删）：
一条战绩的 `HE` 是必填（`warresultcon.py:1514` 直接 `dInfo['Hero']`，`GetClientData` 直接 `m_Data['HE']`，`:1615`），不能空也不能换号，所以自己是 mod 英雄的那一局整条不建
（包 `CRecentWarContainer.LevelReport / WarReport`）；队友是 mod 英雄时只去掉 `TM` 里那一项（`:1476-1505` 逐项建、`GetClientData` 逐项读 `:1630`，缺一项即少一个队友）。
成就按 `CheckHero(…, 205)` 这类写死号判断，自己的号不会算到任何原版英雄头上。

## 4. 客户端表（加载器 `HeroScratch.cs`、`ModIcons.cs`）

全部从无参构造开始填（这些类都有 `.ctor()`），不克隆任何英雄行。

| 表 | 内容 | 依据 |
|---|---|---|
| `herodata[sid]` | `ID / Name / HeroBrief / Career / Shape / DefendTrend / StartGun`；`Skill = {"Career", "Throw", "": 1310}`；`BaseAttr`（Hp / Shield / ShieldRate / ShieldInterval / MoveSpeed / Armor，来自 attrs）；`HeroGradeInfo` 1–5 级都指向自己的 herogradepfdata 行，`CostNeed 0 / LevelNeed 1`（等级面板按 1–5 直接取，缺键 KeyNotFound；mod 英雄始终满级，见第 11 节）；`TalentIconInfo` 1–3；图标号；`Showable = 1`；`DefaultLock / CanGold / Gold / CanGSCashUnlock / GSCashConsume = 0` | `Skill` 三个键：选人 `PCCharaterPanel_Logic.SetHeroInfo`、技能说明 `ShowByType`、技能视频 `GetMainAndMinorClip`、背包技能页 `PC_SkillInfo_Logic.InitSkillInfo` 都 `get_Item`；`BaseAttr.MoveSpeed` 是 `GetSpeedMul`（0x180ff12e0）/ `SetTpsAni`（0x18151c1b0）的除数；`Showable` 是 `HeroData.UpdateAvaibleData` 的 `cmp [rax+0x7c],1` |
| `modeldata[shape]` | 路径一律 `Res/Characters/Hero/<shape>/<shape>[后缀]`：`HandModelFile = HandSkinModelFile = …/<shape>`、`TeamModelFile = _Teammate`、`ModelFile = _Body`、`GalleryModelFile = _Show`；`_Show_Home` / `_Selecthome` 由游戏在 HandModelFile 后面拼。音效、死亡计时（`DieInfo`）、跳跃、布娃娃模板路径、半径 / 高度共用 1001 那一行的（所有英雄模型共用的数据，不是外观） | `NewPlayerObject.CreateModel`（0x181379a30）、`ShowCurHeroModel`（0x180cc6650）、`InitHeroList`（0x180c8fe00）、`ShowModelOnWarEnd`（0x180bc4cd0）、`CreateTeamHero3DModel`（0x1811c56f0）；`OCRagdollPlayAni.CreateRagdoll` 用 `get_Item` 取 `DieInfo[0]` |
| `herogradepfdata` | 每级一行：声明了 `@grade` 的级，键就是那条等级被动的技能号（原版也是），`Name / Desc` = 它的名字 / 说明；没声明的级用占位键 `9000000 + sid × 10 + 级`。`HeroGradeInfo[级] = {HeroGradepfID, CostNeed 0, LevelNeed 1}` | `GetHeroGradepfData`（0x1809f2e10）缺行返回 null，调用方直接用；等级面板见第 11 节 |
| `talentdata` | 每个 `@awaken` 一行，见第 10 节 | |
| `sublimedata` | 每条 `@grade` 一行（键 `9000000 + sid × 10 + 级`，`ID = sid`、`ItemType 5`），始终视为已拥有：选人界面下方五格 / 背包天赋页 / 成长面板显示等级被动、点亮 | `SublimeData.GetHeroSublimeData`（0x180be2db0）遍历整张表按 `ID` 取；见第 12 节"选人界面的信息区" |
| `throwdata` | Throw 位 @skill 的行（careerpfdata 的行 @skill 本来就有） | 选人 / 技能页按 `Skill["Throw"]` 取 throwdata |
| `icondata` | 每个 @skill 一行（键 `9100000 + 技能号`；@skill 表行的 `IconID` 指向它），每个从零英雄最多 6 行（键 `9200000 + sid × 10 + k`：0 头像四种、1 附加、2 祝福、3–5 觉醒）。从原版 3002 行复制（借它的图集路径），给了 PNG 的字段把路径最后一段换成 `gfmodicn_<键>_<字段>`，`LoadSubSprite / LoadSubSpriteInAtlas` 前缀据此交出 mod 的图；没给的保留原版路径 | `InitSkillInfo` 等按 `IconID` 取行后直接读 `IconPath`，缺行空引用 |
| `newseasondata.HeroIDLst` | 每个赛季（含经典模式）都补进去 | 不在白名单里选人界面提示“当前赛季无法使用” |
| `herorelevancedata` / `heroaudiodata` | 不补 | `GetShopRelID`（0x1809f34b0）、`GetHeroVoice`（0x1809f2070）缺行返回 0 / ""；201–217 本来就没有 heroaudiodata 行 |

诊断：`GFDIAG hero-scratch herodata …`、`… modeldata …`、`… herogradepfdata …`、`… icondata …`。

## 5. 加载器里对它关掉的路径

- 原版 E / Q / 单位技能的按键入口：`InputGate` 对它一律拦下（`PCWarPanelManager.OnStartActiveSkills / OnButtonUpActiveSkills / OnThrowGrenadeDown / OnThrowGrenadeUP / OnStartUnitSkills / OnEndUnitSkills`；键盘、手柄、缓存操作、测试机器人都经过这一层）。诊断 `GFDIAG hero-scratch gate-…`。
- 原版 E / Q 的 HUD（`hero_skill_1`、`button_grenade`）一律隐藏（不管声明里有没有占 E / Q）。
- `SetHeroCtrl` 抛异常时记日志并吞掉（`SetHeroCtrlGuardPatch`，`GFDIAG hero-scratch SetHeroCtrl-exception`）。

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
- 包条目可选 `"shader": "<shader 名>"`（这个包里所有材质用它）与 `"materials": {"<材质名>": "<shader 名>"}`（个别材质单独指定）；不写就是角色 shader。
  名字只能是游戏 shader 表里的，或本模型注册的 mod 自带 shader（`"shaders": [{"name", "file"}]`，写在包条目或顶层），写错构建失败。两类 shader 见下"材质与 shader"。
- 包条目可选的材质声明 `outline_width` / `material_props` / `effect_textures` / `normalize`（下面「材质声明」）。
- 包按顺序登记，后面的包覆盖前面的同名角色；`optional` 的包不存在就跳过（例如不入库、由使用者自己转换的 Y Bot 身体包）。
  `optional` 的包只影响外观，不进 mod 指纹（`ModScanner.Fingerprint`）：联机双方一个有、一个没有也能进同一局。
- `gfmod build` 把存在的包和图标复制进产物，`client.json` 的英雄项带上整理后的 `model`；并跑离线核对（`modkit/assets/gfassets/herocheck.py`，需要 UnityPy），有错整个构建失败：
  技能手的骨名都在武器骨架内、bindpose 自洽、`hero_fpp_<Career>_A_L/R` 是根的直接子节点、clip 路径是骨架路径的子集、状态齐全（只查生效的技能手包：最后一个文件存在、登记了 `hand` 的；被它覆盖的包不查缺状态）、层；第三人称的 Biped 挂点、`CapsuleCollider`、`GetChild(0)` 的 Animator、层 / tag 等（`herocheck_body.py`）。
- 技能 / 形态里 `hand_anim` 用到的状态必须在 `hand.states` 里（`gfmod build` 核对）；写了 `"optional": True` 的不查（客户端没有就跳过）。

### 纯 mod 路径资源（`HeroAssets.cs`，入口拦截在 `ModResources.cs`）

游戏请求 `Res/Characters/Hero/<shape>/<shape>[后缀]` 时，直接交出 mod 资源包里的预制体，不经任何原版模板。这些路径不在游戏的任何资源包里，交给原版就是
`DetectAssetBundle` 为空 → `DYResourceManager.LoseResource(path)`（累计到 `maxloseResourceCount = 1` 就出大厅的"检测到资源缺失"提示）。
会走到 `LoseResource`（0x181388f40）的入口全部拦下（mod 地图声明的预制体同一套，见 `ModResources.cs` 文件头）：
- `Load`（`ObjectPoolManager.CreatePersistGameObject / CreateGameObjectByPrefab*` 都经它取预制体）、`LoadAsync`（回调立即给）、`CreateGameObject`、`CreateObjectAsync`（同步实例化后返回）、`IsAssetExists`：命中就交出，不进原版。
- `CreateObjectAsyncRight`（`ObjectPoolManager.CreateObjectAsync / SkillHitCreateObjectAsync` 经它）与 `LoadAsyncObjectList`：两者都先查 `DYResourceManager.gameObjectPool[路径]`。
  命中时先把 mod 的预制体放进这个池，原版走"池里有"那一支（前者交出它；后者当作已载入、从列表去掉）。池只是字典，`ClearResourcePool / WarOverClearResourcePool` 只清字典不销毁对象，清掉后下次再放。
- 实机的缺失记录 `res-miss path=…/10540_Teammate` 来自 `LoadAsyncObjectList`：进局预载入 `WarSceneManager.PrefabAllRes`（标签 `warscene_preload`）把 `HeroCtrlMgr.GetAsyncLoadHeroList`（队友模型）
  与 `ScenePrefabComponent.PrefabPathDict`（mod 地图的 `AreaN / EffectRoot`）一起交给它；原版缺路径时 `LoseResource` + 从列表去掉、其余照常，之后 `Load` 取到 null 跳过。
  mod 声明了却拿不到的路径在这里同样去掉（与 `Load` 交 null 一致，诊断由 `HeroAssets` / `MapAssets` 记）；列表里 mod 武器外观（`Looks` 别名）的路径按 `Load` 同一条规则改写成模板路径。
- 其余调用者：`BindObject / OnResListLoadCompleted / SaveAssetBundle` 是找到包之后的回调（纯 mod 路径到不了），`LoadSubSprite(InAtlas) / LoadFontAsset` 是图标 / 字体（`Looks` / `ModIcons`），`EngineLogicLink.L2CLog` 报的是 "Logicdata" / "Mapdata"。

资源包与预制体整局常驻（`DontUnloadUnusedAsset`，挂在 `DontDestroyOnLoad` 的未激活节点下）；`ObjectPoolManager` 按预制体实例号建池，复用正常。
诊断：`GFDIAG hero-scratch res-roles / res-hit-<角色> / res-<入口>-<角色> / res-missing-… / shader-… / shader-props / material-no-maintex / mat-note / bundle-failed`、`GFDIAG mat owner=hero:<号> role=<角色> …`、`GFDIAG res-preload tag=… seeded=… dropped=… rewritten=…`、`GFDIAG res-pool path=…`。

### 材质与 shader（两类）

材质的 shader 由模型目录决定，**不从材质本身读**。工程里用的替身 shader 打进单独的包并丢弃，运行时材质对它的引用是断的（`material.shader` 为空或是 `Hidden/InternalErrorShader`）。
`Material.GetTag` 在游戏里被裁剪了，不能用材质 tag 带 shader 名。

每个材质的目标 shader 按 `HeroModelSpec.ShaderFor` 决定，优先级依次为：

1. 包条目的 `materials`（按材质名）；
2. 包条目的 `shader`；
3. 缺省 `Lightweight Render Pipeline/M1/Character`。

目标分两类。用户的原话："做成两类吧，允许注册 shader，要和游戏要求的匹配。不带就用默认的。"

**1. 游戏 shader（缺省类）**

- 名字必须在游戏 shader 表里，写错构建失败，并提示相近的名字。
  - 表：`modkit/sdk/gfmod_sdk/data/game_shaders.json`，126 个，每个记名字、所在的包、包里的资源路径。
  - 生成：`python3 -m gfassets.shaderinfo table`，从本地游戏资源包生成。
- `gfmod build` 把用到的游戏 shader 连同位置写进 `client.json` 的 `model.shaders`：`{"<名字>": {"game": {"bundle": "data468", "asset": "assets/arts/testasset/m1character/m1character.shader"}}}`。
- 加载器（`HeroAssets.GameShader`）的取法，依次尝试：
  1. 在游戏已载入的 AssetBundle 里按包名找（`Resources.FindObjectsOfTypeAll`），`LoadAsset(资源路径, Shader)`；
  2. `Shader.Find`；
  3. 兜底：经 `DYResourceManager.Load` 载入原版 101 技能手，从它的材质取。
- 为什么不能直接用 `DYResourceManager.Load` 或 `Shader.Find`（IDA）：
  - 游戏启动时异步载入 manifest 里的全部包（`DYAssetBundleLoader.LoadAssetBundles` 0x1813847a0），shader 包 `data468` 也在其中；
  - 但 `DYResourceManager.resAssetBundles` 只按包里第一个 `res/` 条目的目录登记（`SaveAssetBundle` 0x181389a60）。`data468` 没有 `res/` 条目，所以 `DYResourceManager.Load` 取不到它；
  - 游戏也没有 shader 预热（`shader/preloadshader` 没人用）。shader 只在引用它的材质被载入时才进内存，所以 `Shader.Find` 在大厅刚建好时找不到。
- 作者工程里的替身（`Assets/Shaders/Placeholders/`）：
  - 属性表照抄游戏的，由 `gfassets.shaderinfo placeholder` 生成。作者材质上设的值（自发光贴图、颜色等）都随材质带进包里，换回游戏 shader 后按属性名生效。
  - 构建描述的材质可以接 `_EmissionMap` / `_MetallicGlossMap` / `_OcclusionMap` 等，只接存在的。接了会按游戏材质面板的规则打开 `_EMISSION` 等关键字，规则在 `GFModAssets/Assets/Editor/GFModMaterials.cs`。
  - `M1/Character` 没有法线贴图槽，`TempCharacter` 有。
- 换 shader 只保留新 shader 声明过的属性名。`M1/Character` 的底色是 `_MainTex` × `_Color`（与 Standard、LWRP 4.x Lit 同名）；
  别的 shader 的同义属性（URP / HDRP Lit 的 `_BaseMap` / `_BaseColor`、导出器常用的 `_Albedo` / `_Diffuse` / `_MainTexture` 等，表在 `sdk/gfmod_sdk/data/material_rules.json`）
  在源 shader 随包打进来、运行时还在时，加载器换之前读出、换之后写到对应属性上并开对应关键字（`GFDIAG hero-scratch shader-props role= material= moved=_BaseMap->_MainTex,…`）；
  用替身打的包源 shader 已丢弃、读不到，只能在构建时接对槽（Unity 构建入口按同一张表改槽名，`gfmod build` 对 `_MainTex` 为空的材质给提示）。
  换完 `_MainTex` 仍为空的材质记 `GFDIAG hero-scratch material-no-maintex`：游戏里是纯 `_Color` 色，缺省白色。
- 游戏对主界面 / 组队大厅 / 选人的展示模型不做剪影或高亮处理（IDA：`ShowCurHeroModel` 0x180cc6650、`CreateTeamHero3DModel` 0x1811c56f0 只实例化与设层，
  预备队友只 `AddAlphaReason(0.5)`）；模型发白一定是材质取值（`_EnableShield`、HDR `_Color`、无贴图的自发光、线性导入的底色贴图），`gfmod build` 给提示，
  日志 `GFDIAG hero-scratch show-home / team-body / mat-<角色>` 记实例材质的这些值（`ShowHomeDiag.cs`）。
- 材质用到的贴图必须在同一个包里：落在包外（别的 mod 包、没打进来的依赖）运行时引用是断的、显示成白色，`gfmod build` 报错。
- 原版各角色共用同一套材质（101 的 `101_Body` 同时用于队友、主界面、选人），大厅 / 主界面没有额外的关键字、渲染队列或 `_Alpha` 要求；
  `_Alpha` 结尾的 SMR 只影响第三人称队友半透明时的分组（第 3.3 节）。

**材质的统一处理（`ModMaterials`，英雄 / 武器 / 怪物 / 地图 / 开火特效共用）**

规则只有一份：`modkit/sdk/gfmod_sdk/data/material_rules.json`。加载器把它编进 dll（`MaterialRules`），SDK 与离线核对直接读；
Unity 构建入口 `GFModMaterials.cs` 的同义表与贴图槽关键字由测试（`assets/tests/test_hand.py`）核对同值。每个材质依次：

1. 目标 shader（上面的优先级；武器 / 怪物见 `modkit/assets/README.md`「model.json 的 bundle」）。游戏的按表取；取不到的计 missing，副本标成待修，下次取用时重试（间隔 1 秒，`MaterialFixState`）。
2. 同义属性搬运（源 shader 还在时）并开对应关键字。
3. 接了贴图的槽开关键字：`_EmissionMap` → `_EMISSION`、`_MetallicGlossMap` / `_SpecGlossMap` → `_METALLICSPECGLOSSMAP`、`_OcclusionMap` → `_OCCLUSIONMAP`、`_BumpMap` → `_NORMALMAP`，只开目标 shader 编进去了的。
   角色 shader（`M1/Character` / `TempCharacter`）的金属光泽 / 遮蔽 / 自发光不按槽开，按打包贴图规则（`packed_map`，`character_shader_interface.md` 第 2 节「前向 pass 的颜色」）：
   前向 pass 只采样 `_OcclusionMap`（R 金属、G 遮蔽、B 自发光遮罩、A 光滑），有它开 `_METALLICSPECGLOSSMAP + _OCCLUSIONMAP`；只有 `_MetallicGlossMap` 就接过去、`_OcclusionStrength` 写 0；
   开着 `_EMISSION` 却没有打包贴图就关掉（否则整体按底色自发光）；没有打包贴图时 `_Metallic` / `_Glossiness` 按材质预设（`normalize.pbr_defaults`，缺省 true；`material_props` 里的 `profile`）。
   英雄的光照档位取原版 101 那一档（`normalize.lighting`，英雄缺省 `vanilla`：`_MainLightIntensity` 0.83、`_ReflectionRatio` 1.3、`_RECEIVE_SHADOWS_OFF` + `_ReceiveShadows` 0）。
4. 渲染模式：源材质的关键字（`_ALPHATEST_ON`、`_ALPHABLEND_ON` / `_ALPHAPREMULTIPLY_ON` / `_SURFACE_TYPE_TRANSPARENT`）> 换上后读到的 `_Surface` / `_AlphaClip` > 渲染队列（2450–2999 裁剪、≥ 3000 半透明）。
   半透明写原版队友材质同样的值（`_Surface` 1、`_SrcBlend` 5、`_DstBlend` 10、`_ZWrite` 0、队列 3000）。裁剪：`M1/Scene` 用 alpha test（`_ALPHATEST_ON`、队列 2450）；
   **角色 shader 没有 alpha test 变体**（`M1/Character` / `TempCharacter` 的关键字表里没有 `_ALPHATEST_ON`，前向 pass 也不读 `_Cutoff`），裁剪退成写深度的半透明并在 `GFDIAG hero-scratch mat-note` 里警告；
   需要硬裁剪（头发片、睫毛）请注册 mod 自带 shader。名字像头发 / 睫毛而源材质不是裁剪模式的只提示，可在 `material_props` 里写 `"render": "cutout"`。
   游戏的 `MaterialCtrl.SetOpaque`（隐身结束等）会把角色材质写回不透明，原版半透明材质同样如此。
5. 效果贴图（`effect_textures`，缺省 `game`）：`_FresnelAniTex` 空着时补原版材质用的 `Res/Effects/Res/materials_change/NoiseCaustic03`（101 / 110 的身体与手臂、2101 怪物都是这张）；
   护盾 `ShowShield` 只改 `_EnableShield` / `_EdgeColor` / `_FresnelAniRatio`，不写贴图，没有它护盾边缘光是一层平涂。`keep` 不补。
6. `normalize.shield_off`（缺省 true）：`_EnableShield` 写 0。原版材质全是 0，游戏在护盾时由 `ShowShield` 打开、`HideShield` 关回；材质上非 0 会让整个模型常亮成剪影
   （前向 pass：颜色 + `_EnableShield` × `_EdgeColor` ×（1 + 边缘），与光照无关）。缺省开，因为没有哪种正常用法需要它在材质上常开。
7. `material_props`（以它为准；上面的缺省规范化不碰这里写了的属性 / 关键字）。之后把关键字补齐到目标 shader 编进前向 pass 的组合（`variant_rules`、
   `game shaders[].variants`，`data468` 反汇编）：不在表里的组合 Unity 会退到别的变体。优先只加（加得最少），补开的 `_EMISSION` 把 `_EmissionColor` 写黑、`_RECEIVE_SHADOWS_OFF` 把 `_ReceiveShadows` 写 0；
   加不了（`_METALLICSPECGLOSSMAP` 没有打包贴图、`_NORMALMAP` 没有 `_BumpMap`、高光工作流 / 关反射这类从不自动加）再去掉，作者声明的与 `_ALPHATEST_ON` 不去。
   例：`TempCharacter` 没有不带 `_EMISSION` 的 `_METALLICSPECGLOSSMAP + _OCCLUSIONMAP`，法线变体只有和打包贴图、不接收阴影一起的那个。
   另外渲染器关光照探针（`normalize.light_probes`，缺省 `off`；原版英雄 / 武器 / 怪物的渲染器几乎全是 Off，Unity 缺省 BlendProbes；地图不动）；
   着色法线（`normalize.shading_normals`，缺省 `auto`）：游戏角色 shader 的光照法线取切线（M1/Character）/ 顶点色（TempCharacter），不是 NORMAL，
   网格的这个通道没有或不像法线（与法线平均余弦 < 0.5，Unity 的切线是 0）时复制网格写平滑法线——不写的话整个模型是一层平的亮色。
8. 按角色的取值（描边）：同一个包里别的角色取值不同时，该角色的副本换成克隆的材质（名字带 ` (GFMod <角色>)`）再改，共享材质不动。
   例如手臂与身体打在同一个包里：技能手的 0.004 只写进技能手的克隆，队友 / 展示模型保持 0.015——远端客户端不加载技能手，两端看到的一样。

日志：`GFDIAG mat owner=hero:<号> role=<角色> shaders=[Characterx3] fixed= kept= missing= moved= keywords= render= effects= shield_off= props= outline=<宽>x<个数> cloned=yes|no no_maintex=
light_probes_off=<渲染器数> profile=[skinx1,…] normalized=[<材质>.<属性>:<旧>-><新>,…] converted=[<材质>:_MetallicGlossMap->_OcclusionMap,…]
shading_normals=[<网格>:tangent(none->smooth),…]`（每个副本一行），
英雄的细节行照旧是 `GFDIAG hero-scratch shader-load / shader-missing / shader-props / material-no-maintex / mat-note …`，`res-hit-<角色> … shaders_missing= pending=retry attempt=`。

**材质声明**（包条目里写，SDK 校验后写进 `client.json`；武器 / 怪物的 `bundle` 同样支持，角色换成模板预制体名）：

```json
{"file": "pugilist_custom.bundle", "prefabs": {"hand": "…", "teammate": "…"},
 "outline_width": {"hand": 0.004, "teammate": 0.015},
 "material_props": {"*": {"_EnableShield": 0}, "skin": {"_Glossiness": 0.3, "_Color": [1, 1, 1, 1], "keywords": {"_EMISSION": false}, "render": "opaque"}},
 "effect_textures": "game",
 "normalize": {"shield_off": true, "pbr_defaults": true, "lighting": "vanilla", "light_probes": "off", "shading_normals": "auto"}}
```

- `outline_width`：数（全部角色）或 {角色: 数}；世界米，0–1，0 = 不画描边。不写：技能手 0.004（原版第一人称，`character_shader_interface.md` 第 2 节「描边」），其余不动材质上的值。
- `material_props`：键是 `"*"`（这个包的全部材质）或材质名（同键以材质名的为准）；值里数 → Float / Range 属性，`[r, g, b, a]` → Color / Vector 属性，
  `keywords` 开关关键字，`render` 是 `opaque` / `cutout` / `transparent`。属性名与类型按目标 shader 的属性表（`game_shaders.json`）核对，写错构建失败并给相近的名字；贴图不在这里换。
  素材里的取值不对（发白、太亮、要关自发光）不用回 Unity 重新打包，在这里改。
  值里还可以写 `"profile"`：`auto`（缺省，按材质名猜）/ `default` / `skin` / `cloth` / `metal` / `glossy`，只在没有打包贴图时决定 `_Metallic` / `_Glossiness`（表见 `replace_model.md`「材质」）。
- `effect_textures`：`game`（缺省）/ `keep`。
- `normalize`（都可省略）：`shield_off` true（缺省）/ false；`pbr_defaults` true（缺省）/ false；`lighting` `vanilla`（英雄缺省）/ `keep`（武器 / 怪物缺省）；
  `light_probes` `off`（缺省）/ `keep`；`shading_normals` `auto`（缺省）/ `keep`。

**2. mod 自带 shader（注册类）**

- 声明：`model.json` 的包条目或顶层写 `"shaders": [{"name": "GFMod/<mod id>/<名字>", "file": "<含它的包>"}]`，`materials` 里引用这个名字。
  - 名字必须带本 mod 的前缀，且不得与游戏 shader 同名；
  - 重复注册、包不存在都会构建失败；
  - `client.json` 里记成 `{"mod": "<包路径>"}`。
- 构建：shader 源文件写进构建描述的 `shader_sources`（技能手的 `_build.json`，或身体规格的 `body.json`）。
  - 它不在替身目录里，所以不进被丢弃的替身包，Unity 把它当材质的依赖原样打进同一个包；
  - 构建日志：`shader <名字>: mod (kept in the bundle)`；
  - 工程的雾剥离改成了手动、全保留，`FOG_LINEAR` 的变体也会编进来。
- 匹配检查（硬性，`gfmod build` 读包，`gfmod_sdk/shaders.py`）：与 `modkit/docs/character_shader_interface.md` 的接口清单逐项比对，缺任何一项构建失败，并列出缺什么、影响哪个效果。检查项：
  - Unity 版本与游戏一致（2018.4.36f1），编了 Direct3D 11；
  - 有 `LightweightForward` pass，SubShader 的 `RenderPipeline` tag 写了就必须是 `LightweightPipeline`；
  - 角色特效会写的属性都在、类型一致；
  - 会开关的关键字都用 `multi_compile` 编进了包里；
  - 半透明、描边、透视改的渲染状态绑在同名属性上；
  - 缺 `OutLine` / `HideOutLine` / `ShadowCaster` / `DepthOnly` pass 只给提示。
- 加载器：
  - 材质上的 mod shader 原样保留，不换；只核对材质上确实是它（名字一致、显卡支持），否则记 `mod-shader-broken`；
  - shader 在别的包里时，先载那个包，再载预制体；
  - 游戏的 `MaterialCtrl` 按 shader 名精确相等收材质（白名单）。补丁 `ModShaderWhitelist.cs` 把注册的名字按角色 shader 那一支补进去：Awake 之后补收 `renderList` 里的这些材质，并补进武器手用的静态名单 `matnamelst`。没有注册时补丁什么都不做。
- 游戏的角色特效全部是改参数 / 关键字 / pass，没有"临时换 shader 再按名字换回"的效果，所以 mod shader 不会被换掉。
  例外是整材质替换：技能手覆盖材质（墨水）、Boss 护盾的第二个材质。替换期间英雄自己的材质不显示，结束后原样回来。
  受击轮廓闪光要另一个用 `M1/CharacterOverlayContour` 的材质，与主材质的 shader 无关。详见接口清单第 3 节。
- 示例：拳师拳套的发光材质 `pugilist_gauntlet` 用 `GFMod/example_brawler/GauntletPulse`（`examples/example_brawler/tools/shaders/GauntletPulse.shader`，原创）。
  - 它照抄角色 shader 的属性表，实现了边缘光、状态菲涅尔、流光、溶解、UV 动画、半透明、描边、透视；
  - 自发光在两档亮度之间脉动；
  - 手臂 `pugilist_fpp` 仍用游戏的 `M1/Character`，并接上了自发光贴图。

限制：

- 匹配检查只核对接口，不核对效果是否画对；
- mod shader 不能 include 渲染管线包（工程里没有，游戏的 LWRP 是改过的 4.x），只能用游戏管线设的全局量；
- 示例 shader 的特效表现是按参数意思写的近似，没有逐像素对照游戏 shader。

## 8. 第一人称技能手

下面是运行时模板格式的契约。任意源骨架已可通过 `gfmod build-model` 自动改绑成此格式（阶段 1，只离线通过）；TPP retarget 已可保留作者骨架（阶段 2，未实机），FPP retarget 已实现（阶段 3，加载器 0.5.0，未实机），状态与入口见 [custom_skeleton.md](custom_skeleton.md)。

- `HeroHandSkinCtrl.Init`（0x1817c76e0）：节点名 SID 201 → `hero_fpp_102_A_L/R`，205 或 0 → `hero_fpp_101_A_L/R`，其它 → `hero_fpp_<herodata.Career>_A_L/R`，在 HandModelFile 实例的**直接子节点**里 `Find`。
- 换武器时 `ChangeWeaponHand / ChangeHandSkin`（0x1817c6b00 / 0x1817c6710）把这两个 SMR 的网格与材质复制到武器自己的 `Home/hero_fpp_101_A_L/R` 上，骨骼**按名字**在武器 `Home/Bip001` 子树里找（找不到的骨被跳过，骨数组变短、与 bindposes 错位）；不改 rootBone / bounds。
  所以 `hero_fpp_<C>_A_L/R` 只放普通手套与细臂（会上到所有武器），骨名必须是武器骨架里有的；大拳套另起一个 SMR，只在技能手里，用 clip 的渲染器开关控制（形态内拳套开、普通右手关）。
- 层 8（Weapon，WeaponCam FOV 45、near 0.1 只渲染这一层）；手的大小只由 WeaponCam 决定。
- 武器动作（例 `1002` 的 5 个 clip）给约 80 根骨都打了位置与缩放曲线，值恒为模板骨长与 ±1：持枪时手臂骨的长度与缩放总是模板的。
  所以 `hero_fpp_<C>_A_L/R` 的渲染器节点与所蒙的骨在静止姿态的世界缩放必须是 1，技能手的动作里手臂骨（肩以下）只转不移不缩放；
  `gfmod build` 的离线核对两条都查（`herocheck._check_weapon_hand_scale` / `_check_clip_lengths`），违反时构建失败。
- Animator：状态机不靠参数，加载器 CrossFade 到状态名（`hand_anim` 步骤）；一次性状态在 controller 里按 exit time 回 `FormIdle`。
- 按住蓄力 / 瞄准的阶段：`@skill` 的 `show` 可写 `hold` 时间线（按下开始蓄力 / 瞄准时执行，技能对象还没建，只能用 `hand_anim` / `fov`）；按住时被取消执行 `cancel` 时间线，没写则技能手缺省复位。
- 再播同一个状态（手炮连发）从头播（`Animator.Play(状态, 0, 0)`），否则 `CrossFade(状态, 归一化时长, 0, 0)`。
- 收尾归 mod（`skill_from_scratch.md`「技能手的归属与收尾」）：技能正常结束时以作者的时间线为准；被打断 / 超时 / 离开战斗时执行 `show["halt"]`、按住取消时执行 `show["cancel"]`
  （写了哪怕是空列表，平台就不复位）；没写才缺省复位——只在这次施放 / 按住在技能手持有栈的栈顶时，回到下一个拥有者的状态，栈空回到形态待机（形态里）或缺省状态（形态外）
  （之后的施放接手了就跳过，`settle-skip`）。
  形态进出没写 `hand_anim` 时自动切到 `form_idle` / `default`；死亡 / 复活 / 换关回到缺省状态（不淡入）——这是平台唯一无条件的复位。
- 可选状态：`hand_anim` 写 `"optional": True` 的状态可以不在 `hand.states` 里（构建不查），客户端没有时跳过（`skip-missing`）；示例拳师砸地 `Dive` 节点的 `SlamDive`（`hero_animation.md` 1.5 节）。
- 诊断：`GFDIAG hand …`（每次换手 / 换武器，`leftSmr / rightSmr` 是否找到）、`GFDIAG hand-anim …`（bind / play … owner= / skip / skip-missing / inactive / adopt / settle-skip / close-by-mod）。

示例拳师的技能手（`examples/example_brawler/tools/README_arms.md`）：`hero_fpp_540_A_L/R` 是战术手套 + 细护臂（包围盒在原版 101 手臂以内），
`pugilist_gauntlet_R` 是右手大机械拳套（前臂护甲筒、手背装甲板、指节块、拳面炮口）；16 个状态全部打满 68 根骨，拳套与普通右手用渲染器开关切换；预制体里拳套默认关（与 `Hidden` 一致）。

## 9. 第三人称与展示模型

- 队友：`TeamModelFile` 整个就是队友的 gameTrans；本地：`Common/HeroNew` 下再实例化它作为子节点 `TPSModel`（`SetActive(false)`、关 Collider），技能切第三人称时显示。
- 代码按名字找的节点：`OC3rdPlayer.InitTransCom` 递归找 `Bip001 Prop1`（右手武器）、`Bip001 Prop2`、`Bip001 Head`、`Bip001`，`Find("HookRopeRoot")`，SMR 名以 `_Alpha` 结尾的进透明列表；
  `OC3rdMove.InitTransCom` 要 `CapsuleCollider`（读 height / radius）、`AnimCtrl`、`LookRoot`；`NewPlayerManager` 找 `TeamIcon`；`CenterPoint` 没有就用根。模板格式骨架用 Biped 命名；TPP retarget 的作者骨可任意命名，只需构建期生成这些挂点。
- 根：层 13、tag “Third person”（tag 序号 20022，打包时复制游戏的 TagManager）；`Animator` + `AnimCtrl`（Awake 里 `logWarnings = false`，缺参数不报警）+ `MaterialCtrl`；`AimIK` 可省（Start 里有才配置）。
- `ShowModelOnWarEnd` 取 `GalleryModelFile` 实例的 `GetChild(0)` 的 Animator 设 Trigger `Win` / `Lose`：`_Show` 必须是“根 → 子节点（Animator）”两层，没有子节点空引用。
- `CreateTeamHero3DModel` 要 `ModelFile`（`_Body`）根上有 `CapsuleCollider`；赛季主页取 `AniHeroRandomStateCtrl`（可省）。原版 `_Body` 的 controller 写死了 `action == 205`，要用自己的。
- 选人界面的槽位与镜头见第 12 节。
- 第三人称主武器握持 `ThirdPlayerWeaponMananger.SetThirdWeaponTran`（0x180f71c20）按 `HeroWeaponConfig[武器 SID]` 列表匹配 `heroID == 英雄 SID`；mod 英雄不命中，保留武器预制体的局部变换并挂到 Prop1。字符串键只用于双持 `DoubleWeaponConfig["{武器}_{英雄}_{left|right}"]`（0x180f71650）。因此自定义骨架的 Prop1 / Prop2 轴向必须按模板校准，不能简单照作者手骨轴；依据见 `research/custom_skeleton.md` §5.2。
- 示例的做法（`examples/example_brawler/tools/README_body.md`）：模板英雄 110 的 Biped 骨架与 controller 参数（31 个，`WeaponType` 缺省 1201、`IsAlive` 缺省 true）照抄；
  `GunPose` 层按 `WeaponType` 切手枪 / 步枪 / 近战三组 `MoveDirX/MoveDirY` 混合树，`All Override_Die` 层做倒地 / 濒死 / 爬 / 起身 / 救人；clip 从 110 转换（保留旋转，`Bip001` 位置按骨盆高度比放大）。
  已知：身体在根节点后方偏得比原版多（`Bip001` 水平位置也一起放大了），与胶囊 / 名字标记错开；没有开火后坐、换弹、跳跃与近战 / 弓 / 矛的攻击层；没有 `AimIK`、没有 `_Alpha` 第二渲染器。

## 10. 觉醒（`@awaken`）

局内拿金杯时三选一的英雄专属升级。逻辑层是 `PF_TYPE_TALENT` 的被动（`CTalent`），客户端是 `talentdata` 行。从零生成，不克隆原版觉醒。

```python
@hero(sid=540, ..., trees=[{"name": {...}, "desc": {...}}, {...}, {...}])     # 三棵树的名字 / 说明（herodata.TalentIconInfo 1–3）
VAL = {"knock": [10, 20, 35]}                                                       # 写在回调里的每级数值放在文件顶部的表里
@awaken(sid=18501, hero=540, max_level=3, weight=10, tree=1, name={...}, icon="assets/icons/awakens/18501.png",
        desc={"SimpleCN": "崩拳冲刺距离 {mul0}%，击退距离 +{knock}%"},
        desc_max={"SimpleCN": "冲刺贯穿路径上的所有敌人"})                          # 满级多出的效果（只给 max_level=3）
class MountainStep:
    mods = [{"skill": 9081, "param": "Dash.distance", "mul": [1.15, 1.3, 1.5]},     # 对本英雄 @skill / @resource 参数的修正
            {"skill": 9081, "param": "Dash.stop_on_hit", "add": [0, 0, -1]}]       # 布尔参数按 0 / 1 修正：3 级关掉
    attrs = [{"attr": "HPMax", "add": [100, 200, 300]}]                             # 英雄属性（随这一级生效、换级时换成新一级的值）
    vals = VAL                                                                      # 只给 desc / desc_max 的 {名字} 占位符用
    @classmethod
    def on_gain(cls, hero, level): ...                                              # 自由代码；对称的 on_lose(cls, hero, level)
# 技能回调里：gfmod.awaken_level(skill / hero / ctx.owner, sid) -> 0..max_level；满级效果写成 awaken_level(...) >= 3
# gfmod.mode_of(skill / hero / ctx.owner) -> 当前形态 id 或 None（被动里判断"在拳法形态里"）
```

**号段**：18500–19999（被动号段；原版 16794–20010 整段没有技能号；技能号在网络里 2 字节）。不与 `@skill` 共用 9001–9999——那段只留给玩家可施放的技能（客户端 `SKillID2SkillType` 只对它取禁止类型）。
SDK 的静态占用清单 `game_skill_sids.json` 来自 `g_PerformPath` + `p*.py`，已含原版觉醒号；运行时 / 加载器再查一遍。

**等级**：`max_level` 只能是 1 或 3。客户端选择面板（`pc_panel_talentchoose*`）每个选项只有 `Area_ItemLevel_1..3` 三个等级槽：第 4 级 `PCTalentChoose.SetInfo`（0x180c61ae0）空引用；2 级时等级动画按 3 级播。原版 320 行也只有这两种。

**逻辑层登记**（`_awaken.py`，依据见 `modkit/dev/build/awaken/logic/NOTES.md`）：
- 模块 `gfmods_gen.awaken.p<sid>`：`CPerform(CTalent)`，`m_Career` = 英雄的 Career、`m_MaxLevel`、`m_MaxUpgradeTimes = max_level - 1`（金杯排除满级与"全满"判定用 `GetMaxUpgradeLevel() = m_MaxUpgradeTimes + 1`，缺省 0 会让觉醒选一次就再也抽不到）、
  `m_TalentType` = 树（与客户端 `talentdata.Type` 一致）、`m_IsRareTalent 0`、`m_DieDisable 0`（三个基类没有缺省值，缺了 AttributeError）；每级一个 `m_EnableActionInfo / m_DisableActionInfo`（游戏每级一个生命周期：换级时先关旧级、改等级、再开新级）。
  登记进 `cl_perform.g_PerformModule`、`cl_perform.load.g_PerformPath`、`sys.modules`。
- 觉醒库 `cl_platformdata.pc.g_TalentLibrary[Career] = {觉醒: 权重}`（只读表整体重绑）：`CheckHasAllTalent`（"全满"判定）、按权重随机发觉醒、AI 队友、融合玩法的禁用检查都读它。
- 金杯抽取表：各玩法的觉醒小游戏数据类（`cl_wardata/w*/minigame.py` 的 4001–4004，14 个玩法 20 个类）的 `m_ChooseWeight[Career][树][觉醒]`。不逐类改：
  包一层基类 `cl_minigame.mg_talent.CRewardChooseTalentGame.OnInit`，在**实例**的 `m_ChooseWeight`（`InitMiniGame` 从类表深拷贝来的）里补上 mod 英雄的 Career。所有子类（升级 / 稀有 / 阶段 / 直给 / 交换）的 OnInit 都 super 到这里，且在生成候选之前；
  职业不在表里时原版直接返回空池（`mg_talent.py:66`）。两张表的觉醒集合一致（只有抽取表 -> 全满恒真、选一次被回收；只有库 -> 金杯永远空）。不登记 `g_CommonTalentLibrary`（融合玩法给别的英雄拿的通用觉醒）。
- 选中：`RewardTalent → m_TalentCon.AddTalent(sid, 当前 + 1)`；死亡不丢（`m_DieDisable 0`）；换关英雄对象不变，觉醒一直在；局内存档点对 mod 英雄本来就不写。
- 近期战绩（SC `warresultcon.DealLevelReport` 写长期存档的 `TL / TLS`）：`_savefilter` 去掉 mod 觉醒号（自己与队友）。

**参数修正（两层同一公式）**：值 = 基础值 × Π mul + Σ add，夹到该参数的合法范围，整数参数四舍六入五成双（`_skillspec.mod_totals / mod_value`；加载器 `AwakenMath.Totals / Value`；三处测试用同一组数）。
- 节点参数（`"节点名.参数"`，数值型的都行）：逻辑层在节点取值处（`_skill.node_values_of`：按蓄力插值之后）乘上；客户端在 `SkillRun.V` 里（只对自己放的技能，`SkillMath.ValueMine`）。
  布尔节点参数（`stop_on_hit`、`pitch`、`hover` 等）按 0 / 1 修正：类型 `bool`、范围 [0, 1]，值 = 声明值（真 1 / 假 0）× mul + add，夹到范围后 ≥ 0.5 为真
  （`_skillspec.mod_param_spec / mod_value`；客户端 `SkillRun.Flag` → `SkillMath.FlagMine`，只对自己放的技能；loader.tests 同一组数）。`{"param": "Dash.stop_on_hit", "add": [0, 0, -1]}` = 3 级关掉。
  枚举 / 字符串参数不能修正。
- `cooldown / charges`：落在逻辑层技能对象的属性上（`ColdTime / MaxCover`，`AttrChange(属性, "gfmod-awaken", 0, 差值)`，差值 = 修正后 − 声明值；换级 / 移除时重算），属性包与冷却包随之下发；
  客户端技能栏的格数与单格时长按同一公式改技能行（`AwakenMods.ApplyRows`）。`interval` 不开放：`UseInterval` 不在网络属性表里，改了以后下发属性时 KeyError（`cl_netattr.py:394`）。
- `charge_time / hold_move_scale / aim.<参数>`：只有客户端用，改技能行。
- `{"resource": id, "param": "gain"}`：资源获取速度（`_resource._gain` 里乘），只在逻辑层。
- 只影响拥有该觉醒的那个玩家：逻辑层按施放者算；客户端只对本地英雄的觉醒、只在自己放的技能上生效。

**客户端读等级，不另建同步通道**：游戏自己把觉醒等级发给所有玩家（`talentcon.AddTalent / Upgrade / Degrade → GS2CAddTalent{iHero, sid, 等级, 上限}`，换图 / 重连 `Refresh` 再发一次）→ `Talent.TalentManager.AddTalent`。
加载器读 `TalentManager.GetPlayerTalent(HeroCtrlMgr.HeroID, sid).BaseGrade`，在 `AddTalent / DelTalent / ClearAll` 之后与进局时重算（`AwakenState`）。

**客户端表**（`AwakenTables.cs`，依据见 `modkit/dev/build/awaken/client/NOTES.md`）：`talentdata` 补行（`GetData / GetNormalData / GetPressData` 每次重新反序列化，客户端没有按 Career 的索引）：
`ID, Name, IconID, Type = 树, Career = 英雄的 Career（不等时进"他职业觉醒"）, UpLevel = max_level - 1, TalentDescDic{级: {Level, Desc, UpCost 0, BriefDesc}}, Desc = 满级说明, Rare / PassiveMap / CommonTalent 0`。
图标 `icondata` 键 `9300000 + sid`（声明了 icon 时）；没有就用所在树的图标，再没有用原版 2025 的。选择面板、背包格子、结算页对缺行不判空：所有客户端都必须装同一份 mod（mod 指纹保证）。
`desc` 里的占位符由 SDK 按每级数值渲染：`{mulN}`（第 N 条修正的百分比变化，带符号）、`{addN}`、`{attr_addN}`、`{attr_pctN}`、`{attr_rawN}`、`{level}`；客户端文本本身没有占位符（TMP 富文本，可写 `<color>`）。
- `vals = {名字: 数 | [每级一个]}`（类体，SDK 读；运行时不用）：写在回调里、不经 `mods` 的数值（"击退 +10%""内置冷却 3 秒"）也放进文件顶部的表，`vals` 引用同一份，desc 里写 `{名字}`（按等级渲染成不带符号的数）。
  名字是小写字母开头的 `[a-z0-9_]`，不能与 `level` / `mulN` / `addN` / `attr_*` 重名。
- `desc_max={语言: 文本}`（只给 `max_level=3`）：满级多出的效果。SDK 把它（占位符按 3 级的数渲染）作为单独一行接在每一级说明后面：1、2 级是灰色的"满级（3 级解锁）：…"，3 级是金色的"满级：…"
  （繁中"滿級（3 級解鎖）"，其它语言 "Max level (unlocks at Lv 3): …"）。为什么每级都带：选择面板（`PCTalentChoose.SetInfo`）主文本显示目标等级的 `TalentDescDic[级].Desc`，
  下面三行等级槽显示各级的 `BriefDesc`；觉醒树 / 头像浮窗（`PCDescItemBase.ShowTalentItem`）显示行的 `Desc` = 满级那条（`dev/build/awaken/client/NOTES.md` §2.1、§2.5）——1、2 级就能看到满级多什么。
  加载器现在 `Desc` 与 `BriefDesc` 用同一条，所以三行等级槽也各带这一行（灰 / 金色）；要让等级槽只显示数值，需要 client.json 另给每级的短说明、`AwakenRow` 读它（`AwakenModel.cs`，未做）。
  效果本身在回调里按 `awaken_level(...) >= 3` 写。

**属性单位**（实机第一轮订正：写 `HPMax add 800` 实际只加面板 8 点）：`attrs` 的 `add` 与 `@hero(attrs=)` / `m_BaseAttr` 一样是**游戏内部单位**；`HPMax` / `ShieldMax` / `ArmorMax` 的内部单位是**面板数 ×100**
（逻辑层同步给客户端时 `TYPE_LONGD100` 发 `(v+99)//100`，`CL/cs_propdata.py:54/57/69`；原版天赋 2030"生命上限+20"写的是 `CommonChangeAttr('HPMax', 0, 2000)`，`talent/p2030.py:20`；
等级被动 6051"生命值增加30" = 3000、6057"护盾上限+20" = 2000）。所以面板 +30 生命写 `{"attr": "HPMax", "add": 3000}`；英雄基础 `HPMax 7500` = 面板 75。
`{attr_addN}` 按面板数显示（这三个属性是 add ÷ 100），`{attr_rawN}` 是写下的原数；SDK 对这三个属性不到面板 1 点（|add| < 100）的写法报错。
`pct` 是百分比，不涉及单位。效果函数（`fx.shield` / `fx.overshield` / `ctx.heal` / `ctx.damage`）的数值都是面板数。

**构建期校验**：hero 必须是本 mod 的英雄；每个英雄至少 3 个觉醒（金杯一次给 3 个，`mg_talent.py:137-141`）、每棵树最多 6 个（树面板的格子；多出的不显示）；修正项对照 `@skill / @resource`。

**觉醒树面板的格子**（`AwakenPanels.cs`）：选人界面"觉醒"、局内觉醒树、交换 / S4 禁用 / S4 重抽 / 大任务选择五个面板的 `ShowInfo` 是同一段：对树 1–3 取
`TalentData.GetTalentsByType(Career, 树)`，`j < 个数` 且 `j < 格子数` 时激活第 j 格并 `InitTalentView`。每棵树的格子在预制体里是 6 个（2 列 × 3 行），
原版每个英雄每棵树正好 6 个普通觉醒；面板**从不关掉多余的格子**。觉醒少于 6 个的树，剩下的格子保持预制体缺省（`selfTalentSid = 0`）或上一个英雄的觉醒；
悬停 sid 为 0 的格子时 `PCDescItemBase.SetSelfPos` 里 `GetTalentData(0)` 为空引用，说明浮窗已打开却没登记进 `PCCommonPopManager.Popwindow`，移开鼠标关不掉
（实机：拳师每棵树 4 个）。加载器在这几个 `ShowInfo` 之后关掉没被填的格子（原版英雄六格都填，不受影响；网格不排未激活的格子，少于 6 个时就是 2 列排满再换行），
并在 `ShowTalentInTree` 中途抛异常时关掉已打开的浮窗（异常照旧抛出，诊断 `GFDIAG awaken-panel pop-error`）。
所以每棵树 1–6 个都可以；多于 6 个构建期报错（格子只有 6 个，第 7 个起不显示）。

**示例拳师的 18 个觉醒**（`examples/example_brawler/logic/brawler.py`，数值都在文件顶部的 `AWK_VAL`；三类：A = 一级的新机制，权重 6；B = 三级、满级有质变（`desc_max`），权重 9；C = 三级纯数值，权重 10）：

| 树 | A | B | C |
|---|---|---|---|
| 1 拳劲 | 18513 借力打力（崩拳打飞的敌人撞人：50% 伤害 + 晕 0.6 秒，撞墙伤害 +100%；`fx.knockback(hit_others=)`）、18514 回身拳（崩拳击杀重置冷却，内置 3 秒；`fx.refund_charge`） | 18501 崩山步（冲刺 +15/30/50%、击退 +10/20/35%；满级贯穿：`Dash.stop_on_hit` 3 级 -1）、18515 连环劲（命中受控敌人：其余主要技能冷却 -0.4/0.7/1.0 秒；满级刷新冲天拳，内置 6 秒） | 18502 一息蓄劲（蓄满时间 -15/30/45%）、18504 裂地（砸地范围 +10/20/30%、眩晕 +0.3/0.6/0.9 秒） |
| 2 炮火 | 18516 引爆（手炮打受控敌人：3.5 米内其他敌人吃一发全中的 25%，按爆炸结算，每段控制一次）、18517 余弹回填（手炮击杀返还 1 发，内置 3 秒；主要技能命中推进手炮恢复 15%） | 18505 扩容弹仓（充能 +1/2/3；满级打空时下一发恢复减半）、18518 枪炮同源（伤害系数 +15/30/45%、元素异常累积 +20/40/60%；满级 25% 不耗充能） | 18506 速装（每发恢复 -10/20/30%）、18507 密集弹幕（弹丸 +2/4/6、散布 -10/20/30%） |
| 3 怒意 | 18519 金钟罩（有硬气功护盾时受伤 -20%；到期没打掉的一半转拳意，每次最多 15）、18511 余烬（拳意满、没有硬气功护盾时自动补 40 点 / 4 秒） | 18520 铁布衫（硬气功护盾 +5/10/15 点、+1/2/3 秒；满级被打光时冲击波 6 米 400 点 + 震退，内置 4 秒）、18509 怒火中烧（拳意获取 +25/50/80%；满级放出终结技后保留 30 点） | 18510 天崩（终结技范围 +15/30/45%、伤害 +20/40/60%、悬停 +1/1.5/2 秒）、18512 满溢（拳意满时技能伤害 +10/20/30%） |

停用的号：18503（升龙余韵，"挑中浮空敌人返还冷却"并进连环劲）、18508（铁拳护体，"技能命中回护盾"与硬气功 / 铁布衫重复）。图标 `assets/icons/awakens/<号>.png` 由 `tools/make_awaken_icons.py` 生成。
离线测试：`runtime/tests/test_example_brawler_awakens.py`（每个觉醒每一级）、`sdk/tests/test_awaken.py::test_example_brawler_awakens`（每级说明的渲染、三类的分布、图标）。

## 11. 英雄等级被动（`@grade`）

```python
@grade(sid=18521, hero=540, level=1, name={...}, desc={"SimpleCN": "生命上限 {attr_add0}"})
class Sturdy:
    attrs = [{"attr": "HPMax", "add": 800}]        # 也可写 mods / on_gain / on_lose，同 @awaken（只有一级）
```

- 逻辑层：模块 `gfmods_gen.grade.p<sid>`（`CPerform(CHeroGradePassive)`）；英雄数据类 `m_InitGrade 0`、`m_MaxGrade` = 最高声明级、`m_GradeInfo{级: {'Perform', 'Cost': 0, 'NeedPlayerGrade': 0}}`。
  `CBaseHero.AddHeroGradePerform` 按 `range(m_InitGrade, m_Grade + 1)` 逐级加（所以 `m_InitGrade` 必须是 0）；`_hero._init_hero` 把传入的英雄等级换成 `m_MaxGrade`（mod 英雄始终满级，不靠存档里的等级）。
  局外 home 容器按满级加入（`_add_default_hero` 的 `HG = m_MaxGrade`），不写存档、升级入口拒绝（已满）。真正的局外升级与存档属于以后的"存档"专题。
- 客户端：等级来自 home 的英雄等级（`GS2CHeroInfo → CharaterData.OwnHeroSIDDict[sid].grade`）= 满级；等级面板（`PCCharaterLevelPanel_Logic.RefreshLevelInfo`）每级显示 `herogradepfdata(HeroGradepfID).Desc`、
  满级时（`HeroGradeInfo.Count == 等级`）五行都点亮、升级按钮隐藏。`LevelNeed 1`：满级后"需要等级"标记按玩家等级判断。
- 等级被动的 `mods` 在两层都按"英雄等级 ≥ 该级"生效（客户端：本局英雄是这个从零英雄时全部生效）。
- 选人界面下方五格 / 背包天赋页：每条 `@grade` 也是一行 sublimedata（英雄专属升华那一格，点亮），见第 12 节。

## 12. 选人界面的 3D 模型（`SelectSlot.cs`）

选人界面不是单独的场景，就是主界面的酒馆（`home.unity`）：所有英雄同时坐在 `HeroAndCM/CharaterHeroModel_3D/<sid>` 槽位上（8 张大桌，每桌 2 人），选中某个英雄只是把镜头飞到 `CM_NewRoot` 下的 `Hero<sid>` 目标点
（`TimeLineManager.PlayToTarget → SmoothCameraMovement.SetTarget`，与 Timeline 无关；名字表是 `CM_NewRoot` 上的 `UGUILink`）。新 SID 缺两样：槽位（`InitHeroList` 只在 `<sid>` 子节点存在且为空时实例化 `{HandModelFile}_Selecthome`）与镜头目标（找不到时什么都不做）。
- 槽位：`PCCharaterPanel_Logic.InitHeroList` 前建 `<sid>`，放在空着的 T6 桌（原版 222 / 223 预留、当前没有英雄）上照搬 T3 桌 221 的座位：脚点 (12.455, 2.01, 9.533)、朝向 yaw 99.2°、缩放 1（真人比例，与主界面 `_Show_Home` 一致；原版是 0.5–1 m 的 Q 版）。
  多个从零英雄共用这个座位，`CharaterData.SetCurSelectHeroSID` 之后只显示选中的那个。
- 镜头：`SmoothCameraMovement.SetTarget("Hero<sid>")` 前若名字表里没有，从 `Hero221` 克隆、放到 (14.893, 2.903, 9.139) / yaw 278°，`SmoothCameraData` 的字段引用逐个照抄（`exitAniName` 丢了的话离开选人时选人模型不会被关掉），登记进 `UGUILink.links` 并 `ReBuildLinkMap()`。
- 都是场景节点的子节点，随场景销毁；每次先查再建，进出选人多次不会重复。
- `_Selecthome` 预制体的根必须是单位变换、脚底在原点、脸朝 +Z（槽位负责摆放；原版的根偏移是和各英雄自己的 clip 配套的）。`herocheck_body` 在构建时核对。
- 官方以后发布 222 / 223 时要换座位（槽位按我们自己的 SID 建，不会冲突，但会和新英雄坐在同一处）。

### 选人界面的信息区（`SelectInfo.cs`）

`SelectCallBack → SelectHero(sid)`：…`SetHeroInfo(sid)` → `CurSelectHeroSID = sid` → `SetElementalLay` → 名字。`SetHeroInfo` 里任何一步抛异常，后面的都不做，界面停在上一个英雄（实机：选 540 显示苍玦的名字和下方五格）。
- 技能数量：`SetHeroInfo` 对 Q 位调 `SetSkillDesc(Q, MaxCnt)`（0x180c948a0；背包技能页 `PC_SkillInfo_Logic.SetSkillDesc` 0x180ab3e60 逐行相同），这一支取
  `ItemData.GetItemData(CommonProp[0].BulletType).MaxCnt`——原版 Q 位是投掷物，`BulletType` = 弹药物品（throwdata 里都是 4508）；@skill 的行 `BulletType = 0`，取到 null 空引用（实机每次选中都在这里 NRE）。
  @skill 没有弹药物品：我们补的行在 MaxCnt 这一支数量 = 充能格数（`charges`，即 MaxCover）、名字 = 行的 Name，其余（冷却那一支、游戏自己的行）照旧。
- 名字：左上角是一张书法字图（`lay_HeroInfo/img_heroname` 的 `Image.sprite`），由 `lay_HeroInfo` 的 Animator（控制器 `Hero_BaseInfo`）按 `type == 英雄号` 从 AnyState 切换，
  没有对应状态的英雄号停在上一个英雄的字图上；`heroTranslateNameTxt` 只在非中文时显示名字。从零英雄：关掉字图的 `Image`（Animator 只写 sprite），
  在它预留的子节点 `text_name`（缺省隐藏的 TMP，游戏代码没有用到）显示 herodata 的名字，翻译名置空；选回原版英雄时恢复。技能区的 Animator（`lay_mainpage`，`character_heroskill_tip`）对 `type > 223` 本来就切到 normal。
- 下方五格是英雄专属升华（不是等级面板）：`SetLevelAni` 按 `SublimeData.GetHeroSublimeData(英雄号)`（整张 sublimedata 里 `ID == 英雄号` 的行）逐行画，键的个位 = 第几格，
  图标 `icondata(IconID)`，点亮 = `SublimeManager.GetSublime(键).CurLevel > 0`，悬停 = `ShowLevelTips(键)` 的 Name / Desc，点未拥有的格子打开成长面板。原版新英雄的等级被动与这五格一级对一格（`herogradepfdata.SublimeID`：6936–6940 ↔ 6801–6805）。
  从零英雄每条 `@grade` 补一行 sublimedata（键 `9000000 + sid × 10 + 级`，`ID = sid`、`ItemType 5`、一级、依赖上一级、`AddAttr` 空——属性由逻辑层的 @grade 加），
  `GetSublime / HasSublime` 对这些键交出"已拥有 1 级"（满级生效）：五格点亮、悬停显示等级被动、点击不打开成长面板；背包天赋页（`PC_SkillInfo_Logic.InitTalentInfo`）、成长面板同一套。
  没声明的等级没有行，那一格隐藏（选回原版英雄时恢复）。`@grade` 没有自己的图标参数：图标用英雄第 1 棵觉醒树的图（`model.json` 的 talent 图），再退到原版觉醒图标 2025。
- 技能视频：`VideoPath` 为空时 `GetVideoClip` 直接返回 null（不加载、不记缺失），`PrepareVideo(null)` 什么都不做，视频区停止并释放画面（原版也有空路径的行，如 1420 冲拳）。
- 诊断：`GFDIAG hero-scratch select-info ok / exception=…`（选中从零英雄后 `SetHeroInfo` 是否走完，不吞异常）、`… skill-count-… / select-name / sublimedata / level-slots-error / sublime-own-error`。

## 13. 诊断关键字（ASCII，可 grep）

`GFDIAG hero-scratch-register / hero-scratch-init / hero-scratch-guard`（运行时 `runtime.log`）；
`GFDIAG hero-scratch war-begin / herodata / modeldata / herogradepfdata / sublimedata / icondata / talentdata-… / res-… / shader-load / shader-missing / shader-bundle-not-loaded / shader-asset-missing / mod-shader-broken / matctrl-mod / matctrl-names / gate-… / hud-e / hud-q / slots-… / guard-error-… / SetHeroCtrl-exception / select-slot-… / select-info / select-name / skill-count-…`、`GFDIAG res-preload / res-pool`、`GFDIAG hand`、`GFDIAG hand-anim`、`GFDIAG awaken levels […] mods …`（客户端 `LogOutput.log`）；
`GFDIAG awaken register / register-grade / choose-weights / gain / attr / enable-error / logic-error`（运行时 `runtime.log`）；`GFDIAG awaken-panel …`（客户端，觉醒树面板的格子与浮窗）。
自检脚本（`modkit/skills/gfmod-hero/scripts/`）：`gfmod run modkit/skills/gfmod-hero/scripts/check_scratch_hero.py`（逻辑层登记是否齐全、本地英雄的技能表与形态 / 资源状态）；
`check_awakens.py`（觉醒库、各玩法金杯、等级被动、已获得的觉醒与各技能参数的基础值 / 修正后的值，含布尔参数；硬气功临时护盾的剩余与内置冷却）；`grant_awaken.py -- <觉醒号> level=<级>`（直接给当前英雄某个觉醒 N 级，文件头列了拳师 18 个觉醒的号）。

## 14. 未实机验证的点

- 结算 / 主界面对从零构造的行的实际表现（等级面板在 `m_MaxGrade = 0` 时的显示、空觉醒面板）；选人信息区：`text_name` 的字号 / 位置是否合适、成长面板打开从零英雄时的显示。
- 纯 mod 路径：`ObjectPoolManager` 的池对 mod 预制体的复用与回收、异步入口的调用方是否接受同步返回的实例；放进 `gameObjectPool` 的预制体被 `CreateObjectAsyncRight` 的调用方实例化是否正常。
- 输入位作用域里惰性对象的实际行为（基类虚方法的返回值来自反编译，没有逐个跑过）。
- `PlayerUnitSkillInfo`（+0xA0）其余 18 处读取。
- 技能手 SMR 超出原版包围盒时被剔除（武器 SMR 不更新 bounds）。
- shader：
  - 按表从游戏已载入的 shader 包取（`Resources.FindObjectsOfTypeAll` 找 `data468`）在实机上的时机：启动时是异步载入，主界面第一次要用时包是否已载完。
  - mod 自带 shader 在游戏 LWRP 下的实际画面：光照、雾、描边宽度、半透明。
  - `MaterialCtrl` 白名单补丁收进来的材质吃状态 / 护盾 / 隐身效果的表现。
- 第三人称握持偏差。
- 选人界面：座位与镜头的取景只做了离线几何计算；直接赋 `SmoothCameraData` 的 Odin 字段引用在实机上的行为；选人界面的 UIName 是不是 `Hero`（推断）。
- 觉醒：交换 / 降级换升级 / 融合等玩法对 mod 觉醒的处理（`on_lose` 与属性重算挂在每级的 Disable 上）；选择面板 `herotype` 动画参数对新英雄号停在缺省状态（纯视觉）。
- 等级面板在 `HeroGradeInfo` 满级时的显示；`@grade` 的属性在 InitHero 时加上是否与原版顺序一致。
