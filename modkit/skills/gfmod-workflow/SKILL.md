---
name: gfmod-workflow
description: GFMod mod 开发的总流程与规范。新建 mod、写 mod.json、选号（号段总表、查占用与空号）、gfmod build / install / 启动游戏 / 读启动回报与日志、开发控制台 gfmod run（含 -- 参数）、gfmod pack 打包发布与市场接口、创意工坊启用禁用时使用；做任何 GFMod 内容之前先读它。
---

# GFMod 开发总流程

GFMod 是《枪火重生》（Unity 2018.4 IL2CPP）的玩家 mod 工具包，只用于离线单机与全员同 mod 的自建联机。两层：
**逻辑层**——mod 作者写 Python 声明，SDK 编成游戏解释器（Python 3.6）的 pyc，由运行时 `gfmod` 包登记进游戏的表；
**客户端**——BepInEx 插件（`modkit/loader/`）按构建产物 `client.json` 补客户端表、拦资源、做表现。

下文 `gfmod` 指 `modkit/sdk/gfmod`（相对仓库根）；文中的相对路径都相对本文件所在的 `modkit/skills/gfmod-workflow/`。

## 硬规则（所有 skill 共用）

1. **新内容只走"从零"路径，不顶替原版 ID。** mod 内容在任何一层都用自己的号（自己的号段、自己的表行），
   不得让它以原版的 ID 出现（换成原版 `m_SID`、客户端临时换 SID、技能别名、存档 / 战绩里写成原版号、以原版号的身份进表或进池）。
   **借用只限模板、模型、动画、特效 / 表现资源**（例：`@weapon(template=…)` 借外形与动作、`@monster(skeleton=…)` 借模型与动画、导出原版模型再改）。
   克隆式声明 `@hero(base=…)`、`@weapon(base=…)`、`@attack` 已删除（写了构建报错并指向从零写法）；`@monster(base=…)` 变体也不是正式流程，新内容不要用。
2. **新增与修改分开**：新内容自带完整资源；改原版内容用单独的修改声明（如 `@patch_weapon`），不靠"克隆再改"。
3. 装饰器参数必须是**字面量**（SDK 静态读取，不执行你的代码）；写在回调里的数值放文件顶部的表。
4. 逻辑层代码跑在游戏的 **Python 3.6**：不要用 3.7+ 语法（`:=`、`dataclasses`、f-string 里的 `=` 等）；文本 `open` 一律写 `encoding='utf-8'`。
5. 文本字段是 `{语言代号: 文本}`：`SimpleCN`、`TraditionCN`、`English`、`Japanese` …（游戏文本表的后缀）。玩家看到的按同一条回退链选：
   当前语言 → 繁中回退简中 → 字符串写法 → English → SimpleCN → 第一条非空的（mod.json `language_fallback` 可换掉 English → SimpleCN 那段）；
   `gfmod build` 对缺 SimpleCN / English 的文本给"提示："（不报错）。细节：[workshop_ui.md「语言回退」](../../docs/workshop_ui.md)。
6. 单个 mod 在扫描阶段出错（`mod.json` / `client.json` 读不了、必填字段缺失、旧写法、C# 段不合规）只剔出它与依赖它的 mod，其它照常加载（日志 `GFDIAG scan skip`，工坊里状态"解析失败：原因"，勾掉即按目录名禁用）；
   校验冲突（SID / id 重复、依赖缺失或成环、`conflicts`）、C# 插件加载失败、逻辑层加载失败时整套 mod 不启用，游戏按原版运行；原因在 `report.json` 与 `LogOutput.log`。
7. 内容里不要用其它作品的角色名或素材名；用户提供的模型、贴图等素材不入库（产物放被 git 忽略的 `modkit/dev/build/`，或做成 `model.json` 里 `"optional": true` 的包）。

## 新建与构建

```bash
gfmod new mymod                        # 骨架：mod.json + logic/guns.py
gfmod build mymod -o /tmp/out          # -> /tmp/out/mymod/（mod.json、client.json、logic/*.pyc、assets/…）；打印各类登记的号
gfmod install /tmp/out/mymod "<游戏目录>"   # 复制到 <游戏目录>/BepInEx/mods/mymod/（先删旧的）
```

