# 创意工坊界面（本地部分）

玩家在游戏里查看和管理已安装的 mod。实现：`loader/Workshop.cs`（控制器、入口按钮、输入屏蔽）、`loader/WorkshopView.cs`（面板视图）、
`loader/WorkshopModel.cs`（纯逻辑，`loader.tests/WorkshopTests.cs` 离线测试）。**本版没有在游戏里跑过**，下面"未验证"一节列了最可能出问题的地方。

## 入口

* **热键**：缺省不绑定。配置 `Workshop.OpenKey`（`BepInEx/config/gfmod.loader.cfg`）写 UnityEngine.KeyCode 名（如 `F6`）才启用；打开后再按一次或 Esc 关闭。入口只在大厅主界面（局内没有入口；暂停菜单没有做，见下）。
* **主界面按钮**（用户要求：在菜单里设置的下方）：大厅左侧竖排菜单（预制体 `res/uisteam/panel_prefabs/pc_panel_dialog_home`，包 `data1318`，节点 `right/…`：继续 / 开始 / 每日挑战 / 生存 / 图 / 角色 / 玩家信息 / 怪物信息 / `Setting_button` / 结束）。
  菜单项由布局组排位，所以**克隆 `Setting_button`、紧挨在它后面插入**，自动排进去，不遮挡原版元素。克隆后：
  * 克隆逻辑在 `WorkshopButtons.Clone`：`M1Button.onClick` 换成新的 `ButtonClickedEvent`（清掉克隆来的持久回调），回调 = 开关面板；`onEnter/onExit/onDown/onUp` 置空；
    原版菜单项的文字是**烘在精灵里的**（`Img_Inside` 的"设置"字样），所以把这张图的 alpha 置 0（保留射线接收），换游戏字体的 TMP 文字（米白 + 黑描边，与暂停菜单项观感一致）；`img_new / img_tip / desc` 隐藏。
  * 每 0.5 秒检查一次（`Resources.FindObjectsOfTypeAll<M1Button>()` 找活着的、名为 `Setting_button` 的那个），大厅重建后会重新建；找不到只记一条日志，**热键仍可用**。
* 日志：`GFDIAG workshop entry-built path=… clonedFrom=… oldSprite=… font=… comps=[…]`；失败 `entry-skip reason=…` / `entry-failed`。

## 面板

全屏覆盖层 Canvas（sortingOrder 250，开发控制台是 300），遮罩挡住下面的原版界面点击。

| 区域 | 内容 |
|---|---|
| 顶部 | 标题、关闭；汇总 `共 N 个，启用 M 个`；mod 指纹（联机一致性，前 32 位）；「打开 mods 文件夹」「全部启用」「全部禁用」 |
| 左侧列表（可滚动） | **启用勾选框**（点它切换启用，重启后生效；点行的其它地方是选中）、加载顺序序号、名称、版本 + 作者、状态（已启用 / 已禁用 / 加载出错 / 依赖缺失 / 依赖被禁用 / 与其它 mod 冲突 / 解析失败 / 需要加载器 ≥ x.y / 依赖未加载）；有未生效变更的行带 `*` 与"重启后启用 / 停用" |
| 右侧详情（可滚动） | 名称 / id / 版本 / 作者 / 主页 / 状态 / 加载顺序、描述、依赖（及各自状态）、**内容清单**、原因（错误原文末尾几行）、预览图（mod 目录的 `preview.png` 或 `mod.json` 的 `preview`，没有不显示）、「启用此 mod（重启游戏后生效）」勾选框 |
| 底部状态条 | 本次启动 mod 是否整体生效（校验错误或逻辑层回报失败时红字给原因；单个 mod 解析失败只提示"N 个 mod 未加载"）；待生效变更数；热键与开发控制台提示（`BepInEx/gfmod/exec/enabled` 存在时显示 F8） |

