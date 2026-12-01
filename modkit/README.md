# GFMod

《枪火重生》的运行时 mod 框架（第一阶段：加载器、打包工具、武器注册）。
设计见 `docs/superpowers/specs/2026-11-27-gfmod-stage1-loader-design.md`，实测结论见 `docs/gfmod_probe_results.md`。

| 目录 | 内容 |
|---|---|
| `loader/` | BepInEx 插件：发现 mod、算指纹、往客户端表加行、把引导代码送进逻辑层 |
| `runtime/` | 游戏解释器里运行的 Python 包 `gfmod`：模块查找器、注册表、写表、每局钩子、联机握手 |
| `sdk/` | 打包工具 `gfmod new / build / install / export` |
| `examples/` | 示例 mod（`example_patch` 改原版武器、`example_stage` 怪物与关卡、`example_brawler` 从零的英雄与 `@skill`、`example_ricochet` 从零的武器技能与武器、`example_ember` 被动与状态、`example_brute` 全新种类的怪物与怪物 AI、`example_boons` 自定义界面（三选一强化）） |
| `probe/` | 一次性探针插件（确认游戏侧事实用） |
| `dev/` | 远程部署/启动脚本 `win.sh`、demo 打包、BepInEx 补丁 |
| `docs/` | 武器表清单、demo 测试说明 |
| `skills/` | 给编码代理的 agent skills（每个领域一个：规范要点、参考文件、配套脚本）；仓库根 `AGENTS.md` 是入口，`gfmod skills install <项目>` 装进别的项目 |

## 写一个 mod

```bash
modkit/sdk/gfmod new mygun            # 生成骨架
$EDITOR mygun/logic/guns.py
modkit/sdk/gfmod build mygun          # -> mygun/build/mygun
modkit/sdk/gfmod install mygun/build/mygun "<游戏目录>"
```

```python
from gfmod import W, node, skill, weapon

@skill(sid=9851, kind="shoot", name={"SimpleCN": "试作射击", "English": "Prototype Shot"})   # 每开一枪的技能（docs/weapon_fire.md）
class PrototypeShot:
    class Ray(node.RayCast):
        distance = W("AttDis")
        speed = W("BulletSpeed")

@weapon(sid=1901, template="rifle", name={"SimpleCN": "试作一型", "English": "Prototype I"},
        fire={0: {"skill": 9851, "trigger": "TRIGGER_AUTO"}}, stats={"Att": 16000, "AttSpeed": 300})
class Prototype1:
    pass
```

- `sid`：1001–1999 里游戏没占用的号（建议 1900–1997），跨 mod 不能重复。客户端用这个范围判断是不是武器，
  超出范围的武器丢到地上会显示错乱。`template`：一把原版武器（号或类型名），只借它的外形、动作、准星、开镜与开火声；
  数值（`stats`）、开火槽（`fire`）、弹匣（`ammo`）都是自己的。复制原版武器换号的 `base=` 写法已删除（构建报错并指向 `template=`）；
  改原版武器本身用 `@patch_weapon`。
- `model`（可选）：模型目录，给武器换一套自己的外观。流程：`modkit/sdk/gfmod export weapon 1002 -o mygun/assets/proto3`
  把原版武器的外观导出成目录（`model.json`、`textures/*.png`、`icon.png`，参考资料在 `reference/`，需要 UnityPy 和游戏资源索引，
  见 `modkit/assets/README.md`）→ 改里面的 PNG → 声明 `model="assets/proto3"`。没改过的图和 `model.json` 里没列出的条目保持原样；
  声明了 `model` 的武器有自己的外形号（= `sid`），`model.json` 的 `motion` 指明动作、骨架、持握沿用哪个原版外形号。
  旧的 `look=` 参数已取消。
- 装饰器参数必须是字面量（打包工具静态读取它们生成客户端数据，不执行你的代码）。
- 文本的键是语言代号：`SimpleCN`、`TraditionCN`、`English`、`Japanese` 等（游戏文本表 `normaltextdata_<代号>` 的后缀）。
- `on_game_start(fn)` / `on_game_end(fn)`：每局开始 / 结束的回调；`wrap(模块名, 属性)`：包装游戏函数。
- 分发的是构建产物（`build/<id>/`）。联机比对的指纹按文件内容算，各人自己从源码构建不保证字节相同。
- 任何一个 mod 加载出错，整套 mod 都不启用，游戏按原版运行；原因在 `BepInEx/LogOutput.log` 和 `BepInEx/gfmod/report.json`。

