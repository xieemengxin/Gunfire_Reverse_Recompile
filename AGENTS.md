# AGENTS.md

本仓库是《枪火重生》的玩家 mod 工具包 GFMod（代码在 `modkit/`，分支 `feat/gfmod`）：mod 作者写 Python 声明，SDK 编成游戏逻辑层的 pyc，BepInEx 插件补客户端表、拦资源、做表现。
只用于离线单机与全员同 mod 的自建联机。

## 全局约定

- 用简体中文交流、写文档和提交信息。
- git 提交信息不加任何署名行（不写 `Co-Authored-By`），提交只以用户本人的身份存在。
- 只提交自己改的文件：`git add <文件>` 后 `git commit -- <文件>`。工作区里别人的未提交改动不要带进提交，也不要还原。
- **不顶替原版 ID**：mod 内容只走从零路径（自己的号段、自己的表行）；借用只限模板、模型、动画、特效 / 表现资源。不得让 mod 内容在任何一层冒用原版的 ID（换成原版号、临时换 SID、别名、存档 / 战绩写成原版号、以原版号进表或进池）。
- 测试机（Windows，ssh 主机 `CFT-Win`）：只能往游戏目录的 `BepInEx/` 下新增或修改文件，不改动、不覆盖、不删除游戏自带文件；游戏只用 `modkit/dev/win.sh launch/kill` 启停；工具只在 `G:\gfmod_build`、`G:\gfmod_unity` 下运行；不动其它程序和系统设置。
- **英雄模型只收游戏骨架**：mod 作者按游戏骨架分别做第三人称全身（Biped 61 节点）和第一人称双臂（68 根骨）两套模型，骨名、父子关系、静止姿态严格照模板，核对不过就构建失败；动作可以自制。
  平台不接任意骨架的模型，不做自动改绑、骨骼映射或运行时重定向，也不要再加。规范见 skill [`gfmod-modeling`](modkit/skills/gfmod-modeling/SKILL.md)，给建模方的要求文档是 [`modkit/docs/modeling_requirements.md`](modkit/docs/modeling_requirements.md)。
- 用户提供的模型、贴图等素材不入库：产物放 `modkit/dev/build/`（被 git 忽略），或在 `model.json` 里做成 `"optional": true` 的资源包。内容里不出现其它作品的角色名或素材名。

## 平台开发与调研准则（改 `modkit/` 的平台代码、做调研时必读）

细则与实际踩过的坑见 [`modkit/skills/gfmod-platform-dev/reference/engineering.md`](modkit/skills/gfmod-platform-dev/reference/engineering.md)；接手时先读 [`modkit/docs/handoff.md`](modkit/docs/handoff.md)。

1. **不过度防御**。
   - 不吞异常，不层层判空，也不塞缺省值糊过去。
   - 不加无依据的多级回退、轮询或重试，也不留旧写法的兼容垫片。
   - 异常只在规定的隔离边界接住，并且要记日志：补丁类、作者回调、插件回调、每帧子系统、扫描时的单个 mod。
   - 校验放在入口（SDK 构建期、加载器扫描）；内部代码信任已校验的数据。
   - 不自加警告文案或免责声明，不自设边界；用户授权的事照做，边界以本文件为准。
2. **先复用、单一数据源、统一模型**。
   - 动手前先找现成机制（持有栈 `Owned<T>`、`ModMaterials`、`platform_spec.json`、`loader_features.json`、`LangFallback`、`GFDIAG`…），不写平行实现。
   - 常量和白名单只在权威来源写一份。
   - 平台代码里不出现针对某个示例、技能号或英雄的特判。
   - 多方都会改的共享状态一律有持有者，谁创建谁清理。
3. **结构清楚、改动聚焦**。
   - 新功能放进职责单一的新文件；可测的逻辑抽成纯函数并写测试，引擎胶水代码保持薄。
   - 不顺手重排、重命名或格式化无关代码。
   - 注释写"为什么"和依据。
4. **先找根因，用证据说话**。
   - 先加诊断拿到证据，猜错就补诊断，不叠加试探性的改动。
   - 结论带依据（反编译 `文件:行` / IDA 地址 / 日志行号）；推断要标明是推断。
