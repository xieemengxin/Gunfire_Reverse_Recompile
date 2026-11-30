# 自定义骨架接入：实现状态与工具

设计依据与 IDA 地址见 [调研](research/custom_skeleton.md)。本页区分已经交付的离线工具和仍未交付的游戏能力，不用调研草案冒充可用接口。

## 1. 阶段与状态

| 阶段 | 交付 | 状态 |
|---|---|---|
| 0 | 语义映射、声明解析、静止偏移 / 等比缩放、解析 IK、离线骨架图 | 已实现；纯离线，无实机项目 |
| 1 | 作者模型 / 动作自动改绑到现有模板格式 | 已实现，工具链离线验证；未进游戏 |
| 2 | 第三人称保留作者骨架，构建期转换 29 个 clip 键并生成挂点 | 已实现，工具链离线验证；未进游戏 |
| 3 | 第一人称拦截 ChangeHandSkin、运行时重定向与两段 IK、武器动作预览 | 已实现，完整离线验收；未进游戏 |
| 4 | 按实机证据处理大包围盒、手掌贴合、弹簧等 | 未实现，按需 |

**源目录与运行时模型目录分开。** `gfmod build-model` 读取带骨架声明的源目录，生成不含源段的运行时模型目录；`@hero(model=...)` 指向生成目录，之后照常 `gfmod build`。普通 `gfmod build` 不启动 Blender / Unity，不把未转换的源声明当成已构建资源。阶段 0–2 没有新增 client.json 字段、加载器代码或游戏逻辑接口，因此没有提升加载器 / API 版本。

后续模式统一：`template` = 原有模板格式；`rebind` = 自动改绑后输出模板骨；`retarget` = 保留作者骨并转换模板动作（TPP 构建期、FPP 运行时）。未交付的管线不得通过静默降级冒充实现。

## 2. 规格与数据流

- 唯一规格：`sdk/gfmod_sdk/data/skeleton_spec.json`（角色、父角色、必需链、预设别名、自动识别标记、参数缺省）。
- SDK 解析：`sdk/gfmod_sdk/skeleton.py`。检查字段类型 / 路径 / 枚举；`source` 必须在模型目录内，不能通过符号链接逃出。
- 映射：`assets/gfassets/skelmap.py`；全路径是身份，短名有歧义就要求明确路径。
- 数学：`assets/gfassets/retarget.py`；现有四元数计算从 herobody 抽到 `rigmath.py` 共用，原调用保持不变。
- 改绑：`assets/gfassets/rebind.py`（纯几何 / 权重 / 动作转换）；`heromodel.py` 编排构建，`templates/blender_model.py` 只负责导入、快照与 FBX 导出。材质仍走 `pbr` / `ModMaterials`，不另做着色路径。
- 测试向量：`assets/tests/data/retarget_vectors.json`。几何期望手工构造，后续 C# 必须读同一组向量。

标准角色覆盖躯干、双臂、双腿、五指各三节；扭转角色是平台扩展，不是 Unity HumanBodyBones 的一一复刻。预设：Mixamo、UE4、UE5、Rigify、VRM、Biped、Unity Humanoid。

自动选择预设时先比较特征节点，再比较可匹配角色数；同等候选若给某角色不同骨，保留歧义，不凭顺序挑一个。映射优先级是：作者显式 map（含 null）> 文件内人形映射 > 预设 > 通用名字猜测。最后一级给出低置信度结果，但在作者用 map 确认之前不允许转换。

左右与坐标检查的前提是快照已归一到 Unity 空间、+Z 朝前，左上臂的 X 小于右上臂。比例只取两侧平均臂长算一个 k，不独立拉长左右臂。0.3–5 是单位异常的检查提示，不是引擎比例限制。

## 3. 当前离线入口

阶段 0 使用已导出的骨架快照，不直接读取 FBX / VRM：

