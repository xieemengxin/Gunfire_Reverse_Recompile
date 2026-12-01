---
name: gfmod-monster
description: 给 GFMod 做新怪物时使用——全新种类的 @monster(skeleton=…)（只借原版怪物的模型 / 动画与模板数值，种类号就是自己的 sid；属性 attrs / scale / exp / passives 自己定）、档位 tier（普通 / 精英 / Boss，按档位自动登记种类规则）与破绽 flaw（处决者 218，不写就没有）、自带模型 model= 与 gfmod export monster、自有骨架的模型（本体预制体约定与构建期核对、model.json 的 body 体型 / client 死亡方式、不写 motion 的从零模型按角色 body / dead … 给预制体）、怪物技能 @skill(host="monster")（range / interruptible / backswing / repeat_from、位置词 at / toward、MonsterDash、monster_anim / telegraph / camera_shake）、声明式 AI class AI(ai.Brain)（moves / phases / sense / keep_distance / tree）、放进关卡线路、刷怪与自检脚本。
---

# 怪物

先读 `gfmod-workflow`。路径相对 `modkit/skills/gfmod-monster/`。**规范正文在 [monster_from_scratch.md](../../docs/monster_from_scratch.md)**（骨架借什么、档位 / 种类规则 / 破绽、AI 生成规则、限制、诊断、风险）；
怪物技能的参数全表在 [skill_from_scratch.md「怪物技能」](../../docs/skill_from_scratch.md)；表与种类号的事实在 [monster_tables.md](../../docs/monster_tables.md)。

## 最小示例

```python
from gfmod import ai, fx, monster, node, skill

@skill(sid=46101, name="震地重锤", host="monster", cooldown=6.0, range=(0, 7), interruptible=False, backswing=0.6)
class GroundSlam:
    show = {"start": [{"do": "monster_anim", "trigger": "HugeFire"}]}       # trigger 按骨架的动画触发器词表核对

    class WindUp(node.Timer):
        time = 1.0
        at, offset = "front", (0, 0, 2)
        show = {"start": [{"do": "telegraph", "shape": "circle", "radius": 6}]}

    class Quake(node.DirectPos):
        at, radius = "prev_end", 6.0

        @classmethod
        def Hit(cls, skill):                      # 受击者是英雄
            fx.weapon_damage(skill, 180)          # 怪物自己 Att 的 180%
            fx.knockback(skill, distance=6, time=0.45, lift=1.2, away_from=cls.origin(skill))

@monster(sid=40101, skeleton=21821, name="酸蚀重甲", attrs={"MoveSpeed": 80}, scale=1.15,
         tier="normal", flaw={"size": 178, "unbalance_prob": 3000})   # 档位（不写随骨架）；破绽（处决者 218，不写就没有）
class AcidJuggernaut:
    class AI(ai.Brain):
        keep_distance = (0, 6)
        moves = [ai.use(46101, dist=(0, 6.5)), ai.use(46102, dist=(6.5, 24), repeat=(1, 2))]
        phases = [ai.phase(hp_below=0.5, cooldown_scale=0.6, add=[ai.use(46103, weight=8, dist=(6.5, 18))])]
```

## 规则

- 号段：怪物 40010–49999；怪物技能 46000–49999（与英雄技能 9001–9999 互不能用对方的号段）。
- 种类号（DataSID）就是怪物自己的 `sid`（加载器 0.10.0），作者不写也不能改；不共用原版种类号，击杀不会被成就 / 赛季任务算成原版那一种。
- `skeleton=`：原版怪物实例号，只借模型、动画、碰撞与模板数值（`m_BanPF` 等，清单见 monster_from_scratch.md「骨架借了什么」）。
  `attrs` 是游戏内部单位，不写的随骨架（含按等级成长的 `HPMax / Att` 公式）；`scale`（0.1–10）、`exp`、`passives`、`model` 可选；必须写 `AI`（`moves` 至少一个），不能写 `Config`。
- `tier="normal" | "elite" | "boss"`（两种写法都能写；`elite=True / False` 是兼容写法）：档位 = `m_FightType` 的档位位（两层同值），不写随 skeleton / base 那只原版怪。
  按档位**自动登记**种类规则：属性分类（普通 3、精英 1、Boss 1），其余按种类的规则（遗物数 / 遗物排除 / 初始被动 / 超级化）游戏按档位走缺省。Boss 档位牵涉的显示（Boss 血条 / 面板）没实机核实。
- `flaw={...}`（处决者 218 的破绽）：**不写就没有**（218 打它不出破绽、斩杀线 0）；写了必须同时写 `tier`，必填 `size`（随体型，原版 35–900）、`unbalance_prob`（万分比），
  精英 / Boss 还要 `unbalance_kill_line`；其余（`kill_line / max_kill_line / cold_time / range / weakness / execute_immune …`）不写取该档位的原版多数值。表与公式：monster_tables.md「破绽」。
