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
参考分辨率 1920×1080，等比缩放（`CanvasScaler` match 0.5，同创意工坊）。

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
| `countdown` | `seconds`、`format`（`{s}` 秒、`{mm}:{ss}`）、`on_end`、`font_size`、`color` | 倒计时，到 0 发 `on_end` |
| `spacer` | — | 排列里占位 |
| `repeat` | `items`、`template` | 按数据列表展开（见 §2） |

## 4. 资源引用

- **游戏精灵** `game:<名字>` 或 `game:<图集>/<名字>`：只能用**清单里有的**（`modkit/sdk/gfmod_sdk/data/game_sprites.json`，80 个图集、约 4000 个名字，带尺寸与九宫格边距）。
  依据：客户端取图集精灵只有 `DYResourceManager.LoadSubSpriteInAtlas("<图集路径>/<名字>")`（IDA `0x181388580`：`Load(图集路径, SpriteAtlas)` → `GetSprite(名字)`），
  **取不到会 `LoseResource` + 错误日志，并触发大厅"检测到资源缺失"提示**——所以 SDK 构建期逐个核对，加载器只取 `client.json` 里登记过的名字。
  清单生成：`python3 modkit/assets/gfassets.py ui-sprites [--preview <目录>]`（离线读资源包里 `res/atlas/*` 的 SpriteAtlas，跳过表情与美术字图集；`--preview` 另导出每张 PNG 和 `index.html` 预览页）。
- **mod 图片** `mod:<mod 目录内的相对路径>`（PNG / JPG）：构建期核对存在、读尺寸，随产物带上；九宫格边距写在参数旁：`ui.image(src="mod:assets/ui/frame.png", border=[12, 12, 12, 12], mode="sliced")`。
- **凡是逻辑代码里出现的 `"game:…"` / `"mod:…"` 字符串字面量**（不止 layout 里的，数据里要用的图标也算）都在构建期核对并登记进 `client.json` 的 `ui.sprites` / `ui.images`；运行时数据里出现没登记的引用，客户端不取（不触发资源缺失），记 `GFDIAG ui sprite-unknown`。
- 字体：`font="bold"` / `"normal"` / 游戏已加载的 TMP 字体名（`Art_font SDF`、`FZSSKS SDF` …；取不到退回正文字体）。

## 5. 输入与生命周期

- `modal=True`（缺省）：全屏遮罩（`dim`，缺省 0.6）挡住下面的点击，`ModalInput.Push("gfmod_ui")` 屏蔽游戏输入、显示鼠标；关掉最后一个模态界面时 `Pop`。
  `esc_close=True`（缺省）时 Esc / 手柄 B 键（`JoystickButton1`）关闭并回调 `on_close(cls, ev)`（`ev.why == "esc"`）；为 False 时 Esc 不关（必须在界面里做选择）。
  键盘 / 手柄：方向键或 Tab 在可点控件间移动高亮，回车 / 空格 / 手柄 A 键（`JoystickButton0`）点击——至少不会卡死在模态界面里。
- `modal=False`：HUD 小部件。不建遮罩、不屏蔽输入、**所有图形都不接收射线**（不拦鼠标）；悬停提示改用每帧按鼠标位置命中矩形（鼠标可见时才有，例如打开背包或别的界面时）。
- 自动关闭：
  * 英雄死亡：逻辑层包 `CWarrior.Die`，`close_on_death=True`（缺省）的界面关闭并回调 `on_close`（`why="death"`）。
  * 换关 / 结算 / 回大厅：客户端在本机英雄重建（`SetHeroCtrl`）与离开战斗（`ClearHero` / `OutWarClear`）时销毁全部界面并弹出输入屏蔽；逻辑层的界面状态挂在英雄对象上，英雄重建即作废。
    **界面只活在一个英雄对象的生命期内（一关）**；HUD 要跨关显示就在 `enter_level` / 建英雄后重新 `ui.open`（示例的做法）。
  * mod 被禁用 / 整套 mod 未启用：逻辑层不跑 gfmod，客户端不会收到任何界面消息。
- 出错：渲染任一步抛异常 → 整个界面的根物体销毁、输入屏蔽弹出，记 `GFDIAG ui render-error screen=… <异常>`，并给逻辑层发 `__error` 事件（逻辑层把它记为已关闭）；不会留下拦截鼠标的对象。
  作者回调里的异常记 `GFDIAG ui logic-error`（带 traceback）后吞掉。

（API 参考、诊断与实机判据见后文各节。）
