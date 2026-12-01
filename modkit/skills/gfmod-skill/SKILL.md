---
name: gfmod-skill
description: 给 GFMod 从零写主动技能时使用——@skill 的节点原语（WinkPos / DirectPos / RayCast / JumpAttack / JumpCrash / Timer / Projectile）、表现步骤 show（hand_anim、weapon_anim、effect、sound、camera_shake、fov、telegraph…）、落点指示器 aim（含不画指向线）、hold 蓄力 / charges 充能 / blocking 与打断、仪表量 gauges（离地高度 / 蓄力 -> 倍数，两层同一条曲线）、category 归类与秘卷加成、节点 damage 伤害写法、参数修正管线；形态 @mode（按键覆盖、crosshair 形态准星：充能圆环 ring / 充能条 pips，按技能状态切换的倍率 / 蓄力进度显示）与资源条 @resource。
---

# 主动技能、形态、资源

先读 `gfmod-workflow`。路径相对 `modkit/skills/gfmod-skill/`。**规范正文在 [skill_from_scratch.md](../../docs/skill_from_scratch.md)**（参数全表、两层链路、实机判据）；这里是要点与入口。
武器开火技能（`kind=`）见 `gfmod-weapon`；怪物技能（`host="monster"`）见 `gfmod-monster`；击飞 / 击退 / 击晕等效果函数见 `gfmod-effects`。

## 最小示例

```python
import cl_action
from gfmod import fx, node, skill

@skill(sid=9081, key="Z", cooldown=6.0, hold=True, charge_time=1.0, name={"SimpleCN": "崩拳"}, category="career")
class CollapsingFist:
    m_BaseAttrData = {"Att": 60000}                                   # 逻辑层 CPerform 属性（ColdTime 由 cooldown 换算）
    show = {"start": [{"do": "weapon_down"}], "end": [{"do": "weapon_up", "time": 0.2}]}

    class Dash(node.WinkPos):                                         # 节点按声明顺序编号 0、1、2…，依次运行（最多 16 个）
        radius = 1.4
        charge = {"distance": [4.0, 12.0], "speed": [22, 32]}        # 按蓄力比例插值（要 hold=True）
        damage = "skill"                                              # 缺省；"weapon" = 武器伤害
        show = {"hit": [{"do": "camera_shake", "time": 0.15}]}

        @classmethod
        def Hit(cls, skill):                                          # 节点回调：Hit / End / Trigger / Active；技能回调：Start / End / Halt
            cls.deal(skill, int(skill.m_Cache["Att"] * (0.6 + 0.8 * cls.charge(skill))))
            fx.launch(skill, height=3.0, time=0.9)
```

挂到英雄：`@hero(extra_skills=[9081, {"skill": 9082, "key": "X"}])`（独立按键），或形态 / `@hero(keys=)` 覆盖（见下）。

## 规则

- **号段** 9001–9999 的空号（与武器技能共用；`gfmod build` 查游戏占用清单 `game_skill_sids.json`）。**按键**是 Unity `KeyCode` 名，不能用 `W A S D E Q R F`（形态 / `keys=` 覆盖除外）。
- 不以任何原版技能为底：逻辑层从零生成模块（`PF_TYPE_COMMON`），客户端由加载器按 `client.json` 的同一份节点图建同号节点。
- 类体不能设 `m_SID / m_PFType / m_ActionInfo / m_HaltActionInfo / m_EndActionInfo / m_ExtPerform / m_Name`；缺省 `m_ForbidRule = 1044`、`m_CheckForbid = 1013`（眩晕 / 沉默时不能放）。
- 回调里的异常记 `GFDIAG skill logic-error` 后吞掉，不传给游戏。写在回调里的数值放文件顶部的表。
- 原语（参数、缺省值、两层实现）：`WinkPos` 冲刺、`DirectPos`（`sphere / sector / arc / cone`，`center` = `self / front / prev_end`）、`RayCast`（`pellets / spread / falloff` 霰弹）、
  `JumpCrash` 起跳下砸、`JumpAttack` 三维冲刺（`toward = aim / up / down / mark`）、`Timer`（`hover / mark / confirm / progress / view`）。公共参数 `when = after | after_hit`。
  表在 skill_from_scratch.md「节点原语与参数」。突进的空中倍率与动量（`air_speed_scale / carry_ground …`）、路径安全（只夹空气墙）都在同一节。
