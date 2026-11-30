# 示例英雄"拳师"：平时是普通的第一人称持枪英雄，E 变身进入"拳法形态"（没有持续时间，F 退出；死亡 / 复活 / 换关自动退出）。
# 形态内禁用武器（开火、开镜、装填、投掷、武器技能、丢枪都不交给原版；切枪照常——枪保持收起，手炮按切到的那把算），按键改为：
#   右键 = 崩拳（按住蓄力、松开冲拳：冲刺命中第一个敌人即停 -> 拳击把面前的敌人沿出拳方向打飞；空中出拳更快更远，没打中时带着动量继续飞）
#   Shift = 冲天拳（挑飞面前的敌人、自己快速升空到同高并短暂滞空，0.15 秒后可接崩拳 / 砸地 / 手炮）；冷却中时 Shift 交还原版冲刺
#   E = 砸地（按住瞄准：落点处向前铺开的宽扇形指示器（含脚下近身圈）跟准星、最远 25 米；松开后弧线突进扑向落点，落地冲击：敌人原地被短暂挑起、落地后击晕（不击退）；轻点砸向前方一半距离；
#       浮空加成：松开时离地越高伤害越高，5 米及以上 1.5 倍——按住瞄准时准星上显示当前倍率，松手后在空中一直显示这一次的倍率直到落地）
#   准星：常驻手炮的充能条（中心点 + 下方横杠上的一排充能段）；按住砸地时换成倍率数字 + 对称箭头（松手后定格到落地），按住崩拳时换成蓄力进度环（蓄满闪一下）
#   左键 = 手炮（霰弹：准星周围圆形散布 12 发，每发各自判定与结算伤害，远处衰减；每发曳光、命中火花与命中声；4 发充能、逐发恢复，最小间隔 0.33 秒；不阻塞其它技能）
#   Q = 毁天灭地（拳意满时：升空约 14 米 -> 悬停选点 4 秒（俯视、倒计时条，左键砸落、右键切视角）-> 俯冲砸下；整个技能期间免伤且不可命中、怪物不选你）
#   拳意：只在拳法形态内、按造成的伤害与击杀增长，死亡清零；技能栏上方显示，满时提示"就绪"
# 形态外：E 只有"变身"，Q 被吃掉（这个英雄没有原版 E / Q）。
# 自带被动（@hero(passives=)）：硬气功（形态内技能每命中一个敌人得到一份短暂的临时护盾）、乘势（对被击飞 / 击退 / 击晕中的敌人伤害提高）。
# 觉醒：三棵树各 6 个（2 个一级的新机制、2 个三级且满级有质变、2 个三级纯数值），数值都在下面的 AWK_VAL 表里，见文件末尾。
# 技能归类：崩拳 / 砸地 / 冲天拳是主要技能（category="career"：吃"主要技能次数 / 冷却"类秘卷）；毁天灭地与手炮是普通技能（吃"技能伤害"类加成），
# 手炮的伤害按当前手持的主武器的每秒输出定量（形态内可以切枪，切完下一发就按新的那把）、按武器伤害结算（节点 damage={"kind": "weapon", "base": "dps", …}）。
# 数值单位：生命 / 护盾 / 护甲类属性（HPMax / ShieldMax / ArmorMax）写游戏内部单位 = 面板数 ×100（@hero attrs 的 HPMax 7500 = 面板 75）；
# fx.shield / fx.overshield / ctx.heal 等效果函数的数值是面板数。
# 从零的英雄（@hero 不写 base）：自己的 SID / Career（540）/ 模型号（10540），不借任何原版英雄的壳。
# 模型目录 assets/pugilist：第一人称技能手（右手大机械拳套 + 左手护腕手套，原创粗模）、第三人称身体、展示模型与图标，见 tools/README_arms.md / README_body.md。
# 所有技能都是 @skill 从零写的，不以任何原版技能为底；技能手的动作由各技能的 hand_anim 表现步骤驱动（状态名见 assets/pugilist/model.json 的 hand.states）。
#
# 写法：节点（内部类）按声明顺序编号（第 0 个、第 1 个……），依次运行：上一个结束时建下一个；when="after_hit" 的节点只在上一个命中过时才建。
# 类属性是两层共用的参数；charge 给出"蓄力为 0 / 蓄满"时的取值，按蓄力比例插值；Hit 等回调在逻辑层执行，用 cl_action 自由写。
# show 是客户端表现时间线（只在施放者自己的屏幕上执行；节点的 hit 时间线每个节点只执行一次）。
import cl_action
from gfmod import awaken, awaken_level, every, fx, grade, hero, mode, mode_of, node, on, passive, resource, resource_add, resource_value, skill

