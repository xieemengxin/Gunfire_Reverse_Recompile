# 从零实现主动技能（`@skill`）

新技能不以任何原版技能为底，走**混合路线**：

- 表现（武器收放、镜头、震屏、自身起跳）由 mod 自己驱动。
- "检测并上报"和"需要逻辑层登记的位移"交给引擎通用的节点原语（`WinkPos` 冲刺、`DirectPos` 范围检测、`Timer` 计时）。这些原语全英雄共用，例如 1310 冲刺用的就是 `WinkPos`，不属于哪个英雄的专属机制。
- 技能类型是**非生涯类型** `PF_TYPE_COMMON`，客户端不会为它建任何原版输入对象。按键与技能栏由加载器负责。
- 两层的节点图都由**同一份声明**生成：SDK 静态提取客户端那一半写进 `client.json` 的 `"skills"`，运行时用同一个类生成逻辑层模块。

示例：`examples/example_brawler/`。它包含英雄"拳师"（SID 540，从零的英雄：自己的 Career / 模型号、自带技能手与身体，见 `hero_from_scratch.md`）、拳法形态与六个技能（手炮、崩拳、砸地、冲天拳、毁天灭地、形态切换），技能手动作由 `hand_anim` 驱动。

调研全文（地址、反编译依据）在 `dev/build/research_skill/REPORT.md`，该目录不进版本库。

## 声明

```python
import cl_action
from gfmod import fx, hero, node, skill

@skill(sid=9081, key="Z", cooldown=6.0, hold=True, charge_time=1.0,        # hold：按住蓄力、松开释放；charge_time 秒蓄满
       name={"SimpleCN": "崩拳"}, desc={"SimpleCN": "…"}, icon=None)        # icon：mod 目录里的 PNG（可选）
class CollapsingFist:
    m_BaseAttrData = {"Att": 60000}           # 逻辑层 CPerform 属性，与缺省值合并（ColdTime 由 cooldown 换算，这里写了就覆盖）
    show = {"start": [{"do": "weapon_down"}, {"do": "fov", "delta": 10}],   # 技能级表现：start / end（另有 hold / halt / cancel，见「表现步骤」）
            "end": [{"do": "weapon_up", "time": 0.2}]}

    class Dash(node.WinkPos):                 # 节点：种类来自原语，类属性是两层共用的参数
        radius = 1.4
        target = "enemy"
        charge = {"distance": [4.0, 12.0], "speed": [22, 32]}   # 按蓄力比例在区间内插值（客户端算好后随节点数据上报）
        show = {"hit": [{"do": "camera_shake", "time": 0.15}]}  # 节点级表现：start / hit / end

        @classmethod
        def Hit(cls, skill):                  # 逻辑层回调，用 cl_action 自由写
            k = cls.charge(skill)             # 0..1；cls.param(skill, "distance") 取插值后的参数
            cl_action.PerformDamage(skill, {"Att": int(skill.m_Cache["Att"] * (0.6 + 0.8 * k))})

@hero(sid=540, name="拳师", model="assets/pugilist", slots={"Career": 9090, "Throw": 9084}, extra_skills=[9081, {"skill": 9082, "key": "X"}])
class Pugilist:
    pass
```

### 规则

- **SID**：取 9001–9999 的空号，不能与游戏或别的 `@skill` 重号。SDK、运行时（`check_free`）、加载器三处都会检查。
- **不克隆原版技能**：以原版技能为底、换号克隆的 `@attack` 已删除（派生技能在客户端借原版技能的委托、`attackdata / careerpfdata / skillinfo` 行与输入类）。写 `@attack` 构建报错（`@attack（以原版技能为底、换号克隆的派生技能）已删除：技能用 @skill 从零写……`），运行时 `gfmod.attack(...)` 抛 `ValueError`，旧产物里的 `"attacks"` 项加载器整套不启用；`gfmod.node(cls, 节点号)` 随之删除。
- **按键**：Unity `KeyCode` 名，不能用 `W A S D E Q R F`（移动 / 主副技能 / 换弹 / 交互）。`F` 是交互键，所以示例里的崩拳用 Z。
- **节点**：内部类必须继承 `node.WinkPos` / `node.DirectPos` / `node.Timer`，按**声明顺序**编号为 0、1、2……
  - 节点依次运行：上一个结束时建下一个，两层用同一条规则。
  - 第 i 个节点的 `m_SID = i`，序号为 0，节点号是 `i << 8`。
  - 最多 16 个节点。`node.JumpCrash` / `node.JumpAttack` 是预留的槽位，声明会报"预留"。
- **回调**：
  - 节点类里可写 `Hit` / `End` / `Trigger` / `Active`，都是 `classmethod (cls, skill)`。
  - 技能类里可写 `Start` / `End` / `Halt`。
  - 回调抛的异常会记日志（`GFDIAG skill logic-error`），不会传给游戏。
  - 节点类里的其它方法原样保留，可当辅助函数用。
- **不能在类体里设的属性**：`m_SID`、`m_PFType`、`m_ActionInfo`、`m_HaltActionInfo`、`m_EndActionInfo`、`m_ExtPerform`、`m_Name`。
- **逻辑层缺省值**（可在类体覆盖）：
  - `m_ForbidRule = 1044`，技能期间的禁止规则，同 1310 冲刺。冲天拳要起跳，所以写了 0。
  - `m_CheckForbid = 1013`（`FORBID_USECAREERPF`）：眩晕、沉默时不能放。
  - `m_ExtSynAttr` 追加 `ColdTime / MaxCover`：非生涯类型默认只同步 `SID / Enable`。
- **蓄力**：`charge` 只能写可插值的参数（见下表），而且需要 `hold=True`。同一个参数不能同时写成类属性又写进 `charge`。
- **`extra_skills`**：
  - 只接受 `@skill`。写法可以是 SID、`{"skill": SID}` 或 `{"skill": SID, "key": 键}`。
  - 键缺省取 `@skill` 的 key，写了就是这个英雄单独改键。
  - 引用原版技能会报错，原因见下文"已修的隐患"。

### 节点原语与参数

| 原语 | 参数（缺省值；带 \* 的可随蓄力插值） | 逻辑层 `EnableShow`（客户端数据驱动） | 客户端 `EnableCtrl`（本机施放） |
|---|---|---|---|
| `WinkPos` 冲刺 | `distance`\*（必填，0.5–30 米）、`speed`\*（20）、`radius`\*（1.2）、`shape`（`sphere` / `line`）、`target`（`enemy` / `all`）、`stop_on_hit`（False：True 时撞到第一个敌人就停在它面前）、`up_speed`（0）、`acceleration`（1）、`decrease`（2） | `(0, speed, [radius], [], dashshape, acceleration, decrease, targettype, hitOver, False, upSpeed)`：读客户端的 `End`，登记冲刺校验 `DashCtrlCheck`，沿路径的 `Ray` 每个受击者调一次 `Hit` | `(skill, 自身 + 准星水平方向 × distance, 0, speed, [radius], [], shape, acc, dec, target, hitOver, False, upSpeed, False, 0)` |
| `DirectPos` 球形检测 | `radius`\*（3）、`center`（`self` / `front`）、`offset`\*（0，`front` 时在准星水平方向前方多远）、`target`、`pierce_static`（False） | `([radius], attshape=SPHERE, targettype, pierceStatic, explosion=False, multipleExplode=False)`：读 `Start / End / Ray` | `(skill, 球心, 球心 + 方向, [radius], SPHERE, target, pierce, False, EXT_NONE, False, 0)`，当场检测、当场结束 |
| `Timer` 计时 | `time`（必填，秒）、`times`（1）、`hover`（False）、`mark`（0）、`mark_range`（30）、`mark_line`（True，可选：不写不进产物）、`confirm`（`none`） | `(time × 100, times)`，不等客户端数据；客户端报 `Over` 时提前结束（`TimerCartoon.IsOver` 认客户端的 `Over`） | `(skill, time × 100, times)`；`hover`：节点期间本机重力置 0，每帧把速度设成缓慢下沉 0.6 米/秒（结束还原 `ReturnCurrentGravity()` 读到的值；下沉是保活，见下）；`mark`：落点圈（落点指示器的圆形，见下）；`confirm`：`SetEnableManualEnd()` + `ShootEnd = false`，按下确认键时 `ShootEnd = true`，`IsOverCtrl` 随即报 `Over` |
| `JumpAttack` 三维冲刺 | `toward`（`aim` / `up` / `down` / `mark`）、`lift`（0：在地面上起冲时方向 = 水平朝目标 + 向上 × lift，人在空中不加）、`speed`\*（30）、`time`\*（0.5 秒；朝 `mark` 且不加 lift 时到点即停：距离 / 速度 + 0.06 秒）、`radius`（0.6）、`stop_on_hit`（True） | `(0, 0, time × 100, 最短时长, speed, 1)`：读客户端的 `Direction`，登记冲刺检查（finalSpeed 非零 → 不限时长）；客户端报 `End` 后 `Final = End` | `(skill, 方向, 0, 0, time × 100, 最短时长, speed, 1, radius, stop_on_hit, 0.9, 1.4, False)`：不受重力；碰到敌人 / 地形（stop_on_hit）且过了最短时长（0.05 秒；不停时 = 总时长）或到时间结束。原版 1341 天袭冲锋同一个节点 |
| `RayCast` 瞬发射线 | `distance`\*（60 米）、`radius`（0）、`pierce`（1：能命中几个目标；两层在它用完时停——客户端 `UpdateCheckRay` 里 `m_pierce == 0` 直接跳出命中循环，逻辑层 `HitTargetClient` 要求 `Pierce > 0` 才处理 `Ray`，所以 0 = 永远打不中，实机出过）、`target` | `(pierce, distance, 500, targettype=, effect=0, radius=, flyover=0, passid=0)`：读客户端的 `Start / End / Ray`；命中敌人调 `Hit`，打到地形是 `HitStatic` | `(skill, 镜头中心, 镜头中心, 准星点, pierce, distance, 500, target, null, 0, null, 0, radius, 0, 0, CRT_EXTCHECK_ONE_DISTANCE)`：命中扫描，第一帧打完（原版 1331 是同一个节点但用飞行速度） |

| `JumpCrash` 起跳下砸 | `up_speed`\*（9）、`h_speed`\*（10）、`down_speed`（12）、`aim`（False） | `(h_speed, up_speed, down_speed)`：只记速度并登记冲刺检查（`UpSpeed` 非零 → 不限冲刺时长）；客户端过最高点报 `Trigger`、落地报 `Over` | `(skill, h_speed, up_speed, down_speed)` → `CharacterMotionManager.JumpCrashState`：沿英雄朝向抛物线起跳，过最高点加 `down_speed` 下落，落地结束。`aim=True` 时按准星落点（`GetGroundPos(GetSceneCenterPosition)`）与本机重力估算飞行时间，水平速度 = 水平距离 / 飞行时间（不超过 `h_speed`） |

**落点指示器**（通用，只在施放者自己的客户端）：两种来源共用一套（加载器 `AimIndicator`）。
- 技能的 `aim`：`@skill(aim={"max_range": 15, "shape": "sector" | "circle", "radius": 5, "angle": 140, "tap": 0.5, "tap_time": 0.2})`。有它时按住键瞄准（不论 `hold`），地面显示范围、跟准星，人物照常移动；松开释放。按住不到 `tap_time` 秒 = 轻点：落点取准星水平方向 `max_range × tap` 处。
- Timer 的 `mark > 0`（悬停选点）：节点期间显示圆形，节点结束时定下。
- **指向线**：缺省在落点区域之外再画一条从自己指向落点的线。`aim={"line": False}` / Timer 的 `mark_line = False` 只画落点区域（示例砸地、毁天灭地都关了）。
  `mark_line` 是可选的节点参数（`_skillspec.OPTIONAL_NODE_PARAMS`）：不写就不进 client.json，已有 mod 的产物不变，加载器按"没写 = 画"处理（`SkillMath.MarkLine`）。
  日志 `skill aim preview … line=False` / `skill aim mark … line=False`。（同时修了一个旧问题：落点圈沿用上一次技能瞄准的 cone 形状——先放过砸地，毁天灭地的落点圈会被画成扇形；现在 `BeginMark` 先复位形状。）
- 落点：镜头中心射线打地面（`Physics.Raycast`，掩码同游戏的落地检测 `0xC1000001`），离自己水平超过最远距离时拉回，指向天空时取准星水平方向最远处，再从上方向下打一条射线贴地。
- 画法：圆形用原版落点预制体 `Res/Effects/Prefabs/common/landing_point`（`ObjectPoolManager.CreatePersistGameObject`，按 2 × 半径缩放，蓝色地面填充）；扇形 / 环扇用自己的网格画同样风格的蓝色半透明填充，形状与命中区域一致；再用 LineRenderer 画精确的边界（圆或朝向扇形）与从自己指向落点的线（`line` 为 False 时不画；着色器 `Sprites/Default`，退到 `UI/Default` / `Unlit/Color`）。取不到预制体时只有线。
- 落点交给 `SkillRun.MarkPoint`，`JumpAttack(toward="mark")` 朝它冲刺（三层都校验：技能有 `aim`，或前面有 `mark > 0` 的 Timer）。`DirectPos(facing="dash")` 朝本次最近一次 JumpAttack 的水平方向（冲击扇形、击退都沿它）。

`WinkPos` 另有 `pitch`（False）：人在空中时沿准星方向（含俯仰）冲刺（示例崩拳：冲天拳挑起敌人后在空中接崩拳）。
`JumpAttack` 在地面上朝上冲时 `needJump=true`（先起跳离开地面）：`needJump=false` 时贴地的角色控制器不升空（实机出过：终结技只有动画没升空）。
Timer 另有 `progress`（屏幕中下方倒计时条）、`view`（`normal` / `topdown`：俯视——主相机渲染前（`Camera.onPreCull`）挪到落点正上方偏后看向落点，渲染后（`onPostRender`）还原，游戏自己的第一人称镜头与准星射线不受影响）、`view_key`（节点期间切换俯视 / 第一人称，这一下不交给原版）、`view_height`（16 米）。
悬停（`hover`）的保活改为绕极小的圈：半径 = `HeroMoveNet.minMoveDis` × 0.6、周期 0.5 秒，一周回到原处，看上去不动，但每半圈位移就超过阈值、客户端发一包。日志 `skill hover keepalive minMoveDis=… orbit-radius=…`。施放结束时 `skill finish … rise=<施放期间最高点比起点高多少>`。

**砸地的实现**（示例 9082）：`JumpAttack(toward="mark", lift=1.3, time=0.15, stop_on_hit=False)` 短促弧线起跳 → `JumpAttack(toward="mark", speed=32, time≤0.6)` 直扑落点（到点即停，碰到地面 / 敌人即停）→ `DirectPos(shape="sector", center="self", facing="dash")` 落地瞬间扇形冲击 → `fx.launch(height=1.2, time=0.5)` 原地短暂挑起（不做水平位移）→ `fx.stun` 落地后眩晕（缺省等浮空结束）。全程是受控突进（不受重力）。
逻辑层位移校验的依据（`cl_movectrl/clientctrl.py` 的 `CDashStatus`）：冲刺包要求这次施放的 `ActNum` 已登记冲刺检查（JumpAttack 的 `InitTraceClient` 里 `AddDashCtrlCheck`，否则 `no dash data` 拉回）；`UpSpeed`（= finalSpeed，我们固定 1）非零时不查冲刺时长（否则 `dashtime`）；每段位移 `MoveTo` 到客户端位置、偏差超过容差才 `endfail`；**不查速度**。
`crt_jumpattack.HitTargetClient` 里的 `cartooncheck.CheckDataWinkPos` 只过滤 `Ray` 里的受击者（离英雄太远的命中丢掉），不会 Halt 技能。冲刺状态提前退出而节点还没 Over 时 `ExitDashCheck` 会 `Halt('ServerStop')`。
两段 JumpAttack 共用这次施放的 `ActNum`：后一段的检查进 `m_DashCache`，下一个冲刺包取出替换，状态不中断时不会触发 `ExitDashCheck`。

**悬停保活**：逻辑层对"不在地面、且约 15 帧（0.6 秒）+ RTT 没收到客户端移动包"的玩家 `Stop('noclient')` 拉回（`UpdateCtrlFrame`）；客户端 `HeroMoveNet.AddSendBuffer` 只在位移超过 `minMoveDis` 或状态变化时才记一包，静止悬停会断包。所以悬停时每帧保持 0.6 米/秒的缓慢下沉。

**确认键与 `ShootEnd`**：写技能对象 `ShootEnd` 的只有武器射击方式（`AS*` 的松开 / 结束连射，作用于武器自己的技能）、`CSkillBase.SkillHalt`、`ChargeCartoon.OnEndFire`、个别原版 Cartoon（`SetSkillShootEnd`）和 `SkillManager.EndContinueSkill`（把攻击者所有技能置真，唯一调用者是 `HeroCtrlMgr.FenshenContinueEnd`，某英雄的分身）。mod 技能上只有我们自己写，悬停提前结束的风险已排除。
确认键（`confirm`）按下的那一下不交给原版、也不触发这个键上绑的技能（终结技悬停时左键是确认，不是手炮）。

落地冲击接一个 `DirectPos(center="self")`：它在 JumpCrash 结束（落地）时才建，此刻自己的位置就是落点（原版 1332 同样在落地后取自身位置建范围检测）。

射线的终点客户端自己再算一遍（`Physics.Raycast`，掩码同游戏射线 `0xC0111811`：场景 + 怪物）：命中就是命中点，都没命中是最远射程处，记进 `NodeEnds`，`DirectPos(center="prev_end")` 与 `at="end"` 的表现用它（游戏的 `GetEndPositionInCrt` 在节点结束后读的 `m_final` 不可靠）。日志 `kind=RayCast … start= dir= hit=<碰撞体(层)> end=`、`skill node prev_end … ours= game=`。

`DirectPos` 另有：`shape`（`sphere` / `sector` / `arc` / `cone`，扇形两层的参数都是 `[半径, 高度, 全角]`，方向是准星水平方向；`arc` = 环扇（宽口 U）：按外半径的扇形检测，逻辑层把离中心比 `inner` 近的受击者筛掉，日志 `logic Hit-skip … reason=inside-inner`；`cone` = 从中心向前铺开的扇形（长度 `radius`、全角 `angle`）加中心 `near` 米的近身圈（脚下、身后、两侧这么近的都算）：两层按球（半径 = 长度）检测，逻辑层按 `_skillspec.cone_contains` 筛，日志 `reason=outside-cone`）、`inner`（0）、`near`（1.5）、`angle`\*（90 度）、`height`（2 米）；
`center` 多一个 `prev_end`：上一个节点的终点（客户端 `CArgBase.GetEndPositionInCrt(skill, 上一个节点的 m_SID)`：射线是命中点、没打中是最远处；冲刺是终点），逻辑层按客户端报的 `Start` 走，不用自己算。

**命中按什么结算**（`WinkPos` / `DirectPos` / `RayCast` / `Projectile` / `Beam` 的 `damage`，缺省 `skill`）：节点回调里写 `cls.deal(skill, 伤害)`（游戏内部数，与 `PerformDamage` 的 `Att` 同单位），平台按节点声明结算
（伤害数也交给平台、按主武器的输出算的写法见下面"按主武器的输出定量"）——
- `damage="skill"`：`cl_action.PerformDamage`——技能伤害（`ReceivePerform`，`DAM_TYPE_PERFORM`，发 `MSG_WAR_PERFORM`：吃"技能伤害"类秘卷）。
- `damage="weapon"`：`cl_action.WeaponDamage`——武器伤害（`ReceiveAttack`，`DAM_TYPE_WEAPON`，先发 `MSG_WAR_MAIN_ATTACK` / `MSG_WAR_ATTACK` / `MSG_WAR_ATTACKED`：武器向的铭刻 / 秘卷 / 天赋、幸运一击都认它）。
  做法同原版霰弹 `attack/p9516.py` 与"爆破子弹" `commonative/p1668.py`：这一击的 Att 换进 `m_Cache['Att']` 后 `WeaponDamage(skill, {'Att': 100})`（PF 增益照原版加在这 100% 上），完了换回；
  霰弹同一轮里第一发之后带 `SubTrajectory=1`（`MSG_WAR_MAIN_ATTACK` 每轮一次）；技能类加 `m_UseCurWeapon = 1`（技能缓存合并当前武器的 CrazyEff / LuckyHit / DebuffProb 与事件，Att 仍是技能自己的；
  元素例外：技能基类 `commonative.CPerform` 的 `m_ElementType = DAM_TYPE_NORMAL`（2048，非 0），它的 AttrCache 把 `ElementType` 写成普通伤害、盖掉合并进来的武器元素——原版 p1668 写 `m_ElementType = 0` 才保住；字符串写法维持这个行为）；
  `m_Update['CurHitArea']` / `m_Cache['CrazyEff']` 没有时兜底（WeaponDamage 直接下标取：未标记部位、20000）。
  **秘境门**（隐藏门，`buildconfig/c1010.py` 等，HP 1）：门的被动 `passive/p4035.py` 在受击前把这一击的伤害系数置 -10000，除非这次施放的 `m_Collect['CanBreakHideBuild'] > 0`；
  这个标记由英雄的被动 6507（觉醒"寻踪探秘" `sublime/s6555.py`）在 `MSG_WAR_ATTACK`（子消息 BUILD）时写上（`rewardpf/p6507.py:18-30`）——只有走 `ReceiveAttack` 的武器伤害能触发，技能伤害（`ReceivePerform`）不发这条消息。
  所以手炮按武器伤害结算后与原版武器一样：**有"寻踪探秘"时一发打碎，没有时打不碎**（原版的提示"似乎需要特殊的天赋"）。

**按主武器的输出定量**（声明式 `damage`，运行时 `_wdamage.py`、规格 `_skillspec` 文件末）：伤害数不由作者算，而是"主武器的输出 × 倍数"，铭刻 / 秘卷 / 等级对武器的加成自然带进来。

```python
class Shot(node.RayCast):
    pellets = 12
    falloff = 0.3
    damage = {"kind": "weapon", "base": "dps", "scale": 0.7, "fallback": 3.0}   # 或简写 damage = W("DPS", scale=0.7)（fallback 取 1）

    @classmethod
    def Hit(cls, skill):
        cls.deal(skill)            # 或 cls.deal(skill, 倍率)；不写 Hit 时平台每次命中自动 deal
```

- `kind`：`weapon`（缺省，`WeaponDamage` 武器伤害）/ `skill`（`PerformDamage` 技能伤害）——怎么结算，与字符串写法同义。
- `base`：底数。`att` = 武器一发子弹的伤害（物品属性 `Att`：等级成长 + 铭刻 / 秘卷改的属性；原版 `WeaponDamage {'Att': 100}` 的底数，`cl_formula.py:126-141, 144`）；
  `shot` = `W("ShotDamage")` = 一枪 = Att × 弹道数（`Trajectory / 100`，小数部分是"额外一发"的概率，取期望）；`dps` = `W("DPS")` = 一枪 × 每秒枪数；`skill` = 技能自己的 `Att`。
- 每秒枪数用逻辑层原版的射速（`comperform.py:158-170 GetSteadyAttCDNoFire`）：连发外每发 `100 × (10000 // (AttSpeed × 4))`（1/100 帧，25 帧 / 秒），连发内 `RepeatCold`；
  一轮 = 连发外 1 次 + (RepeatCnt − 1) 次连发内、打 RepeatCnt 发（RepeatCnt / RepeatCold 取武器 `AttPerform`，被 `QueryTmp('RepeatInfo')` 临时改过时取它）。
  例：原版 1002 铁骑（Att 12800、AttSpeed 300、三连发 200）= 8 帧 + 2 × 2 帧打 3 发 = 6.25 发 / 秒，DPS 80000；1201 双菱裂（6500 × 9 颗、AttSpeed 210）= 11 帧一发，DPS ≈ 132955。
  客户端的射速公式（`ASAutoShoot.SetMainPerformCD`：`1 / ((AttSpeed + HeatGunActSpeed + MagazinClipActSpeed) × 0.01 × AttackSpeedRatio)`）多出热能枪 / 弹匣机制的客户端量，不算进来——逻辑层冷却是权威。
  不算换弹、不算暴击；按"每发打 100% Att"估一枪（爆炸弹的直击 + 爆炸、蓄力、持续光束不是这个形状，DPS 只是近似）。