## 新增怪物与现有地图上的新关卡

```python
from gfmod import monster, level

@monster(sid=40011, base=21013, name={"SimpleCN": "试作兵", "English": "Prototype Grunt"},
         model="assets/grunt")                  # model 可选：自己的模型目录（外观）
class ProtoGrunt:
    m_BaseAttrInfo = {1: {'HPMax': 120000}}     # 类体覆盖"实例层"（cl_wardata.w3001 的 CMonsterData<SID>），dict 与 base 递归合并
    class Config:                               # 可选：要改"模板层"（技能、行为树、AI）时才写，新怪物会带一份自己的模板
        m_PerformList = (38011,)

level(id=8100101, map=1110103,
      rooms=[(11, "levels/11_0009001.json"), (9, {"levels/9_1100001.json": 100})],   # (区域号, 线路 JSON 或 {JSON: 权重})，按顺序
      layer=1, slot=1,              # 放进第 1 幕、第 1 个关序的关卡池
      weight=100, exclusive=False,  # exclusive=True 让这个池只剩这一关（测试 / 剧情用），见下
      like=1101177,                 # levelinfo 记录与客户端显示沿用哪个原版关；缺省取同地图里区域对得上的
      info="levels/levelinfo.json", # 可选：自己的 levelinfo 记录（否则沿用 like 关的）
      topology=[[11, 9]])           # 可选：房间顺序，缺省按 rooms 的顺序
```

- 怪物 `sid`：**40010–49999**，只要求 SID 不冲突。`base` 是一个原版怪物实例 SID（不能以 mod 怪物为底）：实例层与模板的数值从 base 来（类体覆盖实例层，嵌套类 `Config` 覆盖模板层；
  `Config.m_Shape` 可以指向一个现有的模型号，用了 `model` 就不能再写它）。**种类号（DataSID）是怪物自己的 sid**（加载器 0.10.0；以前沿用 base 的，击杀会被成就 / 赛季任务算成 base 那一种）：
  按种类的规则由平台按档位 `tier="normal" / "elite" / "boss"`（不写随 base）自动登记到这个号下，破绽（处决者 218）要写 `flaw={...}` 才有；
  击杀统计 / 图鉴 / 解锁进度、按 SID 记的 Boss 击杀明细都不记 mod 怪物。规则与各档位的缺省见 `modkit/docs/monster_from_scratch.md`「档位、种类规则与破绽」。
- `model`（可选）：怪物自己的模型目录，流程与武器相同：`modkit/sdk/gfmod export monster 2101 -o mymod/assets/grunt`（2101 是原版模型号，即 `modeldata` 里 `ModelFile`
  所在目录的编号；导出本体、`_model`（图鉴）和各种 ragdoll 预制体的贴图 / 网格 / 动画）→ 改里面的 PNG、glb → 声明 `model="assets/grunt"`。声明了 `model` 的怪物有自己的模型号
  **= sid + 10000**（`50011`，固定映射，不用填），`model.json` 的 `motion`（如 2101）指明骨架、动画、碰撞胶囊沿用哪个原版模型。怪物的 `model.json` 没有 `icon`。
  **不写 `motion` 就是从零的模型**：本体与附属预制体按角色（`body` / `gallery` / `dead` / `slay` / `unbalance`）全部来自自己的 Unity 资源包，客户端表行与逻辑层体型由 `body` / `client` 生成，
  不借任何原版怪物的模型（加载器 0.9.0；写法与必填项见 `modkit/docs/monster_modeling.md`，只离线通过）。
  依据见 `modkit/docs/monster_tables.md`，导出格式见 `modkit/assets/README.md`。新怪不进随机刷怪池，要在关卡线路里显式安排：线路 `monsterspawn` 的区域里 `CustomAI[<原版 BaseSID>].MonsterSID` 填新怪的 sid
  （`AssignSID` 仍写原版 BaseSID）。依据与各表的取舍见 `modkit/docs/monster_tables.md`。
- 关 `id`：**8 开头 7 位，第 2 位 = layer，百位 = 游戏类型（1 = 歼灭，必须在目标池的 NormalWeight 里）**，如 `8100101`。线路 JSON、levelinfo 是 mod 目录里的文件
  （相对 mod 根目录），原样带进产物，运行时直接读。依据与登记的表见 `modkit/docs/level_tables.md`。
