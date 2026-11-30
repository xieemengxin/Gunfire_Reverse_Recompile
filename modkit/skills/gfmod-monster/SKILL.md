---
name: gfmod-monster
description: 给 GFMod 做新怪物时使用——全新种类的 @monster(skeleton=…)（只借原版怪物的模型 / 动画，属性 attrs / elite / scale / exp / passives 自己定）、自带模型 model= 与 gfmod export monster、怪物技能 @skill(host="monster")（range / interruptible / backswing / repeat_from、位置词 at / toward、MonsterDash、monster_anim / telegraph / camera_shake）、声明式 AI class AI(ai.Brain)（moves / phases / sense / keep_distance / tree）、放进关卡线路、刷怪与自检脚本。
---

# 怪物

先读 `gfmod-workflow`。路径相对 `modkit/skills/gfmod-monster/`。**规范正文在 [monster_from_scratch.md](../../docs/monster_from_scratch.md)**（骨架借什么、AI 生成规则、限制、诊断、风险）；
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

@monster(sid=40101, skeleton=21821, name="酸蚀重甲", attrs={"MoveSpeed": 80}, scale=1.15)
class AcidJuggernaut:
    class AI(ai.Brain):
        keep_distance = (0, 6)
        moves = [ai.use(46101, dist=(0, 6.5)), ai.use(46102, dist=(6.5, 24), repeat=(1, 2))]
        phases = [ai.phase(hp_below=0.5, cooldown_scale=0.6, add=[ai.use(46103, weight=8, dist=(6.5, 18))])]
```

## 规则

- 号段：怪物 40010–49999；怪物技能 46000–49999（与英雄技能 9001–9999 互不能用对方的号段）。
- `skeleton=`：原版怪物实例号，只借模型、动画与碰撞（以及它的种类号 DataSID 上挂的破绽 / 词条规则，清单见 monster_from_scratch.md「骨架借了什么」）。
  `attrs` 是游戏内部单位，不写的随骨架（含按等级成长的 `HPMax / Att` 公式）；`elite`、`scale`（0.1–10）、`exp`、`passives`、`model` 可选；必须写 `AI`（`moves` 至少一个），不能写 `Config`。
- `@monster(base=…)` 的"原版怪物变体"写法不是正式流程（顶替原版种类），新怪物用 `skeleton=`。
- 怪物技能：必填 `range`；`interruptible=False` 施放期间免重击 / 免眩晕；`backswing` 秒；`repeat_from="节点名"` 按 AI 的连发次数再走一遍。
  节点 `Timer / DirectPos / RayCast / Projectile / MonsterDash`；位置词 `at / toward` = `self / target / aim / cast_target / target_ground / front / muzzle / prev_end`，`offset` 只配 front / muzzle。
  不能写 `key / hold / charge_time / interval / cost / aim / blocking / cancel_by / hold_move_scale / category / kind`；声明式 `damage` 的 `base` 只能是 `"skill"`。
  表现步骤每个客户端都执行：`monster_anim`、`telegraph`（地面预警圈）、`camera_shake`（`for="near"`，附近的英雄震屏）、`effect / sound`。
- 打英雄的效果：`fx.weapon_damage`、`fx.knockback / launch / stun` 的英雄分支、`fx.state(fx.victim(skill), 原生状态号, time=, source=skill)`、`fx.warn`（见 `gfmod-effects`）。
- AI：每个 `ai.use(技能, weight, dist=(近, 远), repeat, when)` 一组，距离轴按端点切段；`ai.phase(hp_below, add, cooldown_scale, on_enter)` 是原生的血量阈值被动（最多 8 个，
  阶段 k = 基础招式 + 它的 `add`，不累加）；`sense` 会盖掉线路 CustomAI 与代码刷怪的同名键（想一刷出来就找人就别写或写大）。

## 自带模型

```bash
gfmod export monster 2101 -o mymod/assets/grunt     # 2101 = modeldata 里 ModelFile 所在目录的编号；导出本体、_model（图鉴）与 ragdoll 的贴图 / 网格 / 动画
```

改 PNG / glb 后 `@monster(..., model="assets/grunt")`；模型号固定 = sid + 10000，`model.json` 的 `motion` 指明骨架、动画、碰撞胶囊沿用哪个原版模型（怪物的 `model.json` 没有 `icon`）。
格式：[assets/README.md](../../assets/README.md)；表：monster_tables.md「自带模型」。
自带 Unity 资源包（`model.json` 的 `bundle`）的预制体：材质由加载器统一处理（`ModMaterials`），`bundle.shader` / `materials` / `outline_width` / `material_props` / `effect_textures` / `normalize`
写法同武器（[assets/README.md「model.json 的 bundle」](../../assets/README.md)，不写 shader 时坏掉的换成模板的主 shader，怪物是 `M1/Character`）。日志 `GFDIAG mat owner=monster:<模型号> role=<预制体> …`。
贴图同英雄：只给常规 PBR 贴图，打包前 `python3 -m gfassets.pbr convert <构建描述>` 转成打包贴图；运行时的金属度 / 光滑度预设、关光照探针、着色法线（M1/Character 取切线）同英雄，光照档位缺省不动。
规则与来源表：[gfmod-hero 的 replace_model.md「2.1 材质」](../gfmod-hero/reference/replace_model.md)。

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
客户端 `GFDIAG monster row sid=…`、`GFDIAG skill … host=monster`、`skill monster_anim / telegraph … waited=`。示例：`modkit/examples/example_brute`（酸蚀重甲）。