- 一下的伤害 = 底数 × `scale` ×（`RayCast` 霰弹）1 / **声明的** `pellets` × 距离衰减（`pellet_scale`）× 倍率；觉醒加的弹丸是额外加伤害（同原版：多出来的弹道每条打满）。
- `fallback`：没有可用的主武器时底数 = 技能自己的 `Att` × fallback（缺省 1）。不可用：没拿主武器、基础武器位（`Type() & EQUIP_TYPE_MAINWEAPON` 不全，初始 / 锻造的那把）、`Att` 或 `AttSpeed` 不大于 0。
- **哪一把**：每次施放时（`Action`，与 `CSkill.Init` 合并 `GetMyItem()` 同一帧）定下快照，取**此刻手持的主武器**（`GetCurWeapon()`），`@mode` 形态内也一样。
  形态可以不禁切枪（forbid 里不写 `switch_weapon`，示例拳师就是这样）：逻辑层的切枪（p1201 `SwitchWeaponCartoon` 到点调 `SwitchWeapon` → `CItemContainer.SetCurWeapon` 换 Hold，
  `crt_switchweapon.py:66`、`itemcon.py:583`）换掉手持武器，下一次施放就按新的那把；同一次施放的快照不变（12 颗弹丸都按施放时那把）。
  以前是"变身时那把、形态内不变"，已改掉（用户要求：以当前手持的为准）。收枪（`weapon_down`）只是客户端动作（`CActionBase.AllWeaponDown` → `HeroMotionCtrl.AllDown_MianWeapon`，不发包），逻辑层的手持武器不变。
  武器技能（`kind="shoot"` 等）取开火的那把（`m_Base['Weapon']`）。
- **形态内切枪的客户端**（形态收着枪时）：原版切枪的链路是 输入 `HeroAttackCtrl.OnSwitchWeapon` 0x1811d40b0（`CheckCanOp(1004)`）→ `TrySwitchPos` → 切枪技能 1201 发给逻辑层 →
  逻辑层换 Hold、同步 `CurWeapon` 属性 → `OC1stPlayer.PropCurWeaponChange` 0x180e24af0：更新位置 / 武器事件 / 准星 / 音效，并调 `HeroMotionCtrl.SetCurWeapon` 0x1817caca0
  （`CurQieQiangState`：放下旧枪、拔出新枪；暂停时 `HideWeaponImmedia` + `SwitchCurWeapon` 0x1817ca210）。形态收着枪时加载器**只推迟最后这一步**（`PropCurWeaponChange` 里的
  `SetCurWeapon` / `SwitchCurWeapon` 前缀返回 false，记下最后一次的武器号 / 位置 / 外形），数据、事件、准星照常更新——枪一直收着，技能手 / 拳套不受影响、不闪；
  出生 / 换关重建武器视图（`BornView` 里的 `SwitchCurWeapon`）不在 `PropCurWeaponChange` 里，不受影响。退出形态时用 `SetCurWeapon(…, forceSet: true)` 补做一次（拔出切到的那把，
  时长取形态 exit 里 `weapon_up` 的 `time`），这时不再执行 `weapon_up`；换关 / 复活（游戏重建武器视图）、离开战斗（英雄视图已拆）退出时丢掉。纯逻辑在 `SkillModel.cs` 的 `StanceSwitchState`（loader.tests 覆盖）。
  形态准星不受影响（原版新准星面板挂在 `SightCanvas` 下，被同一个 alpha 0 盖住）。切完在形态准星下方淡入淡出地显示切到的武器图标与名字（`ItemData.GetAvailableWeaponData` / `IconData`，
  同背包卡片的取法，`ItemUIFunction.SetImageSpriteByPath`），约 1.4 秒。
  **切枪不打断技能**：按住蓄力 / 瞄准（崩拳、砸地）是加载器的本地按键状态，切枪不碰它，松开照常放出（放出的那一发按切到的那把算）；
  逻辑层的切枪技能只查 `FORBID_SWITCHWEAPON`（`switchweapon.py` 的 `m_CheckForbid`），不收掉别的技能；mod 技能缺省的禁止规则 1044 只禁吃药（`cl_forbid.py:45`），
  与原版冲刺 1310 同一条规则，原版冲刺期间同样能切枪。所以选"不打断"：技能期间切枪只换下一次施放用的武器。
- **原版规则怎么认"这一下来自那把枪"**（反编译依据）：
  - 技能类的 `GetMyItem` 返回来源那把：`CSkill.Init` 用它合并缓存与事件（`cl_perform/skill.py:124-137`），理由里的 `Item` 也取它（`cl_warrior.py:225-239 AttReason`）。
    武器铭刻的监听挂在武器的 Perform 组件上（`cl_action/__init__.py:382-403 CommonListenSnapshotMsg` → `AddTransEvent`），随 `EventCache` 进技能的 `m_Event`，`MSG_WAR_ATTACK` / `MAIN_ATTACK` / `KILL` 等由 `SkillCacheEvent` 触发（`cl_msgcenter/mobject.py:581-595, 643-656`）；
    改属性的铭刻（攻击 / 射速 / 弹道 / 暴击 / 幸运一击）改的是武器属性，快照和缓存都读到。
    按武器类型 / 标签 / 弹种的条件（"使用霰弹枪时"一类，`cl_evcon/__init__.py:1206-1295 CheckEventWeaponType` 等）读缓存里合并进来的 `ItemType` / `ItemID`，也就是来源那把。
  - "来自武器"的秘卷 / 状态看 `m_Base['Weapon']`（`cl_evcon/__init__.py:322-337 CheckFromWeapon`，如"备弹之光"、"鹰眼瞄具"；`:3716-3730 CheckEventWeapon` 按武器号）：结算这一击期间平台把它设成来源武器的物品号，结算完还原。
    不整次施放都设：英雄的 `GetPerform(pfid, Weapon)` 会去武器的技能表里找（`cl_hero/__init__.py:1243-1257`），节点里按它取技能对象的地方（`cartoon/__init__.py:20` 等）会找不到。
  - 元素：结算这一击时技能缓存的 `ElementType` 还是普通伤害就换成来源武器的（`m_ElementType`），元素伤害与元素异常累积（`cl_abnormalconf.py:87`：DamType + `m_Cache['DebuffProb']`）随武器；技能自己的元素被效果改过时照原版技能的优先。
  - 武器伤害的加成（"武器伤害 +x%"一类）在 `ReceiveAttack` / `ReceiveDamage` 的伤害系数里按 `DAM_TYPE_WEAPON` 照常算，不会和底数重复。
  - 暴击：逻辑层自己打的弹丸射线没有命中部位（`CurHitArea` = 未标记），吃不到弱点倍率；幸运一击、元素、铭刻照常。
  - 射程衰减：合并进来的武器 `MaxReducePercent` / `ReduceDis` 由 `CalWeaponDamage` 按 `GetCurStackFlyCartoon()` 的 `Start → CurPos` 算（`cl_formula.py:146-156`），
    霰弹逐发结算时它读到的是游戏自己那条中心射线的命中点（每发都一样，中心射线打中 15 米外的怪时 12 发一起减）。所以霰弹每发结算期间把它置 0，逐发距离衰减只看节点的 `falloff`（字符串写法同样修正）。
- 读数：节点回调里 `cls.weapon_value(skill, "DPS")`（`Att` / `Trajectory` / `ShotDamage` / `ShotsPerSecond` / `DPS`，没有可用主武器时 `None`）。
- `W("ShotDamage")` / `W("DPS")` / `W("Att")` 只能写在 `damage` 里：伤害只在逻辑层结算；绑到客户端也用的节点参数上（射程、速度……）两层就不是同一个值，SDK 与运行时都拦。
- 日志：每次施放一条 `GFDIAG wdamage snapshot sid= weapon=<SID>/<物品号> from=current|current(mode=fist)|firing att= trajectory= shots/s= shot= dps= elem=`
  或 `wdamage snapshot sid= weapon= from=… fallback why=no-weapon|not-main-weapon(type=…)|no-damage(…)`（上限 400 条）、`wdamage deal sid= node= kind= base= src=weapon:<SID>|fallback:… total= share=1/12 falloff= ratio= att=`。
  形态内切枪（客户端）：`GFDIAG mode switch-weapon deferred via=set|switch weapon=<物品号> pos= shape= mode=fist (kept holstered)`、`mode switch-weapon done weapon= sid= mode= deferred=True`、
  `crosshair weapon-toast sid= item= name= icon=`、退出时 `mode switch-weapon redo weapon= pos= shape= pull=0.25s why=` 与 `mode step-skip do=weapon_up …`。
  实机判据：形态内按数字键 / 滚轮切枪后，下一发手炮的 `wdamage snapshot … weapon=` 换成新武器、`deal … src=weapon:<新 SID>`；枪不出现，准星下方闪一下新武器的图标与名字；退出形态时拔出的是新武器。

**霰弹**（`RayCast` 的 `pellets` > 1）：`pellets`（1，弹丸数）、`spread`（4.5，散布半角，度）、`falloff`（1，伤害随距离线性衰减到射程处的这个倍数）。
- 游戏的 `RayCast` 只有一条射线、没有原生的多弹丸参数（`lib_cartoon` 里的 `DiffuseRay` 是另一个原语，没接）；也不在一帧里建多个射线节点（节点号与包量都会翻倍）。做法是两层各自按同一个散布公式（Vogel 螺旋：第 0 发在准星，最后一发在散布边缘；`_skillspec.pellet_dirs` / `SkillMath.PelletDir`，两边测试断言同一组数）展开：
- 逻辑层（权威）：游戏自己那条中心射线的命中不算（`reason=pellet-mode`）；节点结束时逐发 `Scene_RaycastSingle(场景, 起点, 终点, PXMASK_SKILLBLK | PXMASK_LIVEOBJ, {'Normal': 1, 'PassID': 施放者})`，打中的敌人各调一次作者的 `Hit`，`cls.pellet_scale(skill)` 是这一发的距离衰减倍数。返回 `(受击者 ID, 命中点, 法线)`：-1 没打中，≤ 0 先打到场景被挡，其余是对象 ID，再按**游戏自己的受击者规则**筛：节点类的 `CheckVictimState(skill, {'TargetType': target}, 受击者)`
  （`CL/cl_perform/cartoon/mobject.py:223`：死亡 / `IsNeglectAttack` / `cl_math.CheckTargetType`；`OBJ_ENEMY` 含可破坏物 `WARRIOR_BUILD`，所以箱子、油桶、隐藏门与原版节点一样会被打到；
  不可命中（`fx.untargetable`）的判 BLOCK），同 `crt_lightningchain` / `crt_branch` 的用法。（实机第一轮之前按 `m_FightType` 只要怪——手炮打不到秘境门。）
  起点 / 准星终点取 InitSuccess 时客户端节点数据的 `Start / End`（游戏 `RayCast.InitTraceClient` 读的就是这两个键）并记下——实机节点结束时节点数据已经不在了（第一版在 End 里现取，日志全是 `pellets-skip reason=no-client-start`，一发都没结算）；都没有时退到施放者身体中心 + 0.2 米、朝 `GetFacing()`。日志 `logic pellets sid=… pellets=12 from=client-init|client-end|attacker-facing start=… hits=… victims=[…]`。
- 客户端（表现）：逐发 `Physics.Raycast` 得到每发终点（`tracer` 每发一条）与打中活物的点（`at="hits"` 的 `effect` / `sound` 在这些点上各放一次，音效最多 3 个）。日志 `skill pellets … monster-hits=…`。

**突进的空中倍率与动量保留**（`WinkPos` / `JumpAttack`）：`air_speed_scale`、`air_distance_scale`（1）：人在空中释放时速度 / 距离再乘它；客户端在节点数据 `Dict[0x47460002]` 报"空中"，逻辑层同号节点的速度也乘 `air_speed_scale`（两层速度一致，冲刺时长校验 `dashtime` 不会误判）。`carry_ground`、`carry_air`（0）：突进结束且没撞到敌人时，把末速度的这个比例留给角色继续飞：
- 平台自己算的一段惯性滑行（`loader/SkillPresent.cs` 的 `Momentum`）：滑行速度 `方向 × v × (1 - t/T)`，`T = v / 30`（线性减速 30 米 / 秒²，初速 v 滑 v² / 60 米），每帧的位移在角色控制器的位移入口 `SuperCharacterController.Move` 上加进这一帧的位移（`MomentumMovePatch`），和移动组件自己的输入 / 重力位移在同一次模拟里走：按着方向键不会被吃掉（普通的 `SetVelocity` 会在下一帧被输入速度覆盖），撞墙沿墙滑，重力照常；不改移动组件的状态，逻辑层只校验位置。朝上冲时竖直分量用 `SetVelocity` 给上升初速；空中平冲把竖直速度清零，从平飞开始往下掉。
- **不借游戏的受力位移**：`CharacterMotionManager.SetMoveByForce` 是喷泉 / 跳板的入口，除了推力还会把动作状态切到 `AnimStates.Geyser`（14）、改重力比例与最大下落速度，`HeroMoveMotor.SetJumpByForce` 在 `ForceBehaviorID == -1` 时 `InitBehaviorNode(…, 139, …)`，`CAction139.Action` 给本机英雄播 `Res/SoundMA/AudioPrefab/Common/fountain_trigger_upward`（喷泉上冲音）。此前动量保留借它实现，实机空挥冲拳收尾会听到喷泉音（IDA 旧版库：`CharacterMotionManager$$SetMoveByForce` 0x180ff7740、`HeroMoveMotor$$SetJumpByForce` 0x181517d30、`CAction139$$Action` 0x182be1050；当前二进制：`SetJumpByForce` RVA 0x478F458 传 139、`CAction139` 的回调 RVA 0x4FC278E 取该资源路径）。
- 位移入口的依据：`HeroMoveMotor.UpdateFunction`（0x181518660）把输入速度、重力、吸引、推力合成后 `SuperCharacterController.Move(位移)`（0x1815190df），`Move`（0x180b0f9f0）把位移记进 `_moveInputVector` 再 `Motor.Simulate()`；移动后按实际位移回写的只是输入速度那一份，加进去的滑行不会被记进 `movement.velocity`。
- 每帧沿滑行方向前探剩余滑行距离（路径安全的扫描），前面有空气墙就换成"在可走距离内减速到 0"的曲线（平滑收住）。新的受控位移开始时收掉残余滑行。日志 `skill dash … airborne= speed= dist= carry=`、`skill momentum start … vh= vy= glide-dist=`、`skill momentum brake … by=`、`skill momentum end … why=<done / cancel:…> flew= at= time= braked=`。

**位移的路径安全**（`WinkPos` / `JumpAttack` / `JumpCrash`、动量阶段）：出发前用身体大小的球在脚下 0.8 米与 1.6 米各扫一遍（`Physics.SphereCastAll`；`CapsuleCastAll` 在游戏里被裁掉了，见"被裁剪方法"），把距离夹到最近的挡住处 − 0.5 米（往上走就是头顶净空；可站立的面不算挡，出发时已贴着的也不算）。
- 只看空气墙：空气墙按实物找（游戏 `WarSceneManager.LoadAirWall` 从地图根 `MapRoot` 下的 `AirWall` 子节点加载，取那下面所有碰撞体的层，换地图重算），再加名字里有 airwall 的层（本游戏是 24 `AirWall`、27 `MoveAirWall`）。
- 不看普通场景（墙、掩体、石头）也不看敌人：第一版把场景层也算进去，实机冲拳 / 砸地被身边的掩体收到 0–3 米（`by=cover_b … safe=0.0`），而角色控制器本来就会被它挡住或沿它滑过去，逻辑层同样挡，提前收短只有坏处；冲拳就是要撞上敌人。
- 日志 `skill path-safety mask=0x… airwall-colliders=N layers=[…]`、`skill dash clamp … want= safe= by=<碰撞体(层)>`。

**受控位移期间忽略移动输入**：`WinkPos` / `JumpAttack` / `JumpCrash` 节点进行期间调游戏的 `CActionBase.ForbidOp(skill, 禁移动=True, 禁转向=False)`（把本次施放的 ActNum 放进 `CharacterMotionManager.clientForbidMove`，Idle / Move / Jump 状态与吸附速度在 `IsForbidMove()` 时把移动方向当 0；视角照常），节点结束、技能结束（含打断 / 超时）都解除。实机按 S 后撤会把冲刺抵消掉一大截。动量阶段不禁（那是自由飞行）。每个位移节点结束时日志 `skill move result sid=… node=… kind=… want=<期望米数> actual=<起止位置的距离> reason=full|hit|clamp:<挡住的碰撞体>|short(blocked-or-interrupted)`，以及 `skill move-input off/on … why=`。

**仪表量（`@skill(gauges=)`）**：技能的一个"随状态变化的数"，客户端按住期间本机预测着显示（形态准星的 `value` / `progress`，不走网络），逻辑层结算时按**同一条曲线**算出同一个数。

```python
@skill(sid=9082, …, aim={…}, gauges={"slam_mult": {"from": "height", "curve": [[0.0, 1.0], [5.0, 1.5]]}})
class GroundSlam:
    class Impact(node.DirectPos):
        @classmethod
        def Hit(cls, skill):
            cl_action.PerformDamage(skill, {"Att": int(skill.m_Cache["Att"] * 1.4 * cls.gauge(skill, "slam_mult"))})   # 或 gfmod.gauge(skill, "slam_mult")
```

| 项 | 规则 |
|---|---|
| 名字 | 小写字母开头的小写字母 / 数字 / 下划线（1–24 个字符）；每个技能最多 4 个 |
| `from` | `height`：施放者离地高度（米）；`charge`：蓄力比例 0..1（逻辑层 = `gfmod.charge(skill)`，客户端 = 按住时长 / 蓄满时长） |
| `curve` | 2–8 个 `[x, y]` 点，x 严格递增；输入按折线插值，**两端之外取端点的 y**（封顶 / 保底）。`_skillspec.curve_value` 与加载器 `GaugeMath.Curve` 同一公式，两边测试用同一张表 |

**离地高度怎么量（两层同一量法、同一组常量）**：从脚下往上 `GROUND_PROBE_UP = 0.2` 米处竖直向下找地面，最远 `GROUND_PROBE_MAX = 25` 米，高度 = 找到的距离 − 0.2，找不到按最远算（24.8 米，曲线封顶）。
逻辑层用 `cl_action.GetGroundPos(skill, pos)`（`Scene_GroundDistance(Scene, (x, y + 0.2, z), 25, PXMASK_GROUNDBLK)`，`ac_pfative.py:7836`，偏移与最远距离正是这组数）；
客户端用 `Physics.Raycast`，掩码 `0xC1000001`（游戏的落地检测；客户端 `SkillBolt.CArgBase.GetGroundPos` 0x181318de0 用的同一个掩码），起点是 `CharacterMotionManager.HeroTran`（`SuperCharacterController` 的根在脚底）。
**逻辑层什么时候量**：技能放出的那一刻（`Action` 开头、作者的 `Start` 之前，即客户端松开按键、技能发出的时刻）量一次，存进这次施放的缓存，整次施放都用它——之后的起跳、突进、落地都不改变它。
这样地面上放恰好是曲线的起点，而按住瞄准时准星上显示的数就是松手后结算的数（两层的差只在位置同步的延迟：下落中松手，逻辑层的位置晚几十毫秒）；
准星那一项写 `until="land"` 时，松手后把这个数定格显示到落地（「形态准星」的「松手后保持」）。没在放出时量过（怪物 / 武器技能、测试直接调节点）就在第一次读时量。
日志：客户端松手时 `skill gauge-predict sid=9082 at=release slam_mult=1.420(height=4.20)`，逻辑层 `skill logic gauge-input sid=9082 height=4.25 pos=(…) values=slam_mult=1.425`、结算时 `skill logic gauge sid=9082 name=slam_mult from=height input=4.25 value=1.425`——两行对照就能看出两层是否一致。

**按住期间减速**：`@skill(hold_move_scale=0.45)`（按住蓄力）或 `aim={"move_scale": 0.45}`（按住瞄准；两个都写时取 aim 的），1 = 不减速。用游戏自己的移速入口 `HMMJS.SetSpeed`（游戏的"专注"减速 `ConcentrationStatu` 同样是 `SetSpeed(倍数 × 基础速度)`、结束 `SetSpeed(基础速度)`）。
每次按住登记一份倍数（「表现的持有者」），全部相乘、**乘在游戏此刻的速度上**（`GetHeroSpeed`）：游戏自己写了速度（属性变化、专注开始 / 结束）时，此刻的速度与我们上次写的不同——按新的游戏速度再乘上份额；没写就不写（不每帧覆盖游戏的减速）。
撤销只除掉自己的份额，最后一份撤掉时回到游戏此刻的速度（同一帧里游戏已经写回了自己的速度就不写，不把过期的减速写回去）。任何退出路径都撤：松开释放、取消、被顶替、换绑（换形态 / 换英雄 / 新的一局），以及按住已经不在（死亡、打断等，每帧检查）。逻辑层普通 MOVE 不校验速度。
日志 `skill slow on sid=… owner=hold9081#… scale=… game=… speed=… shares=…` / `skill slow off owner=… why=release|cancel|replaced|rebind|reset|not-holding game=… speed=…` / `skill slow follow game=… speed=…`（游戏改了速度，按它重乘）。

**逻辑层对客户端缺数据的容错**：客户端节点没启用（加载器在节点 InitSuccess 里出错、没调 `EnableCtrl`）时，节点数据缺游戏 `InitTraceClient` 直接下标取的键（WinkPos `End`、DirectPos / RayCast `Start` `End`、JumpAttack `Direction`），原来会 `KeyError`。现在先查（`_skill.missing_client_keys`），缺了就记 `GFDIAG skill logic node-nodata sid=… node=… kind=… missing=[…] have=[…]` 并 `Halt('gfmod-nodata')` 干净结束。

**位移被拉回（逻辑层的场景边界）**

实机：`GFDIAG move reject player=… status=CDashStatus safe=False start=(14.4, 4.8, 4.4) disp=(0.0, 0.7, 0.0)` 之后 `logic skill-halt sid=9084`——终结技飞高被打断；普通跳跃 / 冲刺在同一张图同样被拒；冲天拳因此一直压在 4.5 米。那张是 example_stage 的 room 图（墙高 4 米），场景盒顶在 5.0 米。

"安全位置"是什么（m1logic4，RVA 相对模块基址；只读分析的是 `reverse_bin/m1logic4_unpacked_iat.dll.i64` 的副本）：
- `Scene_IsSafePos(场景, 点[, 位移])`（0xAD880 → 0xCCD70）：点与"点 + 位移"都在一个轴对齐盒里才为真。不看导航网格、不看碰撞体、没有体素。
- 那个盒在逻辑层 PhysX 场景 `PxAdapter::CPaScene`（场景对象 +48 → +16）里，+44 最大角、+56 最小角：构造时清零（0x757F60），加载时对每个载入的区域取并集（0x758B70，区域的包围盒即 pxscene 的 `Area.bounds`）。所以盒总包含原点，盒顶 = 载入区域里最高的碰撞体顶。原版区域的包围盒贴着几何（fixture 1210303 的 Area1：碰撞体最高 6.2、盒顶 6.4）；gfmaps 自建地图写的是几何包围盒 ± 1 米（`build_map.py` 的 `build_pxsc`）——room 图的 `map.pxsc` 两个区域都是 `(-2,-2,-2)–(30.8, 5.0, 30.8)`。
- `Scene_GetSize`（0xAD5A0）返回同一个盒，就是 `CVirtualScene.m_BoundMax / m_BoundMin`（`cl_scene/mobject.py:197`）；`Scene_GetSafePos` / `Scene_Goto` 把点夹进这个盒（0xAD760、0xA57F0）；`Scene_Walk` 不看它（0xA9BC0）。客户端看不到这个盒。