- 从原版关改起：`modkit/sdk/gfmod export level 1101177 -o mylevel`（读仓库里的 `extracted/`，`--extracted <目录>` 指定别处）导出这个关的记录、
  levelinfo 与它引用的全部线路 JSON，外加可直接改的 `level_example.py`。
- `insert_before=k`（与 `slot=` 二选一）：在该幕原第 k 关之前**插入一个新关序**，原版流程完整保留、前面多出这一关；其后各关序与按关序的配置整体后移，存档里仍写原版关序。限制见 `modkit/docs/level_insert.md`。
- 自定义幕：`act(id, after, like, hall, slots, boss, ...)` 新增一整幕（原版各幕顺延；每局按玩家的解锁进度走自己的路线，锁着的原版幕不会被打开，`require_unlocked=False` 时跳过锁着的原版幕直达 mod 幕），关用 `level(...)`（不写 layer / slot）声明后在 `slots` 里引用；示例 `modkit/examples/example_act`。限制（客户端按层取资源、轮回里按层的表）见 `modkit/docs/act_tables.md`。
- `exclusive=True` 用来测试 / 剧情：让关卡池里只剩这一个 mod 关，装着时该幕该关序**每一局都必进它**（原版关全被挤掉）；同一个池里不能混用 exclusive 与非 exclusive 的 mod 关。
  日常玩法用 `exclusive=False` 加较大的 `weight`（池里原版关的权重是 10）。
- 存档：mod 关 id 写进存档（存档点、战绩）之前会换成 `like` 关的 id，mod 移除后读档不会出错；mod 怪物的 SID 不进 Boss 击杀明细。
- 示例：`modkit/examples/example_stage`（一只血量更高、跑得更快、品红色"大头"的"试作兵"——模型目录 `assets/grunt` 由 `tools/make_grunt.py` 从原版 2101 改出——和加进第 1 幕第 1 个关序池、权重 1000 的试炼关）。

### 全新种类的怪物（`@monster(skeleton=)` + `gfmod.ai` + `@skill(host="monster")`）

```python
from gfmod import ai, monster

@monster(sid=40101, skeleton=21821, name="酸蚀重甲", attrs={"MoveSpeed": 80}, scale=1.15,
         tier="normal", flaw={"size": 178, "unbalance_prob": 3000})
class AcidJuggernaut:
    class AI(ai.Brain):
        keep_distance = (0, 6)
        moves = [ai.use(46101, dist=(0, 6.5)), ai.use(46102, dist=(6.5, 24), repeat=(1, 2))]
        phases = [ai.phase(hp_below=0.5, cooldown_scale=0.6, add=[ai.use(46103, weight=8, dist=(6.5, 18))])]
```

- `skeleton`（与 `base` 二选一）：只借原版怪物的模型、动画（与模板数值）；种类号是自己的 sid，档位 `tier`（不写随骨架）、破绽 `flaw`、属性 `attrs`（游戏内部单位，不写的随骨架，含按等级的血量公式）、
  `scale`、`exp`、`passives` 与技能 / AI 都是自己的。`class AI(ai.Brain)` 生成原版 PFAI：每个 `ai.use(技能, weight, dist=(近, 远), repeat, when)` 一组，
  距离轴按招式端点切段；`ai.phase(hp_below, add, cooldown_scale, on_enter)` 是原生的血量阈值被动；`sense` / `keep_distance` / `tree` 改感知、站位与行为树。
- 招式的技能用 `@skill(host="monster")`（号段 46000–49999，怪物 AI 施放、服务器校验）：节点的 `at / toward`（`self / target / aim / cast_target / target_ground / front / muzzle / prev_end`）、
  `range / interruptible / backswing / repeat_from`、`node.MonsterDash`、表现步骤 `monster_anim`（`gfmod build` 按骨架的动画触发器词表核对）/ `telegraph`（地面预警圈）/ `camera_shake`（附近的英雄震屏）。
  见 `modkit/docs/skill_from_scratch.md`「怪物技能」。
- 放进关卡：线路刷怪区 `AssignSID` 写该周目 / 幕刷怪池里有的原版 BaseSID、`CustomAI[BaseSID].MonsterSID` 写新怪；开发时 `gfmod run modkit/skills/gfmod-monster/scripts/spawn_monster.py -- 40101` 直接刷在面前，
  `check_monster.py` 查登记、PFAI 与场景里每只的阶段 / 冷却。
