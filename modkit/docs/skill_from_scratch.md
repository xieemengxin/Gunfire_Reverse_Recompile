# 从零实现主动技能（`@skill`）

新技能不以任何原版技能为底，走**混合路线**：

- 表现（武器收放、镜头、震屏、自身起跳）由 mod 自己驱动。
- "检测并上报"和"需要逻辑层登记的位移"交给引擎通用的节点原语（`WinkPos` 冲刺、`DirectPos` 范围检测、`Timer` 计时）。这些原语全英雄共用，例如 1310 冲刺用的就是 `WinkPos`，不属于哪个英雄的专属机制。
- 技能类型是**非生涯类型** `PF_TYPE_COMMON`，客户端不会为它建任何原版输入对象。按键与技能栏由加载器负责。
- 两层的节点图都由**同一份声明**生成：SDK 静态提取客户端那一半写进 `client.json` 的 `"skills"`，运行时用同一个类生成逻辑层模块。

示例：`examples/example_brawler/`。它包含英雄"拳师"（SID 540，暂借太子 205 的壳）和三个技能：崩拳（Z，按住蓄力）、震击（G）、冲天拳（V，带击飞）。

调研全文（地址、反编译依据）在 `dev/build/research_skill/REPORT.md`，该目录不进版本库。

## 声明

```python
import cl_action
from gfmod import fx, hero, node, skill

@skill(sid=9081, key="Z", cooldown=6.0, hold=True, charge_time=1.0,        # hold：按住蓄力、松开释放；charge_time 秒蓄满
       name={"SimpleCN": "崩拳"}, desc={"SimpleCN": "…"}, icon=None)        # icon：mod 目录里的 PNG（可选）
class CollapsingFist:
    m_BaseAttrData = {"Att": 60000}           # 逻辑层 CPerform 属性，与缺省值合并（ColdTime 由 cooldown 换算，这里写了就覆盖）
    show = {"start": [{"do": "weapon_down"}, {"do": "fov", "delta": 10}],   # 技能级表现：start / end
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

@hero(sid=540, base=205, name="拳师", extra_skills=[9081, {"skill": 9082, "key": "X"}])
class Pugilist:
    pass
```

### 规则

- **SID**：取 9001–9999 的空号，与 `@attack` 共用号段，两边不能重号。SDK、运行时（`_check_perform_free`）、加载器三处都会检查。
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
  - 引用 `@attack` 或原版技能会报错，原因见下文"已修的隐患"。

### 节点原语与参数

| 原语 | 参数（缺省值；带 \* 的可随蓄力插值） | 逻辑层 `EnableShow`（客户端数据驱动） | 客户端 `EnableCtrl`（本机施放） |
|---|---|---|---|
| `WinkPos` 冲刺 | `distance`\*（必填，0.5–30 米）、`speed`\*（20）、`radius`\*（1.2）、`shape`（`sphere` / `line`）、`target`（`enemy` / `all`）、`stop_on_hit`（False：True 时撞到第一个敌人就停在它面前）、`up_speed`（0）、`acceleration`（1）、`decrease`（2） | `(0, speed, [radius], [], dashshape, acceleration, decrease, targettype, hitOver, False, upSpeed)`：读客户端的 `End`，登记冲刺校验 `DashCtrlCheck`，沿路径的 `Ray` 每个受击者调一次 `Hit` | `(skill, 自身 + 准星水平方向 × distance, 0, speed, [radius], [], shape, acc, dec, target, hitOver, False, upSpeed, False, 0)` |
| `DirectPos` 球形检测 | `radius`\*（3）、`center`（`self` / `front`）、`offset`\*（0，`front` 时在准星水平方向前方多远）、`target`、`pierce_static`（False） | `([radius], attshape=SPHERE, targettype, pierceStatic, explosion=False, multipleExplode=False)`：读 `Start / End / Ray` | `(skill, 球心, 球心 + 方向, [radius], SPHERE, target, pierce, False, EXT_NONE, False, 0)`，当场检测、当场结束 |
| `Timer` 计时 | `time`（必填，秒）、`times`（1） | `(time × 100, times)`，不等客户端数据 | `(skill, time × 100, times)` |

所有节点还有一个公共参数 `when`：`after`（缺省，上一个节点结束就建）或 `after_hit`（上一个节点命中过敌人才建，否则技能到此结束；两层同一规则，第一个节点不能用）。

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
| `fov` | `delta`（8 度）、`time`（0.1）、`back`（0） | 加载器自己在 LateUpdate 里对主相机做补间；`back > 0` 时这么多秒后缓回（回弹），否则保持到技能结束、0.15 秒内缓回 |
| `hitstop` | `time`（0.06 秒）、`scale`（0.05） | 顿帧：本机 `Time.timeScale` 临时降到 `scale`，按真实时间 `time` 秒后还原（期间别的代码改过就以它为准） |
| `jump` | `height`（2 米） | `HMMJS.SetJumperHeight(h)` + `CharacterMotionManager.OnStartJump(true, 0, …)`，按普通跳跃上报（JUMP 状态），逻辑层不校验速度。1.2 秒后 `ReSetJumperHeight` |

`hand_anim` / `effect` / `sound` 是预留的，声明了会报错。节点的 `hit` 时间线每个节点只执行一次（第一次命中时），一拳打中五只怪也只震一次屏。

技能结束、被打断或超时（20 秒）时，加载器会恢复现场：