```bash
PYTHONPATH=modkit/assets python3 -m gfassets.skelmap <model.json> \
  --rig <骨架快照.json> --usage fpp -o <映射报告.json> \
  --preview <骨架图.svg> [--template <101骨架快照.json>]
```

源声明示例（给 `skelmap` / `build-model`，不是可直接分发的运行时模型）：

```json
{
  "format": 1,
  "kind": "hero",
  "skeleton": {
    "source": "body/hero.fbx",
    "preset": "auto",
    "map": {"r_hand": "RightHand", "l_upper_arm_twist": null,
            "l_upper_leg": {"fpp": null, "tpp": "LeftUpLeg"}}
  },
  "fpp": {"mode": "rebind", "scale": "auto"},
  "tpp": {"mode": "rebind", "template": "110", "sockets": "auto", "feet": "none"}
}
```

`--rig` 快照为 `{ "nodes": [...], "human_bones": {...} }`：

- nodes 每项是 `{path, name, parent, position, rotation, scale}`；与 handskel 相同，Unity 空间，四元数 xyzw，parent 为完整父路径或根的空串。
- 不要求输入按父先子后排列，入口会排序和核对。
- `human_bones` 可省略；存在时为标准角色 → 骨名 / 路径。文件格式自身的人形枚举由后续导入器转换到标准角色。
- `bone` / `deform` 可标明非骨节点与控制骨；原路径和完整 TRS 保留。
- 原版末端 Nub 带 (-1,-1,-1) 缩放，不能一律拒收。报告 `scale_bake` 列出待转换管线烘焙的缩放；不从反射矩阵强取一个错误旋转。

报告列每个角色的路径、候选、来源、置信度、未映射节点、主链骨长、缩放待烘焙项和错误。即使报告失败也写出对应表，退出码为 1；转换端必须调用 `require_valid`，不能只读 mapping 跳过 errors。

SVG 给出正面 / 侧面、主链标签，悬停节点可看完整路径。它是骨架检查图，不是游戏渲染。

给 `--template` 时，额外输出 FPP 的统一缩放和六个主链关节的静止偏移 / 局部骨向。手掌的第二轴来自手腕、中指根、拇指根，不假设作者骨的局部 Y 就是掌面。手指 / 扭转骨的完整编译数据与资源包驱动将在构建阶段接入，不把这个主链校准报告冒充完整运行时配置。

## 4. IK 与当前测试

解析解以模板铰链法线定肘平面；接近伸直时不以不稳定的肘点定平面。完全重合目标使用明确的静止方向。退化法线报错，不随机选世界轴掩盖输入问题。

允许拉伸时先增加前臂有效长度，再求余弦解；增加上限为原总臂长 × stretch，供驱动端用平移实现，不缩放骨。只扩大 d 的上限而仍用原 a/b 求解会得到 cosα > 1，这是对调研公式的补全。

专项测试涵盖：七类命名、原生 / 显式优先级、歧义、低置信度确认、零长链、错链、左右反置、125 根以上骨架、负缩放末端、任意骨轴与掌面双轴对齐，以及可达 / 太远 / 太近 / 完全折叠 / 拉伸边界。

阶段 0 验收（2026-11-30，干净工作副本，不带用户模型改动）：runtime 1976、SDK 1218、assets 200、maps 88 项通过，无跳过；maps 包含测试机上的 PhysX cooking / Recast 烘焙。运行时 / skills 游戏脚本分别编译 41 / 15 个，failed=0；全部 10 个示例构建通过，加载器 0 Error(s)，loader.tests ALL PASSED。可选的仓库人偶、原版资源缓存和古寺现成包仅作为原有测试 / 示例构建的本地输入，没有进入本阶段提交。

真实 101 导出骨架的映射冒烟：68 根模板骨可解析，双侧臂长均约 0.551985 + 0.448321 m，必需角色无缺失。程序构造骨架对该模板的主链校准 k=1.818738，方向残差 <1e-14；这只证明静止校准，不证明真实模型动画质量。