内容清单来自 `client.json` 的顶层数组（武器、武器攻击、修改原版武器、主动技能、形态、资源条、英雄、觉醒、怪物、关卡、地图、幕；不认识的数组原样列键名，新类型不会漏），
每项"编号 + 当前语言名称"；再加 `mod.json` 的逻辑层模块、`assets/` 下按顶层目录分组的文件数。

### 借用的原版部分（实话）

* **面板底板 / 列表底 / 按钮底**（取自 `workshop_sprites` 清单）：
  * `UIbase`（边距 5,5,5,5，32x32，Sliced）——游戏通用的纯色九宫格底，界面里到处用；染成近黑深蓝（不透明）当面板本体，染亮一档当列表区与详情区的底，染金色当选中行。
  * `btn_common2`（边距 33,29,34,29，200x60，Sliced）——游戏通用按钮底，所有面板按钮用它 + 我们自己的粗体 TMP 文字。
  * 没有选 `bg_popup`（25,15,25,15，507x253）等带花纹的框：不知道长什么样，下一轮看截图再定。
  * 面板外加全屏 80% 黑遮罩；金色细边与标题两侧金线 / 菱形是我们画的。
* **字体**：游戏的 TMP 中文字体：正文 `NotoSerifSC-Medium SDF`，标题 / 名称 / 按钮 `NotoSerifSC-Black SDF`（粗体）。**不加描边**（实机上描边把标题字形吃成碎片）。
* **入口按钮**：仍克隆 `Setting_button`（`M1Button`、`Animator`、`CanvasGroup`），保持原版菜单的位置、悬停动画与间距；文字金色、字体取配置 `Workshop.EntryFont`（缺省 `Art_font SDF`，原版标题 / 按钮用的字体；可换 `FZSSKS SDF` 等），下面垫一层偏移的黑字当阴影，**文字是根节点下独立的 TMP 子节点（忽略布局组、居中）**，不再塞进 `Img_Inside`（实机上放在里面没显示出来）。建成 1 秒后输出 `entry-diag` 各子节点状态（激活、尺寸、CanvasGroup.alpha、TMP 文字 / 字号 / 颜色 / 宽度）。手柄 / 键盘导航：`DYControl.DYSelect` 用 `upSel/downSel` 串成链，克隆体被插到 `Setting_button` 与它原来的下一项之间（日志 `dyselect wired`）。面板内的按钮不再克隆菜单按钮（缩放后文字发虚）。
* `borrow bg= highlight=` 日志仍会记 `Setting_button` 上的精灵名（`bg_graphunit` / `img_entranceindex`），仅供参考。

## 启用 / 禁用的生效规则

* 控件：列表每行左侧与详情里各一个勾选框，与 mod 自定义界面的 `checkbox` 是同一个实现（`loader/ModUiWidgets.cs` 的 `UiWidgets.Checkbox`：原版 `toggle_common` 方框 + `icon_checkmark` 勾，取自游戏图集 `Res/Atlas/Common/Common`）；「全部启用」「全部禁用」按钮保留。

* 配置：`BepInEx/gfmod/mods_enabled.json`，形如 `{"disabled": ["mod_id 或目录名", ...]}`；没有文件 = 全部启用；写文件前先写 `.tmp` 再替换；文件坏了按全部启用处理并记 `config-warning`。
  条目按 **mod id 或 `mods/` 下的目录名**认（`ModResolver.IsDisabled`）：能解析的 mod 写 id，解析失败的 mod 写目录名（读不到可靠的 id）；重新启用时两种写法都去掉。
* **只在启动时读**：加载器 `Plugin.Load` 扫描 mod 时按这份配置跳过被禁用的 mod（`ModScanner.Scan(modsDir, disabled)`）。面板里切换只写配置并立刻在界面上重算状态，**不会影响当前运行**，界面明确提示"重启后生效"并标出待生效变更（与本次启动时的禁用集对比，含依赖传播的连带变化）。
* **先查禁用集再解析**：扫描时先按目录名（以及 `mod.json` 里读得到的 id）查禁用集，被禁用的 mod **不解析**（只读展示用的元数据，`ModInfo.Parsed = false`），所以坏 mod 也能在工坊里勾掉自救。
  被禁用的 mod 仍在列表里（`ScanResult.All`），但**不进 `Mods`、不参与校验（含 id 重复）、不进指纹、不写进 session.json、逻辑层看不到它**。
