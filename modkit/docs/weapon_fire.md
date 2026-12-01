# 从零的武器技能与从零的武器（`@skill(kind=...)` / `@weapon(template=...)`）

示例：`modkit/examples/example_ricochet`（回弹炮、三连发射线枪）。自检脚本：`modkit/skills/gfmod-weapon/scripts/` 的 `check_weapon_fire.py`、`drop_weapon.py`（用法见 `gfmod-weapon` skill）。

## 分工：原版管输入，技能只管"一枪"

- 武器行 `ItemSkillInfo[槽].HitSkillType`（`fire` 槽的 `trigger`）选原版射击方式类（客户端 `SkillSlotBase.createAttInfo` 按字符串建 `ASSingleShoot` / `ASAutoShoot` / `ASSingleChargeShoot` / `ASContinueShoot` …）。
  它管按键、射速、点射计数、弹药检查、自动换弹、`ShootEnd`，每开一枪调一次 `SkillManager.InitSkill(技能号)`。
- 射速（已核实，IDA `ASAutoShoot$$SetMainPerformCD`）：`PerformCD = 1 / ((AttSpeed + HeatGunActSpeed + MagazinClipActSpeed) × 0.01 × AttackSpeedRatio)`，读的是武器属性 `AttSpeed`（逻辑层同步下来的物品属性），不是 `ContCD`。
  逻辑层 `CPerformComponent.GetSteadyAttCD`：连发内（`AttPerform` 的连发数 / 连发间隔）用连发间隔，否则 `100 × (10000 // (AttSpeed × 4))`。
- 技能（这里生成的节点图）只负责一次射击的弹道、命中、表现。逻辑层基类按 kind 取 `cl_perform.attack`：

| kind | 逻辑层基类（`m_PFType`） | 客户端 `attackdata.PerformType` | 能配的 trigger | 第一个节点 |
|---|---|---|---|---|
| `shoot` | `CPerform`（PF_TYPE_SHOOT：冷却 / 扣弹 / `MSG_WAR_WEAPONFIRE` 在 `UsePerform`） | PF_TYPE_SHOOT | SINGLE / AUTO / CLICKAUTO / UP_FIRE / DOWN_UP | 任意（不能用位移原语） |
| `charge` | `CChargePerform`（真正的冷却 / 扣弹在 Charge 节点结束时 `TrueUsePerform`） | PF_TYPE_CHARGE | SINGLE_CHARGE / AUTO_CHARGE | `node.Charge` |
| `continuous` | `CContinuousPerform`（持续期间按 Trigger 扣弹） | PF_TYPE_CONSHOOT | CONTINUE / AUTO_CONTINUE | `node.Beam` |

- 武器技能不能写 `key / cooldown / hold / charge_time / charges / interval / cost / aim / blocking / cancel_by / hold_move_scale / icon`（SDK 与运行时都拦）；
  不参与 `@skill` 之间的阻塞 / 打断（开枪不打断英雄技能，英雄技能也不挡开枪）；英雄的按键 / 额外技能 / 形态不能引用武器技能。
- 号段：9001–9999 的空号（与英雄的 `@skill` 共用，`gfmod build` 查游戏占用清单）。客户端行进 `attackdata`（与原版 9002 同表；英雄技能仍进 `careerpfdata`）：
  `EatBullet = m_BulletUse`（类体可写，缺省 1）、`FobidType 1001`、`CanHitFlaw 1`。逻辑层 `m_CheckForbid = FORBID_ATTACK(1001)`、`m_ForbidRule 0`。
- `trigger` 白名单：客户端认得的 17 个值（`_skillspec.TRIGGERS`；写错在原版里是"武器能拿起但开不了火"），放平台武器技能时还要与 kind 相配（`KIND_TRIGGERS`）。
  DOWN_SAVE / FLYSWORD / QTEATT / DUALBLADES / TWICE_* / AUTOFIRE / CAN_BREAK_SHOOT 带专属组件或特例，暂不开放给平台技能（原版技能仍可放）。

## 写法

