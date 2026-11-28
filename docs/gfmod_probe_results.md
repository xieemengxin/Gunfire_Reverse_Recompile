# GFMod 探针结果（2026-11-28，游戏版本 2026-11-27）

用 `modkit/probe` 在零售版上实测，对应设计文档第 8 节的前置确认。

| # | 事项 | 结论 |
|---|---|---|
| 1 | `EngineLogicLink.CallPyFunc("cl_interface.UpdateLogicScriptByteCode", "[\"<base64>\"]")` | 可用。22 KB、175 KB、1.4 MB 的 base64 都被执行。 |
| 2 | 自定义模块查找器 | 可用。`gfmod._finder` 插入 `sys.meta_path[0]` 后从磁盘导入了测试模块。原有 `meta_path` 是标准的三项，`path_hooks` 是 `zipimporter` + `FileFinder`。 |
| 3 | 客户端表类名与时机 | 类名与旧版导出一致。顺序：`DYResourceManager.OnGameInitJsonComplete` → `TableDataManager.Init`（其间 `MultilanguageData.Init`）→ `LogicInterface.Init` → `CallPyFunc(cl_interface.SetResourcePath)` → `CallPyFunc(standaloneinit.SteamInit)`。这些都在启动到主界面的过程中自动发生。`DataHelper.ItemData.Init` 在此期间**没有**被调用（惰性，首次使用时才初始化）。 |
| 4 | `g_IsStableRun` | 1。武器相关各表是普通 `dict` / `list` / `tuple`，没有只读包装。`g_IsStandalone=1`，`IsRunPCData()` 为真。 |

其它事实：

- 进程工作目录就是游戏根目录；`sys.path` 是相对路径 `./Gunfire Reborn_Data/StreamingAssets\game/dataN.fls`。
- 解释器版本串：`3.6.3 (...) [MSC v.1929 64 bit (AMD64)] (encrypt, doublehash, fake_compiler)`。
- 官方的三段推送（`UpdateLogicScriptByteCode`，约 600 字符）在 `SteamInit` 之后到达，晚于我们紧跟 `SteamInit` 送入的代码。
- exec 作用域：payload 跑在函数体内的 `exec(code)` 里，生成器表达式 / 推导式看不到同一段代码里的"局部"名字。
  引导代码必须写成平铺语句，不用推导式。
- 游戏更新后 `global-metadata` 末段多了 4 字节块填充，BepInEx 分支的头修复需要补丁
  （`modkit/dev/bepinex-tail-padding.patch`）。
- 远程用计划任务（`/it`）在交互会话里启动游戏可行，见 `modkit/dev/win.sh`。
