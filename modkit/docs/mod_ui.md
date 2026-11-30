# mod 自定义界面（`gfmod.ui`）

mod 作者在逻辑层（Python）声明界面，加载器在客户端用 UGUI 按描述画出来；点击 / 勾选 / 选择回到逻辑层的 Python 回调。
用途：局内多选一、商店、计数面板、HUD 常驻小部件……示例 `modkit/examples/example_boons`（原创"局内强化"：清房间后三选一、三档稀有度、重抽、HUD 图标 + 悬停说明）。

约定：`CL/` = `decompiled_data1_full/clientlogic/`；`dump` = `modkit/dev/build/stubs/work/dump/dump.cs`；IDA = `reverse_bin` 里当前版本的客户端库（只读查询）。

## 1. 通道（调研结论）

### 1.1 逻辑层 → 客户端：`GS2CMonsterActionSM` 的 Trigger 名（平台已有的广播通道）

- 与击飞 / 形态 / 资源条同一条：`cl_snetwar.GS2CMonsterActionSM(英雄, 1, "gfmod:ui:…", 0)`，加载器在 `OCAni.SetTrigger` 前缀拦下 `gfmod:` 开头的名字（`loader/LaunchFx.cs` 的 `LaunchTriggerPatch`）。
- 打包：`CL/cl_duonet/dn_cl_cnetwar.py:68` `DN_GS2CMonsterActionSM` —— `PacketAddSL(sArgsName, 1)`：**字符串长度 1 字节（≤ 255）**，`DGameSceneBroadCast(oGame, iScene)` 发给该场景里所有客户端。
- 所以界面消息要**分片**：`json → utf-8 → zlib → base64`，每片 180 字符，`gfmod:ui:<序号>:<片号>:<片数>:<数据>`（≤ 210 字节）；客户端按序号收齐再解（5 秒收不齐丢弃，`GFDIAG ui chunk-timeout`）。
- **按玩家**：消息挂在"目标玩家的英雄对象"上发；每个客户端只处理 `OCAni.ObjectID == HeroCtrlMgr.HeroID`（本机英雄）的那几条，别人的界面消息直接丢弃（与 `ResourceState.OnSync` 同一判据）。
  英雄对象刚建好、客户端还没对上本机英雄号时到的消息缓存 5 秒再对（`GFDIAG ui buffered`）。
- 静态布局在构建期写进 `client.json`，运行时只下发**数据**（打开时全量、之后增量），一次打开通常 1–4 片。

### 1.2 客户端 → 逻辑层：`C2GSClientEvent`（游戏已有的 C2S 包，联机成立）

- 客户端：`s2cnetwar.C2GSClientEvent(int itype, List<int> lstKey)`（dump，全局命名空间类 `s2cnetwar`）→ `Duonet.SendData<s2cnetwar_C2GSClientEventClass>`（IDA `0x184a62580`：按 `DuonetData.g_C2S` 找协议信息、`DuonetExt.GetNetObject` 取连接、调打包委托）——
  **与移动、开火、交互等所有玩家输入同一条发送路径**：单机发给本机逻辑层，自建联机发给主机（逻辑层只在主机跑）。平台已经在用同一路径的 `C2GSHaltAction`（技能打断，`ModSkills.cs`）。
- 逻辑层：`CL/cl_duonet/dn_cl_cnetwar.py:1688` `DN_C2GSClientEvent(who)`：`iType = UnpackInt(1)`，`n = UnpackInt(1)`，`n` 个 `UnpackInt(2)` → `cl_cnetwar.C2GSClientEvent(who, iType, lstKey)`；
  `who` 是**发包玩家的英雄**（游戏按连接认人，不信任包内容）。原版 `CL/cl_cnetwar.py:443` 只处理 `iType == 1`（`MSG_UNSEND_CLIENTBUTTON`，关卡触发器 `CClientButtonTrigger` 与被动 4244 在听）和 `2`（CG 事件），**其它类型什么都不做**。
- 平台用 **`iType = 71`**（原版不用、不会误触发关卡按钮触发器），运行时包一层 `cl_cnetwar.C2GSClientEvent`：类型 71 自己处理、不交给原版；其余原样转发。不新开协议、不改官方白名单（`clc_rpc.CLIENTCALLLIMITFUNC` 不动）。
- 编码：`lstKey = [0x4755(魔数), 字节数, 数据字…]`，数据是事件 JSON 的 utf-8 字节按 **15 位一字**打包（每个值 < 32768，不依赖 2 字节是有符号还是无符号），最多 255 个值 → 单个事件 ≤ 474 字节（输入框文字因此限 120 字）。
- 事件内容 `{"t": 打开令牌, "s": 界面, "e": 事件名, "w": 控件 id, "i": 列表下标, "l": 列表键, "v": 值}`。逻辑层按 `who` 身上该界面的令牌核对，令牌不符（界面已关、重开过）丢弃并记 `GFDIAG ui event-stale`。
- **联机**：每个玩家各自的界面、各自的回调（`ev.player` = 发包的那名玩家），主机权威；P2P 下客户端的点击经游戏自己的连接到主机。`CallPyFunc` 只能调本机逻辑层（联机客户端调不到主机），不用它。
  *实机只验证过单机的同类路径；联机下这条包与平台已有的 `C2GSHaltAction` 同路径，但 UI 事件本身未在联机实测。*

