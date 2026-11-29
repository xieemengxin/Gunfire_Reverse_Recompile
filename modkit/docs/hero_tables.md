# 英雄：SID 区间、要写的表、Career 使用点、客户端限制与存档

来源：对 `decompiled_data1_full/clientlogic`（下称 CL）、`decompiled_data3_full/scriptclient`（下称 SC）与客户端二进制（`modkit/dev/client_calls.py`）的阅读，2026-11-28。
文中"未验证"的都是没进过游戏的假设，汇总在最后一节。

## 适用范围与已知限制（先读）

`@hero(base=…)` 是“**与 base 同构的变体英雄**”：模型、职业（Career）、技能结构、专属机制都沿用 base，可以改数值（`m_BaseAttr` 等）、换开局武器、换技能位上的技能（数值派生）、起新名字。**只承诺这一类**。

不保证（实机已经遇到、或按设计必然遇到）：
- **带变身 / 姿态的英雄**（苍玦 220 等）：客户端的变身（`ASFormShift`、`HulkNormalForm.IsCanShiftForm`、第三人称相机、姿态内四个技能位的输入类）按英雄号 / 技能号写死，派生后即使别名了大部分入口，E 位变身仍未在游戏里跑通（见下“E 位不能变身”）。
- **客户端按英雄号 / 技能号写死的逻辑**：手部节点名（201 / 205 特例）、音效组（`OCHero220Sound`）、`IsLion / IsOwl`、`PFHero.InitHeroCom` 的按英雄号建组件、技能位输入类的状态表等。已经覆盖的见“别名层”清单，其余靠创建期编号别名（SidScope）兜住读取；覆盖不到的会表现为缺手 / 缺音效 / 技能放不出。
- 逻辑层写死的按英雄号比较靠 `m_SID = base` 自然等同；按技能号写死的靠技能别名层（19 个入口），不经这些入口的比较不覆盖。
- 自己的 Career、自己的模型与第一人称技能手：用无 base 的形态（`@hero` 不写 base），见 `hero_from_scratch.md`。专属觉醒仍不支持。

## 模型：新英雄是 base 英雄的变体

- 登记层：新英雄有自己的 SID（进全部英雄注册表、可选、可出战），数据类 `cl_hero.pc.h<SID>.CHeroData` 继承 base 的，类体里写的数值、技能槽、开局武器覆盖在上面。
  `Shape` / `Career` 沿用 base（声明里写 `m_Shape` / `m_Career` / `m_SID` 直接报错）。
- 战斗层：局内英雄对象的 `m_SID` 仍是 base 的 SID（`_hero._init_hero` 包 `CBaseHero.InitHero`，读数据时临时换进 mod 的数据类），对象上另记 `m_ModHero`。
  原因：游戏里按英雄 SID 写死的专属机制极多，逐处同步不现实且必漏——
  `g_CustomCon[self.m_SID]`（`CL/cl_hero/__init__.py:241,284,470,538`）、`oAttack.m_SID != LION_HERO`（`CL/cl_evact/__init__.py:10299,10335`，另有 GAMBLER/EXECUTOR/INKMASTER/GARDENER/NONA/MUSIC/FLY/WUKONG 共约 170 处，
  `grep -rnE "(DUAL|LIGHTNING|FLAME|GAMBLER|NONA|EXECUTOR|INKMASTER|GARDENER|WUKONG|LION|FLY|MUSIC)_HERO" CL`）、
  `GetHero2HeroCareer()[m_SID]` / `GetHero2HeroThrow()[m_SID]`（`CL/cl_action/__init__.py:978,1003,1016,1044`、`cl_evcon/__init__.py:3026`、`cl_perform/bulletchange/action.py:525` 等，缺键直接 KeyError）、
  `m_WarData.GetHeroData(m_SID)`（`cl_hero/__init__.py:112`）。沿用 base 的 SID，这些自然与 base 一致（与 `modkit/docs/monster_tables.md` 的"沿用 DataSID"同一思路）。
- **对外可见的身份是 mod 自己的编号 501**：发给客户端的属性包里的 SID（`_hero._prop_value` 包 `cl_netattr.GetPropValue`，`HERO_PROP_INIT` 含 `'SID'`，`CL/cs_propdata.py:169`）、客户端表行（`herodata / herorelevancedata / heroaudiodata`）、战报、存档过滤都是 501；
  逻辑层内部的 `m_SID` 仍是 base（写死比较用）。依据（用户的设计要求：新英雄所有内容自己注册，不在局内冒充 base）。
  **历史**：第一版发 501、第二版发 220 + 局内临时把 220 的 herodata 行换成 501 的，两次实机现象相同（按 E 后卡住、水平转不动、`CameraCtrlByCurve.Update` 每帧 NRE）——
  说明根因不在英雄 SID，而在 E 键触发了派生技能 9060（见下"E 位保护"）。行替换方案（`GetHeroData` Postfix）已撤掉。

## SID 区间：500–999

- 逻辑层英雄 SID 在网络里是 2 字节（`SC/duonet/dn_container_net.py:108-112` `DN_GS2CSetCurHero` 的 `PacketAddI(iCurHero, 2)`；`GS2CSingelHeroInfo` 同），有无符号未确认，所以不超过 32767。
- 官方英雄 201–223（`CL/cl_hero/pc/__init__.py` `g_Hero`）；`cl_hero.pc.h%3d`（`CL/cl_hero/__init__.py:1971`）对 3 位 SID 的模块名恰为 `h501`，与官方同形。
- 与武器区间（1001–1999，客户端 `IsWeapon`）、技能（9000–9999）、怪物（40010–49999）互不重叠。
- 三处校验：SDK `HERO_SID_RANGE`、运行时 `_hero.SID_MIN/MAX`、加载器 `ModScanner.HeroSidMin/Max`；运行时另查"不能是游戏已有的英雄"（`g_Hero`）、`base` 必须是游戏英雄（不能是 mod 英雄）、声明间 SID 不重复（`_registry.declare`）。

## 逻辑层要写的表（`cl_hero.pc`；`cl_platformdata.IsRunPCData()` 为假时是 `cl_hero.mobile`）

