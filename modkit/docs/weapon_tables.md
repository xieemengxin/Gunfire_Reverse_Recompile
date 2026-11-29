# 武器：SID 区间与要写的表

来源：对 `decompiled_data1_full/clientlogic`（下称 CL）与 `decompiled_data3_full/scriptclient` 的阅读，2026-11-28。

## SID 区间

- 官方武器 SID 1002–1999（116 个，`CL/cl_platformdata/pc/__init__.py:13-128`）。同一张 `g_ItemPath` 里还有
  bullet 4502–4520、keyitem 6001、rareitem 7001–7012；`g_KeyType` 用了 3101、3102。
- 属性包里 SID 4 字节、Shape 2 字节（`CL/cs_propdata.py:338-339`），但有几个包把武器 SID 按 2 字节发
  （`cl_duonet/dn_cl_scene.py:51` 预加载列表、`dn_cl_notify.py:80`），有无符号未确认。
- **客户端按写死的范围判断武器**：`CommonDefine.WeaponDefine.IsWeapon(id)` 就是 `1001 <= id <= 1999`
  （旧版二进制里只有 4 条指令）。`NewPlayerObject.CreateModel` 用它决定掉落物走武器掉落模型还是按 Shape 查
  模型表；不在范围内的武器丢到地上会变成模型表里同号的别的东西（实测 20001 + Shape 1002 显示成英雄模型），
  也没有信息面板。
- **所以 mod 武器的 SID 只能取 1001–1999 里游戏没占用的号**（官方用了 116 个，集中在各百位段的 01–21 和
  1998、1999）。建议从 1900–1997 里取。加载时会检查是否与游戏现有物品冲突，冲突就整套不启用。
  Shape 必须是现有武器的 Shape（本阶段）。
- 逻辑层代码里没有按武器 SID 数值范围做判断的地方；类别靠 `m_Type` 位掩码。
- 子弹类型 `m_ComponentAttr['Bullet']['BulletType']` 必须是 4502 / 4503 / 4504 之一，否则掉落分桶 KeyError。

## 要写的表（平台模块 P = `cl_platformdata.pc`；`cl_platformdata.IsRunPCData()` 为假时是 `cl_platformdata.mobile`）

| 表 | 形状 | 写法 |
|---|---|---|
| `P.g_ItemPath` | `dict[int,str]` | `[sid] = 'weapon'` |
| `P.g_WeaponUnlock` | `tuple[int]` | 加入 sid（默认解锁）；不要进 `g_WeaponLock` |
| `P.g_WeaponPut` | `dict[int,int]` | `[sid] = 1` |
| `P.g_WeaponInternalPut` | `list[int]` 或 `tuple` | 加入 sid |
| `P.g_WeaponTypeBySID` | `dict[int,int]` | `[sid] = cls.m_Type` |
| `P.g_WeaponSIDByType` | `dict[int,list[int]]` | `[cls.m_Type]` 里加入 sid |
| `P.g_WeaponClassifyTag` | `dict[int,list[int]]` | 对 `cls.m_ClassifyTag` 里每个 tag 加入 sid |
| `cl_item.g_ItemModule` | `dict[int,module]` | `[sid]` = 带 `CItem` 属性的模块对象 |
| `cl_putdata.g_PutInfo[PUT_WEAPON]` | 同 `g_WeaponPut` | 指向新的 `P.g_WeaponPut` 对象 |
| `cl_putdata.g_InterTestInfo[PUT_WEAPON]` | 同 `g_WeaponInternalPut` | 指向新的 `P.g_WeaponInternalPut` 对象 |

写完后调 `cl_putdata.Init()`（重建 `g_AllPutWeapon`）。`PUT_WEAPON = 2`（`cl_commondefines`）。

`cl_only.ReadOnly`：`g_IsStableRun` 为真时原样返回；否则 dict → `MappingProxyType(拷贝)`、list → tuple、
set → frozenset。所以任何一张表都可能是只读的，统一用"复制 → 修改 → 保持原类型重新绑定"。

`cl_putdata.GetNewPutState`：非 stable 只看 `g_InterTestInfo`，stable 看 `g_PutInfo` 的值；`RefreshAllPutWeapon`
两种模式都遍历 `g_PutInfo[PUT_WEAPON]` 的 key。两张都写即两种模式都通。

## 每局快照（改表必须在玩家进局之前）

- `oHero` 的 `Illus['Weapon']` = (`g_WeaponUnlock` ∪ 玩家已解锁) ∩ `g_AllPutWeapon`，在 `OnAddPlayer` 里算一次。
- 掉落：战场小游戏的 `m_ChooseWeight` 基本都是空的，此时候选 = `Illus['Weapon']`，权重都是 1；
  所以进了 `Illus` 的新武器自动进掉落池，不能单独指定权重。