链路（clientlogic，`USE_MOVETO = 0`）：
- `CCtrlInterface.CheckMoveAttr`（`cl_movectrl/clientctrl.py:52`）：起点或终点出盒 → 这段移动包被丢掉（不 `Stop`，逻辑位置停住，`ClientUpdate` 清掉这一帧的缓冲）；起点离逻辑位置超过 1.5 米 → `Stop('startfail')`。
- `net.C2GSMove`（`cl_movectrl/net.py:90`）：包的起点 `ValidWarningPos` 不过（x / z 出盒、y 高过盒顶或低于盒底 30 米）→ `WalkTo(出生点)` + 停止包，不经 `Stop`（所以没有 `GFDIAG move stop` 行）。
- `CPushStatus.ServerUpdate`（`clientctrl.py:300`）：被推（`PushHeroVictim`，fx.launch / knockback 打英雄就是它）期间出盒 → `Stop('invalidpos')` + `WalkTo(出生点)` + `Stop`。
- 技能为什么断：位移节点进行中逻辑位置停住或被挪走，移动状态被切掉（`ContinueStatus` 换状态 / `Stop`）→ `CDashStatus.OnExit` → `ExitDashCheck`（`crt_winkpos.py:274`）：节点还没 `Over` 就 `Halt('ServerStop')`。`logic skill-halt` 现在带 `why=<m_HaltRS>`，下次能直接看到是哪一条。

平台的处理（运行时 `_bounds.py`）：
- **受控位移窗口**：@skill 里有位移节点（`WinkPos` / `JumpAttack` / `JumpCrash`，`_skillspec.DISPLACEMENT_KINDS`）时，施放开始就登记；第一个位移节点开始时放过，同一技能后面的节点（如终结技的悬停 `Timer`）保持；技能 End / Halt（含死亡 `HaltAllCasting('Die')`、换场景）时注销。fx.launch / knockback 打英雄时也登记（在 `PushHeroVictim` 之前），`CPushStatus.OnExit`（落地 / 被停）时注销。
- 放过的方式：逻辑层处理这个英雄的移动时（`CheckMoveAttr`、`C2GSMove`、`CPushStatus.ServerUpdate` 三个入口），两个盒判断（`CLFrameGame.Scene_IsSafePos`——原生方法，包在 Python 子类上——与 `CVirtualScene.ValidWarningPos`）真实答案是"出盒"时改答"在盒内"。其它判断照旧：`startfail`、`dashtime`、`noclient`、空气墙（`Scene_Walk` 的挡人掩码）。普通移动、原版技能、窗口外照常检查。
- **不会真的离开地图**：窗口没有来源了，下一帧收尾（这一帧里新技能加入就接着用同一个窗口：空中衔接崩拳不拉回；新技能在 `_interrupt_others` 之前登记）。人在盒内 → 结束；不在 → 拉回到路径上最后一个在盒内的点：每帧（`UpdateCtrlFrame` 之后）记下最后一个盒内点与它之后第一个盒外点，在两点间二分出盒边界，再沿来路往回 0.25 米。写法同原版 invalidpos：`Stop` + `WalkTo` + `Stop`（客户端经 `GS2CMapBackCtrl` 拉到新位置）；回 `MoveBack` 之前路上的旧包（起点还在盒外）被移动控制丢掉，`C2GSMove` 的出盒检查对它们放过，不会送回出生点。技能对象过了它的收尾秒数（「技能的最长时长与超时」，与客户端同一个数）没有 End / Halt（被游戏直接回收）、推动超时时窗口过期，按同样规则收尾。
- `bounds_check=True`（`@skill(bounds_check=True)` 或节点类属性 `bounds_check = True`）恢复检查：技能级 = 这个技能不开窗口；节点级 = 这个节点期间不放过（位移节点不打开窗口；其它节点写了就关上），fx.launch / knockback 在这个节点的回调里打英雄也照常检查。只在逻辑层用，不写进 `client.json`。
- 日志：`GFDIAG move bounds-skip sid=… node=… player=… check=IsSafePos|ValidWarningPos pos=… disp=… top=<盒顶>`（每个窗口一条）、`GFDIAG move bounds-restore player=… sid=… node=… why=end|halt:<原因>|push-end|stale from=… to=… top=…`、窗口里放过过但落在盒内时 `GFDIAG move bounds-end … safe=True`；找不到盒内点时 `bounds-restore-fail`。`GFDIAG move reject … safe=` 记的是真实答案。

例子：终结技在 room 图升 14 米、悬停、俯冲落地，全程没有 reject / halt，落地在盒内不拉回；冲天拳升到 6 米（参数表已从 4.5 米改成 6 米），到顶滞空 0.2 秒后技能结束，人在 6 米（盒外）→ 拉回到约 4.75 米再落下；在盒顶更高的原版房间里不拉回。

移动校验的其它依据：之后 `Scene_Walk` 到客户端位置（逻辑层自己的 PhysX 场景，挡人的掩码 `PXMASK_MOVEBLK` 含空气墙层 `PXLAYER_AIRWALL`）；人在空中约 15 帧 + 往返延迟没有可用的包 `Stop('noclient')`。`Stop` 进入服务器停止状态，客户端被拉回逻辑位置——所以客户端穿过了逻辑层挡住的地方（空气墙）就会在下一个包 `startfail` 被拉回。逻辑层没有速度校验（普通 MOVE / JUMP 只看位置），冲刺状态另有 `no dash data` / `dashtime`。运行时把这些都记进 `runtime.log`：`GFDIAG move stop player=… reason=<startfail / noclient / dashtime / gfmod-bounds-restore …> pos=…`、`GFDIAG move reject player=… status=… safe=<IsSafePos> start= disp= logic=`。

**充能**：`@skill(cooldown=0.8, charges=4, interval=0.33)` → `MaxCover = 4`、`ColdTime = 80`、`UseInterval = 33`。原版的 cover 机制就是"一格冷却完接着下一格"（`performcon.AddColdTime` 把每次使用往冷却队列后面追加一格），`UseInterval` 是两次使用的最小间隔，不用另写。
客户端：逻辑层下发的是全部格子的总剩余时间，读客户端冷却节点的实时值（`CoolDownManager.GetCD` = CDNode.RemainTime，每帧递减；另读 `GetCacheRemainTime` / `GetSumTime` 的缓存冷却）。不能用 `GetTotalRemainTime`：它是收到上一个冷却包那一刻的快照，用它算格数会停在打空时的 0 格、直到全部恢复才一次跳满。可用格数 = 格数 − ceil(总剩余 / 每格冷却)（有缓存冷却时 = 格数 − floor((总剩余 − 缓存剩余) / 每格冷却) − 1，与逻辑层 `performcon.GetCover` 同一算法），技能栏右下角显示格数；本地按格数与最小间隔决定能不能按，充能技能不等上一发结束（可以连发）。

所有节点还有一个公共参数 `when`：`after`（缺省，上一个节点结束就建）或 `after_hit`（上一个节点命中过敌人才建，否则技能到此结束；两层同一规则，第一个节点不能用）。
另一个公共参数 `bounds_check`（缺省 False，只在逻辑层用、不进 `client.json`）：True = 本节点期间照常受逻辑层场景边界检查（见上「位移被拉回」）；技能级同名参数 `@skill(bounds_check=True)` 对整个技能生效。

形状枚举两层的取值不同，由生成器换算：

- 逻辑层：`ATT_SHAPE_SPHERE = 2`、`LINE = 3`。
- 客户端：`GO_ENUM.ATT_SHAPE_SPHERE = 0`、`LINE = 1`。

时间单位：

- 两层节点的时间参数都是 1/100 秒。
- `WinkPos` 的时长两层都按 `距离 / 速度` 计算（`totalTime = 0`），所以速度必须两层一致。蓄力改了速度时，速度跟着蓄力比例一起上报。

### 表现步骤（`show`）

表现只在施放者自己的客户端执行。每一步可带 `delay`（秒）。

| 步骤 | 参数（缺省值） | 实现 |
|---|---|---|
| `weapon_down` | `time`（0.1） | `CActionBase.AllWeaponDown(skill, time × 100)` |
| `weapon_up` | `time`（0.2） | `CActionBase.AllWeaponUp(skill, time × 100, false)` |
| `camera_shake` | `time`（0.2）、`speed`（9）、`amp`（`[0, 0, 3]`） | `CActionBase.CustomCameraShake(skill, speed, time, amp, Attack)`。缺省值照原版 9314 的 `(9, 0.2, (0, 0, 4))` |
| `fov` | `delta`（8 度）、`time`（0.1）、`until`（按时间线）、`back`（0，旧写法 = `until` 秒数） | 每个 `fov` 步骤登记一项偏移（「表现的持有者」：栈顶生效，撤的时候只撤自己的），加载器在 LateUpdate 里对主相机做补间（`time` 秒缓入、0.15 秒缓回）。`until`：施放里 `end`（缺省，施放结束）、`hold` 时间线 `release`（缺省，松开 / 取消）或 `end`（放出去后跟着施放到结束）、形态 `enter` 里 `exit`（缺省，退出形态）；秒数 = 缓入后再保持这么多秒（各时间线都能写，`halt` / `cancel` / 形态 `exit` 只能写秒数，缺省 0.3）。`until` 与 `back > 0` 不能同时写 |
| `effect` | `path`（别名 `explosion` / `explosion_small` / `hit_flesh`，或 `Res/…` 路径）、`at`（`self` / `end` / `hits`：霰弹每发打中敌人的点）、`time`（2 秒）、`scale`（1） | `ObjectPoolManager.CreateGameObjectByPrefab_PR` 生成、`DeleteObject(t, time)` 到点回收（不依赖技能对象的加载路径，同 `EffectManager.AddEffect`）；日志 `skill effect … loaded=yes/no` |
| `sound` | `path`（别名见下，或 `Res/Sound/…`；或 mod 自带的 `mod:<相对路径>.wav`，见下文「mod 自带的声音」）、`at`（同 `effect`）；只用于 mod 自带声音的 `volume`、`pitch`、`bus`、`space` | 原版音效：`CActionBase.SoundEffectNew(skill, () => DYResourceManager.CreateObjectAsyncForSkill(sid, path), pos, …)`，之后几帧看预制体上的 `AkEvent`：游戏没 Post（`playingId == 0`）就自己 `ExecTrigger()` 一次。日志 `skill sound … object=yes` 与 `skill sound result … result=game / posted playingId=… / no-akevent / gone`。mod 自带的声音走 `ModAudio`（见下文） |
| `tracer` | `time`（0.08）、`width`（0.08）、`color`（[1, 0.8, 0.35]） | 从手的位置（主相机视口右下）到本节点终点的一道快速光线（头部 time 秒到达，尾部随后淡出）；纯表现 |
| `hitstop` | `time`（0.06 秒）、`scale`（0.05） | 顿帧：`CActionBase.SetAnimatorSpeedRecover(skill, scale, time × 100, 1, AttackHand)` 与 `Vit`（受击方）各一次，把施放者手部与受击者的动画放慢到 `scale`，到点还原。不动全局时间（不再写 `Time.timeScale`，那会拖慢整个客户端的计时与特效）；形态进出的时间线没有技能对象，跳过 |
| `jump` | `height`（2 米） | `HMMJS.SetJumperHeight(h)` + `CharacterMotionManager.OnStartJump(true, 0, …)`，按普通跳跃上报（JUMP 状态），逻辑层不校验速度。1.2 秒后 `ReSetJumperHeight` |
| `hand_anim` | `state`（必填，Animator 状态名）、`fade`（0.08 秒）、`optional`（False） | 从零英雄自带的技能手（`HeroHandSkinCtrl.HeroHandTrans`）上的 Animator `CrossFade(state, fade / 当前状态长度, 0)`（游戏没保留 `CrossFadeInFixedTime`）。状态名必须在英雄模型 `model.json` 的 `hand.states` 里（`gfmod build` 核对）；没有自带技能手的英雄上记一条 `GFDIAG hand-anim skip` 后跳过。`"optional": True`：状态可以不在 `hand.states` 里（作者自己的手臂提供的可选状态），构建不报错，客户端没有这个状态时跳过（`GFDIAG hand-anim skip-missing state=…`）；不写不进产物。形态进出的时间线也能用。归属与收尾见下文「技能手的归属与收尾」 |

音效别名（事件所在的音效包按 `StreamingAssets/wwise/*.pck` 解析核对过）：`sound_hit` = `commoneffect/WeaponHit_Common_Body_1p`、`sound_hit_rock` = `…RockBody_1p`、`sound_headshot` = `commoneffect/HitHeadSound1`、`sound_shotgun` = `ShotgunCasterSound1`（war 包）、`sound_explosion` = `HeroSkill_1302_Explode_1p`（太子 205 的职业技，hero 包）、`sound_slam` = `HeroSkill_1410_Explode`（205 的投掷）、`sound_shot` = `Weapon_1202_1p_Shot`（205 的初始枪；它的 AkEvent 只有 `Restart` 触发，不会自己响，靠上面的保底 Post）。
原来的 `ExploseSound1` 是手雷表 `grenadeeffectsdata` 1–4 号（旧手雷）的 `BoomSound`，事件在 war 包里也存在；实机无声的原因静态没能完全定下来，最可能的两条：① `CreateObjectAsync` 第一次加载某个资源走异步，先返回一个没有 `AkEvent` 的空占位物体；② 从对象池克隆出来的物体 `Start()` 早已跑过，"Start" 触发不会再来（`AkTriggerHandler.Start` → `SoundEffectManager.AddTrigger` → LateUpdate 里 `ExecTrigger`）。保底 Post 两种都覆盖，`sound result` 那行会说明是哪一种。节点的 `hit` 时间线每个节点只执行一次（第一次命中时），一拳打中五只怪也只震一次屏。

技能结束、被打断或超时（见下文「技能的最长时长与超时」）时，加载器会恢复现场：

- 执行 `end` 时间线；
- 还没到点的延时步骤也执行掉；
- 这次施放收着枪、且没有别的持有者（形态、另一个施放）时抬起（「表现的持有者」）；
- 这次施放登记的 FOV 偏移撤掉（栈顶换了才缓动）；
- 技能手按下面「技能手的归属与收尾」收尾（被打断 / 超时 / 离开战斗时执行 `halt` 时间线，没写才由平台缺省复位）。

#### mod 自带的声音（`path="mod:<相对路径>.wav"`，加载器 0.8.0）

**按住循环（0.11.0）**：英雄的 `show.hold` 可以写 `{"do":"sound","path":"mod:sounds/charge.wav","at":"self","loop":"hold"}`。只用于本机 2D WAV。一次按住只启动一次，循环直到松开（即使施放被拒绝）、取消、替换、死亡或离场；不会因为蓄满或 WAV 自身播放结束而停止。松手打击音另放在施放的 `start`。

依据 `docs/research/custom_audio.md`（路线 A，第 1 阶段）。作者把 WAV 文件放进 mod 目录（建议 `sounds/`），步骤里写 `mod:` 加相对路径：

```python
show = {"start": [{"do": "sound", "path": "mod:sounds/whoosh.wav", "at": "self"}]}                     # 英雄技能：自己听、在自己身上 -> 2D
class Hit(node.DirectPos):
    show = {"hit": [{"do": "sound", "path": "mod:sounds/boom.wav", "at": "end", "for": "all",
                     "volume": 0.8, "pitch": [0.95, 1.05]}]}                                          # 每个客户端在落点听到 3D 声
```

| 参数 | 取值 | 缺省 |
|---|---|---|
| `path` | `mod:<相对路径>.wav`：mod 目录内（字母 / 数字 / `_ . - /`，扩展名小写 `.wav`，不以 `/` 开头、不含 `..`） | — |
| `volume` | 0–1，乘在分组音量上 | 1 |
| `pitch` | 0.25–3 的数，或 `[最小, 最大]`（每次播放在区间里随机） | 1 |
| `bus` | `skill` / `weapon` / `monster` / `voice` / `ui` | 英雄技能 `skill`、武器技能 `weapon`、怪物技能 `monster` |
| `space` | `2d` / `3d` | 只有施放者自己听（`for` 解析为 `self`）且在自己身上（`at` 为 `self` / `muzzle`）时 `2d`，其它 `3d` |

`at` / `for` / `delay` 同原版写法（`at="hits"` 最多 3 个声源，`at="muzzle"` 在枪口）。`volume / pitch / bus / space` 只能用于 `mod:` 声音，写在别名 / `Res/` 上构建报错（那是游戏的 Wwise 音效）。
形态的 `enter / exit` 不执行 `sound`（没有技能对象），`mod:` 声音写在那里构建报错。`mod:<包>.bundle#<资源>`（资源包里的声音）**暂不支持**，构建报错。

- **产物**：SDK 把这一步规范化成新键 `{"do": "sound", "wav": "sounds/boom.wav", "bus": "skill", "space": "3d", "volume": 0.8, "pitch": [0.95, 1.05], "at": "end", "for": "all", "delay": 0.0}`
  （`skillspec._sound_step`；`bus` / `space` / `pitch` 总是写全），功能表据此要求加载器 ≥ 0.8.0（旧加载器按 `min_loader` 拒绝这个 mod，不会把 `path` 缺失当作原版音效乱放）。
  WAV 文件原样带进产物，随 mod 进联机指纹（`ModScanner.Fingerprint` 对 mod 目录全部文件求哈希，只有英雄模型 `optional` 的包例外）。
- **构建期核对**（`gfmod_sdk/wav.py`，加载器 `WavDecode` 同一套规则，两层用同一组样本 `sdk/tests/data/wav_vectors.json` 核对）：RIFF / WAVE；整数 PCM 8 / 16 / 24 / 32 位或 IEEE 浮点 32 位（含 `WAVE_FORMAT_EXTENSIBLE` 的这两种）；
  1–2 声道；8000–48000 Hz；单个文件不超过 30 秒；整个 mod 的 WAV 解码后（float32）合计不超过 32 MB（44.1 kHz 立体声约 95 秒）。
  **时长与总量是工具链的选择**（运行时解成 float32 常驻内存），规格在 `skillspec.WAV_*`；只收 WAV 是游戏的限制（游戏没打包 `UnityWebRequestAudioModule`，运行时解不了 ogg / mp3）。
- **播放**（加载器 `ModAudio.cs`）：第一次播到某个文件时（局内、主线程）读文件、解码、`AudioClip.Create + SetData`（同游戏的 Steam 语音），片段整个进程常驻；
  每个声音一个 `AudioSource`（对象池，`PlayOneShot` 被游戏裁掉了），`outputAudioMixerGroup` 接到游戏 `MasterBUS` 混音器的分组：
  `skill` → `Hero_skill` / `Hero_skill_3D`，`weapon` → `Wpn_2D` / `Wpn_3D`，`monster` → `Monster`，`voice` → `Hero_voc`，`ui` → `UI`（表只在 `skillspec.SOUND_GROUPS` 一份）。
  游戏的音量设置改的就是这个混音器，所以**"音效"滑条（`voice` 是"语音"滑条）、暂停、切出窗口静音都与原版一致**。分组按名字取不到时**不播**（不退到不接混音器直出：那样不跟音量滑条）。
  到点（片段长度 / 音高）停掉声源、归还名额；换场景 / 退局（`HeroWar.Begin / End`）全部停掉。
- **游戏本身的限制**：3D 声只能用 Unity 缺省衰减（对数，1 米起衰、500 米截止、多普勒 1；`AudioSource` 的衰减 setter 被游戏裁掉了），远处偏小；
  3D 声放在播放开始时的位置，不跟随移动；Unity 真实发声只有 32 路、与游戏自己的 Master Audio 声音共用，平台限制全部 mod 同时最多 16 个声源（`skillspec.SOUND_MAX_VOICES`），满了这次不播。
- **日志**：`GFDIAG sound mod sid=… clip=… bus=… space=… group=… at=… result=played|clip-error reason=…|bus-missing|limit count=已播/位置数 voices=在用/上限`；
  `sound clip-load file=… channels= rate= bits= frames= seconds= length=`（第一次解码）；`sound groups why= mixer=MasterBUS found=N [分组…] other=`（按名字找分组：每个场景第一次播放时找一遍）；`sound stop-all why=war-begin|war-end stopped=`。
  `clip-error` 的 `reason` 与构建期同一组代号（`not-riff / not-wave / no-fmt / no-data / truncated / format / channels / rate / empty / too-long`），另有 `missing`（文件不在）与 `set-data`（`SetData` 返回 false）。
- **实机确认**（只离线通过，未实机）：开发期探针 `BepInEx/gfmod/sound_probe`（`gfmod-debug` 的「标记文件」）列出监听器、`MasterBUS` 分组与音量参数、Master Audio 的总线，并播三声测试音（2D、前方 2 米、前方 20 米），走与 mod 声音同一条路。
  判据：`GFDIAG sound probe group name=Hero_skill found=yes` 等全是 `yes`；三声都听得到、`isPlaying=True`；拖"音效"滑条后再改写一次标记文件，`mixer-param SFXVolume=` 跟着变、响度跟着变，滑到 0 无声；切出窗口无声。

#### 时间线（`show` 的阶段）

| 阶段 | 级别 | 什么时候执行 | 能用的步骤 |
|---|---|---|---|
| `start` / `end` | 技能 | 放出时 / 结束时（任何结束原因都执行 `end`） | 全部 |
| `hold` | 技能 | 按住蓄力 / 瞄准开始时（技能对象还没建）；只对 `hold=True` 或有 `aim=` 的技能 | `hand_anim` / `fov` / 本机 WAV `sound(loop="hold")` |
| `halt` | 技能 | 技能**非正常结束**（被打断 `halt` / `interrupted`、超时 `timeout`、离开战斗 `out-war`），在 `end` 时间线之后 | `hand_anim` / `fov` |
| `cancel` | 技能 | 按住蓄力 / 瞄准时被取消（含松开了却没放出去）；只对 `hold=True` 或有 `aim=` 的技能 | `hand_anim` / `fov` / 本机 WAV `sound(loop="hold")` |
| `start` / `hit` / `end` | 节点 | 节点开始 / 第一次命中 / 节点结束 | 全部 |

`halt` / `cancel` 是收尾时间线：**写了（哪怕是空列表 `"halt": []`）就由 mod 负责收尾**——加载器只执行这些步骤（带 `delay` 的按时延后），不再自动复位技能手；
空列表表示什么都不做（技能手停在当时的状态）。没写时平台缺省复位（见下）。只用于英雄技能（`host="monster"` 的技能写了构建报错：怪物技能结束 / 被打断时每个客户端执行 `end`）。
SDK、运行时（`_skillspec.check_hold_show`）与加载器（`SkillMath.Check`）同一套校验：`cancel` 要有按住的阶段，三个阶段共有的步骤为 `HOLD_STEPS`（`hand_anim` / `fov`）；只有英雄的 `hold` 还能登记按住循环声。

```python
@skill(sid=9082, aim={...}, ...)
class GroundSlam:
    show = {"hold": [{"do": "hand_anim", "state": "SlamRaise", "fade": 0.06}],
            "cancel": [{"do": "hand_anim", "state": "FormIdle", "fade": 0.2}],     # 瞄准取消：慢一点放下（不写 = 平台按 0.12 秒复位）
            "halt": []}                                                             # 被打断：什么都不做，交给打断它的技能
```

#### 技能手的归属与收尾

实机：冲天拳 9083 空中接砸地 9082——砸地按住瞄准时 `hold` 时间线已切到 `SlamRaise`，9083 随即被打断，旧的平台复位（`handUsed && why != "end"` → `Settle`）不看是谁的状态，
把技能手切回 `FormIdle`，盖掉了新技能的姿势（日志 `hand-anim play state=FormIdle … at=skill9083-halt from=SlamRaise`）。
现在技能手的状态有持有者（`loader/HandAnimModel.cs`，建在通用的持有栈 `loader/Owned.cs` 的 `Owned<T>` 上；纯逻辑，`loader.tests` 覆盖）：