| 表 | 写法 | 依据 |
|---|---|---|
| `g_Hero` | `[sid]=1` | 可加载：`NewCtrlHero`（`cl_hero/__init__.py:1956`）、`GetHeroData`（`:1967`）、SC `herocon.LoadItem`（`:155`）、`SetHero`（`:256`）都查它 |
| `g_PutHero` | `[sid]=1` | `cl_putdata.g_PutInfo[PUT_HERO]`；`GetPutState` 要求在其中 |
| `g_InternalPutHero` | 加入 | `g_InterTestInfo[PUT_HERO]`；非 stable 包用 |
| `g_FormalPutHero` | `[sid]=1` | `cl_putdata.GetPutState`（`CL/cl_putdata.py:54`）：stable 包里 `PUT_HERO` 且不在 `GetFormalPutHero()` 的一律返回 0——漏了它 stable 包里 mod 英雄不可选 |
| `g_Hero2HeroCareer` | 复制 base 的（换掉的 Career 槽技能同步） | 全部生涯技能列表，见下 |
| `g_Hero2HeroThrow` | 同上（Throw 槽） | 全部投掷技能列表 |
| `g_Hero2SpecialCareer` | base 有则复制 | `CL/cl_evcon/__init__.py:397` |
| `g_HeroCareer2Hero` | 在 base 的 Career 下加入 | 仅 `GetBenedictionPut`（`CL/cl_platformdata/pc/__init__.py:1794`）用，且 import 时已算完；登记是为了一致 |
| `g_DefaultHero` | **不动** | 同时被 SC `illustration.py:272` 用，加进去会让图鉴存档里出现 mod 英雄键；改用下面"英雄容器" |
| `cl_putdata.g_PutInfo / g_InterTestInfo [PUT_HERO]` | 重绑到新的 `g_PutHero / g_InternalPutHero` 对象 | `cl_putdata` 在 import 时就抓了表对象（`:33,38`），不重绑看不到新行 |
| `cl_putdata.Init()` | 收尾时调用一次 | 重建 `g_AllPutHero`、`g_Different` |
| `sys.modules['cl_hero.pc.h<sid>']` + `cl_hero.g_HeroMoudleObj` 缓存清理 | 新数据类模块 | `GetHeroData` 靠 `importlib.import_module` 取模块再实例化并缓存 |

**为什么 base 的两张"全部技能"表也要补**：局内英雄的 `m_SID` 是 base 的，遗物 / 天赋"全部投掷 / 生涯技能 +x%"（`CommonChangeThrowPerformAttr`、`BulletChangeThrowInfiniteFire`、`ModifyPerformColdTime(dHero2AllCareer[m_SID])` 等）取 `dTable[base SID]`。
mod 换了 Career / Throw 槽的技能后，新技能 SID 要补进 base 的那一项才吃得到加成；这些循环遇到英雄没有的技能都是跳过（`GetPerform` 为 None），所以对 base 英雄本身无影响（唯一的 `return None` 提前结束出现在 `CommonSetThrowPerformAttr`，新技能追加在列表末尾，不挡住原有项）。

### DLC 与解锁

- DLC 归属在 `cl_dlcdata.py:75-87,215`（`g_PCDlc2Reward` → `GetHero2Dlc()`，按**英雄 SID**登记）。SC `herocon.CheckDlc`（`:290`）对不在映射里的英雄直接返回 1，`ValidUseHero`、`GetHeroNum`、`putmgr.ChangePayPutInfo`（`SC/putmgr/__init__.py:48`）同样只认映射里的 SID。
  mod 英雄不进映射，所以**以 DLC 英雄（如 220，DLC 2031）为 base 也不受 DLC 锁限制**，base 自己的 DLC 状态不受影响。
- 英雄归属判定 `herocon.SetHero`（`:256`）要求英雄在容器里。mod 英雄靠包 `CHeroContainer.AddDefaultHero`（登录与读档的 `OnLoad` 都调它，`:98,128`；新建存档 `player.py:495` 也调）每次加入，满级（`{'HG': m_MaxGrade}`）。
- 客户端 `herodata` 的 `DefaultLock / Showable / CanGold / CanGSCashUnlock` 沿用 base 行（`Showable==1` 才进"可用英雄列表"：`HeroData$$UpdateAvaibleData`，`cmp [rax+0x7c], 1`——偏移对应哪个字段未确认，按"克隆 base 行，base 能显示它就能显示"处理）。
  选人界面的拥有状态来自逻辑层发的英雄列表（`GS2CHeroInfo` → `CharaterData.ServerInfo / IsLock`），mod 英雄登录时已在容器里并通过 `ValidUseHero`。

## Career 的全部使用点（沿用 base 的 Career，下列自动继承）

Career 号（如 118）与英雄 SID（220）、模型号 Shape（1018）是三套编号。

- 逻辑层：`CBaseHeroData.m_Career` → `oHero.m_Career`（`CL/cl_hero/__init__.py:114`）；`suitelement.OnCreateHero` 用 `GetHeroData(iHeroSID).m_Career` 过滤套装（`CL/cl_warmgr/suitelement.py:219-230`，`clsSuit.m_Career`）；
  `GetBenedictionPut`（`cl_platformdata/pc/__init__.py:1794`）按 `g_BenedictionCareer` + `Career2Hero` 判祝福是否投放；SC `herocon.CHero.InitHero`（`m_Career`）与 `GetHeroInfo` 的 `Career`。
- 客户端表：`herodata.Career`；`talentdata.Career`（320 行）、`benedictiondata.UseHero`（值是 Career，如 116）、`careerpfdata`（`CareerPerformSubType` 等）；
  `HeroData$$GetHeroDataByCareer / GetHeroSIDByCareer` 遍历 `herodata` 取**第一个** Career 相同的行（枚举顺序 = 插入顺序，base 先于 mod 行，**未验证**）。
- 觉醒 / 祝福：按 Career 归属，所以克隆英雄默认全部继承。升华 / 成长树**不是**按 Career，而是按英雄 SID（SC `container/sublimationcon.py` 的 `m_LimitHero`；
  客户端 `SublimeData.GetHeroSublimeData(heroSID)`），克隆英雄的号是自己的，所以没有升华节点。
  自己的 Career 与专属觉醒见 `hero_from_scratch.md`「觉醒」（无 base 的英雄 + `@awaken`）。

## 技能

- 登记差别（英雄技能 vs 武器技能）：**没有实质差别**。英雄技能是 `cl_platformdata.pc.careerpf` / `throw` 目录的 `p<SID>.py`（`pc.g_PerformPath[1331]='careerpf'`，`cl_platformdata/pc/__init__.py:2090-2097`），
  `cl_perform.GetPerformModule`（`CL/cl_perform/__init__.py:36-54`）对三类目录一视同仁，节点类同样是 `CBaseCartoon` 子类、`CPerform` 同样有 `m_ActionInfo / m_BaseAttrData`。
  所以 **`@attack` 直接支持以英雄技能为 base**，不新增 `@skill`：`@attack(sid=9060, base=1331)`（运行时 `test_attack_with_hero_skill_base`）。
- 冷却 / 数值字段：`m_BaseAttrData`（`ColdTime / Att / Radius / ...`）与英雄技能的 `m_BaseArgData`（如 1330 的 `L3Mul`、1336 的 `H2AttMultiple`）都是 CPerform 的 dict 类属性，类体里写的与 base 递归合并。
  客户端显示的数值来自 `careerpfdata` / `throwdata` 的行（`CommonProp.CoolingTime / Radius / Atk`），派生技能克隆 base 行（**不会随逻辑层数值变**，UI 数字是 base 的）。
- SID：沿用 `@attack` 的 9000–9999（逻辑层没有按 perform SID 范围的判断，`grep` 无命中；`GetPerformModule` 先查 `g_PerformModule`）。
- 客户端：`CSkillLoad` 的几张委托字典是按技能 SID 的（`ClientSkills.Alias`），英雄技能同样适用——**前提是英雄技能的委托也登记在这几张字典里（未验证）**，不在则加载器日志 "base 尚未就绪" 并持续重试。
  `careerpfdata` / `throwdata` 与 `attackdata` 是同一种行类型（`DataHelper.attackdataclass`），加载器新增对这两张表的补行（`ClientTables.InjectAttackData`）。