- **场景边界**：逻辑层有一个看不见的场景盒（载入区域包围盒的并集，盒顶 = 最高碰撞体的顶，自建地图再加 1 米），普通移动出盒会被丢包 / 送回出生点。
  位移节点（`WinkPos / JumpAttack / JumpCrash`）与对英雄的 `fx.launch / knockback` 期间平台跳过这项检查，同一技能的节点之间（悬停）也不检查；技能结束 / 打断 / 死亡时人在盒外就拉回路径上最后一个盒内点。
  升空高度不必再为它压低。`bounds_check=True`（技能级 `@skill(...)` 或节点类属性）恢复检查。日志 `GFDIAG move bounds-skip / bounds-restore`，见 skill_from_scratch.md「位移被拉回」。
- 原语做不到的客户端行为：**自定义节点** `class X(node.Custom("名字", **参数))`，由本 mod 的 C# 插件实现（载体 Timer、两层同号，插件上报命中、逻辑层核对后调 `Hit`）。见 `gfmod-csharp`。
- 节点取同一技能的另一个节点类：`gfmod.node(cls, 节点号)`；蓄力比例 `gfmod.charge(skill)` / `cls.charge(skill)`；插值后参数 `cls.param(skill, "distance")`。

- **位移与场景边界**：逻辑层有个看不见的"安全盒"（盒顶 = 地图区域最高碰撞体的顶），出盒的移动包被丢、位移被切断、人被送回出生点。平台对 `WinkPos / JumpAttack / JumpCrash` 的受控位移窗口**跳过**这个检查
  （原版地图里技能升空也会超过盒顶，靠的就是这个跳过），技能结束时人在盒外才拉回盒内最后一个合法点。节点或技能写 `bounds_check=True` 则照常受检查。判据：`GFDIAG move bounds-skip / bounds-restore`；细节见 skill_from_scratch.md「位移被拉回」。

## 按键形态：hold / aim / charges / blocking

- `hold=True, charge_time=秒`：按住蓄力、松开释放；`hold_move_scale` 按住期间移速倍率（乘在游戏此刻的速度上，游戏的"专注"减速照常）。`show` 可写 `hold` 时间线与按住被取消时的 `cancel` 时间线
  （都只能用 `hand_anim` / `fov`；`hold` 里的 `fov` 缺省保持到松开 / 取消——不再 0.4 秒后被撤——，`until="end"` 放出去后跟着施放）。
  `hold_exclusive="refuse"`（缺省）/ `"replace"`：按住它时再按别的按住类技能，拒绝新的 / 取消这次按住换成新的。
- `aim={"max_range": 15, "shape": "sector" | "circle", "radius": 5, "angle": 140, "tap": 0.5, "tap_time": 0.2, "move_scale": …}`：按住瞄准、松开释放，落点交给 `JumpAttack(toward="mark")`；
  Timer 的 `mark > 0` 是悬停选点。`aim={"line": False}` / Timer 的 `mark_line = False`：只画落点区域，不画从自己指向落点的线（缺省画）。
- `gauges={"名字": {"from": "height" | "charge", "curve": [[x, y], …]}}`：仪表量——输入按折线插值、两端封顶。逻辑层结算用 `cls.gauge(skill, "名字")` / `gfmod.gauge(skill, …)`
  （`height` = 技能放出那一刻的离地高度，`cl_action.GetGroundPos` 量；`charge` = 蓄力比例），客户端按同一条曲线现算、给形态准星显示。
  例：砸地 `{"slam_mult": {"from": "height", "curve": [[0, 1.0], [5, 1.5]]}}` = 地面 1 倍、离地 5 米及以上 1.5 倍。细节：skill_from_scratch.md「仪表量」。