## 2. 声明方式

```python
from gfmod import ui

@ui.screen(id="pick", modal=True, esc_close=False)
class Pick:
    defaults = {"title": {"SimpleCN": "选择一项强化"}}               # 静态缺省数据（进 client.json）
    layout = ui.window(title="{title}", size=[1280, 640], children=[
        ui.row(id="cards", size=[0, 460], spacing=30, justify="center", children=[
            ui.repeat(items="cards", template=ui.card(title="{name}", desc="{desc}", icon="{icon}", color="{color}", on_click="choose")),
        ]),
        ui.button(id="reroll", text="重抽 ({rerolls})", enabled="{can_reroll}", on_click="reroll", anchor="bottom", pos=[0, 40]),
    ])

    def choose(cls, ev):            # 事件名 = 类里的方法名（SDK 构建期核对）
        card = ev.item              # repeat 列表里被点的那一项（ev.index 是下标）
        ev.close()

    def reroll(cls, ev):
        ev.update(cards=new_cards(), rerolls=0, can_reroll=False)

ui.open(hero, Pick, {"cards": [...], "rerolls": 1, "can_reroll": True})   # 任意逻辑层代码里（被动回调、技能、钩子）
ui.update(hero, Pick, {"rerolls": 0})
ui.close(hero, Pick)
```

- `layout` 只能由 `ui.*` 控件函数、字面量和模块顶层常量组成（SDK 静态求值，与运行时用同一份规格 `_uispec.py` / `uispec.py` 生成同一棵 dict，测试核对两份逐字相同）；
  运行时与客户端各算一次布局哈希，不一致记 `GFDIAG ui layout-mismatch`（产物与逻辑代码不是同一次构建）。
- **数据绑定**：任意参数写 `"{键}"`（整串）取数据里那个值（任意类型）；字符串里夹 `{键}` 是插值；`{a.b}` 取嵌套；`{{` 转义。
  `ui.repeat(items="键", template=控件)` 按数据里的列表展开模板，模板里的 `{字段}` 先取列表项再取外层数据，另有 `{index}`（从 0）与 `{n}`（从 1）。
- 文本参数可以是 `{语言: 文本}`，客户端按当前语言选（同 `mod.json` 的规则：当前语言 → English → SimpleCN → 任意）。

## 3. 控件

公共参数（所有控件）：`id`、`anchor`（`center` / `top` / `bottom` / `left` / `right` / `top_left` / `top_right` / `bottom_left` / `bottom_right` 或 `[x, y]`）、`pivot`（缺省同 anchor）、
`pos=[x, y]`（相对锚点的偏移，y 向上）、`size=[w, h]`（`> 0` 像素；`<= 0` = 父容器内宽 / 高再加这个数，`0` 就是撑满）、`visible`、`tooltip`（悬停提示文字）、`alpha`。
坐标单位是**画布单位**：参考分辨率 1920×1080，`CanvasScaler` 的 `ScaleWithScreenSize` **按高度匹配**（`matchWidthOrHeight = 1`，`UiScale.Match`）——任何宽高比下画布都是 1080 高、宽 = 1080 × 屏幕宽 / 屏幕高（2560×1440 → 1920，2576×1440 → 1932，3440×1440 → 2580，1600×1200 → 1440）。选高度的依据：mod 界面按 1080 高设计，16:9 / 21:9 / 32:9 上大小一致、竖直方向总放得下，超宽屏只是两侧多出空间（锚 `left` / `right` 的 HUD 贴着屏幕边，`center` 的窗口居中）；比 16:9 窄的屏（4:3、16:10）画布宽不足 1920，**根控件放不下时整体等比缩小**到画布减两侧 16 单位安全边距以内，并按声明的锚点重新定位；最后根控件总被夹在屏幕内。子控件不受影响（只缩根）。

