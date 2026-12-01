---
name: gfmod-hero
description: 给 GFMod 做新英雄时使用——从零的 @hero（不写 base：自己的 Career 与模型号、技能槽 slots、按键 keys / 形态 modes / 额外技能、开局武器、自带被动）、客户端表与选人界面、觉醒 @awaken（三类、desc_max、vals 占位符、修正项）、英雄等级被动 @grade、英雄模型目录（第一人称技能手、第三人称身体 5 个预制体、图标）、替换英雄模型的完整流程、英雄动作的来源，以及英雄相关的自检脚本。
---

# 英雄

先读 `gfmod-workflow`（硬规则：新英雄只走从零路径；`@hero(base=…)` 克隆写法已删除，写了构建报错）。路径相对 `modkit/skills/gfmod-hero/`。
**规范正文在 [hero_from_scratch.md](../../docs/hero_from_scratch.md)**（两层登记点、客户端表、E / Q 为空的处理、资源拦截、依据与地址）。技能本身见 `gfmod-skill`，被动的事件与效果见 `gfmod-effects`。

## 声明

```python
from gfmod import awaken, grade, hero

@hero(sid=540, name={"SimpleCN": "拳师", "English": "Pugilist"}, desc={"SimpleCN": "…"},
      model="assets/pugilist",                       # 必填：英雄模型目录（model.json kind: hero）
      slots={"Career": 9081, "Throw": 9084},         # 必填：选人 / 技能页展示的两个 @skill
      attrs={"HPMax": 7500, "ShieldMax": 5000, "MoveSpeed": 520},   # 游戏内部单位：HPMax 7500 = 面板 75
      defend="shield",                               # shield / armor / none
      start_weapon=1202,                             # 开局武器（缺省 1202；用本 mod 的武器时它要是 @weapon(template=…, fundamental=True)）
      modes=["fist"], default_mode="fist",           # 形态；default_mode = 常驻形态（进场 / 复活后自动进入，加载器 0.6.0 起）
      keys={"Q": None},                              # 形态外的按键覆盖（gfmod-skill；常驻形态的英雄一般不需要）
      extra_skills=[{"skill": 9081, "key": "Z"}],    # 独立按键的 @skill
      passives=[18531, 18532],                       # 自带被动（@passive）
      trees=[{"name": {"SimpleCN": "拳劲"}}, {"name": {"SimpleCN": "炮火"}}, {"name": {"SimpleCN": "怒意"}}])
class Pugilist:
    pass
```

- 号段：sid 500–999；Career 缺省 = sid（≥ 500，不能与原版 101–150、201 和别的 mod 重复）；模型号缺省 = sid + 10000（8000–49999）。
- 类体不能写 `m_SID / m_Shape / m_Career / m_BaseAttr`（用 `career= / shape= / attrs=`）；`attrs` 的键集合与缺省值同 205 的模板。
- 没有原版 E / Q：技能全是 `@skill`，原版 E / Q / 单位技能的入口与 HUD 一律关掉；按键由 `keys / modes / extra_skills` 决定（键名规则见 `gfmod-skill`）。
- `default_mode="<形态 id>"`：缺省形态（常驻形态），必须在 `modes` 里；没有 `enter` 的 `@mode` 只能这样挂。未实机验证，判据见 `gfmod-skill` 与 skill_from_scratch.md「缺省形态」。
- `career_skills=[…]` 或 `@skill(category="career")`：算作职业技能（秘卷 / 遗物的"全部职业技能"加成），见 [skill_category.md](../../docs/skill_category.md)。
- mod 英雄默认可选、始终满级，登录时放进英雄容器；英雄等级与统计不写进存档。
- 选人界面：加载器在酒馆空桌（T6）上建座位与镜头目标；`_Selecthome` 预制体根为单位变换、脚底在原点、脸朝 +Z（hero_from_scratch.md 第 12 节）。

## 觉醒 `@awaken` 与等级被动 `@grade`

```python
VAL = {"knock": [10, 20, 35]}                          # 回调里用的每级数值放文件顶部的表

@awaken(sid=18501, hero=540, max_level=3, weight=10, tree=1, name={"SimpleCN": "崩山步"},
        icon="assets/icons/awakens/18501.png",
        desc={"SimpleCN": "崩拳冲刺距离 {mul0}%，击退距离 +{knock}%"},
        desc_max={"SimpleCN": "冲刺贯穿路径上的所有敌人"})        # 满级多出的效果（只给 max_level=3）
class MountainStep:
    mods = [{"skill": 9081, "param": "Dash.distance", "mul": [1.15, 1.3, 1.5]},
            {"skill": 9081, "param": "Dash.stop_on_hit", "add": [0, 0, -1]}]     # 布尔参数按 0 / 1 修正：3 级关掉
    attrs = [{"attr": "HPMax", "add": [1000, 2000, 3000]}]                       # 内部单位：面板 +10/20/30
    vals = VAL
    @classmethod
    def on_gain(cls, hero, level): ...                                            # 对称的 on_lose(cls, hero, level)

@grade(sid=18521, hero=540, level=1, name="强健体魄", desc="生命上限 {attr_add0}")   # 1–5 级各一条
class Sturdy:
    attrs = [{"attr": "HPMax", "add": 800}]
```