尚未证明的内容：真实模型改绑质量、第三人称持枪、第一人称同步时序、包围盒剔除、双持 / 赛季 / 装置手生命周期、运行时性能。阶段 0 没有游戏包，不存在新增实机日志判据。

## 5. 后续实机门槛

- 阶段 1：现有 `GFDIAG hand ... leftSmr=True rightSmr=True`、各角色资源命中、`GFDIAG mat ... missing=0`；用户检查各种枪与技能手，确认外形压缩可接受。
- 阶段 2：用户检查队友动作、五种展示、主 / 副武器、标记、观战、倒地救援；构建报告证明挂点契约。无需新增第三人称加载器代码。
- 阶段 3：新增 `hand-rig bind where=weapon|installation|season` 和清理 / 残差诊断；用户验证无一帧滞后、双持显隐与材质、包围盒及跨局清理。预计性能不是已测结果。

每阶段完整离线验收后单独提交。平台测试只用仓库模型 / 示例手臂和程序构造数据；本地第三方素材不进入测试依赖或提交。

## 6. 阶段 1：构建任意骨架源模型

```bash
modkit/sdk/gfmod build-model <源模型目录> -o <空的运行时模型目录> --career <自己的Career> --name <产物前缀>
# 只准备 FBX / 身体规格 / 报告，不运行 Unity，不生成可发布 model.json：
modkit/sdk/gfmod build-model <源模型目录> -o <空目录> --career <Career> --prepare-only
```

- 依赖 Blender 4.2+、UnityPy、numpy / Pillow。读取 Unity `.fbx.meta` 人形映射还需主机侧 PyYAML。
- 源格式：FBX、blend、glTF / GLB、VRM。Blender 以 `--factory-startup --disable-autoexec --python-exit-code 1` 运行，不保存源文件。
- `skeleton.source` 是共用源文件；分开的手 / 身体可用 `fpp.source`、`tpp.source` 指定，仍只维护一张 map。单元格可为字符串、null 或 `{fpp: ..., tpp: ...}`；没指定某视图时走该视图的自动识别。
- VRM 0 / 1 `humanBones`、Unity `.fbx.meta` 的 `humanDescription.human` 先于名字预设。VRM 1 拇指的 Metacarpal / Proximal / Distal 对应 thumb1 / 2 / 3。
- 目前 FPP 可用 `template`、`rebind`，TPP 另支持 `retarget`（见第 7 节）；FPP `retarget` 见第 8 节，输出加载器 0.5.0 的驱动表。FPP `scale` 是整体缩放；`little` 的 ring / rest 将模板缺失的小指权重并到无名指 / 手掌。`ik`、`offsets`、`retarget_states`、`feet=plant` 不用于 rebind，写了就报错，不接受后忽略。
- rebind 会合并额外骨，`extra_bones=anim` 不能保留，明确报错；保留额外骨与作者骨架请用 retarget（TPP 见第 7 节，FPP 见第 8 节）。

### 6.1 模型、动作与材质描述

骨骼只需映射，不再手工对齐 / 改名。左右网格、技能手状态与材质仍需符合已有英雄资源声明：

- 没有 `fpp.build` 时，源文件须恰好含 `hero_fpp_<Career>_A_L/R` 两块网格，源动作同名于 `hand.states`；默认状态 / 形态待机循环，其余状态不推断过渡。
- 不同网格名、额外部件、take 名或一次性状态过渡，用 `fpp.build` 指向现有 `GFModHeroHandBuild` JSON 描述（见 `hero_animation.md`）。骨架 / FBX 由平台生成，作者不再维护模板骨表。
- renderer 的 `materials: [材质名...]` 必须与源子网格一一对应；不写时沿用 `material` 单材质语义。构建保留子网格 / UV，超过 65k 顶点使用 UInt32，着色法线按平台规则生成。
- 身体借用 110 的 29 个 clip 键；源动作名等于键或 `角色.键` 时覆盖，仍过循环 / 原地 / 路径检查。
- 标准 Principled PBR 可从源读；自定义节点树或自管贴图槽，用 `fpp.build` / `tpp.build` 的 `materials` 提供常规 PBR 贴图，统一送入 `gfassets.pbr`，不手调 shader 掩盖导入问题。
- 输出自动登记逐材质 shader / 参数，自带 shader 只有一处注册并指向新包，不会被默认 Character 覆盖。源文件不混进分发目录，只复制清单中的运行时包 / 图标。