# ---- 手感参数：集中在这里调（[a, b] 表示 蓄力为 0 时 a、蓄满时 b）----
FIST = {
    "cooldown": 6.0,                  # 冷却（秒）
    "charge_time": 1.0,               # 蓄满要按住多久（秒）
    "hold_move_scale": 0.45,          # 按住蓄力期间移动速度的倍数（松开 / 取消立即恢复）
    "dash_distance": [6.0, 18.0],     # 冲刺距离（米）
    "dash_speed": [32.0, 48.0],       # 冲刺速度（米/秒；18 米约 0.38 秒）
    "air_speed_scale": 1.3,           # 人在空中出拳：速度再乘这个倍数（沿准星方向，含俯仰）
    "air_distance_scale": 1.5,        # 人在空中出拳：距离再乘这个倍数
    "carry_air": 0.6,                 # 空中出拳没撞到敌人：冲刺结束时末速度的这个比例留给自己继续飞（之后重力自然落下）
    "carry_ground": 0.1,              # 地面出拳没撞到敌人：保留的比例（很少）
    "dash_radius": 1.2,               # 冲刺路径的命中半径（米）
    "punch_offset": 1.4,              # 拳击球心在角色前方多远（米）
    "punch_radius": 2.5,              # 拳击范围半径（米）
    "punch_att": [0.8, 2.0],          # 拳击伤害 = 技能 Att x 这个倍数（随蓄力）
    "knock_distance": [7.0, 14.0],    # 主目标被打飞的距离（米，随蓄力）
    "knock_side": 0.6,                # 范围边缘的目标打飞距离是主目标的多少倍
    "knock_time": 0.4,                # 打飞用时（秒）
    "knock_lift": [0.6, 1.4],         # 打飞时的低弧线上抛高度（米）
    "knock_stun": 0.5,                # 落地后的硬直（秒）
    "wall_att": 30000,                # 途中撞墙追加的伤害（Att）
    "wall_stun": 0.8,                 # 撞墙后再硬直（秒）
    "shake_amp": 6.0,                 # 命中震屏幅度
    "hitstop": 0.07,                  # 命中顿帧（秒）
    "fov_punch": -7.0,                # 命中瞬间 FOV 变化（度，负数是往前冲的感觉），随后回弹
    "airborne_bonus": 1.25,           # 打浮空中（被冲天拳挑起）的敌人：伤害与击退距离再乘这个倍数
}
SHIFT = {"cooldown": 0.8}           # 变身 / 退出的切换技能
CANNON = {                          # 手炮（形态内左键，霰弹）：4 发充能，逐发恢复
    "charges": 4, "recover": 1.6, "interval": 0.33,   # 格数、每格恢复（秒）、最小间隔（秒，约每秒 3 发）
    "distance": 45.0,                                 # 射程（米）
    "pellets": 12, "spread": 4.5,                     # 弹丸数、散布半角（度）：准星周围圆形散布，近处几乎全中，远处散开
    "falloff": 0.3,                                   # 伤害随距离线性衰减到射程处的这个倍数
    # 伤害按当前手持的主武器（形态内切枪后下一发就按新的那把）的输出算：一发（12 颗全中）= 主武器 dps_seconds 秒的输出（W("DPS")：一枪 × 每秒枪数，
    # 吃武器的等级、铭刻 / 秘卷改的攻击 / 射速 / 弹道），每颗 = 一发 / 12 × 距离衰减。持续开火每 1.6 秒一发 -> 1.4 / 1.6 ≈ 主武器持续输出的 88%
    # （贴脸全中、不算换弹；弹丸没有弱点暴击、远处散开衰减，实际更低）；4 格充能连发约 1 秒打出 4 × 1.4 = 5.6 秒的输出，是起手爆发，打空后要等。
    "dps_seconds": 1.4,
    "fallback_att": 6.0,                              # 没有可用的主武器（没拿 / 基础武器位 / 那把已不在）：一发 = 技能 Att x 这个倍数（24 万；随恢复时间一起翻倍，持续输出不变）
    "recoil": 2.5,                                    # 开火的镜头后坐（震屏幅度）
}
FIST_GLOW = "#FF8A2A"               # 拳套的橙色辉光（形态准星的倍率 / 蓄力进度）
FIST_PEAK = "#FFE2A0"               # 到顶（蓄满 / 浮空加成满额）时的亮金色
CANNON_CYAN = "#3CD2FF"             # 手炮充能段的亮青蓝
CROSSHAIR = {                       # 拳法形态的准星（替换原版武器准星）
    # 常驻（pips）：中心一个小圆点；正下方一条细横杠（两端各一个小圆点），横杠中间并排手炮的充能段（觉醒"弹仓"加格数时跟着变）。
    # 亮段 = 可用的发数；开一枪最右边的亮段收缩着暗掉；正在恢复的下一段从左往右填；充满时那一段闪一下；没子弹时按左键整条闪红。
    # 长度是 1080p 画布的单位（随分辨率缩放；21:9 等更扁的屏幕整体缩小，保证整个准星不超过屏幕的 25%）
    "default": {"style": "pips", "skill": 9091, "segments": "charges",
                "dot": {"size": 6, "outline": 1.0, "color": CANNON_CYAN},                  # 中心点直径与描边
                "bar": {"length": 256, "thickness": 2.0, "offset": 70, "end_dots": 5,     # 横杠全长（两端点的中心距）、线宽、在中心下方多远、端点直径
                        "color": "#BFEFFF73"},
                "pips": {"shape": "chevron", "width": 26, "height": 10, "spacing": 4,     # 朝右的箭形段：宽 × 高、间距
                         "arc": 5, "outline": 1.0, "glow": 0.6,                            # 中间两段比两端高 5（浅浅的拱形）、描边、亮段柔光
                         "lit": CANNON_CYAN, "dim": "#3CD2FF33", "recharge": "#3CD2FFA0"},
                "hit": True, "empty": "flash"},                                            # 命中时中心闪光；没子弹时按左键：整条变红
    # 按住技能时换上（缺省松开 / 取消即回到常驻的；常驻的充能条这期间变淡，手炮的发数仍看得见）
    "while": {
        # 砸地按住瞄准：中心上方显示浮空加成的倍率（150 = 1.5 倍，随离地高度实时变），下方左右各 5 个箭头由内向外点亮（每个 0.1 倍），满额时变亮金色并脉动；
        # until="land"：松手后跃起 / 扑落的整个空中过程一直显示这一次结算用的倍率（定格在松手那一刻，不再变；满额的金色与脉动照旧），落地冲击时才回到常驻的充能条
        "9082:aim": {"style": "value", "value": "slam_mult", "format": "{:.0f}", "scale": 100, "ticks": 5,
                     "color": FIST_GLOW, "full_color": FIST_PEAK, "base": "dim", "until": "land"},
        # 崩拳按住蓄力：外圈进度环按蓄力比例填充，蓄满时向外闪一圈并变亮金色
        "9081:charge": {"style": "progress", "size": 30, "thickness": 3.0, "color": FIST_GLOW, "full_color": FIST_PEAK, "base": "dim"},
    },
}
SLAM = {                            # 砸地（形态内 E）：按住瞄准（落点处向前铺开的宽扇形指示器），松开后弧线突进扑向落点，落地冲击
    "cooldown": 7.0,
    "max_range": 25.0, "tap": 0.5, "tap_time": 0.15,             # 最远落点距离（米）；轻点（按住不到 tap_time 秒）时落点取最远距离的几成
    "move_scale": 0.45,                                           # 按住瞄准期间移动速度的倍数（松开 / 取消立即恢复）
    "hop_speed": 16.0, "hop_time": 0.15, "hop_lift": 1.3,         # 起跳：速度、时长（秒）、向上分量（只在地面上起冲时加；人在空中直接俯冲）
    "dive_speed": 45.0, "dive_time": 0.6,                         # 扑向落点：速度（米/秒）、最长时间（到点即停；25 米约 0.55 秒）
    "length": 9.5, "angle": 150.0, "near": 1.8, "height": 3.0,    # 冲击范围（cone）：从落点向前铺开的扇形（长度、全角）+ 落点周围 near 米的近身圈（身后两侧也算）
    "att": 1.4,                                                   # 伤害倍数
    "air_full": 5.0, "air_max": 1.5,                              # 浮空加成：松开释放那一刻离地越高伤害越高——地面 1 倍，离地 air_full 米及以上 air_max 倍，
                                                                  # 中间线性、封顶。量的是松开那一刻（技能放出、自己的起跳之前）：地面上砸恰好 1 倍，
                                                                  # 按住瞄准时准星上的数就是松手后结算的数。冲天拳升到 6 米、滞空 0.2 秒，到顶附近松手满额，
                                                                  # 下落途中松手按当时的高度（掉 1 米约 0.4 秒，仍有 1.4 倍以上）
    "launch_height": 1.2, "launch_time": 0.5,                     # 命中的敌人原地被短暂、低矮地挑起（不做水平位移）：高 1.2 米、滞空 0.5 秒——
                                                                  # 约原来击退上抛（1.1 米）的高度，仍在崩拳的打击范围里（空中出拳可接、浮空加成照算）；
                                                                  # 比冲天拳的挑飞（6 米 / 1.6 秒）短得多，砸地是"震起 + 晕"而不是"打上天"
    "stun": 0.9,                                                  # 落地后眩晕（秒；定身 + 头顶转圈的星星，Boss / 免控不吃）
    "shake_amp": 8.0,
}
FINALE = {                          # 终结技"毁天灭地"（形态内 Q，拳意满时）
    "rage_max": 100, "rage_per_damage": 0.002, "rage_per_kill": 3.0,   # 拳意上限；每点伤害 / 每次击杀加多少（只在拳法形态内增长，死亡清零）
    "rise_speed": 35.0, "rise_time": 0.4,                              # 升空：速度、时长（约 14 米；受控上升，不靠跳跃初速度）
    "hover_time": 4.0, "mark_radius": 7.0, "mark_range": 30.0,         # 悬停选点：最长时间（屏幕中下方倒计时条；左键提前砸落）、落点圈半径、最远水平距离
    "view": "topdown", "view_key": "Mouse1", "view_height": 16.0,      # 悬停时的视角：topdown 俯视 / normal 第一人称；右键切换；俯视镜头高度
    "dive_speed": 55.0, "dive_time": 1.2,                              # 俯冲：速度、最长时间（到点即停）
    "radius": 8.0, "att": 4.0,                                         # 落地冲击半径、伤害倍数
    "knock_distance": 9.0, "knock_lift": 2.5, "stun": 1.5,             # 击飞（向外）与落地后击晕
    "invulnerable": 6.0,                                               # 技能期间免伤、不可命中（敌方攻击判定直接略过你，怪物不选你）；技能结束即移除
    "air_shield_pct": 12.0, "air_shield_tick": 0.2,                    # 升空 + 悬停期间慢慢回护盾：每秒回护盾上限的这么多 %（每 tick 秒结算一次；取逻辑帧 0.04 秒的整数倍）；
                                                                       # 俯冲开始即停（俯冲最多 1.2 秒、到点即停，算进去只是多一两跳）。升空 0.4 + 悬停 4 秒 ≈ 回满 53%；
                                                                       # "天崩"悬停 +1 / 1.5 / 2 秒 → 约 65% / 71% / 77%；被打断、死亡、落地都停
}
PASSIVE = {                         # 英雄自带的两个被动（@passive，挂在 @hero(passives=) 上）
    "guard_hit_shield": 20,         # 硬气功：崩拳 / 砸地 / 冲天拳 / 毁天灭地每命中一个敌人，得到这么多临时护盾（面板数；同一次施放对同一个敌人只算一次，
                                    # 一拳打到三个敌人是 60）。手炮是武器，不算。0 = 关掉
    "guard_on": "none",             # 另一种触发（按伤害事件、带内置冷却）："hurt" 受到伤害后 / "hit" 造成伤害后 / "both" / "none" 不用
    "guard_shield": 40,             # ↑ 那种触发给的临时护盾（面板数）
    "guard_time": 4.0,              # 临时护盾持续（秒）：到期收回没被打掉的部分（游戏的"过量护盾"：护盾上限与当前护盾同加，受伤先扣它）
    "guard_cooldown": 3.0,          # "guard_on" 那种触发的内置冷却（秒）
    "press_bonus": 30,              # 乘势：对处在击飞（冲天拳、砸地）/ 击退（崩拳、终结技）/ 击晕（砸地、终结技）中的敌人，造成的伤害 +这么多 %
}
SKYWARD = {                         # 冲天拳（形态内 Shift）：挑飞面前的敌人，自己快速升空并短暂滞空，可接崩拳 / 砸地 / 手炮
    "cooldown": 8.0,
    "radius": 2.2, "offset": 1.8,                     # 挑飞范围（球心在前方多远）
    "rise_height": 6.0, "rise_time": 0.18,            # 自己升空：高度（米）、用时（秒；受控快速上升；路径上有顶 / 空气墙时自动降低）。
                                                      # 以前压在 4.5 米是因为逻辑层的场景盒（地图里最高碰撞体的顶）把更高的位移包丢掉、技能被打断；
                                                      # 现在受控位移期间平台不做这项检查（结束时人在盒外才拉回盒内），6 米约是普通跳跃的 5 倍、
                                                      # 高过大多数怪物头顶，下落约 1 秒（4.5 米时约 0.9 秒），空中接崩拳 / 砸地 / 手炮更从容
    "float_time": 0.2,                                # 到顶后滞空（秒），之后正常下落
    "launch_height": 6.0, "launch_time": 1.6,         # 敌人被挑飞的高度与浮空时长（与自己同高，便于空中接崩拳）
    "blocking": 0.18,                                 # 起手后这么多秒（= 升空用时，起跳完成）内不能接别的技能，之后按别的技能会打断冲天拳直接衔接
}


def _lerp(pair, k):
    return pair[0] + (pair[1] - pair[0]) * k


