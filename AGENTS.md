# AGENTS.md

本仓库是《枪火重生》的玩家 mod 工具包 GFMod（代码在 `modkit/`，分支 `feat/gfmod`）：mod 作者写 Python 声明，SDK 编成游戏逻辑层的 pyc，BepInEx 插件补客户端表、拦资源、做表现。
只用于离线单机与全员同 mod 的自建联机。

## 全局约定

- 用简体中文交流、写文档和提交信息。
- git 提交信息不加任何署名行（不写 `Co-Authored-By`），提交只以用户本人的身份存在。
- 只提交自己改的文件：`git add <文件>` 后 `git commit -- <文件>`。工作区里别人的未提交改动不要带进提交，也不要还原。
- **不顶替原版 ID**：mod 内容只走从零路径（自己的号段、自己的表行）；借用只限模板、模型、动画、特效 / 表现资源。不得让 mod 内容在任何一层冒用原版的 ID（换成原版号、临时换 SID、别名、存档 / 战绩写成原版号、以原版号进表或进池）。
- 测试机（Windows，ssh 主机 `CFT-Win`）：只能往游戏目录的 `BepInEx/` 下新增或修改文件，不改动、不覆盖、不删除游戏自带文件；游戏只用 `modkit/dev/win.sh launch/kill` 启停；工具只在 `G:\gfmod_build`、`G:\gfmod_unity` 下运行；不动其它程序和系统设置。
- 用户提供的模型、贴图等素材不入库：产物放 `modkit/dev/build/`（被 git 忽略），或在 `model.json` 里做成 `"optional": true` 的资源包。内容里不出现其它作品的角色名或素材名。

## Skills（按任务先读对应的 SKILL.md）

正本在 `modkit/skills/<名字>/`，`.claude/skills/` 下是指向它们的软链接（Claude Code 自动发现）。不是 Claude Code 的代理（Codex 等）也应按任务读取对应的 `modkit/skills/<名字>/SKILL.md`，再按里面的链接读参考文件、用 `scripts/` 里的工具。

| skill | 什么时候用 |
|---|---|
| [`gfmod-workflow`](modkit/skills/gfmod-workflow/SKILL.md) | 任何 GFMod 工作先读：硬规则、新建 mod、mod.json、号段与查占用、构建 / 装机 / 启动 / 看回报（`deploy.sh`）、`gfmod run`、打包发布、创意工坊 |
| [`gfmod-weapon`](modkit/skills/gfmod-weapon/SKILL.md) | 武器：`@weapon(template=)`、武器开火技能、`W()`、伤害、武器模型、`@patch_weapon` |
| [`gfmod-skill`](modkit/skills/gfmod-skill/SKILL.md) | 主动技能 `@skill`（节点原语、表现步骤、aim / hold / charges / blocking、category、伤害）、形态 `@mode`、资源 `@resource` |
| [`gfmod-hero`](modkit/skills/gfmod-hero/SKILL.md) | 从零的英雄、觉醒 `@awaken`、等级被动 `@grade`、英雄模型目录、**替换英雄模型**、英雄动作 |
| [`gfmod-effects`](modkit/skills/gfmod-effects/SKILL.md) | 被动 `@passive`、状态 `@state`、`gfmod.fx` 效果函数与数值单位 |
| [`gfmod-monster`](modkit/skills/gfmod-monster/SKILL.md) | 全新种类的怪物、怪物技能、声明式 AI、放进关卡、刷怪脚本 |
| [`gfmod-level`](modkit/skills/gfmod-level/SKILL.md) | 关卡 `level()`、自带地图 `game_map()` 与地图工具、自定义幕 `act()` |
| [`gfmod-ui`](modkit/skills/gfmod-ui/SKILL.md) | mod 自己的界面 `gfmod.ui`：`@ui.screen` 控件树、数据绑定、按玩家打开 / 事件回调、HUD、游戏精灵清单与预览 |
| [`gfmod-csharp`](modkit/skills/gfmod-csharp/SKILL.md) | mod 自带 C# 插件：`[GFModPlugin]` 注册、`IGFModContext`（日志 / Harmony / 配置 / 托管对象 / 注入 MonoBehaviour / 事件 / 与 Python 通信）、自定义节点 `node.Custom`、卸载与重载（带插件的 mod 自动信任，列表标 [C#]） |
| [`gfmod-debug`](modkit/skills/gfmod-debug/SKILL.md) | 排查：启动回报、PATCHFAIL、res-miss、诊断关键字总表、截图诊断、调试脚本 |
| [`gfmod-platform-dev`](modkit/skills/gfmod-platform-dev/SKILL.md) | 修改平台本身（加载器 / 运行时 / SDK）：硬规则、测试与验收、测试机、提交、IDA 只读约定 |

把这些 skills 装进别的项目：`modkit/sdk/gfmod skills install <项目目录> [--agent claude|codex|all]`。
