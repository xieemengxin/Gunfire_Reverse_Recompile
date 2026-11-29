# 创意工坊界面（本地部分）

玩家在游戏里查看和管理已安装的 mod。实现：`loader/Workshop.cs`（控制器、入口按钮、输入屏蔽）、`loader/WorkshopView.cs`（面板视图）、
`loader/WorkshopModel.cs`（纯逻辑，`loader.tests/WorkshopTests.cs` 离线测试）。**本版没有在游戏里跑过**，下面"未验证"一节列了最可能出问题的地方。

## 入口

* **热键**：配置 `Workshop.Hotkey`（`BepInEx/config/gfmod.loader.cfg`，缺省 `F7`，UnityEngine.KeyCode 名）。大厅与局内都能开；再按一次或 Esc 关闭。
* **主界面按钮**：大厅左侧竖排菜单（预制体 `res/uisteam/panel_prefabs/pc_panel_dialog_home`，包 `data1318`，节点 `right/…`：继续 / 开始 / 每日挑战 / 生存 / 图 / 角色 / 玩家信息 / 怪物信息 / `Setting_button` / 结束）。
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
| 左侧列表（可滚动） | 加载顺序序号、名称、版本 + 作者、状态（已启用 / 已禁用 / 加载出错 / 依赖缺失 / 依赖被禁用 / 与其它 mod 冲突）；有未生效变更的行带 `*` 与"重启后启用 / 停用" |
| 右侧详情（可滚动） | 名称 / id / 版本 / 作者 / 主页 / 状态 / 加载顺序、描述、依赖（及各自状态）、**内容清单**、原因（错误原文末尾几行）、预览图（mod 目录的 `preview.png` 或 `mod.json` 的 `preview`，没有不显示）、启用 / 禁用按钮 |
| 底部状态条 | 本次启动 mod 是否整体生效（扫描错误或逻辑层回报失败时红字给原因）；待生效变更数；热键与开发控制台提示（`BepInEx/gfmod/exec/enabled` 存在时显示 F8） |

内容清单来自 `client.json` 的顶层数组（武器、武器攻击、修改原版武器、主动技能、形态、资源条、英雄、觉醒、怪物、关卡、地图、幕；不认识的数组原样列键名，新类型不会漏），
每项"编号 + 当前语言名称"；再加 `mod.json` 的逻辑层模块、`assets/` 下按顶层目录分组的文件数。

### 借用的原版部分（实话）

* **按钮**：面板里的所有按钮（关闭、打开文件夹、全部启用 / 禁用、启用 / 禁用此 mod）同样克隆 `Setting_button`：面板里关掉 Animator、绝对定位、按宽度等比缩放，`index/Image`（暂停菜单里每项底下的黑色水墨笔触）常显当按钮底，文字米白 + 黑描边。局内没有大厅菜单可克隆时退回自绘（笔触精灵取过就用）。
* **字体**：游戏的 TMP 中文字体（`UiKit.FindTmpFont`，优先 `NotoSerifSC-Medium SDF`）。入口按钮、面板全部文字都用它。
* **入口按钮**：整个克隆自 `Setting_button`（`M1Button`、`Animator`、`CanvasGroup`、背景/选中装饰节点），保持原版菜单的位置、悬停动画与间距。
* **标题 / 分隔线 / 配色**：标题用游戏字体的金色大字 + 深色描边，两侧细金线收在小菱形上（仿原版面板标题，如暂停菜单的"游戏暂停"）；整体半透明深蓝黑底 + 细金边；选中行左侧金色竖条。
* **面板底板与选中高亮**：打算借 `Setting_button/desc`（悬停气泡）与 `index/Image`（选中装饰）的精灵；**目前面板底板仍是纯色**（预制体里 Image 的精灵引用在外部包里，离线读不出具体是什么图，
  是否适合拉伸也不确定，所以只有选中行借用 `index/Image` 的精灵）。**没有克隆原版的整块面板**（设置面板脚本多、依赖其数据，克隆体一激活就会触发原版逻辑）。这一点用户可能评价"不够像原版"，
  后续做法：实机用截图确认 `borrow bg=… bgType=…` 的日志后，把合适的九宫格精灵改成面板底板；或把 `res/uisteam/common_prefabs/window` 里的窗口框实例化进来。

## 启用 / 禁用的生效规则

* 配置：`BepInEx/gfmod/mods_enabled.json`，形如 `{"disabled": ["mod_id", ...]}`；没有文件 = 全部启用；写文件前先写 `.tmp` 再替换；文件坏了按全部启用处理并记 `config-warning`。
* **只在启动时读**：加载器 `Plugin.Load` 扫描 mod 时按这份配置跳过被禁用的 mod（`ModScanner.Scan(modsDir, disabled)`）。面板里切换只写配置并立刻在界面上重算状态，**不会影响当前运行**，界面明确提示"重启后生效"并标出待生效变更（与本次启动时的禁用集对比，含依赖传播的连带变化）。
* 被禁用的 mod 仍读入列表（`ScanResult.All`），但**不进 `Mods`、不参与校验、不进指纹、不写进 session.json、逻辑层看不到它**。
* **依赖传播**（`ModResolver`，纯逻辑，有测试）：依赖了被禁用 mod（或依赖链上有被禁用）的 mod 标"依赖被禁用"、同样不加载；依赖未安装（或依赖链上有缺失）标"依赖缺失"。
* **启用连带依赖**：启用一个 mod 会同时启用它依赖的全部 mod（否则它仍会因依赖被禁用而不加载）；禁用只禁它自己。
* **整套规则不变**：扫描出错（mod.json 坏、id 重复、依赖缺失、依赖成环、SID 冲突……）或逻辑层加载失败时，整套 mod 不启用（现有规则"任一 mod 出错整套不启用"）。区别只是：现在可以靠禁用有问题的一方来解决冲突（被禁用的 mod 不参与校验）。
  冲突的 mod 标"与其它 mod 冲突"（标给错误文本里提到的、加载顺序最靠后的一个）；逻辑层的失败原文若提到某个 mod 的 id 或目录名，就把该 mod 标"加载出错"，否则只显示在状态条。
* **局内**：也允许切换（只写配置，同样重启生效），与大厅一致；打开时屏蔽游戏输入但**不暂停战斗**，别在战斗中长时间开着。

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
  "requires": ["other_mod"]
}
```

* `name` / `description`：字符串，或 `{语言: 文本}`（语言键同客户端表：`SimpleCN` / `TraditionCN` / `English` …）；显示时当前语言 → 无语言键 → English → SimpleCN → 任意一种。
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
