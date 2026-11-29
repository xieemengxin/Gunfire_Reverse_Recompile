# 英雄：SID 区间、要写的表、Career 使用点、客户端限制与存档

来源：对 `decompiled_data1_full/clientlogic`（下称 CL）、`decompiled_data3_full/scriptclient`（下称 SC）与客户端二进制（`modkit/dev/client_calls.py`）的阅读，2026-11-28。
文中"未验证"的都是没进过游戏的假设，汇总在最后一节。

## 模型：新英雄是 base 英雄的变体

- 登记层：新英雄有自己的 SID（进全部英雄注册表、可选、可出战），数据类 `cl_hero.pc.h<SID>.CHeroData` 继承 base 的，类体里写的数值、技能槽、开局武器覆盖在上面。
  `Shape` / `Career` 沿用 base（声明里写 `m_Shape` / `m_Career` / `m_SID` 直接报错）。
- 战斗层：局内英雄对象的 `m_SID` 仍是 base 的 SID（`_hero._init_hero` 包 `CBaseHero.InitHero`，读数据时临时换进 mod 的数据类），对象上另记 `m_ModHero`。
  原因：游戏里按英雄 SID 写死的专属机制极多，逐处同步不现实且必漏——
  `g_CustomCon[self.m_SID]`（`CL/cl_hero/__init__.py:241,284,470,538`）、`oAttack.m_SID != LION_HERO`（`CL/cl_evact/__init__.py:10299,10335`，另有 GAMBLER/EXECUTOR/INKMASTER/GARDENER/NONA/MUSIC/FLY/WUKONG 共约 170 处，
  `grep -rnE "(DUAL|LIGHTNING|FLAME|GAMBLER|NONA|EXECUTOR|INKMASTER|GARDENER|WUKONG|LION|FLY|MUSIC)_HERO" CL`）、
  `GetHero2HeroCareer()[m_SID]` / `GetHero2HeroThrow()[m_SID]`（`CL/cl_action/__init__.py:978,1003,1016,1044`、`cl_evcon/__init__.py:3026`、`cl_perform/bulletchange/action.py:525` 等，缺键直接 KeyError）、
  `m_WarData.GetHeroData(m_SID)`（`cl_hero/__init__.py:112`）。沿用 base 的 SID，这些自然与 base 一致（与 `modkit/docs/monster_tables.md` 的"沿用 DataSID"同一思路）。
- 发给客户端的属性包里的 SID 换回 mod 的（`_hero._prop_value` 包 `cl_netattr.GetPropValue`；`HERO_PROP_INIT` 含 `'SID'`，取值方式 `ATTR_GET` 即 `m_SID`，`CL/cs_propdata.py:169`、`cl_netattr.py:88`），
  客户端按它查 `herodata[SID].Skill / StartGun / Name`。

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
- 觉醒 / 祝福 / 升华：都按 Career 归属，所以克隆英雄默认全部继承。"自己的 Career 与专属觉醒"是后续任务，要改的点就是上面这些（`talentdata` / `benedictiondata` 按 Career 补行 + 逻辑层 `m_Career` 与 `Career2Hero`）。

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

## 客户端

- `client.json` 的 `"heroes"`：`[{sid, base, name, desc, skills:{槽:技能SID}, start_weapon}]`；没有英雄的 mod 不出现该键。
- 加载器补行：`herodata`（克隆 base：改 `Name / HeroBrief / Skill / StartGun`；Shape / Career / 等级 / 天赋图标沿用）、`herorelevancedata`（`ID`）、`heroaudiodata`（`HeroSid`，base 有行才补；原版 14 个英雄里只有 218–223 有）；
  `careerpfdata` / `throwdata` 为派生技能补行。`herodatashield` 不是独立的表（`TableData.herodata` 有 `shieldpath`，同一张表的屏蔽变体），不用单独处理。
- 选人界面 `HeroChoose_Logic` **没有固定格子数**：`ShowHeroItem` 对 `CharaterData.GetAllHeroListA / GetUnLockedHero`（遍历 `HeroData.m_HeroData`）每个英雄克隆模板项（`ObjectPoolManager.CloneGameObject...`）放进 `layout_hero`（LayoutGroup）与 `AutoScroll`。
  没有按英雄 SID / Career 范围的判断。
- 其它按英雄 SID 的客户端表（`emoticondata.HeroID`、`standbyactiondata.HeroID`、`devicecompdata.ExclusiveHero`）原版英雄也只有部分有行，缺行是常态，不补。
  模型：`modeldata[Shape]` 沿用 base（`HeroModelDict / TeamHeroModelDict / GalleryModelDict` 由 Shape 取）。换模型是后续任务。
- 局内客户端收到的英雄 SID 是 mod 的（见上）；若客户端有 `== 220` 之类写死的英雄特判会对 mod 英雄失效（**未验证**，需要游戏内看苍玦的拳法姿态动画 / 特效是否正常）。

## 存档与统计

目标：卸载 mod 后读档不崩、当前英雄回退默认、不影响原版解锁与成就，mod 英雄不在长期存档里留数据。

| 位置 | 处理 | 依据 |
|---|---|---|
| 英雄容器 `Item`（含等级） | 包 `CHeroContainer.Save` 去掉 mod 英雄项；登录 / 读档重新加入，满级 | SC `herocon.py:66-72`、`CListContainer.Save` |
| 当前英雄 `Hero` | 照常存；卸载后 `OnLoad` 发现不在 `g_Hero` 就重置为 `DEFAULT_HERO`（205） | `herocon.py:128-131` |
| 英雄统计 `CPlayerInfo.m_HeroData` | 包 `GetHeroData`：mod 英雄返回用完即弃的空记录 | `warresultcon.py:924`，`LevelReport / WarReport / AddPlayTimes` 都经它 |
| 战报里的英雄 | 包 `CWarManager.CreateWar/Phase/LevelEndReport`：`Hero` 与 `WeaponAna[*].HeroSID` 换成 mod 的 SID（局内英雄的 `m_SID` 是 base 的，不换会算到 base 英雄头上） | `cl_warmgr/mobject.py:1543,1797,1947` |
| 武器图鉴 `CWeaponIllustration` | 去掉 mod 英雄名下的 `WeaponAna` 条目 | `illustration.py` `UpdateWarData` |
| 近期战绩 `HE`（自己与队友） | 换成 base 英雄 SID（卸载后客户端按英雄号查表不会出错） | `warresultcon.py:1484,1514` |
| 局内存档点 | 包 `CWarManager.HandleRecordReport`：mod 英雄不写（读档会还原成 base 英雄且数据对不上） | `cl_warmgr/saveelement.py:435-449`、`mobject.py:2279` |
| 成就 / 解锁进度 | **不处理**：局内英雄是 base 的，按英雄的成就 / 解锁进度（`m_Achievement`、`m_UnlockProgressCon`）会把 mod 英雄的对局算在 base 头上 | 已知限制 |

## 游戏内需要验证的假设（按风险排序）

见交付汇报；每条的现象：选人界面看不到 / 点不动、选中后进局仍是 base 技能、进局崩溃（Python 异常见 `BepInEx/gfmod/` 日志）、客户端动作对不上等。