# ---- 觉醒（@awaken，在文件末尾声明）：三棵树各 6 个 = 2 个一级的新机制（A）+ 2 个三级、满级有质变（B）+ 2 个三级纯数值（C） ----
# 每级的数值都在 AWK_VAL 里：mods 引用它；写在技能回调里的效果也从它取；desc / desc_max 用占位符（{mulN} / {addN} 来自 mods，
# 其余经类体 vals = AWK_VAL[...] 按名字引用，SDK 按等级渲染）——改数只改这里。列表 = 每级一个（下标 = 等级 - 1），单个数 = 各级相同。
# "满级"效果在回调里按 awaken_level(...) >= 3 判断。号段 18500–19999；18521–18525 是等级被动、18531 / 18532 是自带被动。
AWK = {
    # 树 1 拳劲：A 借力打力 / 回身拳，B 崩山步 / 连环劲，C 一息蓄劲 / 裂地
    "leverage": 18513, "rebound": 18514, "mountain_step": 18501, "chain_force": 18515, "single_breath": 18502, "earth_split": 18504,
    # 树 2 炮火：A 引爆 / 余弹回填，B 扩容弹仓 / 枪炮同源，C 速装 / 密集弹幕
    "detonate": 18516, "scavenge": 18517, "magazine": 18505, "gun_kinship": 18518, "quick_reload": 18506, "dense_barrage": 18507,
    # 树 3 怒意：A 金钟罩 / 余烬，B 铁布衫 / 怒火中烧，C 天崩 / 满溢
    "golden_bell": 18519, "embers": 18511, "iron_cloth": 18520, "seething": 18509, "skyfall": 18510, "overflow": 18512,
}
# 停用的号（不复用）：18503 升龙余韵（"挑中浮空敌人返还冷却"并进了连环劲）、18508 铁拳护体（"技能命中回护盾"与硬气功 / 铁布衫重复）
AWK_VAL = {
    # 树 1 拳劲
    "leverage": {"ratio": 50, "stun": 0.6, "radius": 2.5, "wall": 100},       # 被打飞的敌人撞到别的敌人：这一拳 ratio% 的伤害 + 晕 stun 秒（撞人判定半径）；撞墙伤害 +wall%
    "rebound": {"icd": 3},                                                    # 崩拳击杀重置崩拳冷却：内置冷却（秒）
    "mountain_step": {"dash": [1.15, 1.3, 1.5], "knock": [10, 20, 35]},      # 冲刺距离倍数、击退距离 +%；满级贯穿
    "chain_force": {"cut": [0.4, 0.7, 1.0], "icd": 6},                        # 命中受控敌人：其余主要技能冷却 -秒（每次施放一次）；满级刷新冲天拳的内置冷却
    "single_breath": {"charge": [0.85, 0.7, 0.55]},                           # 崩拳蓄满时间倍数
    "earth_split": {"area": [1.1, 1.2, 1.3], "stun": [0.3, 0.6, 0.9]},       # 砸地范围倍数、眩晕 +秒
    # 树 2 炮火
    "detonate": {"radius": 3.5, "pct": 25},                                   # 手炮打受控敌人：radius 米内的其他敌人吃一发全中的 pct%（爆炸），每段控制一次
    "scavenge": {"icd": 3, "advance": 15},                                    # 手炮击杀返还 1 发的内置冷却；主要技能命中时手炮正在恢复的那发推进 %（每次施放一次）
    "magazine": {"charges": [1, 2, 3], "half": 50},                           # 充能 +发；满级打空时下一发恢复 -%
    "gun_kinship": {"dmg": [15, 30, 45], "elem": [20, 40, 60], "free": 25},   # 手炮伤害系数 +%、元素异常累积 +%；满级每发 free% 不耗充能
    "quick_reload": {"recover": [0.9, 0.8, 0.7]},                             # 每发恢复时间倍数
    "dense_barrage": {"pellets": [2, 4, 6], "spread": [0.9, 0.8, 0.7]},       # 弹丸 +颗、散布倍数
    # 树 3 怒意
    "golden_bell": {"cut": 20, "convert": 50, "cap": 15},                     # 有硬气功护盾时受伤 -%；一份到期时没打掉部分的 convert% 转拳意（每次最多 cap）
    "embers": {"shield": 40, "time": 4},                                      # 拳意满、身上没有硬气功护盾：自动补一份（每秒检查）
    "iron_cloth": {"shield": [5, 10, 15], "time": [1, 2, 3], "radius": 6, "damage": 400, "knock": 5, "icd": 4},   # 硬气功护盾 +点 / +秒；满级被打光时冲击波（面板伤害、击退米数、内置冷却）
    "seething": {"gain": [1.25, 1.5, 1.8], "keep": 30},                       # 拳意获取倍数；满级放出终结技后保留的拳意
    "skyfall": {"area": [1.15, 1.3, 1.45], "dmg": [20, 40, 60], "hover": [1.0, 1.5, 2.0]},   # 终结技范围倍数、伤害 +%、悬停 +秒
    "overflow": {"dmg": [10, 20, 30]},                                        # 拳意满时技能伤害 +%
}
MAIN_SKILLS = (9081, 9082, 9083)      # 主要技能（崩拳 / 砸地 / 冲天拳）：连环劲在它们之间互减冷却，余弹回填认它们的命中
GUARD = "iron_shirt"                 # 硬气功临时护盾的来源标签（fx.overshield(source=)）：金钟罩 / 余烬 / 铁布衫按它认


def _lvl(who, key):
    return awaken_level(who, AWK[key])


def _v(key, name, who):
    """AWK_VAL[key][name] 在 who（技能 / 英雄 / ctx.owner）身上这个觉醒的等级下的值；没有这个觉醒返回 None。"""
    level = _lvl(who, key)
    if level <= 0:
        return None
    v = AWK_VAL[key][name]
    return v[min(level, len(v)) - 1] if isinstance(v, list) else v


def _overflow(skill):
    """拳意满时"满溢"觉醒的伤害倍数（没有 / 拳意不满时 1）。"""
    bonus = _v("overflow", "dmg", skill)
    if bonus and resource_value(skill, "rage") >= FINALE["rage_max"]:
        return 1.0 + bonus / 100.0
    return 1.0


def _att(skill, base):
    """伤害（Att）：拳意满时有"满溢"觉醒的加成。"""
    return int(base * _overflow(skill))


def _guard_grant(who, amount, time):
    """给一份硬气功临时护盾（铁布衫加量、加时）；到期 / 被打光的回调接金钟罩 / 铁布衫满级。"""
    amount += _v("iron_cloth", "shield", who) or 0
    time += _v("iron_cloth", "time", who) or 0
    return fx.overshield(who, amount, time, source=GUARD, on_expire=_guard_expired, on_break=_guard_broken)


def _guard_expired(hero, left):
    """一份硬气功护盾到期（金钟罩）：没被打掉的部分按比例转成拳意（每次最多 cap 点；同一次施放给的几份同一帧到期，平台合成一份）。"""
    G = AWK_VAL["golden_bell"]
    if left > 0 and _lvl(hero, "golden_bell") > 0:
        resource_add(hero, "rage", min(G["cap"], left * G["convert"] / 100.0), "golden_bell")


def _guard_broken(hero):
    """硬气功护盾被伤害打光（铁布衫满级）：冲击波——半径内的敌人受伤并被向外震退（内置冷却）。"""
    C = AWK_VAL["iron_cloth"]
    if _lvl(hero, "iron_cloth") >= 3 and fx.internal_cooldown(hero, "iron_cloth", C["icd"]):
        vCenter = hero.GetPos()
        for oEnemy in fx.area(hero, C["radius"], C["damage"]):
            fx.knockback(hero, victim=oEnemy, away_from=vCenter, distance=C["knock"], time=0.35, lift=0.8, stun=0.2)


def _on_hit(skill, sid, guard=True):
    """形态内技能命中一个敌人的共通效果（sid = 这次施放的技能号）。在这一下的击飞 / 击退 / 击晕之前调用："受控"指命中前的状态。
    硬气功（每命中一个敌人一份临时护盾，同一次施放对同一个敌人只给一次；guard=False：手炮是武器，不算）；
    连环劲（主要技能 / 终结技命中受控的敌人：其余主要技能减冷却，满级刷新冲天拳）；余弹回填（主要技能命中：推进手炮正在恢复的那一发）。"""
    oVictim = fx.victim(skill)
    if guard and PASSIVE["guard_hit_shield"] > 0:
        seen = skill.m_Cache.setdefault("gf_guard_hit", set())      # m_Cache 每次施放一份
        key = getattr(oVictim, "m_ID", None)
        if oVictim is not None and key not in seen:
            seen.add(key)
            _guard_grant(skill, PASSIVE["guard_hit_shield"], PASSIVE["guard_time"])
    cut = _v("chain_force", "cut", skill)
    if cut and (sid in MAIN_SKILLS or sid == 9084) and fx.is_controlled(oVictim) is not None:
        if not skill.m_Cache.get("gf_chain"):
            skill.m_Cache["gf_chain"] = True
            for other in MAIN_SKILLS:
                if other != sid:
                    fx.refund_cooldown(skill, cut, sid=other)
        if (_lvl(skill, "chain_force") >= 3 and fx.charges_left(skill, 9083) == 0
                and fx.internal_cooldown(skill, "chain_force", AWK_VAL["chain_force"]["icd"])):
            fx.refund_charge(skill, 9083)                           # 满级：冲天拳直接转好
    if sid in MAIN_SKILLS and _lvl(skill, "scavenge") > 0 and not skill.m_Cache.get("gf_scavenge"):
        skill.m_Cache["gf_scavenge"] = True
        fx.advance_recharge(skill, 9091, AWK_VAL["scavenge"]["advance"] / 100.0)