```python
from gfmod import W, fx, node, skill, weapon

@skill(sid=9861, kind="shoot", name={"SimpleCN": "回弹弹"})
class RicochetShell:
    show = {"start": [{"do": "weapon_anim"},                                   # Animator_SetTrigger("Fire", 武器) + TransformAni("attack")
                      {"do": "effect", "path": "Res/Effects/Prefabs/weapon/9512/9512_MuzzleFlash", "at": "muzzle"}]}

    class Shell(node.Projectile):
        speed = W("BulletSpeed")        # 绑定武器属性
        gravity = 14.0
        bounces = 2
        visual = "gfmod:orb"

        @classmethod
        def Hit(cls, skill):
            fx.weapon_damage(skill, pct=40)

    class Blast(node.DirectPos):
        center = "prev_end"
        radius = W("Radius", default=3.0)
        explosion = True

        @classmethod
        def Hit(cls, skill):
            fx.weapon_damage(skill, pct=100, explosion=True)

@weapon(sid=1951, template="hand_cannon", name={"SimpleCN": "回弹炮"},
        fire={0: {"skill": 9861, "trigger": "TRIGGER_SINGLE"}},
        stats={"Att": 22000, "AttSpeed": 110, "BulletSpeed": 32, "Radius": 3},
        ammo={"type": "special", "clip": 6, "reload_time": 2.2})
class RicochetCannon:
    pass
```

### 伤害

`fx.weapon_damage(skill, pct=100, explosion=False)` = `cl_action.WeaponDamage(skill, {'Att': pct}, {}, sendPFMsg=explosion)`（原版 p9002 / p9205 的结算）。
武器技能的伤害要走它：武器向的铭刻 / 秘卷 / 觉醒挂在 `MSG_WAR_ATTACK` 上，暴击用 `CrazyEff`；`explosion=True` 再发 `MSG_WAR_ATTACKPF`（爆炸类铭刻）。
也可以写声明式 `damage = {"base": "att", "scale": 0.4}`（= 武器 Att 的 40%，`cls.deal(skill)` 或不写 Hit 由平台结算；来源是开火的那把），见下面的推导量。

### `W("属性", scale=1, add=0, default=None)`

节点数值参数绑定武器属性：值 = 属性 × scale + add，取不到时用 default（缺省 = 参数的缺省值），夹到参数范围，整数参数四舍六入五成双。
可绑定：`Pierce / BulletSpeed / AttDis / Radius / Trajectory / MultipleExplodeCnt`。逻辑层读 `skill.m_Cache[属性]`（施放时英雄 + 武器 + 技能的属性缓存，
与原版 `cl_action.GetWeaponAttDis` 同源），客户端读 `CArgBase.GetSkillItemAttr<float>(INFO_PROP_LIST 号)`（AttDis 用 `GetWeaponAttDis`，同原版 Cartoon900201）。
铭刻 / 秘卷改了武器属性，绑定的参数跟着变；没绑定的参数是常量。

**推导量** `W("Att")` / `W("ShotDamage")` / `W("DPS")`：一发子弹的伤害 / 一枪（Att × 弹道数）/ 每秒输出（一枪 × 每秒枪数，射速按逻辑层原版
`GetSteadyAttCDNoFire`：连发外 `100 × (10000 // (AttSpeed × 4))`、连发内 `RepeatCold`，1/100 帧）。公式在 `_skillspec.weapon_output`（两层同一份文件）。
它们是**伤害量**，只在逻辑层结算，所以只能写在节点的 `damage` 里（`damage = W("DPS", scale=0.7)` = `{"kind": "weapon", "base": "dps", "scale": 0.7}`），
不能绑到客户端也用的参数上（SDK 与运行时都拦：客户端没有同一个值）。英雄技能也能用（来源是施放那一刻手持的主武器，`@mode` 形态内也是；形态不禁切枪时切完下一发就按新的那把），
节点回调里用 `cls.weapon_value(skill, "DPS")` 读。做法、来源、回退与原版依据见 `skill_from_scratch.md` 的"按主武器的输出定量"。