- **持有栈**：栈里每项是（拥有者, 它最后切到的状态），栈顶说了算；栈空 = 平台缺省（形态里 `hand.form_idle`、形态外 `hand.default`）。
  拥有者：一次施放 `skill<SID>#序号`、一次按住 `hold<SID>#序号`——切状态时压栈（已在栈里就挪到栈顶）；序号全局递增，越晚开始的越大。
  形态进出 `mode-enter|exit#序号`、死亡 / 复活 / 换关的复位 `reset-<原因>#序号` 是**换底**：比它早开始的拥有者全部拿掉，之后它们的收尾一律让路。
  按住松开放出去时，按住那一项（位置与状态）转给这次施放（`GFDIAG hand-anim adopt state=SlamRaise to=skill9082#… stack=[…]`），施放被打断时由它收尾。
- **缺省复位**（被打断 / 按住取消且没写 `halt` / `cancel`）：把这次施放 / 按住从栈里拿掉；它**在栈顶**才切到下一个拥有者最后切的状态（栈空 = 缺省，0.12 秒淡入）——
  例如瞄准砸地时放了不阻塞的手炮、手炮被打断，手回到砸地的 `SlamRaise`；被别人压在下面（或被换底清掉）就只拿掉、不动手，记
  `GFDIAG hand-anim settle-skip at=skill9083-halt owner=skill9083#… current-owner=skill9082#…`；这次施放 / 按住没切过手则什么都不做。
- **收尾步骤**（结束时执行的 `end` 时间线与补放的延时步骤、`halt` / `cancel` 时间线里的 `hand_anim`）：这次施放 / 按住在栈顶，或不在栈里且栈顶与最近一次换底都不比它新，才执行；
  否则跳过（`settle-skip at=… state=… owner=… current-owner=…`）。施放进行中的步骤（`start`、节点的 `start / hit / end`）照常执行并压到栈顶。收尾之后从栈里拿掉，结束后补放的步骤不再压栈。
- **正常结束**（`end`）不复位：只从栈里拿掉，以作者的 `end` 时间线与 controller 里一次性状态的 exit time 为准。
- **平台自动做的只有两件事**：死亡 / 复活 / 换关（形态被清掉）时换底并直接回到 `hand.default`（不淡入，`reset-<原因>`，之前的施放的收尾一律让路）；以及技能没写 `halt` / `cancel` 时的上述缺省复位。
  形态进出没写 `hand_anim` 时切到 `form_idle` / `default` 属于形态的时间线（`mode-enter|exit-auto`）。
- 日志：`GFDIAG hand-anim play … owner=…`（每次切状态的拥有者）、`adopt`、`settle-skip`、`close-by-mod at=skill9083-halt owner=… steps=N`（mod 接管收尾，`steps=0` 即空列表）、`skip-missing`。

#### 技能的最长时长与超时

技能一直没收到 End / Halt（技能对象被游戏直接回收、包丢了）时，两层都要自己收尾：客户端结束这次施放的表现（`skill finish … why=timeout`），
逻辑层不再让它阻塞别的技能（`blocked_by` 的记录失效）、关掉它的位移窗口（`_bounds`）。审计 P0-4：以前客户端写死 20 秒（`ModSkills.Tick`）、逻辑层写死 30 秒（`ACTIVE_MAX_SECONDS`），
而规格允许 Timer 30 秒 × 100 次、16 个节点——20 秒时客户端单方面收尾、逻辑层还在跑，按住超过 20 秒的持续光束被客户端切断。现在两层同一个数：

- **收尾秒数** = `@skill(timeout=秒数)`（[1, 120]）；没写（`timeout="auto"`，缺省）= `max(max_time + 2, 20)`。客户端 `SkillTimeout.Seconds`、逻辑层 `_skill.timeout_of` 都按 `_skillspec.skill_timeout`，常量 `SKILL_TIMEOUT_FLOOR / SLACK / SKILL_MAX_SECONDS` 两边同值（loader.tests 核对）。
- **`max_time`** 由 SDK 按节点算出写进 client.json（逻辑层按同一函数 `skill_max_seconds` 算）：节点依次运行，各节点最长时长相加（怪物技能再加 `backswing`）。
  参数取上限：蓄力区间取最大端，`W()` 绑定按它的 `default`（武器属性构建时不知道），本 mod 的 `@awaken` / `@grade` 修正往变长的方向全算上（加的取正、乘的取 > 1，夹到参数范围）。
  各原语：`Timer` = `time × times`、`Custom` = `time`、`Projectile` = `fuse`、`WinkPos` = 距离 / 速度（空中倍率取变长的一侧）、`JumpAttack` = `time`（同上）、`RayCast` = 射程 / 弹速、
  `JumpCrash` = `2 × up_speed / 18 + 3`（下落按 30 米左右的落差留）、`MonsterDash` = `time` 或 `max_distance / speed`，再加 `slide`、`DirectPos` = 0；
  `Charge` 写了 `auto_end=True`（且没有觉醒改它）= `interval × max_level`。
- **按住决定时长**的技能（`kind="continuous"` 的 `Beam`、没写 `auto_end` 的 `Charge`）`max_time` 为 `null`：不超时，跟着技能对象——客户端只在技能对象被别的技能拿去用了（`SkillID` 变了）时收尾（`why=gone`）。
- **上限**：节点算出的最长时长超过 120 秒又没写 `timeout=` 时，构建（与运行时登记）报错——缩短节点，或写 `timeout=秒数` 明确在那个时刻收尾（节点没走完也收）；更长的效果用 `@state` / 形态 / 被动。
- 怪物技能 `repeat_from`：`max_time` 是一遍的时长，客户端每走一遍重新计时。旧的 client.json（没有 `max_time`）按 20 秒。
- 日志：客户端 `GFDIAG skill timeout sid=… after=… limit=…s max_time=…|held ctrl=…`（之后照常 `skill finish … why=timeout`）、`skill gone sid=… limit=none …`；
  逻辑层没有单独的日志——过期的记录在下一次 `CanUse` 时不再阻塞（`skill logic refuse … blocked-by` 不再出现）。

#### 表现的持有者（FOV、按住减速、收枪、原版准星、落点预览）

审计 P0-5：这几样表现都是"全局只有一份"的量，以前各自假设只有一个用户——`FovTween` 是全局单例（形态 / `hold` 时间线里的 `fov` 0.4 秒后被硬撤，而 `hold` 明明可以写 `fov`）；
`HoldSlow` 只记一个技能、每帧把速度改回 `基础 × 倍数`（盖掉游戏自己的"专注"减速，结束时写回基础速度）；每次施放结束都无条件抬枪（A 被 B 打断时枪抬起又放下）；
原版准星只有形态准星一个隐藏者（每帧 alpha 0、还原写 1）；落点预览只认当前那一行（同时按住右键与 E，先松开的拿到另一个的落点）。
现在它们和技能手一样有持有者（`loader/PresentOwners.cs`，纯逻辑，`loader.tests` 的 `PresentTests` 覆盖；游戏里的一半在 `Present.cs`、`SkillPresent.cs`、`ModCrosshair.cs`、`SkillAim.cs`）：
每个持有者登记自己的一份，结束时只撤自己的。持有者是一次施放（`SkillRun`）、一次按住（`hold<SID>#序号`）、一次形态（`mode-<id>#序号`）或 C# 插件的名字（`plugin:<mod>/<插件>:<名字>`）。

| 表现量 | 生效值 | 谁登记 / 何时撤 |
|---|---|---|
| FOV 偏移 | 栈顶（`Owned<double>`），栈空回原值 | 每个 `fov` 步骤一项，按 `until` 撤（见「表现步骤」）；`hold` 里 `until="end"` 的松开放出去时转给施放；插件 `ctx.Camera.PushFov / PopFov` |
| 按住减速 | 全部份额相乘，乘在游戏此刻的速度上 | 每次按住一份；松开 / 取消 / 被顶替 / 换绑 / 按住不在时撤 |
| 收枪 | 有任何持有者就收着 | `weapon_down` 登记、`weapon_up` / 施放结束放手；最后一个放手才抬。形态 `enter` 收枪后形态是持有者：形态里技能自己的 `weapon_up` 不抬，退出形态才抬。打断（旧技能收尾 + 新技能开始）在同一批里结算：新技能接着收枪就一直收着 |
| 原版准星隐藏 | 有任何持有者就隐藏 | 形态准星 `mode-crosshair:<形态>`、插件 `ctx.Crosshair.HideVanilla(owner)`；最后一个撤销时还原 |
| 落点预览 | 栈顶那次按住的 | 每次按住一份（技能行与开始时间）；松开时按**它自己**的射程 / 轻点设定取落点，落点存进这次施放（`SkillRun.MarkPoint`） |

**按住互斥**（`@skill(hold_exclusive="refuse" | "replace")`，缺省 `refuse`，只有客户端用）：正在按住一个技能（蓄力 / 瞄准）时又按下另一个按住类技能——
按**正在按住的那个**技能的设定：`refuse` 拒绝新的按键（`GFDIAG skill hold-refused sid=<新> holding=<旧> …`）；`replace` 取消正在按住的（同按住取消：`cancel` 时间线、预览、减速、FOV 都收掉，`skill hold-replaced sid=<旧> by=<新>`），新的开始按住。
没有按住阶段的技能（没有 `hold=True` 也没有 `aim=`）写 `replace` 构建报错。不按住的技能（按下即放）不受它影响，照常按 `blocking` 判断。

日志（关键字 `GFDIAG present`）：`present fov push owner=<步骤位置>#序号 group=<持有者> delta=… until=end|release|exit|seconds(…) stack=[…]`、`present fov pop group=… n=… why=skill-<结束原因>|hold-release|hold-fired|hold-cancel|mode-exit stack=[…]`、
`present fov adopt from=hold… to=…`（松开放出去）、`present fov skip … (owner already ended)`（延时步骤到点时持有者已结束）、`present fov until-fallback …`（时间线不认的 `until`，按缺省）；
`present weapon down-skip … (already down) holders=[…]`、`present weapon up-skip … (still held down) holders=[…]`、`present weapon up at=fire<SID> after-interrupt`（打断的批结束时抬）；
`skill finish … weapon-holders=[…] fov=[…]`；原版准星见「形态准星」的日志（`vanilla-hide … owners=[…]`）；插件卸载 `GFDIAG csharp present-release mod=… plugin=… owners=N`。

## 链路

### 按键（加载器 `SkillInput`）

1. 只在本局本地英雄是 mod 英雄、且它有 `extra_skills` 时绑定。每帧检查 `GetKeyDown / GetKeyUp`。
2. 本地检查，任一不满足就不放：
   - 英雄活着；
   - 没开界面（`PCWarPanelManager.HadPanelShow()`）；
   - 鼠标锁定在游戏里；
   - 冷却好了（`CoolDownManager.GetCD(HeroID, SID, 0)`）；
   - 没有别的 mod 技能正在放。
   - 蓄力过程中若条件不再满足，就取消，不放。
3. 释放：`SkillManager.InitSkill(HeroCtrlMgr.HeroID, GetClientActNum(), SID, Sid2Id[SID], true, null, new SkillCusData(), 0, false, 0, false)`。
   - 它先同步调技能委托：解释器建根节点、写节点数据。
   - 然后发开始包 `C2FS_SKILL_START`，内容是 SID 2B、动作号 2B、实例号 4B、受击者 4B，加节点数据。
   - 返回 null 表示被 `IsCanUseSkill` 拦下（禁止规则、`Enable`、能量）。

### 客户端（加载器 `ModSkills`）

**委托登记**：`CSkillLoad.m_SkillAction / m_SkillEnd / m_SkillHalt[sid]` 指向通用解释器。登记发生在 `CSkillLoad.Init` 的 Postfix 里；如果 `Init` 早于插件加载，就在第一次 `DoAction` 之前补登。

**建节点**：按 `client.json` 的节点图 `new WinkPosCartoon()` 等，设 `m_SID = i`，挂上回调，再 `Init(skill, c, 1, 0)`。

- `m_InitSuccessAct` 里，本机施放调 `EnableCtrl`，并在此之前把蓄力比例写进节点数据：`m_NetSend.SetDictData(0x47460001, 千分比)`。
- 别人施放的（`IsCtrl == false`）调 `EnableShow`。
- `m_EndAct` 里建下一个节点。

### 逻辑层（运行时 `_skill.py`）

**生成模块**：生成 `gfmods_gen.skill.p<sid>`，登记三处：`cl_perform.g_PerformModule`、`cl_perform.load.g_PerformPath`、`sys.modules`。

- `CPerform` 继承 `cl_perform.commonative.CPerform`，类型是 `PF_TYPE_COMMON`。
- 节点类继承 `cl_perform.cartoon.defines` 的 `WinkPosCartoon / DirectPosCartoon / TimerCartoon`。
- 生成的 `InitSuccess` 先从 `skill.m_NetReceive[节点号]['Dict']` 读蓄力比例，按比例插值参数，再 `EnableShow(…)`。
- `End` 里先调作者的 `End`，再 `下一个节点.Init(skill, {}, 1, 0)`。

**施放流程**：`cl_war.UsePerform → CPerform.CanUse → CSkill.Start → UsePerform`。

- `UsePerform` 里加冷却，即 `AddColdTime`，然后下发 `GS2CPerformColdTimeAdd`，客户端收到后 `CoolDownManager.AddCD`。
- 接着执行 `Action`：调作者的 `Start`，再 `CCartoon0.Init`。

**命中**：

- 客户端节点做物理检测，把受击者 ID 写进 `Ray` 上报。
- 逻辑层只做目标合法性检查（`CheckVictimState`），然后对每个受击者设置 `m_Update['CurVID']`，再调 `Hit`。

## "按号写死"的四类规则与规避

1. **客户端必须有一行技能数据**：`GetAllSkillData(sid)` 为空时 `InitSkill` 会空引用。加载器在 `careerpfdata.GetData / GetNormalData / GetPressData` 的 Postfix 里补一行从零构造的 `attackdataclass`，集合字段全部初始化（见下表）。
2. **号段决定禁止类型**：`CForbidFunction.SKillID2SkillType` 对 9001–9999 取表行的 `FobidType`（填 1013）。`1500–9000` 与 10000 以上返回 0，即不受任何禁止约束。所以 SID 必须在 9001–9999。
3. **委托字典里要有这个号**：`DoAction / DoEnd / DoHalt` 查不到只记日志。加载器登记三个委托；不登记 `m_SkillCacheIndex`，客户端会走缺省缓存。
4. **逻辑层要能按号查到模块**：登记上面那三处。

原版英雄专属的特例（1312、1315、1329、1334……）只对原版号生效，新号走默认分支。

### 客户端表行（加载器从零构造）

| 表 | 字段 |
|---|---|
| `careerpfdata`（`attackdataclass`） | `ID=sid`、`Name / Desc`（按当前语言）、`SimpleDesc=""`、`VideoPath=""`、`DamageType="DAM_TYPE_NORMAL"`、`FobidType=1013`、`IconID=0`、`PerformType=""`、`PassRule / ExAddSkill / HurtTypeLst / HitExtraSkill = []`、`PerformProp = {}`、`CommonProp = {0: SCommonProp{CoolingTime = cooldown × 100}}`、`CareerPerformSubType=1`，其余数值为 0 |
| `skillinfo`（`skillinfoclass`） | `ID=sid`、`Name`、`ForbidRule`（取类体 `m_ForbidRule` 的字面值，缺省 1044）、`BreakInRule / PassRule = []`、`ShieldWarning=0`。没有这一行时，每次放技能都会刷"没有导表就不禁止"的错误日志 |

## 已修的隐患：额外技能抢 E 位

`OCPlayerBase.AddPerform` 收到生涯类型（0x8001）且位置不是"附带"的技能时，会调 `CreateCareerAttInfo`，**销毁并重建 E 位输入对象**，最后加进来的那个技能占 E。旧的 `extra_skills` 允许放原版的英雄技能（大多是生涯类型的 MAIN），会把 E 键抢走。

现在的规则：`extra_skills` 只接受 `@skill`。它们是非生涯类型，客户端只写 `Sid2Id`，不建任何输入对象。三处都会检查：

- SDK：查本 mod 里的声明；
- 运行时：查所有声明；
- 加载器：检查技能是否在已安装 mod 的 `@skill` 里。

### 数值放在文件顶部

声明里的参数可以引用**文件顶层**定义的常量：字面量、常量表达式（`+ - * /`、取负）、对常量字典 / 列表的下标。示例把手感参数集中在 `FIST = {...}` 里，节点写 `charge = {"distance": FIST["dash_distance"]}`、`time = FIST["knock_time"] + 0.1`。函数调用等非常量表达式仍然报"必须是字面量"。

## 技能之间的阻塞与打断（`@skill(blocking=, cancel_by=)`）

- `blocking=True`（缺省，最保守）：放出后直到本技能结束都阻塞其它 mod 技能；`False`：不阻塞；秒数 N：前 N 秒阻塞，之后按别的 mod 技能会打断本技能。`cancel_by=[SID…]`：这些技能任何时候都能打断本技能。同一个充能技能自己连发互不影响。
- 客户端（按下时判断，`SkillMath.Block`）：被阻塞时 `skill press … why=blocked-by:<SID>`；可打断时先对旧技能 `CSkillBase.SkillHalt(true, false)`（本机删节点、删禁止、恢复表现，并发 `C2GSHaltAction` 给逻辑层），日志 `skill interrupt old=… by=… age=…`，再放新技能。
- 逻辑层（权威）：每个 @skill 的 `CanUse` 复核同一规则（`_skill.blocked_by`，按帧数），拒绝时 `logic refuse sid=… reason=blocked-by sid=… elapsed=… window=…`；新技能 Action 里把英雄正在放的旧技能 `Halt('gfmod-interrupt')`（`logic interrupt hero=… old=… by=…`），旧技能的节点结束、不再结算后续命中。
- 原版冲刺 / 跳跃能否在技能中使用由技能类体的 `m_ForbidRule` 决定（0 = 不加禁止规则）。

## 受控状态（击飞 / 击退 / 击晕叠加）

每只怪一份（逻辑层 `_gfmod_ctrl`）：`kind`、`land`（位移 / 浮空结束的帧）、`until`（控制结束的帧）、`height`。规则（纯函数 `_fx.plan_control` / `stun_start`，`tests/test_control.py`）：
- 位移按本次刷新，控制时间取较长（`until = max(旧, 现在 + 本次总时长)`）。
- 击退打到正在被击飞的怪：接管——先解除击飞的定身（它带免击退 / 免重击，不解除推不动），再按新方向推；客户端从当前浮空高度重新起弧（至少 0.6 米）落地。日志逻辑层 `knock start … airborne=True from=launch height=…`、客户端 `launch -> knock handoff obj=… y0=…`（击退的低弧线消息带 `:k`）。`airborne_scale` 给浮空目标的击退距离加成，`fx.airborne(skill)` 判断当前目标是否浮空（示例崩拳对浮空目标伤害 / 击退 ×1.25）。
- 击飞打到正在被击退的怪：照常定身起抛（客户端从当前高度起抛）。
- 击晕 `fx.stun(skill, victim=None, time=0.9, delay=None, style="dizzy", anim=True)`：定身 `SetImmobilize("gfmod_stun")`（AI 暂停、移动停、仍可被攻击；与击飞同一种定身），`time` 秒后解除。不再用原版 st33504"通用限时禁锢"——它自带太子禁锢的锁链表现（实机：砸地打中的怪身上出现锁链）；客户端状态表里也没有通用的"眩晕"状态。
  `style="dizzy"`（缺省）：再广播 `gfmod:stun:<秒>`，加载器的统一脚本（`DizzyFx`，与击飞同一套消息机制，对任意怪通用）在怪头顶画一圈转动的黄色小星星（自己做的五角星网格、面向镜头；高度取模型渲染器包围盒顶端，每 0.25 秒重算），持续到眩晕结束 / 怪死亡 / 被销毁；`"none"` 不画。`anim=True` 开始时播一次通用受击动作（`GS2CStruckMonster`，击飞同款）。
  缺省等目标当前的位移 / 浮空结束才开始（先被打飞，落地后眩晕）。再次击晕从这次重新算。击退打到眩晕中的怪：眩晕到此为止（定身带免击退，不解除推不动），客户端收起星星（消息 0 秒）。Boss、免定身（`FIGHT3_KEY_IGNOREIMMOBILIZE`）、已死亡不吃（`stun skip … reason=`）。
  日志：逻辑层 `stun start … wait_frames=… after=knock`、`stun apply … frames=… via=immobilize style=dizzy ok=True`、`stun release`、`knock ends stun`；客户端 `stun fx start obj=… head=…`、`stun fx stop obj=… why=end|dead|destroyed|knocked`。

## 每局重新登记：全有或全无

- 逻辑层进程常驻，每局开始（`cl_interface.CreateLogicGame` → `_hooks._on_create`）都重新 `apply` 一遍全部声明。表里留着上一轮我们自己写的东西：技能 / 英雄 / 武器 / 形态写的表项不在 `begin_round` 撤销（重复写同一个值是空操作），只有补丁、关卡、幕、地图在 `begin_round` 先撤销上一轮再重写。
  所以凡是"表里已有就算被游戏占用"的检查，都要认得出是不是自己上一轮写的：技能模块看 `OURS` 标记，英雄 / 怪物看进程级的 `g_Own` / `g_Models`，形态规则号看进程级的 `_mode.g_OwnRules`（实机出过：`forbid rule 19000 is already used by the game`）。
  测试夹具每个测试都是新表，所以要显式连跑几轮（`tests/test_round.py::test_every_kind_reapplies_in_the_same_process`）。
- 中途出错时回到上一轮结束时的完整状态（`_round`）：游戏的表与类属性经 `_tables` 写的都记日志（日志从 `begin_round` 之前开始，`begin_round` 撤销上一轮的写入、补丁还原也在内），倒序还原；本平台各模块的登记表 apply 前拍快照、出错时原地写回（保持对象身份）；声明上缓存的字段一起写回；地图资源包表按登记表重新同步。
- 失败要醒目：`runtime.log` 有 traceback 与 `GFDIAG round apply-failed`；结果写进 `BepInEx/gfmod/round_status.json`，客户端加载器每秒看一次，失败时 BepInEx 日志 `[Error] 逻辑层本局重新登记 mod 失败（第 N 轮）…`，局内屏幕上方红字提示 10 秒。游戏照常开局（用上一轮的完整状态）。

## 游戏已占用的技能号（构建期检查）

- `gfmod build` 用入库的清单 `modkit/sdk/gfmod_sdk/data/game_skill_sids.json` 拦住 `@skill` 用了游戏已占用的号（例：9093 是原版 `cl_platformdata/pc/attack/p9093.py`）。
- 清单从反编译的逻辑层目录生成：`cl_perform/load.py`、`cl_platformdata/pc|mobile/__init__.py` 的 `g_PerformPath[...]` 行，加上 `cl_perform/**`、`cl_platformdata/**` 下的 `p<号>.py`（与运行时 `_skill.check_free` 查的同一批）。重新生成：`modkit/sdk/gfmod game-ids --src decompiled_data1_full/clientlogic`。
- 客户端表（`careerpfdata` / `attackdata` 等）没有导出文件，构建期查不到；加载器补行时若发现某个 mod 技能号已有游戏的行，BepInEx 日志 `[Error] mod 技能 N 的号在客户端表 … 里已被游戏占用`。

## 资源（`@resource`）与花费（`@skill(cost=)`）

```python
@resource(id="rage", max=100, gain={"damage": 0.002, "kill": 3.0}, only_in_mode="fist", name={"SimpleCN": "拳意"})
class Rage:
    pass

@skill(sid=9084, cooldown=1.0, cost={"rage": "full"}, name="毁天灭地")
```

- 逻辑层权威：数值记在英雄对象上。造成伤害 / 击杀时增长：包 `cl_msgcenter.SendMsg`，认 `MSG_WAR_DEALTOTALDAM` / `MSG_WAR_KILL`（`cl_warrior` 发出，发送方是攻击者；伤害量 = `cl_formula.CalDealTotalDam(消息) / 100`，即飘字的数）。
  `only_in_mode`：只在该形态内增长。`decay`：最后一次增长 `decay_delay` 秒后每秒减少（英雄对象的 `Call_Out`，0.5 秒一步）。`reset_on_death`（缺省 True）：死亡清零。
