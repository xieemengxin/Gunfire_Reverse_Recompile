---
name: gfmod-ui
description: 给 GFMod 做 mod 自己的界面时使用——gfmod.ui 的 @ui.screen 声明式控件树（window / panel / row / column / grid / scroll / tabs / text / image / button / checkbox / toggle / radio / slider / input / dropdown / progress / icon / card / countdown / repeat）、数据绑定与按玩家 ui.open / update / close、事件回调、模态与 HUD、游戏精灵 game:名字 与 mod 图片 mod:路径、游戏精灵清单的查找与预览、界面的离线预览与自检脚本、多选一强化示例 example_boons。
---

# mod 自定义界面（`gfmod.ui`）

先读 `gfmod-workflow`。路径相对 `modkit/skills/gfmod-ui/`。**规范正文在 [mod_ui.md](../../docs/mod_ui.md)**（通道依据、控件、资源、生命周期、诊断）；控件速查 [reference/widgets.md](reference/widgets.md)。
示例：`modkit/examples/example_boons`（清房间后三选一卡片、三档稀有度、重抽、HUD 图标 + 悬停说明；秘纹是 `@passive`，见 `gfmod-effects`）。

## 最小示例

```python
from gfmod import on, passive, ui

@ui.screen(id="shop", esc_close=True)                  # modal=True（缺省）：遮罩 + 屏蔽游戏输入 + 显示鼠标
class Shop:
    defaults = {"title": {"SimpleCN": "补给"}}
    layout = ui.window(title="{title}", size=[900, 560], children=[
        ui.grid(anchor="top", size=[0, 360], cols=3, spacing=20, justify="center", children=[
            ui.repeat(items="goods", template=ui.card(title="{name}", desc="{desc}", icon="{icon}", color="{color}", size=[240, 320], on_click="buy")),
        ]),
        ui.checkbox(id="auto", text="自动购买", value="{auto}", on_change="auto", anchor="bottom_left"),
        ui.button(text="离开", on_click="leave", anchor="bottom_right"),
    ])

    def buy(cls, ev):                # 事件名 = 方法名（构建期核对）；ev.item 是被点的那一项（取自逻辑层自己的数据）
        ev.update(goods=[g for g in ev.data["goods"] if g is not ev.item])

    def auto(cls, ev):
        pass                         # ev.value：新的 True / False

    def leave(cls, ev):
        ev.close()

ICONS = ["mod:assets/ui/potion.png", "game:icon_checkmark"]   # 数据里要用的图片也写成字面量：SDK 构建期核对并登记

@passive(sid=18690, name={"SimpleCN": "补给"})
class Supply:
    @on("level_cleared")
    def open_shop(cls, ctx):
        ui.open(ctx.owner, Shop, {"goods": [...], "auto": False})   # 只给这名玩家开
```

## 规则

- **静态布局 + 运行时数据**：`layout` / `defaults` 只能用 `ui.*` 控件、字面量、模块顶层常量与 + - * /（SDK 不执行代码，静态求值写进 `client.json`）；列表用 `ui.repeat`，不能写推导式。
  运行时 `ui.open(英雄, 界面, data)` / `ui.update(英雄, 界面, 增量)` / `ui.close(英雄, 界面=None)` / `ui.is_open` / `ui.data_of` 只下发数据（json → zlib → base64 分片，每片 ≤ 210 字节；压缩后上限约 36 KB）。
- **绑定**：参数整串写 `"{键}"` 取数据里那个值（任意类型，可绑 `value` / `enabled` / `visible` / `color` / `src`…），字符串里夹 `{键}` 是插值，`{{` 转义；文本可以是 `{语言: 文本}`。
- **资源**：游戏精灵只能用清单里的名字（`game:<名字>` 或 `game:<图集>/<名字>`，清单外的名字会让游戏记"资源缺失"，所以构建期就报错）；mod 图片 `mod:<mod 目录内相对路径>.png`（九宫格写 `border=[左, 下, 右, 上]`）。
  **同名精灵**（186 个名字在多个图集里，如 `1001` 在 pet / monster / weaponicon）：没写图集时构建警告并列出候选、取清单里的第一个——要哪一张就写 `game:weaponicon/1001`；图集写错构建报错。加载器只按"图集路径/名字"取。
  逻辑代码里任何这两种写法的字符串字面量都会被核对并登记——运行时拼出来的、源码里没出现过的引用，客户端不取（`GFDIAG ui sprite-unknown`）。
