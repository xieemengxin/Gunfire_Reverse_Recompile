# 开发控制台：在运行中的游戏里执行任意 Python

给 mod 开发者调试 / 快速试验用：在游戏的逻辑层（本机进程里的 Python）执行你自己写的代码。
它**只提供"执行"**，不预置任何替你做事的函数（发武器、刷怪之类请自己写，看各 skill 的 `scripts/`：`modkit/skills/gfmod-*/scripts/`）。

范围：只在 GFMod 自身生效的场合可用（离线单机、全员装同一套 mod 的自建联机），只作用于本机逻辑层；
只用游戏自带的 `CallPyFunc` 送码通道和 BepInEx 插件自身的能力，不做注入 / 隐藏 / 对抗检测之类的事。

## 架构

```
源码 ──(插件进程内，recompiler 库 python36.dll)──> 字节码 ──(游戏自带送码通道)──> 逻辑层 gfmod._console.remote_exec ──> 输出 / 异常 ──> exec/out/<名字>.txt
```

* 开发控制台是**独立的 BepInEx 插件** `GFMod.DevConsole`（`modkit/devconsole/`，依赖 `GFMod.Loader`）。普通玩家分发 mod 不带它；`gfmod install-devtools` 才安装。
* 游戏的解释器只有 exec，没有 compile，所以源码一律先编成字节码：插件用 P/Invoke 直接调 `tools/m1logic_python3.6_win64/python36.dll`（recompiler 的 Windows 库形态）的 C API
  （`Py_CompileStringExFlags` + `PyMarshal_WriteObjectToString`），不落地 `.pyc`、不启动外部编译进程。`single` / `eval` 模式是真正的解释器模式，表达式回显由它实现。
* 逻辑层一侧是 `gfmod/_console.py`（随 gfmod 运行时发布）：`remote_exec(payload_b64, mode, name)` 在**跨次保留的命名空间**里执行，捕获输出与异常。
* 送码：`CLIENTCALLLIMITFUNC`（`clc_rpc.py`）是游戏自己的客户端可调用函数白名单，里面有 `cl_interface.UpdateLogicScriptByteCode`，没有任意 `模块.函数`。
  我们**不改这张白名单**：每次送一小段包装字节码（`import gfmod._console as _c; _c.remote_exec('<载荷>', '<模式>', '<名字>')`）走这条已有的通道，由它调常驻的 `remote_exec`。
* 结果回传：`CallPyFunc` 是 `void`，逻辑层到客户端也没有现成的"带字符串的回调"（`EngineLogicLink.L2CLog` 是无参私有方法），所以结果经 `exec/out/<名字>.txt`：
  执行是同步的话，同一帧内就读到；否则插件每帧看一眼自己等着的那个文件，**没有定时轮询**。开发机 `gfmod run` 本来就只能用文件跨机器通信，所以用同一套。

## 开启（缺省关闭）

1. 开发机：先建好插件再安装 —— `modkit/loader/build.sh`、`modkit/devconsole/build.sh`，然后 `gfmod install-devtools <游戏目录>`
   （装到 `BepInEx/plugins/GFMod.DevConsole/`：dll、`python36.dll`、`vcruntime140.dll`、最小标准库 `pylib/`）。
2. 开启，任选其一，然后重启游戏：BepInEx 配置 `Dev.Console = true`（热键 `Dev.Hotkey`，缺省 F8）；或在 `BepInEx/gfmod/` 下放一个空文件 `dev_console`（与 `shot`、`survey_ids` 标记文件同一做法）。

开启时启动日志有一行"开发用脚本执行口已开启"，并写 `exec/enabled`；运行时没有这个文件就拒绝执行。至少要装一个 mod（逻辑层运行时随 mod 加载）。

## 用法

**游戏内控制台（F8）**：输入框是 Unity 的 `InputField`（光标、选择、粘贴都可用）。

| 键 | 作用 |
|---|---|
| 回车（单行模式） | 按交互式 `single` 模式执行；表达式的值自动回显 |
| F9 | 切换单行 / 多行；多行：回车换行，Ctrl+回车 执行整段脚本 |
| 上 / 下 | 翻历史（单行模式） |
| PgUp / PgDn / 滚轮 | 滚动输出（保留最近 500 行） |
| F10 | 把最近一次输出写进剪贴板 |
| Esc / F8 | 关闭 |

打开时游戏的键盘分发（`DYInputManager.KeyFunUpdate`）和视角更新（`MouseLook.Update`）被跳过，鼠标指针经 `CursorManager` 的原因表解锁并显示，所以打字不会触发 WASD。

**开发机命令行**（游戏目录可以是挂载的网络盘）：