- 示例：`modkit/examples/example_brute`（"酸蚀重甲"：荒漠泰坦的骨架，震地重锤 / 腐蚀弹 / 半血后的冲撞，第 1 幕第 1 关序的一个关卡里必刷一只）。
  全部机制、限制、日志与风险见 `modkit/docs/monster_from_scratch.md`。

## 新增英雄

```python
@hero(sid=540, name={"SimpleCN": "拳师"}, model="assets/pugilist",         # 英雄模型目录：model.json（kind: hero）+ 技能手 / 身体资源包 + 图标
      slots={"Career": 9081, "Throw": 9084},                               # 选人 / 技能页展示的两个 @skill
      attrs={"HPMax": 7500, "MoveSpeed": 520}, modes=["fist"], default_mode="fist")   # 常驻拳法形态
class Pugilist:
    pass
```

- 英雄 `sid`：**500–999**（逻辑层英雄 SID 在网络里是 2 字节）。自己的 Career（缺省 = sid）与模型号（缺省 = sid + 10000），不借任何原版英雄；没有原版 E / Q（技能全是 `@skill`），原版 E / Q / 单位技能的入口与 HUD 一律关掉。
- mod 英雄默认可选，不受 DLC 锁限制，登录时自动放进英雄容器并满级；英雄等级与统计不写进存档，卸载 mod 后读档当前英雄回退默认英雄。局内存档点不为 mod 英雄保存。
- 额外技能：`extra_skills=[9081, {"skill": 9082, "key": "X"}]`，只接受 `@skill` 声明的技能（见下节；键缺省取 `@skill` 的 key，键名为 Unity KeyCode，除 W A S D E Q R F 外的大写字母 / F1–F12 / Mouse3–6 / Keypad0–9 / Alpha5–9）。
- 技能手动作用表现步骤 `{"do": "hand_anim", "state": "Punch"}`（状态名来自 `model.json` 的 `hand.states`）；`gfmod build` 会离线核对资源包（需要 UnityPy），不过就构建失败。
- 资源管线：`gfmod export hand 101`（技能手骨架参考）、示例的 `tools/build_arms.sh` / `build_body.sh`。示例 `modkit/examples/example_brawler`；表、E/Q 输入位为空的处理、资源路径与依据见 `modkit/docs/hero_from_scratch.md`，
  登记点、Career 使用点、存档处理见 `modkit/docs/hero_tables.md`。
- 选人界面：加载器给 mod 英雄在酒馆空桌上建座位与镜头目标（`_Selecthome` 预制体根为单位变换、脚底在原点、脸朝 +Z）。
- 以原版英雄为底的克隆写法 `@hero(base=…)` 已删除（它让 mod 英雄顶替原版英雄的号）：写了构建与运行时都报错，指向上面的写法。

### 觉醒与英雄等级被动（`@awaken` / `@grade`）

```python
@hero(sid=540, ..., trees=[{"name": "拳劲"}, {"name": "炮火"}, {"name": "怒意"}])           # 觉醒树 1–3 的名字 / 说明
@awaken(sid=18501, hero=540, max_level=3, weight=10, tree=1, name={"SimpleCN": "崩山步"},
        desc={"SimpleCN": "崩拳冲刺距离 {mul0}%"})                                          # 占位符按每级数值渲染
class MountainStep:
    mods = [{"skill": 9081, "param": "Dash.distance", "mul": [1.15, 1.3, 1.5]}]            # 技能 / 资源参数修正（两层同一公式）
    attrs = [{"attr": "HPMax", "add": [100, 200, 300]}]                                    # 英雄属性
    @classmethod
    def on_gain(cls, hero, level): ...                                                     # 另有对称的 on_lose

@grade(sid=18521, hero=540, level=1, name="强健体魄", desc="生命上限 {attr_add0}")          # 英雄等级 1–5 级各一条（mod 英雄始终满级）
class Sturdy:
    attrs = [{"attr": "HPMax", "add": 800}]
```

- 号段 18500–19999（被动号段，不占玩家可施放技能的 9001–9999）；`max_level` 只能是 1 或 3（客户端选择面板只有 3 个等级槽）；每个英雄至少 3 个觉醒、每棵树 1–6 个（觉醒树面板每棵树 6 格，少于 6 个时多余的格子由加载器隐藏）。
- 修正项：`"节点名.参数"`、`cooldown`、`charges`、`charge_time`、`hold_move_scale`、`aim.<参数>`，以及 `{"resource": id, "param": "gain"}`；值 = 基础 × mul + add，夹到参数范围。
  技能回调里用 `gfmod.awaken_level(skill, sid)` 查等级，`gfmod.resource_value / resource_add`、`fx.shield / fx.refund_cooldown / fx.victim` 写效果。
