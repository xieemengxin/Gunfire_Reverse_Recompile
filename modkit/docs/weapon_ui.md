# 武器界面：背包（Tab）、工匠、局内 HUD 与拾取卡

调研方法：离线读 `res/uisteam/panel_prefabs/*` 预制体（`modkit/assets` 的 gfassets 解包，节点 / 矩形 / 脚本名）、`dev/build/stubs/work/dump/dump.cs` 的类声明、
`dev/client_calls.py` / `client_disasm.py` 对旧版 GameAssembly 的调用序列。**预制体里 MonoBehaviour 的序列化字段读不出来**（类型树被剥掉），所以"字段指向谁"靠脚本 `InitTransform` 里的
`UGUILink.GetLinkGameObject("<中文名>")` 与按路径 `Transform.Find` 推断；运行时的真实子树由加载器日志（`背包[三卡]` / `工匠[第3位]`）与截图确认。实现见 `loader/BagUiView.cs`、`loader/SmithThirdView.cs`，
纯逻辑模型 `BagUiModel.cs`、`SmithThirdModel.cs`（`modkit/loader.tests` 离线测试）。

## 1. 背包（Tab）

| 项 | 内容 |
|---|---|
| 界面类 | `UIScript.PC_Package_logic`（`CLogicBaseUIForm`；`Awake/OnEnable/OnDisable/InitPanels/LoadPackUI/OnClosePackage/TempScreenHotKey`） |
| 预制体 | `res/uisteam/panel_prefabs/package/pc_panel_package`（包 `data1324`）；根节点 `PC_Panel_package`，脚本 `PC_Package_logic + UGUILink + UIPanelTrigger + BaseUIForm` |
| 打开 / 刷新入口 | 面板每次显示走 `PC_Package_logic.OnEnable`；各卡自己在 `OnEnable` 里按位置取武器，并订阅 `Item_Event` / `Hero_Change` / `NPC_WEAPON_CHANGE`（`PCPackageWeaponHead_Logic.OnEnable`）刷新 |
| 武器区节点 | `lay_package/lay_weapon`：`bullet_section`（弹药，`PackageBulletInfo_Logic`）、`list_equip`（`PCPackageChangeWeapon`，下面是三张卡与提示点）、`drag` |
| `list_equip` 的子节点（1920x1080 参考，锚点都在中心） | `weapon_exchang`（换枪按钮 x=-291 y=15）；**`1`**（`PCPackageWeaponHead_Logic`，x=-592 y=315 宽 530，枢轴上缘）；**`2`**（同类，x=14）；**`3`**（`PCPackageBaseWeapon_Logic`，x=600 y=327 宽 536，旧式短卡）；`tips_1`(-592,-392) `tips_2`(14,-392) |
| 弹药区 | `lay_package/lay_weapon/bullet_section`（`PackageBulletInfo_Logic`）：枢轴左下角 (0,0)，位置 (337,-351)，尺寸 513x233；自身无 LayoutGroup（内部 `bullet_bg` 是 HorizontalLayoutGroup，管子项，不管自己的位置）；父节点 `lay_weapon` 全拉伸、无布局组件 |
| 备用武器槽 | **动态加载**的 `lay_myth_weapon`（`res/uisteam/panel_prefabs/package/lay_myth_weapon`，`PC_Package_MythWeapon_Logic`，由 `PC_Package_logic.LoadPanel` 在 `InitPanels` 里加载，所以不在 `pc_panel_package` 预制体里）：`extra_weapon_section` 枢轴 (0.5,1)，位置 (591,-352)，尺寸 486x175（`M1ContentSizeFitter + HorizontalLayoutGroup`：宽高由内容决定，三个 90x90 槽 `1/2/3`）；悬浮详情 `extra_weapon_show` 枢轴 (0.5,0)，位置 (588,-331)，宽 514。两块原来叠在右栏，合计 513 宽、约 408 高 |

### 武器卡

* **一、二号位卡 `PCPackageWeaponHead_Logic`**（继承 `PCWeaponBaseTitle`）：`Awake` 用 `Int32.Parse(gameObject.name)` 取位置（"1"/"2"，别的名字记"命名错误!!!请修改"）；
  `OnEnable` 调 `ItemManager.GetItemByPos(位置)` → `setCurWeapon(ItemObject)`；名称 / 等级 / 元素 / 属性 / 铭刻列表走基类 `PCWeaponBaseTitle`（`ShowDetailedInfo / ShowInscription / ShowInscriptionList / SetLuckHit`），
  数据取自 `ItemPropCache.GetPropByItem(itemId)` 的 `NewItemProp`（`SID Grade ElementType Att CrazyEff CurBullet MaxBullet Inscription ShareInscription SealedInscription DisableInscription Enhance ExtGradeGroup AddInscriptionTimes`…）。
  长按弃枪走 `DeleteItem → s2citemcon.C2GSItemContainerOp`。