### 6.2 转换与检查

- FPP 输出 68 骨模板；TPP 输出 61 节点模板，但关节段长取作者模型、骨轴 / 层级取模板。不能只按骨盆高度放大原版上下身比例，否则真人输入上身会超过三米。
- 源缩放烘焙进几何和关节位置，先取世界刚性姿态再求局部 TRS；不让微小非等比缩放累积剪切，不放宽 Rig 的断言。
- 顶点按语义框架变形、法线用逆转置；最多四个正权重，额外骨并到真实映射祖先；没有祖先直接报错，不塞骨盆。报告列权重合并项。
- 保留模板层级，但 FPP renderer 骨表只列实际用骨；共用 bones_like 的部件取并集。不能加未用 Nub：部分武器没有它，原版按名跳过会让 bindpose 索引错位。
- 动作按世界静止偏移换轴，保持模板关节长度 / 缩放，重心根搬位移。实际 Unity 包再过 `herocheck`，不以 FBX 导出成功代替包验证。
- `build_report.json` 含源 / 目标骨数、映射、缩放、烘焙项、权重合并和动作。完整日志留在命令打印的工作目录，不混进发布模型。

### 6.3 端到端验收

```bash
python3 modkit/assets/tests/run_skeleton_pipeline.py --out <空目录>
```

只用仓库自有网格，随机化骨名并扩展至 FPP 132 / TPP 389 骨，经过真实 Blender / Unity 2018.4 输出 68 / 61 骨格式；检查两材质子网格、自带 shader 单次注册、TPP 身高、骨表不含未用骨，最后真实 `gfmod build`。生成英雄仍用自己的 SID / Career / Shape，不顶替原版 ID。

这是平台夹具验收，不是用户目标模型的接入效果；测试图、原始素材图和实机图必须标明来源。阶段 1 尚未进游戏，实机判据仍见第 5 节。


## 7. 阶段 2：第三人称完整作者骨架

源声明仍用一张骨骼映射，只把第三人称模式换成：

```json
"tpp": {"mode": "retarget", "template": "110", "sockets": "auto", "feet": "none"}
```

- `bodyretarget.py` 负责纯数学转换，仍经 `gfmod build-model` 编排；Unity 身体构建器只读转换结果。第三人称没有新增加载器补丁、client.json 字段或接口，不提升加载器 / API 版本。
- 保留作者全部骨节点、父子关系、静止变换、网格、子网格和权重，不合并扭转骨 / 衣服骨。作者节点加统一 `gfmod:` 命名空间，避免与游戏按名查找的挂点抢名字。renderer 的骨索引只含实际有权重的骨，未用节点仍在骨架中。
- 110 的 29 个动作键以 30 fps 采样，映射骨的世界旋转经过语义双轴静止校准后换回作者局部轴；骨盆轨迹按骨盆到脚趾的高度比缩放。额外骨在借用动作中不写曲线，保持作者静止局部姿态并跟随父骨。
- 作者 Action 名为键或 `角色.键` 时照旧覆盖。完整作者 Transform 位置 / 旋转 / 缩放（包括额外骨）保留；零缩放和无法用单个 Transform 表示的剪切报错。覆盖动作仍检查路径、原地位移和循环首尾；自定义骨架的所有位置 / 缩放曲线也查循环接缝。
- 借用的原版 110 部分循环本身有 24–30° 首末帧差，构建器在最后 0.1 秒平滑闭合，再做 IK；**不替作者的覆盖动作自动抹掉接缝检查**。
- `feet=plant` 启用双腿两段 IK，脚踝目标为缩放后的模板轨迹，加上随骨盆旋转的作者 / 模板静止腿形差，不拉伸骨长。静止差不能固定在世界坐标里，否则转身时腿会被撑开；专项测试检查全身偏航前后的解算等变性。比例不同的骨架不保证每帧可达：超出时取最近可达点；报告逐 clip 的 `ik_samples`、`ik_unreachable`、`ik_max_error`（实际解算脚踝与目标的距离，米）。它是减少滑步的可选项，不是“脚必定钉地”的保证；`feet=none` 不做腿 IK。