def _fist_strike(cls, skill, falloff=None):
    """崩拳打中一个敌人：伤害、回身拳（击杀重置冷却）、共通命中效果、沿出拳方向打飞（崩山步加远；借力打力：撞到别的敌人追加伤害 + 击晕、撞墙更痛）。
    拳击节点与崩山步满级"贯穿"的冲刺节点共用。"""
    k = cls.charge(skill)                          # 0..1：这次蓄了多少
    oVictim = fx.victim(skill)
    bonus = FIST["airborne_bonus"] if fx.airborne(skill) else 1.0      # 打浮空中（被冲天拳挑起）的敌人有加成
    iAtt = _att(skill, skill.m_Cache["Att"] * _lerp(FIST["punch_att"], k) * bonus)
    cl_action.PerformDamage(skill, {"Att": iAtt})
    if (_lvl(skill, "rebound") > 0 and oVictim is not None and oVictim.IsDead()
            and fx.internal_cooldown(skill, "rebound", AWK_VAL["rebound"]["icd"])):
        fx.refund_charge(skill, 9081)              # 回身拳：崩拳冷却在出手时（UsePerform）就开始了，击杀直接把它转好
    _on_hit(skill, 9081)
    knock = _lerp(FIST["knock_distance"], k) * (1.0 + (_v("mountain_step", "knock", skill) or 0) / 100.0)
    wall, others = FIST["wall_att"], None
    if _lvl(skill, "leverage") > 0:
        L = AWK_VAL["leverage"]
        wall *= 1.0 + L["wall"] / 100.0
        others = {"att": iAtt * L["ratio"] / 100.0, "stun": L["stun"], "radius": L["radius"]}
    fx.knockback(skill, dir=cls.direction(skill), distance=knock, time=FIST["knock_time"], lift=_lerp(FIST["knock_lift"], k),
                 stun=FIST["knock_stun"], wall_att=wall, wall_stun=FIST["wall_stun"], falloff=falloff, airborne_scale=FIST["airborne_bonus"],
                 hit_others=others)


@skill(sid=9081, icon="assets/icons/skills/9081.png", cooldown=FIST["cooldown"], hold=True, charge_time=FIST["charge_time"], hold_move_scale=FIST["hold_move_scale"],
       category="career",                              # 主要技能：秘卷 / 祝福里"主要技能次数 / 冷却 / 使用主要技能时"的效果对它生效
       name={"SimpleCN": "崩拳", "TraditionCN": "崩拳", "English": "Collapsing Fist"},
       desc={"SimpleCN": "按住蓄力（最多 1 秒），松开向准星方向冲出：撞到第一个敌人即停，一拳把面前的敌人沿出拳方向打飞；撞墙额外受伤。蓄力越久冲得越远、打得越重。",
             "English": "Hold to charge (up to 1 s), release to dash toward the crosshair: stop at the first enemy and punch everything in front "
                        "flying along the punch; extra damage on wall impact. Longer charge, longer dash, harder hit."})
class CollapsingFist:
    m_BaseAttrData = {"Att": 60000}
    show = {"hold": [{"do": "hand_anim", "state": "ChargeStart", "fade": 0.05}],          # 按住蓄力：拳套后拉（接 ChargeLoop 循环）
            "start": [{"do": "fov", "delta": 10.0, "time": 0.12},
                      {"do": "hand_anim", "state": "Punch", "fade": 0.03}]}                 # 松开：冲拳（一次性，结束回形态待机）

    class Dash(node.WinkPos):                          # 冲刺：命中第一个敌人即停；人在空中时沿准星方向（含俯仰）冲
        radius = FIST["dash_radius"]
        target = "enemy"
        stop_on_hit = True
        pitch = True
        air_speed_scale = FIST["air_speed_scale"]
        air_distance_scale = FIST["air_distance_scale"]
        carry_air = FIST["carry_air"]
        carry_ground = FIST["carry_ground"]
        charge = {"distance": FIST["dash_distance"], "speed": FIST["dash_speed"]}
        # 崩山步满级：mods 的 "Dash.stop_on_hit" 在 3 级 -1（布尔参数按 0 / 1 修正，两层同一条）：冲刺不再停在第一个敌人身上

        @classmethod
        def Hit(cls, skill):
            if _lvl(skill, "mountain_step") >= 3:     # 贯穿：路径上的敌人各吃一拳、被一并打飞（拳击节点不再打它们）
                skill.m_Cache.setdefault("gf_pierced", set()).add(getattr(fx.victim(skill), "m_ID", None))
                _fist_strike(cls, skill)

    class Punch(node.DirectPos):                       # 拳击：只在冲刺撞到敌人时出（没撞到就冲满距离结束）
        when = "after_hit"
        center = "front"
        offset = FIST["punch_offset"]
        radius = FIST["punch_radius"]
        target = "enemy"
        show = {"hit": [{"do": "hitstop", "time": FIST["hitstop"], "scale": 0.05},
                        {"do": "sound", "path": "sound_hit", "at": "end"},
                        {"do": "camera_shake", "time": 0.22, "speed": 18.0, "amp": [1.5, 0.0, FIST["shake_amp"]]},
                        {"do": "fov", "delta": FIST["fov_punch"], "time": 0.04, "back": 0.12}]}

        @classmethod
        def Hit(cls, skill):
            if getattr(fx.victim(skill), "m_ID", None) in skill.m_Cache.get("gf_pierced", ()):
                return                                 # 贯穿的冲刺已经打过它
            _fist_strike(cls, skill, falloff=(cls.origin(skill), FIST["punch_radius"], FIST["knock_side"]))   # 离球心越远打得越近

    class Recover(node.Timer):                         # 收招：技能多留 0.5 秒（打飞与撞墙判定在技能结束前完成）
        time = FIST["knock_time"] + 0.1


@skill(sid=9082, icon="assets/icons/skills/9082.png", cooldown=SLAM["cooldown"], category="career",
       gauges={"slam_mult": {"from": "height", "curve": [[0.0, 1.0], [SLAM["air_full"], SLAM["air_max"]]]}},   # 浮空加成：两层同一条曲线（准星显示 / 落地结算）
       aim={"max_range": SLAM["max_range"], "shape": "cone", "near": SLAM["near"], "radius": SLAM["length"], "angle": SLAM["angle"],
            "tap": SLAM["tap"], "tap_time": SLAM["tap_time"], "move_scale": SLAM["move_scale"],
            "line": False},                                  # 只画落点区域（扇形 + 近身圈），不画从自己指向落点的线
       name={"SimpleCN": "砸地", "TraditionCN": "砸地", "English": "Ground Slam"},
       desc={"SimpleCN": "按住瞄准落点，松开后跃起扑向落点、砸地：落点周围与前方扇形内的敌人受到伤害，被原地短暂震起，落地后眩晕。轻点直接砸向前方。"
                         "浮空加成：松开时离地越高伤害越高，离地 5 米及以上达到最高 1.5 倍（准星上显示当前倍率）。",
             "English": "Hold to aim, release to leap at the spot and slam: enemies around the landing point and in the wide cone ahead are hit, briefly bounced up in place, and stunned on landing. Tap to slam straight ahead. "
                        "Aerial bonus: the higher you are when you release, the harder it hits, up to 1.5x damage at 5 m or more above the ground (the crosshair shows the current multiplier)."})
class GroundSlam:
    m_BaseAttrData = {"Att": 50000}
    m_ForbidRule = 0                                   # 突进期间不加禁止规则
    show = {"hold": [{"do": "hand_anim", "state": "SlamRaise", "fade": 0.06}]}      # 按住瞄准：双拳举过头顶（接 SlamHold 循环；起跳 SlamHold、扑向落点 SlamDive）

    class Hop(node.JumpAttack):                        # 短促的弧线起跳（受控突进，不靠重力）；人在空中时直接朝落点
        toward = "mark"
        lift = SLAM["hop_lift"]
        speed = SLAM["hop_speed"]
        time = SLAM["hop_time"]
        stop_on_hit = False
        show = {"start": [{"do": "hand_anim", "state": "SlamHold", "fade": 0.06}]}       # 起跳：双拳举过头顶（瞄准期间手被别的技能动过也拉回来）

    class Dive(node.JumpAttack):                       # 高速直扑落点：碰到地面 / 敌人或到点即停
        toward = "mark"
        speed = SLAM["dive_speed"]
        time = SLAM["dive_time"]
        # 扑向落点：循环的下砸姿势，一直到落地（Impact 的 SlamLand）。可选状态：示例自带的手臂没有它（跳过、保持 SlamHold），
        # 作者自己的手臂在 model.json 的 hand.states 里列上 SlamDive 就会播（约定见 tools/README_arms.md「可选状态 SlamDive」）
        show = {"start": [{"do": "hand_anim", "state": "SlamDive", "fade": 0.05, "optional": True}]}

    class Impact(node.DirectPos):                      # 落地瞬间：从落点向前铺开的宽扇形 + 落点近身圈，朝突进方向
        shape = "cone"
        near = SLAM["near"]
        radius = SLAM["length"]
        angle = SLAM["angle"]
        height = SLAM["height"]
        center = "self"
        facing = "dash"
        target = "enemy"
        show = {"start": [{"do": "camera_shake", "time": 0.35, "speed": 14.0, "amp": [0.0, 0.0, SLAM["shake_amp"]]},
                          {"do": "effect", "path": "explosion_small", "at": "end", "time": 1.5, "scale": 1.5},
                          {"do": "sound", "path": "sound_slam", "at": "end"},
                          {"do": "hand_anim", "state": "SlamLand", "fade": 0.03}],            # 落地：双拳砸到底
                "hit": [{"do": "hitstop", "time": 0.06, "scale": 0.05}]}

        @classmethod
        def Hit(cls, skill):
            # 浮空加成：松开释放那一刻的离地高度按 gauges 的曲线换成倍数（1 -> 1.5，封顶），客户端准星显示的是同一个数
            cl_action.PerformDamage(skill, {"Att": _att(skill, skill.m_Cache["Att"] * SLAM["att"] * cls.gauge(skill, "slam_mult"))})
            _on_hit(skill, 9082)
            fx.launch(skill, height=SLAM["launch_height"], time=SLAM["launch_time"])        # 原地短暂挑起（受控状态 launch：乘势 / 连环劲 / 引爆照认）
            fx.stun(skill, time=SLAM["stun"] + (_v("earth_split", "stun", skill) or 0.0))   # 落地后再晕（fx.stun 缺省等浮空结束）；裂地加时

    class Recover(node.Timer):                         # 收招
        time = 0.25


