# 交接：GFMod 平台现状与待办（2026-11-30）

接手的人先读 `AGENTS.md`（含「平台开发与调研准则」），再读 `modkit/skills/gfmod-platform-dev/SKILL.md` 和 `reference/engineering.md`。
然后用 `git log --oneline -60` 了解最近的演进。下面只记录代码和文档里看不出来的东西：哪些验证过、哪些没有、哪些在半路。

## 1. 状态约定

- **实机验证**：用户在测试机上玩过并确认。
- **离线通过**：只跑过测试和构建，没有进游戏。

**2026-12-01 怪物建模链路补记**：第 4 节记录的是各阶段实现时的状态。现在从零本体已用 Unity 2018.4.36f1 实际打包；真实包的骨架、部位、控制器和技能状态通过读包检查。测试机启动回报已确认怪物、技能和前置关登记；尚不能把局内生成、弱点、跃击音效或溶解列入实机验证。通用入口和格式见 [怎么打怪物资源包](../unity/README.md#怎么打怪物资源包单时间轴-fbx)。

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
  - 验证前要用户执行 `deploy.sh --loader modkit/examples/example_brawler`。
- **英雄模型只收游戏骨架**（2026-12-01 用户决定）：mod 作者按游戏骨架分别做第三人称全身、第一人称双臂两套模型，骨骼绑定严格照模板，动作可以自制；规范见 skill `gfmod-modeling`（含两副骨架的骨表），给建模方的要求见 `modkit/docs/modeling_requirements.md`。
  - 任意骨架导入（`gfmod build-model`、`skeleton_spec.json`、`gfassets` 的 skelmap / rebind / retarget / bodyretarget / handrig / heromodel、加载器 `HandRig*` 与 client.json 的 `hand_rig`、`custom_skeleton.md`）已整体移除，对应提交 `1a55ead04`…`c783ded77`。它们只离线通过、从未实机。
  - 加载器版本没有回退：0.5.0 是带 `hand_rig` 的那一版（快照留作历史），`hand_rig` 在 0.6.0 的功能表里去掉。
  - 从那批提交里留下的三处与骨架无关的修正：技能手构建器打包前重载新建 clip（Unity 2018.4 循环标志，见 `hero_animation.md`）；`herocheck_body` 报 `AnimCtrl.Center` 为空；`hero_from_scratch.md` 第 9 节主武器握持按 `HeroWeaponConfig[武器 SID]` 匹配。循环标志那处的 Unity 入口改动没有重新在测试机上打包验证。
  - 调研 `modkit/docs/research/custom_skeleton.md` 留作游戏机制依据（挂手入口、武器骨架、挂点、当前二进制复核），方案部分不再执行。
  - 用户本地那份带 `hand_rig` 的拳师 `model.json` 备份在被忽略的 `modkit/dev/build/custom_skeleton_backup/pugilist_model.json`；工作区的已恢复成入库的模板格式。用户的第三方素材要按建模要求重做后才能用。
- **怪物用自有骨架 / 自有动作的模型**（2026-12-01，调研 `research/monster_custom_model.md` 第 7 节的第 0、1 阶段；加载器 0.7.0）：**只离线通过，未实机**，仓库里也没有自有骨架怪物的资源包示例（要 Unity 打）。
  - 第 0 阶段：预制体约定文档 `monster_modeling.md`；`gfmod build` 对 `bundle.prefabs[motion 号]` 读包核对（`gfassets/monstercheck.py`，复用 `herocheck_body.read_prefab`，tag / 层表取 Unity 工程的 `TagManager.asset`）；
    Unity 桩补了 `HitedShakeCtrl / HeadShakeCtrl / FlawInfo / TransformAnimationMusicCtrl / M1PositionConstraint / M1RotationConstraint / RandomPoint / RagdollCtrl`（`verify_layout.py --dirs` 用原版 2101 实例核对全部吻合）。
  - 第 1 阶段：`model.json` 的 `body`（逻辑层 `g_ModelDefine` + 客户端半径 / 高 / 头顶高度 / 跳跃时间同一份）与 `client`（死亡方式 / 延时 / 命中材质 / 消散挂点 / 斩杀失衡布娃娃置空），只写自己模型号的行；
    `monster_anim` 对换了本体的怪物改按资源包 controller 核对，state 带 `layer`（加载器按层 CrossFade）。
  - 没做：`@monster` 的出生动作 / 出生特效（`m_BornActionInfo / m_CreateEffect`）——依据够（CL `cl_monster/mobject.py:128-137`、`linenewmonsterctrl.py:383-386`），但功能表认不出装饰器的新参数，
    旧加载器的运行时会在 import 时 TypeError 而不是按 `min_loader` 拒绝，要先给 `features.logic_names` 加"关键字参数"的登记；出生 / 行走 / 消散特效号（离线核对不了号是否存在）；本体音效；第 3 阶段（第 2 阶段见下一条）。
  - 实机要看：自有骨架怪能刷出、日志没有 `MonsterModelError` / 空引用；血条位置；打头算弱点；移动 / 受击 / 死亡动作；`die_type: 0` 死后溶解、不出现原版怪的布娃娃；
    客户端 `GFDIAG monster model-row sid=… model=… radius= … ragdoll=cleared`、`GFDIAG skill monster_anim … state= layer=`；逻辑层 `check_monster.py` 看 `g_ModelDefine[模型号]` 是 `body` 的值；`body` 改大后范围技能命中范围与模型一致、寻路不卡墙。
- **从零的怪物模型**（2026-12-01，调研 `research/monster_custom_model.md` 第 7 节第 2 阶段；加载器 0.9.0）：**只离线通过，未实机**，仓库里也没有从零模型的资源包示例（要 Unity 打）。
  起因是用户的反馈"怎么还有原版怪的事儿？不是从零添加的新怪物吗？"。
  - 做了：`model.json` 不写 `motion` = 从零的模型。`bundle.prefabs` 的键是角色名 `body`（必填）/ `gallery` / `dead`（死亡方式 1 / 2 必填）/ `slay` / `unbalance`，产物里写成 `bundle.roles`、`motion: null`；
    `body` 六项与 `client.die_type / delay_die / delay_destroy` 必填，`client.ragdoll / disappear_effect_pos` 与模板用的 `materials / meshes / nodes / animations …` 不适用。规格只在 `sdk/gfmod_sdk/monstermodel.py`（导出到 `Spec.MonsterModel`），
    SDK 构建期（`check_scratch`）、加载器扫描（`MonsterModelSpec.Check`）、运行时（`_monster.scratch_body_missing`）同一组规则。
    加载器：`MonsterAssets`（新）按 `Res/Characters/Monsters/Common/<模型号>/<模型号><后缀>` 直接交出资源包预制体，接在 `ModResources` 的现有入口上（与从零英雄 / mod 地图同一处，怪物的创建入口逐个核对见文件头），不载入原版模板；
    `MonsterScratch`（新）无参构造 modeldata 行，路径按角色、音效 / 特效置空、读者没确认的 `AdsorbRange 1 / RagdollTime 2 / Showable 1` 取原版多数值，再经原有的 `ApplyModelRow` 写 body / client。
    运行时：`g_ModelDefine[模型号]` 整项由 `body` 生成（`model_define(None, body)`）。写了 `motion` 的写法行为不变。请求路径的规范化抽成 `ModelPaths.NormalizeRequest`（从零英雄的 `RoleOf` 也改用它）。
  - 测试里因版本 / 语义变化改的两处（不是降低断言）：`loader.tests/VersionTests.cs` "过新的 mod"的样例版本从 0.9.0 改成 99.0.0（0.9.0 现在是当前版本）；
    `WorkshopTests.cs` "缺字段的报错文本"的 `monsters[0].model.motion 缺失` 样例换成 `weapons[0].model.motion 缺失`（怪物的 motion 0.9.0 起可以不写）。
  - 界线（当时没做）：逻辑层的**种类号**仍借原版——已由下一条「怪物自己的种类号」（加载器 0.10.0）改掉。
    从零模型的 `dead` / `slay` / `unbalance` 预制体构建期不读包核对（只核对 `body`）。同一个资源包文件被一只写 `motion`、一只从零的怪物共用时会各载一次（Unity 拒绝重复载入），没处理。
  - 推断、待实机：音效 / 特效置空在游戏里安静无报错（依据是原版有同样配置的行与读者遇空跳过）；`AdsorbRange / RagdollTime / Showable` 的取值没有副作用（读者没找全，见 `loader/MonsterModelSpec.cs`）；
    资源入口覆盖了怪物的全部创建路径（只按旧版 IDA 库的调用序列核对，当前版没逐条复核）；`PreCreateModelAndEffect` 会不会对 mod 模型号调用。
  - 实机判据：做一个从零的自有骨架怪（先 `die_type: 0` 只给 `body`，再试 `die_type: 1` 加 `dead`），刷几只、打死、再刷、换局：`LogOutput.log` 有 `GFDIAG monster-scratch model-row monster=… body=Res/Characters/Monsters/Common/<模型号>/<模型号> …`、
    `GFDIAG monster model-row … motion=none(scratch) …`、`GFDIAG monster-scratch res-hit-body … shaders_missing=0`、`res-Load-body … -> mod prefab`（死亡方式 1 再看 `res-Load-dead`），
    没有 `res-missing-` / `bundle-failed` / `res-error` / `GFDIAG res-miss`、没有"检测到资源缺失"提示；全程不出现原版怪的模型；逻辑层 `check_monster.py` 的 `g_ModelDefine[模型号]` 只有 body 的六项。
- **怪物自己的种类号**（2026-12-01，调研 `research/monster_own_kind.md` 第 6 节的第 1、2 阶段；加载器 0.10.0）：**只离线通过，未实机**。
  用户的决定：不再共用原版种类号（击杀会被成就 / 赛季任务算成原版那一种，调研 0.3）；`base=` 也改；种类规则由平台**按档位自动登记**，作者只声明档位；破绽由作者定制、缺省不登记。
  - 做了：种类号（`m_DataSID`、`m_FlawSID`）= sid，`skeleton=` 与 `base=` 都是；私有模板（`base=` 现在总是建，= base 模板的子类）登记进 `cl_platformdata.g_MonsterConfigModule[sid]`，
    去掉了覆盖 `InitBaseData / GetCreateDelayFrame / GetCreateEffect` 的做法；`@monster(tier="normal"|"elite"|"boss")`（`elite=` 是兼容写法，现在两种写法都能写）设模板 `m_FightType` 的档位位；
    按档位自动登记 `g_MonsterAttrClassify[sid]`（普通 3 / 精英 1 / Boss 1）；`flaw={...}` 声明破绽（13 个参数 + range / weakness / share / execute_immune，写了必须写 tier；
    必填 size、unbalance_prob，精英 / Boss 另要 unbalance_kill_line），两张表同写。规格只在 `sdk/gfmod_sdk/monsterkind.py`（= 运行时 `_monsterkind.py`，逐字相同），SDK 构建期与运行时登记同一组规则。
    加载器：`monsterdata` 行 `DataSID = sid`、`KillLineUpLimit / ImmuneKill` = 声明（没声明 0 / 0）、`FightType` 档位位 = tier（`MonsterFlags.ApplyTier`，规则与逻辑层统一）；声明了破绽补 `monsterflawdata[sid]`（`MonsterFlawTablePatch`）；
    `client.json` 怪物行新增 `data_sid / tier / flaw`（不再写 `elite`），扫描核对（`MonsterKind.Check`）。示例 `example_brute` / `example_stage` 改成显式 `tier="normal"` + `flaw`（数值照原来借的那一种原版怪）。
  - 语义变化与兼容：每个怪物的产物都带 `data_sid`（功能表 0.10.0），所以有怪物的 mod 都要求加载器 ≥ 0.10.0——旧加载器按 `min_loader` 剔出（"需要加载器 ≥ 0.10.0"），
    不会让旧运行时按"共用原版种类号"去跑新产物（旧运行时也不认 `tier= / flaw=`，import 会 TypeError）。新加载器 + 0.10.0 以前的产物：逻辑层由新运行时按新语义跑（种类号 = sid、按档位登记、不登记破绽），
    客户端读旧字段 `elite` 当档位、`DataSID` 照样写 sid、不补破绽行，两层一致；所以没有递增 `structure`。旧产物里原来"借来的"破绽 / 属性分类会变成按档位的缺省（没有破绽）。
  - 因语义变化改的已有测试：runtime `test_monster.py`（种类号断言 2101 -> 40011、`test_same_data_sid_as_base_is_allowed_explicitly` 改成写 `m_DataSID` 一律报错、inspect 的 `own_template` 换成 `kind`、
    存档过滤测试里 mod 怪物对象的 `m_DataSID` 改成自己的号）、`test_monster_skeleton.py`（种类号、`'InitBaseData' in __dict__` 换成查模板缓存、`elite` 报错文字改中文、
    `elite` 不再是只有 skeleton 能写的参数）、`test_example_brute.py`、`test_level.py`；SDK `test_monster_skeleton.py` / `test_stage.py` / `test_example_brute.py`（client.json 行的字段）、`test_monster_model.py`（`min_loader` 现在都是 0.10.0，模型功能各自的版本改按去掉种类字段的 client.json 算）；
    loader.tests `MonsterSkillTests`（`Elite` -> `Tier`，`ApplyElite` -> `ApplyTier`：elite=false 对首领现在也改成普通，与逻辑层统一）、`MonsterContractTests`、`VersionTests`（0.10.0）。
  - 没做：调研第 6 节第 3 阶段（不要骨架的从零种类）与第 4 阶段（进刷怪池 / 线路 BaseSID / 同种类多实例）；"照抄某只原版怪的规则行"的显式写法（按档位自动登记已覆盖，用户同意可选不做）；
    `monsterconfig_16` 不补行（只用于预载）；按 Boss / 精英**档位位**判断的成就 / 赛季任务（约 40 个文件）仍会计入 mod 怪物（不看种类号，同通用击杀计数）；用户 2026-12-01 定：不拦，mod 怪不计入按种类的成就没问题，只要求不影响秘卷生效（看档位的效果读 `m_FightType`，不看种类号）；
    `examples/build/` 除拳师外已于 2026-12-01 重新生成（act / brute / ember / patch / ricochet / stage），SDK 与 `loader.tests` 的一致性比对恢复为整份比对；`example_stage` 的地图逻辑包随 `0cd193662`（安全盒顶部留 30 米）换了内容哈希。
  - 推断、待实机：模板缓存登记在游戏里生效（`GetMonsterConfig` 先查缓存，CL 源码证实，实机没看）；`MonsterInfoData.GetFlawData` 在 `monsterflawdata` 补行之后读（与 `monsterdata` 补行同一时机）；
    不声明破绽时别的效果直接给概率的失衡是 0 帧、立刻结束；Boss 档位放在普通骨架上的客户端显示（Boss 面板、图标取克隆行的 `IconID / PhaseInfo`）；
    2026-11-28 的"全新种类号在轮回模式认不出遗物 / 词条规则"没找到路径（遗物数、超级化都按 `m_FightType` / `m_BanPF`）。
  - 实机判据：装 `example_brute`（`deploy.sh --loader`）刷 40101（`spawn_monster.py`）——逻辑层 `check_monster.py -- 40101` 显示 `种类号 DataSID 40101`、`模板登记在缓存=True 档位 normal 属性分类 3`、
    破绽一行（`FlawSize 178`、`FlawUnbalanceProb 3000`）与 `范围 [45]`；客户端 `LogOutput.log` 有 `GFDIAG monster row sid=40101 … data_sid=40101 … tier=normal … kill_line_up=10000 immune_kill=0`、
    `GFDIAG monster flaw-row sid=40101 … KillLineUpLimit=10000 ImmuneKill=0`；用处决者 218 打它：45 米内出破绽、能打出弱点破绽 / 失衡、低血可处决、客户端斩杀线显示正常；
    杀它之后逻辑层没有成就的 `addstat`（`cl_achievement/mobject.py:121`）；不声明破绽的怪（如 `example_stage` 去掉 flaw）218 打它没有破绽、不报错；
    轮回模式里比对同档原版怪带的遗物 / 词条数；征服模式妖化后仍有破绽；全程没有 `PythonError` / `upload error` / `KeyError`。

- **mod 自带的声音**（2026-12-01，调研 `research/custom_audio.md` 第 9 节的第 1 阶段；加载器 0.8.0）：**只离线通过，未实机**（Unity 音频能不能出声、分组能不能按名字取到都还是静态证据）。
  - 做了：`sound` 步骤 `path="mod:<相对路径>.wav"` + `volume / pitch / bus / space`（英雄 / 武器 / 怪物技能、枪口），产物规范化成新键 `wav / bus / space / volume / pitch`（调研草案写的 `clip` 与 `weapon_anim` 的 `clip` 同路径，功能表分不开，改名 `wav`）；
    构建期 WAV 核对 `gfmod_sdk/wav.py`（上限：单个 30 秒、每 mod 解码后 32 MB，工具链的选择）；加载器 `WavDecode`（两层同一组样本 `sdk/tests/data/wav_vectors.json`）、`ModAudioModel.cs`（扫描期核对、名额）、`ModAudio.cs`（片段缓存、`MasterBUS` 分组按名字找、声源对象池、到点回收、`HeroWar.Begin / End` 全停）；
    示例 `example_ricochet` 的光球射线 9863 枪口叠一声程序合成的 `sounds/orb_zap.wav`（`tools/make_sounds.py`）；开发期探针 `ModAudioProbe.cs`（标记文件 `BepInEx/gfmod/sound_probe`，见 `gfmod-debug`）。
  - 没做：资源包里的声音（`mod:<包>.bundle#…` 构建期明确报"暂不支持"）、衰减模板、`FireVisuals` 包缓存重构（第 2 阶段）；英雄 / 怪物本体音效（第 3 阶段）；Wwise bank（第 4 阶段）；形态 `enter / exit` 里的 `mod:` 声音（形态时间线本来就不执行 `sound`，构建期报错）。
  - 实机第一步：游戏目录 `BepInEx/gfmod/` 下建空文件 `sound_probe` → 启动游戏（进大厅时会先跑一遍，这时是大厅的监听器）→ 进一局 → 再改写一次这个文件（任意内容保存）→ 听三声 440 Hz 测试音（2D、前方 2 米、前方 20 米）；
    看 `LogOutput.log` 的 `GFDIAG sound probe`：`group name=Hero_skill / Hero_skill_3D / Wpn_2D / Wpn_3D / Monster / Hero_voc / UI found=yes`、`mixer-param SFXVolume=…dB`、`tone=… result=played` 与 `isPlaying=True`、`listener …`（战斗中应恰好一个启用、在英雄 / 相机上）、`master-audio bus= mixer-group=`（核对调研 11 节"总线名与分组名是否对应"）；
    拖"音效"滑条后再改写文件，`SFXVolume` 与响度跟着变、滑到 0 无声；切出窗口无声。然后装 `example_ricochet`（`deploy.sh --loader`）用三连发射线枪的点射模式开火，听"嗞"，看 `GFDIAG sound mod sid=9863 … group=Wpn_3D result=played` 与 `sound clip-load file=sounds/orb_zap.wav`；队友客户端也应听到（`for` 缺省 all）。
  - 推断、待实机：运行时 `AudioClip.Create + SetData` 在本版本出声（游戏的 Steam 语音同一路）；`Resources.FindObjectsOfTypeAll<AudioMixerGroup>` 能按 `audioMixer.name == "MasterBUS"` 找到分组；Unity 缺省衰减在游戏尺度下的听感（决定第 2 阶段要不要衰减模板）；激战里 32 路真实发声是否被游戏自己的声音占满。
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
- **英雄缺省形态（常驻形态）**：`@hero(default_mode=)` 与可以不写 `enter` 的 `@mode`，加载器 0.6.0 / API 1.2；示例拳师改成常驻拳法形态（去掉切换技能 9090）。
  逻辑层挂 `CBaseHero.EnterScene / OnRelife`，客户端在出生视图 / 换关 / 复活三个时点确定性进入。只离线通过，**未实机**；挂点依据、时序分析与日志判据见 `skill_from_scratch.md`「缺省形态」。
  入库的 `examples/build/example_brawler` 没有重新生成（仍是带 9090 的旧产物，`loader.tests` 的示例断言对着它）。
- `examples/build/example_brawler` 仍是旧产物（带 9090、缺 `min_loader`）：用户 2026-12-01 说拳师暂时不动，会另行按 skill 更新；其余示例产物已重新生成。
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
