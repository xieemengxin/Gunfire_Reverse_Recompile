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

### 武器页新版式（`BagUi.WeaponPage = always|auto|off`，缺省 always；`BagUiView.cs` / `BagUiModel.cs`）

历史：先做过"复制二号位卡 + 重排"（可用但底部块的位置被脚本改回），再做过"屏蔽原版整页自绘"（用户评价太丑、无法丢枪等交互丢失）。现在的做法：**一律用原版控件，只改位置与缩放**。
（配置键从 `BagUi.Mode` 改名为 `BagUi.WeaponPage`：旧键在用户配置文件里存着 `auto`，会盖过新缺省，曾导致页面静默不出现。）

**做法**
* 三张原版主武器卡（`PCPackageWeaponHead_Logic`）并排：位 1、2 是原版实例，位 3 是克隆的第三张。克隆流程：放进未激活的临时父节点 → 改名 `3` → 用反射补字段 → 挂回激活。
  * 依据（IDA 反编译 `Awake`）：`m_SelfPos = int.Parse(节点名)`；`switch` 把 1/2/3 映射到 `m_PackPos = 10401/10402/10403`（**3 是明确支持的**）；
    但 `m_SelfPos == 3` 时不去取 `m_WeaponInfo / m_NoInfo / m_Weaponlogo / m_WeaponName / btn`（只给 1、2 取），`setCurWeapon` 里要对它们 `SetActive` / `set_enabled`，会空引用。
    所以激活前用反射把这五个字段补上（`BackGround`、`HasNull`、`BackGround/base_info/bg_logo/icon_logo` 的 Image、`BackGround/lay_packageinfo/txt_weaponname` 的 TMP、根上的 `M1Button`）；补不上就放弃克隆、保持原版并记日志。
  * 标题：克隆卡的 `BackGround/title_info/img_title/txt`（"武器 II"）换成原版短卡同一节点的文字（"初始武器"），同字体同花纹。
* **第 3 张卡的内容补齐**（IDA 反编译 `RefreshInscription`）：原脚本对所有位调 `ShowDetailedInfo`（属性行），但**只有 `m_SelfPos != 3` 才调 `ShowInfo`（名称 / 图标 / 序号徽标）和 `ShowInscription`（铭刻列表）并写弹匣文字**——位 3 原本由 `PCPackageBaseWeapon_Logic` 负责。
  所以克隆卡的第一版只有属性行是对的，名称 / 图标 / 铭刻是预制体占位。现在在 `RefreshInscription` 的 Postfix 里（只对克隆卡）补这三步，参数与位 1、2 一致：
  `ShowInfo(SID, null, null, null, ItemID)`、`ShowInscription(ItemID, PCPopDefine.m_Package, false, false, false, "PCPackageWeaponHead_Logic")`、弹匣 `当前-上限`，并把序号徽标 `txt_weaponnum` 写成 3。
  铭刻行由原卡自己的条目模板实例化，样式与位 1 一致。"使用中"由原 `SetCurUse`（`HeroEquipWeapon.CurPos == m_PackPos`）显示，位 3 同样适用。
  日志 `GFDIAG bag-page third-card sid= item= name='…' badge='…' level='…' insChildren=N icon=… bullet='…'`（内容变化时记）。
* 克隆卡图标下方的弹种标签 `BackGround/base_info/Layer_iteminfo/Layer_bullettype`（弹种小图标 + "大号弹"）隐藏：初始武器备弹无限，原版短卡本来不显示弹种。弹匣文字所在的 `title_info/bullet_type` 预制体里默认就是关的，不处理。
* 截图：`_bag` 在版式变化后 0.5 秒与 1.5 秒各一张（页签有淡入动画，只在 0.5 秒时有过"整页空白、只剩灵气连接"的一张，是动画没播完，不是屏蔽过头）。
* "使用中"：原 `SetCurUse` 在每张卡 `OnEnable` 时按 `HeroEquipWeapon.CurPos == m_PackPos` 激活 `usingTip`，克隆卡同样适用（游戏里背包打开时不能切枪，切枪后再开背包即刷新）。`GFDIAG bag-data` 的 `cur` 是 `CurPos - 10400`，只在内容变化时记，所以与之后的截图不同步是正常的。
* 原版短卡 `PCPackageBaseWeapon_Logic`（节点 `3`）用 `CanvasGroup`（alpha 0、不挡射线、不可交互）屏蔽，不销毁、不停用。
* 排布（`BagArrange`，离线测试覆盖 1280x720 … 3840x2160、4:3、21:9）：三张卡等宽等高，宽高以原版卡 530x660 为准，放不下时**整张卡等比缩放**（`localScale`，枢轴在上缘中点，上缘固定在原版 y=315 处）；
  换枪按钮 `weapon_exchang` 放在 1、2 两卡之间原来的相对位置（卡上缘下 300）；`tips_1/tips_2` 跟着卡走。
* 底部：弹药块 `bullet_section`（含"弹药"标题与三个弹种图标；节点 513x233，"弹药"标题骑在上沿外面，所以可见范围按 258 高算）与备用武器块 `lay_myth_weapon/extra_weapon_section`
  （486x175，含"备用武器"标题）**原样缩小**：同一个缩放，高度 ≤ 页面高 1/6（1080 下约 0.70），弹药块贴左下、备用武器块贴右下，中间 20% 宽留给原版"灵气连接"按钮（不屏蔽、不移动），任何部分不出屏；
  备用武器悬浮详情 `extra_weapon_show` 跟到槽上方并夹在屏内。这些块仍由原脚本驱动，我们只改位置与缩放；原脚本刷新（`RefreshByItemData` / `RefreshWeapon` 之后打标记）与每 0.25 秒的轮询都会重新核对。