| 控件 | 参数（除公共参数） | 说明 |
|---|---|---|
| `panel` | `children`、`bg`、`color`、`layout`（`none`/`h`/`v`/`grid`）、`spacing`、`padding`、`cols`、`cell`、`align`、`justify`、`on_click`、`clip` | 容器；`row(...)` = `panel(layout="h")`，`column(...)` = `panel(layout="v")`，`grid(...)` = `panel(layout="grid")` |
| `window` | panel 的参数 + `title`、`close_button`、`draggable` | 带原版边框（缺省 `game:bg_inframe_1`）与标题、关闭钮（`btn_common_close`） |
| `image` | `src`、`color`、`mode`（`simple`/`sliced`/`tiled`/`filled`）、`fill`（0–1）、`fill_dir`（`horizontal`/`vertical`/`radial`）、`keep_aspect`、`on_click` | 图片 / 九宫格 / 平铺 / 填充进度 |
| `text` | `text`、`font_size`、`color`、`align`（`left`/`center`/`right`）、`valign`、`bold`、`outline`（颜色）、`shadow`、`wrap`、`rich`、`font` | 游戏 TMP 字体（`NotoSerifSC-Medium SDF`，粗体 `NotoSerifSC-Black SDF`），富文本 |
| `button` | `text`、`on_click`、`style`（`game` 原版 `btn_common2` / `plain` / `image`）、`src`、`icon`、`font_size`、`color`、`enabled` | 悬停 / 按下换 `btn_common2_selected`（原版的 SpriteSwap 观感） |
| `checkbox` | `text`、`value`、`on_change`、`enabled` | 原版 `toggle_common` 方框 + `icon_checkmark` 勾；`ev.value` 是新的 True/False |
| `toggle` | 同 checkbox | 开关样式 |
| `radio` | `options`（文本列表或 `{"value", "text"}`）、`value`、`on_change`、`direction`、`spacing` | 单选组；`ev.value` 是选项的 value（缺省下标） |
| `slider` | `min`、`max`、`value`、`step`、`on_change`、`show_value` | 原版设置页的滑条精灵；松手时发事件 |
| `input` | `text`、`placeholder`、`max_len`（≤ 120）、`on_submit` | 回车 / 失焦提交 |
| `dropdown` | `options`、`value`、`on_change` | 原版 `btn_dropdown` 底 + 展开列表 |
| `scroll` | panel 的排列参数 + `children` | 竖 / 横滚动区（RectMask2D + 滚轮） |
| `tabs` | `tabs`（`[{"text", "children"}]`）、`value`、`on_change` | 页签：客户端本地切换，同时发事件 |
| `progress` | `value`、`max`、`color`、`bg`、`fill_src`、`text`、`fill_dir` | 进度条 |
| `icon` | `src`、`badge`、`badge_color`、`frame`、`color`、`on_click` | 图标 + 角标 |
| `card` | `title`、`desc`、`icon`、`badge`、`color`（边框色，稀有度用）、`frame`、`selected`、`enabled`、`on_click` | 多选一卡片（原版 `bg_weaponitem_frame` 白框染色，悬停 `frame_selected` 角框） |
| `countdown` | `seconds`、`format`（`$s` 剩余整秒、`$mm:$ss` 分秒、`$t` 一位小数——不用花括号，花括号是数据绑定）、`on_end`、`font_size`、`color` | 倒计时，到 0 发 `on_end`（更新数据时 `seconds` 不变就不重置） |
| `spacer` | — | 排列里占位 |
| `repeat` | `items`、`template` | 按数据列表展开（见 §2） |

## 4. 资源引用

- **游戏精灵** `game:<名字>` 或 `game:<图集>/<名字>`：只能用**清单里有的**（`modkit/sdk/gfmod_sdk/data/game_sprites.json`，80 个图集、约 4000 个名字，带尺寸与九宫格边距）。
  依据：客户端取图集精灵只有 `DYResourceManager.LoadSubSpriteInAtlas("<图集路径>/<名字>")`（IDA `0x181388580`：`Load(图集路径, SpriteAtlas)` → `GetSprite(名字)`），
  **取不到会 `LoseResource` + 错误日志，并触发大厅"检测到资源缺失"提示**——所以 SDK 构建期逐个核对，加载器只取 `client.json` 里登记过的名字。
  清单生成：`python3 modkit/assets/gfassets.py ui-sprites [--preview <目录>]`（离线读资源包里 `res/atlas/*` 的 SpriteAtlas，跳过表情与美术字图集；`--preview` 另导出每张 PNG 和 `index.html` 预览页）。
- **同名精灵**：清单里有 186 个名字在多个图集里重名（例如 `1001` 同时在 `pet`、`monster`、`weaponicon`）。规则：
  * 写了图集（`game:weaponicon/1001`，图集名不分大小写）：按图集登记；**图集写错（图集不存在 / 那个图集里没有这个名字）构建报错**，并列出这个名字所在的图集。
  * 没写图集且名字重名：取清单里的第一个并**警告**（`警告: …游戏精灵 'game:1001' 在 3 个图集里重名（pet, monster, weaponicon）…要哪一张就写成 game:pet/1001 / …`）。
  * `client.json` 登记的条目总带图集路径；加载器只按"图集路径/名字"取、按同一个串缓存（下面"依据"），不按名字找。
  依据（IDA `GameAssembly.dll`，只读）：`DYResourceManager.LoadSubSpriteInAtlas(path)`（`0x181388580`）先查 `gameObjectPool[path]`（按整串缓存），没有就 `Path.GetFileName(path)` 取名字、
  前面的部分作图集路径，`Load(图集路径, typeof(SpriteAtlas))` 后 `SpriteAtlas.GetSprite(名字)`，结果（含 null）按整串存回 `gameObjectPool`；取不到时 `LoseResource(名字)` + `DebugDY.LogError`。
  游戏自己的界面取图也走它（`ItemUIFunction.LoadImagePath` `0x1811bb4e0`、`LoadSpriteByPath`、`SetImageSpriteByPath`、`SpriteManager.GetMultiLanguageSprite`、`SprayMgr.CreateSpray`）。
  以前加载器先按名字在已加载的精灵里找第一个同名的、再按名字缓存：`game:weaponicon/1001` 可能拿到宠物图，而且之后一直是错图——已改。