- 技能槽：`@hero(skills={"Reload": 9060, ...})` 覆盖 base 的 `m_HeroPerform[槽]`，并把 `m_PerformList` 里的旧技能换成新的（新技能已在表里就只去掉旧的）；槽名必须是 base 已有的键（苍玦：`Career / Throw / Left / Right / Space / Reload / ''`）。
  客户端 `herodata.Skill` 同步改，因为客户端按它把按键对应到技能（**未验证**客户端是否另有写死的键位表）。
- 节点方法里要用同一技能的另一个节点类（如蓄力命中节点要启动伤害节点）：`gfmod.node(cls, 6)`，经克隆出的模块按节点号查（作者模块里没有 `CCartoon6` 这个全局名）。

## 开局武器（顶替"熔炉"）

- 熔炉 = 武器 1202，`m_Type = EQUIP_TYPE_FUNDAMENTALWEAPON`（`CL/cl_platformdata/pc/weapon/i1202.py`）。发放：`CBaseHero.InitHero` → `GiveInitWeapon`（`cl_hero/__init__.py:1332`）→ `GetInitWeaponSID()` → 数据类的 `m_InitWeapon`。
- 全部"基础武器"行为都**按类型**而不是按 SID 1202：`weapondata.Create` 按 `m_Type` 选 `CFundamentalWeapon`（`weapondata.py:60-65`）；`IsInitWeapon()` 是 `m_Type == FUNDAMENTALWEAPON`（`cl_item/weapon.py:280`），
  无限备弹（`combullet.py:244-261`、`attack.py:181`、`fillbullet.py:29`）、`CFundamentalWeapon.ValidDrop() == 0`（禁止掉落）、`ValidBeReplaced() == 0`、`m_GradeFormula = FUNDAMENTALWEAPON_GRADEFORMULA`（等级公式；`Func837` 只统计主武器，不含它）、装备位 3（`itemcon.py:444`）都随类型。
  `m_bCanSell = 0` 随 base 继承，所以不进商店。
- 因此 `@weapon(sid=1950, base=1202)` 继承类型即完整：`apply_weapon` 本来就按 `m_Type` 写 `g_WeaponTypeBySID` / `g_WeaponSIDByType[基础武器]`，无需改。它也进 `g_WeaponUnlock / g_WeaponPut`（1202 本身就在里面），不进掉落（`ValidDrop`）。
- 例外：武器强化类 perform 用**SID 元组**排除熔炉（`cl_perform/weaponenhance/p13801…13808.py` 的 `m_ExcludeList`，含 1202）；mod 的基础武器不在排除表里，这些强化可能作用到它。"熔炉位带铭刻 / 工匠 / 蚀刻"是后续任务，届时一并处理。
- `@hero(start_weapon=...)` 校验：武器存在且类型含 `EQUIP_TYPE_FUNDAMENTALWEAPON`（SDK 另校验在 1001–1999，客户端 `IsWeapon`）。客户端 `herodata.StartGun` 同步改。

## 别名层：mod 编号 -> base 编号（两层所有写死点的分类）

原则：新英雄与它的技能在逻辑层和客户端都是**自己的编号**（表行、网络包、存档过滤）；游戏里"按编号写死"的比较 / 查表统一经两张别名表（英雄、技能）处理，不为某个 SID 写特例。

### 逻辑层
| 类别 | 数量（依据） | 处理 |
|---|---|---|
| 按英雄 SID 的比较：`m_SID == LION_HERO` 等 | 约 170 行（`grep -rnE "(DUAL\|LIGHTNING\|FLAME\|GAMBLER\|NONA\|EXECUTOR\|INKMASTER\|GARDENER\|WUKONG\|LION\|FLY\|MUSIC)_HERO" CL`，不含 mobile） | 局内英雄对象 `m_SID` = base（`_init_hero`），全部自然等同 base；对外身份用 `m_ModHero` |
| 按英雄 SID 的表：`g_CustomCon`、`GetHero2HeroCareer/Throw()[m_SID]`、`m_WarData.GetHeroData(m_SID)` 等 | 同上，缺键直接 KeyError | 同上（`m_SID` = base）；mod SID 另登记完整的行 |
| 按**技能 SID** 的写死：`CommonHeroSwitchPerform(..,'Career',1329/1334)`、`CheckInPointPerform({1336,1330,1331,1332,1337,1310,1435})`、`CheckFromPointPerform(..,1435)`、`CommonSetPerformForceAttr(..,1336/1330,..)`、`GetAttackerPerformAttr(skill, 1330, 'Att')` 等 | 苍玦相关技能 SID（1329–1337、1434、1435、1439）在状态 / 被动 / 天赋 / 遗物 / 节点里的字面量调用约 130 处（扫描：`CommonChangePerformAttr` 209\*、`CheckFromPointPerform` 93\*、`CheckInPointPerform` 35、`CommonSetPerformArgs` 25\*、`CommonSubPointPerformColdTime` 18\*…，带 \* 的含 1310 冲刺等通用技能，实际与拳师相关的是其中一部分） | **技能别名层**（`_hero.SKILL_ARG_ENTRIES`）：对 19 个公共入口函数包一层，参数里的 base 技能 SID（int 或 dict 的键）换成该英雄自己的派生技能；英雄从第 1 个参数取（或 `oSkill.GetAttack()`）。覆盖这些入口的全部调用点 |
| 技能别名表的来源 | `@hero(skills=…, replace=…)` 里 base 技能 -> 自己的技能 | `decl['skill_map']`；未被替换的技能不变（如通用的 1310） |

覆盖不到的逻辑层写死点：不经上述 19 个入口的比较（例如节点里直接 `skill.m_Base['pfid'] == 1330`、状态回调里自己写的 `if iPerform in (1330, 1331)`）。玩家可见影响：对应的连击累积 / 重击计数 / 天赋加成对派生技能不生效。
日志关键字 `GFDIAG skill-alias`（每键前 20 次）会列出实际发生的替换。