* **依赖传播**（`ModResolver`，纯逻辑，有测试）：依赖了被禁用 mod（或依赖链上有被禁用）的 mod 标"依赖被禁用"、同样不加载；依赖未安装（或依赖链上有缺失）标"依赖缺失"；依赖了解析失败的 mod 标"依赖未加载"。
* **启用连带依赖**：启用一个 mod 会同时启用它依赖的全部 mod（否则它仍会因依赖被禁用而不加载）；禁用只禁它自己。

### 单个 mod 出错（扫描 / 解析阶段的隔离）

* **解析失败只剔出它自己**：`mod.json` / `client.json` 读不了、必填字段缺失或类型不对、已删除的旧写法（`@attack`、`@weapon(base=)`、克隆英雄）、C# 段不合规（`csharp/` 多文件、与平台同名的程序集…）——
  这个 mod 进 `ScanResult.Skipped`，状态"解析失败：&lt;原因&gt;"；只把它和依赖它的 mod（"依赖未加载"，沿依赖链传播）剔出加载集合，**其它 mod 照常加载**，指纹按实际加载的集合算。
  日志 `GFDIAG scan skip folder=<目录> id=<id> status=ParseError reason=<原因>`（加载器，警告级）；工坊列表里照样列出、勾选框可用（按目录名禁用），状态条写"N 个 mod 未加载（见列表）"。
* **需要更新的加载器**也走这条规则：`mod.json` 的 `min_loader`（顶层或 `csharp.min_loader`）高于本加载器、或结构版本 `gfmod` 太新（`LoaderCompat`，先于解析 client.json）——状态"需要加载器 ≥ x.y"（`ModStatus.LoaderTooOld`），详情写原因与本机加载器版本，日志 `GFDIAG scan skip … status=LoaderTooOld need=x.y`（[workshop_api.md](workshop_api.md)「版本与兼容」）。
* 原因文本一律带目录名与字段路径：`mod '<目录>': client.json modes[2].enter 缺失`、`… skills[0].nodes[1].index 缺失`、`… modes[0].enter 必须是整数（实际是 字符串）`（`ModScanner.Req / ReqInt / ReqStr / Items`）。
* 同 id 的两份：解析失败的那份被剔出、不算 id 重复；按目录名禁用后也不算（被禁用的不参与 id 重复判定）。
* **仍是整套不启用的**：校验阶段的冲突（id 重复、SID 冲突、依赖缺失、依赖成环、`conflicts`、技能 / 形态 / 英雄校验…）、C# 插件加载失败（全有或全无）、逻辑层加载失败（import / apply）。可以靠禁用有问题的一方解决（被禁用的 mod 不参与校验）。
  冲突的 mod 标"与其它 mod 冲突"（标给错误文本里提到的、加载顺序最靠后的一个）；逻辑层的失败原文若提到某个 mod 的 id 或目录名，就把该 mod 标"加载出错"，否则只显示在状态条。
* **局内**：也允许切换（只写配置，同样重启生效），与大厅一致；打开时屏蔽游戏输入但**不暂停战斗**，别在战斗中长时间开着。

## 带 C# 插件的 mod（自动信任）

* 带 C# 插件的 mod 与其它 mod 一样**缺省直接加载**，不需要在工坊里确认（用户决定：自动信任；安全由市场的服务端审核负责）。列表里名称后标橙色 `[C#]`；详情里"C# 插件"一节：
  程序集、自定义节点、插件最近的错误（`PluginErrors`：`ctx.Log.Error` 与经平台分发的回调异常）。
