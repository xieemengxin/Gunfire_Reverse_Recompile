---
name: gfmod-weapon
description: 给 GFMod 做武器时使用——从零的模板武器 @weapon(template=…)、武器开火技能 @skill(kind="shoot"/"charge"/"continuous")（触发方式白名单、Projectile / RayCast / Beam / Charge 原语、W() 绑定武器属性、damage= 伤害写法）、基础武器 fundamental=True 与可带铭刻 inscribable（可作英雄开局武器）、武器模型目录与 gfmod export weapon、修改原版武器 @patch_weapon、武器的自检与测试脚本。
---

# 武器

先读 `gfmod-workflow`（硬规则、号段、构建装机）。路径相对 `modkit/skills/gfmod-weapon/`。

## 正式流程：从零的武器 = 开火技能 + 模板武器

分工：**原版射击方式类管输入**（按键、射速 `AttSpeed`、点射、弹匣、换弹、开镜，由槽的 `trigger` 选），**技能只管"一枪"**（节点图与表现）。

```python
from gfmod import W, fx, node, skill, weapon

@skill(sid=9861, kind="shoot", name={"SimpleCN": "回弹弹"})          # kind: shoot / charge / continuous
class RicochetShell:
    show = {"start": [{"do": "weapon_anim"},
                      {"do": "effect", "path": "Res/Effects/Prefabs/weapon/9512/9512_MuzzleFlash", "at": "muzzle"}]}

    class Shell(node.Projectile):
        speed = W("BulletSpeed")        # 绑定武器属性：铭刻 / 秘卷改了它，这里跟着变
        bounces = 2
        visual = "gfmod:orb"

    class Blast(node.DirectPos):
        center = "prev_end"
        radius = W("Radius", default=3.0)
        explosion = True

        @classmethod
        def Hit(cls, skill):
            fx.weapon_damage(skill, pct=100, explosion=True)        # 武器伤害（= cl_action.WeaponDamage）

@weapon(sid=1951, template="hand_cannon", name={"SimpleCN": "回弹炮"},     # 原版武器只当外形 / 动作 / 准星 / 开镜 / 开火声的模板
        fire={0: {"skill": 9861, "trigger": "TRIGGER_SINGLE"}},           # 槽: 技能、触发方式（必填）、burst / burst_interval / name
        stats={"Att": 22000, "AttSpeed": 110, "BulletSpeed": 32, "Radius": 3},   # 必填 Att / AttSpeed；不取模板的数值
        ammo={"type": "special", "clip": 6, "reload_time": 2.2})           # standard / large / special；不写沿用模板的弹匣
class RicochetCannon:
    pass
```

要点（细节与依据：[weapon_fire.md](../../docs/weapon_fire.md)）：
- `template`：类型名 `rifle 1002 / shotgun 1201 / hand_cannon 1205 / grenade_launcher 1404 / beam 1402 / bow 1505 / charge_cannon 1406`，或直接写原版武器号（只借外形与动作）。
- kind 与 trigger 必须相配（SDK 拦）：`shoot` ↔ SINGLE / AUTO / CLICKAUTO / UP_FIRE / DOWN_UP；`charge` ↔ SINGLE_CHARGE / AUTO_CHARGE（第一个节点 `node.Charge`）；
  `continuous` ↔ CONTINUE / AUTO_CONTINUE（第一个节点 `node.Beam`）。写错在原版里是"能拿起但开不了火"。
- 武器技能**不能**写 `key / cooldown / hold / charge_time / charges / interval / cost / aim / blocking / cancel_by / hold_move_scale / icon`；不能放进英雄的按键 / 形态 / 额外技能。
- 原语：`RayCast`（`speed` < 500 有飞行时间，`visual` / `trail`；`pellets` / `spread` / `falloff` 霰弹）、`Projectile`（抛射 / 反弹 / 引信）、`DirectPos`（`explosion`）、`Charge`、`Beam`；
  `per_trajectory = True` 按武器弹丸数（`Trajectory`，300 = 三发）建多条节点链。英雄技能的原语与参数表在 [skill_from_scratch.md「节点原语与参数」](../../docs/skill_from_scratch.md)。