```
gfmod run 脚本.py --game <游戏目录>        # 或设环境变量 GFMOD_GAME_DIR
gfmod run -c "1 + 1"                       # 单行：按 single 模式执行，表达式的值回显
gfmod run 脚本.py -- 40101 count=3         # -- 之后是脚本参数
```
投递源码到 `BepInEx/gfmod/exec/<时间戳>-<进程号>.py`（先写 `.py.tmp` 再改名；第一行 `#gfmod:single` 表示 single 模式），插件读入后编译执行并把文件移到 `exec/done/`，
等 `exec/out/<同名>.txt`（输出与异常 traceback；编译错误也写在这里）并打印。脚本出错退出码 1；等不到结果（默认 30 秒，`--timeout`）退出码 2，提示可能原因并撤回投递。
**脚本参数**：`--` 之后的参数先写成 `exec/args/<同名>.json`（字符串列表，先写 `.tmp` 再改名），再投递 `.py`；运行时 `remote_exec` 读入并删掉它，放进命名空间的 `ARGS`，`arg(位置或名字, 缺省)` 按缺省值的类型转换（`名字=值` 形式按名字取，其余按位置）。每次执行都重设：F8 与不带参数的投递是空表，`arg` 返回缺省值。撤回投递时参数文件一起删。
每次一个新文件名，不覆盖：网络盘对同名文件的内容有缓存。这条文件路径每 0.5 秒看一眼 `exec/`（只对开发机投递）。

## 执行环境

* 代码在模块级 `exec(code, 命名空间)` 执行，推导式 / 嵌套函数都正常。
* 命名空间**跨次保留**（像 REPL）：上一段定义的变量 / 函数下一段还在；`_` 是上一个回显的值；`reset()` 清空。预置的只有 `gfmod`、`sys`、`reset`、`arg`、`ARGS`（脚本参数，见上），其余自己 `import`（逻辑层的顶层模块都可直接导入，如 `import cl_framegame`）。
* 输出：`print` / stdout / stderr 被捕获（最多 64K 字符），异常带完整 traceback。
* 脚本很慢会卡住游戏（逻辑层是单线程，插件在主线程调用）。
* 编译错误（语法错误等）原样显示，格式同 Python 的 `SyntaxError`。

## 例子

示例脚本按领域放在各 skill 的 `scripts/` 里（文档性质的样例，不属于平台 API），清单见 `modkit/skills/gfmod-debug/SKILL.md`「开发控制台脚本」；
不带 `#!` 的是游戏内脚本（`gfmod run`），带 `#!` 的是开发机工具。

取当前对局 / 英雄的写法（来自逻辑层 `cl_framegame.py`、`cl_warmgr/mobject.py`）：

```python
import cl_framegame
game = cl_framegame.GetGame(max(cl_framegame.GetAllGame()))
hero = game.m_WarMgr.GetHeroByPlayer(sorted(game.GetRealPlayers())[0])
```
给自己发武器、刷怪等做法可参考逻辑层里的 `cl_item.CreateEquip` + `cl_drop.DropItem`、`game.m_ResMgr.CreateMonster`（反编译源码 `decompiled_data1_full/clientlogic/`），自己写成脚本。

## 与游戏进程里已有解释器的关系

游戏自己的解释器静态链接在 `m1logic4.dll` 里，我们的 `python36.dll` 是另一个独立的 DLL：独立的全局状态与 GIL，用显式绝对路径 `LoadLibrary` 加载（不按名搜索），
初始化时忽略环境变量（`Py_IgnoreEnvironmentFlag`），路径由 `Py_SetPath` 写死到插件自己的 `pylib/`。两者之间不共享 Python 对象，只共享 CRT（`getenv` 只在每次编译期间设一个变量并立即删掉）。
残余风险见 `devconsole/hosttest/README.md` 与下面"实机判据"。

## 实机判据（宿主验证不能覆盖的）

宿主验证（`devconsole/hosttest/`）覆盖了：初始化、编译、与开发机逐字节比对、无控制台进程、污染的环境变量。游戏进程里还要确认：

1. 启动日志有"开发控制台：recompiler 已初始化"。失败时日志给出原因：缺 dll / 标准库（运行 `gfmod install-devtools`）；`LoadLibrary 失败 ... Win32 错误 127/193`（游戏进程里已加载的 `vcruntime140.dll` 版本比我们的 python36.dll 需要的旧，或位数不对）。
2. F8 里输入 `1+1` 回车，同一帧或下一帧出现 `2`。没有结果、60 秒后提示超时：多半是送码没被接住，看 `BepInEx/gfmod/runtime.log`；如果显示 `[出错]` 加 traceback，说明执行了。
3. 输入 `[i for i in range(3)]` 看 `single` 模式的回显是否工作（游戏解释器对打乱的 opcode 表里 `PRINT_EXPR` 的支持）；不行时用 `print(...)`。
4. 打开面板后按 W/A/S/D 角色不动、鼠标不转视角、指针可见；关闭后恢复。