* 早期版本写进 `mods_enabled.json` 的 `csharp_trusted` 读到时忽略、不报错，下次保存时去掉。日志 `GFDIAG csharp load mod=…`（加载器）。
* 市场页：版本带 `has_csharp` 的，详情里标"含 C# 插件"（与服务端的审核状态 `review.status`，只做显示），安装与其它 mod 一样点一次。详见 [csharp_plugins.md](csharp_plugins.md) §6。
* 勾选框的文字：`UiWidgets.Tmp` 加 TMP 组件后会把文本框改成缺省尺寸（拉伸锚点下左右各宽出一截，文字左缘跑到勾选框左边——实机：详情里"启用此 mod"被勾选框压住），加完组件把边距归零。

## 屏蔽游戏输入

`ModalInput`（`Workshop.cs`）：打开时 `CursorManager.AddShowReason/AddNoLockReason("gfmod_workshop")`，并跳过 `DYInput.DYInputManager.KeyFunUpdate` 与 `MouseLook.Update`（与开发控制台
`devconsole/DevInputBlock.cs` 同一做法）。补丁由 `ModalInput.Install()` 单独打（整套 mod 未启用时 `Plugin` 不会逐类打补丁，工坊仍要能开；与逐类打补丁重复一次无害）。开发控制台已改为共用这个类。
任何一步出错都走 `Workshop.Close`：弹出输入屏蔽、移除光标原因、销毁整个 Canvas，不留拦截鼠标的对象。

## mod.json 元数据

```json
{
  "id": "my_mod",
  "name": {"SimpleCN": "我的 mod", "English": "My mod"},
  "version": "1.0.0",
  "author": "me",
  "description": {"SimpleCN": "一句话说明", "English": "One line"},
  "homepage": "https://example.com/my_mod",
  "preview": "preview.png",
  "requires": ["other_mod"],
  "language_fallback": ["Japanese", "English"]
}
```

* `name` / `description`：字符串，或 `{语言: 文本}`（语言键同客户端表：`SimpleCN` / `TraditionCN` / `English` …）；显示按「语言回退」一节的链选。
* `language_fallback`（可选）：语言代号的列表，换掉本 mod 文本回退链里"通用回退"那一段（缺省 English → SimpleCN）。只影响这个 mod 自己的文本（mod.json、client.json 里的名字 / 说明、mod 界面），
  当前语言、繁中 → 简中、不分语言的写法照旧排在前面。`gfmod build` 校验语言代号。

## 语言回退

`{语言: 文本}` 选哪一条，SDK、运行时、加载器（`LangFallback.cs`）与离线预览是同一条链（`platform_spec.json` 的 `lang` 节）：

1. 当前语言；2. 近亲语言（只有 `TraditionCN` → `SimpleCN`：繁中玩家看简中）；3. 不分语言的写法（`default` / `""`，即作者写的是字符串）；
4. 通用回退 `English` → `SimpleCN`（可由 mod.json 的 `language_fallback` 换掉）；5. 第一条非空的。空串当作没有。

语言代号是游戏文本表的后缀（客户端 `TableData.normaltextdata_<代号>`，加载器按它认当前语言）：`SimpleCN`、`TraditionCN`、`English`、`Japanese`、`Korean`、`French`、`German`、`Indonesian`、
`Italian`、`Polish`、`Portuguese`、`Russian`、`Spanish`、`Thai`、`Turkish`、`Vietnamese`。以前加载器 6 处各有一份、顺序不同（繁中玩家武器名显示英文、技能名显示简中），现在都走 `LangFallback.Pick`。
`gfmod build` 对缺 `SimpleCN` / `English` 的文本打一行"提示："（条数与前几处位置，不报错）。逻辑层表里的 `m_Name` 不随玩家语言，按 `SimpleCN` 走同一条链。
* `author`、`homepage`（必须 http(s)://）可选；`preview` 缺省 `preview.png`，有就随 `gfmod build` 带进成品，显式写了就必须存在、必须在 mod 目录内、png/jpg。
* `gfmod new` 生成带这些字段的骨架；`gfmod build` 校验（`sdk/gfmod_sdk/modmeta.py`，测试 `sdk/tests/test_modmeta.py`）。
* 注意：预览图在 mod 目录里，**会进指纹**（指纹是 mod 目录全部文件的哈希）：联机双方的 mod 包必须一致，这本来就是要求。