**与觉醒修正同一条管线**：节点参数的"基础值" = 声明值（`charge` 的按蓄力插值，`W(...)` 的按武器属性换算），之后再乘施放者觉醒的修正
（逻辑层 `_skill.node_values_of` = `resolve_w(node_values(...))` 再 `_awaken.adjust_node`；客户端 `SkillMath.ValueMine` = `AwakenMods.Adjust(Value(...))`，
`Value` 里先算 W）。W 只能用在武器技能里（英雄技能没有"当前武器"）。

### `per_trajectory = True`

类体写它：第一个节点（kind="charge" 时是 Charge 之后的那个）按游戏的弹丸数建多条节点链，同原版 `for i in range(cl_action.GetTrajectory(skill))`：
链号 = `Init` 的 index（LoopID），节点号 `(m_SID << 8) + 序号` 两层都由游戏的 `GetCartoonIndex` 按建的次序给。后面的节点（爆炸）每条链各建一个，
`when="after_hit"` 按链计命中。弹丸数两层都调游戏自己的函数：客户端 `CArgBase.GetTrajectory = Trajectory / 100 + CacheData.ExtraTrajectory`，
逻辑层 `Trajectory // 100 + min(1, 客户端报的 ExtraTrajectory)`；平台同原版登记 `SKILLCACHE_EXTRATRAJECTORY`（两边），Trajectory 的小数部分照原版掷"额外弹丸"。
链数夹到 1–30。每条链的方向是游戏自己的扩散（`GetAimTargetPosition`）。不能与 RayCast 的 `pellets` 同用。

## 节点原语（武器技能新增 / 扩展的）

| 原语 | 两层节点 | 参数（缺省） | 说明 |
|---|---|---|---|
| `RayCast`（扩展） | RayCastCartoon | 原有 + `speed`（500 = 命中扫描）、`visual`、`trail`、`color`、`size`、`trail_time` | 武器技能里照原版 Cartoon900201：起点镜头中心、显示起点枪口、终点 `GetAimTargetPosition`；`speed < 500` 时是有飞行时间的直线弹（逻辑层 `WaitNet` 按 距离/速度 等），客户端 `CRT_EXTCHECK_NONE`。英雄技能的 RayCast 行为不变 |
| `Projectile` | ThrowByPowerCartoon | `speed 30`、`gravity 9.8`、`radius 0.2`、`bounces 0`、`bounce 0.6`、`fuse 3`、`hit_over True`、`pierce 0`、`inner_radius 0`、`target`、`carrier`、`visual`、`trail`、`color`、`size`、`trail_time` | 见下 |
| `DirectPos`（扩展） | DirectPosCartoon | `explosion False`、`multiple_explode False` | 两层同一组开关（逻辑层 `explosion=` 发爆炸消息，`multipleExplode` 吃武器的 MultipleExplodeCnt，`explosionDelay 10` 同原版） |
| `Charge` | ChargeCartoon | `interval 0.1`、`max_level 10`、`per_bullet_cost 0`、`auto_end False`、`advance_end True` | 只用于 kind="charge" 的第一个节点。原版蓄力类松开时通知它结束；逻辑层 `OnArrive` 里原版做扣弹、`TrueUsePerform`、`WeaponFire`，平台再记下比例 = 等级 / 最大等级（量化成千分比，两层同值）供后面节点的 `charge` 插值。0 级（按下立刻松开）两层都不建后面的节点（原版不射箭） |
| `Beam` | CastingRayCartoon | `distance 30`、`pierce 1`、`radius 0`、`cost_bullet True`、`target`、`visual 'gfmod:beam'`、`color`、`size` | 只用于 kind="continuous" 的第一个节点。按住期间持续命中（每次命中调 Hit），原版持续类松开写 ShootEnd 结束；`gfmod:beam` 由平台每帧从枪口画到节点终点 |

### Projectile：两层怎么做（照原版的客户端校验）