- **自定义节点** `node.Custom("名字", **参数)`：原版特殊武器那种专用的客户端行为，由本 mod 的 C# 插件实现（载体 Timer，两层同号；客户端插件上报命中，逻辑层按 `max_hits / max_range / hit_radius / per_victim` 核对后调 `Hit`）。
  名字登记在 `mod.json` 的 `csharp.nodes`。示例 `modkit/examples/example_csharp`（环绕弹，`kind="shoot"`）；写法见 `gfmod-csharp`。
- `W("属性", scale=1, add=0, default=None)`：节点参数绑到武器属性，两层同一公式。`W("ShotDamage") / W("DPS") / W("Att")` 只能写在 `damage` 里。
- 伤害：回调里 `fx.weapon_damage(skill, pct, explosion)`，或节点声明 `damage="weapon"`（武器伤害：武器向铭刻 / 秘卷生效、能打碎秘境门）/ `"skill"`，
  或声明式 `damage={"kind": "weapon", "base": "dps", "scale": 0.7}`（见 skill_from_scratch.md「按主武器的输出定量」）。
  英雄技能（如示例拳师的手炮）用声明式时，来源是**施放那一刻手持的主武器**（形态内也是）；形态的 forbid 不写 `switch_weapon` 就能在形态内切枪，切完下一发按新的那把，
  枪保持收起（加载器推迟切枪的举枪动作，退出形态时补做），准星下方短暂显示切到的武器。
- 表现：`weapon_anim`、`effect` / `sound` 的 `at="muzzle"`；武器技能的表现缺省 `for="all"`（队友也看得到）。
  `sound` 可以是 mod 自带的 WAV：`{"do": "sound", "path": "mod:sounds/zap.wav", "at": "muzzle", "volume": 0.7, "pitch": [0.95, 1.05]}`（缺省 `bus="weapon"` → 游戏的 `Wpn_3D` / `Wpn_2D` 分组；示例光球射线 9863；weapon_fire.md「表现」）。
- 掉落池：template 武器缺省**不进**掉落池，`drop=True` 才进武器箱 / 商店；不进池的用 `scripts/drop_weapon.py` 拿到手测试。
- 暂不支持：`aim`（开镜沿用模板）、`ShowInfo`（详情页文字沿用模板）。
- `gfmod new` 生成的骨架就是这种写法（`@skill(kind="shoot")` + `@weapon(template="rifle")`）。

## 基础武器（初始武器位）与铭刻

```python
@weapon(sid=1960, template="hand_cannon", name={"SimpleCN": "铭刻手炮"},
        fire={0: {"skill": 9861, "trigger": "TRIGGER_SINGLE"}}, stats={"Att": 18000, "AttSpeed": 110},
        fundamental=True,                          # 基础武器：装备位 3，可当 @hero(start_weapon=1960)
        inscribable=True, start_inscriptions=2)    # 可带铭刻（必须与 fundamental=True 一起写）；tags=[…] 另指铭刻 / 强化适用的标签
class EtchedCannon:
    pass
```

- `fundamental=True`：类型、组件结构与类别字段照原版唯一的基础武器 1202（无限备弹、不可丢弃、等级公式随类型），外形 / 动作 / Hold / Snipe 仍取模板；模板本身是 1202 却没写 `fundamental=True` 报错；类体不能写 `m_Type`。
- `inscribable=True`：开局带 `start_inscriptions` 条铭刻（缺省按游戏对新造武器的规则），出现在工匠列表里（可升级、蚀刻、洗练）、可被强化；没写 `fundamental=True` 就报错。
  等级 = 两把主武器里较低的等级 + 在工匠处累计升的级数。