@skill(sid=9083, icon="assets/icons/skills/9083.png", cooldown=SKYWARD["cooldown"], blocking=SKYWARD["blocking"], category="career",
       name={"SimpleCN": "冲天拳", "TraditionCN": "沖天拳", "English": "Skyward Fist"},
       desc={"SimpleCN": "向前上方挥出一拳并快速升空：面前的敌人受到伤害并被挑飞到与你同高；空中可立刻接崩拳、砸地或手炮。",
             "English": "A rising punch that rockets you upward: enemies in front are launched to your height. Chain into Collapsing Fist, Ground Slam or the Hand Cannon mid-air."})
class SkywardFist:
    m_BaseAttrData = {"Att": 45000}
    m_ForbidRule = 0                                   # 技能期间不加禁止规则

    class Uppercut(node.DirectPos):                    # 起手：挑飞面前的敌人
        radius = SKYWARD["radius"]
        center = "front"
        offset = SKYWARD["offset"]
        target = "enemy"
        show = {"start": [{"do": "sound", "path": "sound_hit", "at": "self"},
                          {"do": "hand_anim", "state": "Uppercut", "fade": 0.03}],           # 自下而上的勾拳
                "hit": [{"do": "camera_shake", "time": 0.12, "speed": 14.0, "amp": [0.0, 0.0, 2.5]},
                        {"do": "sound", "path": "sound_hit_rock", "at": "end"}]}

        @classmethod
        def Hit(cls, skill):
            cl_action.PerformDamage(skill, {"Att": _att(skill, skill.m_Cache["Att"])})
            _on_hit(skill, 9083)
            fx.launch(skill, height=SKYWARD["launch_height"], time=SKYWARD["launch_time"])   # Boss / 霸体 / 免控的怪不吃，返回 False

    class Rise(node.JumpAttack):                       # 受控快速升空（不是跳跃初速度 + 重力的慢起）
        toward = "up"
        speed = SKYWARD["rise_height"] / SKYWARD["rise_time"]
        time = SKYWARD["rise_time"]
        stop_on_hit = False

    class Float(node.Timer):                           # 到顶滞空，之后正常下落
        time = SKYWARD["float_time"]
        hover = True


@skill(sid=9091, icon="assets/icons/skills/9091.png", cooldown=CANNON["recover"], charges=CANNON["charges"], interval=CANNON["interval"], blocking=False,
       name={"SimpleCN": "手炮", "TraditionCN": "手炮", "English": "Hand Cannon"},
       desc={"SimpleCN": "拳法形态下的左键：一发霰弹，准星周围散开十几颗弹丸，贴脸全中、远了散开衰减。4 发充能，逐发恢复。"
                         "伤害按当前手持的主武器计算（拳法形态内可以切枪，切换后下一发就按新的那把）：一发全中约等于它 1.4 秒的输出，并享受它的铭刻与武器加成；没有主武器时按固定伤害。",
             "English": "Fist Stance LMB: a shotgun blast of a dozen pellets around the crosshair: devastating up close, spreading and weakening with range. 4 charges, refilled one by one. "
                        "Scales with the main weapon currently in hand (you can switch weapons in Fist Stance; the next blast uses the new one): a full blast is about 1.4 s of its output "
                        "and benefits from its inscriptions and weapon bonuses; "
                        "fixed damage without a main weapon."})
class HandCannon:
    m_BaseAttrData = {"Att": 40000}                    # 没有可用主武器时的底数（× CANNON["fallback_att"]）
    show = {"start": [{"do": "camera_shake", "time": 0.08, "speed": 22.0, "amp": [0.0, 0.0, CANNON["recoil"]]},
                      {"do": "fov", "delta": -2.0, "time": 0.03, "back": 0.08},
                      {"do": "sound", "path": "sound_shotgun", "at": "self"},
                      {"do": "hand_anim", "state": "CannonFire", "fade": 0.02}]}       # 拳面炮口后坐（连发时从头再播）

    @classmethod
    def Start(cls, skill):
        # 开火时这一发已经扣了充能（UsePerform 先 AddColdTime 再进 Action）
        if _lvl(skill, "gun_kinship") >= 3 and fx.chance(AWK_VAL["gun_kinship"]["free"] / 100.0):
            fx.refund_charge(skill, 9091)              # 枪炮同源满级：这一发不消耗充能
        if _lvl(skill, "magazine") >= 3 and fx.charges_left(skill, 9091) == 0:
            fx.advance_recharge(skill, 9091, AWK_VAL["magazine"]["half"] / 100.0)    # 扩容弹仓满级：打空了，下一发的恢复减半

    class Shot(node.RayCast):                          # 霰弹：逻辑层按客户端报的起点 / 准星方向逐发打射线，每发打中的敌人各调一次 Hit
        # 按主武器的每秒输出定量、按武器伤害结算（WeaponDamage）：武器的元素、幸运一击、铭刻 / 武器向秘卷生效，能打碎隐藏门（秘境门，需要"寻踪探秘"）
        damage = {"kind": "weapon", "base": "dps", "scale": CANNON["dps_seconds"], "fallback": CANNON["fallback_att"]}
        distance = CANNON["distance"]
        pellets = CANNON["pellets"]
        spread = CANNON["spread"]
        falloff = CANNON["falloff"]
        target = "enemy"
        show = {"start": [{"do": "tracer", "time": 0.06, "width": 0.05},                       # 每发一条曳光
                          {"do": "effect", "path": "hit_flesh", "at": "hits", "time": 1.0, "scale": 0.7},   # 每发打中敌人处的火花
                          {"do": "sound", "path": "sound_hit", "at": "hits"}]}                   # 命中声（最多 3 个）

        @classmethod
        def Hit(cls, skill):
            oVictim = fx.victim(skill)
            bControlled = fx.is_controlled(oVictim) is not None
            elem = _v("gun_kinship", "elem", skill)
            if elem and not skill.m_Cache.get("gf_elem"):
                # 枪炮同源：元素异常的触发率 = DebuffProb × DebuffFactor（百分数，缺省 100）× 受击者系数（cl_abnormalconf.py:104-106），这次施放的 DebuffFactor 提高
                skill.m_Cache["gf_elem"] = True
                skill.m_Cache["DebuffFactor"] = int(round(skill.m_Cache.get("DebuffFactor", 100) * (1.0 + elem / 100.0)))
            mult = _overflow(skill) * (1.0 + (_v("gun_kinship", "dmg", skill) or 0) / 100.0)
            cls.deal(skill, mult)                      # 平台按 damage 算这一颗：主武器 DPS × 0.7 / 12 × 距离衰减；参数是额外倍率（满溢、枪炮同源）
            _on_hit(skill, 9091, guard=False)          # 手炮算武器：不触发硬气功
            if (_lvl(skill, "scavenge") > 0 and oVictim is not None and oVictim.IsDead()
                    and fx.internal_cooldown(skill, "scavenge", AWK_VAL["scavenge"]["icd"])):
                fx.refund_charge(skill, 9091)          # 余弹回填：击杀返还 1 发
            if bControlled and _lvl(skill, "detonate") > 0 and fx.once_per_control(oVictim, "detonate"):
                D = AWK_VAL["detonate"]                # 引爆：在受控的敌人身上炸开，周围的其他敌人吃一发全中的 pct%（按爆炸结算）
                for oOther in fx.enemies_near(skill, D["radius"], center=oVictim.GetPos(), exclude=[oVictim]):
                    cls.deal_to(skill, oOther, D["pct"] / 100.0 * CANNON["pellets"] * mult, explosion=True)


@resource(id="rage", max=FINALE["rage_max"], gain={"damage": FINALE["rage_per_damage"], "kill": FINALE["rage_per_kill"]},
          only_in_mode="fist", name={"SimpleCN": "拳意", "TraditionCN": "拳意", "English": "Fury"})
class Rage:
    pass