- `@monster(base=…)`（原版怪物的变体：实例与模板数值从 base 来，种类号同样是自己的 sid）可用于改原版怪物数值的新怪；从零做新怪物用 `skeleton=`。
- 怪物技能：必填 `range`；`interruptible=False` 施放期间免重击 / 免眩晕；`backswing` 秒；`repeat_from="节点名"` 按 AI 的连发次数再走一遍。
  节点 `Timer / DirectPos / RayCast / Projectile / MonsterDash`；位置词 `at / toward` = `self / target / aim / cast_target / target_ground / front / muzzle / prev_end`，`offset` 只配 front / muzzle。
  不能写 `key / hold / charge_time / interval / cost / aim / blocking / cancel_by / hold_move_scale / category / kind`；声明式 `damage` 的 `base` 只能是 `"skill"`。
  表现步骤每个客户端都执行：`monster_anim`、`telegraph`（地面预警圈）、`camera_shake`（`for="near"`，附近的英雄震屏）、`effect / sound`。
  `effect` 的 `path` 可以是别名、原版 `Res/…`，或 mod 自带资源包 `mod:<相对路径>.bundle#<资源名>`（与武器 / 英雄技能同一条路，`gfmod build` 把包带进产物；未实机）；`sound` 用游戏已有的音效（别名或 `Res/Sound/…`），或 mod 自带的 WAV `mod:<相对路径>.wav`（缺省 `bus="monster"`、`space="3d"`，加载器 0.8.0，未实机；skill_from_scratch.md「mod 自带的声音」）。
- 打英雄的效果：`fx.weapon_damage`、`fx.knockback / launch / stun` 的英雄分支、`fx.state(fx.victim(skill), 原生状态号, time=, source=skill)`、`fx.warn`（见 `gfmod-effects`）。
- AI：每个 `ai.use(技能, weight, dist=(近, 远), repeat, when)` 一组，距离轴按端点切段；`ai.phase(hp_below, add, cooldown_scale, on_enter)` 是原生的血量阈值被动（最多 8 个，
  阶段 k = 基础招式 + 它的 `add`，不累加）；`sense` 会盖掉线路 CustomAI 与代码刷怪的同名键（想一刷出来就找人就别写或写大）。

## 自带模型

```bash
gfmod export monster 2101 -o mymod/assets/grunt     # 2101 = modeldata 里 ModelFile 所在目录的编号；导出本体、_model（图鉴）与 ragdoll 的贴图 / 网格 / 动画
```

改 PNG / glb 后 `@monster(..., model="assets/grunt")`；模型号固定 = sid + 10000，`model.json` 的 `motion` 指明骨架、动画、碰撞胶囊沿用哪个原版模型（怪物的 `model.json` 没有 `icon`；不写 `motion` 是下面的「从零的模型」）。
格式：[assets/README.md](../../assets/README.md)；表：monster_tables.md「自带模型」。
自带 Unity 资源包（`model.json` 的 `bundle`）的预制体：材质由加载器统一处理（`ModMaterials`），`bundle.shader` / `materials` / `outline_width` / `material_props` / `effect_textures` / `normalize`
写法同武器（[assets/README.md「model.json 的 bundle」](../../assets/README.md)，不写 shader 时坏掉的换成模板的主 shader，怪物是 `M1/Character`）。日志 `GFDIAG mat owner=monster:<模型号> role=<预制体> …`。
贴图同英雄：只给常规 PBR 贴图，打包前 `python3 -m gfassets.pbr convert <构建描述>` 转成打包贴图；运行时的金属度 / 光滑度预设、关光照探针、着色法线（M1/Character 取切线）同英雄，光照档位缺省不动。
规则与来源表：[gfmod-hero 的 replace_model.md「2.1 材质」](../gfmod-hero/reference/replace_model.md)。

**自有骨架的怪物**：游戏不按骨架认怪物（按组件、节点名、层 / tag、Animator 参数名），所以本体可以用自己的骨架和 controller。
预制体约定（必需 / 建议 / 可选）见 [monster_modeling.md](../../docs/monster_modeling.md)，`gfmod build` 读包核对（`gfassets.monstercheck`，需要 UnityPy）：根上 `Animator` / `AnimCtrl` / `HitedShakeCtrl`、`MonsterHp`、层 11 的命中碰撞体、tag 在游戏 TagManager 内，缺了构建失败；其余只提示。

**从零的模型（推荐，`model.json` 不写 `motion`，加载器 0.9.0）**：不借任何原版怪物的模型，`bundle.prefabs` 的键是角色名：

```json
{"format": 1,
 "bundle": {"file": "my_monster.bundle", "prefabs": {"body": "my_monster", "dead": "my_monster_ragdoll"}},
 "body":   {"physx": [0.8, 2.4], "navmesh": [0.8, 2.4], "jump": [12.0, 1.4, [20, 30, 0]], "thump": [0.2, 1.0], "dodge": [11, 37, 52], "fixed_top_height": 0.6},
 "client": {"die_type": 1, "delay_die": 10, "delay_destroy": 400, "model_metal": "Flesh"}}
```