### 客户端
| 类别 | 说明 | 处理 |
|---|---|---|
| `CSkillLoad` 的委托字典（`m_SkillAction/End/Halt/CacheIndex/Delegate`，按技能 SID） | 派生技能必须有项，否则放不出 | 已别名（`ClientSkills.Alias`，每个 `@attack` 指向 base） |
| `ASCareerMouse / ASCareerSpace` 的 `skillsid2state`（按技能 SID 要变身状态 33604） | 表里没有的技能 `CheckState` 返回 false | 已别名（`SkillState.Alias`，两个类构造函数后补） |
| `careerpfdata / throwdata / skillinfo / attackdata` 行（按技能 SID） | 图标、说明、禁止规则 | 已补行（克隆 base） |
| `HeroCtrlMgr.IsLion / IsOwl`（按 `CurWarHeroSID` 比较 220 / 219 的公共方法） | 苍玦 / 呦呦专属判断的公共入口 | 已别名（`HeroAlias.BaseOf`，`HeroWar.cs`） |
| `HeroCtrlMgr.CurWarHeroSID` 的其它读取方（`OCHero220Sound`、`LionHeroRotate`、`Hero219PropMonitor_Logic`、相机、`HeroHandSkinCtrl` 等按英雄号建的组件） | `CurWarHeroSID` 是静态字段，读取点是内联偏移访问，`client_xrefs` 无法列全；已知的 `IsLion/IsOwl` 之外的比较**未覆盖** | **未覆盖，待实机诊断**（见 GFDIAG）。若发现具体组件按 220 建，再按"入口别名"逐个补；备选是 `CurWarHeroSID` 局内保存 base 而 `herodata` 取 mod 行，但那会回到行替换方案，与"自己注册"的要求冲突 |
| 按 `PerformSubType` / 技能 SID 常量选输入类（`CreateCareerAttInfo` 里 1334 → `ASHulkStrengthen`、1342 → `ASXianYinNormal`…） | 派生技能走子类型默认分支（`ASCareerNormal`） | 子类型 1 的派生技能与原版同走默认；1334 的派生（退出姿态）**不会**得到 `ASHulkStrengthen`（未覆盖，影响退出姿态的 E 位表现） |

### 创建期的英雄编号别名（SidScope，实机故障 A：炮手 560 进局没有手）
- **根因**（IDA，`HeroHandSkinCtrl.Init`）：手部节点名取决于 `HeroHandSkinCtrl.playerCom`（`OCPlayerBase`，继承 `LuaComBase`）的 **`SID` 字段**（组件构造函数 `(pid, sid, shape, …)` 存下的英雄号），不是 `PlayerProp.SID`：
  `playerCom.SID == 201 → hero_fpp_102_A_L/R`；`== 205 或 0 → hero_fpp_101_A_L/R`（默认值）；其它 → `GetHeroData(playerCom.SID).Career` 拼 `hero_fpp_<Career>_A_L/R`。
  然后在手部预制体（`ModelData.HandModelFile`，按外形号取，克隆行与 base 相同）里 `Transform.Find(节点名)` 取左右手 `SkinnedMeshRenderer`，找不到就 `p.errprint("… 获取SkinnedMeshRenderer失败")` 并留空——`ChangeWeaponHand → ChangeHandSkin` 用空的 smr，没有手。
  560（底 205）不在 205 特例里，走通用分支，Career 102 恰是 201 的名字，205 的手部预制体里没有 → 没手。拳师 501（底 220）走通用分支，Career 118 与 220 相同，所以有手。
- **上一版为什么没修好**：只换了 `PlayerProp.SID`，读的却是 `LuaComBase.SID`（日志里 `sid-scope` 出现了，但没有换到读取点）。`SetHeroCtrl` 不再被异常中断是 `ChangeHandSkin` 对空 smr 的处理路径变了/被兜底吞掉，不代表手好了。
- **与武器无关**：手部节点名只由英雄号决定；武器侧的手（`ChangeWeaponHand(shape, …)`）用写死的 `Home/hero_fpp_101_A_L/R`（武器预制体里的节点，见 `0x1817c6b19` 起），只看武器外形号 `shape`。
  1960（无 `model=`，外形号沿用 1202 的）与 1950、与原版熔炉 1202 在这一步一样；所以 560 拿 1202 也会没手（静态推断），拿 1950 的 501 有手是因为英雄不同，不是武器不同。
- **统一修法**：创建函数执行期间，本地英雄的编号在**所有读取点**上都是 base 的，返回（或抛异常，Finalizer）后还原：
  `PlayerProp.SID`、`NewPlayerObject.ComLst` 里所有 `LuaComBase.SID == mod 编号` 的组件、传入的 `playerCom`。作用范围：`SetHeroCtrl`（整个本地英雄创建；`CurWarHeroSID` 执行期间是 base，之后写回 mod 编号）与
  `HeroHandSkinCtrl` 的 8 个方法（`Init / InitSeasonHand / ChangeHeroHand / ChangeWeaponHand / ChangeHandSkin / GetHandSkinned / TryInitInstallationHand / InitInstallationHand`）。Init 内的读取是同步的，没有协程 / 下一帧 / 异步回调，作用域覆盖。
  稳态（`AddClientSkill / CreateMouseCareer` 按 herodata 取技能位、开局武器、名字）仍用 mod 编号。
- **兜底**：`SetHeroCtrl` 的 Finalizer 对 mod 英雄抛出的异常记 `GFDIAG SetHeroCtrl-exception` 并吞掉，调用方继续往下走（不至于卡在局内退不出）；后续初始化可能不完整，以日志为准。
- **诊断**：`GFDIAG sid-scope`（换了哪些：PlayerProp、组件个数）；`GFDIAG hand`——每次进入 `HeroHandSkinCtrl` 的 8 个方法后记：方法名、执行期间的英雄号（应为 base）、是否换过、左右手 smr 是否存在、手部根节点名。
  仍然没手时看 `leftSmr/rightSmr=False` 的那一行。**未确认**：IDA 里没有读出通用分支的具体节点名在 205 的手部预制体里是否确实不存在（推断自“Career 102 是 201 的名字”）；复测后 `hand` 日志里 `leftSmr=True` 才算验证。

### E 位不能变身（实机故障 B）的静态分析
- **技能加两遍是原版行为**：日志里 560（原版结构的 205）也是同一批技能加两遍、顺序相同（`performid 2/4/5` 重复）。每遍里 `CreateCareerAttInfo` 对主技能按顺序执行，最后一个写 `+0x98`（E 位）的就是最终 E 位：
  拳师两遍的顺序都是 `9067(as 1334) … 9064(as 1329)`，所以最终 E 位是 1329 的 `ASFormShift`——日志最后一条 `slots` 也是 `E=…(1329)`。1334 的 `ASHulkStrengthen` 写的是同一个字段，先于 1329 写，被覆盖；这与原版一致（原版 1334 同样排在列表最前）。
- **按 E 没有 `DoAction` 也没有报错 = `ASFormShift.OnDown` 静默返回 false**（`ASFormShift$$OnDown @0x1677140`）：先 `ForbidManager.IsForbidBySkill`，再 `NewPlayerManager.GetPlayer(...)` → `+0x2b8` 的 `OCTransformation.GetState(Normal)` → `HulkNormalForm.IsCanShiftForm`（0xa4c060，2160 字节）。
  `OCTransformation` 对所有英雄都建（`PFHero.InitHeroCom` 里无条件），不是按 SID。`IsCanShiftForm` 需要：`HeroCtrlMgr` 控制器下的 `TPSCamBoom`（`CameraBoom` 组件）、场景里 tag 为 `TPSCamera` 的物体（`CameraManager.SetTpsCamera` 用 `FindGameObjectWithTag`）、头顶与周围的盒检测（`GetBoxCastHitList` / `GetMoreRaycastHitList`，不通过会 `ClientFastCommonnotify` 弹提示）。任何一项不满足都是静默 false。
  第一次实机的 `CameraManager.TpsCameraCom` 为空与此吻合。**这些条件没有一项读英雄 SID**；实机每一轮都在 mod 地图 8000101（`example_stage` 的 exclusive 关，每局必进）里，`TPSCamera` 物体是否存在于 mod 地图的场景里没有证据。