- 开局武器：本 mod 的 template 武器当 `@hero(start_weapon=)` 必须写了 `fundamental=True`（SDK 与运行时都查）；原版 1202 照旧可用。
- 依据与表：[weapon_tables.md「基础武器」「基础武器带铭刻」](../../docs/weapon_tables.md)；背包 / 工匠里的初始武器卡：[weapon_ui.md](../../docs/weapon_ui.md)。
- 克隆式的 `@weapon(base=…)` 与 `@attack` 已删除：写了构建（与运行时）报错并指向本写法。

## 外观：武器模型目录

```bash
gfmod export weapon 1002 -o mymod/assets/proto3      # 导出原版外形为模型目录：model.json、textures/*.png、icon.png、meshes/*.glb、reference/
```

改里面的 PNG / glb 后在 `@weapon(..., model="assets/proto3")` 里声明。新武器有自己的外形号（= sid），`model.json` 的 `motion` 指明动作、骨架、持握沿用哪个原版外形号；
没改的贴图 / 网格（sha1 与 `origin` 相同）不进产物。需要 UnityPy 与游戏资源索引。格式：[assets/README.md](../../assets/README.md)、[gfmesh_format.md](../../docs/gfmesh_format.md)；
（`model=` 与 `template=` 一起用时，外观换成模型目录里的，动作仍按 `motion`。）
自带 Unity 资源包（`model.json` 的 `bundle`：`prefabs` 整个替换模板预制体、`animations` 覆盖片段）时，材质换成游戏 shader 由加载器统一处理（`ModMaterials`）：
`bundle.shader` / `materials` 写目标游戏 shader（不写：坏掉的换成模板的主 shader，武器是 `M1/TempCharacter`），`outline_width` / `material_props` / `effect_textures` / `normalize`
同英雄（角色 = 模板预制体名，如 `1002`、`1002_TPP`）。写法：[assets/README.md「model.json 的 bundle」](../../assets/README.md)。日志 `GFDIAG mat owner=weapon:<外形号> role=<预制体> …`。
贴图同英雄：只给常规 PBR 贴图，打包前 `python3 -m gfassets.pbr convert <构建描述> --shader tempcharacter`（`TempCharacter` 有法线槽），运行时规范化同英雄
（光照档位缺省不动，`normalize.lighting: "vanilla"` 才取英雄那一档；渲染器关光照探针；TempCharacter 的光照法线取顶点色 rgb × 2 − 1，网格没有就由加载器写平滑法线）。规则与来源表：[gfmod-hero 的 replace_model.md「2.1 材质」](../gfmod-hero/reference/replace_model.md)。

## 修改原版武器（不是新增）

```python
from gfmod import patch_weapon

@patch_weapon(1002, name={"SimpleCN": "铁骑·改"})
class IronRiderTweak:
    m_ComponentAttr = {'Bullet': {'MaxBullet': 60}}     # 只写要改的部分；去掉 mod 即恢复原版
```

不登记新号，就地改原版武器的配置（示例 `example_patch`）。表与每局快照的规则：[weapon_tables.md](../../docs/weapon_tables.md)；界面（背包、工匠、拾取卡）：[weapon_ui.md](../../docs/weapon_ui.md)。

## 自检与诊断

```bash
gfmod run modkit/skills/gfmod-weapon/scripts/check_weapon_fire.py      # 登记：模板、开火槽、弹匣、节点图与 W 绑定；对局里再打印手中武器的属性与每个 W 的当前值
gfmod run modkit/skills/gfmod-weapon/scripts/drop_weapon.py -- 1951    # 在脚下掉一把（-- [武器号] [grade=品质]），只在对局里
```

日志关键字 `GFDIAG fire …`（客户端 `fire action / fan / node init / projectile … / charge / beam / template-row / attr-error`，逻辑层 `fire logic …`），
含义表见 [weapon_fire.md「诊断」](../../docs/weapon_fire.md)。示例：`modkit/examples/example_ricochet`（回弹炮、三连发射线枪）。
