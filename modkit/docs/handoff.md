# 交接：GFMod 平台现状与待办（2026-11-30）

接手的人先读 `AGENTS.md`（含「平台开发与调研准则」），再读 `modkit/skills/gfmod-platform-dev/SKILL.md` 和 `reference/engineering.md`。
然后用 `git log --oneline -60` 了解最近的演进。下面只记录代码和文档里看不出来的东西：哪些验证过、哪些没有、哪些在半路。

## 1. 状态约定

- **实机验证**：用户在测试机上玩过并确认。
- **离线通过**：只跑过测试和构建，没有进游戏。

## 2. 已经实机验证的

- 从零英雄拳师：
  - 形态；
  - 六个技能；
  - 觉醒 / 金杯；
  - 手炮（按当前手持武器计算伤害、分段充能）；
  - 地图外检测已绕过（毁天灭地飞高不会被打断）。
- 选人界面、创意工坊（勾选框、市场页）。
- 示例武器：回弹炮、三连发射线枪。
- 被动、状态、示例怪物、试炼关、古寺（古寺的素材不能分发）。
- mod 自定义界面"秘纹抉择"：分辨率修复后显示正常。
- mod 自带 C# 插件：
  - 注入 MonoBehaviour；
  - Harmony 补丁；
  - 自定义节点"环绕弹"（命中、光球清理）；
  - 补丁重叠检测。
- **mod 英雄打光（大厅 / 选人 / 组队不再整体发白）**（`1fa675f94`）：游戏角色 shader 用**切线**当光照法线（武器 shader 用顶点色），加载器给缺这份数据的网格写平滑法线；A/B 开关 `[Diag] ModShadingNormals`。
- 旧版 UGUI 文字只用动态字体：测试机上选中的是 Arial。
  - 根因是另一位玩家机器上变身后满屏色块。修复后那位玩家的机器还没再验证。

## 3. 只离线通过、还没实机验证的（按风险从高到低）

1. 版本与兼容握手（加载器 0.4.0 / API 1.2）、单个坏 mod 隔离、联机指纹带平台版本。
2. 表现层持有者（FOV、减速、收枪、原版准星、落点）、技能超时按节点算、按住互斥 `hold_exclusive`。
3. 技能手动画交给 mod：
   - 归属；
   - `show.halt` / `cancel`；
   - `hand_anim.optional`；
   - 砸地扑落段 `SlamDive`（用户的手臂素材由用户 / GPT 提供）。
4. 界面：
   - 强制关闭（按住 Esc 1.5 秒）；
   - `on_error`；
   - 精灵按"图集/名字"取。
5. 自定义幕不打开锁着的原版层。Boss 房传送门在跳过层之后的表现**必须实机看**，依据见 `act_tables.md`。
6. 单一数据源（`platform_spec.json`）、语言回退统一、形态禁止表两层统一。
7. 材质自动适配（`ModMaterials`、PBR 转换、贴图导入规范、离线预览 `--preview-materials`）。

## 4. 半路的工作（可能已经有提交，以 git log 为准）

- **形态准星 pips 样式**：已合入（`389209098` 平台部分、`1cb2702d2` 拳师改用），**还没有实机验证**。样式是中心点加下方横杠，横杠上一排充能段，缺省亮青蓝。参数和日志判据见 `skill_from_scratch.md` 的「形态准星」一节。实机需要看：
  - 观感是否符合用户要的参考布局；
  - 开火时段收缩、恢复时闪一下、空仓时闪红；
  - 超宽屏下会整体按比例缩小（3440×1440 约缩到 0.87）。
  - 验证前要用户执行 `deploy.sh --loader modkit/examples/example_brawler`（会带上用户本地的模型）。