* 日志：`GFDIAG bag-data`（三把武器的 SID / 等级 / 铭刻数 / 弹药 / 备用槽，见下）、`GFDIAG bag-page built cards=3 parent=… 各块位置与缩放`、所有跳过 / 出错路径 `GFDIAG bag-page skip reason=…`；排版变化后 0.5 秒截图（`_bag`）。

**数据入口**（`BagData`，用于诊断日志与工匠第 3 位；原版控件自己取数）：

| 内容 | 入口 |
|---|---|
| 位置 -> 物品 | `Item.ItemManager.GetItemByPos(clientPos, heroID)`：`heroID==0` 取 `HeroCtrlMgr.HeroID`，查 `HeroItemInfoDict[hero].Pos2ItemID`（IDA 确认）。**客户端装备位是 10400 + n**（`PackageDefine.POS_WEAPON_MAIN_A/B/BAODI = 10401/10402/10403`），备用（秘藏）武器槽 11101..11103；传 1/2/3 会读到空（上一版全读空的原因） |
| 物品 -> 属性 | `ItemPropCache.GetPropByItem(ItemID)`（`NewItemProp`） |
| 名称 / 图标 / 铭刻文本 | `ItemData.GetAvailableWeaponData`、`IconData.GetIconData`、`inscriptionData.GetInscriptionData` |
| 弹药 / 手持位 | `ItemManager.GetBulletAmount(4502/4503/4504)`；`HeroEquipWeapon.CurPos`（客户端位，如 10403） |

`GFDIAG bag-data` 格式：`hero=<键> cur=<手持位 1..3> pos1[sid= grade=等级+强化数 ins=铭刻数 named= ele= q= icon= mag=]… ammo=… spare=…`。

**原版卡上的交互逐项结论**（IDA 查 `PCPackageWeaponHead_Logic` 的 `OnEnable / OnEnterInfo / OnQuitInfo / setCurWeapon / AddLongClickEvent / DeleteItem`、`DYSelect`、`PCPackageChangeWeapon`）：

| 交互 | 原版机制 | 结论 |
|---|---|---|
| 位 1、2 卡：悬停 / 选中 / 点击 | 卡自己的 `M1Button` + `EventTriggerListener`（`OnEnterInfo/OnQuitInfo`）、`DYSelect`；射线目标是卡自身的 Image，随 `localScale` / 位置一起变换 | **保持**（只改 `RectTransform` 位置与 `localScale`，不动子节点与组件；缩放后射线区域随之缩放） |
| 位 1、2 卡：丢弃（悬停时 `OnEnterInfo` 把 `StableKeybinding` 注册为 `SetRemoveState` / `DeleteItem`，按键后 `C2GSItemContainerOp`） | 逐卡 | **保持**（原版逻辑原样；用户反馈"没法丢武器"来自自绘页，现已回到原版卡） |
| 交换一、二号位 | `PCPackageChangeWeapon.ExChange`（`weapon_exchang` 按钮 + 热键 `changeBtn`） | **保持**（按钮只移动 / 缩放；热键绑定在原节点上，不受影响） |
| 手柄 / 键盘在卡之间导航 | `DYSelect` 的显式邻居（`AutoSetLeft/Right`） | **调整**：克隆卡创建后显式连 1↔2↔3（左右顺序 1→2→3，与新位置一致）；日志 `导航已连接` |
| 第 3 张（初始武器）：选中、看详情 | 克隆自二号位卡，同样的 `M1Button` / `DYSelect` / 悬停 | **保持**（可选中、可看详情） |
| 第 3 张：丢弃 | 同上会注册并发包 | **不支持（有意）**：Harmony 前缀让克隆卡的 `OnEnterInfo` / `SetRemoveState` / `DeleteItem` 直接返回，不注册热键、不出丢弃提示、不发包（逻辑层 `CFundamentalWeapon.ValidDrop`=0 本来也会拒绝）；原版短卡本来就没有丢弃 |
| 弹药块（弹种图标悬停提示、满弹提示） | `PackageBulletInfo_Logic`、各 `bullet_item` 的 `UIEventEmitter` / `M1Button` | **保持**（只缩放 / 移动；缩放后悬停区域跟随） |
| 备用武器槽（点击交换、悬停详情） | `PC_Package_MythWeapon_Logic.OnClickMythWeapon / OnEnterMythWeapon`（槽 `M1Button`） | **保持**；悬浮详情位置由我们在每次核对时移到槽上方（原脚本悬停时可能先摆回原位，最多 0.25 秒后被改正——看图确认） |
| 备用武器悬浮详情 `extra_weapon_show`（占位文字"武器名称_t +999"、"丢弃（长按）"） | **IDA 反编译**：`InitMythWeapon` / `OnExitMythWeapon` 把它的 `localPosition` 设成 `(10000, 10000, 0)`（常量 10000.0 取自 .rdata），`OnEnterMythWeapon` 悬停时才把它移到槽旁；节点本身一直是激活的，"隐藏"靠位置。 | **保持**：只有它被原脚本移进屏幕（\|位置\| < 5000）时才调整到槽上方；在屏幕外时不碰。上一版每 0.25 秒把它拉到槽上方，等于把藏在屏幕外的占位详情显示出来（真正成因）。日志 `GFDIAG bag-page mythshow active= pos= by=orig\|gfmod-moved`（状态变化时记） |
| 空二号位卡下方的黑底标签（图标 + 武器名） | 原版空位卡自带的元素（原版截图里同位置也有，显示当前手持武器名） | **保持** |
| "灵气连接"按钮、页签切换、Esc / Tab 关闭 | 面板其它节点 | **不动**；我们不加任何全屏对象，被屏蔽的短卡不挡射线 |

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