* **初始武器卡 `PCPackageBaseWeapon_Logic`（"旧的、不带铭刻的那种"）**：`InitTransform` 用 UGUILink 取"武器图标 / 武器名称 / 武器等级 / 武器描述 / 属性数字 / 暴击数字 / 百发数字 / 弹夹容量数字 / 右边提示"，
  只显示图标、名称、等级、描述与四个数字，另有 `Inscription_PCunit`(`PCInscription`) 与 `txt_exInscription1/2`（`ShowExInscription`，只显示天赋带来的额外铭刻文字），**没有铭刻列表**，也不显示元素。
* 数据来源汇总：位置 → `Item.ItemManager.GetItemByPos(pos, heroID)`（`ItemObject`：`ItemID / SID / Shape / Pos`）→ `ItemPropCache.GetPropByItem(ItemID)`（`NewItemProp`）。弹药显示读 `NewItemProp.CurBullet / MaxBullet` 与背包弹药（`PackageBulletInfo_Logic`）。

### 自绘武器页（`BagUi.Mode = always|auto|off`，缺省 always；`BagUiView.cs` / `BagUiModel.cs`）

放弃了"复制二号位卡 + 重排底部块"的改造做法（实机出现过"首次打开是原版"、布局被脚本改回等问题），改成**屏蔽原版、整页自绘**。

**数据入口**（原版脚本怎么取就怎么取，`BagData`）：

| 内容 | 入口 |
|---|---|
| 位置 -> 物品 | `Item.ItemManager.GetItemByPos(pos, heroID)`：`heroID==0` 时内部取 `HeroCtrlMgr.HeroID`，再查 `HeroItemInfoDict[hero].Pos2ItemID`（IDA 反编译确认）。位 1、2 主武器，位 3 初始武器，**11101..11103 = 备用（秘藏）武器槽**（`PC_Package_MythWeapon_Logic.InitTransform` 里槽节点名 "1/2/3" + 11100）。先用缺省键，取不到再试 `HeroCtrlMgr.GetHeroID()` |
| 物品 -> 属性 | `ItemPropCache.GetPropByItem(ItemID)`（`NewItemProp`：`Grade Att Trajectory CrazyEff DebuffProb MaxBullet CurBullet AttSpeed ElementType Quality Inscription Enhance AddInscriptionTimes`） |
| 名称 / 图标 | `ItemData.GetAvailableWeaponData(SID)`（`Name`、`IconID`）→ `PCWeaponInfoManager.GetSkinIconFromItemObject` → `IconData.GetIconData(id).IconPath` → `ItemUIFunction.SetImageSpriteByPath(Image, path)` |
| 属性换算 | 与原版 `PCWeaponBaseTitle.CalculateNum`（IDA 反编译）一致：伤害 = `Trajectory*Att/100`（弹丸数 > 1 写成 `Att x 弹丸数`）、暴击倍率 = `CrazyEff/10000` 取一位小数、异常概率 = `DebuffProb/100`、弹匣 = `MaxBullet`；射速用原版的简化支路 `10000/(10000/AttSpeed + 1)`（原版有按弹匣与换弹时间的更细算法，数值可能略有出入） |
| 铭刻 | `NewItemProp.Inscription`（6 槽，0 为空位）→ `inscriptionData.GetInscriptionData(SID)`：`Name / Desc / ItemType`（种类按 `PCInscriptionDefine.Normal/Rare/DoubleIns/Exclusive` 对照）；蚀刻按 `AddInscriptionTimes` 把末尾几条标为蚀刻（启发式） |
| 弹药 | `ItemManager.GetBulletAmount(弹种 SID 4502/4503/4504, out 数量, out 上限)` |
| 手持位 | `HeroEquipWeapon.CurPos` |

`GFDIAG bag-data` 日志（内容变化时记一条，纯 ASCII）：`hero=<读到数据用的键> cur=<手持位> pos1[sid= grade=等级+强化数 ins=铭刻数 named=取到文本的铭刻数 ele= q= icon= mag=]… ammo=… spare=…`。
之前"读到 0"的原因：日志里那两次都是在局外 / 加载界面实例化背包时记的（那时没有任何武器数据，`位1..3: 空` 是真空），而旧实现的 `current` 指向那个会被销毁的面板、
定时核对遇到 Unity 空对象就永远 return，局内真正打开的面板没有被处理。现在：每次 `OnEnable` 重新接管、定时器找不到面板时每秒用 `FindObjectOfType` 兜底、读不到时日志写明键。