### 7.1 挂点与包检查

唯一挂点表在 `skeleton_spec.json.tpp`。构建期生成 `All_Root` 父节点、`Bip001`、Prop1 / Prop2、Head、Spine / Spine1 / Pelvis、Footsteps 以及双侧 Foot / Toe0 空节点；后三组供既有站位核对复用。`TeamIcon` 由 Unity 构建器放在预制体根下，`AnimCtrl.Center` 显式引用胸部挂点。

武器挂点位置取模板 Prop 相对手腕的偏移，按掌长比缩放；没有中指根时保留模板偏移并在源映射报告中可见，不以臂长代替掌长。挂点世界旋转匹配模板，以免作者的骨轴让枪歪转。骨架名不是英雄 / 武器 SID，不涉及顶替原版 ID。

包内附只供离线检查的 `gfmod_skeleton_contract` TextAsset：作者节点和静止变换、挂点的父骨 / 校准变换、胸部引用。`herocheck_body` 独立核对既有游戏结构和这份构建契约，能抓到作者骨丢失、层级变更、静止变换变更、挂点缺失 / 错父级 / 错轴、骨上的 CapsuleCollider、Center 空引用或错误引用。旧格式没有契约时仍按游戏真实要求检查；Center 名字任意，但引用不能空。

身高来自作者网格，供 TeamIcon / 根碰撞器 / 构建期 renderer 包围盒使用；运行时裁剪掉的包围盒 API 不调用。五种角色的站位继续复用 `herobody.write_clips`，不另写一套。材质照旧由 PBR / ModMaterials 处理。

### 7.2 离线预览与验收

```bash
python3 modkit/assets/tests/run_skeleton_pipeline.py --out <空目录> --tpp-mode retarget --feet plant
PYTHONPATH=modkit/assets python3 -m gfassets.posepreview <包> <前缀> -o <联系表.png> --title "repository fixture / offline only"
PYTHONPATH=modkit/assets python3 -m gfassets.posepreview <包> <前缀> -o <持枪联系表.png> --weapon 1202 --title "repository fixture / offline only"
```

端到端用仓库自有 389 骨夹具，真实 Blender → Unity → herocheck → 普通 gfmod build，骨数保持 389，同时回归 FPP rebind。`posepreview` 从**实际包**解码 clip、bindpose、骨索引、材质，CPU FK / 蒙皮，无需 GPU；持枪预览按 TPP 第一个子节点规则挂到 Prop1，保留武器预制体变换。光照是 matpreview 的近似模型，不含游戏阴影、描边、法线贴图，不能当实机图。

**未实机验证**。本阶段没有新运行时诊断行，实机须看既有 `GFDIAG hero-scratch res-hit-*`、`GFDIAG mat owner=hero:<号> role=... missing=0`，没有挂点 / Center 空引用、PATCHFAIL、res-miss；用户检查五种展示站位、队友站跑 / 倒地爬行 / 救援、主副武器 / 双持挂载、标记与观战。离线契约通过不能代替这些画面验收。第一人称保留作者骨架见第 8 节。


