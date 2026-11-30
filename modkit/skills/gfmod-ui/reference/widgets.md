# 控件速查

规范正文（参数含义、默认皮肤、布局规则、通道依据）在 [mod_ui.md](../../../docs/mod_ui.md)；这里是写界面时的速查。所有控件都是 `ui.<名字>(参数=值, …)`，参数都写成 名字=值。

## 公共参数

`id`（事件带回的控件名）、`anchor`（`center` `top` `bottom` `left` `right` `top_left` `top_right` `bottom_left` `bottom_right` 或 `[x, y]`）、`pivot`、
`pos=[x, y]`（画布单位，y 向上；画布按高度匹配：1080 高、宽随屏幕比例）、`size=[w, h]`（`<= 0` = 父容器内宽 / 高加这个数；根控件放不下时整体等比缩小）、`visible`、`tooltip`、`alpha`。在 `row` / `column` / `grid` 里 `anchor` / `pos` 不起作用（由排列决定）。

## 容器

| 写法 | 说明 |
|---|---|
| `ui.window(title=, children=[…], size=, close_button=, draggable=, padding=, layout=)` | 原版边框底（`bg_inframe_1`）+ 金色标题；内容区去掉边框 36 与标题 72 |
| `ui.panel(children=, bg=, color=, layout="none"/"h"/"v"/"grid", spacing=, padding=, align=, justify=, cols=, cell=, clip=, on_click=)` | 通用容器 |
| `ui.row(…)` / `ui.column(…)` / `ui.grid(…)` | `panel` 的横排 / 竖排 / 网格写法；`justify` 主轴（start / center / end），`align` 交叉轴（缺省 center） |
| `ui.scroll(children=, layout="v"/"h"/"grid", …)` | 滚动区（滚轮 / 拖动），内容大小按排列自动算 |
| `ui.tabs(tabs=[{"text": …, "children": […]}], value=, on_change=)` | 页签，客户端本地切换 |
| `ui.repeat(items="键", template=控件)` | 按数据列表展开；模板里 `{字段}` 取列表项，`{index}` / `{n}` 是下标 |

## 叶子控件

| 写法 | 事件（ev.value） |
|---|---|
| `ui.text(text=, font_size=26, color=, align=, valign=, bold=, outline=颜色, shadow=, wrap=True, rich=True, font=)` | — |
| `ui.image(src=, color=, mode="simple"/"sliced"/"tiled"/"filled", fill=0..1, fill_dir=, keep_aspect=, border=[l,b,r,t], on_click=)` | on_click |
| `ui.button(text=, on_click=, style="game"/"plain"/"image", src=, icon=, enabled=)` | on_click |
| `ui.checkbox(text=, value=, on_change=)` / `ui.toggle(…)` | on_change（新的 True / False） |
| `ui.radio(options=[文本 或 {"value", "text"}], value=, on_change=, direction="h"/"v")` | on_change（选项的 value，缺省下标） |
| `ui.slider(min=, max=, value=, step=, on_change=, show_value=)` | on_change（松手时的值） |
| `ui.input(text=, placeholder=, max_len<=120, on_submit=)` | on_submit（文字，回车提交） |
| `ui.dropdown(options=, value=, on_change=)` | on_change（选项的 value） |
| `ui.progress(value=, max=, color=, bg=, fill_src=, text=)` | — |
| `ui.icon(src=, badge=, badge_color=, frame=, color=, on_click=)` | on_click |
| `ui.card(title=, desc=, icon=, badge=, color=, frame=, selected=, enabled=, on_click=)` | on_click |
| `ui.countdown(seconds=, format="$s"/"$mm:$ss"/"$t", on_end=)` | on_end（到 0 一次） |
| `ui.spacer(size=)` | — |

## 回调参数 ev

`ev.player`（发事件的玩家英雄，游戏对象）、`ev.hero`（门面 Unit）、`ev.screen`、`ev.event`、`ev.widget`（控件 id）、`ev.index` / `ev.item`（repeat 里的下标与那一项，取自逻辑层自己的数据）、
`ev.value`、`ev.data`（这名玩家这个界面的当前数据）、`ev.why`（`on_close`：`esc` / `button` / `force`（按住 Esc 强制关闭）/ `death` / `logic-error`（回调出错，`@ui.screen(on_error="close")` 缺省）/ `error`（客户端出错））；`ev.update(…)`、`ev.close()`。

## 常用原版精灵（都在清单里）

`btn_common2` / `btn_common2_selected`（按钮）、`btn_common_close`（关闭）、`toggle_common` + `icon_checkmark`（勾选）、`bg_inframe_1` / `bg_taskframe`（窗口底，九宫格）、
`bg_weaponitem_frame` / `img_itemframe_2px`（白色描边框，可染色）、`frame_selected`（选中角框）、`slider_bg_setting` / `slider_bar_setting` / `slider_btn_setting`（滑条）、
`btn_dropdown` / `btn_dropdown_arrow`、`tab_selected`、`UIbase`（纯色九宫格，可染色）。找别的：`scripts/list_sprites.py <关键字>`。