- 哪些英雄有：英雄的形态里有 `only_in_mode`，或英雄的技能（额外技能 / 形态按键 / 按键覆盖）里有花费它的。
- 花费：`cost={id: "full" | 数量}`。生成的 `CanUse` 不够就失败（日志 `GFDIAG skill logic refuse sid=… reason=resource rage 37.0 < 100.0`），Action 开头扣除（full = 扣到 0）。客户端按同步来的值本地预判（不够时这一下按 fallback 处理）。
- 同步：数值取整后变化时广播 `GS2CMonsterActionSM(英雄, 1, "gfmod:res:<id>:<值>:<上限>", 0)`（与形态、击飞同一条通道）。客户端技能栏上方画资源条（形态限定的只在形态内显示），满时变金色并提示"就绪"。
- 无敌：`fx.invulnerable(skill, time, full=False, until_skill_end=True)` → `cl_action.AttackerAddState(skill, 33060 | 1009, time × 100, 1 | 0, {})`。33060 只免伤害；1009 通用无敌（另免负面状态；它顺带设的 `PY_FLAG_EXCLUDEHATE` 只有友方 AI 读，怪物仇恨不变——之前文档写"怪物会丢仇恨"不对）。两者没有图标 / 特效，被打时飘"免疫"；只拦经 `ReceiveDamage` 的伤害，命中照算。`until_skill_end` 时技能结束（含打断）即移除。
- 不可命中：`fx.untargetable(skill_or_hero, time=3, until_skill_end=True, drop_aggro=True)`（实机第一轮：毁天灭地"应该让人物不可命中"）。
  依据：怪物的子弹 / 近战 / 范围都在逻辑层判定（客户端不上报英雄受击）；几乎所有命中节点对每个受击者调 `CheckVictimState`，`oVictim.IsNeglectAttack(oSkill)` 为真 → `VICTIM_STATE_BLOCK`：
  范围类不把他放进目标表（`crt_directpos.py:319`），射线 / 子弹当撞墙（不伤害、不发命中消息，`crt_raycast.py:239`）。原版"灵界狂潮选奖励"就是给英雄实例换 `IsNeglectAttack`（`cl_warmgr/survivorelement.py:856`，结束 `del`）。
  做法：实例上换 `IsNeglectAttack`——敌对阵营（`skill.m_Cache['Side']` ≠ 英雄阵营）的节点一律 BLOCK，自己 / 队友的治疗增益照旧；`drop_aggro` 时再设原版隐身用的 `PY_FLAG_EXCLUDEMONSTERHATE`
  （怪物取不到锁定目标、技能选人跳过他，`monsteragent.py:951/1144/1434`）。这个标志没有引用计数、而且怪物会把他从仇恨表里删掉：结束时只在身上没有原版隐身（33556 / 33576 / 33397 / 39675 / 33559）时清标志，
  并把开始时记下的仇恨条目补回原来追他的怪（同 `cl_action.CommonAddMonterHateInfo` 的写法，但不把别的怪拉过来）。多份叠加按引用计数，最后一份撤销才还原。
  不拦不经命中节点的伤害（持续伤害、场景伤害、直接改血）：要连这些一起免请同时 `fx.invulnerable`（毁天灭地两个都加）。日志 `GFDIAG fx untargetable hero=… hate_saved=…` / `untargetable-end … why=expire|skill_end hate_restored=…`。
- 日志：逻辑层 `GFDIAG res register id=rage max=100 … heroes=[540]`、`GFDIAG res change hero=… id=rage 99.2 -> 100.0 / 100 why=damage`（满、清零、花费、死亡时记）、`GFDIAG fx invulnerable hero=… state=33060 time=5.00`；客户端 `GFDIAG res sync id=rage value=100/100`。

## 原版 E / Q 的 HUD

英雄（形态外的按键覆盖，或任一形态的按键表 / 退出键）占用了 E / Q 时，隐藏原版 HUD，换成 mod 技能栏：

- E 组：`HeroCtrlMgr.heroSkillTran`（`PC_Panel_war/hero_skill_1`）。
- Q 组：`PC_Panel_war/lay_skill/lay_grenade/button_grenade`（`WarPanelManager.instance.warPanelInstance.transform.Find`），只关按钮、保留槽位，同排的武器副技能 / 冲刺图标不挪位。
- 原版没有代码会重新打开它们（面板动画只写 localPosition）；面板每局重建，所以每帧检查一次，不是这个英雄时还原。日志 `GFDIAG mode hud-hide E (hero_skill_1) hero=540`、`hud-hide Q`。
- mod 技能栏：形态外只显示 E（变身），形态内显示形态的按键技能与资源条（退出键与"只吃掉"的绑定不画）。
  格子里的按键名 / 冷却数 / 充能数与资源条标签是旧版 UGUI Text：字体只用动态字体（位图字体会被放大成满屏色块，实机出过；mod_ui.md §7），改内容经 `UiKit.SetText`（超过屏幕高度 25% 就隐藏，`GFDIAG ui text-oversize`）。

## 形态与按键覆盖（`@mode`、`@hero(modes=, keys=, default_mode=)`）

```python
@mode(id="fist", enter=9090, exit_key="F",
      forbid=["fire", "reload", "switch_weapon", "aim", "weapon_skill", "grenade", "drop_weapon"],
      keys={"Mouse1": 9081, "LeftShift": {"skill": 9083, "fallback": "vanilla"}, "E": 9082},
      show={"enter": [{"do": "weapon_down", "time": 0.15}], "exit": [{"do": "weapon_up", "time": 0.25}]})
class FistStance:
    pass

@hero(sid=540, name="拳师", model="assets/pugilist", slots={"Career": 9090, "Throw": 9084}, modes=["fist"], keys={"E": 9090, "Q": None})
```

（上面是带切换技能的写法；示例拳师现在是常驻形态，见下面「缺省形态」。）

- `enter`：进入 / 退出的**切换技能**（一个普通的 `@skill`）。形态外按它绑定的键（这里是英雄 `keys` 里的 E）进入；形态内按 `exit_key` 放同一个技能，逻辑层按当前状态切换。
- `keys`：形态内的按键 → 技能。键可以是原版已占用的 `Mouse0 / Mouse1 / E / Q / LeftShift / F / R`（按玩家当前键位设置，`SettingManager.GetMySettingVal`），也可以是普通额外键。
  值是 SID，或 `{"skill": SID, "fallback": "swallow" | "vanilla"}`：技能此刻不能放（冷却、被禁止、别的 mod 技能在放）时，`swallow` 仍吃掉这个键，`vanilla` 交还原版（冲天拳冷却时 Shift 照常冲刺）。
- `forbid`：形态内禁止的原版操作：`fire / reload / switch_weapon / aim / weapon_skill / grenade / dash / jump / drop_weapon`。
  不写 `switch_weapon` = 形态内可以切枪：进形态时收了枪（enter 里有 `weapon_down`）的话，加载器推迟原版的举枪动作、退出时补做（见「按主武器的输出定量」里"形态内切枪的客户端"），
  按主武器定量的技能（声明式 `damage`）下一次施放就按切到的那把。示例拳师不禁切枪。
- 英雄 `keys`：形态外的按键覆盖；值为 `None` 表示只吃掉这个原版键（mod 英雄本来就没有原版 E / Q）。形态内只有形态的按键表与退出键生效，额外技能键（`extra_skills`）只在形态外生效。
- 形态的 enter 技能、按键里的技能、英雄 `keys` 里的技能自动加进英雄的技能列表。`@skill` 的 `key` 可以不写（只经形态 / 按键覆盖绑定）。
- 退出键 F 与原版"交互"冲突：**面前有可交互对象（`TriggerManager.instance.CheckOP()` 为假，即会出现交互提示）时 F 照常交互，否则 F 退出形态**。退出键可在 `@mode(exit_key=...)` 改。

### 缺省形态（常驻形态，`@hero(default_mode=)`，加载器 0.6.0 起）

```python
@mode(id="fist",                                       # 不写 enter：没有切换技能，也不能写 exit_key
      forbid=["fire", "reload", "aim", "weapon_skill", "grenade", "drop_weapon"],
      keys={"Mouse0": 9091, "Mouse1": 9081, "LeftShift": {"skill": 9083, "fallback": "vanilla"}, "E": 9082, "Q": 9084},
      show={"enter": [{"do": "weapon_down", "time": 0.15}, {"do": "hand_anim", "state": "Enter", "fade": 0.05}]})
class FistStance:
    pass

@hero(sid=540, name="拳师", model="assets/pugilist", slots={"Career": 9081, "Throw": 9084}, modes=["fist"], default_mode="fist")
```

- `default_mode`：必须是这个英雄 `modes` 里的一个。英雄进入场景后、复活后自动进入；死亡 / 离场时照旧退出（禁止规则成对），之后自动重进。
- `@mode` 的 `enter` 可以不写：这样的形态没有切换技能，**只能**作挂它的英雄的 `default_mode`（挂在别的英雄上、或没有任何英雄拿它当缺省形态都报错），也不能写 `exit_key`。
  client.json 里这种形态不带 `enter` 键（不塞假 SID）；英雄条目带 `default_mode`，据此 `min_loader` 推算为 0.6.0。
- 带 `enter` 的形态也可以作缺省形态：开局就在形态里，按退出键退出后不自动回去（再放切换技能进入；死亡 / 换关后重新进入）。
  英雄另有别的切换式形态时，从那个形态退出回到缺省形态（逻辑层 `_mode.toggle`、客户端 `ModeLogic.Toggle` 同一条规则）。
- 三层同一套校验：SDK 构建期（`extract._hero_default_mode / _mode`、`build._check_modes`）、运行时（`_hero.py` / `_mode.prepare`）、加载器扫描（`ModeLogic.CheckHero / Orphan / Check`）。

**逻辑层挂点**（只读反编译源码，`decompiled_data1_full/clientlogic`）：

- 进场：`cl_hero.CBaseHero.EnterScene`（`cl_hero/__init__.py:1391`）之后。它由 `CSceneObject.Goto`（`cl_world.py:351-366`）在每次 Goto 末尾调用——换场景时 Goto 先 `LeaveScene`（`:348`，形态在这里退出）再进新场景；
  同一场景内的 Goto 也会调，已在形态里时 `enter` 直接返回（不重复 Forbid / 广播）。死着进场不进入（`IsDead`，`cl_warrior.py:2256`），等复活。
- 复活：`cl_hero.CBaseHero.OnRelife`（`cl_hero/__init__.py:1806`）之后。`CWarrior.Relife`（`cl_warrior.py:1580`）在清死亡标记、发 `GS2CRelife`（`:1597`）之后调 `OnRelife`（`:1603`），
  其中 `CWarrior.OnRelife`（`:1623`）解除死亡 / 濒死禁止；倒地被救起（`rescueelement.py:187`）与各种复活（`pvedieelement.py:327/367/374/405` 等）都走 `Relife`。
- 两个挂点都只在英雄类上（怪物、随从不经过），用现有的 `_hooks.wrap`；日志 `GFDIAG mode enter hero=… id=… why=enter-scene|relife|default`。

**客户端时点**（不依赖逻辑层广播的先后；IDA 地址来自现有 IDA 数据库，它与当前游戏二进制不是同一份，见 `research/custom_skeleton.md` 第 13 节）：

| 时点 | 补丁 | 做什么 | 依据 |
|---|---|---|---|
| 出生视图建好（进局、换关重建英雄） | `OC1stPlayer.BornView` 后置（`ModeOnBorn`） | `Rearm("born")`：先按"视图已重建"退出，再进入 | `s2cnetaddobject.MakeHeroAddPacket` 0x1806bbd10 对本机英雄先 `MainManager.InitHero`（0x1806bc324 → `HeroCtrlMgr.SetHeroCtrl`：建技能手 `HeroHandSkinCtrl.StartHero`、`CharacterMotionManager.StartHero`），再同步调 `NewPlayerObject.BornView`（0x1806bc0ef）→ `OC1stPlayer.BornView` 0x180e236a0（`PropDescChange` 建武器、`HeroMotionCtrl.SwitchCurWeapon` 拔出）。所以这个后置点上技能手与武器视图都在 |
| 换关加载完成 | `HeroCtrlMgr.WarLevelLoadOKView` 后置 | 原有的 `Clear("level")` 之后 `EnterDefault("level")` | 它与出生视图谁先谁后没有核实；两个点各自"先退出再进入"，后到的那个把进入步骤对着当时的视图重跑一遍 |
| 复活视图开始 | `HeroCtrlMgr.RelifeViewStart` 后置 | 原有的 `Clear("relife")` 之后 `EnterDefault("relife")` | `RelifeViewStart` 0x180df47c0 内部先 `NewPlayerObject.RelifeView`、`CharacterMotionManager.StateRelife`、`ForbidManager.ClearAll`，后置点在这之后 |
| 死亡 | `HeroCtrlMgr.BeKillView` 后置 | 照旧 `Clear("die")` | — |

- 进入条件是纯函数 `ModeLogic.DefaultSkip`：没有缺省形态 / 本地英雄对象还没有 / 死着 → 不进（记日志）。
- 幂等：`ModeState.Set` 对相同状态直接返回，逻辑层随后的 `on` 广播不重跑进入步骤。缺省形态自己的 `off` 广播不处理（`ModeLogic.Sync`）：逻辑层只在死亡 / 离场 / 被别的形态替换时发它，
  前两种客户端有自己的时点，第三种紧跟着另一个形态的 `on`——这样换关时迟到的 `off` 不会撤掉已经重新进入的缺省形态（日志 `mode sync-keep`）。
- 举枪：出生视图里的 `SwitchCurWeapon` 不在属性同步里、不被推迟，枪先拔出、随即由进入步骤的 `weapon_down` 收起；之后的切枪 / 捡枪换手持走 `PropCurWeaponChange`，由原有的"形态内推迟举枪"盖住。
  "视图已重建"的原因集合只有一处（`ModeLogic.ViewRebuilt`：born / relife / level / out-war）：收枪的持有者清空、推迟的切枪丢掉。
- **离线通过**：运行时 `test_mode.py`（进场进入、同场景 Goto 幂等、死亡退出、死着进场不进、复活重进、离场退出、换场景重进、没有 enter 的形态、各项报错）、
  SDK `test_skill.py`（提取、client.json、`min_loader` 0.6.0、报错）、loader.tests（解析、`CheckHero / Orphan / DefaultSkip / Toggle / Sync / ViewRebuilt`）。
- **未实机验证**（都要看日志确认）：
  1. 进局：`GFDIAG mode default id=fist why=born enter … hand=True motion=True`，随后 `mode enter id=fist … holstered=True`、`hand-anim play state=Enter … at=mode-enter`；不应出现 `mode step weapon_down` 的报错或 `hand-anim … inactive / no-animator`。
  2. 换关：`mode default … why=born` 与 `why=level` 各一行（先后顺序待确认），最后停在形态里、枪收着。
  3. 复活：`mode state=- why=relife` 后紧跟 `mode default … why=relife enter`；复活后枪是否被游戏随后又举起来（`StateRelife → BackToNormal` 之后有没有异步的举枪）待确认。
  4. 开局的举枪—收枪之间是否看得出枪闪一下；初始武器若在出生视图之后才经属性同步到手，是走 `mode switch-weapon deferred`（枪保持收起）还是先显示出来，待确认。
  5. 逻辑层：`runtime.log` 里 `GFDIAG mode enter hero=… id=fist why=enter-scene`（每关一次）、死亡 `mode exit … why=die`、复活 `why=relife`。

**逻辑层（权威）**：

- 形态状态记在英雄对象上（`_gfmod_mode`），enter 技能的 Action 里切换；死亡（`CWarrior.Die`）与离开场景（`CWarrior.LeaveScene`，换关）时自动退出。
- 禁止：每个形态登记一条自己的禁止规则（`cl_forbid.g_Rule2Forbid` 新行，号 19000 起），进入时 `Forbid`、退出时 `UnForbid`。开火的权威判定就在这里：`cl_perform/attack.py` 的 `CanUse` 在 `FORBID_ATTACK` 下返回失败，逻辑层不结算这一枪。
- 形态技能（`keys` 里的）生成的 `CanUse` 先查英雄在不在这个形态里，不在就失败。
- 状态变化广播：`GS2CMonsterActionSM(英雄, 1, "gfmod:mode:<id>:<0|1>", 0)`（与击飞同一条通道，场景里所有客户端都收到）。

**客户端（加载器）**：

- 状态：本地放出 enter 技能时先切换，逻辑层的广播随后确认（以它为准）；死亡（`HeroCtrlMgr.BeKillView`）、复活（`RelifeViewStart`）、换关（`WarLevelLoadOKView`）、离开战斗（`OutWarClear`）时退出。
  有缺省形态的英雄在复活 / 换关的同一个点上紧接着重新进入，并在出生视图建好时从头进入（见上面「缺省形态」）。
- 客户端禁止：形态内每帧 `ForbidManager.AddOPForbid(HeroID, "gfmod.mode", 类型)`（同一个 key 已有就直接返回；死亡 / 复活 / 离开战斗时游戏会 `ClearAll`，所以要每帧补），退出时 `DelOPForbid`。
  类型（与逻辑层同一张表 `_skillspec.MODE_FORBID`，每项覆盖原版"谁在查"的全部类型）：fire 1001/1034、reload 1002/1030、switch_weapon 1004/1023、
  aim 1007（开镜 9999 / 机瞄 9997 的 `m_CheckForbid`，`attack/p9999.py:49`、`p9997.py:47`；逻辑层开镜判定 `herostatus.py:56`）、
  weapon_skill 1014/1019（右键武器技能 57 个查 1019 `FORBID_MINOR`，如 `attack/p9198.py:337`；1014 只有 `p9094`）、grenade 1010、
  dash 1022/1033（冲刺 1310 查 1022 `FORBID_UNIONPF`，`careerpf/p1310.py:471`；1033 是 `crowdctrl.py:241` 冲刺位移状态）、jump 1011、drop_weapon 1025。
  以前客户端把 1019 同时挂在 aim 下（只禁开镜会连武器技能一起禁），逻辑层 dash 只有 1033、weapon_skill 只有 1014（对冲刺与绝大多数武器技能不生效）；现在两层同一张表（`platform_spec.json` 的 `mode.forbid`，加载器 `Spec.Mode.Forbid`，`test_platform_spec` 核对）。
  不禁 1013（`FORBID_USECAREERPF`）：mod 技能的表行 FobidType 是 1013，禁了会把自己的技能也挡住。
- 原版输入的拦截：PC 键盘 / 鼠标都经同一个分发器（`GameManager.LateUpdate → DYInputManager.LateUpdate → DYKeyFun.Update`），在 LateUpdate 里分发，晚于加载器 `SkillTicker.Update`。
  所以按下的那一帧加载器先定好"这一下交给谁"，再由各动作入口的前缀读这个决定（up 沿用同一个决定）：

| 动作 | 前缀拦截的入口（都没有重载） | 原版禁止检查 |
|---|---|---|
| 开火（Mouse0） | `WeaponShotBaseLogic.OnFire()` / `OnEndFire()` | 1001（`ShootCanAttack → IsForbidBySkill`） |
| 右键（开镜 / 武器技能） | `WeaponShotBaseLogic.OnSecondaryDown()` / `OnSecondaryUp()` | 开镜 1007，武器技能多为 1019；没有绑定时按当前武器的右键分别查 aim / weapon_skill（见下） |
| E 主技能 | `PCWarPanelManager.OnStartActiveSkills()` / `OnButtonUpActiveSkills()` | 1013（careerpf 里有 FobidType=0 的行挡不住，所以必须前缀） |
| Q 投掷 | `PCWarPanelManager.OnThrowGrenadeDown()` / `OnThrowGrenadeUP()` | 1010 |
| Shift 冲刺 | `PCWarPanelManager.OnStartUnitSkills()` / `OnEndUnitSkills()` | 1022 |
| F 交互 | `TriggerManager.OPDown()` / `OPUp()`（交互真正在 OPUp 执行） | 1008 |
| R 装填 | `UIScript.PCWP_Hotkey_logic.FillBulletSkill()` | 1002 |
| 切枪（数字键 / 滚轮 / 切上一把） | `HeroAttackCtrl.OnSwitchWeapon(int, bool)` | 1004 |

  右键没有 mod 绑定时：原版 `WeaponShotBaseLogic.OnSecondarySkillDown`（`0x18140a3a0`）取当前武器 `ItemData.ItemSkillInfo[0].SecondaryHitSkill`，等于
  `HeroAttackCtrl.SightSkillSID = 9999` / `IronSightSkillSID = 9997`（`HeroAttackCtrl..cctor 0x1811d6ec0`）就开镜，否则放武器技能；加载器读同一个字段（`SecondaryKind.cs`），
  开镜只看 forbid 里有没有 aim、武器技能只看 weapon_skill（`ModeLogic.SecondaryOf / VanillaAllowed`）；读不到时任一禁止即拦。日志 `mode gate … blocked by=mode:aim|mode:weapon_skill`。
  进入形态时还调 `HeroAttackCtrl.ReleaseFire()`（停掉按住的连射）与 `CancelAllSight()`（退出开镜）。
  不要拦 `PCWP_Hotkey_logic.StartActiveSkills / StartUnitSkills / ThrowGrenadeDown / ThrowGrenadeUP`：它们和别的方法共用同一段代码（同一个 RVA），拦了会波及另一个方法。
- 表现：形态的 `enter / exit` 时间线不依赖技能对象（收枪 / 抬枪直接调 `HeroMotionCtrl.AllDown_MianWeapon / AllUp_MianWeapon`，FOV、顿帧照常；震屏需要技能对象，这里跳过）。
  `enter` 里收了枪时形态是收枪的持有者（「表现的持有者」）：形态期间技能自己的 `weapon_up` 不抬枪（不然放一个技能就把枪抬起来了），退出形态时才抬；
  `enter` 里的 `fov` 缺省保持到退出形态（`until="exit"`），`exit` 里的 `fov` 只能写秒数（缺省 0.3 秒）。

**日志**：

- 逻辑层：`GFDIAG mode register id=… enter=…|- rule=19000 …`、`GFDIAG mode enter hero=… id=… why=toggle|enter-scene|relife|default`、`GFDIAG mode exit … why=toggle|die|leave-scene`、形态外放形态技能被拒 `GFDIAG skill logic refuse sid=… reason=not-in-mode(...)`。
- 客户端：`GFDIAG skill bind hero=… mode=fist keys=Mouse1(Mouse1)=9081,LeftShift(LeftShift)=9083/vanilla,…,F(F)=9090/exit`；
  每次按下 `GFDIAG skill press key=… action=… decision=Fire|Swallow|Vanilla|Exit why=…`；原版入口被挡 `GFDIAG mode gate action=… down|up blocked by=press:…|bind|mode`；
  状态 `GFDIAG mode state=fist why=predict|server|die|relife|level|out-war|born`、`GFDIAG mode enter id=… forbid=[…] holstered=True`；
  缺省形态 `GFDIAG mode default id=… why=born|level|relife enter|skip=no-hero|dead current=… hand=… motion=…`、`GFDIAG mode sync-keep id=…`。

### 形态准星（`@mode(crosshair=...)`）

形态里换掉原版武器准星（收了枪，原版准星没有意义）：进入形态时隐藏原版准星、显示 mod 准星，退出（含死亡 / 复活 / 换关 / 离开战斗）时还原。只有客户端用：
`gfmod build` 逐项校验、补齐缺省值后写进 client.json 的 `modes[].crosshair`；运行时的 `@mode` 只收下这个参数（必须是字典；`pips` 样式另按同一份规格校验一遍），逻辑层不用它。

```python
@mode(id="fist", enter=9090, keys={"Mouse0": 9091, ...},
      crosshair={"style": "ring", "skill": 9091, "segments": "charges", "size": 22, "gap": 10, "spread": 6, "empty": "both"})
```