- 号段 18500–19999（与 `@passive` 共用）；`max_level` 只能是 1 或 3；每个英雄至少 3 个觉醒，每棵树 1–6 个。
- 三类写法（示例拳师 18 个觉醒的分法）：A 一级的新机制（回调里写效果）；B 三级、满级质变（`desc_max` + 回调里 `gfmod.awaken_level(who, sid) >= 3`）；C 三级纯数值（`mods` / `attrs`）。
- 修正项：`"节点名.参数"`（数值或布尔）、`cooldown`、`charges`、`charge_time`、`hold_move_scale`、`aim.<参数>`、`{"resource": id, "param": "gain"}`；值 = 基础 × Π mul + Σ add，夹到范围，两层同一公式。
- 说明里的占位符：`{mulN} {addN} {attr_addN} {attr_pctN} {attr_rawN} {level}` 与 `vals` 里的名字；SDK 按每级渲染。
- 细节：hero_from_scratch.md 第 10、11 节；被动 / 状态的通用写法见 `gfmod-effects`。

## 模型目录与资源

`model.json`（`kind: "hero"`）登记资源包与图标；`gfmod build` 复制存在的包、离线核对（需要 UnityPy），不过就构建失败：

| 角色 | 预制体 | 在哪出现 |
|---|---|---|
| `hand`（必需） | 第一人称技能手 | 变身后的手；`hero_fpp_<Career>_A_L/R` 两块网格会被复制到每一把武器上（骨名必须在武器骨架里） |
| `teammate`（必需） | 第三人称 | 联机队友、技能切第三人称 |
| `body` / `show` / `show_home` / `selecthome` | 展示模型 | 组队大厅 / 结算 Win·Lose / 主界面 / 选人 |

- 包按顺序登记，后面覆盖前面的同名角色；`"optional": true` 的包不存在就跳过、不进 mod 指纹（用户自己的模型做成可选包，不入库）。
- 技能手状态机：状态名列在 `hand.states`，`hand_anim` 步骤 CrossFade 到状态名（构建期核对；`"optional": True` 的步骤可以引用不在表里的状态，
  客户端没有就跳过——示例砸地 `Dive` 的 `SlamDive`，约定见 [reference/replace_model.md](reference/replace_model.md) 第 3 节）；层 8。
- 技能手的收尾归 mod：技能被打断时执行 `show["halt"]`、按住取消时执行 `show["cancel"]`（写了哪怕是空列表，平台就不复位）；没写才缺省复位，且只在手仍归这次施放时
  （持有栈栈顶；被之后的技能接手了跳过，`hand-anim settle-skip`）。平台无条件做的只有死亡 / 复活 / 换关回 `hand.default`。细节：skill_from_scratch.md「技能手的归属与收尾」。
- 材质的 shader 两类（hero_from_scratch.md 第 7 节「材质与 shader」）：
  - 游戏的（缺省类）：包条目 `shader` / `materials` 写游戏 shader 表（`modkit/sdk/gfmod_sdk/data/game_shaders.json`）里的名字，不写就是 `Lightweight Render Pipeline/M1/Character`；
    工程里用同名替身（属性表照抄游戏的，可接 `_EmissionMap` 等），打包丢弃，加载器按表从游戏的 shader 包取。写错名字构建失败。
  - mod 自带的（注册类）：`"shaders": [{"name": "GFMod/<mod id>/…", "file": "<含它的包>"}]` 注册，`materials` 引用；源文件随构建描述带进 Unity（`shader_sources`），原样打进包里。
    `gfmod build` 读包做匹配检查：游戏角色特效会写的参数 / 关键字（`modkit/docs/character_shader_interface.md`）缺一项就失败。示例：拳师拳套的 `GFMod/example_brawler/GauntletPulse`。