- **请先在原版地图上复测 E**（不装 `example_stage` / `example_act` / `example_temple`，或进原版关）。如果原版地图上 E 正常变身，根因是 mod 地图缺 `TPSCamera`（补进地图构建的必选对象）；如果仍不能，看 `GFDIAG form-shift`。
- **诊断**（`GFDIAG form-shift`，只在本局有 mod 英雄时）：`ASFormShift.OnDown / CheckCanUse` 的返回值，以及当时的地图号、`tag(TPSCamera)` 是否存在、`TpsCameraCom` 是否为空；`after SetHeroCtrl` 同样记一次。`slots` 现在打真实类名（`ASFormShift` 等，经 `il2cpp_class_get_name`）。
- **对象里记的技能 SID**：`CreateCareerAttInfo` 返回后把 E 位对象的 `PerformSID` 写回自己的编号（performid 本来就是自己的）。`ASFormShift` 的 `OnDown` 经 `SkillManager.InitSkill(attid, actnum, perform(performid), …)` 放技能，由 performid 定位技能，不依赖对象里的 SID，所以这不是“按 E 没反应”的原因，只是让记录与实际一致。
- 另两类报错（output_log）与英雄 SID 无关的证据：`SmoothCameraMovement.FixedUpdate`（`List<GameObject>.ForEach` 里有已销毁 / 空的物体，138 次，出现在第一次进局之前，没有读英雄的任何东西）；
  `DropManager.Update → HandleDropAddPacket → CreatePlayerObject → NewPlayerObject.SetInit → CreateModel`（4 次）是**掉落物**创建模型（走 `WeaponDefine.IsWeapon / GetWeaponDropModel / GetModelData`，找不到时记 `modelPath is null`），掉落的是 mod 武器（1901/1902/1903/1950/1960 的外形号查模型表）而不是英雄；
  本轮 output_log 里没有 `modelPath is null` 的行，具体是哪个 SID 没法从日志确定。**未确认原因**，需要看 `modelPath is null` 的 SID 与外形号。

### 附带技能链与 E 位（实机根因与修复）
- **分流条件**（`OCPlayerBase.AddPerform @0x18ffdb0`）：类型 0x8001（生涯技能）且**位置 != 2（PERFORM_POS_EXT）**走 `CreateCareerAttInfo`（建 E 位输入对象，按 SID 常量选类）；位置 == 2（附带技能）走 `AddClientSkill`（→ `CreateMouseCareer` 建 Left/Right/Reload、Space）。
  位置来自逻辑层 `CPerform.GetPerformPos()`：`m_MainPerform`（被别的技能当附带技能拉进来）非空即 EXT（`cl_perform/mobject.py:352`）。
- **原版苍玦的结构**（`m_ExtPerform`）：1334（`''`、退出姿态）带着 `(1330, 1331, 1335, 1336, 1681, 1337, 1332)`；1434（Throw）带着 `(1439, 8020)`；1329（Career）带着 `(5327,)`。
  `m_PerformList` 里虽然也写了 1330 等，但 1334 排在最前，附带链先把它们加成 EXT；之后列表里的同号项 `iPerform in self.m_Perform` 直接返回已有的（`cl_container/performcon.py:162`）。
  所以原版里姿态内四个位的技能都是 EXT，走 `AddClientSkill`；这也回答了“原版 1331 为什么不占 E 位”——它根本不走 `CreateCareerAttInfo`。
- **派生后的分叉**（实机日志 `GFDIAG`）：`@attack` 克隆的 9067（1334）继承 base 的 `m_ExtPerform`，于是英雄身上多出一整套 base 的 1330…1332（EXT，`CreateMouseCareer` 拿它们跟 `herodata[501].Skill`（自己的 9062…）比，`created=False`）；
  而列表里自己的 9062/9060/9061/9068 作为**主技能**进来，走 `CreateCareerAttInfo`（子类型 1 的默认分支 `ASCareerNormal`，抢 E 位），`CreateMouseCareer` 一次都没被调用。
  `CreateCareerAttInfo` 对 9064（1329 的派生）抛 NRE：该函数按 SID 常量选类（1329 → `ASFormShift`、1334 → `ASHulkStrengthen`、1342 → `ASXianYinNormal` …，`0x1900380` 里 `cmp ebx, 0x531/0x536/0x53e`），
  派生 SID 落到子类型默认分支后用到只有专属类才初始化的东西（具体空引用的字段没有定位到——函数只抛不留栈；分支已按 SID 别名改回 base，见下）。
- **修法一：附带链的技能别名**（逻辑层，`_hero._new_perform`，包 `cl_resmgr.CResManager.NewPerform`）：mod 英雄建技能时，把实例的 `m_ExtPerform` 里的 base 技能按英雄的技能别名换成自己的（`1334'` → `(9062, 9060, 9069, 9068, 9070, 9071, 9061)`，`1434'` → `(9072, 9073)`，`1329'` → `(9074,)`）。
  结果与原版结构一一对应：派生技能全是 EXT，走 `AddClientSkill → CreateMouseCareer`，英雄身上没有 base 技能。`m_ModHero` 现在在 `InitHero` 调原函数之前就设置（建技能发生在 `InitHero` 里）。
  `@hero(replace={…})` 要把附带链里的技能（1335、1681、1337、1439、8020）、被动（5327、5337）都列进去；1310（冲刺）是全体英雄共用的，不换。
- **修法二：`CreateCareerAttInfo` 里按 SID 常量选类的别名**（客户端，`CreateCareerAttInfoPatch`）：函数执行期间把"技能道具"的 SID 临时换成 base 的（`ItemPropCache.GetPropByItem(performid).SID`），
  返回（或抛异常，`Finalizer`）后还原。派生技能因此走与 base 完全相同的分支（1329' → `ASFormShift`，1334' → `ASHulkStrengthen`）。
  评估过的替代方案：① 入口换参数——函数只收 `performid`，SID 是内部读的，不可行；② 全局给 `NewItemProp.get_SID` 做别名——会让 `AddClientSkill/CreateMouseCareer` 拿 base SID 去比 herodata 里自己的技能，破坏匹配，且影响面太大；
  ③ 本方案（只在这一个函数的调用期间、只对 mod 英雄局内）最窄。输入对象的构造函数读到的也是 base 的 SID，所以对象记下的 `PerformSID` 是 base 的（同一套表与委托，等价）。