- 必填：`body` 角色；`body` 六项（逻辑层体型整项由它生成）；`client.die_type / delay_die / delay_destroy`（`delay_destroy` 是 0.01 秒）；`die_type` 1 / 2 时 `dead` 角色。可选角色 `gallery` / `slay` / `unbalance`（给了斩杀 / 失衡布娃娃，本体要有 `Bip001 Head`）。
- 不适用（构建失败）：`client.ragdoll / disappear_effect_pos`、`materials / textures / meshes / mesh_origins / nodes / locators / bundle.animations`。本体音效、出生 / 行走 / 消散特效一律置空。
- 资源路径是自己模型号的 `Res/Characters/Monsters/Common/<模型号>/<模型号><后缀>`，加载器直接交出包里的预制体（`GFDIAG monster-scratch res-hit-<角色>` / `model-row`）。
- 模型、客户端表行、体型、种类号都是自己的；`skeleton=` / `base=` 那只原版怪只提供模板数值与没写 `tier` 时的缺省档位。

**改原版模板（写 `motion`）**：`bundle.prefabs` 以 `motion` 号为键替换本体预制体，没写的照抄 `motion`：

```json
"bundle": {"file": "my_monster.bundle", "prefabs": {"2101": "my_monster"}},
"body":   {"physx": [0.8, 2.4], "navmesh": [0.8, 2.4], "jump": [12.0, 1.4, [20, 30, 0]], "dodge": [11, 37, 52], "fixed_top_height": 0.6},
"client": {"die_type": 0, "model_metal": "Flesh", "ragdoll": false}
```

- `body`：自己模型号的体型（逻辑层碰撞胶囊 / 寻路 / 跳跃 / 重击推移 / 躲避 / 头顶高度，客户端的半径 / 高 / 跳跃时间 / 头顶高度取同一份）；`client`：自己 modeldata 行的死亡方式、延时、命中材质、消散特效挂点、斩杀 / 失衡布娃娃置空。没写的照抄 `motion`，原版行不动；需要加载器 0.7.0。
- 自有骨架建议 `die_type: 0`（死亡动作 + 溶解）与 `ragdoll: false`：否则死亡 / 斩杀时实例化 `motion` 的附属预制体，资源包没映射就显示原版怪（构建会提示）。

两种写法共用：
- `monster_anim` 改按**资源包 controller** 核对：`trigger` 必须是它的 Trigger 参数，`state` 必须是它的状态（只在一层时自动写上 `layer`，几层都有时自己写 `"layer": 层号`）。
- 自有骨架 body 包已在 Windows 实际构建、读包核对和游戏启动登记通过；还没有局内可见、命中或死亡的验证。写了 `motion` 的出生 / 行走 / 消散特效号与本体音效照抄 `motion`（不开放）。

## 怎么打怪物资源包

从单时间轴 FBX、PBR 贴图、动作帧段和部位胶囊描述起步：`modkit/unity/build_monster.sh <规格目录> <模型目录/model.json>`。本机准备数据 → 专用 Windows Unity 工程打 body → 取回包 → `gfmod build`。用法和规格示例见 [Unity 工程说明](../../unity/README.md#怎么打怪物资源包单时间轴-fbx)。

## 放进关卡

新怪不进随机刷怪池，要在关卡线路 JSON 的 `monsterspawn` 里显式安排：刷怪区 `"AssignSID": {"<分类>": [<BaseSID>]}`，`"CustomAI": {"<BaseSID>": {"MonsterSID": <新怪 sid>, "DefCnt": <只数>}}`；
BaseSID 必须在该周目 / 幕的刷怪池里，这一波的数量要够（monster_from_scratch.md「放进关卡」）。关卡本身见 `gfmod-level`。

## 自检与诊断

```bash
gfmod run modkit/skills/gfmod-monster/scripts/spawn_monster.py -- 40101 count=3 dist=10   # 在本机英雄正前方刷怪（参数：怪物号 count dist spacing grade）
gfmod run modkit/skills/gfmod-monster/scripts/check_monster.py -- 40101                   # 登记、PFAI 的组与距离行、阶段；对局里每只的血量 / 阶段 / 冷却
gfmod run modkit/skills/gfmod-monster/scripts/list_monsters.py                            # 英雄所在场景里活着的怪
```

刷出来的怪不属于任何线路（不算波次、杀掉也不开门）。日志：逻辑层 `GFDIAG mai register / choose / phase / scale / when-error`、`GFDIAG mskill action / init / repeat / backswing / knockback-hero …`；
客户端 `GFDIAG monster row sid=… data_sid=… tier=… kill_line_up=…`、`GFDIAG monster flaw-row sid=…`（声明了破绽）、`GFDIAG monster model-row sid=… model=…`（body / client 写到自己的 modeldata 行）、`GFDIAG skill … host=monster`、`skill monster_anim / telegraph … waited=`。示例：`modkit/examples/example_brute`（酸蚀重甲）。
