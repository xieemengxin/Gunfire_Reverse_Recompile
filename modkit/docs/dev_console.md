# 开发控制台：在运行中的游戏里执行任意 Python

给 mod 开发者调试 / 快速试验用：在游戏的逻辑层（本机进程里的 Python）执行你自己写的代码。
它**只提供"执行"**，不预置任何替你做事的函数（发武器、刷怪之类请自己写，看 `examples/dev_scripts/`）。

范围：只在 GFMod 自身生效的场合可用（离线单机、全员装同一套 mod 的自建联机），只作用于本机逻辑层；
走的是游戏自带的 `CallPyFunc("cl_interface.UpdateLogicScriptByteCode", ...)` 送码通道，不做注入 / 隐藏 / 对抗检测之类的事。

## 开启（缺省关闭）

任选其一，然后重启游戏：

- BepInEx 配置 `Dev.Console = true`（热键另有 `Dev.Hotkey`，缺省 F8）；
- 在 `BepInEx/gfmod/` 下放一个空文件 `dev_console`（与 `shot`、`survey_ids` 标记文件同一做法）。

开启时启动日志有一行"开发用脚本执行口已开启"。至少要装一个 mod（逻辑层运行时随 mod 加载）。关闭时运行时拒绝执行任何投递。

## 三种用法

游戏的解释器**没有 compile，只能执行已编好的字节码**，所以源码一律先经 recompiler 编译：

1. **开发机命令行**（在开发机编译，游戏机只需有这套目录，可以是挂载的网络盘）：

   ```
   gfmod run 脚本.py --game <游戏目录>        # 或设环境变量 GFMOD_GAME_DIR
   gfmod run -c "1 + 1"                       # 一行代码；是表达式就打印它的值
   ```
   编成字节码，投到 `BepInEx/gfmod/exec/<时间戳>-<进程号>.pyc`（先写 `.tmp` 再改名），等 `exec/out/<同名>.txt`（输出与异常 traceback），打印；
   脚本出错退出码 1，等不到结果（默认 30 秒，`--timeout`）退出码 2，并提示可能原因（游戏没运行 / 没开启 / 没装 mod / 目录不对），同时撤回这次投递。
   结果每次用新文件名，不覆盖，避免网络盘的内容缓存。

2. **游戏机上拖放**：先在开发机运行一次 `gfmod install-devtools <游戏目录>`，把 Windows 版编译器复制到 `BepInEx/gfmod/tools/`。
   之后把 `.py`（或已编好的 `.pyc`）放进 `BepInEx/gfmod/exec/`，加载器用本机编译器编译（语法错误原样写进 `exec/out/<名字>.txt`），再执行。
   没装工具时 `.py` 会得到"未安装开发工具，运行 gfmod install-devtools"的提示；`.pyc` 与 `gfmod run` 不受影响。

3. **游戏内控制台**（F8）：输入框 + 最近 14 行输出。回车执行，Shift+回车换行（多行），上下键翻历史，Esc / F8 关闭。
   输入写进 `exec/<名字>.py` 走上面第 2 条的流水线（所以也需要 install-devtools）；单行输入若是表达式，会回显它的值。
   注意：面板打开时游戏仍在收键盘，打字会同时触发游戏按键。

## 执行方式与限制

- 加载器每 0.5 秒看一眼 `exec/`，有待执行的 `.pyc` 就送一段固定的小引导（`exec_poll`），它调运行时的 `gfmod._console.poll()`：
  逐个执行 `.pyc`，结果写 `exec/out/`，文件移到 `exec/done/`。**脚本本身走磁盘，不经送码通道，多大都一样**；
  通道本身实测可送 1.4 MB 的 base64。逻辑层初始化完成、mod 运行时加载完（`report.json` 出现）之前不送，之后（大厅 / 局内）都可以。
  引导送了 3 次仍没被取走的文件会被放弃并记日志。
- 代码在模块级 `exec(code, 命名空间)` 执行，所以推导式 / 嵌套函数都正常（不是引导那种"函数体内 exec"的环境）。
- 命名空间**跨次保留**（像 REPL）：上一段定义的变量 / 函数下一段还在；`reset()` 清空。预置的只有 `gfmod`、`sys`、`reset`，其余自己 `import`
  （例如 `import cl_framegame`；游戏的顶层模块都可直接 import）。
- 输出：`print` / stdout / stderr 被捕获（最多 64K 字符），异常带完整 traceback；表达式回显见上（`-c` 与面板的单行输入）。
- 脚本很慢会卡住游戏（逻辑层是单线程）。

## 例子

`examples/dev_scripts/`（文档性质的样例，不属于平台 API）：

| 脚本 | 做什么 |
|---|---|
| `dump_hero.py` | 打印当前英雄对象的 `m_*` 属性 |
| `list_monsters.py` | 列出英雄所在场景活着的怪 |
| `repl_style.py` | 定义 `latest_hero()`，之后 `gfmod run -c "latest_hero().m_ID"` 直接用 |

取当前对局 / 英雄的写法（来自逻辑层 `cl_framegame.py`、`cl_warmgr/mobject.py`）：

```python
import cl_framegame
game = cl_framegame.GetGame(max(cl_framegame.GetAllGame()))
hero = game.m_WarMgr.GetHeroByPlayer(sorted(game.GetRealPlayers())[0])
```
给自己发武器、刷怪等做法可参考逻辑层里的 `cl_item.CreateEquip` + `cl_drop.DropItem`、`game.m_ResMgr.CreateMonster`（反编译源码 `decompiled_data1_full/clientlogic/`），自己写成脚本。