## 8. 阶段 3：第一人称保留作者骨架

本阶段已实现并通过完整离线验收，未实机；下面是当前格式，不把离线通过当成游戏验证。

```json
"fpp": {
  "mode": "retarget", "scale": "auto", "ik": {"stretch": 0.03}, "little": "ring",
  "offsets": {"L": {"pos": [0,0,0], "rot": [0,0,0]}, "R": {"pos": [0,0,0], "rot": [0,0,0]}},
  "retarget_states": ["Throw", "SKill", "52009_charge", "52009_shoot"]
}
```

### 8.1 构建与运行时

- `handrig.py` 编译统一缩放、双轴校准、双臂 / 手指 / 扭转骨驱动表。作者只写源 map；编译结果放在**提供 hand 的包条目** `bundles[].hand_rig={prefab,profile}`，不是全局 hand。可选包缺失时资源和骨架声明一起不生效；同一个文件分别声明 hand / body 时，仍按“角色的包条目”取拥有者，不能按文件名拿最后一个条目。
- 新增 client.json 功能已登记加载器 0.5.0；GFMod.Api 没有新增接口，仍是 1.2。普通 `gfmod build` 复制已经构建好的目录，不启动 Unity。
- Unity 另打一个没有 Animator / renderer / Biped 同名挂点的静止 rig。技能手自己保留作者动作，给已映射语义骨生成 Biped 同名空挂点；挂点局部旋转使用编译校准 O 的逆，不用尚未对齐的作者 A pose 朝向。
- `HandRigSpec` 在扫描入口校验；`HandRigPose` / Python 解算使用相同数据。`rigsource` 共用 TPP / FPP 作者权重和动作归一化。
- `ChangeHandSkin` 是唯一接管点；当前 interop 签名为 `(int,Transform,Il2CppReferenceArray<Transform>,SkinnedMeshRenderer,string)`，Init 没有参数。内部也接受 GetComponentsInChildren 返回的 ArrayBase，不猜重载。
- 克隆与模板 Bip001 同级，统一在其父（武器 Home）空间解算。复用原 renderer、技能手实例材质和原 rootBone / bounds，维持双持左手显隐、MaterialCtrl / 覆盖材质的原有路径。每副模板根只建一份克隆，两次左右手调用共用。
- 骨盆位置跟模板；上臂 / 前臂 / 手腕由两段 IK 定位。只拷旋转而不跟骨盆，会让锁骨旁支扭转骨整体漂到作者原点——试验夹具曾偏约 1.32 m，已用实际包数值定位并加共享反例。
- 扭转骨不只拷模板旋转：它继承所属主段的 IK 摆动，按作者静止相对位置锚到该段关节；否则不同上臂 / 前臂比例下会撤掉 IK，旁支也会脱离肩肘。`skeleton_spec.roles.*.anchor` 定义所属段，不拿段末扭转骨的零长 tail 定轴。额外未映射骨仍保持静止局部姿态并跟父骨走。
- 手腕 pos / rot 偏移都在模板手骨空间；旋转增量带动映射手指，保持相对弯曲。没有模板小指，ring 跟无名指 / rest 静止的限制仍在。
- Biped 的骨向为 -X，使用前臂世界 **-Z** 定固定肘面；+Z 会解到镜像肘。部分原版动作（含近战与 1306 技能换弹）有反向超伸，固定肘面不跟着翻肘，报告肘点差；腕仍对齐。TPP 腿 IK 的几何法线也须取负，专项反例验证同等比例时膝盖在模板那一侧，而不只看脚腕残差。
- C# 纯解算 1000 帧零托管堆分配；它不等于整个 Unity 帧 / interop 的分配或实测帧耗。游戏里必须测。

### 8.2 原版通用状态（可选）