- **mod 图片** `mod:<mod 目录内的相对路径>`（PNG / JPG）：构建期核对存在、读尺寸，随产物带上；九宫格边距写在参数旁：`ui.image(src="mod:assets/ui/frame.png", border=[12, 12, 12, 12], mode="sliced")`。
- **凡是逻辑代码里出现的 `"game:…"` / `"mod:…"` 字符串字面量**（不止 layout 里的，数据里要用的图标也算）都在构建期核对并登记进 `client.json` 的 `ui.sprites` / `ui.images`；运行时数据里出现没登记的引用，客户端不取（不触发资源缺失），记 `GFDIAG ui sprite-unknown`。
- 字体：`font="bold"` / `"normal"` / 游戏已加载的 TMP 字体名（`Art_font SDF`、`FZSSKS SDF` …；取不到退回正文字体）。

## 5. 输入与生命周期

- `modal=True`（缺省）：全屏遮罩（`dim`，缺省 0.6）挡住下面的点击，`ModalInput.Push("gfmod_ui")` 屏蔽游戏输入、显示鼠标；关掉最后一个模态界面时 `Pop`。
  `esc_close=True`（缺省）时 Esc / 手柄 B 键（`JoystickButton1`）关闭并回调 `on_close(cls, ev)`（`ev.why == "esc"`）；为 False 时按一下 Esc 不关（必须在界面里做选择）。
  键盘 / 手柄：方向键或 Tab 在可点控件间移动高亮，回车 / 空格 / 手柄 A 键（`JoystickButton0`）点击。
- **强制关闭（防卡死）**：任何模态界面（含 `esc_close=False` 的、还在等画布定尺寸没画出来的）都能**按住 Esc 1.5 秒**关掉最上面的那一个：客户端本地关闭、弹出输入屏蔽，
  并照常给逻辑层发 `__close`（值 `"force"`），逻辑层清状态、回调 `on_close`（`ev.why == "force"`）。为什么要有：`esc_close=False` 的模态界面屏蔽了移动、开火与鼠标视角，
  作者回调一出错或逻辑层收不到事件，玩家就既动不了也关不掉，只能退游戏。
  * 加载器配置（`BepInEx/config/gfmod.loader.cfg` 的 `[Ui]`）：`ForceCloseKey = Escape:1.5`（`<UnityEngine.KeyCode 名>[:<按住秒数>]`，秒数夹到 0.3–10；`none` = 关掉）；
    `ForceCloseHint = true`（模态界面打开时右下角一行很淡的"按住 Esc 强制关闭"，按住时逐渐变亮；`false` = 不显示）。
  * 计时只从"有模态界面时按下"开始，松开清零；这一下 Esc 已被 `esc_close=True` 的界面用掉的不计时；触发一次要松开再按才会再触发（按住不放不会连着关掉下面的界面）。
    创意工坊开着时按键归工坊。计时是纯逻辑 `UiHoldClose`（`ModUiModel.cs`，`loader.tests` 测）。
- **作者回调出错**：`@ui.screen(on_error="close")`（缺省）——事件回调抛异常时记 `GFDIAG ui logic-error … on_error=close`（带 traceback），关掉这次打开的界面（下发 `close`），
  再回调 `on_close`（`ev.why == "logic-error"`）；回调里已经 `ev.close()` 或重开过的不动。`on_error="keep"`：只记日志，界面留着（作者自己保证不会卡住）。`on_close` 自己出错只记日志。
- **逻辑层久不响应**：模态界面上玩家发出事件后，逻辑层对这个界面 30 秒没有任何消息（更新 / 关闭 / 重开），客户端记一次 `GFDIAG ui logic-silent screen= event= sent= waited=`，
  **不自动关闭**（回调本来就不改界面的事件也会这样，所以只是提示）；逻辑层再发来消息就清零。