`mod.json` 字段（`id` 必须匹配 `^[a-z][a-z0-9_]*$`）：`id`、`name`、`version`、`author`、`description`、`homepage`（http(s)://）、`preview`（缺省 `preview.png`）、`requires`（依赖的 mod id）、`load_after` / `load_before`（只影响加载顺序，目标未安装时忽略）、`conflicts`（同时启用时整套不启用）、
`csharp`（可选：mod 自带的 C# 插件 `{"assemblies": [...], "nodes": [...]}`，程序集放 `csharp/`，见 `gfmod-csharp`）、
`language_fallback`（可选：本 mod 文本的通用回退语言列表，缺省 `["English", "SimpleCN"]`）、
`min_loader`（可选，一般不写：`gfmod build` 按 mod 实际用到的功能查功能表 `sdk/gfmod_sdk/data/loader_features.json` 推算需要的最低加载器，写进产物 `mod.json` 顶层，构建末行打印"需要加载器: ≥ x.y"；写得更高用写的，写低了构建失败并列出是哪些功能要求的）。
加载器低于 `min_loader` 时这个 mod 显示"需要加载器 ≥ x.y"、只剔出它与依赖它的 mod。详见 [workshop_ui.md「mod.json 元数据」](../../docs/workshop_ui.md)、[workshop_api.md「版本与兼容」](../../docs/workshop_api.md)。
分发的是构建产物；联机按产物文件内容 + 双方的加载器版本与运行时哈希算指纹，双方的包与 GFMod 版本都必须一致（`optional` 资源包除外；平台不同时提示"对方的 GFMod 加载器是 x，本机是 y"）。

选号：先看 [reference/ids.md](reference/ids.md)（号段总表），再用 `scripts/list_ids.py` 查占用、找空号。

## 装机、启动、看回报（测试机）

测试机安全边界：只往游戏目录的 `BepInEx/` 下新增或修改文件；游戏只用 `modkit/dev/win.sh launch / kill` 启停；不动游戏自带文件、其它程序与系统设置。

一条命令（构建 → 等游戏退出 → 安装 → 删回报 → 启动 → 等回报 → 查判据）：

```bash
modkit/skills/gfmod-workflow/scripts/deploy.sh modkit/examples/example_brawler            # 可给多个 mod 目录
modkit/skills/gfmod-workflow/scripts/deploy.sh --loader --game "<SMB 挂载的游戏目录>" mymod  # 连加载器一起重建部署
```

`--loader` 在加载器完整构建成功后才关游戏，不能只凭磁盘上有 DLL 判断成功。选项见 `deploy.sh --help`（`--devtools` 装开发控制台、`--no-launch`、`--wait`、`--keep <日志目录>`）。它复用 `modkit/dev/win.sh`（`deploy / launch / kill / running / cat / exists`；
SMB 读有缓存，刚写的文件用 `win.sh cat` 经 ssh 读）。启动后游戏停在公告页，要用户手动点"确认"进大厅；局内实机检查交给用户。

**启动判据**（`scripts/check_log.py --dir <日志目录> --mods <id,...>` 自动查；排查见 `gfmod-debug`）：
- `BepInEx/gfmod/report.json` 出现且 `ok` 为 true（false 时 `stage` + `error` 是 traceback 原文）；
- `BepInEx/LogOutput.log` 没有 `PATCHFAIL`、`[Error`，没有属于本 mod 的 `GFDIAG res-miss … owner=<id>`、没有 `shader-missing` / `bundle-failed`；
- `BepInEx/gfmod/runtime.log`（逻辑层）没有 `logic-error` / Traceback。

## 开发控制台：`gfmod run`

在运行中的游戏逻辑层执行 Python（调试用；独立插件 `GFMod.DevConsole`，缺省关闭）。装：`modkit/loader/build.sh && modkit/devconsole/build.sh && gfmod install-devtools <游戏目录>`；
开：BepInEx 配置 `Dev.Console = true` 或建空文件 `BepInEx/gfmod/dev_console`，重启游戏；游戏内 F8 打开控制台。