| 参数 | 缺省 | 含义 |
|---|---|---|
| `style` | `"ring"` | 样式：`ring` 中心点 + 外圈分成 N 段弧（本表）；`pips` 中心点 + 正下方横杠上的一排充能段（见下「pips 样式」） |
| `skill` | 必填 | 绑定的技能，必须是这个形态 `keys` 里绑定的技能 |
| `segments` | `"charges"` | `"charges"` = N 跟随技能**当前**的充能格数（觉醒 / 秘卷改了格数就跟着变）；或 1–12 的固定格数（技能格数更多时多出来的不显示） |
| `size` / `thickness` | 22 / 2 | 圆环半径 / 线宽（1920x1080 下的像素，随分辨率缩放；8–80 / 1–8） |
| `gap` | 8 | 相邻两段之间的空隙（度，0–30；只有一段时是整圈） |
| `dot` | 3 | 中心点直径（0 = 不画；0–12） |
| `outline` / `outline_color` | 1 / `"#000000A0"` | 描边宽度（0–3）与颜色 |
| `color` | `"auto"` | 亮段与中心点颜色；`auto` = 玩家在设置里选的原版准星颜色（`SightPanelManager.GetDefaultColor`），读不到用浅黄白 |
| `empty_color` | `"#FFFFFF38"` | 没充能的底槽 |
| `spread` / `recover` | 5 / 0.15 | 开火时圆环外扩的像素（0–30，连发叠加、上限 1.6 倍）与收回时间（秒，0.02–1） |
| `hit` / `hit_color` | True / `"auto"` | 命中时中心点闪光放大 + 四个斜向命中角标；`auto` = 原版命中准星颜色 |
| `empty` / `warn_color` | `"both"` / `"#FF5040"` | 没有充能时按键的反馈：`shake` 左右抖动、`flash` 变警示色、`both`、`none` |

颜色写 `"#RRGGBB"` 或 `"#RRGGBBAA"`。

**pips 样式**（`style="pips"`）：中心一个带细描边的小圆点；正下方一条细横杠（两端各一个小圆点）；横杠中间并排 N 段斜切的小段，**每段 = 绑定技能的一格充能**
（与圆环同一个数据来源：`segments="charges"` 跟随客户端 `GetCD` 的实时读数与同步的 `MaxCover`）。参数分三组（`dot` / `bar` / `pips`，各是一个字典），长度是 1920x1080 画布的单位：

```python
crosshair={"style": "pips", "skill": 9091, "segments": "charges",
           "dot": {"size": 6, "outline": 1.0, "color": "#3CD2FF"},
           "bar": {"length": 256, "thickness": 2.0, "offset": 70, "end_dots": 5, "color": "#BFEFFF73"},
           "pips": {"shape": "chevron", "width": 26, "height": 10, "spacing": 4, "arc": 5, "outline": 1.0, "glow": 0.6,
                    "lit": "#3CD2FF", "dim": "#3CD2FF33", "recharge": "#3CD2FFA0"},
           "hit": True, "empty": "flash"}
```

| 参数 | 缺省 | 范围 | 含义 |
|---|---|---|---|
| `segments` | `"charges"` | 1–8 | 同圆环；pips 最多 8 段（跟随充能格数时夹到 8） |
| `dot.size` / `dot.outline` | 6 / 1 | 0–16 / 0–3 | 中心点直径（0 = 不画）/ 描边宽度 |
| `dot.color` | `"#3CD2FF"` | 颜色 / auto | 中心点颜色（亮青蓝） |
| `bar.length` | 256 | 0–270 | 横杠全长 = 两端圆点的中心距（0 = 不画横杠与端点）；上限是 1080 画布高度的 25% |
| `bar.thickness` | 2 | 0–6 | 横杠线宽（0 = 只画两端圆点）。横杠分左右两半，从最外一段外沿 + 4 画到端点，不穿过各段 |
| `bar.offset` | 70 | 16–200 | 横杠在中心下方多远 |
| `bar.end_dots` | 5 | 0–12 | 两端圆点直径（0 = 不画） |
| `bar.color` | `"#BFEFFF73"` | 颜色 / auto | 横杠与端点（淡青、半透明） |
| `pips.shape` | `"chevron"` | `chevron` / `slant` / `rect` | 每段的形状：朝右的箭形（右端尖、左边内凹）/ 向右倾的平行四边形 / 小圆角矩形 |
| `pips.width` / `pips.height` | 26 / 10 | 4–60 / 2–30 | 每段的宽 / 高 |
| `pips.spacing` | 4 | 0–40 | 相邻两段的间距 |
| `pips.arc` | 4 | -20–20 | 弧：最中间比最外两段高多少（按抛物线 arc × (1 − (x / 最外一段的 x)²) 排开，最外两段压在横杠上；负数 = 中间低；1–2 段时都在横杠上） |
| `pips.outline` | 1 | 0–3 | 各段、横杠与端点的描边宽度 |
| `pips.glow` | 0.6 | 0–1 | 亮段柔光的强度（0 = 不发光） |
| `pips.lit` / `pips.dim` / `pips.recharge` | `"#3CD2FF"` / `"#3CD2FF33"` / `"#3CD2FFA0"` | 颜色 / auto | 可用的整发（亮、带柔光）/ 没充好（暗、半透明）/ 正在恢复的下一段的填充 |
| `hit` / `hit_color` | True / `"auto"` | | 同圆环：命中时中心点闪光放大 + 四个命中角标（紧贴中心点外面） |
| `empty` / `warn_color` | `"flash"` / `"#FF5040"` | | 没有充能时按键：`flash` 整条（横杠、端点、各段）闪警示色；`shake` / `both` / `none` 同圆环 |
| `outline_color` | `"#000000A0"` | | 全部描边 |

- **颜色**：缺省是明确的亮青蓝（不看原版准星颜色）；`dot.color`、`bar.color`、`pips.lit / dim / recharge` 写 `"auto"` = 玩家设置里的原版准星颜色的 RGB、不透明度沿用这一项缺省值的
  （`pips.dim` 写 auto 就是原版颜色 × 0x33 的不透明度）；`hit_color` 的 auto 同圆环（原版命中颜色）。圆环的 `size / gap / spread / recover / color / empty_color` 等不能写在 pips 上（报"没有参数"）。
- **每段的显示**（`CrosshairModel.PipStates`，与圆环的外段同一规则）：前 `left` 段亮（整发），其余暗；恢复进度只画在**下一个将被点亮的那一段**（第 `left` 段），从左往右填，
  满了那一段点亮、进度移到下一段；满仓时不画。只看剩几格与进度，与每格恢复时间的具体数值无关（`loader.tests` 按 0.8 / 2.5 / 6 秒连发核对显示相同）。
- **反馈**（状态机 `CrosshairFx.Charges`：比较前后两帧的可用格数，只认实际读数，不按按键预测）：
  - 开一枪（可用格数少了）：少掉的那一段——**最右边的亮段**——收缩着暗掉：`ShrinkTime` 0.22 秒内缩小到 1 − 0.35 再弹回（sin 包络），亮度按 (1 − t/T)² 淡到暗；同一帧开始画它的恢复进度；
  - 充满一格：那一段闪一下（泛白、放大 18%，`PopTime` 0.25 秒）；
  - 空仓按键：沿用 `empty`（pips 缺省 `flash`：整条闪红 0.3 秒）；
  - 命中：不变（中心点闪光 + 四个命中角标）；格数上限变了（觉醒 / 秘卷加格）不算开火也不算恢复。
- **按技能状态切换**照旧：`{"default": pips, "while": {...}}`，倍率数字在中心点之上、箭头在之下（`CrosshairLayout.CenterOuter`：pips 是命中角标的外沿，约 13 单位；横杠在 ≥ 16 单位以下，碰不到），
  蓄力进度环套在中心点外面；`base` 的 `dim` / `keep` / `hide` 对整个 pips（中心点、横杠、各段）同样生效。
- **版面**（纯函数 `CrosshairLayout.PipCenter / BarHalf / Plan / PipsFit`，`ModCrosshair` 按 `Plan` 的路径、尺寸、位置建节点）：每段贴图 = 段 + 四周 8 单位（柔光 6 + 抗锯齿），
  同一张形状贴图（按多边形的有符号距离画，4 倍采样）给底槽 / 亮段 / 恢复填充用，另有向外扩 `outline` 的描边、向外 6 单位平方衰减的柔光。
  **适配**：整个准星（中心点 / 命中角标、横杠与端点、各段含柔光，按图层框量）不超过**屏幕较短边的 25%**；超了就把横杠与各段（尺寸、位置一起）乘 k 缩小（中心点不缩），k 取放得下的最大值。
  HUD 画布宽高各占一半匹配，21:9 上单位更大：示例在 16:9 的任何分辨率 k = 1，3440x1440 约 0.87。分辨率变了按新的 k 重摆（不重建），日志 `crosshair pips-fit`。
  `loader.tests` 在 1280×720、1920×1080、2560×1440、3440×1440、2560×1080、3840×2160、1280×1024、1024×768 下，对示例、参数上限（8 段、段 60×30、间距 40、弧 ±20、横杠 270、端点 12）逐个 N = 1..8 断言。
- **单一数据源**：pips 的参数表（范围、缺省值、颜色、可写 auto 的项、形状、分组、最多段数、`empty` / `hit` 缺省）在 `skillspec.CROSSHAIR_* / PIPS_*`，
  SDK 构建（`extract._crosshair` 调 `skillspec.check_crosshair_pips`）、运行时 `@mode`（`_mode.collect` 调同一个函数，写错在逻辑层同样报错）、加载器（`CrosshairModel.CheckPips`，读生成的 `Spec.Crosshair`）同一份；
  `sdk/tests/test_platform_spec.py` 的 `COPIES` 逐项核对。需要加载器 ≥ 0.4.0（功能表 `modes[].crosshair.style` / `default.style` = `pips`）。

**按技能状态切换**：`crosshair` 也可以写成 `{"default": 上面这种圆环, "while": {"<SID>:aim" | "<SID>:charge": {...}}}`——常驻的是 `default`；按住某个技能时换上对应的那一项，松开 / 取消（含死亡、开界面导致的取消）即回到常驻的
（写了 `until="land"` / `"end"` 的那一项松开释放后还会保持一段，见下面「松手后保持」）。
`<SID>:aim` = 有 `aim=` 的技能按住瞄准，`<SID>:charge` = `hold=True` 的技能按住蓄力；SID 必须绑在这个形态的 `keys` 里。旧的单个圆环写法照旧（输出不变）。

```python
crosshair={"default": {"style": "ring", "skill": 9091, "segments": "charges"},
           "while": {"9082:aim": {"style": "value", "value": "slam_mult", "format": "{:.0f}", "scale": 100, "ticks": 5, "color": "#FF8A2A", "full_color": "#FFE2A0",
                                  "until": "land"},          # 松手后在空中一直显示这一次的倍率，落地才回到常驻圆环
                     "9081:charge": {"style": "progress", "color": "#FF8A2A", "full_color": "#FFE2A0"}}}
```

| 参数 | 缺省 | 含义 |
|---|---|---|
| `style` | 必填 | `value`：中心上方一个数 + 下方左右对称的箭头；`progress`：按蓄力比例填充的进度环 |
| `value` | value 必填 / progress 可选 | 显示的数：**这个技能的仪表量**（`@skill(gauges=)` 的名字，见「仪表量」）。客户端每帧按同一条曲线现算（本机预测，不走网络）；progress 写了就在环上方显示这个数 |
| `format` / `scale` | `"{:.0f}"` / 1 | 数的格式（Python 写法：只能一个 `{}` / `{:.Nf}`（N 0–3）/ `{:d}`，前后可带文字，≤ 24 个字符；舍入同 Python 的五成双）；显示前乘的倍数（1.5 倍显示成 150：`scale=100`） |
| `font_size` | 34（progress 26） | 数的字号（1080p 像素）。字体用游戏的美术字 `Art_font SDF`，取不到用正文字体 |
| `ticks` | 5 | value：每边几个箭头（0–8；0 = 不画）。点亮规则见下 |
| `size` / `thickness` | 30 / 3 | progress：进度环的半径 / 线宽（比常驻圆环大一圈，套在外面） |
| `base` | `"dim"` | 这期间常驻圆环：`dim` 变淡（不透明度 0.35，手炮的发数仍看得见）/ `keep` 照常 / `hide` 隐藏 |
| `until` | `"release"` | 什么时候离开：`release` 松开 / 取消即离开；`land` 松开释放后**数定格**、一直显示到这次施放落地（技能的最后一个位移节点结束）；`end` 一直显示到技能结束。见下「松手后保持」 |
| `color` / `full_color` | `"auto"` / `"#FFF2C8"` | 平时的颜色（`auto` = 原版准星颜色）/ 到顶时的颜色 |
| `empty_color` / `outline` / `outline_color` | `"#FFFFFF38"` / 1 / `"#000000A0"` | 没点亮的箭头 / 进度环底槽；描边 |

- **到顶**：value 的数到了仪表量曲线的最大值、progress 蓄满。刚到顶时闪一下（value：数放大 22% 并泛白、箭头发光；progress：一圈光向外扩散），随后保持 `full_color` 并缓慢脉动；掉下来再到顶会再闪（`CrosshairCue`）。
- **箭头的点亮**：t = 数在仪表量曲线取值范围里的位置（0..1），每边 n 个由内向外，第 i 个的亮度 = clamp(t × n − i)——连续变化、不跳；t = 0 全暗、t = 1 全亮。示例砸地 1.0 → 1.5 倍、每边 5 个：每 0.1 倍点亮一个。
- **不闪**：进形态时把每一项的图层都建好（不激活），每帧按 `SkillInput.Holding()`（此刻按住中的技能与蓄力比例，与松手时发出去的比例同一个算法）选一项（状态机 `CrosshairPicker`，按住时用 `CrosshairModel.Select`），只切换激活与常驻圆环外层 `CanvasGroup` 的 alpha，不重建；
  没有"一个都不显示"的帧（常驻圆环最多变淡）。显隐（死亡、开着界面、鼠标没锁定、俯视镜头、原版此刻在隐藏准星）对整个准星生效，与以前相同。
- **松手后保持**（`until="land"` / `"end"`）：示例砸地按住瞄准时数随离地高度实时变；松开释放后人在空中跃起、扑落，这期间准星仍显示**这一次结算用的倍率**，落地才回到常驻圆环。
  - **数定格在松开那一刻**：`SkillInput` 在松开（`InitSkill` 之前）把这个技能的仪表量算一次，同一份数既写日志 `skill gauge-predict at=release`、又交给准星定格（progress 定格蓄力比例）——
    与逻辑层放出时量一次、整次施放都用它的规则对应（见「仪表量」），之后不再随高度 / 时间变化。图层不切换、到顶提示（`CrosshairCue`）不重置：满额的 `full_color` 与脉动照旧，不会再闪一次。
  - **什么时候离开**全由本机的技能回调决定，不走网络（状态机 `CrosshairPicker`，`loader.tests` 覆盖每条转换）：

    | 事件（本机） | 离开的原因 `why` |
    |---|---|
    | `until="land"`：这次施放的**最后一个位移节点**（`WinkPos` / `JumpAttack` / `JumpCrash`）结束（节点结束回调；砸地 = 扑向落点 `Dive` 结束，紧接着就是落地冲击 `Impact`） | `land` |
    | 技能结束（`m_SkillEnd`；`until="end"` 只等这一项） | `end` |
    | 打断（`m_SkillHalt`、被新技能打断） | `halt` |
    | 自己死亡（`playerProp.Dead`，每帧看；死亡时技能被打断记 `halt`、形态随之退出记 `off`，哪个先到记哪个） | `dead` |
    | 又按住了 `while` 里有声明的技能（同一技能再按住也算：换回实时的数） | `other-hold` |
    | 超时（技能过了收尾秒数没结束，见「技能的最长时长与超时」）/ 退出形态（含死亡、换关、离开战斗时的自动退出） | `timeout` / `off` |
    | 松开后 `InitSkill` 被拒（冷却 / 禁止）/ 放出了却没建起施放 | `refused` / `no-run` |

    保持按**施放对象**认：`InitSkill` 同步执行技能委托时建起本机施放（`ModSkills.OnAction`，节点开始之前），保持就归属到它；别的施放（旧的同号施放）的节点 / 结束不影响。
    位移节点结束后靠动量（`carry_*`）继续飞的那一段不算（落地 = 受控位移结束）。没有位移节点的技能写 `until="land"` 构建时报错（用 `end`）。
  - 为什么是 `until` 而不是新的阶段键（如 `"9082:cast"`）：松手后显示的就是按住时那一项、那一个数的延续——同一套外观、同一个图层，单独一个阶段键要把外观再抄一遍，
    切换时到顶提示会重置（满额再闪一次），而且仍要另一个参数说明"到落地还是到结束"；`while` 说什么时候开始、`until` 说什么时候结束，读起来就是一句话。
- 校验：SDK 逐项校验、补缺省（`extract._crosshair_state`），构建时再跨声明核对本 mod 的技能有没有那个阶段、`value` 是不是它的仪表量、`until="land"` 的技能有没有位移节点（`build._check_crosshair_states`）；
  加载器载入时同一套规则再查一遍（`CrosshairModel.Check`，含别的 mod 的技能）。`until` 的取值与位移节点的种类两边同值（`_CROSSHAIR_UNTILS` / `skillspec.DISPLACEMENT_KINDS` 与 `CrosshairModel.Untils` / `LandKinds`，SDK 测试核对）。
- 画法（原创，不用贴图资源）：数是 TMP 文字 + 偏移的黑色投影 + 背后一块柔光（运行时生成的柔边圆角矩形）；每个箭头是两条短杠（运行时生成的圆角杠贴图）在尖端相接、尖朝外，底下一层描边、外面一层柔光；进度环沿用圆环贴图与 `Radial360` 填充。

显示：外圈分段**只表示可用的整发**——前 `left` 段亮、其余暗，每开一枪整整暗掉一段；恢复进度单独画成外圈内侧一条更细、更暗的弧，
位置在"下一个将被点亮的那一段"，从 0 填到 1，满了就消失并点亮那一段（短暂提亮）；满仓时不显示。打空时外圈全暗、中心点也变暗。
（实机第一轮之前恢复进度画在外段本身上：上一格已恢复七成时再开一枪，看起来像"只少了 1/4"。）显示只看剩几格与进度，不依赖每格恢复时间的具体数值。

**数据**：与 mod 技能栏同一个来源，不另开通道。冷却 = `CoolDownManager.GetCD` + `GetCacheRemainTime` + `GetSumTime` 的实时读数（`SkillInput.Clock`，充能技能）/ `GetCD`、`GetSumTime`（单格技能），每格冷却 = 技能行的 `cooldown`（含觉醒修正）；
格数上限 = `SkillInput.MaxCharges`：客户端技能属性同步过来的 `MaxCover`（`ItemPropCache.GetPropByItem(施放实例号).MaxCover`，原版 E 技能 HUD `HeroSKillLogicBase.RefreshViewSkillMaxCover` 同一个读法；
逻辑层的觉醒 `AttrChange` 与秘卷 `CommonChangeCareerPerformAttr` 都改在这个属性上），没有时用技能行的 `charges`。技能栏的格数、本地能否施放也改用它，三者一致。
开火（`SkillInput.Fire` 里 `InitSkill` 成功）、空仓（按下时 `CanFire` 拒绝、原因 `cooling`）、命中（本地施放的节点命中回调，霰弹另有本地弹丸判定命中）由加载器转给准星。

**原版准星的显示机制（IDA）**：`HeroEquipWeapon.SwitchSight(位置, 武器, 外形, …)` 按武器外形取皮肤准星号（`PCWeaponInfoManager.GetWeaponSkinSightID`），实例化
`Res/UI/War/Prefabs/Sight/Panel_Sight<号>`（脚本 `Sight_logic`），改名 `Panel_Sight_<号>_<位置>`、挂在 `HeroEquipWeapon.m_SightParent` 下（= `CUIManager.SightCanvas` 的 transform，`StartHero` 里取），
存进 `m_weaponSightDict[客户端位置]`，别的位置的面板 `SetActive(false)`。显隐有四层：

1. `SightCanvas` 这个 Canvas 的 `enabled`：`CUIManager.SetSightCanvasActive`、`SetAllCanvasEnabled`（隐藏界面、过场等）；
2. `SightCanvas` 物体的激活：`ShowSightUI` 会 `SetActive(true)`；
3. 当前面板 Animator 的 bool `Hide`：`HideSightUI`（遍历字典全部设 `Hide = true`）/ `ShowSightUI`（当前位置的面板设 `false`）。调用者：`UISceneRule.HideWarUI / ShowWarUI`（全屏界面）、
   `SetSightParentActive`（`FakeDeadCamera` / `RelifeCamera` 死亡与复活镜头、信号轮盘、`CActionBase.Skill_SetSightActive` 部分原版技能、火球 / 天袭枪的瞄准界面）、`CGCS.Exit`（过场结束）；
   `Sight_logic.CrossHairEvent` 的 `HideCrossHair / ShowCrossHair` 只由扫描模式 `ScanManager.SetScanState` 发；收枪（`AllDown_MianWeapon`）不碰它；
4. 面板自己的 `CanvasGroup.alpha`：`Sight_logic.SetDontFireAlpha`（不能开火时的半透明，设置里的"不可开火透明度"）。

**隐藏做法**：在 `SightCanvas` 物体上挂一个我们自己的 `CanvasGroup`、`alpha = 0`。它与上面四层都正交——原版照常改它自己的状态，我们只是在外面乘一个 0；退出形态时把 alpha 设回 1（组件留着复用），
原版此刻的显隐原样生效（死亡镜头、过场、开着的界面期间退出也一致）。每帧核对：`SightCanvas` 换了对象（新的一局）就先还原旧的再挂新的。`SightCanvas` 上原本就有 `CanvasGroup` 时改它的 alpha、退出时还原原值。
子节点里 `ignoreParentGroups` 的 `CanvasGroup` 不吃这个 alpha：挂上时数一遍（最多 4 层），日志里 `partial` 就是这种情况。

**mod 准星的显隐**跟随原版"此刻该不该显示准星"：上面 1–3 任一为隐藏（`Canvas.enabled`、`activeInHierarchy`、当前面板 `Animator.GetBool("Hide")`）就不显示；另外死亡、开着界面（`PCWarPanelManager.HadPanelShow`）、
鼠标没锁定、俯视镜头（`view="topdown"`）时不显示。画在自己的覆盖层 Canvas（`gfmod_crosshair`，参考分辨率 1920x1080）上：UGUI `Image`（`Filled / Radial360`，从正上方顺时针）+ 运行时生成的圆环 / 圆点贴图（3 倍采样、1 像素抗锯齿）；
每段三层：描边、底槽、亮段。纯逻辑（解析校验、分段数、每段填充、弧、扩散 / 空仓 / 命中 / 提亮的状态机）在 `loader/CrosshairModel.cs`，`loader.tests` 覆盖；画法与原版隐藏在 `loader/ModCrosshair.cs`。

**版面与兜底**（`CrosshairLayout`，纯计算，`ModCrosshair` 建图层用的就是它的数）：所有图层锚在画布中心、尺寸显式给出（单位是 1920x1080 参考分辨率），不读画布的 rect；
屏幕上的大小 = 单位 × `UiScale.Factor(屏幕宽, 屏幕高, 0.5)`（HUD 画布宽高各占一半匹配，= √(宽/1920 × 高/1080)）。`loader.tests` 在 1280×720、1920×1080、2560×1440、3440×1440、3840×2160、1280×1024 下断言：
各层尺寸符合声明（示例圆环外径 2 × (22 + 1) 单位，1440p 上约 61px），示例与参数上限（半径 80、线宽 8、描边 3、字号 96）的每一层都不超过屏幕高度的 25%；
建好时能看见的只有常驻圆环（分段 / 恢复弧 / 中心点），命中角标、切枪提示（整组 alpha 0）、按状态换上的每一项（根节点不激活）都看不见，进入对应状态才显示，任何时刻只有当前那一项激活；
反馈与到顶提示按绝对时间算（不按每帧 dt 累加），480 帧与 30 帧在同一时刻给出同一个值，dt 为 0 / 时间倒退 / 卡顿时不出 NaN。
运行时：准星根节点上有一个"闸门" `CanvasGroup`——画布还没被 `CanvasScaler` 定好尺寸（新建的 Canvas 首帧 rect 是 0）、分辨率刚变（画布还是旧尺寸，最多等 3 帧）时整个准星不画（`crosshair layout-wait`），
定好后核对一遍：非当前状态的图层强制不激活，遍历每一层按 rect × 画布缩放量屏幕尺寸（不含动画缩放），超过屏幕高度 25% 的隐藏那一层（`crosshair layer-oversize`，之后放得下了再恢复），
记一行 `crosshair layout`（进形态、分辨率变化、分段重建各一次）；某一帧算出非有限数（扩散缩放、抖动、仪表量位置……）时整个准星这一帧不画（`crosshair layout-error`），颜色插值把 NaN 当 0。