- 已删除的猜测性补丁：“跳过登记在 Left/Right/Space/Reload 的技能的 `CreateCareerAttInfo`”——派生技能现在都是 EXT，不再走那里。
- 诊断（实机一轮即可定位，日志关键字 `GFDIAG`，客户端 `LogOutput.log`）：`war-begin` / `war-hero-set`（设置后的 `CurWarHeroSID`）/ `war-end`、`AddClientSkill`、`CreateMouseCareer` 与 `-result`、`CreateCareerAttInfo`（performid、sid、as=别名后的 SID）、
  `input-ctor`、`InitiativeSkill.AddSkill`、`CSkillLoad.DoAction`、**`slots`（E / Left / Right / Reload / Space / Q 各位输入对象的类型与技能 SID，在 `CreateCareerAttInfo` 与 `CreateMouseCareer` 之后各记一次）**；
  逻辑层 `runtime.log`：`hero-init`、`skill-alias`、**`ext-chain`（附带链的每次替换）**。
- 手炮换弹与 Reload 位：`CreateMouseCareer` 只在技能 SID 等于 `herodata.Skill["Reload"]` 时才建 `ASHulkReload`；`ASHulkReload.ShootCanAttack` 用 `StateManager.HasStateSID`（固定状态）判断是否在姿态里，姿态外 R 走武器换弹；派生后行为一致（未验证姿态内两者的优先级）。

## 客户端
| 类别 | 说明 | 处理 |
|---|---|---|
| `CSkillLoad` 的委托字典（`m_SkillAction/End/Halt/CacheIndex/Delegate`，按技能 SID） | 派生技能必须有项，否则放不出 | 已别名（`ClientSkills.Alias`，每个 `@attack` 指向 base） |
| `ASCareerMouse / ASCareerSpace` 的 `skillsid2state`（按技能 SID 要变身状态 33604） | 表里没有的技能 `CheckState` 返回 false | 已别名（`SkillState.Alias`，两个类构造函数后补） |
| `careerpfdata / throwdata / skillinfo / attackdata` 行（按技能 SID） | 图标、说明、禁止规则 | 已补行（克隆 base） |
| `HeroCtrlMgr.IsLion / IsOwl`（按 `CurWarHeroSID` 比较 220 / 219 的公共方法） | 苍玦 / 呦呦专属判断的公共入口 | 已别名（`HeroAlias.BaseOf`，`HeroWar.cs`） |
| `HeroCtrlMgr.CurWarHeroSID` 的其它读取方（`OCHero220Sound`、`LionHeroRotate`、`Hero219PropMonitor_Logic`、相机、`HeroHandSkinCtrl` 等按英雄号建的组件） | `CurWarHeroSID` 是静态字段，读取点是内联偏移访问，`client_xrefs` 无法列全；已知的 `IsLion/IsOwl` 之外的比较**未覆盖** | **未覆盖，待实机诊断**（见 GFDIAG）。若发现具体组件按 220 建，再按"入口别名"逐个补；备选是 `CurWarHeroSID` 局内保存 base 而 `herodata` 取 mod 行，但那会回到行替换方案，与"自己注册"的要求冲突 |
| 按 `PerformSubType` / 技能 SID 常量选输入类（`CreateCareerAttInfo` 里 1334 → `ASHulkStrengthen`、1342 → `ASXianYinNormal`…） | 派生技能走子类型默认分支（`ASCareerNormal`） | 子类型 1 的派生技能与原版同走默认；1334 的派生（退出姿态）**不会**得到 `ASHulkStrengthen`（未覆盖，影响退出姿态的 E 位表现） |

### E 位保护（本次实机故障的修复）
- 机制（`OCPlayerBase.AddPerform @0x18ffdb0` → `CreateCareerAttInfo @0x1900380`）：每个生涯技能（类型 0x8001，位置不是 2）的添加包都会 `CreateCareerAttInfo(performid)`：
  先销毁 `OCPlayerBase+0x98`（E 位输入对象），再按 `CareerSkilldata.GetData(sid)` 的子类型（`+0x80`）选类——子类型 1 且 SID 不在特例里（1325 / 1333 / 1334 / 1342 / 1343 …）时默认建 `ASCareerNormal`。
  也就是说**最后一个被添加的子类型 1 的生涯技能会成为 E 位**；`1330 / 1331 / 1332 / 1336` 的子类型都是 1，它们在 `CreateMouseCareer`（`+0x78/0x80/0x88`，Left / Right / Reload）里另建输入对象的同时也走这条路。
  原版没有出问题的原因没有从二进制里读清（客户端收到的添加顺序 / 过滤我没能静态确认），但可以确定 **E 位被派生的 9060（蓄力冲拳，Reload 位）占用与实机现象一致**：按 E → `ASCareerNormal` 放 9060 → `CAction1331.Action`（`SwitchFpsAxisSpeed / ControllerLockConfig / Animator_SetBool("1331Cam")` 锁轴）→ 姿态外 `SetVirtualCameraFOV` NRE 且轴不解锁 → "水平转不动、`CameraCtrlByCurve.Update` 每帧 NRE"。
- 修法（统一规则，不针对 SID）：本局本地玩家用 mod 英雄时，`CreateCareerAttInfo` 的 Prefix 跳过"在 `herodata[501].Skill` 里登记给 Left / Right / Space / Reload 的技能"——这些位的输入对象由 `CreateMouseCareer` 另建，不该占 E 位（`CreateCareerAttInfoPatch`）。
- 诊断（实机一轮即可定位，日志关键字 `GFDIAG`）：`war-begin`/`war-end`（本局 mod 英雄、`CurWarHeroSID`）、`AddClientSkill`（sid、performid）、`CreateMouseCareer` 与 `CreateMouseCareer-result`（sid、subtype、是否建出）、`CreateCareerAttInfo`（performid、sid、是否跳过）、
  `input-ctor`（`ASCareerNormal(E)` / `ASCareerMouse(Left)` / `ASCareerSpace(Space)` / `ASHulkReload(Reload)` / `ASRightMouse(Right)` 的 performid 与技能 SID）、`InitiativeSkill.AddSkill`、`CSkillLoad.DoAction`（每个技能 SID 前 3 次）；
  逻辑层（`BepInEx/gfmod/runtime.log`）：`GFDIAG hero-init`（mod、logic_sid、技能列表、技能位、开局武器）、`GFDIAG skill-alias`（别名层的每次替换）。本地进入 / 退出状态 33604 在逻辑层可从 `skill-alias` 里 `CommonHeroSwitchPerform 'Career'` 的切换看出（`1329 -> 9064` 进入后切到 `1334 -> 9067`）。
- 手炮换弹与 Reload 位：`ASHulkReload.OnDown`（`@0x1677950`）先 `EndSkill`、`ForbidManager.IsForbidBySkill`、`HeroEngineManager.InAir`、再 `SkillManager.InitSkill`；`ShootCanAttack` 用 `StateManager.HasStateSID`（固定状态）判断是否在姿态里。
  `CreateMouseCareer` 只在**技能 SID 等于 `herodata.Skill["Reload"]`** 时才建 `ASHulkReload`；原版苍玦姿态外按 R 走武器换弹（武器的 `OnReload`），姿态内才由 `ASHulkReload` 接管（`ShootCanAttack` 要求状态），派生后 `Skill["Reload"]` 为自己的 9060，行为一致；
  手炮 4 发弹匣的换弹与 Reload 位无关（姿态外 `ASHulkReload` 的 `ShootCanAttack` 为 false）。未验证两者在姿态内的优先级。