- 材质声明（包条目，hero_from_scratch.md 第 7 节「材质声明」；武器 / 怪物的 `bundle` 同样支持）：`outline_width`（数或 {角色: 数}，缺省技能手 0.004、其余不动）、
  `material_props`（{"*" 或材质名: {属性: 数 / [r,g,b,a], keywords, render}}，属性名按 shader 属性表核对——发白、太亮、要关自发光直接在这里改，不用回 Unity）、
  `effect_textures`（缺省 game：补原版的 `_FresnelAniTex`）、`normalize`（`shield_off` 缺省 true：`_EnableShield` 写 0；`pbr_defaults` 缺省 true：没有打包贴图时金属度 / 光滑度按
  `material_props` 里的 `profile` 预设；`lighting` 英雄缺省 `vanilla`：光照档位取原版 101；`light_probes` 缺省 `off`：渲染器关光照探针，同原版；`shading_normals` 缺省 `auto`：
  M1/Character 的光照法线取切线、TempCharacter 取顶点色（不是 NORMAL），网格的这个通道不像法线时加载器写平滑法线——不写就是一层平的亮色）。手臂与身体同包时按角色克隆材质。
  日志 `GFDIAG mat owner=hero:<号> role=<角色> … light_probes_off= profile=[…] normalized=[…] converted=[…] shading_normals=[…]` 每个角色一行汇总（`missing>0` 的副本下次取用时重试）。
- **材质只要常规 PBR 贴图（或只给底色）**：游戏角色 shader 只读底色 + 一张打包贴图 `_OcclusionMap`（R 金属、G 遮蔽、B 自发光遮罩、A 光滑），构建脚本先跑
  `python3 -m gfassets.pbr convert <构建描述>` 把金属度 / 粗糙度 / AO / 自发光 / ORM / MRA / MaskMap / Unity 的 `_MetallicGlossMap` 转过去；离线对比图 `gfmod build --preview-materials`。
  来源命名表、预设、缺省值依据见 [reference/replace_model.md「2.1 材质」](reference/replace_model.md)。
- 图标：`icons`（`head / head_big / head_shop / head_locked / addition / benediction / talent[3]`），PNG。
- 规格：hero_from_scratch.md 第 7–9 节；管线：`modkit/examples/example_brawler/tools/README_arms.md`（技能手）、`README_body.md`（身体与展示模型）。
  技能手骨架参考：`gfmod export hand 101 -o <目录>`（`skeleton.json`、`poses.json`、Blender 起始脚本 `blender_skeleton.py`、原版手臂网格）。

**模型必须按游戏骨架做**：平台不接任意骨架的模型，也不做自动改绑或重定向。作者交两套、分开做：第三人称全身（Biped 命名的 61 个节点，照模板英雄 110）与第一人称双臂（原版 101 技能手的 68 根骨），
骨名、父子关系、静止姿态严格照模板，核对不过就构建失败（`herocheck` / `herocheck_body`）。动作可以自制（见下节）。建模规范与两副骨架的完整骨表在 skill `gfmod-modeling`（[SKILL.md](../gfmod-modeling/SKILL.md)）；给建模的人的要求文档：[modeling_requirements.md](../../docs/modeling_requirements.md)。

**换成用户提供的模型**：完整流程（身体与手臂的规格、构建描述、核对、装机判据、完成标准）与常见问题（发白、第一人称描边粗、持枪手变细、变身时手伸太远）在 [reference/replace_model.md](reference/replace_model.md)。

## 动作从哪来

技能手（16 个状态）与身体（29 个 clip 键）都可以脚本生成，也可以用做好的骨骼动画（`build_arms.sh --fbx / --mesh / --emit-build / --fill-missing`、
`gfassets.herobody start`、`build_body.sh --anim / --anim-dir`），两种可以混用。要点：[reference/animation.md](reference/animation.md)；正文：[hero_animation.md](../../docs/hero_animation.md)。

拳师本地声音与失败结算资源的构建入口见 [私有资源构建说明](../../examples/example_brawler/tools/README_local_media.md)。结算模型挂在相机下，要核对失败待机的最终姿态，不要只验胜利动作或旋转整个角色。

## 自检与诊断

```bash
gfmod run modkit/skills/gfmod-hero/scripts/check_scratch_hero.py        # 逻辑层登记（英雄表、模型定义、数据类缺省值）；对局里打印技能表、形态、资源
gfmod run modkit/skills/gfmod-hero/scripts/check_awakens.py             # 觉醒库、金杯抽取表、等级被动；对局里已获得的觉醒与各技能参数的基础值 / 修正后的值
gfmod run modkit/skills/gfmod-hero/scripts/grant_awaken.py -- 18515 level=3   # 直接给当前英雄某个觉醒 N 级（文件头列了拳师 18 个觉醒的号）
```

日志：`GFDIAG hero-scratch …`（`register / init / guard`（逻辑层）、`herodata / modeldata / res-hit-<角色> / res-missing-… / shader-missing / bundle-failed / select-slot …`（客户端））、
`GFDIAG hand … leftSmr= rightSmr=`、`GFDIAG hand-anim bind|play … owner=|skip|skip-missing|inactive|adopt|settle-skip|close-by-mod`、`GFDIAG awaken …`、`GFDIAG awaken-panel …`。全表：hero_from_scratch.md 第 13 节。
示例：`modkit/examples/example_brawler`（拳师：技能、形态、资源、18 个觉醒、5 条等级被动、自带被动、模型管线）。