## 诊断

* ASCII 关键字日志 `GFDIAG workshop …`：`init`（热键、mod 数、启用数、禁用集）、每个 mod 一行 `mod id= status= index= msg=`、`entry-built / entry-skip / entry-failed`、`borrow`（借用的精灵名）、
  `build font=`、`open how= inWar= entries= enabled= globalOk= lang=`、`redraw`、`config-saved`、`save-failed`、`preview`、`click-failed`、`close why=`；所有 catch 都带异常堆栈。
* 打开后 0.5 秒与 1.5 秒各截一张（标签 `workshop`，需要 `BepInEx/gfmod/shot` 标记文件）。

## 没有做的（后续可以怎么接）

不在本版：在线浏览 / 下载 / 上传、评分、自动更新。接法：mod 包已有稳定的 `id` / `version` / 指纹，列表模型 `WorkshopEntry` 加一个"来源"字段即可；在线目录用一份 JSON 清单
（id、version、下载地址、sha256），下载后解压到 `BepInEx/mods/<id>/` 并复用同一套"重启后生效"提示；更新检查就是比较清单与本地 `version`。

## 诊断入口（给装机后取截图用）

* **自动打开**：`BepInEx/gfmod/workshop_open` 存在时，进入大厅且入口按钮建成后 2 秒自动打开一次面板（照常 0.5 / 1.5 秒截图，标签 `workshop`，要同时有 `BepInEx/gfmod/shot`）；
  文件内容若是某个 mod 的 id 就选中它；入口按钮一直建不成时，在大厅停 8 秒后也打开。日志 `GFDIAG workshop auto-open …`。不存在该文件就什么都不做。
* **精灵清单**：每次打开面板写 `BepInEx/gfmod/workshop_sprites_<时间戳>.txt`（新文件名避免网络盘缓存），日志 `GFDIAG workshop sprites-file name=… images=… distinct=… fonts=…`。
  列出当前已加载的全部 `Image`：`节点路径 | sprite 名 | border L,B,R,T | 原始尺寸 | ppu | Image.type | 颜色 | 激活 | 场景 | 标签`，同一 (sprite, type, 颜色) 只列一次；
  `SLICE`（border 非零，适合拉伸的底板 / 按钮 / 框）排在最前，另有 `WIDE / LINE / ICON` 提示；文件头还列 TMP 字体资源。拿到它就可以把底板换成九宫格原版精灵。

## 输入屏蔽（公共类）

`loader/ModalInput.cs`：`Push/Pop(原因)` + 屏蔽补丁（`[HarmonyPatch]` 属性，loader.tests 的补丁目标核对覆盖）。工坊与开发控制台共用（`DevInputBlock.cs` 已删，`DevPanel` 调 `ModalInput`）。

## "检测到资源缺失！"提示的来源（排查记录）

大厅顶部红色提示 `检测到资源缺失！建议您检测客户端的完整性或重新安装客户端后进行游戏。`（文本表 `clientsg_desc_1077`），用户确认装 mod 后才出现。IDA 结论：

* 触发链：`PC_Home_Panel_logic.OnEnable` -> `UIScriptManager.ShowLoseResTips` -> `DYResourceManager.IsLoseResource()`（累计缺失数 > 0）-> 显示 `CheckResTips`（点它 = `ClearLoseResource` + 隐藏）。
* 累计缺失数只由 `DYResourceManager.LoseResource(path)` 增加。调用点：`Load`（`DetectAssetBundle(path)` 找不到包 -> `LoseResource` + 错误日志"…路径下的资源无法找到，可能是资源未提交、路径错误、AB包错误"）、`LoadAsync`、
  `CreateObjectAsync / Right`、`LoadAsyncObjectList`、`LoadSubSprite / LoadSubSpriteInAtlas`、`LoadFontAsset`、`BindObject`、`SaveAssetBundle`，以及 `EngineLogicLink.L2CLog`
  （逻辑层日志里含 `ERROR: ReadFile:` 时记 `Logicdata`，含 `CreateScene Fail` 时记 `Mapdata`）。