`retarget_states` 按原版 101 controller 的**状态名**导入，不猜 clip 文件名；未知 / 重名状态报错。动作经同一解算器转成作者骨架。参数、AnyState 入口、条件、自动退出、过渡时长 / offset 与播放速度一起搬，引用未导入状态时要求补齐（或作者自己提供）。

特别是 `52009_charge`：原 clip 不循环，但原状态等 shoot Trigger 才退出，不能据“不循环”自动接回 Hidden。现已从实际包核对这种条件过渡。已有同名作者动作 / 状态不被覆盖，作者自己的收尾不被原版状态图替换。

### 8.3 实际包预览与判据

```bash
PYTHONPATH=modkit/assets python3 -m gfassets.handrig_preview <运行时模型目录> --career <Career> \
  --weapons 1202,1002,1101,1105,1201,1214,1306,1404,1410,1412,1601,1602,1603 -o <输出目录> --frames 6 --title "来源 / offline only"
# 用同一份真实包输入输出做 C# 对照（先编译加载器和 loader.tests）：
dotnet run --project modkit/loader.tests/loader.tests.csproj -- hand-rig-poses <输出目录>/parity.json
```

- `animsource` 复用 export_core 的预制体、Avatar、controller / override / clip 解析；TPP 模板也用同一个入口。模板 Rig 只收 Bip001 骨，不把 Prop 下合法重名的特效池节点当骨架。1214_Left 缺 Nub 可以正常解算；驱动表不需要末端 Nub。
- 从实际包读 profile、网格、bindpose；灰色作者手、蓝色原版 101 叠图、原版武器几何，FOV 45 / 近裁面 0.1。只画平直光照检查姿态，不是材质验收或实机图，也不包含程序化晃动 / 开镜 / Animator 混合过渡。相机基准取 Home 空间。
- 60 fps 核对关节步长 / 手腕误差 / 拉伸量 / 肘点差；网格按 `--frames` 抽样，报告真实末节主导顶点的指尖差、可见近裁面切割、模板 rootBone 空间包围盒超出量和可能剔除。没有末节网格证据就列缺失，不把关节冒充指尖。
- 包围盒“超出”不等于“会被剔除”；只有原模板 AABB 在基准视锥外而该侧作者网格仍有可见像素，才计潜在剔除。包围盒运行时 API 被裁剪的限制没有消失。
- 原版武器会以零缩放折叠弹壳 / 特效骨；位置蒙皮可正常算，不能为了未使用的法线逆矩阵报奇异错误。骨架驱动与角色本体不因此放宽零缩放检查。
- 不驱动模板骨的材质等 clip 单独列出，不拿绑定姿势冒充它的手动画。1001 / 1301 等没有 Home/Bip001、1005 没有 Home，原版本就不挂英雄手，工具明确列不支持的原版入口。

### 8.4 生命周期与实机验收

开始新英雄或离局时恢复目标 renderer 原网格 / 骨表 / 材质，销毁克隆。原版跨局保留的赛季 / 装置手，在本局 Init 完成后确定性重挂，不轮询。IDA `0x1817c7430 / 0x1817c7140` 两个入口只创建 / 挂相机 / 调 ChangeHandSkin，没有另补 MaterialCtrl；实际 data3297 的 seasonhand 根只有 Animator、两个 SMR，没有 MaterialCtrl。不要据猜测增加一套材质缓存同步。

离线包归属反例和源码接线守门不能证明 Unity 生命周期已验证。实机须看：

- `GFDIAG hand-rig bind where=weapon|season|installation ... missing=0`；双持两副模板各一份克隆；
- `pose ... wristError=...`，真的够不到则有受限次的 `reach-short`；
- 离局 `clear ... rigs=...`；没有 `bind-error / persistent-error / tick-error`；
- 开火 / 换弹 / 开镜 / 快速转头不滞后一帧；双持左手显隐、透明 / 元素 / 覆盖材质照常；袖子 / 大拳套不突然被剔除；死亡、换关、回大厅及换英雄没有旧手残留。