- 金杯三选一会抽到它们（每局金杯实例里注入英雄 Career 的抽取表），客户端从游戏自己的觉醒等级表读等级。示例 `example_brawler`（三棵树 12 个觉醒 + 5 条等级被动）；
  登记点、两层生效方式与依据见 `modkit/docs/hero_from_scratch.md`「觉醒」「英雄等级被动」。自检：`modkit/skills/gfmod-hero/scripts/` 的 `check_awakens.py`、`grant_awaken.py`。

## 从零写主动技能（`@skill`）

```python
import cl_action
from gfmod import fx, node, skill

@skill(sid=9081, key="Z", cooldown=6.0, hold=True, charge_time=1.0, name={"SimpleCN": "崩拳"})   # sid 取 9001–9999 的空号
class CollapsingFist:
    m_BaseAttrData = {"Att": 60000}                                  # 逻辑层 CPerform 属性
    show = {"start": [{"do": "weapon_down"}], "end": [{"do": "weapon_up"}]}   # 客户端表现时间线

    class Dash(node.WinkPos):                                        # 节点：按声明顺序编号、依次运行；原语 WinkPos / DirectPos / Timer
        radius = 1.4
        charge = {"distance": [4.0, 12.0], "speed": [22, 32]}       # 按蓄力比例插值

        @classmethod
        def Hit(cls, skill):                                         # 逻辑层回调
            cl_action.PerformDamage(skill, {"Att": skill.m_Cache["Att"]})
            fx.launch(skill, height=3.0, time=0.9)                   # 平台效果：击飞（Boss / 霸体 / 免控不吃）
```

- 不以任何原版技能为底（换号克隆原版技能的 `@attack` 已删除，写了构建报错并指向 `@skill`）：逻辑层从零生成模块（非生涯类型 `PF_TYPE_COMMON`，不进原版输入体系），客户端由加载器按 `client.json` 的同一份节点图建同号节点、读键（按下 / 按住蓄力 / 松开）、画技能栏。
- 形态：`@mode(id, enter, exit_key, forbid, keys, show, crosshair)` 声明一个形态（形态内的按键可以占用原版键 Mouse0 / Mouse1 / E / Q / LeftShift / F / R，可声明技能不可用时交还原版；`crosshair` 换掉原版武器准星，例如按技能充能格数分段的圆环，见 `docs/skill_from_scratch.md`「形态准星」），`@hero(modes=["fist"], keys={"E": 9090, "Q": None})` 挂上并覆盖形态外的原版键；`@hero(default_mode="fist")` 让它成为常驻形态（进场 / 复活后自动进入，这时 `@mode` 可以不写 `enter`；示例拳师，加载器 0.6.0 起，未实机验证）。
- 落点指示器：`@skill(aim={"max_range": 15, "shape": "sector", "radius": 5, "angle": 140})` 按住瞄准、松开释放，落点交给 `JumpAttack(toward="mark")`；`gfmod build` 会拦住游戏已占用的技能号（清单 `gfmod_sdk/data/game_skill_sids.json`，`gfmod game-ids --src <clientlogic>` 重新生成）。
- 资源条：`@resource(id, max, gain={"damage": …, "kill": …}, only_in_mode=…)`，技能用 `@skill(cost={"rage": "full"})` 花费；`fx.invulnerable(skill, 秒)` 给施放者免伤，
  `fx.untargetable(skill, 秒)` 让他不可命中（敌方判定略过、怪物不选，结束时补回仇恨）。
