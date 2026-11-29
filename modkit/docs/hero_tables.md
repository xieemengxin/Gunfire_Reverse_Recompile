# 英雄：SID 区间、要写的表、Career 使用点与存档

来源：对 `decompiled_data1_full/clientlogic`（下称 CL）、`decompiled_data3_full/scriptclient`（下称 SC）与客户端二进制（`modkit/dev/client_calls.py`）的阅读，2026-11-28。
这里是所有 mod 英雄共用的部分；英雄本身（数据类缺省值、客户端表行、模型目录、觉醒、E / Q 输入位）见 `hero_from_scratch.md`。

## 克隆形态已删除

`@hero(base=…)`（以原版英雄为底的“变体英雄”）已删除：它让 mod 英雄在两层都顶替原版英雄的号——逻辑层局内 `m_SID` 换成 base、按 base 技能号写死的入口走“技能别名层”、
客户端创建期把英雄号临时换成 base（`SidScope`）、`IsLion / IsOwl` 视同 base、`herodata / herorelevancedata / heroaudiodata` 行克隆 base 的——违反“不顶替原版 ID”的硬规则。
一并删掉的还有只对它有意义的 `@hero(skills= / replace=)`，以及换号克隆原版技能的 `@attack`（见 `skill_from_scratch.md`「规则」）。

- SDK：`@hero(base=…)` 构建报错（`hero 的 base=（以原版英雄为底的克隆写法）已删除：新英雄从零写……见 modkit/docs/hero_from_scratch.md`）。
- 运行时：`gfmod.hero(base=…)` 抛 `ValueError: hero …: base= (a copy of a game hero) has been removed; declare the hero from scratch: …`，整套 mod 不启用。
- 加载器：旧版本 SDK 打出的 `client.json` 英雄行带 `"base": <原版英雄号>` 时整套不启用（`mod '…' 英雄 …: client.json 里是克隆形态（base=…），这种写法已删除……`）。

## SID 区间：500–999

- 逻辑层英雄 SID 在网络里是 2 字节（`SC/duonet/dn_container_net.py:108-112` `DN_GS2CSetCurHero` 的 `PacketAddI(iCurHero, 2)`；`GS2CSingelHeroInfo` 同），有无符号未确认，所以不超过 32767。
- 官方英雄 201–223（`CL/cl_hero/pc/__init__.py` `g_Hero`）；`cl_hero.pc.h%3d`（`CL/cl_hero/__init__.py:1971`）对 3 位 SID 的模块名恰为 `h540`，与官方同形。
- 与武器区间（1001–1999，客户端 `IsWeapon`）、技能（9001–9999）、怪物（40010–49999）互不重叠。
- 三处校验：SDK `HERO_SID_RANGE`、运行时 `_hero.SID_MIN/MAX`、加载器 `ModScanner.HeroSidMin/Max`；运行时另查"不能是游戏已有的英雄"（`g_Hero`）、声明间 SID 不重复（`_registry.declare`）。

## 逻辑层要写的表（`cl_hero.pc`；`cl_platformdata.IsRunPCData()` 为假时是 `cl_hero.mobile`）

| 表 | 写法 | 依据 |
|---|---|---|
| `g_Hero` | `[sid]=1` | 可加载：`NewCtrlHero`（`cl_hero/__init__.py:1956`）、`GetHeroData`（`:1967`）、SC `herocon.LoadItem`（`:155`）、`SetHero`（`:256`）都查它 |
| `g_PutHero` | `[sid]=1` | `cl_putdata.g_PutInfo[PUT_HERO]`；`GetPutState` 要求在其中 |
| `g_InternalPutHero` | 加入 | `g_InterTestInfo[PUT_HERO]`；非 stable 包用 |
| `g_FormalPutHero` | `[sid]=1` | `cl_putdata.GetPutState`（`CL/cl_putdata.py:54`）：stable 包里 `PUT_HERO` 且不在 `GetFormalPutHero()` 的一律返回 0——漏了它 stable 包里 mod 英雄不可选 |
| `g_Hero2HeroCareer` / `g_Hero2HeroThrow` | `[sid]` = 自己的职业技能 / `[]` | 按英雄 SID 取"全部生涯 / 投掷技能"，缺键直接 KeyError，见 `hero_from_scratch.md` 第 3 节 |
| `g_Hero2SpecialCareer` | 有职业技能时 `[sid]` = 同上 | `CL/cl_evcon/__init__.py:397` |
| `g_HeroCareer2Hero` | 在自己的 Career 下加入 | 仅 `GetBenedictionPut`（`CL/cl_platformdata/pc/__init__.py:1794`）用，且 import 时已算完；登记是为了一致 |
| `g_DefaultHero` | **不动** | 同时被 SC `illustration.py:272` 用，加进去会让图鉴存档里出现 mod 英雄键；改用下面"英雄容器" |
| `cl_putdata.g_PutInfo / g_InterTestInfo [PUT_HERO]` | 重绑到新的 `g_PutHero / g_InternalPutHero` 对象 | `cl_putdata` 在 import 时就抓了表对象（`:33,38`），不重绑看不到新行 |
| `cl_putdata.Init()` | 收尾时调用一次 | 重建 `g_AllPutHero`、`g_Different` |
| `sys.modules['cl_hero.pc.h<sid>']` + `cl_hero.g_HeroMoudleObj` 缓存清理 | 新数据类模块 | `GetHeroData` 靠 `importlib.import_module` 取模块再实例化并缓存 |