```bash
export GFMOD_GAME_DIR="<游戏目录>"                    # 或每次 --game
gfmod run -c "1 + 1"                                  # 单行：表达式的值回显
gfmod run modkit/skills/gfmod-monster/scripts/spawn_monster.py -- 40101 count=3 dist=10
```

- `--` 之后是**脚本参数**：开发机先写 `exec/args/<名字>.json` 再投递脚本；脚本里用预置的 `arg(位置或名字, 缺省)` 读（按缺省值的类型转 int / float / bool / str；
  `名字=值` 形式按名字取，其余按位置），原始字符串列表在 `ARGS`。没给参数时 `ARGS == []`，`arg` 返回缺省值——所以同一个脚本在 F8 里粘贴也能跑。
- 命名空间跨次保留（像 REPL），`reset()` 清空；预置名只有 `gfmod`、`sys`、`reset`、`arg`、`ARGS`。脚本出错退出码 1，等不到结果（`--timeout`，缺省 30 秒）退出码 2 并撤回投递。
- 各领域的自检 / 调试脚本在对应 skill 的 `scripts/` 里（不带 `#!` 的是游戏内脚本，用 `gfmod run`；带 `#!` 的是开发机工具）。
- 机制与实机判据：[dev_console.md](../../docs/dev_console.md)。

## 打包发布与创意工坊

- `gfmod pack <build/id>... -o <市场目录>`：打成市场 zip（根目录恰好一个 `<id>/`，只允许数据类扩展名，`.py .dll .exe` 等一律拒绝——唯一例外是 C# 插件 `<id>/csharp/*.dll`，
  `ModVersion` 带 `has_csharp`）+ `ModVersion` JSON，并更新索引；
  `gfmod market-index <市场目录>` 重建索引；`gfmod market-serve <市场目录> --port 8787` 是只监听 127.0.0.1 的本机模拟服务端。接口约定 [workshop_api.md](../../docs/workshop_api.md)。
- 游戏内"创意工坊"（主界面"设置"下的入口，热键 `Workshop.OpenKey`，缺省 F6）：列表 / 详情 / 启用禁用（写 `BepInEx/gfmod/mods_enabled.json`，**重启后生效**；
  启用连带依赖，依赖被禁用的 mod 不加载；解析失败的 mod 勾选框照样可用，按目录名禁用）、市场页下载安装。详见 [workshop_ui.md](../../docs/workshop_ui.md)。
- **带 C# 插件的 mod**：自动信任、缺省直接加载（不需要确认），列表里标 `[C#]`；市场安装与其它 mod 一样。**混淆的插件不允许上传**：`gfmod pack` 做混淆检测、命中即失败
  （`gfmod csharp-check --obfuscation` 单独查），服务端用同一份规则加杀毒扫描审核。见 [csharp_plugins.md](../../docs/csharp_plugins.md) §6。

## 按任务读哪个 skill

| 要做的事 | skill |
|---|---|
| 武器（从零模板武器、开火技能、模型、修改原版武器） | `gfmod-weapon` |
| 主动技能 `@skill`、形态 `@mode`、资源条 `@resource` | `gfmod-skill` |
| 英雄（从零）、觉醒、等级被动、英雄模型与动作 | `gfmod-hero` |
| 英雄模型的建模规范、第三人称 / 第一人称骨骼约定 | `gfmod-modeling` |
| 被动 `@passive`、状态 `@state`、`gfmod.fx` 效果函数 | `gfmod-effects` |
| 怪物（全新种类）、怪物技能与 AI | `gfmod-monster` |
| 关卡、地图、幕 | `gfmod-level` |
| mod 自己的界面（多选一、商店、HUD …） | `gfmod-ui` |
| mod 自带的 C# 插件、自定义节点 `node.Custom` | `gfmod-csharp` |
| 日志关键字、故障排查、截图诊断 | `gfmod-debug` |
| 改平台本身（加载器 / 运行时 / SDK） | `gfmod-platform-dev` |

## 脚本

| 脚本 | 做什么 |
|---|---|
| `scripts/deploy.sh` | 装机助手（见上） |
| `scripts/check_log.py` | 读 report.json / LogOutput.log / runtime.log 给出判据结论 |
| `scripts/list_ids.py` | 列 mod 已占用的号、查重号与越界、找空号 |