- `charges=N, interval=秒`：充能（`MaxCover` / `UseInterval`），技能栏右下角显示格数，可以连发。
- `blocking=True | False | 秒数`（缺省 True：放完前阻塞别的 mod 技能）、`cancel_by=[SID…]`：两层同一规则（客户端按下时判，逻辑层 `CanUse` 复核）。
- `cost={"rage": "full" | 数}`：花费 `@resource`。
- **超时**：没收到 End / Halt 时两层在同一时刻收尾——`timeout="auto"`（缺省）= max(节点算出的最长时长 `max_time` + 2, 20) 秒（SDK 写进 client.json；本 mod 觉醒修正往变长算），
  `timeout=秒数`（[1, 120]）就是它；按住决定时长的武器技能（continuous、不自动发射的 charge）不超时。节点最长超过 120 秒又没写 `timeout=` 时构建报错。细节：skill_from_scratch.md「技能的最长时长与超时」。

## 表现步骤（`show`）

从加载器 0.11.0 起，可在英雄 `show.hold` 写 `{"do":"sound","path":"mod:sounds/charge.wav","at":"self","loop":"hold"}`。
这是本机 2D 按住音：片段由一个声源持续循环，蓄满仍播；松开、取消、被替换或换绑时停止。普通施放音仍只播一次。

技能级 `start / end`（`hold / halt / cancel`），节点级 `start / hit / end`；每步可带 `delay`；结束 / 打断 / 超时时加载器恢复现场。全表（参数与实现）在 skill_from_scratch.md「表现步骤」：
`weapon_down` / `weapon_up`（收枪按持有者计数：形态收着枪时技能的 `weapon_up` 不抬，打断时新技能接着收着不抬起再放下）、`camera_shake`、
`fov`（`until`：施放里 `end`、`hold` 里 `release` / `end`、形态 `enter` 里 `exit`，或秒数；每个 `fov` 一项偏移、栈顶生效，结束只撤自己的）、`effect`（`at = self / end / hits / muzzle`）、`sound`（别名 `sound_hit` …、`Res/Sound/…`，或 mod 自带的 WAV `mod:sounds/x.wav`——可加 `volume` / `pitch`（数或 `[最小, 最大]`）/ `bus` / `space`，走游戏的混音分组、跟音量滑条，加载器 0.8.0；只收 WAV，单个 ≤ 30 秒、每 mod 解码后 ≤ 32 MB，3D 只有 Unity 缺省衰减；细节 skill_from_scratch.md「mod 自带的声音」）、`tracer`、`hitstop`、`jump`、
`hand_anim`（从零英雄的技能手 Animator 状态，状态名必须在英雄 `model.json` 的 `hand.states` 里，构建期核对；`"optional": True` 的可以不在，客户端没有就跳过、日志 `hand-anim skip-missing`）、
`weapon_anim`（武器技能）、`telegraph` / `monster_anim`（怪物技能）。
表现缺省只在施放者自己的客户端执行；`for="all"` 让队友也看到（武器技能缺省 all）。
FOV、按住减速、收枪、原版准星、落点预览都有持有者（施放 / 按住 / 形态 / 插件各一份，结束只撤自己的）：skill_from_scratch.md「表现的持有者」。

**技能手的收尾归 mod**（skill_from_scratch.md「技能手的归属与收尾」）：
- `halt`（技能被打断 / 超时 / 离开战斗时，`end` 之后）、`cancel`（按住蓄力 / 瞄准被取消时，要有 `hold=True` 或 `aim=`）：只能用 `hand_anim` / `fov`，英雄技能才有。
  **写了（哪怕是空列表）就只执行 mod 的步骤，平台不自动复位**；没写才缺省复位。正常结束不复位（以 `end` 与 controller 的 exit time 为准）。