- **完全自定义骨骼**：调研见 `modkit/docs/research/custom_skeleton.md`；已做**阶段 0 基础库、阶段 1 构建期自动改绑、阶段 2 TPP 保留作者骨架**，状态与入口见 `modkit/docs/custom_skeleton.md`。阶段 3 FPP 运行时已离线实现 / 验收，未实机，不能声称整个目标已完成。
  - **当前二进制复核**：旧 IDA 输入与当前测试机不是同一 PE；当前 dumper 工作文件与测试机哈希相同。已补当前挂手入口地址、7 个核心函数的重定位归一化机器码等价和 bones direct call 写入口复核，见调研第 13 节。不是游戏刚更新或崩溃归因的证据。
  - **本地素材与启动验收**：真实 125 / 389 骨本地可选包已构建并装机；用户素材与本地 model.json 未提交，平台测试不依赖它们。新增空材质槽修复 `48be77bbf`、Unity 新建 clip 循环缓存修复 `b7e56d004`，各自完整干净验收通过，当前 assets 为 274 项。最终包 SlamDive 0.35 秒循环，已从 Unity 实际包逐一读取循环属性。启动在 report.json 出现前发生原生 0xc0000005 / 地址 0；临时移出自己的 Loader / DevConsole、只留原有另一个插件启动仍相同崩溃，之后已完整恢复两个 GFMod 原目录。待用户决定是否临时停用原有插件继续单独启动对照；不要擅动它或把现状说成已实机通过。本地详细证据 / 状态在被忽略的 `dev/build/model_integration/checkpoint_latest.json` 与 `验收说明.md`。
  - 新增唯一规格 `skeleton_spec.json`、SDK 源声明解析、`gfassets.skelmap`（七类预设 / 自动识别 / 显式与原生映射 / 链条与歧义检查）、`retarget`（双轴静止偏移 / 两段 IK）；四元数纯运算从 herobody 抽到 rigmath 共用。
  - `gfmod build-model` 输出模板格式：FPP 68 骨、TPP 61 节点且保留作者段长；支持原生人形映射、分视图 map、缩放烘焙、多材质、自带 shader。普通 `gfmod build` 只接生成目录；无 client.json / 加载器接口新增，无版本提升。
  - 阶段 1 端到端 `assets/tests/run_skeleton_pipeline.py` 用自有网格随机骨名、132 / 389 骨，真实 Blender / Unity 打包后普通 gfmod build；只离线，没启停游戏。测试图不能代表用户目标模型或实机效果。
  - 阶段 3 `fpp.mode=retarget`：Loader 0.5.0 / API 1.2，新增按包条目拥有的 hand_rig；骨盆 / 双臂 IK / 扭转骨 / 手指 / 小指姿态驱动、生命周期恢复、原版四状态的完整状态图导入和实际包武器预览。干净副本 runtime1976 / SDK1224 / assets271 / maps88、全部示例、pyc和C#测试通过；13武器121个手clip、8571姿态，484组真实包输入输出Python/C#误差<1e-7；细节和非零的指尖 / 肘点 / 盒外残差见 custom_skeleton.md §8。只离线，没启停游戏，不能宣称实机正常。
  - 阶段 2 `tpp.mode=retarget` 由 bodyretarget 构建期转换 29 个键，保留 389 骨和额外骨，生成挂点 / 包内离线契约；实际 Blender / Unity / gfmod build 通过。可选腿 IK 有不可达帧，残差按 clip 如实报告；不能说完全贴地。CPU posepreview 从实际包蒙皮并支持挂原版 TPP 武器。没有新增第三人称加载器代码，未进游戏。
  - 实际 101 骨架快照冒烟发现末端 Nub 的负缩放（如 Toe0Nub / Finger0Nub），已保留完整 TRS 并报告待烘焙项，不把合法模板误判成坏输入。
  - 阶段 0 干净副本完整验收：runtime 1976、SDK 1218、assets 200、maps 88 通过，无跳过；全部示例构建、41 / 15 个 pyc 编译、loader 构建和 loader.tests 通过。maps 的 cooking / 烘焙工具在测试机 `G:\gfmod_build` 下运行；没有启动游戏。
  - **结论**：可以做到任意骨架。
    - 第三人称全部在构建期重定向，加载器不改。clip 只按 Transform 路径绑定，游戏不调 `GetBoneTransform`。
    - 第一人称前缀拦截 `HeroHandSkinCtrl.ChangeHandSkin`（0x1817c6710，全游戏只有它写 `bones`），复用武器上原有的 `hero_fpp_*_A_L/R` 节点，在 LateUpdate 里做姿态重定向，再用两段 IK 把手腕钉到模板手上。
  - **绕不开的限制**：
    - 持枪动作只驱动模板的 68 根 Biped 骨，额外骨没有动作；
    - 第一人称模板约为人体的 1.7–1.8 倍，作者骨架要整体等比缩放；
    - 渲染器包围盒在运行时改不了（相关 API 被裁剪）；
    - 第三人称必须生成 `Bip001 Prop1/Prop2/Head`、`Bip001`、`TeamIcon` 这几个挂点。
  - **分阶段**（第 10 节）：
    - 0 映射库：4–6 人日
    - 1 构建期改绑：5–8 人日
    - 2 第三人称：6–10 人日
    - 3 第一人称运行时重定向：10–15 人日
    - 4 打磨：3–6 人日
  - 需要实机确认的事项见第 11 节。
  - 主武器握持说明已改正为按 `HeroWeaponConfig[武器 SID]` 匹配；`herocheck_body` 已要求 `AnimCtrl.Center` 非空且在预制体内（名字不是游戏限制），新 retarget 包另核对胸部挂点引用。