原版玩家武器的抛射弹（9505 长弓、9512 萤火）是**客户端模拟**：本机节点拿一个带 `Rigidbody + SphereCollider + GrenadeTrigger` 的预制体做物理飞行与反弹，
把 `Start / SpeedVector / Ray（命中）/ Trigger / Over` 报给逻辑层；逻辑层 `ThrowByPowerCartoon` 在客户端校验时 `Trace` 直接返回、不模拟，只按报上来的命中结算
（服务器校验的 PhysX 刚体弹 `cl_engphyobj.CreateRigidBullet` 是给服务器发起的技能用的，玩家开枪不走它）。平台照这个做，两层同号节点、同一组参数：

- **承载预制体**（`carrier`，缺省 `Res/Effects/Prefabs/weapon/9512/9512_trail`，原版"萤火"会反弹的爆炸箭）：必须是原版带刚体的弹体预制体。没有刚体时原版 `IsOverCtrl` 当帧就结束节点（日志 `fire projectile carrier … rigidbody=NO`）。
  设计稿 E4 建议的 `9205_trail` 不行：9205 烈焰弹丸是慢速 RayCast，它的弹体没有物理组件（源码为准）。
- **外观**（`visual`）：`''` = 承载预制体自己的样子；`gfmod:orb`（程序光球 + 拖尾）/ `Res/…`（另一个原版预制体）/ `mod:<包>.bundle#<资源>` 时挂到承载预制体下、关掉承载预制体的渲染器，节点结束时还原并摘下（预制体回游戏的对象池）。
- **重力**：`GrenadeTrigger` 每个物理帧 `AddForce(upForce, ForceMode.Acceleration)`，叠在刚体自己的重力上（原版箭的 upForce 是正数 = 减小重力）。
  客户端换算 `upForce.y = (刚体受重力 ? -Physics.gravity.y : 0) - gravity`，所以 `gravity` 就是作者要的净下落加速度；逻辑层只记下 `(0, 18 - gravity, 0)`（客户端校验时不用；18 = 逻辑层场景重力 `cl_only.GAME_GRAVITY = -18`，怪物技能的服务器刚体弹按它飞）。
- **引信 / 寿命**：`fuse` 秒 → `delayTrigger = fuse × 100`（两层同单位：客户端 `m_waitTime = Time.time + delay × 0.01`，逻辑层 `Time2Frame(delay) = delay // 4` 帧）；到点 Trigger 并结束。
- **反弹次数**：`bounces = 0` → `hitStaticOver = True`（原版：第一次碰到景物就结束）；`-1` → 一直弹到引信；`N > 0` → 平台每帧看刚体速度，两帧之间方向突变超过 25°（速度都 > 2 米/秒）算一次碰撞，
  第 N+1 次时把 `m_waitTime` 改成 0（原版下一帧按"引信到点"Trigger + Over）。反弹系数 `bounce` 原样给游戏（水平 = 竖直）。
- **结束后的爆炸**：下一个节点 `DirectPos(center="prev_end")` 在弹体结束时建，中心 = 客户端节点的终点（`GetFinal`），逻辑层用客户端报的 Start / End。

## 表现

- `weapon_anim`：`{"do": "weapon_anim", "trigger": "Fire", "clip": "attack"}` = 原版武器 CAction 里的 `Animator_SetTrigger(skill, trigger, TARGET_TYPE.Weapon)` 与 `TransformAni(skill, clip)`（空串跳过那一句）。
- `effect` / `sound` 的 `at="muzzle"`：挂在 `CArgBase.CrtArgMuzzleTransform(skill, "muzzle")` 下（特效用 `EffectInstantiateNew`，同原版枪口火光的参数）。
- `sound` 的 `path` 可以是 mod 自带的 `mod:<相对路径>.wav`（加载器 0.8.0）：武器技能缺省 `bus="weapon"`（游戏的 `Wpn_2D` / `Wpn_3D` 混音分组，跟"音效"音量滑条），`at="muzzle"` 时放在枪口当时的位置（不挂在枪口上随枪移动）；`for` 缺省 `all` → 3D，写 `for="self"` 的枪口声是 2D。参数、上限与日志见 `skill_from_scratch.md`「mod 自带的声音」。
  示例：`example_ricochet` 的光球射线（9863）在原版开火声上叠一声程序合成的"嗞"（`sounds/orb_zap.wav`，`tools/make_sounds.py` 生成）。
