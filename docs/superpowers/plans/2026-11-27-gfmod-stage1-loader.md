# GFMod 第一阶段（加载器 / 打包工具 / 双层注册）Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** mod 以文件夹形式放进 `BepInEx/mods/`，一把复用现有外观的新武器在单机和 P2P 下可用，mod 不一致时拒绝开局。

**Architecture:** C# BepInEx 插件负责发现 mod、算指纹、往客户端表加行、经游戏自带的 `CallPyFunc` 通道送入引导代码；Python 运行时 `gfmod` 在游戏解释器里装模块查找器、应用注册表、做联机握手；命令行工具 `gfmod` 把作者源码编成游戏 pyc 并静态生成 `client.json`。

**Tech Stack:** C#（.NET 6，BepInEx 6 IL2CPP 用户分支，Il2CppInterop，HarmonyX）；Python 3.6 语法的运行时（用 `tools/m1logic_python3.6_macos` 编译）；SDK 用宿主 Python 3；测试用 pytest + 假游戏模块。

**Spec:** `docs/superpowers/specs/2026-11-27-gfmod-stage1-loader-design.md`

## Global Constraints

- 不修改、不替换游戏自带文件；只往游戏目录新增 `BepInEx/` 下的文件。
- 不修改、不拦截、不过滤任何往来官方服务器的数据。
- 不使用硬编码函数地址；不依赖 GuGuMod，但要能与它共存。
- 运行时代码必须是 Python 3.6 语法；mod 目录里不能出现 `.py`。
- 不为某个 mod 或某个 SID 写特例。
- 任何一个 mod 出错 → 整套 mod 不启用，游戏按原版运行。
- commit message 不加 `Co-Authored-By`。
- 远程环境：`ssh CFT-Win`，游戏在 `G:\SteamLibrary\steamapps\common\Gunfire Reborn`，本机经 SMB 挂载在 `/Volumes/192.168.100.249/SteamLibrary/steamapps/common/Gunfire Reborn`。游戏启动后会自动重启一次；进主界面之后的操作由用户做。

## Review Focus

1. 两个 mod 声明了同一个 SID → 加载时报出两个 mod 的 id，整套不启用（Task 6 的测试）。
2. `requires` 成环或缺失 → 同上，日志指出是哪条依赖（Task 6）。
3. 官方推送重建了某张表 → 下一局开始前注册内容恢复（Task 4：`apply()` 幂等测试）。
4. 装饰器参数不是字面量 → `gfmod build` 报错并指出行号，不生成半成品（Task 5）。
5. mod 目录里混入 `.py` 或 pyc 头不对 → 查找器报错而不是落到游戏的源码加载器（Task 4）。

---

### Task 1: BepInEx 构建、安装与远程启动工具

**Files:** Create `modkit/dev/win.sh`（子命令 `deploy <本地目录> <游戏内相对路径>` / `launch` / `kill` / `log`）；Create `modkit/dev/README.md`。

- [ ] 从 `github.com/xieemengxin/Bepinex-GunfireReborn` 源码构建 `BepInEx-Unity.IL2CPP-win-x64`，产物放 `modkit/dev/dist/`（不入库）。
- [ ] 经 SMB 安装到游戏目录；`win.sh launch` 用交互会话的计划任务启动游戏，`win.sh log` 取 `BepInEx/LogOutput.log`。
- [ ] 验证：日志含 `Using reconstructed packed metadata`，`BepInEx/interop/` 生成，把 interop 程序集拷回 `modkit/dev/interop/`（不入库）。

### Task 2: 探针插件（确认设计文档第 8 节 1–4）

**Files:** Create `modkit/probe/Probe.csproj`、`modkit/probe/Probe.cs`、`modkit/probe/probe_payload.py`；Create `docs/gfmod_probe_results.md`。

- [ ] 探针记录：客户端表与文本字典的实际类名、表加载完成的时机；`CallPyFunc("cl_interface.UpdateLogicScriptByteCode", ...)` 是否执行、能送多大；Python 侧写文件回报 `sys.path`、`sys.meta_path`、`g_IsStableRun`、自定义查找器能否从磁盘导入一个测试 pyc。
- [ ] 验证：`win.sh launch` 后日志与回报文件给出四项结论，写入 `docs/gfmod_probe_results.md`。任何一项与设计假设不符 → 先改设计文档。
- [ ] Commit。

### Task 3: SID 区间与武器表清单

**Files:** Create `modkit/runtime/gfmod/_tables.py`（只放数据：武器要写的每张表的 `(模块名, 全局名, 形状)`）；Create `modkit/docs/sid_ranges.md`。

- [ ] 从 `decompiled_data1_full` 统计现有武器 SID 与网络位宽，定保留区间 `WEAPON_SID_MIN/MAX`；列全主表、次级表、缓存。
- [ ] Commit。

### Task 4: Python 运行时 `gfmod`

**Files:** Create `modkit/runtime/gfmod/{__init__,_finder,_registry,_apply,_hooks,_netcheck}.py`、`modkit/runtime/bootstrap.py`；Test `modkit/runtime/tests/`（`fakegame/` 假游戏模块 + pytest）。