**页面结构**（`PageLayout`，按页面实际尺寸排布，1280x720 到 3840x2160 都过离线测试）：
* 挂在 `lay_package/lay_weapon` 下的全拉伸节点 `gfmod_bagpage`；屏蔽 `list_equip`、`bullet_section`、`extra_weapon_section`、`extra_weapon_show`（`CanvasGroup` alpha 0 + 不挡射线，不销毁，原脚本照常跑）。
* 上方三张等宽卡（卡头 "1 一号位 / 2 二号位 / 3 初始武器"，手持的卡青色描边并标 [手持]）：图标、名称（品质色，自动缩字）、等级（+强化 ×N）、元素、5 行属性、铭刻列表（名称按种类着色，双子 / 蚀刻加标记，描述在名称下一行，每条自动缩字，放不下的截断并写 "+N"）；空位写"空"。
* 底栏（高度 ≤ 页面高的 1/8）：左弹药（图标 + 数量/上限），右备用武器槽（三格图标）。
* 美术：沿用游戏的图标精灵（`SetImageSpriteByPath`）与 TMP 字体，底板为纯色块（取不到精灵时图标退成淡色块并记日志）。

**原版卡上的操作逐项取舍**：

| 操作 | 处理 |
|---|---|
| 交换一、二号位（`weapon_exchang` / 按键） | 一、二号位卡头加"换位 1↔2"按钮，**透传**：触发原版 `list_equip/weapon_exchang` 的 `Button.onClick`；原版热键绑定照常有效（原节点没销毁） |
| 备用武器槽点击（`OnClickMythWeapon` → `C2GSItemContainerOp` 交换） | **透传**：触发原版 `extra_weapon_section/<槽号>` 的 `onClick` |
| 长按弃枪（`DeleteItem`） | **暂不支持**（自绘页没有弃枪；原版热键仍能用，若原版绑定在被屏蔽的节点上则不可用，实机确认） |
| 悬浮看铭刻详情 | 自绘卡里铭刻描述直接显示，不需要悬浮 |
| 对比 | 背包里没有对比（对比是地面拾取卡 `pc_panel_weaponcontrast` 的功能），不涉及 |
| 关闭 / 切页签 / Esc / Tab | 页面只是 `lay_weapon` 下的子节点，随原页签显隐；除按钮外所有 Image 都 `raycastTarget=false`，没有全屏对象 |

刷新：挂在原版刷新回调 `PCPackageWeaponHead_Logic.RefreshByItemData`、`PackageBulletInfo_Logic.RefreshByItemData`、`PC_Package_MythWeapon_Logic.RefreshWeapon` 之后（打标记，下一帧重画），另有每 0.25 秒的轮询（签名不变不重画）。出错：还原原版并停止重试，直到下次打开。

## 2. 工匠（铭刻商店）

| 项 | 内容 |
|---|---|
| 界面类 | `UIScript.PCInscriptionShop_logic`（`internal`），预制体 `res/uisteam/panel_prefabs/shop/pc_panel_inscriptionshop`（包 `data1328`） |
| 结构 | 背景 `bg` 1516x980；两列 `gun_1`（x=-334）与 `gun_2`（x=360），各 550x1080：武器卡 `FirstWeapon/SecondWeapon`（`PCInscriptionWeaponHead`）、`button`（`upgrade&recast_info`：升级、重铸；`etching&wash_info`：蚀刻、洗练）、`lay_ani_strengthen/recast/etching` 动画层 |
| 写死 | 脚本字段 `MainWeapon / DeuptyWeapon / Main|DeputyUpgrade|Recast|Etching|Washing…` 一共 8 个按钮 + 提示，`InitData` 用 UGUILink 名 `gun_1/upgrade_1/Recast_1/etching_1/washing_1`…`_2` 取；`PCInscriptionWeaponHead.InscriptionInfo` 用"父节点名 == gun_1"决定显示位置 1 还是 2 |
| 数据 | 服务端 `CSmithNpc.RefreshOption` → `net.GS2CNpcItemInteract` → 客户端 `WarInscriptionManager.SetupInscriptionPanel(index, npc, List<InscriptionUnit>)`；`InscriptionUnit{ m_ObjectID（物品 ID）, m_Option: List<Option{ optionID, cashType, cost, optionStatus }> }`；`OptionType`: 0 升级(Enhance) 1 重铸(Reforge，双子) 2 蚀刻(Etch) 3 洗练(Reroll)；`OptionStatus`: 1 显示 2 隐藏 3 灰 |
| 交互发的包 | 点击 → `PCInscriptionShop_logic.Selecting(ClickedItem, Mode, btnTrans, isMain)` → `CheckMoneyFit` → `WarInscriptionManager.SendRequest(物品ID, 选项号)` → 服务端 `CSmithNpc.ItemInteract(oHero, iItem, iOption)`（四个选项对应 `m_Options` 的 0..3：`Upgrade`、`RecastGemini`、`ExtraInscription`、`RecastInscription`）。结果回 `InscriptionResult(iNpc, iItem, iResult)`，面板在 `RefreshPanel / ItemPropChange / PlayerMoneyPropChange` 里刷新 |
| 对第 3 个单元的反应 | `InitPanel` 里 `Count == 1` 走单枪分支，其余一律按前两个（物品位 1、2）处理，所以逻辑层多给第 3 个单元**不会弄坏原面板**，只是被忽略（我们的 `_smith_refresh_option` 把第 3 位放在列表最后，前两个顺序不变） |