- `effect` 的 `path` 可以是 `mod:<相对路径>.bundle#<资源名>`（mod 自带的资源包，Unity 2018.4 / Windows，材质着色器换成游戏里同名的）；`gfmod build` 检查包在 mod 目录里并带进产物。
- `for`（`effect` / `sound` / `weapon_anim`）：`self` / `all` / `others`。不写时武器技能按 `all`（队友客户端也播枪口火光、爆炸、声音），英雄技能按 `self`（与以前相同）；其它步骤始终只在施放者自己的客户端。
- 开火声：射击方式类开枪时按武器行的 `WeaponMusic.WeaponFireSound` 播，template 武器沿用模板的。
- 命中特效：`@weapon(effects=原版武器号)`，缺省照抄模板的。加载器给 mod 武器在 `commoneffectdata`（按 AttID 查）与投掷物命中表 `ThrowHitData`（按 AttID → 元素查）里补**自己号的行**，内容照抄借用的那把、`AttID` 写成自己的号（`HitEffectTables.cs`），不在查表时把自己的号换成别人的。

## `@weapon(template=...)`

新武器只有这一种写法：从零生成，原版武器只当外形 / 动作 / 准星 / 开镜 / 开火声的模板，武器自己的号进各表（不借模板的号）。

| | `template=` |
|---|---|
| 逻辑层类 | 直接继承 `weapondata.CWeaponData`（模板类的特殊机制不带过来）；`m_ItemAttr` = 平台缺省 + `stats`（必填 Att / AttSpeed，**不取模板的数值**）；`Bullet` 由 `ammo` 生成（不写沿用模板的弹匣与换弹）；`Perform.AttPerform` 由 `fire` 生成 `(技能, 连发数, ContCD × 25, 0)`；`Hold` / `Snipe` 组件、外形、类别、`m_ClassifyTag` 取模板；`m_CBFuncAction = {}`、`m_ElementType = DAM_TYPE_NORMAL`（类体可覆盖，`m_Type` 除外） |
| 客户端行 | 克隆模板行、行号写成自己的，`ItemSkillInfo` 整个按 `fire` 重写（只留声明的槽，每槽 HitSkill / HitSkillType / ContMaxCnt / ContCD / TriggerName），`BulletInfo[0]`、`BulletFlyInfo[0]` 换成声明的值 |
| 槽 | `fire={槽: {"skill", "trigger", "burst", "burst_interval", "name"}}`（trigger 必填） |

**克隆写法已删除**：`@weapon(base=…)`（复制一把原版武器换号、类体与 base 递归合并、`skills=` 改槽）删掉了，不迁移。
写了 `base=` 构建报错（`weapon 的 base=（复制一把原版武器换号的写法）已删除：新武器从零写——@weapon(sid, template=…, name=…, fire=…, stats=…)，初始武器位再写 fundamental=True，见 modkit/docs/weapon_fire.md`），
运行时 `gfmod.weapon(..., base=…)` 抛 `ValueError`（`weapon …: base= (a copy of a game weapon under a new sid) has been removed; build the weapon from scratch with @weapon(sid, template=…) …`），
旧产物里没有 `template` 的武器行加载器整套不启用。改原版武器本身仍用 `@patch_weapon`（不新增号）。