阶段 3 干净副本验收（2026-11-30）：runtime 1976、SDK 1224、assets 271、maps 88，无跳过；41 / 15 个 pyc failed=0，10 个示例构建、加载器 0 Error(s)、loader.tests ALL PASSED。裁剪核对 loader 608 / devconsole 33 方法；自有回弹炮经 SDK pack 生成市场样例，C# 索引 / SHA256 / 指纹 / 安装契约实际通过，没有为通过而跳过。

实际 Blender / Unity / SDK 链路保留 FPP 132 / TPP 389 骨，原版四状态参数和条件过渡已从实际包核对。13 把武器 / 双侧共 121 个手动作 clip、8571 帧姿态、484 个几何抽样；C# 对同一实际包输入输出的 484 组 / 132 节点对照通过，最大位置差 3.09e-14 m、轴差 6.92e-14。手腕最大残差 3.16e-16 m，抽样未发现潜在剔除或可见近裁面切割。仍需关注的数值：盒外最大 0.890 m（盒外不等于剔除）、指尖最大差 0.0474 m；固定肘面与原版反向超伸的肘点最大差 0.132 m。最大局部单帧转角约 100.94°，已对照确认原模板 1603_skill 同帧约 100.94°，不是重定向额外翻转；不夹平原版动作去让数值好看。24 个材质等非手 clip 单独列出。

**尚未实机验证。** 平台测试不依赖用户第三方素材，测试图不代表目标模型；最终的作者模型大小 / 姿态 / 包围盒仍要各自预览和实机验收。


## 9. 源空材质槽与 Unity FBX

源模型可保留空子网格 / 材质槽，Unity 导入 FBX 时会丢掉它们。入口 `submeshes.drop_empty` 在转换前保序去掉空槽，并同步该网格的每个 renderer 材质覆盖数组；非空子网格、顶点、UV、权重和材质对应关系不变，单材质合并语义不变。数量不一致或没有三角形仍报错，不用缺省材质掩盖。`build_report.views[].empty_submeshes` 记录移除的源索引。

回归：`run_skeleton_pipeline.py --empty-slots`，retarget 另加 `--fpp-mode retarget --tpp-mode retarget --native-states`。夹具左手空槽中的材质在右手真实使用，防止测试仅靠源导出器提前删除槽来假通过；实际 Unity 包仍须保留左手两个非空子网格和自带 shader。

该修复的干净副本验收：runtime 1976、SDK 1224、assets 274、maps 88，无跳过；41 / 15 个 pyc、10 个示例、加载器构建及完整 loader.tests 通过。空槽夹具实际 Blender / Unity 的 rebind 和 retarget 两条路径均通过。仍未实机，本修复不新增运行时行为或日志；实机看既有 hand-rig / mat 判据。

## 10. 技能手循环标志必须核对实际包

Unity 2018.4 同进程创建 AnimationClip、设置 loopTime 后，编辑器资源的 isLooping 为 true，打出的包却可能仍是 false，不能用构建日志的 loop=True 作证。隔离对照中，新建 clip 与 ForceImport 的实际包都不循环；另一次进程载入的已存 clip 可以循环。保存后 Resources.UnloadAsset，再用 AssetDatabase.LoadAssetAtPath 重读的新建 clip，其实际包 isLooping 才为 true。此现象已用同一 Unity 版本直接加载包内 controller 的 animationClips 核对，不是离线解码猜测。

技能手构建器在创建 controller 之前统一保存、卸载、重读自己新建的 clip；不轮询、不重试、不影响作者已存在的依赖。端到端夹具另断言实际包 Hidden / Idle 的 m_LoopTime 为真、Fire 为假，rebind / retarget 都必须通过。作者的 SlamDive 还须检查 0.3–0.4 秒、首末姿态闭合和 Hold / Land 接缝；编辑器循环标志本身不能替代这些检查。此为构建期修复，不增加加载器接口或版本。