### 为什么没有"复制一列"

按"同样的思路"试过推演：复制 `gun_2` 列不可行——`PCInscriptionWeaponHead` 的显示位置由父节点名是不是 `gun_1` 决定（只有 1、2 两种），按钮的点击是 `InitBtnEvent / InitUICallBack` 里给 8 个固定按钮绑的，
复制出来的按钮没有监听。要复用就得 Harmony 改 `InscriptionInfo` 和重新绑按钮，比自绘更脆，所以改成**自绘**。

### 自绘卡（`SmithUi.Mode = auto|always|off`，`SmithThirdView`）

* 在面板右缘叠一张 330x600 的窄卡：标题（武器名 + 等级）、铭刻名称列表（`WarInscriptionManager.GetInscriptionList(物品ID)` 的 `name`，最多 6 条）、按钮（升级 / 蚀刻 / 洗练）。
* 数据：第 3 位物品（`BagData.FindItem(3)`，与背包同一入口）→ `WarInscriptionManager.ReturnCurInscriptionList()` 里 `m_ObjectID` 相同的单元 → 选项的费用与状态；"重铸"（双子）永不画，状态 2（隐藏）不画，状态 3 画灰。
* 点击发与原版同一条请求 `WarInscriptionManager.SendRequest(物品ID, 选项号)`；扣钱、判断能不能升级全在逻辑层。
* 刷新在 `InitPanel / RefreshPanel / ItemPropChange` 之后，`OnDisable` 隐藏。启用条件同背包。日志 `工匠[第3位] … 画自绘卡：物品=… 铭刻[…] 按钮[升级:300 蚀刻:600(灰) …]`，并截图 `smith`（每次打开面板 0.5 秒后截一张，背包同理 `bag`）。

## 3. 局内 HUD 与拾取卡

* **HUD 武器栏**：`res/uisteam/panel_prefabs/inwar/pc_panel_war` 的 `curweapon`（`PCWP_CurWeapon_logic`）下有 `gun_1 / gun_2 / gun_3 / gun_4(off)` 四个位标（每个含 `gun_unequip / gun_equip / gun_empty`），**已经有第 3 位**，
  初始武器在 HUD 上本来就有位标与弹药（`bullet / bullet_section / BulletInfo_logic`）。不需要改。
* **地面武器悬浮卡 / 拾取对比卡**：`PCDropWeaponHead`（`DropThingsInfo`、`CheckEmptySlot`）、`PCWarCompareWeapon / PCDropCompareWeapon_Logic`（预制体 `pc_panel_weaponcontrast`、`pc_panel_dorpweaponcontrast`）；
  对比对象由 `PCWeaponBaseTitle.GetCurWeaponInfo` 取"当前手持位"的武器（`ItemManager.GetItemByPos`）。手里拿着基础武器时，逻辑层的替换规则是换掉位置 1（`CWeapon.GetReplaceWeapon`），而对比卡比的是手里这把——
  这是**原版就有的**不一致，与 mod 无关，未改。第 3 位武器不会被地面武器替换，所以这些卡不涉及第 3 位的显示。
* 战报 / 玩家信息里的武器头（`PCPlayerInfoWeaponHead`、`PCWarShopWeaponHead` 等）按各自的数据源，未涉及。

## 4. 游戏内需要看图确认的点

见汇报的"验证清单"；日志关键字：`背包[三卡]`、`工匠[第3位]`；开启截图：在 `BepInEx/gfmod/` 下建空文件 `shot`，截图存 `BepInEx/gfmod/shots/*_bag.png`、`*_smith3.png`。