def _air_shield(skill):
    """毁天灭地升空 + 悬停期间的一跳回盾（fx.every_during 每 air_shield_tick 秒调一次）；悬停结束后返回 False 停止。"""
    if skill.m_Cache.get("gf_air_done"):
        return False
    hero = skill.GetAttack()
    per_tick = hero.QueryAttr("ShieldMax") / 100.0 * FINALE["air_shield_pct"] / 100.0 * FINALE["air_shield_tick"]   # 面板数
    if per_tick > 0:
        fx.shield(skill, per_tick)
    return True


@skill(sid=9084, icon="assets/icons/skills/9084.png", cooldown=1.0, cost={"rage": "full"},
       name={"SimpleCN": "毁天灭地", "TraditionCN": "毀天滅地", "English": "Cataclysm"},
       desc={"SimpleCN": "拳意满时可用：腾空而起，悬停选定落点（地面圆圈，左键确认或超时），俯冲砸下，摧毁一大片敌人。空中免伤；升空与悬停期间每秒恢复 12% 护盾上限的护盾。",
             "English": "Needs full Fury: soar up, pick a landing spot (ground ring; LMB to confirm), then dive and smash a wide area. Immune to damage while airborne; "
                        "restores 12% of max shield per second while rising and hovering."})
class Cataclysm:
    m_BaseAttrData = {"Att": 60000}
    m_ForbidRule = 0

    @classmethod
    def Start(cls, skill):
        hover_bonus = _v("skyfall", "hover", skill) or 0.0                 # "天崩"延长的悬停时间，免伤跟着延长
        fx.invulnerable(skill, FINALE["invulnerable"] + hover_bonus)       # 免伤害（兜住持续伤害、场景伤害）；技能结束（含被打断）即移除
        fx.untargetable(skill, FINALE["invulnerable"] + hover_bonus)       # 不可命中：敌方的子弹 / 近战 / 范围判定略过你，怪物不选你；结束时补回仇恨
        if _lvl(skill, "seething") >= 3:                                  # 怒火中烧满级：保留一部分拳意（花费在 Start 之前已扣到 0）
            resource_add(skill, "rage", AWK_VAL["seething"]["keep"], "seething")
        fx.every_during(skill, FINALE["air_shield_tick"], _air_shield)    # 升空 + 悬停期间慢慢回护盾（悬停结束 / 打断 / 死亡即停）

    class Rise(node.JumpAttack):                       # 受控上升约 14 米（期间免伤）
        toward = "up"
        speed = FINALE["rise_speed"]
        time = FINALE["rise_time"]
        stop_on_hit = False
        show = {"start": [{"do": "hand_anim", "state": "UltRise", "fade": 0.05}]}       # 拳套收到右上蓄势

    class Aim(node.Timer):                             # 悬停选点：落点圈跟着准星，倒计时条；左键提前砸落，右键切换俯视 / 第一人称
        time = FINALE["hover_time"]
        hover = True
        mark = FINALE["mark_radius"]
        mark_range = FINALE["mark_range"]
        mark_line = False                              # 只画落点圈，不画从自己指向落点的线
        confirm = "Mouse0"
        progress = True
        view = FINALE["view"]
        view_key = FINALE["view_key"]
        view_height = FINALE["view_height"]
        show = {"start": [{"do": "hand_anim", "state": "UltHover", "fade": 0.1}]}       # 悬停：举拳待落

        @classmethod
        def End(cls, skill):
            skill.m_Cache["gf_air_done"] = True        # 悬停结束（超时或左键确认）：开始俯冲，空中回盾到此为止

    class Dive(node.JumpAttack):                       # 朝落点俯冲，碰到地面即停
        toward = "mark"
        speed = FINALE["dive_speed"]
        time = FINALE["dive_time"]
        show = {"start": [{"do": "hand_anim", "state": "UltDive", "fade": 0.05}]}       # 俯冲：双拳朝下

    class Impact(node.DirectPos):
        radius = FINALE["radius"]
        center = "self"
        target = "enemy"
        show = {"start": [{"do": "camera_shake", "time": 0.6, "speed": 16.0, "amp": [0.0, 0.0, 12.0]},
                          {"do": "effect", "path": "explosion", "at": "end", "time": 2.5, "scale": 2.5},
                          {"do": "sound", "path": "sound_explosion", "at": "end"},
                          {"do": "sound", "path": "sound_slam", "at": "end"},
                          {"do": "fov", "delta": -8.0, "time": 0.08, "back": 0.25},
                          {"do": "hand_anim", "state": "UltLand", "fade": 0.03}],
                "hit": [{"do": "hitstop", "time": 0.08, "scale": 0.05}]}

        @classmethod
        def Hit(cls, skill):
            dmg = 1.0 + (_v("skyfall", "dmg", skill) or 0) / 100.0      # 天崩
            cl_action.PerformDamage(skill, {"Att": _att(skill, skill.m_Cache["Att"] * FINALE["att"] * dmg)})
            _on_hit(skill, 9084)
            vCenter = cls.origin(skill) or skill.GetAttack().GetPos()
            fx.knockback(skill, away_from=vCenter, distance=FINALE["knock_distance"], time=0.45, lift=FINALE["knock_lift"], stun=0.1)
            fx.stun(skill, time=FINALE["stun"])        # 落地后击晕

    class Recover(node.Timer):
        time = 0.3


@skill(sid=9090, icon="assets/icons/skills/9090.png", cooldown=SHIFT["cooldown"],
       name={"SimpleCN": "拳法形态", "TraditionCN": "拳法形態", "English": "Fist Stance"},
       desc={"SimpleCN": "收起枪械，进入拳法形态：左键手炮、右键崩拳、Shift 冲天拳、E 砸地、Q 毁天灭地（拳意满时）。再按 F（面前没有可交互对象时）退出。",
             "English": "Holster your guns and enter Fist Stance: RMB Collapsing Fist, Shift Skyward Fist, E Ground Slam. Press F (with nothing to interact with) to leave."})
class FistStanceToggle:                               # 形态的 enter 切换技能：逻辑层按当前状态进入 / 退出
    class Settle(node.Timer):
        time = 0.25


@mode(id="fist", enter=9090, exit_key="F",
      forbid=["fire", "reload", "aim", "weapon_skill", "grenade", "drop_weapon"],    # 不禁切枪：手炮按当前那把算；切完枪保持收起（加载器形态内推迟切枪的举枪动作）
      keys={"Mouse0": 9091, "Mouse1": 9081, "LeftShift": {"skill": 9083, "fallback": "vanilla"}, "E": 9082, "Q": 9084},
      show={"enter": [{"do": "weapon_down", "time": 0.15}, {"do": "fov", "delta": -4.0, "time": 0.15, "back": 0.2},
                      {"do": "hand_anim", "state": "Enter", "fade": 0.05}],            # 举起拳套（接 FormIdle）
            "exit": [{"do": "weapon_up", "time": 0.25}, {"do": "hand_anim", "state": "Exit", "fade": 0.05}]},   # 收走（接 Hidden）
      crosshair=CROSSHAIR)                             # 形态内隐藏原版武器准星：常驻手炮的充能条，按住砸地 / 崩拳时换上倍率 / 蓄力进度；退出（含死亡 / 换关）还原
class FistStance:
    pass


# ---- 英雄自带被动（@hero(passives=)：建英雄时由游戏 AddPerform 并启用；死亡 / 倒地时停用，复活时重开） ----
def _guard_when(kind):
    return lambda ctx: PASSIVE["guard_on"] in (kind, "both") and ctx.amount > 0


def _golden_bell_on(ctx):
    return _lvl(ctx.owner, "golden_bell") > 0 and fx.overshield_left(ctx.owner, GUARD) > 0


@passive(sid=18531, name={"SimpleCN": "硬气功", "TraditionCN": "硬氣功", "English": "Iron Shirt"},
         desc={"SimpleCN": "变身后，技能（不含手炮）每命中一个敌人获得 20 点临时护盾，持续 4 秒", "English": "In fist form, each enemy hit by a skill (hand cannon excluded) grants 20 temporary shield for 4 s"})
class IronShirt:
    # 怒意树的金钟罩 / 余烬也挂在这里（它们是硬气功的延伸；这个被动常驻在英雄身上，死亡 / 倒地时停用）
    @on("took_damage", when=_guard_when("hurt"), cooldown=PASSIVE["guard_cooldown"], cooldown_group="guard")
    def hurt(cls, ctx):
        _guard_grant(ctx.owner, PASSIVE["guard_shield"], PASSIVE["guard_time"])

    @on("dealt_damage", when=_guard_when("hit"), cooldown=PASSIVE["guard_cooldown"], cooldown_group="guard")
    def hit(cls, ctx):
        _guard_grant(ctx.owner, PASSIVE["guard_shield"], PASSIVE["guard_time"])

    @on("take_damage", when=_golden_bell_on)
    def golden_bell(cls, ctx):
        ctx.damage_factor(pct=-AWK_VAL["golden_bell"]["cut"], side="victim")     # 金钟罩：身上有硬气功护盾时减伤

    @every(1.0)
    def embers(cls, ctx):
        """余烬：拳法形态里、拳意满、身上没有硬气功护盾 -> 补一份。"""
        E = AWK_VAL["embers"]
        if (_lvl(ctx.owner, "embers") > 0 and mode_of(ctx.owner) == "fist" and resource_value(ctx.owner, "rage") >= FINALE["rage_max"]
                and fx.overshield_left(ctx.owner, GUARD) <= 0):
            _guard_grant(ctx.owner, E["shield"], E["time"])