- `modal=False`：HUD 小部件。不建遮罩、不屏蔽输入、**所有图形都不接收射线**（不拦鼠标）；悬停提示改用每帧按鼠标位置命中矩形（鼠标可见时才有，例如打开背包或别的界面时）。
- 自动关闭：
  * 英雄死亡：逻辑层包 `CWarrior.Die`，`close_on_death=True`（缺省）的界面关闭并回调 `on_close`（`why="death"`）。
  * 换关 / 结算 / 回大厅：客户端在本机英雄重建（`SetHeroCtrl`）与离开战斗（`ClearHero` / `OutWarClear`）时销毁全部界面并弹出输入屏蔽；逻辑层的界面状态挂在英雄对象上，英雄重建即作废。
    **界面只活在一个英雄对象的生命期内（一关）**；HUD 要跨关显示就在 `enter_level` / 建英雄后重新 `ui.open`（示例的做法）。
  * mod 被禁用 / 整套 mod 未启用：逻辑层不跑 gfmod，客户端不会收到任何界面消息。
  * 覆盖核对（2026-11-30）：死亡（逻辑层 `CWarrior.Die` 包装，`close_on_death=False` 的界面按声明留着）、换关（客户端 `HeroCtrlMgr.SetHeroCtrl` 前缀 → `CloseAll("hero-ctrl")`，`HeroWar.cs`）、
    结算 / 回大厅 / 断开（`HeroCtrlMgr.ClearHero` / `OutWarClear` 后缀 → `CloseAll("war-end")`）、渲染出错（整屏销毁 + `__error`）、作者回调出错（`on_error="close"`）、
    任何其它卡住的情况（按住 Esc 强制关闭）。客户端单方面销毁（换关 / 离开战斗）时不通知逻辑层：那时逻辑层的英雄对象随之重建或销毁，状态一起作废。
    剩下的口子：逻辑层英雄对象没重建、客户端却走了 `SetHeroCtrl`（没见过）时，逻辑层仍以为开着（`ui.is_open` 为真），之后的事件按令牌对得上照常处理，`ui.open` 会整体重开。
  * 输入屏蔽只在"还有模态界面"时保持：每次打开 / 关闭 / 销毁后 `SyncInput` 按现存界面重算；强制关闭的按键检查在每帧最前面单独一段 `try`，后面任何一步每帧出错也不影响它。
- 出错：渲染任一步抛异常 → 整个界面的根物体销毁、输入屏蔽弹出，记 `GFDIAG ui render-error screen=… <异常>`，并给逻辑层发 `__error` 事件（逻辑层把它记为已关闭）；不会留下拦截鼠标的对象。
  作者回调里的异常见上面"作者回调出错"。

## 6. API 参考

### `@ui.screen(id, modal=True, dim=None, esc_close=True, close_on_death=True, layer=0, on_error="close")`
- `id`：小写字母 / 数字 / 下划线（≤ 32），mod 内唯一；运行时全名 `<mod id>.<id>`（`ui.open` 可写类、`"<id>"`（不重名时）或全名）。
- `dim`：遮罩不透明度，模态缺省 0.6、HUD 0；`layer` 0–9：同时开着多个界面时的上下层（大的在上）。HUD（`modal=False`）的 `esc_close` 恒为 False。
- `on_error`：事件回调抛异常时 `"close"`（缺省：关掉、回调 `on_close(why="logic-error")`）或 `"keep"`（只记日志）。缺省值不写进 `client.json` 的描述（没写 `on_error` 的界面布局哈希与以前的构建相同）。
- 类体：`layout = ui.<控件>(…)`（必填）、`defaults = {…}`（可选，静态缺省数据，与 `ui.open` 的 data 浅合并）、事件方法 `def 名字(cls, ev)`、可选 `on_close(cls, ev)`。
- `on_close` 的 `ev.why`：`esc` / `button`（玩家关）、`force`（按住 Esc 强制关闭）、`death`（死亡）、`logic-error`（回调出错，`on_error="close"`）、`error`（客户端渲染出错）。
  `esc_close=False` 又涉及奖励的界面，在 `on_close` 里把"这次没选"记下来，下次再给（`example_boons` 的做法：手牌留着，下一个房间原样再发）。

### 运行时（逻辑层，主机）
| 函数 | 说明 |
|---|---|
| `ui.open(英雄, 界面, data=None)` | 给这名玩家打开（已开着就整体换成新数据、换新令牌）；返回令牌。data 只能含 str / 数 / bool / None / list / dict |
| `ui.update(英雄, 界面, 增量)` | 浅合并进当前数据并下发增量；没打开返回 False |
| `ui.close(英雄, 界面=None)` | 关一个 / 全部（不调 `on_close`——那是玩家或平台关掉时的回调） |
| `ui.is_open(英雄, 界面)` / `ui.data_of(英雄, 界面)` | 查询（数据是逻辑层保存的那份） |

`英雄` 可以是游戏对象或 `Unit`（`ctx.owner`）。事件回调参数 `ev`：`player`、`hero`、`screen`、`event`、`widget`、`index`、`item`、`value`、`data`、`why`、`update(…)`、`close()`。
同一玩家的事件按到达顺序处理；令牌不符（界面已关 / 重开过）的事件丢弃。

### client.json 的 `"ui"`（SDK 产出，加载器读）
`{"screens": [{"id", "modal", "dim", "esc_close", "close_on_death", "layer", ["on_error"], "layout", "defaults", "hash"}], "sprites": {"game:…": {"atlas", "name", "w", "h", "border"}}, "images": {"mod:…": {"path", "w", "h"}}}`（`on_error` 只在 `"keep"` 时出现）。
`layout` 是规范化的控件树（每个节点 `type` + 给出的参数，与 `_uispec.check_widget` 的输出一致）；`sprites` 另含平台缺省皮肤（`ui.DEFAULT_SPRITES`）。