- 归类：`@skill(category="career")` 算作英雄的主要技能——秘卷 / 祝福里"主要技能次数 / 冷却 / 使用主要技能时"的效果对它生效（哪些生效、哪些做不到见 `modkit/docs/skill_category.md`）。
- 命中结算：节点 `damage="skill"`（缺省，技能伤害）/ `"weapon"`（武器伤害：武器向铭刻 / 秘卷生效、能打碎秘境门），回调里写 `cls.deal(skill, 伤害)`。
- 节点原语：`WinkPos`（冲刺）、`DirectPos`（球 / 扇形 / 环扇 / `cone` 前铺扇形 + 近身圈检测）、`RayCast`（命中扫描；`pellets` / `spread` / `falloff` 霰弹）、`JumpCrash`（起跳下砸）、`JumpAttack`（三维冲刺）、`Timer`（计时；可悬停、落点圈、确认键）；`@skill(charges=, interval=)` 充能。
- 突进类节点可声明空中倍率与结束后的动量保留（`air_speed_scale` / `air_distance_scale` / `carry_ground` / `carry_air`）；所有受控位移出发前沿路径检测场景与空气墙，夹到可达距离（逻辑层的拉回条件见文档）。
- 自带声音：`{"do": "sound", "path": "mod:sounds/boom.wav", "volume": 0.8, "pitch": [0.95, 1.05]}`（英雄 / 武器 / 怪物技能都能用；只收 WAV，接游戏的混音分组、跟音量滑条，加载器 0.8.0；见 skill_from_scratch.md「mod 自带的声音」）。
- 挂到英雄上用 `@hero(extra_skills=[9081, ...])`（独立按键）或形态 / 按键覆盖。示例 `modkit/examples/example_brawler`（从零的英雄拳师：手炮 / 崩拳 / 砸地 / 冲天拳 / 毁天灭地）；原语参数、表现步骤、链路、击飞的做法与限制、实机日志判据见 `modkit/docs/skill_from_scratch.md`。

## 从零的武器技能与武器（`@skill(kind="shoot")` / `@weapon(template=...)`）

```python
from gfmod import W, fx, node, skill, weapon

@skill(sid=9861, kind="shoot", name={"SimpleCN": "回弹弹"})       # kind: shoot / charge / continuous
class RicochetShell:
    show = {"start": [{"do": "weapon_anim"}, {"do": "effect", "path": "Res/Effects/Prefabs/weapon/9512/9512_MuzzleFlash", "at": "muzzle"}]}

    class Shell(node.Projectile):       # 抛射弹：撞景物反弹 2 次，碰敌 / 第三次落地 / 寿命到时结束
        speed = W("BulletSpeed")        # 绑定武器属性（铭刻改了它，这里跟着变）
        bounces = 2
        visual = "gfmod:orb"

    class Blast(node.DirectPos):        # 弹体结束时在落点爆炸
        center = "prev_end"
        radius = W("Radius", default=3.0)
        explosion = True

        @classmethod
        def Hit(cls, skill):
            fx.weapon_damage(skill, pct=100, explosion=True)       # = cl_action.WeaponDamage

@weapon(sid=1951, template="hand_cannon", name={"SimpleCN": "回弹炮"},     # 原版武器只当外形 / 动作模板，数值全部在这里
        fire={0: {"skill": 9861, "trigger": "TRIGGER_SINGLE"}},
        stats={"Att": 22000, "AttSpeed": 110, "BulletSpeed": 32, "Radius": 3},
        ammo={"type": "special", "clip": 6, "reload_time": 2.2})
class RicochetCannon:
    pass
```

- 按键、射速（`AttSpeed`）、弹匣、换弹、开镜交给原版射击方式类（`trigger` 白名单，与 kind 相配）；技能只管"一枪"：节点图与表现。武器技能不能写 key / cooldown / hold 等。
- `per_trajectory = True` 按武器弹丸数（`Trajectory`，300 = 三发）建多条节点链；新原语 `Projectile`（抛射 / 反弹 / 引信）、`Charge`（kind="charge"）、`Beam`（kind="continuous"），
  RayCast 加 `speed`（< 500 有飞行时间）与 `visual` / `trail`，DirectPos 加 `explosion`；表现步骤 `weapon_anim`、`at="muzzle"`、`for="all"`（队友也看得到，武器技能缺省）。
- 示例 `modkit/examples/example_ricochet`（回弹炮、三连发射线枪）；`template` 与 `base` 的区别、两层的做法、日志判据见 `modkit/docs/weapon_fire.md`；
  自检 `gfmod run modkit/skills/gfmod-weapon/scripts/check_weapon_fire.py`，测试时 `drop_weapon.py -- <武器号>` 在脚下掉一把。

## 被动与状态（`@passive` / `@state`）