- 商店 / 武器箱候选还要求 `g_ItemPath` 里是 weapon 且类的 `m_bCanSell` 为真。

## 配置类

`GetItemCls(sid)` 返回 `cl_item.g_ItemModule[sid].CItem`。类继承 `weapondata.CWeaponData`，必须有
`m_CBFuncAction`（基类没有默认值）。稳妥做法是继承一把现有武器的 `CItem` 再覆盖字段。

存档：`cl_container/itemcon.py` 的 `CheckWeapon` 会丢弃不在放出集合里的存档武器，所以卸载 mod 后
中途存档里的 mod 武器会被游戏自己丢掉。

## 基础武器（初始武器位，`@weapon(template=…, fundamental=True)`）

`fundamental=True` 把 template 武器做成基础武器（装备位 3，可当 `@hero(start_weapon=)`）。模板仍只给外形 / 动作 / 准星 / 开镜（可以是任何原版武器，也可以是 1202 本身），
类型、组件结构与类别字段照原版唯一的基础武器 1202"熔炉"（`CL/cl_platformdata/pc/weapon/i1202.py`）：

| 项 | 值 | 依据 |
|---|---|---|
| `m_Type` | `EQUIP_TYPE_FUNDAMENTALWEAPON` | `i1202.py:18`；`weapondata.Create` 按它选 `CFundamentalWeapon`（`weapondata.py:60-65`），无限备弹、不可丢弃、可被替换、等级公式、装备位 3 都随类型（`hero_tables.md`「开局武器」） |
| 组件 | `Enhance, Bullet, Perform, Hold, Snipe`（没有 `Inscription`；`Hold` / `Snipe` 取模板的结构） | `i1202.py:44-82` |
| `m_bCanSell` / `m_CanDoubleHold` | `0` / `0`（客户端行的 `CanDoubleHold` 同步置 0） | `i1202.py:87` / `:90` |
| 强化排除表 | 不带铭刻的照 1202 办，SID 加进 `m_ExcludeList[2]`（下表最后一行） | `weaponenhance/p1380x` |

- `m_ClassifyTag` 取模板的（或 `tags=`），掉落池照 template 武器的规则（缺省不进；关卡的武器奖励本来也按类型滤掉基础武器，`CL/cl_warmgr/levelline/mainlevelnode.py:303`）。
- 模板本身是基础武器（1202）却没写 `fundamental=True` 报错（做出来的是哪种武器不能悄悄取决于模板）；template 武器的类体里不能写 `m_Type`。
- 开局武器的校验（运行时 `_hero._check_start_weapon`，SDK `_check_start_weapons`）：本 mod 的 template 武器必须写了 `fundamental=True`，原版 1202 照旧可用。

## 基础武器带铭刻（`@weapon(template=…, fundamental=True, inscribable=True)`）

依据：`CL/cl_item/weapon.py`、`cl_item/component/cominscription.py`、`cl_item/baseitem.py`、`cl_container/itemcon.py`、`cl_npc/smithnpc.py`、
`cl_perform/weaponenhance`、`cl_perform/inscription/__init__.py`、`cl_netattr.py`、`cs_propdata.py`；实现 `runtime/gfmod/_inscribe.py`。

原版熔炉（1202，类型 `EQUIP_TYPE_FUNDAMENTALWEAPON`，装备位 3）不带铭刻、不能升级，是四处互相独立的限制叠加：

| 限制 | 位置 | 声明了 `inscribable=True` 的 mod 基础武器怎么处理 |
|---|---|---|
| 配置里没有 `'Inscription'` 组件（铭刻的创建、随机、存档、发包全挂在它上面） | `m_ComponentAttr`；`baseitem._InitComponent` 按键建组件 | 建类时补 `'Inscription': {}` 与 `'Enhance': {}` |
| `CanUpgrade` / `CanRecast` / `CanUpgradeInscription` / `CanExtraInscription` / `CanEnhance` 开头 `m_Type & EQUIP_TYPE_MAINWEAPON != EQUIP_TYPE_MAINWEAPON → 0` | `weapon.py:82-137` | 实例类（`CFundamentalWeapon` 的子类，由配置类自己的 `Create` 造）里以主武器类型执行父类的同名判断，其余逻辑（满级、铭刻为空、英雄是否有蚀刻能力）原样保留；`m_Type` 本身不变，所以不耗弹、不掉落、可被替换等基础武器行为都不变 |
| 工匠 `CSmithNpc.RefreshOption` 用 `GetAllItemByType(EQUIP_TYPE_MAINWEAPON)`，只取位置 1、2 | `smithnpc.py:RefreshOption` | 包一层，只在这一次调用里让容器多报第 3 位的带铭刻武器；`ItemInteract` 按物品 ID 找，不受影响 |
| 强化 `weaponenhance/p1380x` 的 `m_ExcludeList[2]` 按 SID 排除 1202（强化适用性另按标签） | 8 个强化类 | 带铭刻的不排除（mod SID 本来就不在表里）；**不带铭刻的 mod 基础武器照 1202 办，把它的 SID 加进这些表**（类属性，`begin_round` 还原） |