局内英雄对象的 `m_SID` 就是自己的号：游戏里按英雄号写死的专属机制（`g_CustomCon[self.m_SID]`、`m_SID == LION_HERO` 之类约 170 处，
`grep -rnE "(DUAL|LIGHTNING|FLAME|GAMBLER|NONA|EXECUTOR|INKMASTER|GARDENER|WUKONG|LION|FLY|MUSIC)_HERO" CL`）全不命中，它就是一个普通英雄。
对象上另记 `m_ModHero = sid`（`_hero._init_hero`，调原函数之前），资源、觉醒、存档过滤靠它认出 mod 英雄。

### DLC 与解锁

- DLC 归属在 `cl_dlcdata.py:75-87,215`（`g_PCDlc2Reward` → `GetHero2Dlc()`，按**英雄 SID**登记）。SC `herocon.CheckDlc`（`:290`）对不在映射里的英雄直接返回 1，`ValidUseHero`、`GetHeroNum`、`putmgr.ChangePayPutInfo`（`SC/putmgr/__init__.py:48`）同样只认映射里的 SID。
  mod 英雄不进映射，所以不受 DLC 锁限制。
- 英雄归属判定 `herocon.SetHero`（`:256`）要求英雄在容器里。mod 英雄靠包 `CHeroContainer.AddDefaultHero`（登录与读档的 `OnLoad` 都调它，`:98,128`；新建存档 `player.py:495` 也调）每次加入，满级（`{'HG': m_MaxGrade}`）。
- 选人界面的拥有状态来自逻辑层发的英雄列表（`GS2CHeroInfo` → `CharaterData.ServerInfo / IsLock`），mod 英雄登录时已在容器里并通过 `ValidUseHero`；客户端 `herodata` 行的 `Showable / DefaultLock …` 见 `hero_from_scratch.md` 第 4 节。

## Career 的全部使用点

Career 号与英雄 SID、模型号 Shape 是三套编号。mod 英雄是自己的 Career（缺省 = SID，不能与原版和别的 mod 英雄重复）。

- 逻辑层：`CBaseHeroData.m_Career` → `oHero.m_Career`（`CL/cl_hero/__init__.py:114`）；`suitelement.OnCreateHero` 用 `GetHeroData(iHeroSID).m_Career` 过滤套装（`CL/cl_warmgr/suitelement.py:219-230`，`clsSuit.m_Career`）；
  `GetBenedictionPut`（`cl_platformdata/pc/__init__.py:1794`）按 `g_BenedictionCareer` + `Career2Hero` 判祝福是否投放；SC `herocon.CHero.InitHero`（`m_Career`）与 `GetHeroInfo` 的 `Career`。
- 客户端表：`herodata.Career`；`talentdata.Career`（320 行）、`benedictiondata.UseHero`（值是 Career，如 116）、`careerpfdata`（`CareerPerformSubType` 等）；
  `HeroData$$GetHeroDataByCareer / GetHeroSIDByCareer` 遍历 `herodata` 取**第一个** Career 相同的行（mod 英雄的 Career 唯一，不会取错行）。
- 觉醒 / 祝福：按 Career 归属，自己的 Career 下没有原版的觉醒 / 祝福 / 套装；专属觉醒用 `@awaken`（`hero_from_scratch.md`「觉醒」）。
  升华 / 成长树**不是**按 Career，而是按英雄 SID（SC `container/sublimationcon.py` 的 `m_LimitHero`；客户端 `SublimeData.GetHeroSublimeData(heroSID)`），英雄等级被动用 `@grade`。

## 开局武器

- 熔炉 = 武器 1202，`m_Type = EQUIP_TYPE_FUNDAMENTALWEAPON`（`CL/cl_platformdata/pc/weapon/i1202.py`）。发放：`CBaseHero.InitHero` → `GiveInitWeapon`（`cl_hero/__init__.py:1332`）→ `GetInitWeaponSID()` → 数据类的 `m_InitWeapon`。
- 全部"基础武器"行为都**按类型**而不是按 SID 1202：`weapondata.Create` 按 `m_Type` 选 `CFundamentalWeapon`（`weapondata.py:60-65`）；`IsInitWeapon()` 是 `m_Type == FUNDAMENTALWEAPON`（`cl_item/weapon.py:280`），
  无限备弹（`combullet.py:244-261`、`attack.py:181`、`fillbullet.py:29`）、`CFundamentalWeapon.ValidDrop() == 0`（禁止掉落）、`ValidBeReplaced() == 0`、`m_GradeFormula = FUNDAMENTALWEAPON_GRADEFORMULA`（等级公式；`Func837` 只统计主武器，不含它）、装备位 3（`itemcon.py:444`）都随类型。
