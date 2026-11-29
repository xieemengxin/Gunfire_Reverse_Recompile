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

### 新版式（`BagUi.Mode = auto|always|off`，`BagUiView`）

1. **复用原版卡**：把二号位卡复制一份当第 3 张。必须先放进一个未激活的临时父节点、改名为 `3`、再挂回 `list_equip`——这样它第一次激活时 `Awake` 解析到 3，之后与一、二号位同一套脚本（名称、等级、元素、基础属性、铭刻列表，初始武器有铭刻时自然显示）。
2. 旧式短卡用 `CanvasGroup`（alpha 0、不挡射线）屏蔽，不销毁、不停用，原脚本照常跑。
3. 版式（`BagLayout`）：三张卡中心距 600（原一、二号位 606）→ x = -600 / 0 / 600，宽 530，最外缘 ±865，间隙 70；换枪按钮在一、二号位正中（x=-300）；
   底部两块用同一个缩放（`BagBlocks.Place`）：合计宽不超过面板宽的 1/4、各自高不超过 1/5（1920x1080 下缩放 0.48，约 246x112 与 233x84），弹药区贴左下角、备用武器槽贴右下角（离边 20px），上缘都在卡片下沿（y=-345）之下；
   备用武器槽的悬浮详情跟着槽水平居中、夹在面板内。脚本刷新或布局组件可能把位置 / 缩放改回去，所以 `BagUiTicker` 每 0.25 秒核对一次并改回（面板关闭 / 出错后停止）；`tips_1/tips_2` 跟着卡走。
4. 启用条件：`auto` = 第 3 位当前武器的 SID 是 mod 声明了 `inscribable` 的武器（`client.json` 的 `weapons[].inscribable`）；`always` 任何时候都用；`off` 永不。出任何错都撤销改动并写日志。
5. 启用判断：打开时判一次，之后每 0.25 秒再判（第 3 位数据晚到会补上，状态变化记一条日志）。日志：`背包[三卡] 模式=… 第3位 SID=… -> 用三卡版式；位1: SID=… 等级=… 铭刻N条[…] | 位2 … | 位3 …`，随后 `ShotService.Request(0.8, "bag")` 截一张。
6. **没做的 / 没把握的**：长按弃枪在第 3 张卡上会发 `C2GSItemContainerOp`（逻辑层 `CFundamentalWeapon.ValidDrop` 为 0，期望被拒，见验证清单）；一、二号位弹药 / 换枪 `PCPackageChangeWeapon` 只管 1、2 位，未改；
   `lay_tag`（卡片右侧的标签条，默认关）在新间隙里会压到相邻卡。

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
* 数据：第 3 位物品（`ItemManager.GetItemByPos(3)`）→ `WarInscriptionManager.ReturnCurInscriptionList()` 里 `m_ObjectID` 相同的单元 → 选项的费用与状态；"重铸"（双子）永不画，状态 2（隐藏）不画，状态 3 画灰。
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
