# 宿主验证（游戏之外）

目的：在 Windows 测试机上，用最小宿主程序（`Host.cs`，`csc` 编，**和插件同一份 `../Recompiler.cs`**）加载 `python36.dll`，
初始化 -> 编译若干源码 -> 取 marshal 字节，与开发机上同一 recompiler（macOS 版）的产物逐字节比对。不启动游戏、不碰游戏目录。

## 重跑

```
modkit/devconsole/hosttest/stage.sh                       # 把 dll / 最小标准库 / 源码 / 用例放到 G:\gfmod_build\recompiler_lib\（经挂载盘）
ssh -o BatchMode=yes CFT-Win 'G:\gfmod_build\recompiler_lib\run.bat'
python3 modkit/devconsole/hosttest/compare.py /Volumes/192.168.100.249/gfmod_build/recompiler_lib/out      # 另有 outgui / outenv
```
`run.bat` 跑三遍：控制台进程（`out`）、无控制台 / 无标准句柄的 GUI 进程（`outgui`，与游戏进程同类）、
环境变量被污染的进程（`outenv`：PYTHONHOME / PYTHONPATH 指向不存在的目录，PYTHONHASHSEED=random，PYTHONIOENCODING=cp936）。
用例在 `cases/`：文件名前缀 `single_` / `eval_` 决定编译模式，`bad_` 开头的应当编译失败（比对错误文本），其余是整段脚本。

## 结果（2026-11-29）

| 项 | 结果 |
|---|---|
| 初始化 | 三种进程都成功；Windows 测试机上无 .NET SDK，用 .NET Framework 自带的 csc（C# 5），所以 `Recompiler.cs` 只用 C# 5 语法 |
| 最小标准库 | `_weakrefset.py abc.py codecs.py io.py encodings/{__init__,aliases,ascii,latin_1,utf_8}.py`，共 128 KB。逐个试出来的：缺 `_weakrefset` 报 `No module named`；缺 `encodings.latin_1` / `ascii` 报 `Py_Initialize: can't initialize sys standard streams`（`Py_FatalError`，整个进程中止）。**目录形式，不是 zip**：Python 3.6 的 `zipimport` 是磁盘上的 `.py`，路径里只有 zip 时导入它的那一步就走不通 |
| 与开发机逐字节比对 | `file_comp`（推导式 / 嵌套函数 / 闭包 / 生成器 / 类 / 异常）、`eval_expr`、`single_expr`：**逐字节相同**；`file_misc`（大整数 / set / frozenset / lambda / with / while-else）：长度相同，仅 1 个字节不同，差在驻留字符串 `'open'` 的 FLAG_REF 位（0x80） |
| 编译错误 | `bad_syntax` / `bad_indent` / `bad_unicode`（含中文源码行）：错误文本的类型、消息、行号与开发机一致，源码行与脱字符行按 traceback 的格式给出 |
| 反复编译 | 同一个解释器连续编译 200 次无异常 |

### 已知约束

* **FLAG_REF 位**：marshal 按引用计数决定是否写 FLAG_REF（计数 > 1 才写）。(1) 顶层 code 对象：游戏的编译流程里 `marshal.dumps(code)` 的调用方持有一份额外引用，封装里手动多持一份才一致（否则头字节是 `c` 不是 `0xE3`）；
  (2) 驻留字符串的计数随进程里已加载的模块而变，所以两个进程之间可能差几个 FLAG_REF 位（`tools/m1logic_python3.6_win64/README.md` 记过同一现象：win64 与 macOS 编译器 69/70 逐字节相同）。每个字节流自身的引用编号是自洽的，语义相同。
* **环境变量**：`M1LOGIC_CUSTOM_MARSHAL` 要靠 `getenv` 读到，而 `Py_IgnoreEnvironmentFlag` 会让 `Py_GETENV` 返回 NULL，所以：初始化期间置忽略标志（进程环境里的 PYTHONHOME 等不影响我们），初始化后恢复，
  并只在每次编译期间用 `ucrtbase!_putenv_s` 设置 / 删除这个变量（不留在进程环境里）。哈希种子：嵌入方式下 `Py_HashRandomizationFlag` 缺省为 0，集合常量的顺序是确定的（`outenv` 里 `PYTHONHASHSEED=random` 也不影响）。
* **线程**：Python 初始化后 GIL 由初始化它的线程持有，封装不做 GIL 切换，只能在同一个线程（插件里是 Unity 主线程）调用。
* **初始化找不到标准库会直接中止进程**（不是抛异常），所以 `LibCheck` 在 `Py_InitializeEx` 之前检查 dll 与标准库文件，缺任何一个就不初始化并报清晰的错。