@passive(sid=18532, name={"SimpleCN": "乘势", "TraditionCN": "乘勢", "English": "Press the Advantage"},
         desc={"SimpleCN": "对被击飞、击退或击晕中的敌人造成的伤害提高 30%", "English": "+30% damage to enemies that are launched, knocked back or stunned"})
class PressTheAdvantage:
    @on("deal_damage", when=lambda ctx: fx.is_controlled(ctx.victim) is not None)
    def press(cls, ctx):
        ctx.damage_factor(pct=PASSIVE["press_bonus"])


@hero(sid=540,                                       # 不写 base：从零的英雄（Career 540、模型号 10540，缺省值）
      name={"SimpleCN": "拳师", "TraditionCN": "拳師", "English": "Pugilist"},
      desc={"SimpleCN": "GFMod 示例英雄：平时持枪，E 进入拳法形态（左键手炮、右键崩拳、Shift 冲天拳、E 砸地、Q 毁天灭地），F 退出。",
            "English": "GFMod sample hero: guns by default, E enters Fist Stance (LMB Hand Cannon, RMB Collapsing Fist, Shift Skyward Fist, E Ground Slam, Q Cataclysm), F leaves."},
      model="assets/pugilist",                         # 技能手、第三人称身体、展示模型、图标
      slots={"Career": 9090, "Throw": 9084},           # 选人 / 技能页展示的两个技能
      attrs={"HPMax": 7500, "ShieldMax": 5000, "MoveSpeed": 520, "Toughness": 20},
      defend="shield",
      start_weapon=1202,
      modes=["fist"],
      keys={"E": 9090, "Q": None},                     # 形态外：E 变身；Q 只吃掉（这个英雄没有原版投掷）
      passives=[18531, 18532],                         # 自带被动：硬气功、乘势
      trees=[{"name": {"SimpleCN": "拳劲", "TraditionCN": "拳勁", "English": "Fist Force"},
              "desc": {"SimpleCN": "崩拳、冲天拳与砸地更远、更快、更重；打飞的敌人撞人，连招互减冷却。",
                       "English": "Farther, faster, heavier fists; knocked enemies crash into others, combos cut cooldowns."}},
             {"name": {"SimpleCN": "炮火", "TraditionCN": "炮火", "English": "Cannonade"},
              "desc": {"SimpleCN": "手炮弹仓更大、装填更快、弹幕更密；打受控的敌人引爆，击杀回填。",
                       "English": "Bigger magazine, faster reload, denser blasts; detonate controlled enemies, kills reload."}},
             {"name": {"SimpleCN": "怒意", "TraditionCN": "怒意", "English": "Fury"},
              "desc": {"SimpleCN": "硬气功护盾更厚更久，拳意来得更快，毁天灭地更强。",
                       "English": "Thicker Iron Shirt shields, faster Fury, a stronger Cataclysm."}}])
class Pugilist:
    pass


# ---- 觉醒（局内拿金杯时三选一；同一个再抽到升一级）。mods 是对技能 / 资源参数的修正（两层同一公式），其余效果写在上面的回调里 ----
# 权重：A（一级的新机制）6、B（三级、满级质变）9、C（三级纯数值）10。desc_max = 满级多出的效果（SDK 渲染成每一级说明里单独的一行，不到满级标"3 级解锁"）。
# 树 1 拳劲
@awaken(sid=AWK["leverage"], hero=540, max_level=1, weight=6, tree=1, icon="assets/icons/awakens/18513.png",
        name={"SimpleCN": "借力打力", "TraditionCN": "借力打力", "English": "Borrowed Force"},
        desc={"SimpleCN": "崩拳打飞的敌人撞上其他敌人时，对它们造成这一拳 {ratio}% 的伤害并击晕 {stun} 秒（每次打飞每个敌人一次）；撞墙伤害 +{wall}%",
              "English": "Enemies sent flying by Collapsing Fist hit the enemies they crash into for {ratio}% of the punch and stun them for {stun} s; wall impact damage +{wall}%"})
class BorrowedForce:
    vals = AWK_VAL["leverage"]


@awaken(sid=AWK["rebound"], hero=540, max_level=1, weight=6, tree=1, icon="assets/icons/awakens/18514.png",
        name={"SimpleCN": "回身拳", "TraditionCN": "回身拳", "English": "Rebound Fist"},
        desc={"SimpleCN": "崩拳击杀敌人时立刻重置崩拳的冷却（内置冷却 {icd} 秒）", "English": "A Collapsing Fist kill resets its cooldown ({icd} s internal cooldown)"})
class ReboundFist:
    vals = AWK_VAL["rebound"]


@awaken(sid=AWK["mountain_step"], hero=540, max_level=3, weight=9, tree=1, icon="assets/icons/awakens/18501.png",
        name={"SimpleCN": "崩山步", "TraditionCN": "崩山步", "English": "Mountain Step"},
        desc={"SimpleCN": "崩拳冲刺距离 {mul0}%，击退距离 +{knock}%", "English": "Collapsing Fist dash {mul0}%, knockback +{knock}%"},
        desc_max={"SimpleCN": "冲刺不再停在第一个敌人身上，而是贯穿路径上的所有敌人、把它们一并打飞",
                  "English": "the dash no longer stops at the first enemy: it plows through everyone in its path and sends them all flying"})
class MountainStep:
    mods = [{"skill": 9081, "param": "Dash.distance", "mul": AWK_VAL["mountain_step"]["dash"]},
            {"skill": 9081, "param": "Dash.stop_on_hit", "add": [0, 0, -1]}]       # 满级：冲刺命中不停（布尔参数按 0 / 1 修正）
    vals = AWK_VAL["mountain_step"]


@awaken(sid=AWK["chain_force"], hero=540, max_level=3, weight=9, tree=1, icon="assets/icons/awakens/18515.png",
        name={"SimpleCN": "连环劲", "TraditionCN": "連環勁", "English": "Chain Force"},
        desc={"SimpleCN": "主要技能或毁天灭地命中受控（击飞 / 击退 / 击晕中）的敌人时，其余主要技能冷却 -{cut} 秒（每次施放一次）",
              "English": "Hitting a launched / knocked back / stunned enemy with a main skill or Cataclysm cuts the other main skills' cooldowns by {cut} s (once per cast)"},
        desc_max={"SimpleCN": "命中受控的敌人时直接刷新冲天拳（内置冷却 {icd} 秒）", "English": "hitting a controlled enemy refreshes Skyward Fist ({icd} s internal cooldown)"})
class ChainForce:
    vals = AWK_VAL["chain_force"]


@awaken(sid=AWK["single_breath"], hero=540, max_level=3, weight=10, tree=1, icon="assets/icons/awakens/18502.png",
        name={"SimpleCN": "一息蓄劲", "TraditionCN": "一息蓄勁", "English": "Single Breath"},
        desc={"SimpleCN": "崩拳蓄满所需时间 {mul0}%", "English": "Collapsing Fist charge time {mul0}%"})
class SingleBreath:
    mods = [{"skill": 9081, "param": "charge_time", "mul": AWK_VAL["single_breath"]["charge"]}]


@awaken(sid=AWK["earth_split"], hero=540, max_level=3, weight=10, tree=1, icon="assets/icons/awakens/18504.png",
        name={"SimpleCN": "裂地", "TraditionCN": "裂地", "English": "Earth Split"},
        desc={"SimpleCN": "砸地冲击范围 {mul0}%，眩晕 +{stun} 秒", "English": "Ground Slam area {mul0}%, stun +{stun} s"})
class EarthSplit:
    mods = [{"skill": 9082, "param": "Impact.radius", "mul": AWK_VAL["earth_split"]["area"]},
            {"skill": 9082, "param": "Impact.near", "mul": AWK_VAL["earth_split"]["area"]},
            {"skill": 9082, "param": "aim.radius", "mul": AWK_VAL["earth_split"]["area"]},          # 落点指示器跟着变大
            {"skill": 9082, "param": "aim.near", "mul": AWK_VAL["earth_split"]["area"]}]
    vals = AWK_VAL["earth_split"]


# 树 2 炮火
@awaken(sid=AWK["detonate"], hero=540, max_level=1, weight=6, tree=2, icon="assets/icons/awakens/18516.png",
        name={"SimpleCN": "引爆", "TraditionCN": "引爆", "English": "Detonate"},
        desc={"SimpleCN": "手炮命中受控（击飞 / 击退 / 击晕中）的敌人时在它身上引爆：{radius} 米内的其他敌人受到一发全中 {pct}% 的爆炸伤害（每个敌人每次受控只引爆一次）",
              "English": "Hand Cannon hits on a launched / knocked back / stunned enemy detonate it: other enemies within {radius} m take {pct}% of a full blast as explosion damage (once per control)"})
class Detonate:
    vals = AWK_VAL["detonate"]


@awaken(sid=AWK["scavenge"], hero=540, max_level=1, weight=6, tree=2, icon="assets/icons/awakens/18517.png",
        name={"SimpleCN": "余弹回填", "TraditionCN": "餘彈回填", "English": "Scavenged Rounds"},
        desc={"SimpleCN": "手炮击杀敌人时返还 1 发充能（内置冷却 {icd} 秒）；崩拳、砸地、冲天拳命中敌人时，手炮正在恢复的那一发进度 +{advance}%（每次施放一次）",
              "English": "Hand Cannon kills refund 1 charge ({icd} s internal cooldown); Collapsing Fist, Ground Slam and Skyward Fist hits advance the recharging shell by {advance}% (once per cast)"})