- `apply_weapon` 按 `m_Type` 写 `g_WeaponTypeBySID` / `g_WeaponSIDByType[基础武器]`。
- 例外：武器强化类 perform 用**SID 元组**排除熔炉（`cl_perform/weaponenhance/p13801…13808.py` 的 `m_ExcludeList`，含 1202）；不带铭刻的 mod 基础武器照 1202 办（见 `weapon_tables.md`「基础武器带铭刻」）。
- `@hero(start_weapon=...)` 校验：武器存在且类型含 `EQUIP_TYPE_FUNDAMENTALWEAPON`（SDK 另校验在 1001–1999，客户端 `IsWeapon`）。客户端 `herodata.StartGun` 同步改。
  mod 自己的开局武器用 `@weapon(template=…, fundamental=True)`（类型 / 组件照 1202，见 `weapon_tables.md`「基础武器」）；SDK 对本 mod 的 template 武器静态查 `fundamental=True`。

## 客户端

- `client.json` 的 `"heroes"`：`[{sid, name, desc, start_weapon, extra_skills, modes?, keys?, career, shape, slots, base_attr, defend, career_skills, model, trees, grades}]`；没有英雄的 mod 不出现该键。
  加载器补的行（全部从无参构造，不克隆任何英雄行）见 `hero_from_scratch.md` 第 4 节；`herorelevancedata` / `heroaudiodata` 不补（缺行返回 0 / ""）。
- 选人界面 `HeroChoose_Logic` **没有固定格子数**：`ShowHeroItem` 对 `CharaterData.GetAllHeroListA / GetUnLockedHero`（遍历 `HeroData.m_HeroData`）每个英雄克隆模板项（`ObjectPoolManager.CloneGameObject...`）放进 `layout_hero`（LayoutGroup）与 `AutoScroll`。
  没有按英雄 SID / Career 范围的判断。
- 其它按英雄 SID 的客户端表（`emoticondata.HeroID`、`standbyactiondata.HeroID`、`devicecompdata.ExclusiveHero`）原版英雄也只有部分有行，缺行是常态，不补。
- 局内客户端也是 mod 编号（`CurWarHeroSID`、`LuaComBase.SID`、`PlayerProp.SID`）：按英雄号写死的比较（手部节点名 201 / 205 特例、`IsLion / IsOwl`、`OCHero220Sound` 等）全不命中，走通用分支。

## 存档与统计

目标：卸载 mod 后读档不崩、当前英雄回退默认、不影响原版解锁与成就，mod 英雄不在长期存档里留数据，也不把它的数据记到任何原版英雄头上。

| 位置 | 处理 | 依据 |
|---|---|---|
| 英雄容器 `Item`（含等级） | 包 `CHeroContainer.Save` 去掉 mod 英雄项；登录 / 读档重新加入，满级 | SC `herocon.py:66-72`、`CListContainer.Save` |
| 当前英雄 `Hero` | 照常存；卸载后 `OnLoad` 发现不在 `g_Hero` 就重置为 `DEFAULT_HERO`（205） | `herocon.py:128-131` |
| 英雄统计 `CPlayerInfo.m_HeroData` | 包 `GetHeroData`：mod 英雄返回用完即弃的空记录 | `warresultcon.py:924`，`LevelReport / WarReport / AddPlayTimes` 都经它 |
| 战报里的英雄 | 不换号：局内英雄的 `m_SID` 就是自己的号，`Hero`、`WeaponAna[*].HeroSID`、队伍表的 `Hero` 都是它；下面几项按号过滤 | `cl_warmgr/mobject.py:1543,1797,1914,1947`、`weaponanalyse.py:87` |
| 武器图鉴 `CWeaponIllustration` | 去掉 mod 英雄名下的 `WeaponAna` 条目 | `illustration.py` `UpdateWarData` |
| 近期战绩 `HE`（自己与队友） | **不写，不换号**：自己是 mod 英雄的那一局整条不建（`HE` 必填，`GetClientData` 直接取）；队友是 mod 英雄时去掉 `TM` 里那一项 | `warresultcon.py:1484,1514,1615` |
| 局内存档点 | 包 `CWarManager.HandleRecordReport`：mod 英雄不写（卸载 mod 后读档，英雄号已不存在） | `cl_warmgr/saveelement.py:435-449`、`mobject.py:2279` |
| 成就 / 解锁进度 | 不处理：按写死的原版英雄号判断（`CheckHero(…, 205)` 一类），自己的号不会算到任何原版英雄头上 | |