* 所以**任何经原版加载入口、最终找不到的路径**都会触发；mod 往各表补的行里指向不存在资源的路径、或逻辑层读不到的数据文件，都是嫌疑。被我们拦截并"matched"的路径（HeroAssets / MapAssets / Looks）不进原版，不会计数。
* `via=[…]` 是托管栈，il2cpp 一侧的调用者看不到（实机只有 `LoseResource` 一帧）；入口要按 IDA 的调用者查。实机的 `10540_Teammate` 与 mod 地图 `AreaN / EffectRoot` 四条都来自进局预载入
  `WarSceneManager.PrefabAllRes → LoadAsyncObjectList`（当时没拦）；现在 mod 的路径在所有会走到 `LoseResource` 的入口都拦下（`loader/ModResources.cs`，诊断 `GFDIAG res-preload / res-pool`）。
* 常驻诊断（`loader/ResMissDiag.cs`）：`GFDIAG res-miss path=… owner=<mod:表:编号 | mod-icon-marker | none> via=[调用栈前几帧]`（每个路径一次）与 `GFDIAG integrity-warning via=… count=… first=[…]`（提示被显示时）。
  `owner` 按路径里的数字段匹配 mod 声明的编号（武器 / 技能 / 英雄 / 英雄模型号 / Career / 怪物 / 关卡 / 地图）。装机后看日志即可定位；`owner=none` 说明与 mod 编号无关（原版自身或其它插件，如测试机上同装的 GuGuMod）。

### 修订（第三轮实机后）

* **面板本体精灵可配**：`Workshop.PanelSprite`（缺省 `bg_popup`，九宫格 25,15,25,15；`none` = 纯色 + 金边）。标记文件 `workshop_open` 第 2 行写精灵名、第 3 行写入口字体名，不重新构建就能换着试；列表区与详情区仍垫不透明暗底保证可读。日志 `panel-sprite want= got= border=`。
* **暂停菜单**没有加入口：暂停菜单（ESC）的预制体没有离线定位到（`pc_commonwindows_escgame` 只是通用对话框），结构未确认，不稳就不做。
* 列表初始滚动位置在顶部；名称区加宽到 410 允许两行；状态靠右留边距；指纹只显示前 16 位，点击复制完整值；顶栏间距重排；滚轮 / PageUp / PageDown 自己处理（鼠标在哪个区域滚哪个）；"全部禁用"二次确认（3 秒内再点）；启用状态修改后在底部上方有醒目的"重启游戏后生效"条。
* **资源缺失提示的修订结论**：`IsLoseResource` 的真实条件是 `loseResourceCount >= maxloseResourceCount || needShowLoseResource`；`maxloseResourceCount` 与 `needShowLoseResource` 在 `DYResourceManager` / `UIScriptManager` / `UISceneRule` 的全部 106 个函数里都**没有写入点**（只有 `LoseResource` 写 count、`ClearLoseResource` 清零），所以上一版只挂 `LoseResource` 抓不到（日志 count=0 与此相符）。
  现在 `ShowLoseResTips` 与 `IsLoseResource` 的补丁直接 dump 三个静态量与 `loseResources` 字典的键：`GFDIAG integrity-warning … fields: loseResourceCount= maxloseResourceCount= needShowLoseResource= dictCount= keys=[…]`、`GFDIAG integrity-check IsLoseResource=…`（状态变化才记）。
  判读：`maxloseResourceCount=0`（未初始化）则 `count>=max` 恒真；`needShowLoseResource=True` 说明别处（其它插件或原版其它类）设了它。下一轮日志即可定论。

## 市场页（"已安装" | "市场" 页签）

接口约定、压缩包格式、安装校验、冲突判定见 [workshop_api.md](workshop_api.md)。客户端：`WorkshopMarketView.cs`（页面）、`MarketModel.cs`（纯逻辑）、`MarketInstaller.cs`（HttpClient / 解压 / 安装，.NET 自带，不用 UnityWebRequest）。