class ScavengedRounds:
    vals = AWK_VAL["scavenge"]


@awaken(sid=AWK["magazine"], hero=540, max_level=3, weight=9, tree=2, icon="assets/icons/awakens/18505.png",
        name={"SimpleCN": "扩容弹仓", "TraditionCN": "擴容彈倉", "English": "Extended Magazine"},
        desc={"SimpleCN": "手炮充能 {add0} 发", "English": "Hand Cannon charges {add0}"},
        desc_max={"SimpleCN": "打空弹仓时，下一发的恢复时间 -{half}%", "English": "emptying the magazine cuts the next recharge by {half}%"})
class ExtendedMagazine:
    mods = [{"skill": 9091, "param": "charges", "add": AWK_VAL["magazine"]["charges"]}]
    vals = AWK_VAL["magazine"]


@awaken(sid=AWK["gun_kinship"], hero=540, max_level=3, weight=9, tree=2, icon="assets/icons/awakens/18518.png",
        name={"SimpleCN": "枪炮同源", "TraditionCN": "槍砲同源", "English": "Gun Kinship"},
        desc={"SimpleCN": "手炮的伤害系数 +{dmg}%，元素异常累积 +{elem}%（伤害本来就带主武器的元素）",
              "English": "Hand Cannon damage coefficient +{dmg}%, elemental status buildup +{elem}% (it already carries the main weapon's element)"},
        desc_max={"SimpleCN": "每发手炮有 {free}% 的几率不消耗充能", "English": "each blast has a {free}% chance not to use a charge"})
class GunKinship:
    vals = AWK_VAL["gun_kinship"]


@awaken(sid=AWK["quick_reload"], hero=540, max_level=3, weight=10, tree=2, icon="assets/icons/awakens/18506.png",
        name={"SimpleCN": "速装", "TraditionCN": "速裝", "English": "Quick Reload"},
        desc={"SimpleCN": "手炮每发恢复时间 {mul0}%", "English": "Hand Cannon recovery time {mul0}%"})
class QuickReload:
    mods = [{"skill": 9091, "param": "cooldown", "mul": AWK_VAL["quick_reload"]["recover"]}]


@awaken(sid=AWK["dense_barrage"], hero=540, max_level=3, weight=10, tree=2, icon="assets/icons/awakens/18507.png",
        name={"SimpleCN": "密集弹幕", "TraditionCN": "密集彈幕", "English": "Dense Barrage"},
        desc={"SimpleCN": "手炮弹丸 {add0} 颗，散布 {mul1}%", "English": "Hand Cannon pellets {add0}, spread {mul1}%"})
class DenseBarrage:
    mods = [{"skill": 9091, "param": "Shot.pellets", "add": AWK_VAL["dense_barrage"]["pellets"]},
            {"skill": 9091, "param": "Shot.spread", "mul": AWK_VAL["dense_barrage"]["spread"]}]


# 树 3 怒意
@awaken(sid=AWK["golden_bell"], hero=540, max_level=1, weight=6, tree=3, icon="assets/icons/awakens/18519.png",
        name={"SimpleCN": "金钟罩", "TraditionCN": "金鐘罩", "English": "Golden Bell"},
        desc={"SimpleCN": "身上有硬气功护盾时受到的伤害 -{cut}%；一份硬气功护盾到期时，没被打掉部分的 {convert}% 转为拳意（每次最多 {cap} 点）",
              "English": "-{cut}% damage taken while you have an Iron Shirt shield; when one expires, {convert}% of what is left becomes Fury (up to {cap})"})
class GoldenBell:
    vals = AWK_VAL["golden_bell"]


@awaken(sid=AWK["embers"], hero=540, max_level=1, weight=6, tree=3, icon="assets/icons/awakens/18511.png",
        name={"SimpleCN": "余烬", "TraditionCN": "餘燼", "English": "Embers"},
        desc={"SimpleCN": "拳法形态下拳意满时，只要身上没有硬气功护盾，就自动获得一份 {shield} 点硬气功护盾（持续 {time} 秒）",
              "English": "In Fist Stance at full Fury, whenever you have no Iron Shirt shield you gain one: {shield} shield for {time} s"})
class Embers:
    vals = AWK_VAL["embers"]


@awaken(sid=AWK["iron_cloth"], hero=540, max_level=3, weight=9, tree=3, icon="assets/icons/awakens/18520.png",
        name={"SimpleCN": "铁布衫", "TraditionCN": "鐵布衫", "English": "Iron Cloth"},
        desc={"SimpleCN": "每份硬气功护盾 +{shield} 点、持续 +{time} 秒", "English": "Each Iron Shirt shield +{shield} and lasts +{time} s"},
        desc_max={"SimpleCN": "硬气功护盾被打光时震出冲击波：{radius} 米内的敌人受到 {damage} 点伤害并被震退（内置冷却 {icd} 秒）",
                  "English": "when your Iron Shirt shield breaks, a shockwave deals {damage} damage to enemies within {radius} m and knocks them back ({icd} s internal cooldown)"})
class IronCloth:
    vals = AWK_VAL["iron_cloth"]


@awaken(sid=AWK["seething"], hero=540, max_level=3, weight=9, tree=3, icon="assets/icons/awakens/18509.png",
        name={"SimpleCN": "怒火中烧", "TraditionCN": "怒火中燒", "English": "Seething"},
        desc={"SimpleCN": "拳意获取 {mul0}%", "English": "Fury gain {mul0}%"},
        desc_max={"SimpleCN": "放出毁天灭地后保留 {keep} 点拳意", "English": "keep {keep} Fury after unleashing Cataclysm"})
class Seething:
    mods = [{"resource": "rage", "param": "gain", "mul": AWK_VAL["seething"]["gain"]}]
    vals = AWK_VAL["seething"]


@awaken(sid=AWK["skyfall"], hero=540, max_level=3, weight=10, tree=3, icon="assets/icons/awakens/18510.png",
        name={"SimpleCN": "天崩", "TraditionCN": "天崩", "English": "Skyfall"},
        desc={"SimpleCN": "毁天灭地范围 {mul0}%、伤害 +{dmg}%，悬停时间 {add2} 秒", "English": "Cataclysm area {mul0}%, damage +{dmg}%, hover {add2} s"})
class Skyfall:
    mods = [{"skill": 9084, "param": "Impact.radius", "mul": AWK_VAL["skyfall"]["area"]},
            {"skill": 9084, "param": "Aim.mark", "mul": AWK_VAL["skyfall"]["area"]},          # 落点圈跟着变大
            {"skill": 9084, "param": "Aim.time", "add": AWK_VAL["skyfall"]["hover"]}]
    vals = AWK_VAL["skyfall"]


@awaken(sid=AWK["overflow"], hero=540, max_level=3, weight=10, tree=3, icon="assets/icons/awakens/18512.png",
        name={"SimpleCN": "满溢", "TraditionCN": "滿溢", "English": "Overflow"},
        desc={"SimpleCN": "拳意满时技能伤害 +{dmg}%", "English": "Skill damage +{dmg}% at full Fury"})
class Overflow:
    vals = AWK_VAL["overflow"]


# ---- 英雄等级被动（1–5 级各一条；mod 英雄始终满级，全部生效；等级面板显示 name / desc） ----
@grade(sid=18521, hero=540, level=1, name={"SimpleCN": "强健体魄", "English": "Sturdy Frame"},
       desc={"SimpleCN": "生命上限 {attr_add0}", "English": "Max HP {attr_add0}"})
class GradeSturdy:
    attrs = [{"attr": "HPMax", "add": 3000}]       # 内部单位：面板 +30（原版等级被动"生命值增加30"写的也是 3000，herogradepf/p6051.py）


@grade(sid=18522, hero=540, level=2, name={"SimpleCN": "迅捷步法", "English": "Swift Feet"},
       desc={"SimpleCN": "移动速度 {attr_pct0}%", "English": "Move speed {attr_pct0}%"})
class GradeSwift:
    attrs = [{"attr": "MoveSpeed", "pct": 5}]


@grade(sid=18523, hero=540, level=3, name={"SimpleCN": "炮膛精修", "English": "Tuned Chamber"},
       desc={"SimpleCN": "手炮每发恢复时间 {mul0}%", "English": "Hand Cannon recovery time {mul0}%"})
class GradeChamber:
    mods = [{"skill": 9091, "param": "cooldown", "mul": 0.9}]


@grade(sid=18524, hero=540, level=4, name={"SimpleCN": "蓄势待发", "English": "Primed"},
       desc={"SimpleCN": "每局开始时拳意 +30", "English": "Start each run with 30 Fury"})
class GradePrimed:
    @classmethod
    def on_gain(cls, hero, level):
        resource_add(hero, "rage", 30.0, "grade")


@grade(sid=18525, hero=540, level=5, name={"SimpleCN": "坚韧护盾", "English": "Stalwart Shield"},
       desc={"SimpleCN": "护盾上限 {attr_add0}", "English": "Max shield {attr_add0}"})
class GradeStalwart:
    attrs = [{"attr": "ShieldMax", "add": 2000}]   # 面板 +20（原版"护盾上限+20" = 2000，herogradepf/p6057.py）