- **事件**：控件的 `on_click` / `on_change` / `on_submit` / `on_end` 写方法名；可选 `on_close(cls, ev)`（`ev.why` = `esc` / `button` / `force`（按住 Esc 强制关闭）/ `death` / `logic-error`（回调出错）/ `error`（客户端出错））。回调跑在主机的逻辑层，`ev.player` 是发事件的玩家；
  只信任 `ev.index` / `ev.item`（取自逻辑层自己保存的数据）与自己记的状态，**不要把客户端发来的 value 当成已校验的选择**（示例里只认这次发出去的牌）。
- **回调出错**：`@ui.screen(on_error="close")`（缺省）——事件回调抛异常时平台关掉这个界面、记 `logic-error`、回调 `on_close(why="logic-error")`；`on_error="keep"` 只记日志、界面留着。
- **模态与 HUD**：`modal=False` 是 HUD：不屏蔽输入、所有图形不接收射线（不拦鼠标），悬停提示只在鼠标可见时出现。`esc_close=False` 的模态界面玩家要在界面里做选择，
  但**任何模态界面都能按住 Esc 1.5 秒强制关闭**（加载器配置 `[Ui] ForceCloseKey`，右下角有淡提示，`ForceCloseHint` 可关），之后照常 `on_close(why="force")`。
  所以带奖励的 `esc_close=False` 界面要在 `on_close` 里把"这次没选"记下来、下次再给（`example_boons`：手牌留着，下一个房间原样再发，不白送重抽也不吞奖励）。
- **生命周期**：界面挂在英雄对象上——死亡时关 `close_on_death=True`（缺省）的界面；**换关重建英雄、结算、回大厅时客户端全部销毁**，HUD 要在 `enter_level` 时重新 `ui.open`（示例的做法，客户端加载完地图后才发）。
- **联机**：每个玩家各自的界面与回调；点击经原版 C2S 包 `C2GSClientEvent`（类型 71）到主机。界面消息挂在目标玩家的英雄上广播到场景，各客户端只处理本机英雄的。
- **坐标与缩放**：画布单位，按高度匹配——画布永远 1080 高、宽随屏幕比例（超宽屏更宽）；`anchor` 决定贴哪条边 / 居中，`pos` 是相对锚点的偏移（y 向上）。根控件放不下（窄屏）时整体等比缩小并夹在屏幕内；所以窗口宽度尽量 ≤ 1408（4:3 下也不缩），HUD 用边上的锚点。`preview_screen.py --screen-size 3440x1440` 可离线看不同比例。
- 控件 id、界面 id：小写字母 / 数字 / 下划线；同一 mod 内界面 id 唯一（运行时全名 `<mod id>.<界面 id>`）。

## 工具

```bash
python3 modkit/skills/gfmod-ui/scripts/list_sprites.py check --slice              # 查游戏精灵（名字、尺寸、九宫格边距、图集）
python3 modkit/assets/gfassets.py ui-sprites --preview /tmp/sprites                 # 重新生成清单并导出全部精灵 PNG + index.html 预览页（要游戏资源包）
gfmod build modkit/examples/example_boons -o /tmp/out
python3 modkit/skills/gfmod-ui/scripts/preview_screen.py /tmp/out/example_boons pick --data cards.json --sprites /tmp/sprites -o /tmp/pick.html   # 离线版面预览
gfmod run modkit/skills/gfmod-ui/scripts/check_ui.py                                # 游戏内：登记的界面、各玩家打开着的界面
gfmod run modkit/skills/gfmod-ui/scripts/check_ui.py -- example_boons.hud data='{"boons": []}'   # 给第一个玩家打开一个界面
```

实机看界面：建 `BepInEx/gfmod/shot` 标记文件定时截图（`gfmod-debug`）。

## 诊断

客户端 `LogOutput.log`：`GFDIAG ui layout screen= canvas= scale= root= fit= screen_rect=`（排版结果，另自动截图 `ui-<界面>`）、`layout-wait`、`defs / open / close why= / send / layout-mismatch / render-error / sprite-unknown / sprite-null / sprite-no-atlas / sprite-ambiguous / image-unknown / buffered / msg-bad / update-stale`、
`force-close-config / force-close screen= held=`（按住强制关闭）、`logic-silent screen= event= waited=`（发出事件后逻辑层 30 秒没响应，只提示不关）；
逻辑层 `runtime.log`：`GFDIAG ui register / open / update / close why= / event / event-stale / event-unknown / event-bad / client-error / logic-error on_error=`。判读见 mod_ui.md「诊断」。
