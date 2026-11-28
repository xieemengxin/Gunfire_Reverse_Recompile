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
