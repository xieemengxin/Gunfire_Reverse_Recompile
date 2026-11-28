# GFMod 第一阶段 demo：测试说明

demo 包：`modkit/dev/make_demo.sh` 生成 `modkit/dev/dist/gfmod-demo.zip`，内容是 BepInEx（本仓库从你的分支
源码构建，带一处补丁）、GFMod 加载器、示例 mod `example_gun`（武器"试作一型"，SID 1901，以铁骑 1002 为基础：
攻击 16000、射击间隔 200、弹匣 60）。

## 安装

把 zip 里 `gfmod-demo/` 下的全部内容解压到游戏根目录（`Gunfire Reborn.exe` 所在目录）。
开发机上的那份已经装好。卸载：删掉 `BepInEx/mods/example_gun`（只卸 mod）或整个 `BepInEx` 目录加
`winhttp.dll`、`doorstop_config.ini`、`.doorstop_version`、`dotnet/`（全部卸掉）。

## 启动后先看日志

`BepInEx/LogOutput.log` 里应有（已在开发机上远程验证过）：

```
[Message:GFMod Loader] mod example_gun@0.1.0 武器 1 把
[Message:GFMod Loader] 客户端武器表（TableDataManager.Init，语言 SimpleCN）：新增 1，刷新 0，总行数 74
[Message:GFMod Loader] 逻辑层已加载 mod：武器 [1901]
```

逻辑层的事件记在 `BepInEx/gfmod/runtime.log`（开局、结束、拒绝开局、异常）。

## 要测的内容

| # | 操作 | 预期 | 出问题时看 |
|---|---|---|---|
| 1 | 单机开一局 | 正常进入；`runtime.log` 出现 `game created id=… players=1` | `runtime.log`、`LogOutput.log` |
| 2 | 拿到"试作一型"：掉落 / 武器箱里随机出现（与其它约 70 把武器同权重）；装了 GuGuMod 的话在 GMPro 面板执行 `from Utils import Utils; Utils.addWeapon(heroId, 1901, 1)` | 名称显示"试作一型"，描述是示例文字，外观和图标是铁骑；弹匣 60 发，射速明显快于铁骑 | 名称/描述不对 → `LogOutput.log` 里"客户端武器表"那行；拿不到 → `report.json` |
| 3 | 打完或退出这一局，再开一局 | 第二局里武器仍然可用；`runtime.log` 有两次 `game created` | `runtime.log` |
| 4 | 退出游戏，删掉 `BepInEx/mods/example_gun`，再进游戏 | 与原版一致；图鉴、解锁、存档正常 | 游戏表现 |
| 5 | 两台机器装相同的 demo，P2P 联机开一局 | 正常开局，双方都能看到并使用该武器；主机的 `runtime.log` 有 `players=2` | 两边的 `runtime.log` |
| 6 | 一台装 demo、另一台删掉 `example_gun`（或是纯原版），由**装了 mod 的一方当主机** | 不开局；主机 `runtime.log` 有 `refused: … mod 不一致 …`；双方应看到一条提示 | 主机 `runtime.log`；并请告诉我双方各自看到了什么（提示有没有出现、界面停在哪） |
| 7 | 同上，但由**没装 mod 的一方当主机** | 见下方"已知限制" | — |

## 已知限制（demo 阶段）

- 第 6 项里"不开局"是靠主机在创建战斗前中止实现的，界面上会停在哪个状态、能不能自己回到房间，
  我没法远程观察，需要你实测后告诉我，再决定要不要补一个主动退回房间的动作。
- 第 7 项：主机没装 mod 时，它不会比对也不会引用任何 mod 内容，装了 mod 的客户端这一局实际上等同原版
  （mod 武器不会出现）。设计里要求"装了 mod 的一方自己退出"，这一步还没做——它需要一条客户端主动离开
  战局的路径，我想先看第 6 项的实测表现再定做法。
- 存档：mod 武器的 SID 不会写进图鉴统计、英雄常用武器计数、近期战绩（自己和队友的都过滤），这部分有单元测试，
  但**还没在游戏里实跑过**（见下）；"武器仓库"玩法模式的仓库存档没有过滤。局内中途存档照常包含 mod 武器，
  卸载 mod 后原版会在读档时把它丢掉。测试第 4 项前建议备份存档。
- 存档过滤和联机握手的钩子都已确认在游戏里装上（`report.json` 的 `wraps` 有 6 项），但它们的实际效果
  （不写入、拒绝开局）要进战斗才能验证，就是上表的第 4、6 项。
- 某个 mod 加载失败时，逻辑层整套不启用（已在游戏里验证），但客户端表里那一行已经加进去了；
  因为逻辑层不会引用它，这一行不起作用。
- 打包工具在 macOS 和 Windows 上都能编译 mod。两个平台的产物语义相同，但个别文件的字节可能不同
  （marshal 的引用标记取决于解释器内部的引用计数），所以联机双方要用**同一份构建产物**，不要各自从源码构建。
- mod 武器的 SID 必须在 1001–1999 里游戏没占用的号（客户端按这个范围判断武器），外观只能复用现有武器。