```python
from gfmod import A, every, hero, on, passive, state

@state(sid=51001, name={"SimpleCN": "灼烧"}, icon="assets/icons/burn.png", kind="debuff", duration=4.0, stack="refresh", max_stacks=5)
class Burning:
    attrs = [A.pct("MoveSpeed", -5)]                         # 每层 -5%
    @every(1.0)
    def tick(cls, ctx):
        ctx.damage(ctx.owner, 20 * ctx.stacks, element="fire")  # 持续伤害，伤害 / 击杀归加状态的人

@passive(sid=18601, name={"SimpleCN": "嗜血"})
class Bloodlust:
    attrs = [A.add("HPMax", 800), A.pct("MoveSpeed", 5)]    # 与 @awaken 的 attrs 同一种写法
    @on("kill", when=lambda ctx: ctx.victim.is_elite, cooldown=0.5)
    def feast(cls, ctx):
        ctx.owner.heal(ratio=0.10)
    @on("weapon_hit", chance=0.3)
    def spark(cls, ctx):
        ctx.add_state(ctx.victim, 51001)

@hero(sid=540, name="拳师", ..., passives=[18601])        # 或代码里 gfmod.grant(英雄, 18601) / gfmod.revoke(...)
class Pugilist:
    pass
```

- 被动是游戏自己的被动 perform（号段 18500–19999，与 `@awaken` 共用），状态是游戏自己的 CState（号段 50000–65535）：属性修正、事件监听、周期都挂在游戏的生命周期上，停用 / 移除时游戏自己撤销。
- 事件 29 个（`deal_damage` / `crit` / `dealt_damage` / `take_damage` / `took_damage` / `weapon_hit` / `skill_hit` / `kill` / `assist_kill` / `before_die` / `die` / `relife` / `fire` / `reload` / `switch_weapon` / `cast` / `state_added` / `enter_level` / `room_cleared` / `level_cleared` / `pickup` …），
  不在表里的消息写 `@on(msg="MSG_WAR_...")`；`ctx` 有 attacker / victim / amount / crit / element / skill_sid / weapon 等字段和 heal / shield / damage / add_state / damage_factor / cancel / raw 等效果。
- 状态的叠加规则 `stack=refresh / extend / replace / keep / independent`、层数、`die_remove`、`tags`（`fx.dispel`）、图标与 HUD / 怪物血条显示（加载器补 statedata 行）；`fx.state` 也能加原生状态（燃烧 20026 等）。
- `fx.hit` / `fx.area`（即时伤害，可顺带加状态）、`fx.cast`（以服务器校验放一个原版技能；`@skill` 暂不支持服务器模式）；
  `fx.shield`（回护盾，面板数）、`fx.overshield(目标, 面板数, 秒)`（临时护盾：游戏的过量护盾，到期收回没被打掉的部分）、`fx.is_controlled(受击者)`（本平台的击飞 / 击退 / 击晕）；
  `@on(..., cooldown=4, cooldown_group="g")` 同组处理器共用内置冷却。数值单位：属性的 `add` 是内部单位（生命 / 护盾 / 护甲 = 面板 ×100），效果函数是面板数。
- 示例 `modkit/examples/example_ember`（三个被动用 `gfmod.grant` 授予所有英雄）；事件词表、两层登记点与依据、单位、生命周期、实机日志判据见 `modkit/docs/passive_and_state.md`。
  自检：`modkit/skills/gfmod-effects/scripts/` 的 `check_effects.py`、`grant_passive.py`、`add_state.py`。

## mod 自定义界面（`gfmod.ui`）

```python
from gfmod import ui

@ui.screen(id="pick", esc_close=False)
class Pick:
    layout = ui.window(title="选择", size=[1200, 700], children=[
        ui.row(size=[0, 480], spacing=30, justify="center", children=[
            ui.repeat(items="cards", template=ui.card(title="{name}", desc="{desc}", icon="{icon}", color="{color}", on_click="choose"))]),
    ])

    def choose(cls, ev):
        ev.close()                                      # ev.item：被点的那一项；ev.player：发事件的玩家

ui.open(hero, Pick, {"cards": [...]})                   # 只给这名玩家开；ui.update / ui.close
```

- 控件：window / panel / row / column / grid / scroll / tabs / text / image / button / checkbox / toggle / radio / slider / input / dropdown / progress / icon / card / countdown / repeat；
  数据绑定 `"{键}"`、多语言文本、模态（遮罩 + 屏蔽输入）与 HUD（不拦鼠标、悬停提示）、Esc 与键盘 / 手柄导航。
- 资源：`game:<名字>`（游戏精灵清单 `sdk/gfmod_sdk/data/game_sprites.json`，构建期核对）、`mod:<路径>.png`（随产物）。
- 通道：界面数据经 `GS2CMonsterActionSM` 分片下发，点击经原版 C2S 包 `C2GSClientEvent`（类型 71）回到主机的逻辑层，联机下每个玩家各自操作。
- 示例 `modkit/examples/example_boons`（三选一强化）；规范与诊断 `modkit/docs/mod_ui.md`；skill `gfmod-ui`。创意工坊的启用 / 禁用勾选框与它共用同一个控件。