**以后：作者自己的贴图**。`style` 留了扩展位：计划加 `style="texture"`（`ring` 换成 mod 目录里的 PNG：`ring="assets/xhair/ring.png"`、`dot=...`、`segment=...`，按同样的 Radial360 填充与旋转画每一段，
颜色用贴图原色乘 `color`）。贴图读法同技能图标（`ImageConversion.LoadImage`），校验加在 SDK 的 `_crosshair` 与 `CrosshairModel.Check` 两处。

**日志**（关键字 `GFDIAG crosshair`）：

- `crosshair built mode=fist why=… style=ring skill=9091 segments=charges size=… …`：进入形态、准星建好（`skill=9091(missing)` = 绑定的技能没找到）；
- `crosshair vanilla-hide ok target=<SightCanvas 物体名> group=added|existing(alpha=…) ignoreParentGroups=0 canvasEnabled=… active=… why=enter-fist owners=[mode-crosshair:fist]|keep`
  （隐藏按持有者：形态准星与 C# 插件 `ctx.Crosshair.HideVanilla` 并列，有任何持有者就隐藏，最后一个撤销时还原）；
  `vanilla-hide partial …`（有子节点不吃 alpha）、`vanilla-hide failed reason=no-sight-canvas|exception:…`（还没进战斗或取不到，之后每帧重试）；
- `crosshair vanilla-restore ok target=… group=own alpha=1|existing alpha=… why=exit-<原因>|keep`：最后一个持有者撤销时还原（退出形态的原因 `toggle / server / die / relife / level / out-war / tick`；插件撤销在下一帧 `keep`）；
- `crosshair segments n=4 max=4 synced=4 row=4 sid=9091`（分段数变化时重建）、`crosshair max-charges synced=5 row=4 …`（同步值与技能行不一致，以同步值为准）；
- `crosshair charge sid=9091 left=3/4 next=0.25 per=0.80s was=4/4`：每次可用格数变化；
- `crosshair visible=false reason=panel|cursor|dead|topdown|vanilla-hide|vanilla-canvas-off|vanilla-canvas-inactive mode=fist` / `visible=true`：显隐变化；
- `crosshair fire sid=…`、`crosshair empty sid=… feedback=both`、`crosshair hit sid=… src=node0|pellets`；`crosshair off mode=fist why=…`；
- pips：`crosshair built … style=pips … dot=6/1 bar=256x2@70 ends=5 shape=chevron pip=26x10 spacing=4 arc=5 outline=1 glow=0.6 lit=#3CD2FF dim=… recharge=… empty=flash`；
  `crosshair segments style=pips n=4 max=4 …`；`crosshair pips-fit k=1 screen=2560x1440 n=4 box=355x124px limit=360px`（第一次与 k 变化时；21:9 上 `k=0.871`）；
  `crosshair pip-lost sid=9091 i=3 left=3/4 (shrink 0.22s)`（开一枪：第 4 段收缩暗掉，紧跟在 `crosshair fire` / `crosshair charge … left=3/4` 之后）、
  `crosshair pip-gained sid=9091 i=3 left=4/4 (flash 0.25s)`（恢复满一格）；
- 版面：`crosshair layout why=enter-fist|resize|segments mode=fist screen=2560x1440 canvas=1920x1080 expected=1920x1080 scale=1.333 state=base oversize=0 layers=[base/ring/fill#×4:69x69:on:1.00, …, state_9082_aim:…, weapon_toast/icon:160x53:on:0.00]`
  （每层的屏幕像素尺寸、是否激活、实际不透明度；同一层级只差序号的合成一项）；`crosshair layout-wait screen=… canvas=0x0 expected=…`（画布还没定好，这一帧不画）；
  `crosshair layer-oversize path=… size=…px extent=…px limit=…px`（这一层超过屏幕高度 25%，已隐藏）；`crosshair layout-error what=…`（这一帧算出非有限数，整个准星不画）；
- 按技能状态切换：`crosshair state built key=9082:aim style=value value=slam_mult ticks=5 base=dim …`（`value=…(missing)` = 那个技能没有这个仪表量）、`crosshair digits font=Art_font SDF|fallback`；
  `crosshair state enter key=9082:aim style=value base=dim mode=fist`、`crosshair state full key=9082:aim style=value t=1.00 value=1.500 input=5.31`（到顶）、
  `crosshair state leave key=9082:aim why=release|other-hold|off last=1.420 input=4.20 t=0.84`（离开时的最后一个数，与 `skill gauge-predict` / 逻辑层 `gauge-input` 对照）；
- 松手后保持：`crosshair state keep key=9082:aim until=land value=1.420 input=4.20 t=0.84`（松开那一刻定格的数，与同一帧的 `skill gauge-predict sid=9082 at=release slam_mult=1.420(height=4.20)` 相同）；
  离开 `crosshair state leave key=9082:aim why=land|end|halt|dead|other-hold|timeout|off|refused|no-run last=1.420 input=4.20 t=0.84 kept=0.62s`（`kept=` 松手后保持了多久；
  `why=land` 紧跟在 `skill node end sid=9082 node=1` 之后）。

## 平台效果：击退（`gfmod.fx.knockback`）

**用法**：`fx.knockback(skill, victim=None, dir=None, distance=6.0, time=0.4, lift=0.0, stun=0.3, wall_att=0, wall_stun=0.6, falloff=None, anim=True, away_from=None, airborne_scale=1.0, hit_others=None)`，在节点的 `Hit` 里调用
（第一个参数也可以是英雄对象：被动 / 护盾回调里没有技能对象时，方向用 `dir` / `away_from`，撞墙 / 撞人的追加伤害因为没有技能对象而跳过）。

- `dir`：水平方向；缺省取这次施放最近一个节点的方向（冲刺 / 出拳方向，生成的节点在 `InitSuccess` 里从客户端数据记下），再没有就从施放者指向目标。节点类上有 `cls.direction(skill)`、`cls.origin(skill)`（DirectPos 是球心）、`cls.hits(skill)`。
- `distance / time`：推多远、用多久（速度 = 距离 / 时间）；`lift`：低弧线上抛高度（复用击飞的客户端表现，0 不抛）；`stun`：推完后再硬直多久。
- `falloff=(中心, 半径, 边缘系数)`：离中心越远推得越近，主目标最远。
- `wall_att / wall_stun`：途中撞墙追加的伤害（`PerformDamage` 的 Att）与硬直。
- `hit_others={"att": 伤害, "stun": 秒, "radius": 米}`：被推的目标沿途撞到别的敌人（示例觉醒"借力打力"）。推动期间每 2 帧取一次它的逻辑层位置（`PushMove` 是逻辑层位移，撞墙检查读的也是它），
  `radius`（0.3–5，缺省 1.5）内、且不在起点后方（沿推动方向的投影 ≥ 0）的其它活着的怪物（`_cast.targets_in` = 游戏的 `GetAttackTargetList` 球形）每只在这一次推里只算一次：
  追加 `att`（`PerformDamage`，`CurVID` 临时换成它，与撞墙追加同一写法；技能已结束就跳过）并 `fx.stun(…, time=stun)`（0 不晕；Boss / 免定身照常不吃）。日志 `GFDIAG knock collide victim=… other=… damage=… stun=True|False`。
- 参数范围：`0.5 ≤ distance ≤ 30`、`0.1 ≤ time ≤ 2`、`0 ≤ lift ≤ 4`、`0 ≤ stun / wall_stun ≤ 5`，越界抛 `ValueError`。
- 免疫（返回 False）：Boss、免击退（`FIGHT3_KEY_IGNOREKNOCKBACK`）、跳跃 / 飞行中、没有移动控制、非怪物、已死亡；推动本身被拒（例如正在被击飞定身，定身禁止被推）也返回 False。

**为什么原来的冲拳"打不出去"**：推动只有 2–4 米、速度 18（0.1–0.2 秒就推完）；冲刺 `hit_over=False` 时玩家穿进怪堆，推的方向是从技能起点指向怪，穿过之后反而往回推；
另外推动期间怪不再吃第二次推动（`CPushStatus.OnCheck` 对正在推的怪返回 0），`PerformThumpMonster` 自带的模型推动也被拒。
（`monsteragent.Struck → StopMoving` 在怪处于推动状态时直接返回，并不截断推动。）现在的做法：

1. 先 `monsteragent.Struck(怪, 'gfmod_knock', 推动时长 + stun)`（AI 暂停、停下当前移动、打断怪的技能），再 `m_MoveCtrl.PushMove(怪, 方向, 速度, 时长)`。速度建议不超过 40–50 m/s（原版上限），推动至少 2 帧。
2. 推动时长后检查实际位移：不到期望距离的 60% 视为途中被挡（墙、障碍、导航边界），追加 `wall_att` 伤害与 `wall_stun` 硬直。追加伤害要用技能对象，技能已结束就跳过（日志写 `skipped(skill-ended)`），所以示例在拳击后接了一个比推动时长略长的 `Timer`。
3. 冲刺 `stop_on_hit=True`：撞到第一个敌人就停；拳击是下一个节点（`when="after_hit"` 的 DirectPos，球心在角色前方），范围内的敌人都沿出拳方向被打飞。

**日志**：每个目标一行 `GFDIAG knock start victim=… dir=(x,z) dist=… time=… speed=… lift=… stun=…`，或 `GFDIAG knock skip victim=… reason=…`；推完一行 `GFDIAG knock end victim=… moved=… expected=… wall=0/1 wall_damage=…`。
每个节点结束时逻辑层写 `GFDIAG skill logic node-end sid=… node=… hits=…`，客户端写 `skill node end … hits=…`；后续节点因为没命中而不建时写 `chain-stop`。

**冲刺"贯穿"**：`stop_on_hit` 等布尔节点参数可以被觉醒按 0 / 1 修正（`{"skill": 9081, "param": "Dash.stop_on_hit", "add": [0, 0, -1]}`：3 级关掉），两层同一条（见 `hero_from_scratch.md`「觉醒」）。
`WinkPos` 关掉 `stop_on_hit` 后客户端冲满距离（`EnableShow` 的 `hitOver`），逻辑层路径上的每个受击者都调一次节点的 `Hit`；示例崩山步满级在冲刺节点的 `Hit` 里对每个敌人出拳并打飞，拳击节点跳过已经打过的。

## 平台效果：冷却 / 充能与触发控制（觉醒常用）

都在逻辑层；冷却与充能走英雄技能容器（`cl_container/performcon.py`）自己的接口，改完它们自己发 `GS2CColdTimeAdd`，客户端技能栏和按充能分段的准星（`@mode(crosshair=)`，读同步来的冷却与 `MaxCover`）跟着变，不另建通道。
`who` 可以是技能对象（取施放者；`sid` 缺省取它自己的技能号 `m_Base['pfid']`）、英雄对象或被动里的 `ctx.owner`。

| 函数 | 做法 / 依据 | 返回 |
|---|---|---|
| `fx.refund_cooldown(skill, 秒, sid=None)` | `ModifyColdTime(sid, -帧)`：当前这一格的剩余冷却减少（不会减成负的） | 是否交给了游戏 |
| `fx.refund_charge(who, sid, n=1)` | 返还 n 格充能（单格技能 = 冷却直接转好）：`DelCoverColdTime(sid)`——总冷却减一格的时长。原版"刷新技能冷却"同一个入口：`cl_action/ac_pfative.py:1530-1538 DelAttackPerformCoverCD`、`cl_evact/__init__.py:1513-1518 EventCBRefreshPerformColdTime`、`customaction.py:1575`。不在冷却中就停 | 实际返还的格数 |
| `fx.advance_recharge(who, sid, 比例)` | 正在恢复的那一格推进 `比例`（(0, 1]，按那一格的总时长，不跨格）：`ModifyColdTime(sid, -GetMaxColdTime × 比例)`，原版"按最大冷却的百分比减冷却"同一写法（`ac_pfative.py:1492-1495`、`cl_evact/__init__.py:1502-1507`；`ModifyColdTime` 把减少量夹到当前这一格的剩余，`performcon.py:312-330`） | 推进的秒数 |
| `fx.charges_left(who, sid)` | `GetCover(sid)`：可用的格数（单格技能：1 好了 / 0 冷却中） | 整数 |
| `fx.internal_cooldown(who, key, 秒)` | 内置冷却：好了返回 True 并开始计时，没好返回 False；每个英雄每个 key 一份（存在英雄对象上，按游戏帧）。`fx.cooldown_ready(who, key)` 只查不占 | True / False |
| `fx.once_per_control(受击者, key)` | 受击者此刻在本平台的控制里（`is_controlled`），且 key 在这一段连续的控制里还没触发过（控制结束前被新的击飞 / 击退 / 击晕续上算同一段）——"打受控的敌人触发，每次受控一次" | True / False |
| `fx.chance(p)` | 概率判定，随机源与被动 `@on(chance=)` 相同（`_effect.g_Rng`，逻辑层权威；测试可换种子） | True / False |
| `fx.enemies_near(who, 半径, center=None, exclude=())` | `center`（坐标 / 对象，缺省 who 的位置）半径内活着的怪物，去掉 `exclude`（对象或 ID）；取目标同 `fx.area` | 对象列表 |
| `cls.deal_to(skill, 受击者, 倍率, explosion=None)`（节点类方法） | 与 `cls.deal` 同一结算，打给另一个受击者：`m_Update['CurVID']` 临时换成它、完了换回（同撞墙追加）；`explosion=True` 按爆炸结算（武器伤害 `sendPFMsg`，爆炸类铭刻 / 秘卷认它）。日志 `GFDIAG skill logic deal-to …` | 受击者已死 / 不在返回 False |

时机：玩家技能的冷却在出手时就开始（`CPerform.UsePerform` 先 `AddColdTime` 再 `DoAction`，`cl_perform/mobject.py:442-447`），所以节点 `Hit` 里"击杀重置冷却"、技能 `Start` 里"这一发不耗充能 / 打空时推进"读到的都是扣过这一次之后的状态。
示例（`example_brawler`）：回身拳（崩拳击杀 → `refund_charge(skill, 9081)`，内置冷却 3 秒）、余弹回填（手炮击杀返还 1 发；主要技能命中 `advance_recharge(skill, 9091, 0.15)`）、
扩容弹仓满级（`Start` 里 `charges_left == 0` 时 `advance_recharge(…, 0.5)`）、枪炮同源满级（`Start` 里 `chance(0.25)` 时 `refund_charge`）、连环劲（`refund_cooldown(…, sid=其余主要技能)`，满级 `refund_charge(…, 9083)`）、
引爆（`once_per_control` + `enemies_near` + `cls.deal_to(…, explosion=True)`）。日志：`GFDIAG fx refund-charge hero=… sid=… n=… done=… cover=…`、`GFDIAG fx advance-recharge … frames=… cover=…`、`GFDIAG fx refund-cooldown …`。

## 平台效果：击飞（`gfmod.fx.launch`）

**用法**：`fx.launch(skill 或 施放者, victim=None, height=3.0, time=0.9, stun=None, anim=True)`，在节点的 `Hit` 里调用。`victim` 缺省为当前命中的目标。

- 返回值：生效返回 True，免疫返回 False。
- 参数越界抛 `ValueError`，范围如下：
  - `0 < height ≤ 8`；
  - `0.2 ≤ time ≤ 3`；
  - `time ≤ stun ≤ 6`，缺省为 `time + 0.15`。

**逻辑层做的事**：

1. 定身：`SetImmobilize('gfmod_launch', 施放者)`。它会：
   - 暂停 AI；
   - 让场景层停止移动（`SetImmobilized`）；
   - 锁朝向；
   - 挂起正在放的技能；
   - 加上免击退和免重击标记，所以这段时间不会被别的位移打断；
   - 怪物仍然可以被攻击。
2. `stun` 秒后由 `Call_Out` 解除。连续被击飞时，先 `Remove_Call_Out` 再重新计时。
3. 广播 `cl_snetwar.GS2CMonsterActionSM(怪, 1, "gfmod:launch:<高度>:<时长>", 0)`。
   - 这个包经 `DGameSceneBroadCast` 发给场景里所有客户端，单机时就是本机。
   - 类型 1 表示客户端会调 `OCAni.SetTrigger(名字)`。
4. `anim=True` 时再发一个通用受击动作 `GS2CStruckMonster(怪, THUMP_TYPE_NORMAL, 部位)`。陷阱重击也用这个包，它不针对某一种怪。

**免疫规则**：以下情况不生效，返回 False：

- Boss；
- 带免定身标记（`FIGHT3_KEY_IGNOREIMMOBILIZE`）；
- 霸体：免重击，并且当前不在定身中；
- 正在跳跃或飞行（`MOVE_TYPE_JUMP / FLY`）；
- 不是怪物；
- 已死亡。

**客户端做的事**（加载器 `LaunchFx`）：

1. 用 `OCAni.SetTrigger` 的前缀补丁拦下 `gfmod:` 开头的名字，不交给 Animator。
2. 抬怪物根节点 `gameTrans` 下的**各个子节点**，不抬根节点本身。
   - 原因：根节点每帧由移动组件（`OCServerMoveNS.NMCom` 等的移动状态机）按服务器位置写回，直接改会被覆盖。
   - 子节点包括模型、骨骼，以及挂在骨骼上的命中碰撞体（例如 2101 的 `Bip001 *` 胶囊体、`aimat`），还有血条挂点 `MonsterHp`、身上的特效挂点。它们跟着一起抬，所以浮空的怪仍能被子弹和后续技能打中。
   - 名字含 `shadow` 的子节点不抬，脚下影子留在地面。
3. 每帧在 LateUpdate 叠加偏移：
   - 子节点被动画写回过，就以新值为基准；
   - 否则先减去上一帧的偏移，再加这一帧的。偏移不会累加。
4. 轨迹是 `LaunchArc`：
   - 前 40% 时间上升（先快后慢），接着 15% 滞空，最后 45% 下落（先慢后快）。
   - 连续被击飞时，从当前高度重新起抛，峰值取 `max(新高度, 当前高度 + 新高度 × 0.5)`，封顶 8 米。
   - 抛起期间死亡，改为从当前高度自由落体，重力 30 m/s²。
   - 根节点被销毁就丢弃这条记录；离开战斗（`HeroCtrlMgr.OutWarClear`）时全部复位。
5. 抛起期间，怪物的逻辑位置不变。

**联机行为**：

- 逻辑层只在主机（本地游戏服）跑。定身是权威的，所有客户端看到的怪都停住。
- 抛起的表现由每个客户端的加载器各自根据同一个包播放，时长和高度一致，起点是收包时刻，各端有网络延迟的差别。
- 没装加载器的客户端：这个 Trigger 名在 Animator 里不存在，Unity 只记一条警告，怪留在地上（定身照样生效）。
- 正常联机时 mod 指纹校验要求各端一致，所以不应该出现这种情况。
- 非施放者客户端的节点走 `EnableShow`，它们的节点 `Hit` 回调**不依赖**这条通道：击飞的通知走的是独立的场景广播包。

**限制**：

- 只是视觉位移，逻辑层没有竖直位置。浮空的怪在逻辑层仍在地面，范围检测仍按地面位置判定是否在圈内。
- 定身期间怪物不能移动，`PushMoveVictim` 等水平推动的效果取决于场景层的定身。所以推开应写在击飞之前，或者干脆不推。
- 定身会发 `MSG_WAR_CAUSE_ADDIMMOBILIZE`，挂在"禁锢"上的天赋 / 遗物会把它当作禁锢触发。

**落地效果**：落地震屏和尘土特效留了位置（`LaunchFx` 的 `land` 分支），还没有实现。


## 被裁剪方法（开发检查）

interop 程序集是按 Unity 的完整托管库生成的，游戏打包时裁掉的方法在 interop 里照样能编译，运行时才抛 `System.NotSupportedException: Method unstripping failed`（实机：`Physics.CapsuleCastAll`，节点 InitSuccess 里异常，所有位移技能没位移没伤害）。`loader.tests` 里有静态检查（`StrippedCheck.cs`）：
- 读构建好的 `GFMod.Loader.dll` / `GFMod.DevConsole.dll` 的元数据，列出引用的所有 `UnityEngine.*` / `Il2Cppmscorlib` 方法（含属性访问器、构造、泛型方法），逐个在 Il2CppDumper 的 `dev/build/stubs/work/dump/dump.cs`（游戏实际保留的方法与字段）里找同名同参数的重载；字段访问（interop 把字段做成 get_ / set_）、嵌套类型、interop 自带的辅助（指针构造、`GetIl2CppType`、托管委托的隐式转换）算在。
- 游戏里没有的：interop 里的方法体是 `throw NotSupportedException("Method unstripping failed")` 的桩 → 必抛，测试失败；不是桩（interop 自己补回了）但没写进 `StrippedAllow.Reviewed` → 也失败，逼着人核对一眼并写理由。失败信息带源码的大致位置（文件:行）。
- dll 比源码旧时检查也失败（先跑 build.sh）。没有 dump.cs 时跳过。
- 这次查出并换掉的：`Physics.CapsuleCastAll`（主会话已换成两次 `SphereCastAll`）、`LineRenderer.loop`（指示器首尾自己补一点）、`Component.GetComponentsInChildren(Type, bool)`（换泛型重载）、`CanvasGroup.interactable` 的 setter（背包隐藏只用 `blocksRaycasts`）、场景诊断里的 `LightmapSettings`（整个类型被裁，实机让诊断整段失败）与一串渲染 / 画质设置的 getter。留在核对清单里的：`BoneWeight` 四个权重 setter、`SkinnedMeshRenderer.localBounds`、`Material.GetTexturePropertyNames`（实机模型替换走通）、`AnimatorOverrideController` 四个成员（游戏里这个类型只剩一个内部回调，没有可替代的保留写法；示例模型没有自带动画，这条路径还没实机走到，失败有 catch 与日志）。

## 怎么从日志判断每一步（实机）

所有日志关键字都是 ASCII。客户端日志在 BepInEx 日志里，逻辑层日志写在 `BepInEx/gfmod/runtime.log`。