## 7. 实现

| 层 | 文件 | 内容 |
|---|---|---|
| 规格（两份逐字相同） | `runtime/gfmod/_uispec.py` = `sdk/gfmod_sdk/uispec.py` | 控件与参数表、校验与规范化、事件 / 引用收集、布局哈希、15 位打包 |
| SDK | `sdk/gfmod_sdk/ui.py` | `@ui.screen` 的静态求值、事件方法核对、`game:` / `mod:` 字面量核对与登记 |
| 运行时 | `runtime/gfmod/_ui.py`、`ui.py` | 登记（`ui_screen` 声明种类，进全有或全无的一轮）、按玩家状态、分片下发、包 `cl_cnetwar.C2GSClientEvent` 与 `CWarrior.Die` |
| 加载器 | `loader/ModUiModel.cs`（纯逻辑，`loader.tests/UiTests.cs`）、`ModUi.cs`、`ModUiWidgets.cs` | 分片收齐、绑定、布局、强制关闭计时 `UiHoldClose` 与配置 `UiForceClose`、无响应提示 `UiLogicWatch`、精灵键 `UiSpriteKey`；渲染、输入、提示、导航；精灵取用与原版风格控件（创意工坊的勾选框共用） |

- 加载器收消息：`LaunchTriggerPatch`（`OCAni.SetTrigger` 前缀）里 `gfmod:ui:` 开头的转给 `ModUi.OnTrigger`；不新增补丁目标。
- 渲染：全部界面在一个覆盖层 Canvas（`gfmod_ui`，sortingOrder 200，在创意工坊 250 之下），参考分辨率 1920×1080、按高度匹配；每个界面一个与画布一样大、锚在中心且尺寸显式给出的根，其下节点一律锚在父节点左上角，坐标由 `UiLayout.Arrange`（含 `Fit`）算好（y 向下），根控件放不下时 `localScale` 等比缩小（轴心在左上角）。
- **画布尺寸取 Canvas 自己的 rect，而且等它定好再画**：新建的 Canvas 在 `CanvasScaler` 跑之前 rect 是 0。第一版在同一帧里建 Canvas 并渲染，界面根（拉伸到 0 大小的画布）缩成屏幕中心的一个点，锚在它左上角的窗口于是左上角落在屏幕中心、大半截出屏（实机 2576×1440 截图；HUD 因为晚开、画布已定好而正常）。现在画布没定好时记 `layout-wait` 并下一帧再画；分辨率变化时全部重新排版。按屏幕分辨率算的期望画布尺寸（`UiScale.CanvasSize`）只用来核对（不一致记 `layout-canvas-mismatch`）。
- **旧版 UGUI `Text` 的字体只用动态字体**（输入框 `InputField` 必须用旧版 Text；平台 HUD 的技能栏 / 资源条 / 计时条 / 轮次提示也是旧版 Text，都经 `UiKit.NewText` → `UiKit.FindFont`）：
  非动态（位图）字体的字形是固定像素的贴图，`Text.get_pixelsPerUnit`（0x183b59e70）对它返回 `font.fontSize / 字号`（动态字体返回画布的 `scaleFactor`），
  `Text.GetGenerationSettings`（0x183b58af0）也只给动态字体设字号——字形大小由字体自己的度量决定，不随我们的字号与分辨率走。
  `FindFont` 以前取 `Resources.FindObjectsOfTypeAll<Font>()` 的第一个（顺序随加载顺序变、每台机器不一样）：试玩玩家的机器上取到了游戏的位图数字字体，
  变身后技能栏的充能数（青 0.6/0.95/1）、按键名 "Mouse0 / Mouse1" 里的数字（黄 1/0.85/0.4）、冷却数与"拳意 0/100"（白）被放大成盖住大半个屏幕的色块，边缘是放大的像素台阶；
  形态外只有按键名 "E"（位图数字字体里没有字母）所以看不到。测试机取到的是动态字体，一直没出现。
  现在按固定优先级选：动态且含中文（`Font.HasCharacter('中')`）> 动态，同级按名字（`UiFontPick`，与加载顺序无关）；一个动态字体都没有用内置 Arial；选到含中文的才缓存。日志 `legacy-font`。
  兜底：平台改旧版 Text 的内容一律经 `UiKit.SetText` → `GuardText`——不是动态字体、或字形高度（`preferredHeight` × 画布缩放）超过屏幕高度 25%（`UiOversize`）就隐藏这个 Text，记 `text-oversize`。