* **配置**：`Workshop.ServerUrl`（`BepInEx/config/gfmod.loader.cfg`）；空 = 市场页显示"未配置服务器"和配置方法。只允许 https://，开发时 `http://127.0.0.1[:端口]` / `http://localhost`。
* **页面**：顶部搜索框（回车或"搜索"）/ 标签（点一下循环）/ 排序（最近更新、下载量、评分、名称）/ 刷新；每页 12 个，上一页 / 下一页；左侧卡片列表（缩略图、名称、版本 / 作者 / 大小、状态徽标：未安装 / 已安装 / 可更新 / 与已安装内容冲突 / 加载器版本过低 / 依赖缺失 / 游戏版本不符、简介）；
  右侧详情（长描述、截图、依赖、**冲突详情（具体到"与 <已装 mod> 的 <种类> <编号> 冲突"）**、内容清单（declares）、版本列表与更新说明）和操作按钮：安装 / 更新到 x / 仍然安装但保持禁用（有冲突时）/ 安装（含依赖）/ 取消下载 / 卸载 / 重新校验。
  底部提示："Esc 关闭"（原先的"含可执行的游戏逻辑脚本"提示已去掉：安全由市场的服务端审核负责）。
* **安装**（后台线程；进度显示在状态行）：取齐缺的依赖 -> 按 `MarketLogic.PlanInstall` 排依赖在前 -> 逐个判冲突（目标可"仍然安装但保持禁用"，依赖不可）-> `MarketInstaller.InstallAsync`（下载 / size / sha256 / 条目检查 / 逐条解压 / mod.json 与指纹校验 / 原子替换，旧版本进 `BepInEx/gfmod/trash/`）。装好后提示"重启游戏后生效"；"保持禁用"会写进 `mods_enabled.json`。
  本次会话装 / 卸过的 mod 记在内存里（`Plugin.Scan` 是启动时的快照），状态与冲突判定据此计算。
* **缩略图 / 截图**：异步加载，`BepInEx/gfmod/cache/thumbs/` 磁盘缓存（≤ 300 个文件 / 60 MB，按最旧优先清理），内存里留 Sprite；> 512 KB 的丢弃。
* **日志**：`GFDIAG workshop market-list / market-detail-failed / market-installed / market-install-failed / market-uninstalled / market-verify / market-thumb-failed …`，所有失败带原因（`network` / `timeout` / `bad_format` / 服务端 code）。
* **没做**：评分 / 评论 / 上传 / 账号 / 自动更新；游戏已占用编号表（`MarketLogic.FindConflicts` 的 `occupied` 参数留了口，客户端目前只用 mod 区间与已装 mod 比对）；市场页的手柄导航。

### 修订（第四轮实机后）

* **入口不可见的根因**：诊断显示克隆体根上 `CanvasGroup.alpha = 0`（两个 TMP 都是 active、preferredW=176、字体正常）。原版菜单项由入场动画把原件带到 1，克隆体建得晚，它的 Animator 停在 alpha 0。
  修法：`WorkshopEntryButton.Sync()` 每帧（`Update` 与 `LateUpdate` 各一次；Animator 在两者之间写属性，所以 `LateUpdate` 的那次才是最终值）让克隆体的 `activeSelf` / `alpha` / `blocksRaycasts` 跟随 `Setting_button`，
  因此每次回到主界面、菜单整体淡入淡出，克隆体都与"设置"一致（`CanvasGroup.interactable` 在游戏里被裁剪，不能用）。文字所在矩形（176 宽，比 `Img_Inside` 的 110x44 宽）也接收点击，冒泡到根上的 `M1Button`。
  文字居中对齐，与其它菜单项同一条竖线。日志 `entry-alpha-sync clone=0 -> src=…`（每 5 秒最多一条）。