### 铭刻的生成

* 组件构造时（`CInscriptionComponent.__init__` → `InitInscriptionNum` → `ResetInscription`）按物品临时数据决定条数：
  `'NotInitInscription'` 不生成；`'InscriptionNum'` 指定条数；都没有则取 `m_WarData.GetInscriptionNum(层, 关, levelCtrl)`——与主武器掉落**同一套规则**
  （没有 LevelCtrl 时为 0）。稀有度按物品创建时的等级走 `GetProp(类型, 等级)`；开局基础武器等级是 0，所以开局基本是普通铭刻，
  可用工匠的"升级铭刻"（`UpgradeInscription`）升稀有 / 专属。
* 声明参数 `start_inscriptions`：缺省（None）= 沿用上面的规则；整数 N（0–6）= 开局固定 N 条（0 = 空白）。实现是在 `Create` 里往临时数据写 `InscriptionNum` / `NotInitInscription`，
  调用方自己传了临时数据则以调用方为准。**游戏里要看一眼缺省时开局到底有几条**：每次创建会写一行 `base weapon created sid=… inscriptions=N` 到 `BepInEx/gfmod/runtime.log`。
* 适用标签：`ValidAddInscription` → `CheckValidItem` 看 `oItem.m_ClassifyTag` 与每条铭刻的 `m_LimitList / m_ExcludeList`
  （例如要求标签 11 / 20 / 23，或排除标签 1 / 10 / 20）。缺省沿用 base（熔炉 `(5, 26)`）；`tags=[…]` 或类体里写 `m_ClassifyTag` 可改。
  标签同时进 `g_WeaponClassifyTag`（`apply_weapon` 已遍历）。

### 等级规则：公式等级 + 累计升级

原版基础武器的等级 = `Func837` = 两把主武器基础等级的较小值，在"拿起 / 放下 / 任一武器等级变化"时由基础武器自己订阅的消息重算
（`CFundamentalWeapon.FundamentalChangeWeapon`）。工匠升级若直接改基础等级会立刻被这条重算盖回去。规则：

> 基础等级 = 公式等级 + 累计升级级数（`m_ModGradeBonus`）

* `Upgrade` 在调用父类**之前**把本次实际升的级数（含 `ForceSetWeaponUpgradeLevel`、被 `m_MaxGrade` 截断后的值）记进累计，父类随后广播等级变化，重算得到的正是升级后的值。
* 主武器升级 / 换枪时基础武器继续跟随，已买的级数保留。
* 累计升级写进存档（`CWeapon.Save` 字典的 `GfUp` 键，只在非零时写），`Load` 恢复；等级本身随 `BaseGrade` 存取。
* 升级费用 `GetWeaponUpgradeCost` 用 `m_BaseGrade`，自然包含累计部分；满级判断 `m_MaxGrade` 同主武器。

### 其它

* **双子铭刻**：`GetAnotherWeaponInscriptionCom` 在位置 (1, 2) 里找"另一把"，第 3 位的武器会把位置 1 误当搭档；双子要两把主武器配对才生效。
  所以包装 `GetAnotherWeaponInscriptionCom`（第 3 位返回 None）与 `GetRestTypeNum`（第 3 位的双子名额为 0，不生成）；`CanRecastGemini` 恒 0。
* **存档点 / 读档**：`CWieldContainer.SaveEquip` 对每个位置调 `Item.Save()`，`Com` 里自然带出铭刻组件；`LoadEquip` 识别 `IsInitWeapon()` 后替换第 3 位并 `Load`
  （组件 `Load` 先清空构造时随机的铭刻再逐条恢复）。不需要额外处理。武器库（`CWeaponStoreContainer`）本来就丢弃基础武器，也不变。
* **发给客户端的包**：`cl_netattr.GetItemPropType` 对基础武器同样返回 `PROP_MAINWEAPON`，初始属性列表 `MAINWEAPON_PROP_INIT` 含
  `Inscription / AddInscriptionTimes / Enhance / SealedInscription / DisableInscription / ShareInscription / MaxGrade`；铭刻变化走 `GS2CItemPropChange`。
  所以客户端收到第 3 位武器的铭刻数据，不需要逻辑层额外发包（此前显示不出来是因为熔炉没有组件，取值回落成 `[0,0,0,0,0,0]`）。
* **够不到第 3 位的内容**：各种"所有主武器 / 当前主武器"的事件、祭坛、天赋遍历的是 `GetAllItemByType(EQUIP_TYPE_MAINWEAPON)`，不包含基础武器；本改动只放开工匠与以武器对象为目标的路径。