- **试玩包**：`modkit/dev/build/release/` 里是 `0cec960ba` 版本，有满屏色块 bug。打光与字体都已实机确认，可以重打（pips 准星已合入，实机看过后再打）。打包规则：
  - 不含开发控制台；
  - 不含古寺（素材授权不明）；
  - 拳师用平台自带的人偶；
  - 说明文件用 ASCII 文件名。
  - **产物不得含开发机路径 / 用户名**：打包前跑 `python3 modkit/skills/gfmod-platform-dev/scripts/scan_paths.py <打包目录>`，命中就不发。modkit 的 C# 工程由 `modkit/Directory.Build.props` 的 `PathMap` 映射成 `/_/modkit/`；BepInEx（`modkit/dev/build/BepInEx`，用户自己的分支，有一处未提交改动 `MetadataHeaderRepair.cs` 已在用，不要还原）的 4 个程序集已用 `dotnet build Runtimes/Unity/BepInEx.Unity.IL2CPP/BepInEx.Unity.IL2CPP.csproj -c Release -p:PathMap=<源码根>/=/_/ -p:ContinuousIntegrationBuild=true -p:GeneratePackageOnBuild=false` 重编并换进 `modkit/dev/dist/.../BepInEx/core/`（旧的备份在 `modkit/dev/build/dist_core_backup_*`；它自带的 `build.sh` 在 arm64 Mac 上因 LibGit2Sharp 跑不了）。测试机已换上并启动正常。
  - **随包附带 `BepInEx/unity-libs/2018.4.36.zip`**（测试机上那份，校验过完好）：BepInEx 首次启动要去 `unity.bepinex.dev` 下载它，玩家网络不通或下载中断时会留下损坏的 zip，报 `End of Central Directory record could not be found`，之后所有插件都不加载。

## 5. 审查清单里还没做的（详见当时的审查结论；按优先级）

- **P1-2 mod 级故障隔离**：扫描阶段已经做了。逻辑层 import / apply 阶段、C# 插件加载失败仍然是全有或全无。另外，`exclusive` 关卡池的跨 mod 冲突要有确定的裁决。
- **P1-4 技能 / 形态的缺省动作开放成声明**：
  - 打断时延时步骤怎么处理；
  - `interrupted_by`；
  - `bounds_window`；
  - 形态进出时自动做的事；
  - `enter_mode` / `leave_mode` 接口。
- **P1-5 底层接口**：
  - C# 侧：技能事件、自定义表现步骤、准星样式、输入、自定义控件、模型 / 资源接入；
  - Python 侧：全局事件（清房间、刷怪、怪物死亡）、`gfmod.spawn`。
- **P1-6 界面增量更新**：现在每次 update 都整树重建，焦点、输入框内容、滚动位置都会丢。还有主题字体、缩放、输入屏蔽可配置。
- **P1-7 开发体验**：热重载（`gfmod reload`）、构建时自动编译 C# 插件、Windows 本机的一键流程、开发模式自动进局。
- **P1-8 联机一致性**：
  - 组队存档过滤 mod 内容；
  - 仪表量（砸地高度）两层各量各的；
  - 界面倒计时由主机计时；
  - 插件重载后拒绝联机。
- **P2**：
  - 日志轮转与每局清零配额；
  - 展示 / 队友模型自动摆放；
  - 玩家可改 mod 键位和 mod 设置；
  - 资源包检查 Unity 版本；
  - 怪物借骨架时写死的周目属性和 Boss 档位；
  - 关卡缺省值；
  - 每帧分配；
  - 文档里过期的几处。
- `examples/build/*/mod.json` 是旧产物，缺 `min_loader`（拳师应为 0.4.0）；`examples/build/example_patch/client.json` 与构建结果不一致。重新生成一次即可。
- 示例拳师的手臂包要用新工具重打：`_EMISSION` / 着色法线 / 贴图导入。需要 Blender 和测试机上的 Unity。

## 6. 用户与分工

- 用户本人负责实机测试，并在游戏里点"确认"进大厅。
- 拳师的第三方模型由用户和另一个代理在本地维护（未入库的 `model.json` 改动、`arms/`、`模型/`）。平台代码不读这些、不提交、不分发。
- 用户偏好：
  - 界面贴近原版观感；
  - 平台要"一劳永逸"地给作者自动适配，并提供底层能力；
  - 不接受顶替原版 ID；
  - 不接受特例式修法；
  - 回复和文档一律用简体中文。