- 归属（持有栈 `Owned<T>`）：施放 `skill<SID>#序号` / 按住 `hold<SID>#序号` 切状态时压栈，栈顶说了算；形态进出 / 死亡复位换底（之前的全部让路）；按住放出去时那一项转给施放。
  缺省复位只在这次施放 / 按住在栈顶时做——回到下一个拥有者的状态，栈空回缺省（形态里 `hand.form_idle`、形态外 `hand.default`）；
  收尾步骤（`end` / `halt` / `cancel` 里的 `hand_anim`）只在没被之后开始的施放接手时做，否则跳过（`GFDIAG hand-anim settle-skip at=… owner=… current-owner=…`）。
- 平台无条件做的只有死亡 / 复活 / 换关回 `hand.default`。

## 伤害与归类

- 节点 `damage="skill"`（`PerformDamage`，技能伤害）/ `"weapon"`（`WeaponDamage`，武器向铭刻 / 秘卷 / 秘境门生效）；回调里 `cls.deal(skill, 伤害)`（游戏内部数）。
- 声明式：`damage={"kind": "weapon", "base": "att" | "shot" | "dps" | "skill", "scale": 0.7, "fallback": 3.0}` 或 `damage = W("DPS", scale=0.7)`——"主武器输出 × 倍数"，
  取施放那一刻手持的主武器（形态内也是；形态 forbid 不写 `switch_weapon` 就能切枪，切完下一发按新的那把，枪保持收起；skill_from_scratch.md「按主武器的输出定量」）；读数 `cls.weapon_value(skill, "DPS")`。
- `category="career"`：算作英雄的"主要技能"，原版秘卷 / 祝福里"主要技能次数 / 冷却 / 使用主要技能时"对它生效。哪些生效、哪些做不到：[skill_category.md](../../docs/skill_category.md)。
- 参数修正管线：`@awaken` 的 `mods`（`"节点名.参数"`、`cooldown`、`charges`、`charge_time`、`hold_move_scale`、`aim.<参数>`、`{"resource": id, "param": "gain"}`），
  值 = 基础 × mul + add 后夹到参数范围，两层同一公式（`gfmod-hero`「觉醒」）。

## 形态 `@mode` 与资源 `@resource`

```python
from gfmod import mode, resource

@mode(id="fist", enter=9090, exit_key="F",                      # enter：进出切换用的 @skill
      forbid=["fire", "reload", "switch_weapon", "aim", "weapon_skill", "grenade", "drop_weapon"],
      keys={"Mouse0": 9091, "Mouse1": 9081, "LeftShift": {"skill": 9083, "fallback": "vanilla"}, "E": 9082},
      show={"enter": [{"do": "weapon_down", "time": 0.15}], "exit": [{"do": "weapon_up", "time": 0.25}]},
      crosshair={"default": {"style": "ring", "skill": 9091, "segments": "charges"},     # 形态准星：常驻按充能格数分段的圆环
                 "while": {"9082:aim": {"style": "value", "value": "slam_mult", "scale": 100, "ticks": 5,    # 按住砸地瞄准：倍率数字 + 对称箭头，
                                        "until": "land"},                                                  # 松手后定格显示这一次的倍率直到落地
                           "9081:charge": {"style": "progress"}}})                                         # 按住崩拳蓄力：进度环，蓄满闪一下
class FistStance:
    pass

@resource(id="rage", max=100, gain={"damage": 0.002, "kill": 3.0}, only_in_mode="fist", name={"SimpleCN": "拳意"})
class Rage:
    pass
```

- 形态内按键可占原版键 `Mouse0 / Mouse1 / E / Q / LeftShift / F / R`；`fallback="vanilla"` 技能不可用时交还原版，`"swallow"` 吃掉。退出键 F 遇到可交互对象时照常交互。
- 挂上：`@hero(modes=["fist"], keys={"E": 9090, "Q": None})`（形态外的按键覆盖，`None` = 只吃掉原版键）。死亡 / 换关自动退出形态。
- **常驻形态**（加载器 0.6.0 起）：`@hero(modes=["fist"], default_mode="fist")`——进场 / 复活后自动进入，死亡 / 离场时退出后自动重进。这时 `@mode` 可以不写 `enter`
  （没有切换技能，不能写 `exit_key`，只能作挂它的英雄的 `default_mode`；写错构建期报错），按键全放在形态的 `keys` 里，`show` 只写 `enter`（收枪、举起技能手）。
  示例 `example_brawler` 就是这样；未实机验证的部分与日志判据（`GFDIAG mode default …`）见 [skill_from_scratch.md](../../docs/skill_from_scratch.md)「缺省形态」。