* **文字对齐**：实机上 `TextAlignmentOptions.Left` 没有生效（左对齐的文字被居中）。现在左 / 右对齐一律靠矩形边缘 + 矩形宽度取文字实际宽度（`WorkshopView.L / R / SetText`），不依赖 TMP 对齐。
* **资源缺失提示的根因（很可能是我们的）**：`ClientTables.CurrentLanguageCode()` 会创建 `MultilanguageData` 单例并跑 `Init`，`Init` 里非 SimpleCN_AD 分支取 `TableData.specialtextdata_English.GetData()`（IDA：`MultilanguageData.Init` 与 `GetSpecialTextData` 是它的仅有调用者）；
  这在 `DYResourceManager` 的 AB 清单就绪之前调用会走到 `LoseResource`，实机日志 `loseResources` 的键正是 `Res/Configs/EncryptedJson/specialtextdata_English`。该资源在 `data2116`，测试机上存在且大小一致，所以不是文件缺失而是调用太早。
  我的工坊 `Workshop.Init`（在 `Plugin.Load` 里）曾经调用 `Build()` -> `Lang()` -> `CurrentLanguageCode()`，正是这个早调用。修法：`Workshop.GameReady` 门闩（`Tick` 里看到大厅界面后才置位），`Lang()` 在此之前返回空；`Init` 不再经 `Build()`。
* **仍需下一轮日志确认**：`ClientTables` 里各表补丁（`GetData` 的 Postfix）里也会调 `CurrentLanguage()`，如果某张表在 AB 清单就绪前就被取到，同样会提前创建单例——那是别人的文件，这里只加了诊断：
  `ResMissDiag.InstallEarly()` 现在是 `Plugin.Load` 的第一件事（日志 `integrity-diag installed first thing …`），大厅就绪时 `integrity-timeline stage=lobby-ready … fields:`，`res-miss` 的调用栈会直接指出触发者（栈里出现 `ClientTables` 就是它）。
  安装那一刻**不**读游戏静态量（类可能还没初始化，读它有风险）。
* 排版：面板底板 `bg_popup` 乘深蓝灰色调与列表区协调；三个按钮整体左移，右缘与详情区右缘（850）对齐，× 同右缘；列表名称左边固定在序号之后、可宽 392 允许两行，状态靠右固定留边；列表 / 详情右缘各加一条细滚动条（`bar_track` / `bar_handle`，随滚动位置）；底部三行（重启条 / 状态 / 提示）重新分了间距。

### 屏蔽"检测到资源缺失"提示（用户决定：不让它提示，是不是真缺失看日志）

* 配置 `Diag.HideResMissTip`（`gfmod.loader.cfg`，缺省 `true`）：`true` 时 `UIScriptManager.ShowLoseResTips` 与 `UISceneRule.ShowLoseResTips` 的 Prefix 返回 false（不显示），并调游戏自己的 `HideLoseResTips` 收起已显示的；`false` 恢复原版提示。
* **只影响这条 UI 提示**：`LoseResource` 的计数不动，`IsLoseResource` 不改。IDA 查全部调用者：`IsLoseResource` 只有这两个（`UIScriptManager.ShowLoseResTips`，由 `PC_Home_Panel_logic.OnEnable` 与 `EngineLogicLink.L2CLog` 调；`UISceneRule.ShowLoseResTips`，只出现在虚表 / 数据引用里），
  它们都只做 `ShowUIForm("check_tips")`，没有禁用功能、上报之类的别的副作用，所以不需要另外处理。
* 日志：每条 `GFDIAG res-miss path= owner= via=[调用栈]`（每个路径一次）照记；每次原本会显示提示时 `GFDIAG integrity-warning suppressed via= count= loseResourceCount= maxloseResourceCount= needShowLoseResource= keys=[…] paths=[…]`（状态变化才记）。
* 创意工坊：本次运行有缺失记录时，状态条追加一行"本次运行有 N 个资源未找到（详见日志；K 个与 mod 无关）"；owner 属于某个 mod 的条目（`<mod>:<表>:<编号>`）在该 mod 的详情里列出路径，owner=none 的算"与 mod 无关"。
