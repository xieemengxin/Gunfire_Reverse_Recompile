---
name: gfmod-debug
description: GFMod 出问题时使用——启动回报 report.json ok=false、PATCHFAIL、[Error、资源缺失 GFDIAG res-miss、shader-missing、表行缺失、技能 / 武器 / 怪物 / 英雄不生效、日志诊断关键字 GFDIAG 按模块的总表与判据、截图诊断 shot、ID 普查 survey_ids、mod 自带声音不响（GFDIAG sound、探针 sound_probe）、开发控制台的自检脚本清单与 dump_hero 等调试脚本。
---

# 排查与诊断

先读 `gfmod-workflow`。路径相对 `modkit/skills/gfmod-debug/`。

## 日志在哪

| 文件（游戏目录下） | 内容 |
|---|---|
| `BepInEx/gfmod/report.json` | 逻辑层启动回报：`ok`、`stage`（locate / finder / boot）、`error`（traceback 原文）、各类登记的号 |
| `BepInEx/LogOutput.log` | 加载器（客户端）日志：补表、补丁、资源、`GFDIAG …` |
| `BepInEx/gfmod/runtime.log` | 逻辑层日志：每局登记、`GFDIAG …`、作者代码的异常 |
| `BepInEx/gfmod/round_status.json` | 每一轮（每局）登记的结果；失败时加载器记 `[Error]` 并在局内提示 |
| 游戏自己的 `output_log.txt`（`%USERPROFILE%\AppData\LocalLow\duoyi\Gunfire Reborn\`） | 客户端真实报错（Unity 异常） |

读测试机上刚写的文件用 `modkit/dev/win.sh cat <相对路径>`（经 ssh，SMB 挂载有缓存）；`findstr` 匹配不了中文，搜 ASCII 关键字。

```bash
python3 modkit/skills/gfmod-workflow/scripts/check_log.py --dir <日志目录> --mods mymod      # 启动判据一次查完
python3 modkit/skills/gfmod-debug/scripts/grep_diag.py LogOutput.log runtime.log              # 按"GFDIAG 后两个词"汇总
python3 modkit/skills/gfmod-debug/scripts/grep_diag.py LogOutput.log -k skill -k fire --all   # 只看某几个模块，逐行
```

## 常见故障与判据

| 现象 | 先看 | 常见原因 |
|---|---|---|
| `report.json` 没出现 | `LogOutput.log` 末尾 | 游戏还没过登录；引导代码没送进去；没装任何 mod（逻辑层运行时随 mod 加载） |
| `ok=false` | `stage` 与 `error` 的最后几行 | 号被占用 / 越界、参数不合法（`boot ok=False` 下一行是 traceback）；逻辑层 import / apply 阶段任一 mod 失败整套不启用 |
| 某个 mod 没加载、其它照常 | `LogOutput.log` 的 `GFDIAG scan skip folder= id= status= [need=] reason=`；创意工坊里它的状态与原因 | 扫描阶段只剔出它（与依赖它的，状态"依赖未加载"）：`status=ParseError` = mod.json / client.json 坏、必填字段缺失（原因形如 `mod '<目录>': client.json modes[2].enter 缺失`）、旧写法、C# 段不合规、版本字段格式不对；`status=LoaderTooOld need=x.y` = mod 的 `min_loader`（或结构版本 `gfmod`）高于本机加载器，更新加载器。在工坊里勾掉即按目录名禁用，下次启动不再解析 |
| 联机进不了局，提示 "GFMod: mod 不一致" | 提示原文（主机本地 + 各端 RPC）；两端 `LogOutput.log` 的 `GFDIAG version loader= api= structure= runtime=` 与 `指纹` 行 | "对方的 GFMod 加载器是 x，本机是 y" / "对方的 GFMod 运行时是 …" = 两端平台不同（指纹带加载器版本与运行时哈希），装同一版加载器；"对方缺少 / 多出" = mod 集合不同；"mod 文件内容不同" = 同名同版本但文件不同 |
| 位移 / 跳跃被拉回出生点、技能飞高被打断 | 逻辑层 `runtime.log` 的 `GFDIAG move reject … safe=False … top=`、`bounds-skip`、`bounds-restore` | 位移出了逻辑层的"安全盒"（盒顶 = 区域最高碰撞体的顶，自建地图缺省多留 30 米，`map.json` 的 `bounds` 可调，见 `gfmod-level`）；技能的受控位移期间平台已跳过检查，结束时盒外才拉回；`reject` 且同时刻没有 `bounds-skip` = 位移不在窗口里（写了 `bounds_check=True` 或不是位移节点） |
| `PATCHFAIL <类>: …` | 那一行 | 补丁目标在这个版本里不存在、有重载没写参数类型（平台问题，见 `gfmod-platform-dev`）；只丢掉这一个补丁类 |
| `[Error] … 已被游戏占用` | 那一行 | 号与游戏冲突（武器 / 英雄 / 状态等）：换空号（`list_ids.py --free`） |
| `GFDIAG res-miss path=… owner=<id>` | path 与 via | mod 声明了却拿不到的资源：包名 / 预制体名 / 路径写错、可选包不存在（optional 才允许缺） |
| `shader-missing` / `shader-load` / `shader-bundle-not-loaded` / `shader-asset-missing` | 同一行 | 游戏 shader 取不到（名字不在游戏 shader 表、所在包没载入、包里没有那个资源）；英雄材质的 shader 写在 `model.json` 包条目的 `shader` / `materials` |
| `mod-shader-broken` | 同一行 | mod 注册的 shader（`shaders: [{name: "GFMod/<mod id>/…", file}]`）载入后不可用；构建期的匹配检查见 character_shader_interface.md |
| `shader-source` / `shader-source-missing` / `shader-source-error` | 同一行 | `Shader.Find` 找不到时经游戏资源管理器载入原版资源取 shader 的退路：取到几个 / 没取到 / 出错 |
| `bundle-failed` | 同一行 | 包是别的 Unity 版本打的或损坏 |
| `GFDIAG mat owner=<类型>:<号> role=<角色> …` | 同一行 | 每个模型副本的材质处理汇总（英雄 / 武器 / 怪物 / 地图 / 开火特效共用 ModMaterials）：`missing>0` = 有 shader 没取到（副本待修、下次取用重试，英雄的 `res-hit-<角色>` 行带 `pending=retry`）；`outline=<宽>x<个数> cloned=yes` = 按角色的描边写进了克隆材质；`shield_off=` 关掉了材质上常开的护盾边缘光；`render=` 裁剪 / 半透明；`effects=` 补了效果贴图；`light_probes_off=` 关了光照探针的渲染器数（同原版）；
`profile=[…]` 没有打包贴图的材质按哪个预设写了金属度 / 光滑度；`normalized=[材质.属性:旧->新]` 缺省规范化改了的值（`…:off->on(variant)` 是补齐到 shader 编进去的关键字组合）；`converted=[材质:源->目标]` 打包贴图的转接；`shading_normals=[网格:tangent|color(旧余弦->smooth)]` 给网格写了着色法线（游戏角色 shader 不读 NORMAL 打光）。细节行 `GFDIAG mat shader-missing / shader-load / mat-note …`（英雄是 `hero-scratch …`）。写法见 hero_from_scratch.md 第 7 节「材质声明」 |
| 英雄模型发白 / 描边很粗 / 持枪手变细 / 变身时手伸得很远 | `material-no-maintex`、`shader-props`、`outline`；`gfmod build` 的提示与报错 | 替换模型的常见问题，逐条见 `gfmod-hero` 的 [replace_model.md](../gfmod-hero/reference/replace_model.md)「常见问题」 |
| 表行缺失（客户端查不到某号） | `GFDIAG … table … added N rows`、`client lookup … row=fallback` | 补表的时机没到 / 行没登记；多半先有更早的错误 |
| 技能按了没反应 | `GFDIAG skill bind / press / key refused … blocked= cooling= busy=` → `InitSkill … result=` | 键没绑上、被阻塞、冷却中、被禁止规则拦下 |
| 位移被拉回 | 逻辑层 `GFDIAG move reject … safe=`、`move stop … reason=`、`no dash data`、`logic skill-halt … why=` | 两层速度不一致；场景盒（`safe=False`：普通移动出了看不见的场景盒；@skill 位移期间应该是 `bounds-skip`，没有就是那段写了 `bounds_check=True` 或不是位移节点）；结束时 `bounds-restore … from= to=` 是平台把人拉回盒内（skill_from_scratch.md「位移被拉回」） |
| 作者代码报错 | `runtime.log` 的 `logic-error`（附 traceback） | 回调里的异常平台已吞掉，按 traceback 改 |
| mod 自带的声音不响 / 不跟音量滑条 | `GFDIAG sound mod … result=`；探针 `sound_probe`（下面的标记文件） | `bus-missing` = 游戏混音器分组按名字没找到（看 `sound groups … found=`）；`clip-error` = 文件坏 / 被换过；`limit` = 同时声源满（16 个）；没有这行 = 步骤没执行（`for` 不含本机）或 mod 被旧加载器拒绝（需要 0.8.0） |
| 界面不对 | 截图诊断（下） | — |

## 诊断关键字（按模块）

关键字都是 ASCII，可 grep。含义与判据在各文档的「诊断」一节：

| 模块 | 关键字 | 文档 |
|---|---|---|
| 主动技能 | `GFDIAG skill …`（`register / table / bind / press / InitSkill / node init / node hit / finish why= / logic … / logic-error`） | [skill_from_scratch.md](../../docs/skill_from_scratch.md)「怎么从日志判断每一步」 |
| 控制效果 | `GFDIAG launch / knock / stun / move …` | 同上「平台效果」各节 |
| 移动校验 / 场景边界 | `GFDIAG move reject / stop`（逻辑层拒包、拉回）、`move bounds-skip / bounds-restore / bounds-end / bounds-restore-fail`（受控位移窗口） | 同上「位移被拉回」 |
| 形态 / 准星 | `GFDIAG mode …`、`GFDIAG crosshair …`（按技能状态切换：`crosshair state enter / full / keep / leave`；松手后保持离开的原因 `why=land|end|halt|dead`）；版面：`crosshair layout why=enter-<形态>\|resize\|segments screen= canvas= expected= scale= state= oversize= layers=[名字:宽x高:on\|off:不透明度…]`（进形态、分辨率变化、分段重建各一行）、`crosshair layout-wait`（画布还没定好尺寸，这一帧不画）、`crosshair layer-oversize path= size= limit=`（图层超过屏幕高度 25%，已隐藏）、`crosshair layout-error what=`（算出非有限数，整个准星这一帧不画）；pips 样式：`crosshair pips-fit k= screen= n= box= limit=`（整个准星按屏幕缩小的系数，k < 1 = 屏幕较短边的 25% 放不下）、`crosshair pip-lost i= left=`（开一枪那一段收缩暗掉）、`crosshair pip-gained i= left=`（恢复满一格闪光） | 同上「形态与按键覆盖」「形态准星」 |
| 平台 HUD 的文字（技能栏 / 资源条 / 计时条 / 轮次提示 / 输入框） | `GFDIAG ui legacy-font picked= from=loaded\|builtin cjk= static=[…]`（旧版 Text 选中的字体；`static=` 是被排除的位图字体）、`GFDIAG ui text-oversize owner= node= reason=oversize\|static-font height= limit=`（字形超过屏幕高度 25% / 不是动态字体，已隐藏）；屏幕上出现大块模糊色块时先看这两条 | [mod_ui.md](../../docs/mod_ui.md)「实现」「诊断」 |
| 仪表量（两层对照） | 客户端 `GFDIAG skill gauge-predict sid=… at=release 名字=值(输入=…)`；逻辑层 `GFDIAG skill logic gauge-input … height=…`、`skill logic gauge … value=…` | skill_from_scratch.md「仪表量」 |
| 武器开火 | `GFDIAG fire …`、`GFDIAG wdamage …` | [weapon_fire.md](../../docs/weapon_fire.md)「诊断」 |
| mod 自带的声音 | `GFDIAG sound mod sid= clip= bus= space= group= at= result=played\|clip-error reason=…\|bus-missing\|limit count= voices=`（`bus-missing` = 游戏 MasterBUS 混音器的分组按名字没找到，这次不播；`limit` = 同时声源满了；`clip-error` 的 reason 同构建期的 WAV 错误代号，另有 `missing` / `set-data`）、`sound clip-load`（第一次解码）、`sound groups … found=N [分组…]`、`sound stop-all why=`；探针 `sound probe …`（下面的标记文件） | [skill_from_scratch.md](../../docs/skill_from_scratch.md)「mod 自带的声音」 |
| 武器界面 | `GFDIAG bag-data / bag-page …` | [weapon_ui.md](../../docs/weapon_ui.md) |
| 英雄 | `GFDIAG hero-scratch …`、`hand …`、`hand-anim …`、`war-begin / war-end / war-hero-set` | [hero_from_scratch.md](../../docs/hero_from_scratch.md) 第 13 节 |
| 英雄材质 shader | `GFDIAG hero-scratch shader-load / shader-missing / shader-bundle-not-loaded / shader-asset-missing / mod-shader-broken / shader-source`、`shader-props … moved=`（同义属性搬到 `_MainTex` / `_Color`）、`material-no-maintex`（底色贴图为空 → 白色）、`show-home` / `team-body` / `mat-<角色>`（展示模型的实例材质取值：底色贴图、`_Color`、`_EnableShield`、自发光、关键字）、`GFDIAG mat-diff / mat-lit / mat-sample / mat-mesh / mat-env / mat-comp / mat-exp`（与原版身体材质逐项对比、光照属性完整取值、网格 UV 与贴图采样、法线 / 绕序 / 着色法线通道 tangent_cos color_cos、光照环境、
组件树与 MaterialPropertyBlock 对比、对照实验；加载器配置 `[Diag] ModShadingNormals` / `ShowHomeSwapVanillaMaterial` / `ShowHomeVanillaKeywords`，replace_model.md 常见问题 1b / 1c）、`mat-note`（裁剪退成半透明、覆盖的属性不存在等）、`matctrl-mod / matctrl-names`（MaterialCtrl 白名单） | hero_from_scratch.md 第 7 节「材质与 shader」、[character_shader_interface.md](../../docs/character_shader_interface.md) |
| 觉醒 | `GFDIAG awaken …`、`awaken-panel …` | 同上第 10 节 |
| 被动 / 状态 | `GFDIAG passive …`、`GFDIAG state …`、`GFDIAG fx overshield …` | [passive_and_state.md](../../docs/passive_and_state.md) §9 |
| 怪物 | `GFDIAG mai …`、`GFDIAG mskill …`、`GFDIAG monster row … data_sid= tier= kill_line_up= immune_kill=`、`GFDIAG monster flaw-row sid=…`（声明了破绽）；逻辑层种类表用 `check_monster.py` 看 | [monster_from_scratch.md](../../docs/monster_from_scratch.md)「诊断」 |
| 怪物模型 | `GFDIAG monster model-row sid= model= motion=<号>\|none(scratch) …`（body / client 写到自己的 modeldata 行）；从零的模型 `GFDIAG monster-scratch model-row / res-roles / res-hit-<角色> / res-<入口>-<角色> -> mod prefab\|MISSING / res-missing-<角色> / bundle-failed / res-error`、`GFDIAG mat owner=monster:<模型号> role=<角色>` | [monster_modeling.md](../../docs/monster_modeling.md) 第 9 节 |
| 资源 | `GFDIAG res-miss / res-error / res-preload / res-pool`、`integrity-warning suppressed` | [workshop_ui.md](../../docs/workshop_ui.md)「"检测到资源缺失！"提示的来源」 |
| 自定义幕（结算显示） | `GFDIAG act-settle label / schedule / label=missing`（替换了什么、来源） | [act_tables.md](../../docs/act_tables.md)「结算界面显示 mod 幕名」 |
| mod 自定义界面 | `GFDIAG ui …`（客户端 `defs / open / close why= / send / layout-mismatch / render-error / sprite-unknown / sprite-null / buffered / force-close / logic-silent`；逻辑层 `register / open / event / event-stale / logic-error on_error=`） | [mod_ui.md](../../docs/mod_ui.md)「诊断」 |
| 创意工坊 | `GFDIAG workshop …`（`init … skipped=`、`mod id= folder= status= msg=`） | [workshop_ui.md](../../docs/workshop_ui.md)「诊断」 |
| 扫描 / 单个 mod 出错 | `GFDIAG scan skip folder= id= status=ParseError 或 LoaderTooOld [need=] reason=`（加载器，警告级：只剔出这个 mod 与依赖它的） | [workshop_ui.md](../../docs/workshop_ui.md)「单个 mod 出错」 |
| 版本 / 联机握手 | 加载器启动时 `GFDIAG version loader= api= structure= runtime=`；市场 `GFDIAG workshop game-version '…'`；逻辑层拒绝进局的提示（`_netcheck`） | [workshop_api.md](../../docs/workshop_api.md)「版本与兼容」 |
| C# 插件 | `GFDIAG csharp …`：`load / mod-loaded / mod-failed / plugin-loaded / patch / PATCHFAIL … （mod … 插件 …）/ inject / bepinplugin / error … where= / event … / send / recv / node-start / node-end why= owned= destroyed= leaked= / node-leak / node-abort / behaviour-update / behaviour-died / node-missing / unloaded / reload`；逻辑层 `GFDIAG csharp hit … dealt= / hit-stale / hit-cap / hit-reject / msg-nohandler / logic-error` | [csharp_plugins.md](../../docs/csharp_plugins.md) §10、§13 |
| 开发控制台 | `console: <名字> ok|error`（runtime.log） | [dev_console.md](../../docs/dev_console.md)「实机判据」 |

## 标记文件（建在 `BepInEx/gfmod/` 下，空文件即可）

- `shot`：游戏定时截图到 `BepInEx/gfmod/shots/`——界面问题先自己看图（用完删掉）。
- `survey_ids`：导出客户端全部表的 ID 占用（`client_ids.json`）。
- `dev_console`：开启开发控制台（重启游戏后生效）。
- `csharp_reload`：每行一个 mod id（`*` = 全部）：停用并重新加载这些 mod 的 C# 插件，结果写 `csharp_reload.result`（`gfmod csharp-reload` 用它；注入过 il2cpp 类型的会被拒绝）。
- `sound_probe`：mod 自带声音的探针（启动游戏前建好才启用；游戏就绪（进大厅）时先跑一遍，之后每改写一次这个文件再跑一遍，第一行可写 bus：`skill` / `weapon` / `monster` / `voice` / `ui`，缺省 `skill`）。列出监听器（`sound probe listener …`）、游戏 MasterBUS 混音器的分组（`group name=… found=yes|no`）与音量参数（`mixer-param SFXVolume=…dB`）、Master Audio 总线与分组的对应（`master-audio bus= mixer-group=`），再播三声 440 Hz 测试音：2D、镜头前方 2 米、前方 20 米（`tone=… result=played` 与 0.2 秒后的 `isPlaying=`）。结果另写 `sound_probe.result`。判据：分组全是 `found=yes`、三声都听得到；拖"音效"滑条后再改写文件，`SFXVolume` 与响度跟着变，滑到 0 无声。

## 开发控制台脚本

`gfmod run <脚本> --game <游戏目录> [-- 参数]`（用法见 `gfmod-workflow`）。本 skill 的通用脚本：

| 脚本 | 做什么 |
|---|---|
| `scripts/dump_hero.py` | 打印当前英雄对象的 `m_*` 属性 |
| `scripts/repl_style.py` | 定义 `latest_hero()`，之后 `gfmod run -c "latest_hero().m_ID"` 直接用（命名空间跨次保留） |

各领域的自检脚本：`gfmod-weapon/scripts/`（`check_weapon_fire`、`drop_weapon`）、`gfmod-skill/scripts/`（`check_skill_category`）、
`gfmod-hero/scripts/`（`check_scratch_hero`、`check_awakens`、`grant_awaken`）、`gfmod-effects/scripts/`（`check_effects`、`grant_passive`、`add_state`）、
`gfmod-monster/scripts/`（`spawn_monster`、`check_monster`、`list_monsters`）。自己写脚本时取当前对局 / 英雄：

```python
import cl_framegame
game = cl_framegame.GetGame(max(cl_framegame.GetAllGame()))
hero = game.m_WarMgr.GetHeroByPlayer(sorted(game.GetRealPlayers())[0])
```

开发机工具（带 `#!`）：`scripts/grep_diag.py`、`gfmod-workflow/scripts/check_log.py`。