- 游戏精灵只经 `DYResourceManager.LoadSubSpriteInAtlas("<图集路径>/<名字>")` 取、按同一个串缓存（`UiSprites.Game` / `UiSpriteKey`，依据见 §4"同名精灵"）；没有图集路径的不取（`sprite-no-atlas`）。mod 图片读文件 `Sprite.Create(…, border)`。
- 平台自己的界面也一样：创意工坊的底板 / 按钮底（`UIbase` / `btn_common2`）改走 `UiSprites.Default`（Common 图集）；自绘关卡进度条（`LevelBarView`）先用正在画的那块原版面板节点上的精灵，
  取不到按图集取（`icon_begin` 在 PanelLoading 与 PanelWarend 两个图集重名，缺省取加载界面的）。只剩创意工坊面板的配置名 `Workshop.PanelSprite`（缺省 `bg_popup`，不在 `res/atlas` 图集清单里）
  按名字在已加载的精灵里找（`UiKit.FindSprite`：不缓存，同名不止一张记 `sprite-ambiguous`）。
- 发事件：`s2cnetwar.C2GSClientEvent(71, Il2CppSystem.Collections.Generic.List<int>)`。滑条在松手时发、输入框在回车时发（轮询，不挂委托）。
- 裁剪方法：`SpriteState` 的构造函数与 `CanvasGroup.interactable` 在游戏里被裁剪（`loader.tests` 的 StrippedCheck 查出），改为取现成的 `spriteState` 改字段、HUD 只用 `blocksRaycasts`。

## 8. 游戏精灵清单的生成与查看

- 生成（游戏更新后）：`python3 modkit/assets/gfassets.py ui-sprites`（要先有资源索引 `gfassets.py index`）→ `modkit/sdk/gfmod_sdk/data/game_sprites.json`（入库）。
  收录：container 在 `res/atlas/` 下的 SpriteAtlas 里打包的全部精灵（多半在依赖包里，按 PPtr 解析），跳过表情（`emoji`）与烘了文字的美术字（`arttext`）。同名精灵可能在多个图集（186 个名字），`game:<图集>/<名字>` 指定（§4）。
- 预览：`gfassets.py ui-sprites --preview <目录>` 另导出每张 PNG 与 `index.html`（按图集分组，金框 = 有九宫格边距）。
- 搜索：`modkit/skills/gfmod-ui/scripts/list_sprites.py <关键字> [--slice] [--atlas common]`。
- 运行时诊断用的另一份清单（当前已加载的 Image，含节点路径）：创意工坊打开时写的 `workshop_sprites_<时间>.txt`（workshop_ui.md）。

## 9. 离线预览

`modkit/skills/gfmod-ui/scripts/preview_screen.py <产物里的 mod 目录> <界面 id> [--data 数据.json] [--sprites 预览目录] [-o 输出.html]`：
按与加载器相同的绑定与布局规则（Python 里的同一套算法）把界面画成 1920×1080 的 HTML，浏览器打开即可看版面、文字换行与数据绑定是否正确。观感（字体、原版精灵的九宫格）以游戏里为准。

## 10. 诊断

客户端（`LogOutput.log`，ASCII 关键字 `GFDIAG ui`）：

| 关键字 | 含义 / 判读 |
|---|---|
| `defs screens=[…]` | 第一次收到界面消息时，从各 mod 的 client.json 读到的界面 |
| `open screen= token= modal=` / `close screen= why=` | 打开 / 关闭（`why`：`logic` 逻辑层关、`esc` / `button` 玩家关、`force` 按住强制关闭、`hero-ctrl` 换关、`war-end` 离开战斗、`reopen`） |
| `force-close-config key= hold= hint=` | 插件加载时读到的强制关闭配置（`key=off` = 关掉；`note=` 写法有问题时按缺省 / 夹到范围） |
| `force-close screen= token= esc_close= key= held= drawn=` | 玩家按住强制关闭了这个模态界面（`drawn=False`：还没画出来就被关了）；随后有 `send … event=__close` 与 `close … why=force` |
| `logic-silent screen= token= event= sent= waited=` | 模态界面上玩家发出事件后逻辑层 30 秒没有任何响应（只提示、不关）：看 `runtime.log` 有没有对应的 `event` / `logic-error` |
| `send screen= event= widget= index= bytes= words=` | 点击等事件已经发出（单机 / 联机都是 C2GSClientEvent 类型 71）；逻辑层没有对应的 `GFDIAG ui event` 说明包没到 / 被丢 |
| `layout-mismatch screen= logic= client=` | 逻辑代码与 client.json 不是同一次构建（重装 mod） |
| `render-error screen= …` | 渲染异常（附堆栈）：整屏已销毁、输入屏蔽已弹出，并给逻辑层发了 `__error` |
| `sprite-unknown ref=` / `image-unknown ref=` | 数据里的引用没在 client.json 登记（源码里没有这个字面量）→ 不取、不触发资源缺失 |
| `sprite-null <图集>/<名字>` / `sprite-error` | 登记过但游戏取不到（图集包没加载成功）；会同时有原版的资源缺失日志 |
| `sprite-no-atlas name=` / `sprite-ambiguous name= loaded=` | 没有图集路径的游戏精灵（不取）/ 按名字找（只有创意工坊面板的配置名）时已加载的同名精灵不止一张（取第一张） |
| `layout screen=WxH canvas=WxH scale= ui= root=(x,y,w,h) fit= screen_rect=(…)` | 每次排版（每个界面每种分辨率最多 10 条）：根控件的画布矩形、缩小倍数与屏幕像素矩形；同时请求 0.5 秒后截图（标签 `ui-<界面 id>`，要 `shot` 标记） |
| `layout-wait` / `layout-canvas-mismatch` | 画布还没定好尺寸（下一帧再画）/ 画布尺寸与按分辨率算的不一致（用画布的） |
| `legacy-font picked= from=loaded\|builtin cjk= candidates= static=[名字(fontSize)…] first=名字(dynamic=…,size=…)` | 旧版 Text（输入框、平台 HUD 的文字）选中的字体；`static=` 是被排除的位图字体；`first=` 是加载顺序里的第一个（旧规则会选它，`dynamic=False` 就是以前满屏色块的那种情况，见 §7）；`cjk=False` 时中文靠系统字体回退 |
| `text-oversize owner= node= reason=oversize\|static-font\|no-font height= limit= text=` | 旧版 Text 的兜底：字形超过屏幕高度 25% / 字体不是动态字体，这个 Text 已隐藏（`owner`：`skillbar` / `resource-bar` / `timerbar` / `round-notice`） |
| `buffered obj=` | 本机英雄号还没对上时到的消息（缓存 5 秒后重放） |
| `msg-bad` / `update-stale` / `open-unknown` | 消息格式坏 / 更新的令牌对不上 / 界面不在任何 client.json |