- 执行 `end` 时间线；
- 还没到点的延时步骤也执行掉；
- 武器若还放着就抬起；
- FOV 缓回原值。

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

`OCPlayerBase.AddPerform` 收到生涯类型（0x8001）且位置不是"附带"的技能时，会调 `CreateCareerAttInfo`，**销毁并重建 E 位输入对象**，最后加进来的那个技能占 E。旧的 `extra_skills` 允许放 `@attack` 派生的英雄技能（大多是生涯类型的 MAIN），会把 E 键抢走。

现在的规则：`extra_skills` 只接受 `@skill`。它们是非生涯类型，客户端只写 `Sid2Id`，不建任何输入对象。三处都会检查：

- SDK：查本 mod 里的 `@attack`；
- 运行时：查所有声明；
- 加载器：检查技能是否在已安装 mod 的 `@skill` 里。

### 数值放在文件顶部

声明里的参数可以引用**文件顶层**定义的常量：字面量、常量表达式（`+ - * /`、取负）、对常量字典 / 列表的下标。示例把手感参数集中在 `FIST = {...}` 里，节点写 `charge = {"distance": FIST["dash_distance"]}`、`time = FIST["knock_time"] + 0.1`。函数调用等非常量表达式仍然报"必须是字面量"。

## 平台效果：击退（`gfmod.fx.knockback`）

**用法**：`fx.knockback(skill, victim=None, dir=None, distance=6.0, time=0.4, lift=0.0, stun=0.3, wall_att=0, wall_stun=0.6, falloff=None, anim=True)`，在节点的 `Hit` 里调用。

- `dir`：水平方向；缺省取这次施放最近一个节点的方向（冲刺 / 出拳方向，生成的节点在 `InitSuccess` 里从客户端数据记下），再没有就从施放者指向目标。节点类上有 `cls.direction(skill)`、`cls.origin(skill)`（DirectPos 是球心）、`cls.hits(skill)`。
- `distance / time`：推多远、用多久（速度 = 距离 / 时间）；`lift`：低弧线上抛高度（复用击飞的客户端表现，0 不抛）；`stun`：推完后再硬直多久。
- `falloff=(中心, 半径, 边缘系数)`：离中心越远推得越近，主目标最远。
- `wall_att / wall_stun`：途中撞墙追加的伤害（`PerformDamage` 的 Att）与硬直。
- 参数范围：`0.5 ≤ distance ≤ 30`、`0.1 ≤ time ≤ 2`、`0 ≤ lift ≤ 4`、`0 ≤ stun / wall_stun ≤ 5`，越界抛 `ValueError`。
- 免疫（返回 False）：Boss、免击退（`FIGHT3_KEY_IGNOREKNOCKBACK`）、跳跃 / 飞行中、没有移动控制、非怪物、已死亡；推动本身被拒（例如正在被击飞定身，定身禁止被推）也返回 False。

**为什么原来的冲拳"打不出去"**：原写法是 `PushMoveVictim` 之后接 `PerformThumpMonster`。后者经 `GetThumped → monsteragent.Struck` 调 `StopMoving`，把刚开始的推动截断；
推动速度 18、距离 2–4 米只有 0.1–0.2 秒；冲刺 `hit_over=False` 时玩家穿进怪堆。现在的做法：

1. 先 `monsteragent.Struck(怪, 'gfmod_knock', 推动时长 + stun)`（AI 暂停、停下当前移动、打断怪的技能），再 `m_MoveCtrl.PushMove(怪, 方向, 速度, 时长)`，推动不会再被硬直截断。
2. 推动时长后检查实际位移：不到期望距离的 60% 视为途中被挡（墙、障碍、导航边界），追加 `wall_att` 伤害与 `wall_stun` 硬直。追加伤害要用技能对象，技能已结束就跳过（日志写 `skipped(skill-ended)`），所以示例在拳击后接了一个比推动时长略长的 `Timer`。
3. 冲刺 `stop_on_hit=True`：撞到第一个敌人就停；拳击是下一个节点（`when="after_hit"` 的 DirectPos，球心在角色前方），范围内的敌人都沿出拳方向被打飞。

**日志**：每个目标一行 `GFDIAG knock start victim=… dir=(x,z) dist=… time=… speed=… lift=… stun=…`，或 `GFDIAG knock skip victim=… reason=…`；推完一行 `GFDIAG knock end victim=… moved=… expected=… wall=0/1 wall_damage=…`。
每个节点结束时逻辑层写 `GFDIAG skill logic node-end sid=… node=… hits=…`，客户端写 `skill node end … hits=…`；后续节点因为没命中而不建时写 `chain-stop`。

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
| E4-4 结束与冷却 | `skill node end …`；`skill finish sid=9081 why=end ctrl=True`；技能栏出现读秒 | `why=halt`：被打断。`why=timeout`：结束委托没来。技能栏不读秒：冷却包没到，或 `GetCD` 用的键不对 |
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

## 没做的部分

- 自有英雄壳和自有 Career：示例英雄借的是 205 的模型和职业。
- 第一人称手臂动画（`hand_anim`）、特效（`effect`）、音效（`sound`）三种表现步骤。
- 原语 `JumpCrash`（空中下砸）、`JumpAttack`，以及 `DirectPos` 的扇形 / 圆柱等形状。
- 循环节点：同一个节点建多次、序号大于 0。
- 落地震屏和尘土特效。
- 手柄输入，以及读取玩家在设置里改过的键位冲突。