**Interfaces（产出）：**
- `gfmod.weapon(sid, base, name, desc, drop_weight=0)` 类装饰器；`gfmod.on_game_start(fn)` / `on_game_end(fn)`；`gfmod.wrap(module_name, attr)`。
- `gfmod._finder.install(runtime_dir, mods)`，`mods` 为 `[{"id","version","dir"}]`；只认 `gfmod` 与 `gfmods.<id>.*`。
- `gfmod._registry.apply()` 幂等；`gfmod._registry.state()` 返回 `{"ok": bool, "error": str, "weapons": [sid...]}`。
- `bootstrap.py` 读插件写好的 `BepInEx/gfmod/session.json`（`runtime_dir`、`mods`、`fingerprint`、`report_path`），安装查找器、导入各 mod、`apply()`、把 `state()` 写到 `report_path`。

- [ ] 测试先行：查找器只认两个前缀、拒绝 `.py`、坏头报错；`apply()` 对只读表与可写表都成立且幂等；表被重建后再次 `apply()` 恢复；单个 mod 抛异常 → `state().ok` 为假且所有表未改动。
- [ ] 实现；`pytest modkit/runtime/tests -q` 通过；用 recompiler 编译整个包无错。
- [ ] Commit。

### Task 5: 打包工具 `gfmod`

**Files:** Create `modkit/sdk/gfmod_sdk/{cli,build,extract,compiler}.py`、`modkit/sdk/gfmod`（入口）；Test `modkit/sdk/tests/`。

**Interfaces：** `extract.read_declarations(path) -> list[dict]`（`ast` 静态读取，参数非字面量抛 `DeclarationError(lineno)`）；`build.build(src_dir, out_dir) -> dict`（写 `mod.json`、`logic/*.pyc`、`client.json`）；`compiler.compile_file(py, pyc)`（按平台选 recompiler 可执行文件）。

- [ ] 测试：字面量提取、非字面量报行号、SID 越界、mod 内 SID 重复、产物目录不含 `.py`。
- [ ] 实现 `new` / `build` / `install`；测试通过；Commit。

### Task 6: 插件 `GFMod.Loader`

**Files:** Create `modkit/loader/GFMod.Loader.csproj`、`Plugin.cs`、`ModScanner.cs`（发现、排序、冲突、指纹：纯托管逻辑）、`ClientTables.cs`、`Bootstrap.cs`；Test `modkit/loader.tests/`（只测 `ModScanner`）。

- [ ] 测试：依赖排序、缺依赖、成环、id 重复、跨 mod SID 冲突、指纹对文件顺序不敏感而对内容敏感。
- [ ] 实现：扫描 → 写 `session.json` → 表加载完成后加行与文本 → 逻辑层初始化后送引导代码 → 读回 `report_path` 记日志。
- [ ] Commit。

### Task 7: 示例 mod 与启动级验证

**Files:** Create `modkit/examples/example_gun/{mod.json,src/logic/guns.py}`。

- [ ] `gfmod build` + `win.sh deploy` + `win.sh launch`；日志判定：mod 被发现、客户端表里有 SID 行、Python 回报 `ok` 且 `GetItemCls(sid)` 返回新类。
- [ ] 反例各跑一次：SID 冲突、缺依赖、导入即抛异常 → 日志有原因，回报未启用。
- [ ] Commit。

### Task 8: 联机握手

**Files:** Modify `modkit/runtime/gfmod/_netcheck.py`；Test `modkit/runtime/tests/test_netcheck.py`。

- [ ] 读 `decompiled_data3_full/scriptclient/{fightdata,player}.py` 确定出战数据的生成点、主机比对点、已有的退出/提示路径（设计第 8 节第 5 项），结论补进 `docs/gfmod_probe_results.md`。
- [ ] 测试：指纹相同放行；不同/缺失 → 不调用 `CreateLogicGame`，产生含差异 mod 列表的提示。
- [ ] 实现；Commit。

### Task 9: 长期进度过滤

**Files:** Create `modkit/runtime/gfmod/_savefilter.py`；Test 同目录 tests。

- [ ] 读 data3 的图鉴 / 解锁 / 结算写入路径，列出会带出武器 SID 的点。
- [ ] 测试：写入的数据里不含保留区间内的 SID，原版 SID 原样保留；中途存档路径不受影响。
- [ ] 实现；Commit。

### Task 10: Windows 版编译器

- [ ] 评估 `m1logic_recompiler/` 在 Windows 上的构建路径（MSVC Build Tools / 交叉编译），选可行者构建 `tools/m1logic_python3.6_win64.exe`。
- [ ] 验证：对 `modkit/runtime` 与示例 mod，两个平台产物逐字节相同；`tools/payload_equivalence_check.py` 通过。
- [ ] Commit。

### Task 11: 交付用户测试的 demo

**Files:** Create `modkit/docs/demo_test.md`（安装步骤、单机与联机的操作清单、各步预期现象、出问题时取哪份日志）。

- [ ] 打出 demo 包；交给用户测试设计验收第 2、4、5、7 项。