**组件表**（实机第一轮订正）：物品按 `m_ComponentAttr` 的字典次序逐个建组件（`baseitem._InitComponent`），铭刻组件构造时
`ResetInscription -> GetAllInscription -> GetDisableInscription` 要 `GetComponent('Hold').IsHold()`，Hold 必须排在 Inscription 前面。
template 武器按原版 115 把武器的次序生成六件：`Enhance, Bullet, Perform, Hold, Snipe, Inscription`（Enhance / Hold / Snipe 取模板的，模板没有就用 1002 的缺省；
Spoolup 属于模板的特殊机制，不带）。所有 mod 武器登记前做组件表自检（`_apply.check_components`：必需件齐全、构造期依赖排在前面），
不过就整轮回滚、mod 不生效，不让一把创建时会抛异常的武器进掉落池（武器箱 `CreateEquip` 抛异常会让整个武器箱小游戏初始化失败）。

**掉落池**：`drop=`。缺省不进；声明 `drop=True` 才进 `g_WeaponPut / g_WeaponInternalPut`
（武器箱、商店、按类型掉落都从它取，图鉴 Illus 的武器集合也与它取交集）。不进池的武器仍登记物品路径、类型与解锁，能用 `drop_weapon.py` 拿到。

类型名：`rifle 1002 / shotgun 1201 / hand_cannon 1205 / grenade_launcher 1404 / beam 1402 / bow 1505 / charge_cannon 1406`，也可直接写原版武器号。
`ammo={"type": "standard|large|special", "clip": 弹匣, "reload_time": 秒}`（换弹技能用原版通用的 1003 / 1004）。做成基础武器（初始武器位）写 `fundamental=True`，带铭刻再写 `inscribable=True` / `start_inscriptions=`（见 `weapon_tables.md`「基础武器」）。template 武器暂不支持 `aim`（开镜沿用模板）、`ShowInfo`（武器详情页的数值文字沿用模板的）。

## 诊断（日志关键字 `GFDIAG fire`，另有原来的 `GFDIAG skill`）

| 日志 | 含义 |
|---|---|
| `fire action sid= kind= ctrl= act=` | 客户端收到原版射击方式类的 InitSkill（每枪一条；没有这条 = 射击方式类没建出来或没调到：先查 trigger、武器行） |
| `fire fan sid= trajectory= chains=` | per_trajectory 分了几条链（两层各一条：客户端 / `logic fan`） |
| `fire node init sid= node= chain= kind= casting=` | 建节点 |
| `fire ray … speed= visual= end=` | 武器模式的 RayCast |
| `fire projectile carrier … rigidbody= useGravity= sceneG= upForce= visual=` | 抛射弹的承载预制体与重力换算 |
| `fire projectile bounce n=` / `detonate reason=bounces` / `end reason=hit|bounces|fuse-or-static` | 反弹计数与结束原因 |
| `fire charge start / end level= ratio=` / `fire charge-zero` | 蓄力 |
| `fire beam start / end` | 持续光束 |
| `fire blast … explosion=` | 爆炸节点 |
| `fire muzzle effect … muzzle= object=` / `fire weapon_anim` | 枪口表现 |
| `fire template-row weapon= template= slots=` | 客户端 template 武器行 |
| `fire cache-index register` | EXTRATRAJECTORY 登记 |
| `fire attr-error` | W 读武器属性失败（这时用 default） |
| 逻辑层 `fire logic action` / `logic fan` / `logic charge level=` / `logic template-weapon` | 逻辑层同名事件 |

## 没做的 / 限制

- 服务器发起的武器技能（被动触发）：武器技能的 `InitTraceServer` 分支没有生成（玩家开枪都是客户端校验）。怪物施放的 Projectile / RayCast 见 `skill_from_scratch.md`「怪物技能」。
- 原语：追踪（Trace）、分裂（SplitArrow）、近战挥砍（MeleeWeapon）、闪电链未做。
- mod 弹体资源包对 CBullet 的结构要求未实机验证（程序光球与原版预制体是首选）；mod 自带的声音只收 WAV（`mod:<相对路径>.wav`），资源包里的声音（`mod:<包>.bundle#…`）与自带 Wwise bank 未做（`research/custom_audio.md` 第 2、4 阶段）；只离线通过、未实机。
- 子弹改造规则（bulletchange）、按原版技能号改参数的专属铭刻对 mod 技能无效（本来就只对那把枪）。