5. **验证与如实汇报**。
   - 每次跑完整验收；不为了通过去改测试、降低断言或跳过。
   - 产物从干净状态重建。
   - "离线通过"和"实机验证"分开说；汇报写清实机判据、没做的部分和未核实的推断。
   - 新增 client.json 字段 / mod.json 键 / `GFMod.Api` 接口 / 逻辑层接口时，按 `gfmod-platform-dev`「版本与功能表」递增并登记。
   - 文档和 skill 与代码同批更新。
6. **调研只读**。产出写到 `modkit/docs/research/<主题>.md`：结论、依据、分阶段方案（交付 / 成本 / 风险 / 实机验证点）、待实机确认的事项、不确定的地方。分清游戏本身的限制与我们工具链加的限制。

## Skills（按任务先读对应的 SKILL.md）

正本在 `modkit/skills/<名字>/`，`.claude/skills/` 下是指向它们的软链接（Claude Code 自动发现）。不是 Claude Code 的代理（Codex 等）也应按任务读取对应的 `modkit/skills/<名字>/SKILL.md`，再按里面的链接读参考文件、用 `scripts/` 里的工具。

| skill | 什么时候用 |
|---|---|
| [`gfmod-workflow`](modkit/skills/gfmod-workflow/SKILL.md) | 任何 GFMod 工作先读：硬规则、新建 mod、mod.json、号段与查占用、构建 / 装机 / 启动 / 看回报（`deploy.sh`）、`gfmod run`、打包发布、创意工坊 |
| [`gfmod-weapon`](modkit/skills/gfmod-weapon/SKILL.md) | 武器：`@weapon(template=)`、武器开火技能、`W()`、伤害、武器模型、`@patch_weapon` |
| [`gfmod-skill`](modkit/skills/gfmod-skill/SKILL.md) | 主动技能 `@skill`（节点原语、表现步骤、aim / hold / charges / blocking、category、伤害）、形态 `@mode`、资源 `@resource` |
| [`gfmod-hero`](modkit/skills/gfmod-hero/SKILL.md) | 从零的英雄、觉醒 `@awaken`、等级被动 `@grade`、英雄模型目录、**替换英雄模型**、英雄动作 |
| [`gfmod-modeling`](modkit/skills/gfmod-modeling/SKILL.md) | 英雄与怪物模型的建模规范：通用规范（单位 / 缩放 / 权重 / shader 限制 / 贴图）、第三人称 61 节点骨骼约定、第一人称 68 骨手臂约定、自制动作、交付自查；怪物的自有骨架预制体约定（组件 / 节点 / 层与 tag / Animator 参数 / 体型与死亡方式）；向建模方提要求或验收模型时用 |
| [`gfmod-effects`](modkit/skills/gfmod-effects/SKILL.md) | 被动 `@passive`、状态 `@state`、`gfmod.fx` 效果函数与数值单位 |
| [`gfmod-monster`](modkit/skills/gfmod-monster/SKILL.md) | 全新种类的怪物、怪物技能、声明式 AI、放进关卡、刷怪脚本 |
| [`gfmod-level`](modkit/skills/gfmod-level/SKILL.md) | 关卡 `level()`、自带地图 `game_map()` 与地图工具、自定义幕 `act()` |
| [`gfmod-ui`](modkit/skills/gfmod-ui/SKILL.md) | mod 自己的界面 `gfmod.ui`：`@ui.screen` 控件树、数据绑定、按玩家打开 / 事件回调、HUD、游戏精灵清单与预览 |
| [`gfmod-csharp`](modkit/skills/gfmod-csharp/SKILL.md) | mod 自带 C# 插件：`[GFModPlugin]` 注册、`IGFModContext`（日志 / Harmony / 配置 / 托管对象 / 注入 MonoBehaviour / 事件 / 与 Python 通信）、自定义节点 `node.Custom`、卸载与重载（带插件的 mod 自动信任，列表标 [C#]） |
| [`gfmod-debug`](modkit/skills/gfmod-debug/SKILL.md) | 排查：启动回报、PATCHFAIL、res-miss、诊断关键字总表、截图诊断、调试脚本 |
| [`gfmod-platform-dev`](modkit/skills/gfmod-platform-dev/SKILL.md) | 修改平台本身（加载器 / 运行时 / SDK）：硬规则、测试与验收、测试机、提交、IDA 只读约定 |

把这些 skills 装进别的项目：`modkit/sdk/gfmod skills install <项目目录> [--agent claude|codex|all]`。