## 客户端

- `client.json` 的 `"heroes"`：`[{sid, base, name, desc, skills:{槽:技能SID}, start_weapon}]`；没有英雄的 mod 不出现该键。
- 加载器补行：`herodata`（克隆 base：改 `Name / HeroBrief / Skill / StartGun`；Shape / Career / 等级 / 天赋图标沿用）、`herorelevancedata`（`ID`）、`heroaudiodata`（`HeroSid`，base 有行才补；原版 14 个英雄里只有 218–223 有）；
  `careerpfdata` / `throwdata` 为派生技能补行。`herodatashield` 不是独立的表（`TableData.herodata` 有 `shieldpath`，同一张表的屏蔽变体），不用单独处理。
- 选人界面 `HeroChoose_Logic` **没有固定格子数**：`ShowHeroItem` 对 `CharaterData.GetAllHeroListA / GetUnLockedHero`（遍历 `HeroData.m_HeroData`）每个英雄克隆模板项（`ObjectPoolManager.CloneGameObject...`）放进 `layout_hero`（LayoutGroup）与 `AutoScroll`。
  没有按英雄 SID / Career 范围的判断。
- 其它按英雄 SID 的客户端表（`emoticondata.HeroID`、`standbyactiondata.HeroID`、`devicecompdata.ExclusiveHero`）原版英雄也只有部分有行，缺行是常态，不补。
  模型：`modeldata[Shape]` 沿用 base（`HeroModelDict / TeamHeroModelDict / GalleryModelDict` 由 Shape 取）。换模型是后续任务。
- 局内客户端收到的是 mod 编号，`== 220` 之类写死的比较靠别名层（见上），未覆盖的见清单。

## 存档与统计

目标：卸载 mod 后读档不崩、当前英雄回退默认、不影响原版解锁与成就，mod 英雄不在长期存档里留数据。

| 位置 | 处理 | 依据 |
|---|---|---|
| 英雄容器 `Item`（含等级） | 包 `CHeroContainer.Save` 去掉 mod 英雄项；登录 / 读档重新加入，满级 | SC `herocon.py:66-72`、`CListContainer.Save` |
| 当前英雄 `Hero` | 照常存；卸载后 `OnLoad` 发现不在 `g_Hero` 就重置为 `DEFAULT_HERO`（205） | `herocon.py:128-131` |
| 英雄统计 `CPlayerInfo.m_HeroData` | 包 `GetHeroData`：mod 英雄返回用完即弃的空记录 | `warresultcon.py:924`，`LevelReport / WarReport / AddPlayTimes` 都经它 |
| 战报里的英雄 | 包 `CWarManager.CreateWar/Phase/LevelEndReport`：`Hero`、`WeaponAna[*].HeroSID` 与关卡战报队伍表里每个队友的 `Hero` 换成各自 mod 英雄的 SID（局内英雄的 `m_SID` 是 base 的，不换会算到 base 英雄头上） | `cl_warmgr/mobject.py:1543,1797,1914,1947` |
| 武器图鉴 `CWeaponIllustration` | 去掉 mod 英雄名下的 `WeaponAna` 条目 | `illustration.py` `UpdateWarData` |
| 近期战绩 `HE`（自己与队友） | **不写，不换号**：自己是 mod 英雄的那一局整条不建（`HE` 必填，`GetClientData` 直接取）；队友是 mod 英雄时去掉 `TM` 里那一项 | `warresultcon.py:1484,1514,1615` |
| 局内存档点 | 包 `CWarManager.HandleRecordReport`：mod 英雄不写（读档会还原成 base 英雄且数据对不上） | `cl_warmgr/saveelement.py:435-449`、`mobject.py:2279` |
| 成就 / 解锁进度 | **不处理**：局内英雄是 base 的，按英雄的成就 / 解锁进度（`m_Achievement`、`m_UnlockProgressCon`）会把 mod 英雄的对局算在 base 头上 | 已知限制 |

## 拳法技能能否脱离姿态：E / Q / 第三个键（调查结论）

- **逻辑层不挡**：释放技能的客户端包（`cl_perform/net.py:224 C2GSSkillStart`）开头 2 字节是**技能 SID**（`UnpackInt(2)`，客户端 `C2FSSkillStart` 写的是 `skill.Perform`，即 `InitSkill` 的第三个参数 `PerformSID`；之后才是动作号 2 字节、技能实例号 4 字节），逻辑层只做 `oWarrior.GetPerform(iPerform, iAttrObj)`——英雄有没有这个 SID 的技能（`CPerformContainer.m_Perform` 以 SID 为键）——然后 `cl_war.UsePerform`。所以技能 SID 不能超过 65535；
  没有“这个英雄能不能放这个技能 / 这个位”的位名校验。`m_HeroPerform` 只用于 `GetCareerPerform / GetThrowPerform / SwitchPerform`（E / Q 位及姿态里的切换）。冷却、能量按技能（CPerform 的 `ColdTime / MinUseEnergy`，记在技能实例上），不按位。
  1330 / 1331 / 1332 / 1336 的 `m_ForbidRule`（1098 / 1012 / 1108）是“放技能期间禁止什么”，不是前置条件；`MinUseEnergy`：1330 / 1331 / 1332 均为 0，1336 在姿态里被状态 33604 强制为 3000。
- **客户端挡**：`ASCareerMouse`（Left / Right）、`ASCareerSpace`（Space）的 `CheckState` 要求状态 33604（见上），`ASHulkReload`（Reload）的 `ShootCanAttack` 要求固定状态。位名绑定是**数据驱动**的：`herodata.Skill` 的值与添加的技能 SID 比较，
  但类（`ASCareerMouse / ASRightMouse / ASCareerSpace / ASHulkReload`）与它们的状态要求是写死的。这几个位在没有状态 33604 时不生效。
- **动画只在第三人称里**：`118_3p` 控制器（`118_Strong` 预制体根节点的 Animator，54 个片段）有 `118_Tps_Skill1330_01..04 / 1331_01..03 / 1332_* / 1336_01 / 1334 / 1335 / 1310 / 1435`，
  层 `Skill1331 / Skill1310 / Skill1334 / Skill1335 / Skill1435 / StrongFrom ...`；第一人称手臂控制器 `118`（data2757，`118_default / 118_throw / 112_skill_*` 共 4 个状态）里一个拳法技能都没有。
  第三人称视角由变身（状态 33604 + `StrongFrom` + 第三人称相机）切入，所以拳法技能 = 第三人称技能，不能在第一人称原形态下放出像样的动画。
- **“开局即常驻姿态”**：技术上是让英雄一直带着状态 33604（`AttackerAddState(33604, 0 = 永久)`），可行但代价大：状态里带 +25000 生命上限、免疫击退、`JumpHeight` 大幅提高、`1310` 冲刺冷却 +30000 倍（几乎禁用冲刺）、
  E 位被切成“退出变身”（1334）、Q 位切成 1435，并通过 `MSG_WAR_CHANGE_BIGLION` 让客户端进入第三人称形态；游戏设计里化形后拳法 + 枪械并用（`ASSelectManager` 在持枪与拳法技能间切换），
  所以“持有其它武器”本身不冲突，冲突的是被强制成第三人称视角与固定的 E/Q/Shift 语义。