- 形态准星：只写一个 `crosshair={"style": "ring", …}` 也行（旧写法）。常驻的样式有两种：`ring`（充能分段圆环）与 **`pips`**（中心小圆点 + 正下方一条细横杠，
  横杠中间并排 N 段斜切的充能段，每段 = 一格充能）：
  ```python
  crosshair={"default": {"style": "pips", "skill": 9091, "segments": "charges",
                         "dot": {"size": 6, "outline": 1.0, "color": "#3CD2FF"},                        # 中心点
                         "bar": {"length": 256, "thickness": 2.0, "offset": 70, "end_dots": 5},          # 横杠（1080 画布单位）
                         "pips": {"shape": "chevron", "width": 26, "height": 10, "spacing": 4, "arc": 5,  # 每段：chevron / slant / rect；中间拱起 arc
                                  "glow": 0.6, "lit": "#3CD2FF", "dim": "#3CD2FF33", "recharge": "#3CD2FFA0"},
                         "empty": "flash"},                                                               # 空仓按键：整条闪红
             "while": {...}}                                                                              # 倍率 / 蓄力进度照旧叠在上面
  ```
  亮段 = 可用的整发；开一枪最右边的亮段收缩着暗掉；恢复进度只画在下一段（从左往右填）；充满一格闪一下；命中照旧。颜色缺省亮青蓝，`"auto"` = 原版准星颜色（不透明度沿用缺省）。
  最多 8 段；整个准星不超过屏幕较短边的 25%（21:9 等屏幕整体缩小）。参数表与范围在规格里（`skillspec.PIPS_*`），SDK / 运行时 / 加载器同一份校验；需要加载器 ≥ 0.4.0。
  `while` 的键是 `"<SID>:aim"`（有 aim 的技能按住瞄准）/ `"<SID>:charge"`（hold 技能按住蓄力），
  松开 / 取消即回到 `default`；`value` 读这个技能的仪表量；`base`（`dim` / `keep` / `hide`）是这期间常驻的圆环 / 充能条怎么显示；`format` 用 Python 写法（`{:.0f}`）。
  `until`：`"release"`（缺省，松开即离开）/ `"land"`（松开释放后数定格在松开那一刻——与日志 `skill gauge-predict at=release` 同一个数，到顶的颜色 / 脉动照旧——
  一直显示到这次施放的最后一个位移节点 `WinkPos / JumpAttack / JumpCrash` 结束，即落地；技能要有位移节点）/ `"end"`（显示到技能结束）。
  任何一种都在技能结束 / 打断 / 死亡时离开，全由本机技能回调决定（日志 `crosshair state keep …`、`crosshair state leave … why=land|end|halt|dead …`）。
- 读写：`gfmod.mode_of(who)`、`gfmod.resource_value(who, id)`、`gfmod.resource_add(who, id, n)`。
- 细节：skill_from_scratch.md「形态与按键覆盖」「形态准星」「资源与花费」。

## 自检与诊断

```bash
gfmod run modkit/skills/gfmod-skill/scripts/check_skill_category.py   # 职业技能集合、每个 @skill 的 category / 节点 damage；对局里打印次数 / 冷却 / 临时护盾 / 不可命中
```

日志：`GFDIAG skill …`（客户端 `register / table / bind / InitSkill / node init / node hit / finish why=`，逻辑层 `skill logic register / InitSuccess / Hit / refuse / logic-error`）。
"怎么从日志判断每一步"的表在 skill_from_scratch.md 同名一节。各技能参数的基础值 / 修正后的值：`gfmod-hero/scripts/check_awakens.py`。
示例：`modkit/examples/example_brawler/logic/brawler.py`（手炮 / 崩拳 / 砸地 / 冲天拳 / 毁天灭地 / 常驻拳法形态）。