逻辑层（`runtime.log`）：`register screen= modal= hash= events=`、`open … bytes= chunks=`、`update`、`close … why=`、`close-all`、`event hero= screen= event= widget= index= value=`、
`event-stale`（令牌不符）、`event-unknown`（布局里没有这个事件名）、`event-bad`（解不开）、`client-error`（客户端渲染出错）、
`logic-error screen= event= on_error=`（作者回调异常 + traceback；`on_error=close` 时紧跟 `close … why=logic-error`）。强制关闭在逻辑层是 `event … event=__close value='force'`。

## 11. 实机最可能出问题的点与判据

1. **事件到不了逻辑层**：客户端有 `send`，`runtime.log` 没有 `event` → `s2cnetwar.C2GSClientEvent` 在这个版本里的打包与 `DN_C2GSClientEvent` 的读法不一致，或游戏在别处过滤了类型。先看 `event-bad`（读到了但解不开 = 值被截断，确认 2 字节读法）。
2. **界面消息收不到**：逻辑层有 `open … chunks=`，客户端没有 `open` → `GS2CMonsterActionSM` 对英雄对象没走到 `OCAni.SetTrigger`（形态 / 资源条同一路径，正常应当可以），或 Trigger 名超长被截（看 `msg-bad`）。
3. **开局 / 换关后 HUD 不见**：`enter_level` 时客户端还没有英雄对象 → 有 `buffered` 说明消息到了但本机英雄号未定（5 秒内会重放）；没有就是客户端丢了这个对象的消息，改成稍后再开。
4. **原版精灵取不到 / 观感不对**：`sprite-null`；或九宫格边距不合适（换 `mode="simple"` 或别的精灵）。
   **图对不上（同名别的图集的图）**：构建时有没有"重名"警告——写成 `game:<图集>/<名字>`；加载器已不按名字取，`sprite-null` 之外不应再出现错图。
5. **模态界面关不掉 / 鼠标被锁**：按住 Esc 1.5 秒——日志应有 `force-close screen=…` → `close … why=force`，`runtime.log` 有 `event … __close … 'force'`；输入屏蔽随之弹出。
   没有 `force-close`：看 `force-close-config`（是否 `key=off`）与创意工坊是否开着；有 `force-tick-failed` 说明强制关闭这一段本身出错（附异常）。
   作者回调出错时缺省已经自动关掉（`logic-error … on_error=close` + `close … why=logic-error`）。
6. **逻辑层没响应**：`logic-silent` 出现而 `runtime.log` 没有对应的 `event` → 同第 1 条（事件没到）；有 `event` 没有 `update / close` → 作者回调没改界面（可能是设计如此）。
7. **联机**：未实测。判据：客机点卡片时主机 `runtime.log` 有 `event hero=<客机英雄号>`，客机 `LogOutput.log` 有 `open`，主机自己不弹客机的界面。

## 12. 没做的

- 运行时动态构造布局（只支持构建期的静态布局 + 数据；需要变化的部分用 `repeat` / `visible` / 绑定做）。
- 手柄的摇杆导航（只有方向键 / Tab / 手柄 A、B 键）；输入框用的是 UGUI 旧版 InputField + 游戏的 Font（中文输入取决于该字体）。
- 打开界面时暂停战斗（不暂停；示例在清房间后弹出）。
- 图集（mod 自带图集）：mod 图片一张一个 PNG。