- **方案分级**（把三个拳法技能放到 E / Q / 第三个键上）：
  1. 仅数据（现在能做）：保持姿态玩法，E 变身后 Left / Right / Space / Reload 位放派生技能（已实现，示例即此）；覆盖 `Career` / `Throw` 位的 mod 技能会在姿态进出时被切回原版（见上），不推荐。
  2. 数据 + 小改（可做，未验证）：开局即带状态 33604 让英雄一直处于姿态，E/Q 的语义由姿态状态里的 `CommonHeroSwitchPerform` 决定（改成别的技能需要新状态节点图）。
  3. 需要新动画（第一人称不变身放拳法技能）：给 `118` 第一人称手臂控制器加 `Skill133x` 状态与片段（加载器已有“自带资源包 + 动画片段别名”流程，见 `ModelSpec.Animations`），再配新节点图。工作量大，Unity 2018.4 资源包要自己做。
  4. 需要新节点图：让 E / Q 位直接触发新的 CPerform（自己的节点图）而不依赖姿态——节点图是 Python，可做；但客户端表现（动画 + 本地预测的 `CAction<SID>`）仍受 3 限制。

## 额外技能槽（调查结论与实现）

- **逻辑层**：不受限。`m_HeroPerform` 的键集合不影响释放（上文）；给英雄加技能 = 加进 `m_PerformList`，`InitPerform` 在建英雄时 `AddPerform` 并发添加包。冷却、能量按技能。
  已实现：`@hero(extra_skills=[9081, {"skill": 9082, "key": "X"}])`，运行时把技能加进 `m_PerformList`（不占 base 的技能位），键名由 SDK / 运行时 / 加载器三处校验，逻辑层不用键。
  **额外技能只能是 `@skill` 声明的技能**（非生涯类型 `PF_TYPE_COMMON`，见 `skill_from_scratch.md`）：生涯类型的 MAIN 技能（`@attack` 派生的英雄技能多半是）加进技能列表后，
  客户端 `OCPlayerBase.AddPerform` 会拿它销毁并重建 E 位输入对象（最后加的那个占 E），把 E 键抢走。所以引用 `@attack` / 原版技能一律报错（SDK 查本 mod 的，运行时 / 加载器查全部），
  它们应放在 `skills=` 的槽里。键缺省取 `@skill` 的 `key`，写了就是这个英雄的改键。
- **客户端按键绑定**：
  - E / Q / Shift / 武器技能是数据驱动的：`keymapdata` 只有四行（`$<mainskill>` / `$<grenskill>` / `$<weaponskill>` / `$<fastmove>` → `WinKey / CtrKey` 键码），玩家可在设置里改；输入由 `PCInputSystem`（`AddInEvent`、`AddLongJumpAction(Func check, Action down, Action up)`）分发。
  - 苍玦的 Left / Right / Space / Reload 位**不在 keymap 里**，是写死的输入类（`ASCareerMouse / ASRightMouse / ASCareerSpace / ASHulkReload`，`OCPlayerBase` 的 `LeftMouseASSlot / RightMouseASSlot / ReloadMouseASSlot / SpaceASSlot`），没有第五个现成位。
  - 加载器自己监听按键可行：`UnityEngine.Input.GetKeyDown(KeyCode)` 每帧检测（可配置键名），再调用技能入口。
- **客户端“放技能”入口**：`OCPlayerBase.AddClientSkill(sid, id, ownerID)` 在逻辑层添加技能时给技能建输入对象（`AttackSkillBase` 子类，如 `ASCareerMouse(ownerID, performID)`），`AttackSkillBase.OnDown / OnUp` 走本地表现 + 发 `C2GSSkillStart` 包
  （`SkillManager.InitSkill(attid, actnum, perform, attrObjID, isctrl, attackSkill, cusData, victim, updateInit, skillActId, s2cStart)` 建本地技能；`ForbidManager.IsForbidBySkill` 查禁止）。
  可行做法：Postfix `OCPlayerBase.AddClientSkill`，本地玩家且 sid 在 `HeroWar.Active` 的额外技能里时，自己 `new` 一个输入对象（`performID` 即回调里的 `id`）存进字典；一个 MonoBehaviour 每帧查键：按下调 `OnDown()`、抬起调 `OnUp()`。
  但 `ASCareerMouse.CheckState` 会按 `skillsid2state` 要状态，额外技能要么也补进该表（只对姿态内的技能有意义），要么换一个不查状态的输入类。**没走这条路**：`@skill` 不用任何原版输入对象，加载器自己读键后直接调 `SkillManager.InitSkill`（见 `skill_from_scratch.md`）。
- **冷却的本地数据**：技能冷却在逻辑层记在技能实例上（`CPerform.m_BaseAttrData['ColdTime']`），客户端 `AttackSkillBase.PerformCD / LastAttTime`（本地）与 `InitiativeSkill`（`SkillSID / IntervalFrame / LastFrame`）持有；技能位对象的 `PerformCD` 可供自绘 HUD 读取。具体字段含义未验证。
- **HUD**：E / Q 的图标与冷却遮罩由技能栏界面按 `careerpfdata / throwdata` 的 `IconID` 绘制（具体界面类 / 预制体未逐个确认）。按“屏蔽原版、自绘”的原则，自绘 N 个技能的技能栏需要：技能 SID 列表（`extra_skills`）、
  图标（`careerpfdata[sid].IconID` → `icondata`，派生技能克隆 base 行所以有图标）、冷却（`ColdTime` 与上次释放帧，或读输入对象的 `PerformCD`）、按键名（`extra_skills[].key`）。
  `@skill` 的技能栏已实现（`SkillInput.cs` 的 `SkillBar`：图标或名字首字、键名、冷却遮罩与读秒（`CoolDownManager.GetCD / GetSumTime`）、蓄力条），见 `skill_from_scratch.md`。
- **实现分级**：(A) 已完成：声明 + 校验 + 逻辑层加技能 + client.json / 加载器解析。(B) 已实现、待实机验证：`@skill` 的加载器按键监听（不建原版输入对象）+ 自绘技能栏，见 `skill_from_scratch.md`。
  键名规则（SDK / 运行时 / 加载器同值）：Unity `KeyCode` 名，除 `W A S D E Q R F` 外的大写字母、`F1`–`F12`、`Mouse3`–`Mouse6`、`Keypad0`–`Keypad9`、`Alpha5`–`Alpha9`；同一英雄内不重复。玩家改过的键位无法检查冲突。

## 游戏内需要验证的假设（按风险排序）

见交付汇报；每条的现象：选人界面看不到 / 点不动、选中后进局仍是 base 技能、进局崩溃（Python 异常见 `BepInEx/gfmod/` 日志）、客户端动作对不上等。