## 初始武器（基础武器 `fundamental=True`）与带铭刻（`inscribable=True`）

```python
@weapon(sid=1960, template="hand_cannon", name={"SimpleCN": "铭刻手炮"}, fundamental=True, inscribable=True, start_inscriptions=2,
        fire={0: {"skill": 9861, "trigger": "TRIGGER_SINGLE"}}, stats={"Att": 18000, "AttSpeed": 120})   # tags=[5, 26] 可另指铭刻 / 强化适用的标签
class EtchedCannon:
    pass
```

- `fundamental=True`：template 武器做成基础武器（初始武器位，可当 `@hero(start_weapon=)`）——类型、组件结构（没有铭刻组件）、不可出售 / 不可双持照原版熔炉 1202，外形 / 动作仍取模板。
- 原版熔炉（初始武器位，装备位 3）不能带铭刻、不能升级。再声明 `inscribable=True` 的 mod 基础武器会：带铭刻组件（开局 `start_inscriptions` 条，缺省按游戏对"此刻新造的武器"的规则）、
  出现在工匠 NPC 的列表里（可升级、可蚀刻（英雄要有蚀刻能力）、可洗练）、可被强化；双子铭刻不参与第 3 位。**等级 = 两把主武器里较低的等级 + 在工匠处累计升的级数**，存档照常保存。
  不声明的基础武器与熔炉完全一样。逻辑层依据与取舍见 `modkit/docs/weapon_tables.md`「基础武器带铭刻」。
- 客户端界面（`modkit/docs/weapon_ui.md`）：背包（Tab）的武器页用原版控件重新排版——一号位 / 二号位 / 初始武器三张原版武器卡并排（第三张克隆自二号位卡、标题"初始武器"），弹药块与备用武器块原样缩小放到底部左右两角；
  配置 `BagUi.WeaponPage`（`always` 缺省 / `auto` 仅有可铭刻初始武器时 / `off`）。工匠界面在右缘多画一张初始武器的卡（`SmithUi.Mode`，缺省 `auto`）。原版界面不销毁，出错自动还原。

## 创意工坊（游戏内 mod 管理，本地部分）

主界面左侧菜单"设置"下面多一个"创意工坊"入口（克隆原版菜单按钮），全局热键 `Workshop.OpenKey`（缺省 F6，局内也能开）。面板左侧 mod 列表（序号 / 名称 / 版本 / 作者 / 状态），
右侧详情（描述、依赖、内容清单、预览图、错误原文），可启用 / 禁用单个或全部 mod（写 `BepInEx/gfmod/mods_enabled.json`，**重启游戏后生效**；依赖被禁用的 mod 随之不加载）。
`mod.json` 可写 `name` / `description`（字符串或 `{语言: 文本}`）、`author`、`homepage`、`preview`（缺省 `preview.png`）。详见 [docs/workshop_ui.md](docs/workshop_ui.md)。
市场页（`Workshop.ServerUrl`）：搜索 / 下载 zip / 自动解压安装 / 注册冲突判定 / 缩略图，接口约定见 [docs/workshop_api.md](docs/workshop_api.md)；SDK：`gfmod pack` / `market-index` / `market-serve`（开发用本机模拟服务端）。

## 测试

```bash
python3 -m pytest modkit/runtime/tests -q
python3 -m pytest modkit/sdk/tests -q
(cd modkit/loader.tests && dotnet run)
```

## 开发控制台

调试用：在运行中的游戏逻辑层执行任意 Python。独立的 BepInEx 插件 `GFMod.DevConsole`（`devconsole/`，`gfmod install-devtools <游戏目录>` 安装；缺省关闭，
`Dev.Console = true` 或标记文件 `BepInEx/gfmod/dev_console` 开启）：游戏内 F8 控制台（输入框、历史、多行、输出滚动 / 复制），
开发机 `gfmod run 脚本.py --game <游戏目录>` / `gfmod run -c "表达式"`。源码在游戏进程内由 recompiler 库编成字节码，经送码通道直接执行。
详见 [docs/dev_console.md](docs/dev_console.md)，示例脚本在各 skill 的 `scripts/`（`skills/gfmod-*/scripts/`），宿主验证在 `devconsole/hosttest/`。