| 实验点 | 日志关键字 | 成功判据 / 失败现象 |
|---|---|---|
| E4-1 逻辑层登记 | `runtime.log`：`GFDIAG skill logic register sid=9081 module=gfmods_gen.skill.p9081 nodes=0:WinkPos`；`boot ok=True … skills=[9081, 9082, 9083]` | 有这两行即成功。`boot ok=False` 时下一行是 traceback，常见原因是 SID 被占用、参数越界 |
| E4-1 客户端登记 | `GFDIAG skill register when=CSkillLoad.Init sids=9081,9082,9083`；`GFDIAG skill table careerpfdata.GetData: added 3 rows` | 两行都有即成功。没有 `register` 说明 `CSkillLoad` 的字典为空，或补丁没挂上（看 `PATCHFAIL`） |
| E4-2 按键与本地检查 | `GFDIAG skill bind hero=540 keys=Z=9081,G=9082,V=9083`；按下时 `skill charge-start` 或 `skill key refused … blocked=<原因> cooling=<是否冷却> busy=<是否有技能在放>` | 没有 `bind`：本局英雄不是 mod 英雄，或者 `extra_skills` 为空 |
| E4-2 发起技能 | `GFDIAG skill InitSkill sid=9081 performId=… charge=0.5xx result=ok` | `result=null`：被禁止规则、能量或 `Enable` 拦下。`fire-refused … not-owned`：逻辑层没把技能加给英雄 |
| E4-3 节点建立 | `skill action sid=9081 ctrl=True …`；`skill node init … id=0`；`skill node InitSuccess … kind=WinkPos ctrl=True dist=… speed=…`；逻辑层 `GFDIAG skill logic InitSuccess sid=9081 node=0 kind=WinkPos check=2 charge=…` | 两层 charge 一致即成功。逻辑层迟迟不出 `logic InitSuccess`：节点号不匹配，或客户端没发节点数据，5 秒后技能以 `overtime` 被打断 |
| E4-3 命中 | 客户端 `skill node hit sid=9081 node=0 victim=<怪物 ID>`；逻辑层 `GFDIAG skill logic Hit sid=9081 node=0 victim=<同一 ID>` | 怪掉血、被推开、硬直即成功。只有客户端那行而逻辑层没有：受击者没通过 `CheckVictimState` |
| E4-3 冲刺不被拉回 | 冲刺之后没有被拉回，日志里没有逻辑层 `no dash data` | 被拉回原地：两层速度不一致，或者 `DashCtrlCheck` 没登记 |
| 位移出场景盒 | 逻辑层 `GFDIAG move bounds-skip sid=… node=… check=… top=…`（每个窗口一条）；结束时 `bounds-restore … why= from= to=` 或 `bounds-end … safe=True` | 飞出盒顶没有 reject / halt 即成功；结束后人在盒内。还有 `move reject … safe=False` 且同一时刻没有 bounds-skip：那段位移不在窗口里（节点或技能写了 `bounds_check=True`，或位移不是 @skill 的位移节点）。见「位移被拉回」 |
| E4-4 结束与冷却 | `skill node end …`；`skill finish sid=9081 why=end ctrl=True`；技能栏出现读秒 | `why=halt`：被打断。`why=timeout`：结束委托没来（前面有 `skill timeout sid=… after=… limit=…`）。技能栏不读秒：冷却包没到，或 `GetCD` 用的键不对 |
| 击飞 | 逻辑层 `GFDIAG launch start victim=… height=3.50 time=1.00 stun_frames=29`，或 `GFDIAG launch skip victim=… reason=<原因>`；客户端 `GFDIAG launch start obj=… name=… children=N colliders=M skipped=[…]` → `launch land` | 怪抛起再落下、浮空时还能被打中即成功。只有逻辑层那行：客户端没收到包，或拦截失败（日志里会出现 Unity 的 "Parameter 'gfmod:launch…' does not exist" 警告）。`colliders=0`：命中碰撞体不在子节点下 |
| 冲天拳起跳 | `skill step sid=9083 at=skill do=jump` | 没跳起来：`OnStartJump` 被 `canOP` 或 `JumpNums` 拦下，可以把 `jump` 改成延时一帧再试 |

## 风险（实机前最不确定的地方）

- **节点数据里的蓄力键**：`SetDictData` 写进去的 `Dict` 是否随开始包发出、逻辑层是否保留在 `m_NetReceive[节点号]['Dict']`，靠的是 `netdata` 协议表推断，没有实测。
  - 失败现象：逻辑层 `charge=0.000`，但伤害和距离（距离由客户端的 `End` 决定）不受影响。
  - 退路：改用 `EventTriggerCartoon` 的 `Dict` 通道。
- **`PF_TYPE_COMMON` 技能的客户端属性**：`ItemProp` 是否存在、`Enable` 是否为 1、冷却包是否按 SID 发到 `CoolDownManager`，都没有实测。
  - 失败现象：`InitSkill result=null`，或技能栏不读秒。
- **击飞拦截**：`s2cnetwar.GS2CMonsterActionSM` 在 `AniCom` 不为空时才调 `OCAni.SetTrigger`。拦截依赖这个调用，以及所有怪物的模型都挂在 `gameTrans` 的子节点下。
  - 失败现象：怪不动，日志有 Unity 的参数不存在警告；或整只怪连同根节点的碰撞体一起消失 / 错位。
- **`WinkPos` 用 `sphere` 形状、`[radius]` 作路径检测参数**：原版 1310 用的是 `line` 加空参数，`sphere` 在客户端 `UpdateWink` 里的含义没逐行核对。
  - 失败现象：冲刺穿过敌人却没有命中。可以改成 `shape = "line"` 对照。
- **FOV**：如果游戏每帧自己写 FOV（冲刺、开镜），会和补间互相覆盖。结束时恢复的是开始时记下的值。

## 怪物技能（`@skill(host="monster")`）

同一套节点声明，由**怪物 AI 施放、逻辑层服务器校验**。怪物用 SID 引用它（`@monster` 的技能表 / PFAI 由那边负责）。

```python
from gfmod import fx, node, skill

@skill(sid=46001, name="横扫", host="monster", cooldown=3.0, range=(0, 4.5), interruptible=False, backswing=0.85)
class Sweep:
    show = {"start": [{"do": "monster_anim", "trigger": "Attack"}]}

    class WindUp(node.Timer):                  # 前摇：怪物处于施法中，地上画扇形警示
        time = 0.6
        at, toward = "self", "target"          # 给了位置：节点数据发 Start / End，客户端的 telegraph 按它定位
        show = {"start": [{"do": "telegraph", "shape": "sector", "radius": 4.5, "angle": 150}]}

    class Slash(node.DirectPos):               # 缺省 at="self"、toward="target"
        shape, radius, angle = "sector", 4.5, 150

        @classmethod
        def Hit(cls, skill):                   # m_Update['CurVID'] = 被打的英雄
            fx.weapon_damage(skill, 100)       # 怪物自己 Att 的 100%（原版 435 个怪物技能都这样结算）
            fx.knockback(skill, distance=5, time=0.5, lift=0.8)
```

### 规则

- **SID**：46000–49999（原版没用到；网络里技能号 2 字节）。英雄技能仍是 9001–9999，两边互相不能用对方的号段（SDK、运行时都查）。
- **参数**：`sid / name / cooldown / charges / desc / icon` 与四个怪物专用参数：
  - `range`（必填）：米或 `(最近, 最远)`；`m_BaseAttrData['AttDistance']` = 最远（AI 与行为树按它选技能，`CalAttr` 直接下标取，缺了 KeyError）；最近距离放在生成类的 `_gf_range`，由 PFAI 读。
  - `interruptible=False`：Action 里 `AddLogicKey(FIGHT3_KEY_IGNORETHUMP)` 与 `IGNOREVERTIGO`（免重击 / 免眩晕），技能 End / Halt 时 `RemoveLogicKey`（原版 p21821；`AddLogicKey` 本身也挂了技能结束时清）。
  - `backswing`（秒）：节点链走完（最后一个节点结束，或 `after_hit` 没命中而停）时 `cl_action.StartBackSwing(skill, 秒 × 100)`（参数是 1/100 秒，原版 p21211 写 85）。被打断（Halt）不进后摇。
  - `repeat_from="节点名"`：链走完时，按 AI 给的连发次数（`CAgent.Attack` 的 `Custom['BallisticType']`，技能缓存 `SKILLCACHE_BALLISTICTYPE`）从这个节点再走一遍，共走这么多遍，最后才进后摇。同号节点的序号递增（节点号 `(m_SID << 8) + 序号`），`after_hit` 按这一遍的命中算。
  - 不能写：`key / hold / charge_time / interval / cost / aim / blocking / cancel_by / hold_move_scale / category / kind`（没有按键、蓄力、资源与技能之间的阻塞）。英雄技能也不能写这四个怪物专用参数。
- **引用**：英雄的额外技能 / 按键 / 技能位 / 职业技能、形态、武器槽、觉醒修正都不能引用怪物技能（`gfmod build` 查；运行时 `_hero` 的技能位 / 职业技能 / 额外技能 / 形态与按键经 `_skill.reject_monster_skill` 查，武器槽本来就只收武器技能）。
- **伤害**：节点的 `damage` 可用字符串或声明式写法，但声明式的 `base` 只能是 `"skill"`（怪物自己的 Att；怪物没有主武器，`att / shot / dps` 与 `W("DPS")` 报错）。常用的还是在 Hit 里 `fx.weapon_damage(skill, 百分比)`。
- **回调**：节点类多了 `HitStatic`（打到景物）；其余同英雄技能。

### 逻辑层（运行时 `_skill.py`）

- `CPerform` 继承 `cl_perform.monsterpf.CPerform`：`m_PFType = PF_TYPE_MONSTERACT`（`CAgent.Attack` 只放这种，`monsteragent.py:4225`）、`m_CheckForbid = FORBID_MONSTERPF`（1018）。
  `m_BaseAttrData = {ColdTime: 冷却 × 100, AttDistance: 最远, ChargeTime: 0, DebuffProb: 0, MaxCover: charges}`（原版每个怪物技能都有这五个），`m_CacheAttr = ['DebuffProb']`（键必须在 `m_BaseAttrData` 里），`m_ForbidRule = 0`；类体可覆盖。不装英雄技能的 `CanUse`（形态 / 资源 / 阻塞），不进技能之间的阻塞表。
- `GetSkillCacheIndex()` 返回 `[SKILLCACHE_BALLISTICTYPE]`（同 p21011）：AI 的连发次数进技能缓存、随包下发给客户端。
- 施放：`CAgent.Attack` 传 `dData = {VID: 锁定的英雄, vEnd: 目标点, Custom: {BallisticType, FromAI}}` → `cl_war.UsePerform` → `CSkill.Init`：没有 `Net` → `m_CheckType = CRT_CHECK_SERVER`（`skill.py:111-121`）→ Action（免打断键、作者 `Start`、建第一个节点）。
- 节点的 `InitSuccess`：服务器校验且 host 是怪物时，按 `at / toward / offset` 取位置，**当场 `EnableCtrl`**（→ 原语的 `InitTraceServer`，原版 monsterpf 同一写法）；英雄技能的服务器校验施放仍然 `Halt('gfmod-no-client')`。没有觉醒修正、没有蓄力。
- 单位：时间 1/100 秒，速度 米/秒，角度 整度，逻辑层 25 帧/秒。

### 位置词（`at` 起点 / 中心、`toward` 终点 / 方向）

| 词 | 取法（`cl_action/ac_pfative.py`） |
|---|---|
| `self` | `CrtArgSelfPos`：怪物脚下 + 0.1 米（:779） |
| `target` | `CrtArgTargetPos`：目标英雄脚下，没有时 `m_Base['vEnd']`（:742） |
| `aim` | `CrtArgMissingPos(skill, 0)`：目标胸口（ModelHeight × 0.8–0.85）+ 按 `AccuracyProb` 掷的偏差（:668），弹道用它 |
| `cast_target` | `CrtArgSkillEndPos`：AI 施放时记下的目标点 `m_Base['vEnd']`（:829） |
| `target_ground` | `CrtArgTargetGroundPos`：目标正下方的地面（:757） |
| `muzzle` / `front` | `CrtArgMonsterMuzzlePos(skill, cartoon, 偏移)`：脚下 + 按怪物朝向旋转的偏移，乘怪物 `Scale`（:1001-1031）；**不是模型骨骼**。`offset = (右, 上, 前)` 米，缺省 muzzle `(0, 1.2, 0.8)`（出手点）、front `(0, 0, 1.5)`（身前地面）。换成原版偏移 `(-右, 上, -前)`：朝向 `(0, 0, -1)` 时不旋转，所以前 = -Z；Unity 左手系面朝 -Z 时右手边是 -X（**推导，左右未实机核对**） |
| `prev_end` | 上一个节点的终点：`GetEndPositionInCrt(skill, 上一个节点的 m_SID)`（:1621，读 `Final` / `CurPos`；下一个节点在上一个的 End 里建，那时它还在节点栈里）。Timer 与 MonsterDash 的节点数据没有这两个键：Timer 取它自己 `toward`（没有则 `at`）定下的点，MonsterDash 取怪物冲完后此刻的位置；前一个节点是没写 `at / toward` 的 Timer 时构建期报错 |

`offset` 只能配 `muzzle / front`；第一个节点不能用 `prev_end`。

### 原语与服务器参数

| 原语 | 缺省 at → toward | casting | `EnableCtrl` 参数 |
|---|---|---|---|
| `Timer` | 无 → 无 | 1 | `(time × 100, times)`（`crt_timer.py:16`）。写了 `at` / `toward` 时先 `skill.Send(节点号, {Start, End})`（只用节点数据协议 `netdata.g_Proto` 里有的键），客户端的 telegraph 按它定位 |
| `DirectPos` | self → target | 1 | `(Start, End, 参数, attshape, targettype, pierceStatic, explosion, multipleExplode[, explosionDelay])`（`crt_directpos.py:142`）。球心 = Start（End 被游戏改成 Start）；扇形 `[半径, 高度, 全角]`，方向 End - Start；两点水平重合时游戏会直接 Over，退到怪物朝向（日志 `facing-fallback=1`）。`at` 与 `toward` 同一个词时构建期报错 |
| `RayCast` | muzzle → aim | 0 | `(Start, ShowStart = Start, End, pierce, distance, speed, targettype, effect=0, radius, flyover=0, passid=0)`（`crt_raycast.py:150`）。`ShowStart == MuzzlePos` 时游戏不另发 Start，客户端收 `CheckStart` 与 `End` |
| `Projectile` | muzzle → aim | 0 | `(Start, 方向, speed, radius, vAccelerate, (bounce, bounce), fuse × 100, hit_over, bounces == 0, innerRadius, pierce, ignoreMonster=True, hitUnitBounciness=(0, 0), targettype)`（`crt_throwbypower.py:212`）。`lob=True`：`CrtArgSetParabolaSpeed(skill, cartoon, Start, toward, speed, -gravity)` 算出落在 toward 的速度（原版 p7107），speed 是水平速度 |
| `MonsterDash` | self（固定）→ target | 1 | `(End, TotalTime, slide × 100, speed, push, Herobreak=stop_on_hit, bWaitOverTime=full_time, start=怪物位置, staticbreak=stop_on_wall, targettype, Collision=True)`（`crt_monsterdash.py:62`）。`time > 0` → `(time × 100, 速度 0)`，否则 `(0, speed)`，另一个由游戏推出。End：`distance > 0` 沿方向冲这么远，否则冲到 toward 再冲过 `overshoot`，夹到 `max_distance`，高度取起点。另发 `{Start, End}`（客户端画冲锋路径）。`Collision=True` 总挂路径检测体（不停在英雄身上时也报命中），同一次冲锋每个英雄只算一次 |

`casting` 可在节点里改（`casting = False`）；1 = 节点期间怪物处于施法中，行为树等它（原版 p7107：计时 / 范围 1，飞行物 0）。
节点参数里只对英雄本机有意义的（`DirectPos.center / facing`、`Timer.hover / mark / view…`、`RayCast.pellets`…）在怪物技能里报错。
`node.JumpCrash` 没有服务器分支，报错；`WinkPos / JumpAttack / Charge / Beam` 这一轮不支持（怪物冲锋用 `MonsterDash`）。

### 物理弹（`Projectile`）的服务器行为

- 逻辑层场景重力 `GAME_GRAVITY = -18`（`cl_only.py:16`），刚体净加速度 = `(0, -18, 0) + vAccelerate`，所以作者的 `gravity`（净下落加速度）→ `vAccelerate = (0, 18 - gravity, 0)`；直飞（gravity 0）= `(0, 18, 0)`，同原版 p7138。`_skill.PROJECTILE_G` 同改为 18（英雄技能逻辑层只记下这个数）。
- 引信：`fuse` 从**第一次落地**开始计（`HitTargetServer` 在碰撞法线 y ≤ -0.7 时记下 `TriggerStartFrame`），没落地时 15 秒硬上限；到点 Trigger + Over。客户端校验的弹体是从发射开始计，两者不同。
- 直接命中（`hit_over`、穿透次数用完）与 `bounces = 0` 的第一次碰景物都直接 Over、**不经 Trigger** 走 End，所以爆炸写成下一个节点（`DirectPos(at="prev_end")`），不要写在 Trigger 里。
- 与别的怪物的接触是 `INVALID`（只反弹不命中），所以 `ignoreMonster=True`（刚体层 `PXLAYER_RBULLET_NOMONS`，不碰怪物）。
- 反弹次数：服务器不数（只有"第一次就结束"）。生成的 `HitStatic` 数每次碰景物，`bounces = N > 0` 时第 N+1 次 Trigger 并在节点数据写 `Over`（`ThrowByPowerCartoon.IsOver` 认它，同 HitStaticOver 的写法），另发 `{Trigger: 1}`；`-1` 一直弹到引信。

### 表现步骤

怪物技能的步骤**每个客户端都执行**，`for` 缺省 `all`（只能是 `all`）。可用：`effect` / `sound`（`at` 只能 `self` / `end`；`effect` 的 `path` 同样可以写 `mod:<相对路径>.bundle#<资源名>`，走同一个 `ModEffect`，`ModSkills.cs` 的 `case "effect"`，未实机；`sound` 收别名、`Res/` 路径或 mod 自带的 `mod:<相对路径>.wav`——缺省 `bus="monster"`（游戏的 `Monster` 分组）、`space="3d"`，其余同上文「mod 自带的声音」）、`camera_shake`（`for` 固定 `near`：离怪物 `range` 米内（缺省 12）的英雄震屏）、两个新步骤：

| 步骤 | 参数 | 含义（加载器实现） |
|---|---|---|
| `monster_anim` | `trigger`（SetTrigger 名）**或** `state`（Animator 状态名）+ `fade`（0.1 秒）+ `layer`（Animator 层，缺省 0；加载器 0.7.0 起） | 施放怪物的 Animator；trigger 由 `gfmod build` 按骨架的动画触发器词表核对（`sdk/gfmod_sdk/data/monster_anim_triggers.json`：词表外报错、`Hit` 报错、没有词表 / `state` 警告，见 `monster_from_scratch.md`）。换了本体预制体（自带 controller）的怪物按资源包 controller 核对：trigger 是它的 Trigger 参数，state 是它的状态，`layer` 没写时取状态所在的层（`monster_modeling.md` 第 8 节） |
| `telegraph` | `shape`（`circle` / `sector` / `rect`）、`radius`（3）、`angle`（90，全角）、`length`（6）、`width`（2）、`at`（`node` / `self`）、`time`（秒；`None` = 画到节点结束（节点时长减去 `delay`），只用于 Timer 节点）、`color`（`#ff3b2f`）、`delay` | 地面警示。`at="node"`：节点的 Start，朝 End（只用于 Timer / DirectPos / MonsterDash 节点；Timer / MonsterDash 不等节点数据，没到时客户端最多等 0.5 秒）；`self`：怪物脚下，朝怪物朝向 |

`hand_anim / fov / weapon_down / weapon_up / weapon_anim / hitstop / jump / tracer` 只作用于施放者本机的英雄，怪物技能里报错；`monster_anim / telegraph` 在英雄技能里报错。

**零客户端代码的退路**：`fx.warn(skill, at="target", radius=None, time=None)` → `cl_action.AddClientEffect(skill, 1001, 位置, 时长 × 100, None, 缩放)`（`ac_pfative.py:3425`；mapeffect 1001 = `Res/Effects/Prefabs/monster_new/Monster_warning/warningground`，原版 7107 / 7138 / 7159 用它；技能结束时自动删）。`at` 是位置词或 `(x, y, z)`。
缩放：客户端 `EffectManager.AddEffect` 在缩放不为零时把预制体的 `localScale` **直接设成**它（IDA 核对）；原版用 1001 时都不缩放、范围是 3 / 3 / 6 米，按预制体半径 3 米换算 `(r / 3, 1, r / 3)`——这个 3 米是推断，没实机量过。

### 平台效果打英雄（`fx.knockback / launch / stun`）

怪物技能的 `Hit` 里受击者是英雄：
- `knockback`：`cl_action.PushHeroVictim(skill, vStart, 距离 / 时长, 距离, 10000, downSpeed=4h/t, fGravaty=8h/t²)`（`ac_pfative.py:2714`，客户端执行推动）：方向按 `dir` → `away_from` → 本次施放最近节点的方向 → 怪物指向英雄；`lift = h` 时低弧线在 `time` 秒落地，`lift = 0` 时 `(0, 9.8)`。免击退 `FIGHT3_KEY_IGNOREKNOCKBACK`、死亡、没有移动控制时返回 False。英雄没有 `stun / wall_* / falloff / airborne_scale`。原版 `fGravaty` 用过 9.8 / 0 / 12 / 18，客户端按传的值算。
- `launch`：同一个函数竖直上抛（`time` 秒落地、最高 `height`），水平只背离怪物 0.3 米。
- `stun`：原版定身状态 7916（禁止规则 1047，原版 p21436）`TargetAddState(skill, 7916, 时长 × 100, 0, {}, 英雄)`；英雄没有"落地后再晕"的排队，`delay` 不用。
- 打怪物的分支不变。`fx.state` 对英雄本来就能用。

### `client.json` 的技能行

英雄技能的行**完全不变**。怪物技能的行保留全部原有字段（`key: null`、`hold: false`、`forbid_rule: 0`……），另加：
- `host: "monster"`、`range: [最近, 最远]`、`interruptible`、`backswing`（秒）、`repeat_from`（节点名或 null）；
- 每个节点 `params` 里：`at`、`toward`（位置词；Timer 可为 null）、`offset`（三个数）、`casting`（true / false），Projectile 另有 `lob`；
- 步骤：每步都有 `for`（`all`；camera_shake 是 `near` 并带 `range`）；`monster_anim` 是 `{do, trigger, delay, for}` 或 `{do, state, fade, delay, for}`（state 播在非 0 层时另有 `layer`）；`telegraph` 是 `{do, shape, radius, angle, length, width, at, time, color, delay, for}`。

### 诊断（`runtime.log`，`GFDIAG mskill`）

`action sid= check= vid= interruptible=`、每个节点 `init sid= node= kind= id= at=<词>:<坐标> toward=<词>:<坐标>`（Projectile 另带速度 / 加速度 / 引信，MonsterDash 带长度 / 时长 / 速度，扇形退到朝向时 `facing-fallback=1`）、`telegraph-send`、`projectile create / bounce n= / detonate reason=bounces / end reason=bounces|fuse|hit|static|static-or-timeout`、`repeat sid= from= pass=`、`backswing sid= time=`、`warn effect=1001 …`、`knockback-hero / launch-hero / stun-hero`（含 `skip … reason=`）、`no-server`（MonsterDash 在客户端校验施放里出现时 Halt）。

### 没做 / 没核对的

- 实机没跑过：服务器分支各原语的参数次序、位置与单位按反编译与原版写法核对，`MonsterDash` 的 `Collision=True` 路径检测体在不停下时每帧报不报同一个英雄（已去重）、`muzzle` 偏移的左右、`fx.warn` 的 3 米换算都没有实测。
- 客户端（加载器 `MonsterSkill.cs` / `MonsterSkillRun.cs`）：节点全走 EnableShow；`casting` 读节点参数（与逻辑层同值）；`camera_shake` 按 `near` 判本机英雄的距离；
  `repeat_from` 按技能缓存的 `BallisticType` 在客户端重建节点，节点号与逻辑层同序同号（`(m_SID << 8) + 第几次建`）。没实机验证；整体（怪物、AI、关卡、开发脚本、日志）见 `monster_from_scratch.md`。

## 没做的部分

- 自有英雄壳和自有 Career：见 `hero_from_scratch.md`（`example_brawler` 已改成无 base 的英雄）。
- 原语 `PowerJump`、`EventTrigger`，以及 `DirectPos` 的圆柱等形状。
- 落点指示器的原版预制体按 2 × 半径缩放是推测（预制体原始尺寸没核对）；精确边界以 LineRenderer 为准。
- 俯视镜头只改渲染（onPreCull / onPostRender），没有接游戏的第三人称镜头模式；准星与落点仍按第一人称算。
- 顿帧只放慢动画，不冻结受击者的位移。
- 技能栏用的是自绘格子，没有复用原版 E / Q 的图标控件（冷却转圈、动画状态机）；原版 HUD 只是隐藏。
- 英雄技能的循环节点（同一个节点建多次、序号大于 0）；怪物技能用 `repeat_from`。
- 落地震屏和尘土特效。
- 手柄输入，以及读取玩家在设置里改过的键位冲突。
