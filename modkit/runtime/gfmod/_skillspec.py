# @skill 声明的规格：节点原语与参数、蓄力插值、表现步骤、节点号规则。
# 同一份内容放在两处：运行时 gfmod/_skillspec.py 与 SDK gfmod_sdk/skillspec.py（测试核对两份逐字相同）。
# 纯 Python，不导入游戏模块，兼容 Python 3.6（游戏内嵌解释器）。加载器（C#）读的是 SDK 按本规格算好的 client.json，同名常量见 SkillModel.cs。

SKILL_SID_MIN = 9001
SKILL_SID_MAX = 9999
MAX_NODES = 16
CHARGE_KEY = 0x47460001     # 客户端把蓄力比例（千分比）写进节点数据 Dict 的这个键；逻辑层按它取值
AIR_KEY = 0x47460002        # 客户端在节点数据 Dict 里报"释放时人在空中"（1）；逻辑层据此把 air_speed_scale 乘进速度
CHARGE_SCALE = 1000
DEFAULT_FORBID_RULE = 1044  # 技能运行期间的禁止规则（skillinfo.ForbidRule / CPerform.m_ForbidRule，同原版 1310 冲刺）
DEFAULT_CHECK_FORBID = 1013  # 放之前查的禁止类型（FORBID_USECAREERPF：眩晕 / 沉默时不能放）；客户端表行 FobidType 同值
KEY_RESERVED = ('W', 'A', 'S', 'D', 'E', 'Q', 'R', 'F')  # 原版常用键（移动 / 主副技能 / 换弹 / 交互）；运行时 _hero、SDK extract 引用它，加载器读 Spec.Keys
KEY_RE = r'^([A-Z]|F([1-9]|1[0-2])|Mouse[3-6]|Keypad[0-9]|Alpha[5-9])$'  # Unity KeyCode 名

# 形态（@mode）与英雄按键覆盖（@hero(keys=...)）可以占用的原版键：吃掉这个键时原版动作不触发（按 fallback 决定技能不可用时是否交还原版）
OVERRIDE_KEYS = ('Mouse0', 'Mouse1', 'E', 'Q', 'LeftShift', 'F', 'R')
FALLBACKS = ('swallow', 'vanilla')     # swallow：技能不可用（冷却 / 不能放）时仍吃掉这个键；vanilla：交还原版（如上勾拳冷却时 Shift 照常冲刺）
# 形态内可禁止的原版操作：名字 -> FORBID_* 类型。两层同一张表：逻辑层登记成形态的禁止规则（权威：形态期间这些操作的请求被拒），
# 客户端加进 ForbidManager.AddOPForbid（加载器 ModeLogic.ClientForbid 由 platform_spec.json 生成）并另在输入入口拦截。
# 每项要覆盖原版"谁在查"的全部类型（反编译源码 m_CheckForbid / IsForbid 的实际取值，cs_fight.py:474-509 是类型名）：
MODE_FORBID = {
    'fire': (1001, 1034),              # FORBID_ATTACK、FORBID_AUTO_ATTACK
    'reload': (1002, 1030),            # FORBID_FILLBULLET、FORBID_AUTO_FILLBULLET
    'switch_weapon': (1004, 1023),     # FORBID_SWITCHWEAPON、FORBID_SWITCHWEAPONATTPF
    'aim': (1007,),                    # FORBID_OPENSNIPE：开镜 9999 / 机瞄 9997 的 m_CheckForbid（attack/p9999.py:49、p9997.py:47）与 herostatus.py:56 的开镜判定
    'weapon_skill': (1014, 1019),      # FORBID_WEAPONATIVE（只有 attack/p9094.py 查）、FORBID_MINOR（右键武器技能：57 个 attack 技能查它，如 attack/p9198.py:337）
    'grenade': (1010,),                # FORBID_THROW
    'dash': (1022, 1033),              # FORBID_UNIONPF（Shift 冲刺 1310 的 m_CheckForbid，careerpf/p1310.py:471）、FORBID_DASH（crowdctrl.py:241 冲刺位移状态）
    'jump': (1011,),                   # FORBID_JUMP
    'drop_weapon': (1025,),            # FORBID_DROPWEAPON
}
MODE_SHOW_EVENTS = ('enter', 'exit')


def key_ok(key, allow_override=False):
    import re
    if not isinstance(key, str):
        return False
    if allow_override and key in OVERRIDE_KEYS:
        return True
    return bool(re.match(KEY_RE, key)) and key not in KEY_RESERVED


def check_move_scale(where, value):
    """@skill(hold_move_scale=)：按住蓄力 / 瞄准期间移动速度乘的倍数，(0.05, 1]，1 = 不减速。"""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0.05 <= value <= 1.0:
        raise SpecError('%s 的 hold_move_scale 必须是 [0.05, 1] 内的数（按住期间移动速度的倍数，1 = 不减速）' % where)
    return float(value)


def check_bounds_check(where, value):
    """@skill(bounds_check=)：True = 这个技能的受控位移照常受逻辑层场景边界检查（缺省 False：位移窗口内跳过，结束时人不在场景盒内就拉回；
    docs/skill_from_scratch.md「位移被拉回」）。"""
    if not isinstance(value, bool):
        raise SpecError('%s 的 bounds_check 必须是 True / False（True = 受控位移照常受逻辑层场景边界检查）' % where)
    return value


def check_blocking(where, blocking, cancel_by):
    """技能的 blocking（True = 直到本技能结束都阻塞其它 mod 技能；False = 不阻塞；秒数 = 前 N 秒阻塞，之后可被其它技能打断衔接）
    与 cancel_by（任何时候都能打断本技能的技能 SID 列表）。返回 (blocking 秒数，-1 表示直到结束；cancel_by 列表)。"""
    if blocking is True:
        fBlock = -1.0
    elif blocking is False:
        fBlock = 0.0
    elif _is_num(blocking) and 0 <= blocking <= 30:
        fBlock = float(blocking)
    else:
        raise SpecError('%s 的 blocking 必须是 True / False / [0, 30] 内的秒数，实际为 %r' % (where, blocking))
    if cancel_by is None:
        cancel_by = []
    if not isinstance(cancel_by, (list, tuple)) or any(not isinstance(x, int) or isinstance(x, bool) for x in cancel_by):
        raise SpecError('%s 的 cancel_by 必须是技能 SID 的列表' % where)
    return fBlock, sorted(set(cancel_by))


def check_aim(where, aim):
    """技能的 aim：None 或 {参数: 值}；返回补齐缺省后的 dict（或 None）。"""
    if aim is None:
        return None
    if not isinstance(aim, dict):
        raise SpecError('%s 的 aim 必须是 {"max_range": …, "shape": "circle"|"sector", "radius": …, "angle": …}' % where)
    dOut = {}
    for sName in sorted(aim):
        if sName not in AIM:
            raise SpecError('%s 的 aim 没有参数 %r（可用 %s）' % (where, sName, ' / '.join(sorted(AIM))))
    for sName, (sType, oDef, oRange) in sorted(AIM.items()):
        v = aim.get(sName, oDef)
        dOut[sName] = _check_value(where + ' 的 aim', sName, (sType, oDef, False, oRange), v)
    return dOut


# ---- 技能的仪表量（@skill(gauges=...)）----
# 一个随状态变化的数：客户端每帧按同一条曲线预测着显示（形态准星 style="value" / "progress" 读它，不走网络），逻辑层结算时按同一条曲线算出同一个数
# （gfmod.gauge(skill, 名字) / 节点类的 cls.gauge(skill, 名字)）。写法：{"名字": {"from": 输入, "curve": [[x0, y0], [x1, y1], ...]}}，
# 输入取值后按折线插值，x 在两端之外取端点的 y（封顶 / 保底）。加载器 GaugeMath 同一套规则与常量。
GAUGE_INPUTS = ('height', 'charge')
# height：英雄离地高度（米）。逻辑层在技能开始（松开按键、技能放出）的那一刻量一次，整次施放都用它；客户端按住期间每帧量（准星显示）。
#   量法两层相同：从脚下往上 GROUND_PROBE_UP 米处竖直向下找地面，最远 GROUND_PROBE_MAX 米，高度 = 找到的距离 - GROUND_PROBE_UP（找不到按最远算）。
#   逻辑层用 cl_action.GetGroundPos（Scene_GroundDistance，PXMASK_GROUNDBLK，同样的 0.2 / 25，ac_pfative.py:7836），客户端用 Physics.Raycast（落地检测的层）。
# charge：蓄力比例 0..1（hold=True 的技能；逻辑层 = gfmod.charge(skill)，客户端 = 按住时长 / 蓄满时长）。
GAUGE_NAME_RE = r'^[a-z][a-z0-9_]{0,23}$'
GAUGE_MAX = 4                  # 每个技能最多几个仪表量
GAUGE_MAX_POINTS = 8           # 曲线最多几个点
GROUND_PROBE_UP = 0.2
GROUND_PROBE_MAX = 25.0


def check_gauges(where, gauges):
    """@skill(gauges=)：None 或 {名字: {"from": 输入, "curve": [[x, y], ...]}}；返回规范化后的 dict（曲线的数都是 float），没写返回 None。"""
    import re
    if gauges is None:
        return None
    if not isinstance(gauges, dict) or not gauges:
        raise SpecError('%s 的 gauges 必须是 {名字: {"from": "height" | "charge", "curve": [[x, y], ...]}}' % where)
    if len(gauges) > GAUGE_MAX:
        raise SpecError('%s 的 gauges 最多 %d 个' % (where, GAUGE_MAX))
    dOut = {}
    for sName in sorted(gauges):
        w = '%s 的 gauges[%r]' % (where, sName)
        if not isinstance(sName, str) or not re.match(GAUGE_NAME_RE, sName):
            raise SpecError('%s：名字必须是小写字母开头的小写字母 / 数字 / 下划线（1–24 个字符）' % w)
        g = gauges[sName]
        if not isinstance(g, dict) or set(g) != set(['from', 'curve']):
            raise SpecError('%s 必须是 {"from": 输入, "curve": [[x, y], ...]}（正好这两项）' % w)
        if g['from'] not in GAUGE_INPUTS:
            raise SpecError('%s 的 from 必须是 %s 之一，实际为 %r' % (w, ' / '.join(GAUGE_INPUTS), g['from']))
        lCurve = g['curve']
        if not isinstance(lCurve, (list, tuple)) or not 2 <= len(lCurve) <= GAUGE_MAX_POINTS:
            raise SpecError('%s 的 curve 必须是 2–%d 个 [x, y] 点' % (w, GAUGE_MAX_POINTS))
        lPts = []
        for oPt in lCurve:
            if not isinstance(oPt, (list, tuple)) or len(oPt) != 2 or not all(_is_num(v) and -1e6 <= v <= 1e6 for v in oPt):
                raise SpecError('%s 的 curve 的每个点必须是 [x, y] 两个数（绝对值不超过 1e6），实际为 %r' % (w, oPt))
            lPts.append([float(oPt[0]), float(oPt[1])])
        for i in range(1, len(lPts)):
            if lPts[i][0] <= lPts[i - 1][0]:
                raise SpecError('%s 的 curve 的 x 必须严格递增' % w)
        dOut[sName] = {'from': g['from'], 'curve': lPts}
    return dOut


def curve_value(curve, x):
    """折线插值：x 在两端之外取端点的 y（封顶 / 保底）。加载器 GaugeMath.Curve 同一公式。"""
    if x <= curve[0][0]:
        return float(curve[0][1])
    for i in range(1, len(curve)):
        x0, y0 = curve[i - 1]
        x1, y1 = curve[i]
        if x <= x1:
            return float(y0 + (y1 - y0) * (x - x0) / (x1 - x0))
    return float(curve[-1][1])


def height_from_probe(distance):
    """离地高度：从脚下往上 GROUND_PROBE_UP 处向下找到地面的距离（找不到 = None / 最远）-> 高度（米，0..GROUND_PROBE_MAX - GROUND_PROBE_UP）。"""
    d = GROUND_PROBE_MAX if distance is None else min(max(float(distance), 0.0), GROUND_PROBE_MAX)
    return max(0.0, d - GROUND_PROBE_UP)


def check_key_binding(where, key, value, allow_none=False):
    """形态 / 英雄的按键绑定：值是技能 SID，或 {"skill": SID, "fallback": "swallow"|"vanilla"}；allow_none 时 None 表示只吃掉这个键（不放技能）。
    返回 {"skill": SID 或 None, "fallback": ...}。"""
    if not key_ok(key, True):
        raise SpecError('%s：键 %r 不可用（Unity KeyCode 名：%s，或除 %s 外的字母、F1-F12、Mouse3-6、Keypad0-9、Alpha5-9）'
                        % (where, key, ' / '.join(OVERRIDE_KEYS), '/'.join(KEY_RESERVED)))
    if value is None and allow_none:
        return {'skill': None, 'fallback': 'swallow'}
    if isinstance(value, int) and not isinstance(value, bool):
        return {'skill': value, 'fallback': 'swallow'}
    if isinstance(value, dict) and set(value) <= set(['skill', 'fallback']) and 'skill' in value:
        sid = value['skill']
        if sid is not None and (not isinstance(sid, int) or isinstance(sid, bool)):
            raise SpecError('%s：键 %s 的 skill 必须是技能 SID' % (where, key))
        if sid is None and not allow_none:
            raise SpecError('%s：键 %s 的 skill 不能为空' % (where, key))
        fb = value.get('fallback', 'swallow')
        if fb not in FALLBACKS:
            raise SpecError('%s：键 %s 的 fallback 必须是 %s 之一' % (where, key, ' / '.join(FALLBACKS)))
        return {'skill': sid, 'fallback': fb}
    raise SpecError('%s：键 %s 的值必须是技能 SID 或 {"skill": SID, "fallback": "swallow"/"vanilla"}，实际为 %r' % (where, key, value))


def check_mode_forbid(where, names):
    if names is None:
        return []
    if not isinstance(names, (list, tuple)):
        raise SpecError('%s 的 forbid 必须是列表（可用 %s）' % (where, ' / '.join(sorted(MODE_FORBID))))
    out = []
    for n in names:
        if n not in MODE_FORBID:
            raise SpecError('%s 的 forbid 有未知项 %r（可用 %s）' % (where, n, ' / '.join(sorted(MODE_FORBID))))
        if n not in out:
            out.append(n)
    return out


# ---- 形态准星（@mode(crosshair=...)，只有客户端画）：常驻样式、空仓反馈的取值，pips 样式的参数表 ----
# SDK（extract._crosshair）、运行时（_mode.collect）、加载器（CrosshairModel，读生成的 Spec.Crosshair）用这同一份校验与缺省值。
# ring 样式与按技能状态换上的 value / progress 的参数表在 extract 与 CrosshairModel 各写一份（还没并进来）。
CROSSHAIR_STYLES = ('ring', 'pips')    # 常驻的（单个写法 / 分状态写法的 default）：ring 充能分段圆环；pips 中心点 + 正下方横杠上的一排充能段
CROSSHAIR_EMPTY = ('shake', 'flash', 'both', 'none')     # 没有充能时按键的反馈：左右抖动 / 变警示色 / 都要 / 不要
PIPS_MAX_SEGMENTS = 8                  # pips 最多几段（segments="charges" 时夹到它）
PIPS_SHAPES = ('chevron', 'slant', 'rect')    # 每段的形状：朝右的箭形（左边内凹、右边尖出）/ 向右倾的平行四边形 / 小圆角的矩形
PIPS_GROUPS = ('dot', 'bar', 'pips')   # 分组的参数：中心点 / 横杠 / 充能段（client.json 里各是一个对象）
PIPS_PARAMS = {                        # '组.参数' -> (下限, 上限, 缺省)；长度是 1920x1080 画布的单位（随分辨率缩放）
    'dot.size': (0.0, 16.0, 6.0),          # 中心点直径（0 = 不画）
    'dot.outline': (0.0, 3.0, 1.0),        # 中心点的描边宽度（0 = 不描边）
    'bar.length': (0.0, 270.0, 256.0),     # 横杠全长（两端圆点的中心距；0 = 不画横杠与端点）。上限 = 1080 画布高度的 25%（加载器另按屏幕整体缩小，CrosshairLayout.PipsFit）
    'bar.thickness': (0.0, 6.0, 2.0),      # 横杠线宽（0 = 只画两端圆点）
    'bar.offset': (16.0, 200.0, 70.0),     # 横杠在中心下方多远
    'bar.end_dots': (0.0, 12.0, 5.0),      # 两端圆点直径（0 = 不画）
    'pips.width': (4.0, 60.0, 26.0),       # 每段的宽
    'pips.height': (2.0, 30.0, 10.0),      # 每段的高
    'pips.spacing': (0.0, 40.0, 4.0),      # 相邻两段的间距
    'pips.arc': (-20.0, 20.0, 4.0),        # 弧：最中间比最外两段高多少（按抛物线排开；负数 = 中间低）
    'pips.outline': (0.0, 3.0, 1.0),       # 充能段、横杠与端点的描边宽度（0 = 不描边）
    'pips.glow': (0.0, 1.0, 0.6),          # 亮段柔光的强度（0 = 不发光）
}
PIPS_COLORS = {                        # '组.参数'（顶层的不带组名）-> 缺省颜色 "#RRGGBB" / "#RRGGBBAA"
    'dot.color': '#3CD2FF',                # 中心点：亮青蓝
    'bar.color': '#BFEFFF73',              # 横杠与端点：淡青、半透明
    'pips.lit': '#3CD2FF',                 # 可用的整发：亮青蓝、带柔光
    'pips.dim': '#3CD2FF33',               # 没充好：暗、半透明
    'pips.recharge': '#3CD2FFA0',          # 正在恢复的下一段：从左往右按进度填
    'hit_color': 'auto',                   # 命中闪光（auto = 原版命中准星颜色）
    'warn_color': '#FF5040',               # 空仓按键时整条变红
    'outline_color': '#000000A0',          # 所有描边
}
PIPS_AUTO_COLORS = ('dot.color', 'bar.color', 'pips.lit', 'pips.dim', 'pips.recharge', 'hit_color')   # 可以写 "auto"：玩家设置里的原版准星颜色、不透明度沿用缺省值的（hit_color 取原版命中颜色）
PIPS_EMPTY = 'flash'                   # pips 的 empty 缺省：整条闪红
PIPS_HIT = True                        # pips 的 hit 缺省：命中时中心点闪光 + 四个命中角标（同 ring）
_COLOR_RE = r'^#[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?$'


def crosshair_base(value):
    """形态准星常驻的那一项：分状态写法 {"default": ..., "while": ...} 的 default，单个写法就是它本身（不是字典原样返回）。"""
    if isinstance(value, dict) and ('default' in value or 'while' in value):
        return value.get('default')
    return value


def pips_group_keys(group):
    """pips 样式一个分组（dot / bar / pips）里能写的参数名（不带组名），按 client.json 的输出次序。"""
    out = ['shape'] if group == 'pips' else []
    for key in list(PIPS_PARAMS) + list(PIPS_COLORS):
        g, _, name = key.partition('.')
        if name and g == group:
            out.append(name)
    return out


def _pips_color(where, key, v):
    import re
    if key in PIPS_AUTO_COLORS and v == 'auto':
        return v
    if not isinstance(v, str) or not re.match(_COLOR_RE, v):
        raise SpecError('%s 的 %s 必须是 "#RRGGBB" / "#RRGGBBAA"%s，实际为 %r'
                        % (where, key, ' 或 "auto"（原版准星设置里的颜色）' if key in PIPS_AUTO_COLORS else '', v))
    return v


def check_crosshair_pips(where, value, bound):
    """@mode(crosshair={"style": "pips", ...})（或分状态写法的 default）-> 补齐缺省值的字典（client.json 原样带上；键序固定）。
    bound：这个形态 keys 里绑定的技能 SID。写错抛 SpecError。"""
    top = ('style', 'skill', 'segments') + PIPS_GROUPS + ('hit', 'empty') + tuple(sorted(k for k in PIPS_COLORS if '.' not in k))
    if not isinstance(value, dict):
        raise SpecError('%s 必须是字典：{"style": "pips", "skill": SID, ...}' % where)
    for k in value:
        if k not in top:
            raise SpecError('%s 没有参数 %r（pips 样式可用：%s）' % (where, k, '、'.join(top)))
    if value.get('style') != 'pips':
        raise SpecError('%s 的 style 必须是 "pips"' % where)
    bound = sorted(set(b for b in bound if b is not None))
    sid = value.get('skill')
    if isinstance(sid, bool) or not isinstance(sid, int) or sid not in bound:
        raise SpecError('%s 的 skill 必须是这个形态 keys 里绑定的技能（%s）' % (where, '、'.join(str(x) for x in bound) or 'keys 为空'))
    seg = value.get('segments', 'charges')
    if seg != 'charges' and (isinstance(seg, bool) or not isinstance(seg, int) or not 1 <= seg <= PIPS_MAX_SEGMENTS):
        raise SpecError('%s 的 segments 必须是 "charges"（跟随技能当前的充能格数）或 1–%d 的整数' % (where, PIPS_MAX_SEGMENTS))
    out = {'style': 'pips', 'skill': sid, 'segments': seg}
    for group in PIPS_GROUPS:
        sub = value.get(group, {})
        if not isinstance(sub, dict):
            raise SpecError('%s 的 %s 必须是字典（可用：%s）' % (where, group, '、'.join(pips_group_keys(group))))
        names = pips_group_keys(group)
        for k in sub:
            if k not in names:
                raise SpecError('%s 的 %s 没有参数 %r（可用：%s）' % (where, group, k, '、'.join(names)))
        o = {}
        for name in names:
            key = group + '.' + name
            v = sub.get(name)
            if name == 'shape':
                v = PIPS_SHAPES[0] if v is None else v
                if v not in PIPS_SHAPES:
                    raise SpecError('%s 的 %s 必须是 %s 之一，实际为 %r' % (where, key, ' / '.join(PIPS_SHAPES), v))
                o[name] = v
            elif key in PIPS_PARAMS:
                lo, hi, dv = PIPS_PARAMS[key]
                v = dv if v is None else v
                if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
                    raise SpecError('%s 的 %s 必须是 [%g, %g] 内的数，实际为 %r' % (where, key, lo, hi, v))
                o[name] = float(v)
            else:
                o[name] = _pips_color(where, key, PIPS_COLORS[key] if v is None else v)
        out[group] = o
    hit = value.get('hit', PIPS_HIT)
    if not isinstance(hit, bool):
        raise SpecError('%s 的 hit 必须是 True / False（命中时中心点闪光）' % where)
    out['hit'] = hit
    empty = value.get('empty', PIPS_EMPTY)
    if empty not in CROSSHAIR_EMPTY:
        raise SpecError('%s 的 empty 必须是 %s 之一（没有充能时按键的反馈）' % (where, ' / '.join(CROSSHAIR_EMPTY)))
    out['empty'] = empty
    for key in sorted(k for k in PIPS_COLORS if '.' not in k):
        out[key] = _pips_color(where, key, value.get(key, PIPS_COLORS[key]))
    return out


RAY_HITSCAN = 500.0         # RayCast 速度等于它 = 命中扫描（客户端 CRT_EXTCHECK_ONE_DISTANCE，一帧打完）；两层同值
JUMPATTACK_FINAL = 1.0       # JumpAttack 的 finalSpeed：两层取同一个值；逻辑层把它当 UpSpeed（非零 -> 冲刺检查不限时长）
PROJECTILE_CARRIER = 'Res/Effects/Prefabs/weapon/9512/9512_trail'    # 原版"萤火"会反弹的爆炸箭（ThrowByPower，hitStaticOver=False）的弹体预制体
GFMOD_VISUALS = ('gfmod:orb', 'gfmod:beam')        # 加载器程序生成的表现（不需要资源）
# 节点原语：参数名 -> (类型, 缺省值（None 表示必填）, 能否按蓄力插值, 取值范围或枚举)
PRIMITIVES = {
    'WinkPos': {                                   # 冲刺：沿准星水平方向位移，路径上命中；逻辑层登记冲刺校验
        'distance': ('float', None, True, (0.5, 30.0)),     # 冲刺距离（米）
        'speed': ('float', 20.0, True, (1.0, 80.0)),        # 速度（米/秒）；两层都按 距离/速度 算时长
        'radius': ('float', 1.2, True, (0.1, 6.0)),         # 路径命中半径（米，shape=sphere 时有效）
        'shape': ('enum', 'sphere', False, ('sphere', 'line')),
        'target': ('enum', 'enemy', False, ('enemy', 'all')),
        'damage': ('enum', 'skill', False, ('skill', 'weapon')),   # 这个节点的命中按什么结算：skill 技能伤害（PerformDamage）/ weapon 武器伤害（WeaponDamage）；见 node.deal
        'stop_on_hit': ('bool', False, False, None),
        'pitch': ('bool', False, False, None),                # 人在空中时沿准星方向（含俯仰）冲刺；在地面上仍是水平         # True：撞到第一个敌人就停在它面前（冲刺命中即停）
        'up_speed': ('float', 0.0, False, (0.0, 30.0)),
        'air_speed_scale': ('float', 1.0, False, (0.2, 3.0)),      # 人在空中释放时速度乘的倍率（两层同一个值：客户端在节点数据里报"在空中"）
        'air_distance_scale': ('float', 1.0, False, (0.2, 3.0)),   # 人在空中释放时距离乘的倍率（只在客户端，逻辑层按客户端报的终点走）
        'carry_ground': ('float', 0.0, False, (0.0, 1.0)),         # 突进结束（没撞到敌人）时把末速度的这个比例留给角色继续飞（地面释放）
        'carry_air': ('float', 0.0, False, (0.0, 1.0)),            # 同上（空中释放）；之后由重力自然落下，撞到敌人时不保留
        'acceleration': ('float', 1.0, False, (0.0, 10.0)),
        'decrease': ('float', 2.0, False, (0.0, 10.0)),
    },
    'DirectPos': {                                 # 瞬时范围检测（球 / 扇形），命中的每个目标调一次 Hit
        'radius': ('float', 3.0, True, (0.1, 20.0)),
        'shape': ('enum', 'sphere', False, ('sphere', 'sector', 'arc', 'cone')),   # arc：环扇（宽口 U）；cone：从中心向前铺开的扇形（半径 radius = 长度、全角 angle）加中心 near 半径的近身圈
        'inner': ('float', 0.0, False, (0.0, 19.0)),          # arc 的内半径（米）：离中心比它近的不算命中（逻辑层按受击者到中心的水平距离筛）
        'near': ('float', 1.5, False, (0.0, 10.0)),           # cone 的近身圈半径（米）：脚下、后方与两侧这么近的都算
        'angle': ('float', 90.0, True, (1.0, 360.0)),         # 扇形全角（度）
        'height': ('float', 2.0, False, (0.1, 20.0)),         # 扇形高度（米）
        'center': ('enum', 'self', False, ('self', 'front', 'prev_end')),   # prev_end：上一个节点的终点（射线命中点 / 冲刺终点）
        'facing': ('enum', 'aim', False, ('aim', 'dash')),    # 扇形 / 方向：aim = 准星水平方向；dash = 本次施放最近一次 JumpAttack 的水平方向
        'offset': ('float', 0.0, True, (0.0, 20.0)),          # center=front 时，中心在准星水平方向前方多远
        'target': ('enum', 'enemy', False, ('enemy', 'all')),
        'damage': ('enum', 'skill', False, ('skill', 'weapon')),   # 这个节点的命中按什么结算：skill 技能伤害（PerformDamage）/ weapon 武器伤害（WeaponDamage）；见 node.deal
        'pierce_static': ('bool', False, False, None),
        'explosion': ('bool', False, False, None),            # 算"爆炸"：两层都按爆炸处理（逻辑层 explosion=True 发爆炸消息；武器技能伤害用 fx.weapon_damage(explosion=True)）
        'multiple_explode': ('bool', False, False, None),     # 吃武器的"多重爆炸"属性（MultipleExplodeCnt，铭刻会加）：两层同一个开关，原版爆炸弹都开
    },
    'RayCast': {                                   # 瞬发射线（命中扫描）：从镜头中心朝准星，第一帧打完；命中敌人调 Hit，打到地形算命中点
        'distance': ('float', 60.0, True, (1.0, 200.0)),
        'radius': ('float', 0.0, False, (0.0, 3.0)),          # 射线粗细（0 = 细射线）
        'pierce': ('int', 1, False, (1, 10)),                 # 能命中几个目标（1 = 只打第一个；两层都在这个数用完时停，0 时两层都不处理命中）
        'pellets': ('int', 1, False, (1, 30)),                # 弹丸数（>1 = 霰弹：准星周围圆形散布，每发由逻辑层各打一条射线、各自结算 Hit）
        'spread': ('float', 4.5, False, (0.0, 30.0)),         # 散布半角（度）
        'falloff': ('float', 1.0, False, (0.0, 1.0)),         # 伤害随距离线性衰减到射程处的这个倍数（1 = 不衰减；作者在 Hit 里用 cls.pellet_scale(skill)）
        'target': ('enum', 'enemy', False, ('enemy', 'all')),
        'damage': ('enum', 'skill', False, ('skill', 'weapon')),   # 这个节点的命中按什么结算：skill 技能伤害（PerformDamage）/ weapon 武器伤害（WeaponDamage）；见 node.deal
        'speed': ('float', RAY_HITSCAN, True, (1.0, RAY_HITSCAN)),   # 飞行速度（米/秒）；500 = 命中扫描（一帧打完），更小 = 有飞行时间的直线弹（两层同一个速度）
        'visual': ('visual', '', False, None),               # 弹体：'' 无 / 'Res/…' 原版预制体 / 'gfmod:orb' 程序生成的光球 / 'mod:<包>.bundle#<资源名>'
        'trail': ('visual', '', False, None),                # 拖尾（同上的写法；gfmod:orb 自带拖尾）
        'color': ('color', '#ffd27a', False, None),          # gfmod:* 程序表现的颜色
        'size': ('float', 0.12, False, (0.01, 2.0)),          # gfmod:orb 的直径（米）
        'trail_time': ('float', 0.15, False, (0.0, 2.0)),     # gfmod:orb 拖尾的时长（秒，0 = 不拖尾）
    },
    'Projectile': {                                # 抛射弹（两层都是 ThrowByPowerCartoon）：本机客户端用刚体模拟飞行 / 反弹，命中与落点报给逻辑层（原版客户端校验的做法）
        'speed': ('float', 30.0, True, (1.0, 200.0)),         # 初速（米/秒），朝准星
        'gravity': ('float', 9.8, True, (-30.0, 80.0)),       # 竖直向下的净加速度（米/秒²）；0 = 直飞，负数 = 上飘
        'radius': ('float', 0.2, False, (0.02, 3.0)),         # 碰撞半径（米）
        'bounces': ('int', 0, False, (-1, 20)),               # 撞景物反弹几次后引爆：0 = 第一次碰到景物就结束；-1 = 一直弹到引信时间
        'bounce': ('float', 0.6, False, (0.0, 1.0)),          # 反弹系数（水平与竖直同值）
        'fuse': ('float', 3.0, True, (0.05, 30.0)),           # 引信 / 寿命（秒）：到点触发 Trigger 并结束（后面的节点接爆炸）
        'hit_over': ('bool', True, False, None),              # 碰到敌人就结束（直接命中）
        'pierce': ('int', 0, False, (0, 10)),                 # hit_over 时最多穿过几个敌人才结束（0 = 碰到第一个就结束）
        'inner_radius': ('float', 0.0, False, (0.0, 3.0)),    # 内层碰撞球半径（0 = 没有）
        'target': ('enum', 'enemy', False, ('enemy', 'all')),
        'damage': ('enum', 'skill', False, ('skill', 'weapon')),   # 这个节点的命中按什么结算：skill 技能伤害（PerformDamage）/ weapon 武器伤害（WeaponDamage）；见 node.deal
        'carrier': ('visual', PROJECTILE_CARRIER, False, None),   # 承载物理的原版预制体（要带 Rigidbody / SphereCollider / GrenadeTrigger），必须是 Res/ 路径
        'visual': ('visual', '', False, None),               # 弹体外观：'' = 承载预制体自己的样子；其它写法同 RayCast.visual（这时承载预制体的渲染器关掉）
        'trail': ('visual', '', False, None),                # 拖尾预制体（ThrowByPower 的 grenadeEffect）
        'color': ('color', '#ff9a3c', False, None),
        'size': ('float', 0.3, False, (0.01, 3.0)),
        'trail_time': ('float', 0.3, False, (0.0, 2.0)),
    },
    'Charge': {                                    # 蓄力（两层都是 ChargeCartoon）：只用于 kind="charge" 的第一个节点；按住期间每 interval 秒升一级，松开（原版 AS 蓄力类写 ShootEnd）结束
        'interval': ('float', 0.1, False, (0.01, 2.0)),       # 每升一级的秒数
        'max_level': ('int', 10, False, (1, 30)),
        'per_bullet_cost': ('int', 0, False, (0, 10)),        # 每级消耗的子弹（0 = 按技能的 m_BulletUse 扣一次）
        'auto_end': ('bool', False, False, None),             # 蓄满自动发射
        'advance_end': ('bool', True, False, None),           # 允许没蓄满就松开（False 时没蓄满松开会被逻辑层判错打断）
    },
    'Beam': {                                      # 持续光束（两层都是 CastingRayCartoon）：只用于 kind="continuous" 的第一个节点；按住期间持续命中，松开结束
        'distance': ('float', 30.0, True, (1.0, 200.0)),
        'pierce': ('int', 1, False, (1, 10)),
        'radius': ('float', 0.0, False, (0.0, 3.0)),          # 0 = 细射线；> 0 = 球形扫掠
        'cost_bullet': ('bool', True, False, None),           # 持续期间按射速扣子弹（原版持续武器都扣）
        'target': ('enum', 'enemy', False, ('enemy', 'all')),
        'damage': ('enum', 'skill', False, ('skill', 'weapon')),   # 这个节点的命中按什么结算：skill 技能伤害（PerformDamage）/ weapon 武器伤害（WeaponDamage）；见 node.deal
        'visual': ('visual', 'gfmod:beam', False, None),     # 'gfmod:beam' = 平台画的光束；'Res/…' = 原版光束预制体（交给节点）
        'color': ('color', '#7fe8ff', False, None),
        'size': ('float', 0.06, False, (0.005, 1.0)),         # gfmod:beam 的宽度（米）
    },
    'JumpCrash': {                                 # 起跳下砸：沿准星水平方向抛物线起跳，过最高点后加速下落，落地结束（后面接 DirectPos center="self" 做落地冲击）
        'up_speed': ('float', 9.0, True, (1.0, 30.0)),        # 起跳竖直速度（米/秒）
        'h_speed': ('float', 10.0, True, (0.0, 40.0)),        # 水平速度（米/秒）；aim=True 时是上限
        'down_speed': ('float', 12.0, False, (0.0, 60.0)),    # 过最高点后额外的下落速度（砸地的"砸"）
        'aim': ('bool', False, False, None),                  # True：按准星落点算水平速度（落在准星处，不超过 h_speed）
    },
    'JumpAttack': {                                # 三维冲刺（不受重力）：朝上 / 朝下 / 朝准星 / 朝落点圈选定的点；碰到地形或敌人（stop_on_hit）或到时间结束
        'toward': ('enum', 'aim', False, ('aim', 'up', 'down', 'mark')),   # mark：选定的落点（技能的 aim 指示器，或前面 Timer mark>0 的落点圈）；到点即停
        'air_speed_scale': ('float', 1.0, False, (0.2, 3.0)),      # 人在空中释放时速度乘的倍率（两层同一个值：客户端在节点数据里报"在空中"）
        'air_distance_scale': ('float', 1.0, False, (0.2, 3.0)),   # 人在空中释放时距离乘的倍率（只在客户端，逻辑层按客户端报的终点走）
        'carry_ground': ('float', 0.0, False, (0.0, 1.0)),         # 突进结束（没撞到敌人）时把末速度的这个比例留给角色继续飞（地面释放）
        'carry_air': ('float', 0.0, False, (0.0, 1.0)),            # 同上（空中释放）；之后由重力自然落下，撞到敌人时不保留
        'lift': ('float', 0.0, False, (0.0, 3.0)),            # 在地面上起冲时，方向 = 水平朝目标 + 向上 × lift（短促的起跳）；人在空中时不加
        'speed': ('float', 30.0, True, (5.0, 80.0)),          # 米/秒（原版上限约 50）
        'time': ('float', 0.5, True, (0.05, 3.0)),            # 最长时间（秒）
        'radius': ('float', 0.6, False, (0.1, 3.0)),
        'stop_on_hit': ('bool', True, False, None),
    },
    'MonsterDash': {                               # 怪物冲锋（两层都是 MonsterDashCartoon，只用于 host="monster"）：逻辑层 DashMove 沿地面冲向 toward，路上撞到英雄调 Hit
        'distance': ('float', 0.0, False, (0.0, 60.0)),       # 0 = 冲到 toward 点；> 0 = 沿 toward 方向冲这么远
        'overshoot': ('float', 0.0, False, (0.0, 20.0)),      # distance = 0 时冲过 toward 点多远
        'max_distance': ('float', 30.0, False, (0.5, 60.0)),  # 冲刺长度上限
        'speed': ('float', 15.0, False, (1.0, 60.0)),         # 米/秒（time > 0 时不用：速度 = 距离 / time）
        'time': ('float', 0.0, False, (0.0, 10.0)),           # 0 = 时长按 距离 / speed；> 0 = 固定时长（秒）
        'slide': ('float', 0.25, False, (0.0, 3.0)),          # 冲刺结束后的滑行（秒；DashMove 的 SlideTime）
        'stop_on_hit': ('bool', True, False, None),           # 撞到英雄就停（Herobreak）
        'stop_on_wall': ('bool', False, False, None),         # 撞到景物就停（staticbreak）
        'push': ('bool', True, False, None),                  # 推开挡路的单位（Pushoff -> PATHMODE_POWERPUSH）
        'full_time': ('bool', False, False, None),            # 提前停下时仍等满时长再结束节点（bWaitOverTime）
        'target': ('enum', 'enemy', False, ('enemy', 'all')),
        'damage': ('enum', 'skill', False, ('skill', 'weapon')),
    },
    'Timer': {                                     # 计时：每 time 秒调一次 Trigger，共 times 次；用来延时、维持技能
        'time': ('float', None, False, (0.04, 30.0)),
        'times': ('int', 1, False, (1, 100)),
        'hover': ('bool', False, False, None),                # 本机悬停：节点期间重力为 0、竖直速度清零（只在施放者自己的客户端；绕极小的圈保活移动包）
        'progress': ('bool', False, False, None),             # 屏幕中下方显示本节点的倒计时进度条
        'view': ('enum', 'normal', False, ('normal', 'topdown')),   # 节点期间的视角：topdown = 镜头升到高处俯视（落点跟着视角移动）
        'view_key': ('enum', 'none', False, ('none', 'Mouse0', 'Mouse1', 'E', 'Q', 'LeftShift', 'F', 'R')),   # 节点期间按它切换俯视 / 第一人称
        'view_height': ('float', 16.0, False, (4.0, 60.0)),   # 俯视时镜头比自己高多少（米）
        'mark': ('float', 0.0, False, (0.0, 20.0)),           # >0：显示这么大半径的落点圈，跟着准星落在地面上，节点结束时定下（JumpAttack toward="mark" 朝它）
        'mark_range': ('float', 30.0, False, (1.0, 100.0)),   # 落点圈离自己的最远水平距离
        'mark_line': ('bool', True, False, None),             # 落点圈之外再画一条从自己指向落点的线（False = 只画落点区域）；可选参数，不写不进产物
        'confirm': ('enum', 'none', False, ('none', 'Mouse0', 'Mouse1', 'E', 'Q', 'LeftShift', 'F', 'R')),   # 按这个键提前结束本节点（这一下不交给原版、也不放别的技能）
    },
    # mod 的 C# 插件实现的节点（node.Custom("名字", **参数)，docs/csharp_plugins.md）：两层的载体都是 Timer（同号、同时长、times=1），
    # 客户端由插件驱动表现与碰撞并上报命中（C2GSClientEvent 类型 72），逻辑层按下面的上限核对后调本节点的 Hit（cls.deal 照常用）
    'Custom': {
        'time': ('float', None, False, (0.04, 30.0)),         # 载体 Timer 的时长（秒）：节点最长活这么久，插件可以提前 Finish
        'max_hits': ('int', 8, False, (0, 200)),              # 每个节点实例最多结算几次命中（客户端先拦，逻辑层再核对）
        'max_range': ('float', 40.0, False, (1.0, 50.0)),     # 上报的命中点 / 受击者离施放者最远多少米
        'hit_radius': ('float', 3.0, False, (0.1, 10.0)),     # 上报"在某点半径 r 内命中"时 r 的上限
        'per_victim': ('int', 1, False, (1, 50)),             # 同一个受击者在一个节点实例里最多被结算几次
        'damage': ('enum', 'skill', False, ('skill', 'weapon')),
    },
}
CUSTOM_NAME_RE = r'^[a-z][a-z0-9_]*$'       # node.Custom 的名字（mod.json csharp.nodes 里登记的，不带 mod 前缀）
CUSTOM_ARGS_MAX = 2000                       # node.Custom 参数的 JSON 最长多少字符（进 client.json，两层同一份）
CSHARP_EVENT_TYPE = 72                       # C# 插件上报（自定义节点命中、SendToLogic）走的 C2GSClientEvent 类型（运行时 _csharp、加载器 Spec.Channels）
# 所有节点都有的参数
NODE_COMMON = {
    'when': ('enum', 'after', False, ('after', 'after_hit')),   # after：上一个节点结束就建；after_hit：上一个节点命中过敌人才建（否则技能到此结束）
    # True：本节点期间照常受逻辑层场景边界检查（位移节点的受控位移、本节点回调里对英雄的 fx.launch / knockback）；
    # 缺省 False：位移节点（DISPLACEMENT_KINDS）打开"跳过边界检查"的窗口，其它节点保持当前窗口（只在逻辑层用，docs/skill_from_scratch.md「位移被拉回」）
    'bounds_check': ('bool', False, False, None),
}
DISPLACEMENT_KINDS = ('WinkPos', 'JumpAttack', 'JumpCrash')    # 英雄的受控位移原语：逻辑层在它们期间跳过场景边界检查（运行时 _bounds）
LOGIC_ONLY_NODE_PARAMS = ('bounds_check',)     # 只在逻辑层用的节点参数：不写进 client.json（加载器不读，产物保持不变）
# 可选的节点参数：作者没写时不补缺省值（使用方按参数表的缺省处理），后加的表现参数这样加，不改动已有 mod 的产物
OPTIONAL_NODE_PARAMS = ('mark_line',)


def client_node_params(params):
    """client.json 的节点 params：去掉只在逻辑层用的参数。"""
    return dict((k, v) for k, v in params.items() if k not in LOGIC_ONLY_NODE_PARAMS)
RESERVED_PRIMITIVES = ('PowerJump', 'EventTrigger')   # 留给以后的原语
NODE_CALLBACKS = ('Hit', 'End', 'Trigger', 'Active', 'HitStatic', 'CustomEvent')    # 节点类里作者可写的逻辑层回调（classmethod，参数 (cls, skill)）；HitStatic：打到景物；
# CustomEvent(cls, skill, data)：node.Custom 节点的 C# 插件 SendToLogic 发来的数据（只有 Custom 节点有）
SKILL_CALLBACKS = ('Start', 'End', 'Halt')              # 技能类里作者可写的逻辑层回调（classmethod，参数 (cls, skill)）
SHOW_EVENTS_SKILL = ('start', 'end', 'hold', 'halt', 'cancel')
# hold：按住蓄力 / 瞄准开始时（技能对象还没建，只能用不需要技能对象的步骤）；只对 hold=True 或有 aim= 的技能有意义。松开即 start
# 收尾时间线（CLOSE_EVENTS，只用于英雄技能）：halt = 技能非正常结束（被打断 / 超时 / 离开战斗）时、end 之后执行；cancel = 按住蓄力 / 瞄准时被取消
# （含松开了却没放出去）时执行，只对 hold=True 或有 aim= 的技能有意义。写了（哪怕是空列表）就由 mod 负责收尾，平台不再自动复位技能手；
# 没写时平台缺省复位（回 hand.form_idle / hand.default）。步骤同 hold（技能对象已结束 / 还没建）。收尾里的 hand_anim 只在技能手仍归这次施放时生效
CLOSE_EVENTS = ('halt', 'cancel')
HOLD_STEPS = ('hand_anim', 'fov')
SHOW_EVENTS_NODE = ('start', 'hit', 'end')     # 节点的 hit 时间线每个节点只执行一次（第一次命中时），不随命中数叠加

# 表现步骤：参数名 -> (类型, 缺省值, 范围)。缺省只在施放者自己的客户端执行；effect / sound / weapon_anim 可写 for：
# self = 只有自己、all = 每个客户端（队友也看得到 / 听得到）、others = 只有别人。不写 for 时武器技能（kind != active）按 all，英雄技能按 self
STEP_FOR = ('self', 'all', 'others')
STEP_FOR_STEPS = ('effect', 'sound', 'weapon_anim')
OPTIONAL_STEP_KEYS = ('for', 'optional', 'until')       # 不写就不补缺省（for：客户端按技能种类决定；optional：缺省 False；until：按时间线取缺省；不写不进产物）

# ---- mod 自带的声音（sound 步骤 path="mod:<相对路径>.wav"；docs/skill_from_scratch.md「mod 自带的声音」，依据 docs/research/custom_audio.md）----
# 产物里规范化成 wav（mod 目录下的相对路径）+ bus / space / volume / pitch（_sound_step）。加载器 ModAudio 用 Unity 的 AudioSource 播，输出接到游戏
# MasterBUS 混音器的分组：游戏的音量设置改的就是这个混音器的公开参数（MasterAudioMgr.SetBusValue -> AudioMixer.SetFloat，research 1.4），
# 所以音量滑条、暂停、切出窗口静音都与原版一致。取不到分组就不播（不退到不接混音器直出：那样不跟音量滑条）。
SOUND_MIXER = 'MasterBUS'                                  # 游戏的 AudioMixer（资源 res/soundma/mixer_bus/masterbus）
SOUND_BUSES = ('skill', 'weapon', 'monster', 'voice', 'ui')
SOUND_SPACES = ('2d', '3d')
SOUND_GROUPS = {                                           # bus.space -> MasterBUS 的分组名（分组树：Master -> Hero_voc / SFX / Music，SFX 下 Hero_skill / Hero_skill_3D / Wpn_2D / Wpn_3D / Monster / UI …）
    'skill.2d': 'Hero_skill', 'skill.3d': 'Hero_skill_3D',
    'weapon.2d': 'Wpn_2D', 'weapon.3d': 'Wpn_3D',
    'monster.2d': 'Monster', 'monster.3d': 'Monster',
    'voice.2d': 'Hero_voc', 'voice.3d': 'Hero_voc',      # 语音受"语音"音量控制，其余都在 SFX 下受"音效"音量控制
    'ui.2d': 'UI', 'ui.3d': 'UI',
}
SOUND_MOD_PARAMS = {
    'loop': ('enum', None, ('hold',)),                      # 按住期间循环，松手或取消立即停止                                       # 只用于 mod 自带的声音（别名 / Res/ 路径是游戏的 Wwise 音效，不能写）
    'volume': ('float', 1.0, (0.0, 1.0)),                  # 乘在分组音量上
    'pitch': ('span', 1.0, (0.25, 3.0)),                   # 数或 [最小, 最大]（每次播放在区间里随机）；产物里一律 [最小, 最大]
    'bus': ('enum', None, SOUND_BUSES),                    # 不写：怪物技能 monster、武器技能 weapon、英雄技能 skill（sound_bus_default）
    'space': ('enum', None, SOUND_SPACES),                 # 不写：只有施放者自己听、声音在自己身上时 2d，其它 3d（sound_space_default）
}
SOUND_MOD_KEYS = tuple(sorted(SOUND_MOD_PARAMS))
SOUND_MAX_VOICES = 16       # 同时在响的 mod 声音（全部 mod 合计）：Unity 真实发声只有 32 个（m_RealVoiceCount），与游戏自己的 Master Audio 声音共用
# WAV 文件（构建期 gfmod_sdk/wav.py 与加载器 WavDecode 同一套规则；时长 / 总量上限是工具链的选择：运行时解成 float32 常驻内存）
WAV_REL_RE = r'^[A-Za-z0-9_./-]+\.wav$'                    # mod:<相对路径>.wav 的相对路径（另外不能以 / 开头、不能有 .. 段）
WAV_PCM_BITS = (8, 16, 24, 32)                             # 整数 PCM（8 位无符号，其余有符号小端）
WAV_FLOAT_BITS = (32,)                                     # IEEE 浮点
WAV_CHANNELS = (1, 2)
WAV_RATE_MIN = 8000
WAV_RATE_MAX = 48000
WAV_MAX_SECONDS = 30.0      # 单个文件
WAV_MOD_MAX_MB = 32         # 一个 mod 全部 WAV 解码后（float32）的总量：44.1 kHz 立体声约 95 秒

STEPS = {
    'weapon_down': {'time': ('float', 0.1, (0.0, 2.0))},
    'weapon_up': {'time': ('float', 0.2, (0.0, 2.0))},
    'camera_shake': {'time': ('float', 0.2, (0.01, 3.0)), 'speed': ('float', 9.0, (0.1, 100.0)),
                     'amp': ('vec3', [0.0, 0.0, 3.0], (-30.0, 30.0))},
    'fov': {'delta': ('float', 8.0, (-40.0, 40.0)), 'time': ('float', 0.1, (0.0, 2.0)),
            'back': ('float', 0.0, (0.0, 3.0)),                        # back > 0：这么多秒后缓回原值（回弹，同 until=秒数）；0：按 until
            'until': ('until', None, (0.0, 30.0))},                    # 什么时候撤：end / release / exit 或秒数（按时间线，见 FOV_UNTIL）
    'hitstop': {'time': ('float', 0.06, (0.01, 0.5)), 'scale': ('float', 0.05, (0.0, 1.0))},   # 顿帧：本机时间放慢到 scale 倍，持续 time 秒（真实时间）
    'jump': {'height': ('float', 2.0, (0.2, 8.0))},
    # 特效 / 音效：path 是游戏资源路径或别名（见 FX_ALIASES）；at = self（自己）/ end（本节点的终点：射线命中点、范围检测中心、冲刺终点；技能级时间线是自己）
    'effect': {'path': ('fx', 'explosion', None), 'at': ('enum', 'end', ('self', 'end', 'hits', 'muzzle')), 'time': ('float', 2.0, (0.1, 10.0)),
               'scale': ('float', 1.0, (0.1, 10.0)), 'for': ('enum', None, STEP_FOR)},
    # sound 的 path 还可以是 mod 自带的声音 mod:<相对路径>.wav（加上 SOUND_MOD_PARAMS 的四个参数，_sound_step）
    'sound': dict({'path': ('sound', 'sound_explosion', None), 'at': ('enum', 'end', ('self', 'end', 'hits', 'muzzle')),   # hits：霰弹每发命中敌人的点（其它节点 = end）
                   'for': ('enum', None, STEP_FOR)}, **SOUND_MOD_PARAMS),
    # 武器动画：原版武器技能 CAction 里的两句 —— Animator_SetTrigger(trigger, 武器) 与 TransformAni(clip)；写空串跳过那一句
    'weapon_anim': {'trigger': ('name', 'Fire', None), 'clip': ('name', 'attack', None), 'for': ('enum', None, STEP_FOR)},
    # 曳光：从屏幕右下（手的位置）到本节点终点的一道快速光线（纯表现，命中仍是瞬时的）
    'tracer': {'time': ('float', 0.08, (0.02, 1.0)), 'width': ('float', 0.08, (0.01, 1.0)), 'color': ('vec3', [1.0, 0.8, 0.35], (0.0, 1.0))},
    # 技能手动画：从零英雄的技能手 Animator 切到 state（模型目录 model.json 的 hand.states 之一），fade 秒交叉淡入。只对自带技能手的英雄有效。
    # optional=True：state 可以不在 hand.states 里（作者自己的手臂提供的可选状态）——构建不报错，客户端没有这个状态时跳过（hand-anim skip-missing）
    'hand_anim': {'state': ('state', None, None), 'fade': ('float', 0.08, (0.0, 1.0)), 'optional': ('bool', None, None)},
}
STEP_DELAY = ('float', 0.0, (0.0, 10.0))

# 技能的落点指示器（@skill(aim=...)，只有客户端用）：有它时按住键瞄准（地面显示范围，跟准星、受最远距离限制，人物照常移动），松开释放；
# 按住不到 tap_time 秒就松开 = 轻点：落点取准星水平方向 max_range × tap。落点交给 JumpAttack(toward="mark")。
AIM = {
    'max_range': ('float', 15.0, (1.0, 60.0)),
    'shape': ('enum', 'circle', ('circle', 'sector', 'arc', 'cone')),
    'inner': ('float', 0.0, (0.0, 19.0)),
    'near': ('float', 1.5, (0.0, 10.0)),
    'radius': ('float', 4.0, (0.5, 20.0)),
    'angle': ('float', 120.0, (10.0, 360.0)),
    'tap': ('float', 0.5, (0.0, 1.0)),
    'tap_time': ('float', 0.2, (0.05, 1.0)),
    'move_scale': ('float', 1.0, (0.05, 1.0)),      # 按住瞄准期间移动速度乘的倍数（1 = 不减速；松开 / 取消立即恢复）
    'line': ('bool', True, None),                   # 落点区域之外再画一条从自己指向落点的线（False = 只画落点区域）
}
RESERVED_STEPS = ()
STATE_RE = r'^[A-Za-z][A-Za-z0-9_]*$'
# 特效 / 音效的别名（游戏里通用、不依赖某个英雄资源包的资源）
FX_ALIASES = {
    'explosion': 'Res/Effects/Prefabs/hero/1409/1409_explosion',        # 手雷爆炸（effectdata 1179，手雷 2001–2003 共用）
    'explosion_small': 'Res/Effects/Prefabs/weapon/9404/9404_hit_wall',
    'hit_flesh': 'Res/Effects/Prefabs/weapon/common/commonM_hit_monster',
    # 音效：Wwise 事件要所在的音效包已加载才响。commoneffect 是全局通用的；爆炸 / 砸地用外壳英雄 205 自己技能的音效（职业技 1302、投掷 1410），
    # 用 205 做外壳时它的音效包一定已加载。原来的 Res/Sound/ExploseSound1 是手雷表 BoomSound 的值，205 的投掷不是那种手雷，包没加载（实机无声）。
    'sound_explosion': 'Res/Sound/HeroSkill_1302_Explode_1p',
    'sound_slam': 'Res/Sound/HeroSkill_1410_Explode',
    'sound_hit': 'Res/Sound/commoneffect/WeaponHit_Common_Body_1p',
    'sound_hit_rock': 'Res/Sound/commoneffect/WeaponHit_Common_RockBody_1p',
    'sound_headshot': 'Res/Sound/commoneffect/HitHeadSound1',
    'sound_shot': 'Res/Sound/Weapon_1202_1p_Shot',
    'sound_shotgun': 'Res/Sound/ShotgunCasterSound1',
}


class SpecError(ValueError):
    pass


def _json_safe(v, depth=0):
    if depth > 6:
        return False
    if v is None or isinstance(v, (bool, str)):
        return True
    if isinstance(v, (int, float)):
        return v == v and v not in (float('inf'), float('-inf'))
    if isinstance(v, (list, tuple)):
        return all(_json_safe(x, depth + 1) for x in v)
    if isinstance(v, dict):
        return all(isinstance(k, str) and _json_safe(x, depth + 1) for k, x in v.items())
    return False


def check_custom(where, name, args):
    """node.Custom("名字", **参数)：名字匹配 CUSTOM_NAME_RE；参数只能是 JSON 字面量（数字 / 字符串 / 布尔 / None / 列表 / 字典），
    整体 JSON 不超过 CUSTOM_ARGS_MAX 字符。返回 (名字, 参数 dict（列表元组统一成列表）)。名字是否在 mod.json csharp.nodes 里由 SDK 查。"""
    import json
    import re
    if not isinstance(name, str) or not re.match(CUSTOM_NAME_RE, name):
        raise SpecError('%s：node.Custom 的名字必须匹配 %s（mod.json csharp.nodes 里登记的名字，不带 mod 前缀），实际为 %r' % (where, CUSTOM_NAME_RE, name))
    args = dict(args or {})
    for k in sorted(args):
        if not _json_safe(args[k]):
            raise SpecError('%s：node.Custom 的参数 %s 只能是 JSON 字面量（数字 / 字符串 / 布尔 / None / 列表 / 字典），实际为 %r' % (where, k, args[k]))
    sJson = json.dumps(args, sort_keys=True, separators=(',', ':'), ensure_ascii=False)
    if len(sJson) > CUSTOM_ARGS_MAX:
        raise SpecError('%s：node.Custom 的参数太大（%d 字符，上限 %d）' % (where, len(sJson), CUSTOM_ARGS_MAX))
    return name, json.loads(sJson)


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _check_value(where, name, spec, v):
    sType, _, _, oRange = spec
    if sType == 'float':
        if not _is_num(v):
            raise SpecError('%s 的 %s 必须是数字，实际为 %r' % (where, name, v))
        v = float(v)
    elif sType == 'int':
        if not isinstance(v, int) or isinstance(v, bool):
            raise SpecError('%s 的 %s 必须是整数，实际为 %r' % (where, name, v))
    elif sType == 'bool':
        if not isinstance(v, bool):
            raise SpecError('%s 的 %s 必须是 True / False，实际为 %r' % (where, name, v))
        return v
    elif sType == 'enum':
        if v not in oRange:
            raise SpecError('%s 的 %s 必须是 %s 之一，实际为 %r' % (where, name, ' / '.join(oRange), v))
        return v
    elif sType == 'visual':
        if not visual_ok(v):
            raise SpecError('%s 的 %s 必须是 \'\'、Res/ 开头的原版预制体路径、%s 或 mod:<相对路径>.bundle#<资源名>，实际为 %r'
                            % (where, name, ' / '.join(GFMOD_VISUALS), v))
        return v
    elif sType == 'color':
        import re
        if not isinstance(v, str) or not re.match(r'^#[0-9a-fA-F]{6}$', v):
            raise SpecError('%s 的 %s 必须是 #RRGGBB 颜色，实际为 %r' % (where, name, v))
        return v.lower()
    lo, hi = oRange
    if not lo <= v <= hi:
        raise SpecError('%s 的 %s 超出范围 [%s, %s]：%r' % (where, name, lo, hi, v))
    return v


def check_node(where, kind, params, charge, host='hero'):
    """校验一个节点的参数。返回 (fixed, charge)：fixed 是补齐缺省后的固定参数（不含 charge 里的），charge 是 {参数: [lo, hi]}。
    host="monster" 的节点走 check_monster_node（参数表不同：位置用 at / toward / offset，没有本机客户端的参数）。"""
    if host == 'monster':
        return check_monster_node(where, kind, params, charge)
    if kind in RESERVED_PRIMITIVES:
        raise SpecError('%s：节点原语 %s 是预留的，尚未实现' % (where, kind))
    if kind in MONSTER_ONLY_PRIMITIVES:
        raise SpecError('%s：节点原语 %s 只用于 @skill(host="monster")' % (where, kind))
    if kind not in PRIMITIVES:
        raise SpecError('%s：未知的节点原语 %r（可用 %s）' % (where, kind, ' / '.join(sorted(PRIMITIVES))))
    dSpec = dict(PRIMITIVES[kind])
    dSpec.update(NODE_COMMON)
    params = dict(params or {})
    dCharge = {}
    if charge is not None:
        if not isinstance(charge, dict) or not charge:
            raise SpecError('%s 的 charge 必须是非空的 {参数: [最小蓄力时的值, 满蓄力时的值]}' % where)
        for sName in sorted(charge):
            oRange = charge[sName]
            if sName not in dSpec:
                raise SpecError('%s 的 charge 里有未知参数 %r' % (where, sName))
            if not dSpec[sName][2]:
                raise SpecError('%s 的参数 %s 不能随蓄力变化' % (where, sName))
            if sName in params:
                raise SpecError('%s 的参数 %s 同时写在类属性和 charge 里，只能写一处' % (where, sName))
            if not isinstance(oRange, (list, tuple)) or len(oRange) != 2:
                raise SpecError('%s 的 charge[%r] 必须是 [最小值, 最大值] 两个数' % (where, sName))
            dCharge[sName] = [_check_value(where, sName, dSpec[sName], oRange[0]),
                              _check_value(where, sName, dSpec[sName], oRange[1])]
    dFixed = {}
    for sName in sorted(params):
        if sName not in dSpec:
            raise SpecError('%s 没有参数 %r（%s 的参数：%s）' % (where, sName, kind, ' / '.join(sorted(dSpec))))
        if sName == 'damage':
            dFixed[sName] = check_damage(where, params[sName])     # 字符串写法或声明式（见文件末"按主武器的输出结算伤害"）
            continue
        oW = as_w(params[sName])
        if oW is not None:
            dFixed[sName] = check_w(where, sName, dSpec[sName], oW)
            continue
        dFixed[sName] = _check_value(where, sName, dSpec[sName], params[sName])
    for sName in sorted(dSpec):
        if sName in dFixed or sName in dCharge or sName in OPTIONAL_NODE_PARAMS:
            continue
        oDefault = dSpec[sName][1]
        if oDefault is None:
            raise SpecError('%s 缺少参数 %s' % (where, sName))
        dFixed[sName] = oDefault
    if kind == 'Projectile' and not dFixed['carrier'].startswith('Res/'):
        raise SpecError('%s 的 carrier 必须是 Res/ 开头的原版预制体路径（要带刚体与 GrenadeTrigger），实际为 %r' % (where, dFixed['carrier']))
    return dFixed, dCharge


def check_hold_show(where, show, holdable, host='hero'):
    """技能级的 hold 与收尾时间线（halt / cancel）的规则（show 已经过 check_show 规范化）：
    hold / cancel 要有按住的阶段（hold=True 或 aim=）；三者都只能用 HOLD_STEPS；halt / cancel 只用于英雄技能。
    halt / cancel 写成空列表也算"写了"（mod 接管收尾、什么都不做）。"""
    show = show or {}
    if host == 'monster':
        lClose = [e for e in CLOSE_EVENTS if e in show]
        if lClose:
            raise SpecError('%s：host="monster" 的技能没有 halt / cancel 时间线（怪物技能结束 / 被打断时每个客户端执行 end），实际写了 %s'
                            % (where, ' / '.join(lClose)))
    for sEvent in ('hold',) + CLOSE_EVENTS:
        if sEvent not in show or (sEvent == 'hold' and not show[sEvent]):
            continue
        if sEvent != 'halt' and not holdable:
            raise SpecError('%s 的 show 写了 %s，但技能既没有 hold=True 也没有 aim=（不会有按住的阶段）' % (where, sEvent))
        for dStep in show[sEvent]:
            if sEvent == 'hold' and dStep.get('loop') == 'hold' and dStep['do'] == 'sound':
                continue
            if dStep['do'] not in HOLD_STEPS:
                raise SpecError('%s 的 show[%s] 只能用 %s（%s），实际有 %r'
                                % (where, sEvent, ' / '.join(HOLD_STEPS), '按住时技能对象还没建' if sEvent == 'hold' else '收尾时技能对象已结束 / 还没建',
                                   dStep['do']))


# ---- 表现层的持有者（docs/skill_from_scratch.md「表现的持有者」；客户端 PresentOwners.cs 同一套规则） ----
# fov 步骤的 until：这一项视野偏移什么时候撤（每个 fov 步骤各自一份，撤的时候只撤自己的，栈顶生效）。按所在的时间线：
#   技能 start / end、节点时间线：end（缺省，施放结束）；hold：release（缺省，松开 / 取消）/ end（放出去后跟着施放到结束）；
#   形态 enter：exit（缺省，退出形态）；halt / cancel 与形态 exit：只能写秒数（缺省 0.3 秒）。秒数 = 缓入之后再保持这么多秒（同 back）。
FOV_UNTIL = ('end', 'release', 'exit')
# @skill(hold_exclusive=)：正在按住这个技能（蓄力 / 瞄准）时又按下另一个按住类技能——refuse（缺省）拒绝新的；replace 取消这次按住、换成新的
HOLD_EXCLUSIVE = ('refuse', 'replace')


def fov_until_allowed(events, event):
    """事件 event（所在时间线 events 里的一个）上的 fov 步骤可以写哪些 until 字符串（秒数总是可以）。"""
    if tuple(events) == MODE_SHOW_EVENTS:
        return ('exit',) if event == 'enter' else ()
    if event == 'hold':
        return ('release', 'end')
    if event in CLOSE_EVENTS:
        return ()
    return ('end',)


def check_hold_exclusive(where, value, holdable):
    """@skill(hold_exclusive=)：只有有按住阶段的技能（hold=True 或 aim=）能写 replace。"""
    if value not in HOLD_EXCLUSIVE:
        raise SpecError('%s 的 hold_exclusive 必须是 %s 之一，实际为 %r' % (where, ' / '.join(HOLD_EXCLUSIVE), value))
    if value != 'refuse' and not holdable:
        raise SpecError('%s 写了 hold_exclusive=%r，但技能既没有 hold=True 也没有 aim=（不会有按住的阶段）' % (where, value))
    return value


def _check_until(where, event, events, v, oRange):
    lAllowed = fov_until_allowed(events, event)
    if isinstance(v, str):
        if v not in lAllowed:
            raise SpecError('%s：show[%s] 里 fov 的 until 不能是 %r（这条时间线可写 %s）'
                            % (where, event, v, ' / '.join(list(lAllowed) + ['秒数'])))
        return v
    return _check_value(where, 'until', ('float', None, False, oRange), v)


def _check_span(where, step, name, v, oRange):
    """数或 [最小, 最大]（都在 oRange 内、最小 <= 最大）-> [最小, 最大]。"""
    if _is_num(v):
        x = _check_value(where, name, ('float', None, False, oRange), v)
        return [x, x]
    if isinstance(v, (list, tuple)) and len(v) == 2 and all(_is_num(x) for x in v):
        lo, hi = [_check_value(where, name, ('float', None, False, oRange), x) for x in v]
        if lo > hi:
            raise SpecError('%s：步骤 %s 的 %s 写成 [最小, 最大] 时最小不能大于最大，实际为 %r' % (where, step, name, v))
        return [lo, hi]
    raise SpecError('%s：步骤 %s 的 %s 必须是数或 [最小, 最大]，实际为 %r' % (where, step, name, v))


def mod_wav_of(v):
    """'mod:<相对路径>.wav' -> 相对路径（字符见 WAV_REL_RE，不以 / 开头、不含 .. 段）；不是这种写法返回 None。加载器 SoundRoute.WavPathOk 同一规则。"""
    import re
    if not isinstance(v, str) or not v.startswith('mod:'):
        return None
    sRel = v[4:]
    if not re.match(WAV_REL_RE, sRel) or sRel.startswith('/') or '..' in sRel.split('/'):
        return None
    return sRel


def step_for_default(host, kind):
    """表现步骤没写 for 时谁执行：英雄技能 self，武器技能与怪物技能 all（客户端 SkillMath.StepRuns / MonsterSkillMath.StepRuns 同一规则）。"""
    return 'self' if host != 'monster' and kind == 'active' else 'all'


def sound_bus_default(host, kind):
    """mod 自带声音没写 bus 时：怪物技能 monster、武器技能 weapon、英雄技能 skill。"""
    if host == 'monster':
        return 'monster'
    return 'weapon' if kind in WEAPON_KINDS else 'skill'


def sound_space_default(host, kind, at, who):
    """mod 自带声音没写 space 时：只有施放者自己听（for 解析为 self）、声音在自己身上（at = self / muzzle）时 2d（同原版的 _1p 音），其它 3d。"""
    if who is None:
        who = step_for_default(host, kind)
    return '2d' if who == 'self' and at in ('self', 'muzzle') else '3d'


def _sound_step(where, step, raw, host, kind, events, event):
    """sound 步骤规范化之后的额外规则（check_show 调）：path 是 mod:<相对路径>.wav 时换成 wav + bus / space / volume / pitch 四个新键
    （产物里是新键，功能表据此要求加载器 0.8.0；加载器见到 wav 交给 ModAudio）；别名 / Res/ 路径（游戏的 Wwise 音效）不能写这四个参数，产物与以前相同。"""
    lMod = [k for k in SOUND_MOD_KEYS if k in raw]
    dOut = dict((k, v) for k, v in step.items() if k not in SOUND_MOD_KEYS)
    sPath = dOut['path']
    if not sPath.startswith('mod:'):
        if lMod:
            raise SpecError('%s：sound 的 %s 只用于 mod 自带的声音（path="mod:<相对路径>.wav"）；别名 / Res/ 路径播的是游戏的 Wwise 音效，音量等由游戏定'
                            % (where, ' / '.join(lMod)))
        return dOut
    if tuple(events) == MODE_SHOW_EVENTS:
        raise SpecError('%s：形态的 enter / exit 时间线不执行 sound 步骤（没有技能对象，原版音效同样跳过）；mod 自带的声音写在技能的 show 里' % where)
    sWav = mod_wav_of(sPath)
    if sWav is None:
        if mod_bundle_of(sPath) is not None:
            raise SpecError('%s：sound 暂不支持资源包里的声音（%s）；mod 自带的声音现在只收 WAV 文件，写 mod:<相对路径>.wav' % (where, sPath))
        raise SpecError('%s：sound 的 path %r 不对：mod 自带的声音写 mod:<相对路径>.wav（mod 目录里的相对路径，只用字母 / 数字 / _ . - /，不以 / 开头、不含 ..）'
                        % (where, sPath))
    del dOut['path']
    dOut['wav'] = sWav
    dOut['bus'] = step['bus'] if step['bus'] is not None else sound_bus_default(host, kind)
    dOut['space'] = step['space'] if step['space'] is not None else sound_space_default(host, kind, dOut['at'], dOut.get('for'))
    if step.get('loop') is not None:
        if (host != 'hero' or event != 'hold' or dOut['at'] != 'self' or dOut['space'] != '2d'
                or dOut.get('for') not in (None, 'self')):
            raise SpecError('%s：loop=hold 只用于英雄 show[hold] 的本机声音（at=self，space=2d）' % where)
        dOut['loop'] = step['loop']
    dOut['volume'] = step['volume']
    dOut['pitch'] = list(step['pitch']) if isinstance(step['pitch'], list) else [float(step['pitch'])] * 2
    return dOut


def check_show(where, show, events, host='hero', node_kind=None, kind='active'):
    """校验表现时间线 {事件: [步骤, ...]}，返回补齐缺省值的副本。步骤是 {"do": 名字, 参数..., "delay": 秒}。
    host="monster"：步骤表换成 MONSTER_STEPS（每个客户端都看得到怪物的技能：for 缺省 all；只对本机英雄有意义的步骤不能用），
    node_kind：所在节点的原语（技能级时间线为 None），telegraph 的 time / at 规则按它查。
    kind：技能的种类（SKILL_KINDS；形态的时间线按 active），mod 自带声音的 bus / space 缺省按它取（_sound_step）。"""
    if show is None:
        return {}
    if not isinstance(show, dict):
        raise SpecError('%s 的 show 必须是 {事件: [步骤, ...]}（事件：%s）' % (where, ' / '.join(events)))
    bMonster = host == 'monster'
    dSteps = MONSTER_STEPS if bMonster else STEPS
    dOut = {}
    for sEvent in sorted(show):
        if sEvent not in events:
            raise SpecError('%s 的 show 有未知事件 %r（可用 %s）' % (where, sEvent, ' / '.join(events)))
        lSteps = show[sEvent]
        if not isinstance(lSteps, (list, tuple)):
            raise SpecError('%s 的 show[%r] 必须是步骤列表' % (where, sEvent))
        lOut = []
        for dStep in lSteps:
            if not isinstance(dStep, dict) or 'do' not in dStep:
                raise SpecError('%s 的 show[%r] 每一步必须是 {"do": 步骤名, ...}，实际为 %r' % (where, sEvent, dStep))
            sDo = dStep['do']
            if sDo in RESERVED_STEPS:
                raise SpecError('%s：表现步骤 %r 是预留的，尚未实现' % (where, sDo))
            if not bMonster and sDo in MONSTER_ONLY_STEPS:
                raise SpecError('%s：表现步骤 %s 只用于 @skill(host="monster")' % (where, sDo))
            if bMonster and sDo in STEPS and sDo not in MONSTER_STEPS:
                raise SpecError('%s：host="monster" 的技能不能用表现步骤 %s（它只作用于施放者本机的英雄：手、镜头、武器；怪物技能可用 %s）'
                                % (where, sDo, ' / '.join(sorted(MONSTER_STEPS))))
            if sDo not in dSteps:
                raise SpecError('%s：未知的表现步骤 %r（可用 %s）' % (where, sDo, ' / '.join(sorted(dSteps))))
            dSpec = dSteps[sDo]
            dNorm = {'do': sDo}
            for sKey in sorted(dStep):
                if sKey == 'do':
                    continue
                if sKey == 'delay':
                    dNorm['delay'] = _check_value(where, 'delay', (STEP_DELAY[0], None, False, STEP_DELAY[2]), dStep[sKey])
                    continue
                if sKey not in dSpec:
                    raise SpecError('%s：步骤 %s 没有参数 %r' % (where, sDo, sKey))
                sType, _, oRange = dSpec[sKey]
                if sType == 'state':
                    import re
                    v = dStep[sKey]
                    if not isinstance(v, str) or not re.match(STATE_RE, v):
                        raise SpecError('%s：步骤 %s 的 %s 必须是 Animator 状态名（字母开头，字母 / 数字 / 下划线），实际为 %r' % (where, sDo, sKey, v))
                    dNorm[sKey] = v
                elif sType in ('fx', 'sound'):
                    v = dStep[sKey]
                    # 特效的 mod: 写法在这里核对；声音的 mod: 写法由 _sound_step 细查（只收 .wav，资源包形式明确报暂不支持）
                    bMod = isinstance(v, str) and v.startswith('mod:') and (visual_ok(v) if sType == 'fx' else True)
                    if not isinstance(v, str) or not v or (v not in FX_ALIASES and not v.startswith('Res/') and not bMod):
                        raise SpecError('%s：步骤 %s 的 %s 必须是 FX_ALIASES 里的别名（%s）或以 Res/ 开头的资源路径%s，实际为 %r'
                                        % (where, sDo, sKey, ' / '.join(sorted(FX_ALIASES)),
                                           '（特效也可以是 mod:<相对路径>.bundle#<资源名>）' if sType == 'fx' else '（也可以是 mod 自带的声音 mod:<相对路径>.wav）', v))
                    dNorm[sKey] = v
                elif sType == 'span':
                    dNorm[sKey] = _check_span(where, sDo, sKey, dStep[sKey], oRange)
                elif sType == 'name':
                    import re
                    v = dStep[sKey]
                    if not isinstance(v, str) or (v and not re.match(STATE_RE, v)):
                        raise SpecError('%s：步骤 %s 的 %s 必须是动画触发 / 片段名（字母开头，字母 / 数字 / 下划线），或空串表示跳过，实际为 %r'
                                        % (where, sDo, sKey, v))
                    dNorm[sKey] = v
                elif sType == 'vec3':
                    v = dStep[sKey]
                    if not isinstance(v, (list, tuple)) or len(v) != 3 or not all(_is_num(x) for x in v):
                        raise SpecError('%s：步骤 %s 的 %s 必须是三个数' % (where, sDo, sKey))
                    for x in v:
                        _check_value(where, sKey, ('float', None, False, oRange), x)
                    dNorm[sKey] = [float(x) for x in v]
                elif sType == 'opt_float':
                    v = dStep[sKey]
                    dNorm[sKey] = None if v is None else _check_value(where, sKey, ('float', None, False, oRange), v)
                elif sType == 'until':
                    dNorm[sKey] = _check_until(where, sEvent, events, dStep[sKey], oRange)
                else:
                    dNorm[sKey] = _check_value(where, sKey, (sType, None, False, oRange), dStep[sKey])
            for sKey in sorted(dSpec):
                if sKey not in dNorm and dSpec[sKey][0] == 'state':
                    raise SpecError('%s：步骤 %s 必须写 %s' % (where, sDo, sKey))
                if sKey not in dNorm and sKey in OPTIONAL_STEP_KEYS and not bMonster:
                    continue
                if sKey not in dNorm:
                    oDefault = dSpec[sKey][1]
                    dNorm[sKey] = list(oDefault) if isinstance(oDefault, list) else oDefault
            dNorm.setdefault('delay', 0.0)
            if 'until' in dNorm and dNorm.get('back', 0.0) > 0:
                raise SpecError('%s：show[%s] 里 fov 同时写了 until 与 back（back 是旧写法，只写 until）' % (where, sEvent))
            if sDo == 'sound':
                dNorm = _sound_step(where, dNorm, dStep, host, kind, events, sEvent)
            if bMonster:
                dNorm = _monster_step(where, dNorm, dStep, node_kind)
            lOut.append(dNorm)
        dOut[sEvent] = lOut
    return dOut


def clamp01(r):
    if r < 0.0:
        return 0.0
    if r > 1.0:
        return 1.0
    return float(r)


def lerp(lo, hi, ratio):
    return lo + (hi - lo) * clamp01(ratio)


GOLDEN_ANGLE = 2.399963229728653      # 弹丸散布：Vogel 螺旋（两层同一公式，客户端 SkillMath.PelletDir）


def pellet_offsets(n, half_deg):
    """第 k 发相对准星的偏移：(偏离角（度）, 绕准星的方位角（弧度）)。第 0 发在中心，最后一发在散布边缘。"""
    import math
    if n <= 1:
        return [(0.0, 0.0)]
    return [(half_deg * math.sqrt(k / float(n - 1)), (k * GOLDEN_ANGLE) % (2 * math.pi)) for k in range(n)]


def pellet_dirs(fwd, n, half_deg):
    """准星方向 fwd（三维，不必归一）周围 n 发弹丸的方向（单位向量列表）。"""
    import math
    fx, fy, fz = fwd
    l = math.sqrt(fx * fx + fy * fy + fz * fz) or 1.0
    fx, fy, fz = fx / l, fy / l, fz / l
    # 右 = up × f（f 接近竖直时改用 x 轴），上' = f × 右
    rx, ry, rz = fz, 0.0, -fx
    rl = math.sqrt(rx * rx + rz * rz)
    if rl < 1e-6:
        rx, ry, rz, rl = 1.0, 0.0, 0.0, 1.0
    rx, rz = rx / rl, rz / rl
    ux, uy, uz = fy * rz - fz * ry, fz * rx - fx * rz, fx * ry - fy * rx
    out = []
    for fDeg, fTheta in pellet_offsets(n, half_deg):
        t = math.tan(math.radians(fDeg))
        cx, cy = math.cos(fTheta) * t, math.sin(fTheta) * t
        dx, dy, dz = fx + cx * rx + cy * ux, fy + cx * ry + cy * uy, fz + cx * rz + cy * uz
        dl = math.sqrt(dx * dx + dy * dy + dz * dz)
        out.append((dx / dl, dy / dl, dz / dl))
    return out


def cone_contains(center, facing, pos, length, angle_deg, near):
    """cone 形状（水平面）：离中心 near 以内都算；否则在 length 以内且与朝向的夹角不超过半角才算。"""
    import math
    dx, dz = pos[0] - center[0], pos[2] - center[2]
    d = math.sqrt(dx * dx + dz * dz)
    if d <= near:
        return True
    if d > length:
        return False
    fl = math.sqrt(facing[0] ** 2 + facing[2] ** 2)
    if fl < 1e-6:
        return True
    cosv = (dx * facing[0] + dz * facing[2]) / (d * fl)
    return cosv >= math.cos(math.radians(angle_deg / 2.0)) - 1e-9


def node_values(fixed, charge, ratio):
    """某个蓄力比例下节点的全部参数：固定参数 + 按比例插值的参数。两层用同一条公式（客户端见 SkillMath.Value）。"""
    dOut = dict(fixed)
    for sName in charge:
        lo, hi = charge[sName]
        dOut[sName] = lerp(lo, hi, ratio)
    return dOut


def charge_to_wire(ratio):
    return int(round(clamp01(ratio) * CHARGE_SCALE))


def charge_from_wire(value):
    return clamp01(float(value) / CHARGE_SCALE)


def node_id(index):
    """节点号：第 index 个声明的节点（从 0 起）的 m_SID = index，每个节点只建一次（序号 0），节点号 = index << 8。"""
    return index << 8


# ---- 技能的最长时长与超时（docs/skill_from_scratch.md「技能的最长时长与超时」；客户端 SkillTimeout 同一规则） ----
# 两层在技能没收到 End / Halt（技能对象被游戏直接回收、包丢了）时都要收尾：客户端结束施放的表现，逻辑层不再让它阻塞别的技能、关掉位移窗口。
# 收尾的秒数 = @skill(timeout=秒数)；没写（"auto"）时 = max(max_time + SKILL_TIMEOUT_SLACK, SKILL_TIMEOUT_FLOOR)，
# max_time 由 SDK 按节点算出写进 client.json（逻辑层按同一函数算）：节点链各节点的最长时长相加（怪物技能加 backswing），参数取蓄力区间的上端、
# W() 绑定按它的 default 估计、本 mod 的觉醒 / 等级被动修正往变长的方向全算上。时长由玩家按住多久决定的技能（continuous 的 Beam、不自动发射的 Charge）
# max_time 为 None：不超时，跟着技能对象的生命周期（客户端只在技能对象被别的技能占用时收尾）。
SKILL_TIMEOUT_FLOOR = 20.0      # 秒：旧的固定超时（客户端 20 秒）保留为下限
SKILL_TIMEOUT_SLACK = 2.0       # 秒：节点走完到 End 回来之间的余量（网络、节点收尾）
SKILL_MAX_SECONDS = 120.0       # 秒：节点算出的最长时长与 timeout= 的上限（更长的效果用 @state / 形态 / 被动）
JUMP_FALL_ALLOWANCE = 3.0       # 秒：JumpCrash 过最高点之后下落的时长（地形未知，按 30 米左右的落差留）


def check_timeout(where, timeout):
    """@skill(timeout="auto" | 秒数)：返回 None（auto）或秒数（[1, SKILL_MAX_SECONDS]）。"""
    if timeout is None or timeout == 'auto':
        return None
    if not _is_num(timeout) or not 1.0 <= timeout <= SKILL_MAX_SECONDS:
        raise SpecError('%s 的 timeout 必须是 "auto" 或 [1, %d] 内的秒数，实际为 %r' % (where, SKILL_MAX_SECONDS, timeout))
    return float(timeout)


def check_max_time(where, max_time, timeout):
    """节点算出的最长时长超过上限、又没写 timeout= 时报错（写了 timeout= 就在那个时刻收尾，节点没走完也收）。"""
    if timeout is None and max_time is not None and max_time > SKILL_MAX_SECONDS:
        raise SpecError('%s 的节点最长要 %.1f 秒（节点参数取上限、含本 mod 觉醒 / 等级被动的修正），超过上限 %d 秒：缩短节点（Timer 的 time × times 等），'
                        '或写 timeout=秒数（不超过 %d）明确在那个时刻收尾；更长的效果用 @state / 形态' % (where, max_time, SKILL_MAX_SECONDS, SKILL_MAX_SECONDS))


def skill_timeout(max_time, timeout=None):
    """两层的收尾秒数：timeout= 写了秒数就是它；否则 max(max_time + SLACK, FLOOR)；max_time 为 None 返回 None（不超时）。"""
    if timeout is not None:
        return float(timeout)
    if max_time is None:
        return None
    return max(float(max_time) + SKILL_TIMEOUT_SLACK, SKILL_TIMEOUT_FLOOR)


def _time_param_range(sid, node, name, fixed, charge, mods):
    """节点参数可能的 [最小, 最大]：蓄力区间 / W() 的范围 / 固定值，再把修正往两个方向各算到头（修正后的值夹到参数范围）。没有这个参数返回 None。"""
    if name in charge:
        lo, hi = float(min(charge[name])), float(max(charge[name]))
    else:
        v = fixed.get(name)
        if isinstance(v, dict) and 'w' in v:
            lo = hi = float(v['default'])         # W()：武器属性构建时不知道，按取不到属性时的值估计（时长受它影响的只有 RayCast 的弹速 / 射程）
        elif _is_num(v):
            lo = hi = float(v)
        else:
            return None
    sParam = '%s.%s' % (node, name)
    lMine = [m for m in mods or () if m.get('target') == 'skill' and m.get('id') == sid and m.get('param') == sParam]
    if lMine:
        fAddHi = sum(max(0.0, max(m['add'])) for m in lMine)
        fAddLo = sum(min(0.0, min(m['add'])) for m in lMine)
        fMulHi = fMulLo = 1.0
        for m in lMine:
            fMulHi *= max(1.0, max(m['mul']))
            fMulLo *= min(1.0, min(m['mul']))
        fMin, fMax = lMine[0]['min'], lMine[0]['max']
        hi = max(hi, min(max(hi * fMulHi + fAddHi, fMin), fMax))
        lo = min(lo, min(max(lo * fMulLo + fAddLo, fMin), fMax))
    return lo, hi


def node_max_seconds(sid, node, kind, fixed, charge=None, mods=()):
    """一个节点最长活多久（秒）；时长由玩家按住多久决定（Beam、不自动发射的 Charge）返回 None。"""
    charge = charge or {}

    def rng(name):
        return _time_param_range(sid, node, name, fixed, charge, mods)

    def hi(name, default=0.0):
        r = rng(name)
        return default if r is None else r[1]

    def lo(name, default=1.0):
        r = rng(name)
        return max(0.01, default if r is None else r[0])

    if kind == 'WinkPos':
        return hi('distance') * max(1.0, hi('air_distance_scale', 1.0)) / (lo('speed', 20.0) * min(1.0, lo('air_speed_scale', 1.0)))
    if kind == 'JumpAttack':
        return hi('time', 0.5) * max(1.0, hi('air_distance_scale', 1.0)) / min(1.0, lo('air_speed_scale', 1.0))
    if kind == 'JumpCrash':
        return 2.0 * hi('up_speed', 9.0) / GAME_GRAVITY + JUMP_FALL_ALLOWANCE
    if kind == 'RayCast':
        return hi('distance', 60.0) / lo('speed', RAY_HITSCAN)
    if kind == 'Projectile':
        return hi('fuse', 3.0)
    if kind in ('Timer', 'Custom'):
        return hi('time') * (hi('times', 1.0) if kind == 'Timer' else 1.0)
    if kind == 'MonsterDash':
        fTime = hi('time', 0.0)
        return (fTime if fTime > 0 else hi('max_distance', 30.0) / lo('speed', 15.0)) + hi('slide', 0.25)
    if kind == 'Charge':
        bModded = any(m.get('id') == sid and m.get('param') == '%s.auto_end' % node for m in mods or ())
        return hi('interval', 0.1) * hi('max_level', 10.0) if fixed.get('auto_end') and not bModded else None
    if kind == 'Beam':
        return None
    return 0.0


def skill_max_seconds(sid, nodes, backswing=0.0, mods=()):
    """技能最长多久（秒，两位小数）：nodes = [(节点名, 原语, fixed, charge)]（节点依次运行，相加）；有按住决定时长的节点返回 None。
    mods：觉醒 / 等级被动的修正项（check_mods 的规范形式，只看 target=skill、id=sid 的）。"""
    fTotal = float(backswing or 0.0)
    for sName, sKind, dFixed, dCharge in nodes:
        f = node_max_seconds(sid, sName, sKind, dFixed, dCharge, mods)
        if f is None:
            return None
        fTotal += f
    return round(fTotal, 2)


# ---- 觉醒（@awaken）对技能 / 资源参数的修正：两层同一套规则与公式（客户端 AwakenMath） ----
# 修正项：{"skill": 技能 SID, "param": "节点名.参数" 或技能级参数, "add": …, "mul": …} 或 {"resource": 资源 id, "param": "gain", …}
# add / mul 可以是一个数（每级相同）或每级一个数的列表（长度 = max_level）。同一参数的多条修正：mul 连乘、add 相加；
# 修正后的值 = 基础值 × mul + add，再夹到该参数的合法范围（整数参数四舍六入五成双取整）。基础值是声明值（节点参数先按蓄力插值）。
AWAKEN_MAX_LEVEL = 3
AWAKEN_LEVELS = (1, 3)       # 觉醒最多几级只能是 1 或 3：客户端选择面板每个选项只有 3 个等级槽，2 级时动画按 3 级播（原版 320 行只有这两种）
# 觉醒（@awaken）与英雄等级被动（@grade）的号段：被动号段 18500–19999（原版 16794–20010 整段没有技能号；网络里技能号 2 字节、< 32768）。
# 不与 @skill 共用 9001–9999：那一段留给玩家可施放的技能（客户端 SKillID2SkillType 只对它取禁止类型）。加载器 AwakenMath.SidMin/Max 同值
AWAKEN_SID_MIN = 18500
AWAKEN_SID_MAX = 19999
SKILL_MOD_PARAMS = {          # 技能级参数 -> (类型, 范围)。cooldown / charges 落在逻辑层技能属性上（随属性包同步给客户端），其余只在客户端用。
    # interval（UseInterval）不开放：它不在网络属性表里，改了以后游戏下发属性时 KeyError（cl_netattr.py:394）
    'cooldown': ('float', (0.1, 600.0)),
    'charges': ('int', (1, 20)),
    'charge_time': ('float', (0.05, 10.0)),
    'hold_move_scale': ('float', (0.05, 1.0)),
}
RESOURCE_MOD_PARAMS = {'gain': ('float', (0.0, 1000.0))}     # 资源获取速度（damage / kill 两种来源同乘），只在逻辑层


def mod_param_spec(param, kinds_of):
    """技能参数路径 -> (类型, (lo, hi))；不认识返回 None。kinds_of：{节点名: 原语种类}。"""
    if param in SKILL_MOD_PARAMS:
        return SKILL_MOD_PARAMS[param]
    if param.startswith('aim.'):
        o = AIM.get(param[4:])
        return (o[0], o[2]) if o is not None and o[0] in ('float', 'int') else None
    if param.count('.') != 1:
        return None
    sNode, sName = param.split('.')
    sKind = (kinds_of or {}).get(sNode)
    if sKind is None:
        return None
    o = dict(PRIMITIVES.get(sKind, {}), **NODE_COMMON).get(sName)
    if o is not None and o[0] == 'bool':
        return ('bool', (0.0, 1.0))         # 布尔参数按 0 / 1 修正：add -1 关掉、+1 打开（夹到 [0, 1]，>= 0.5 为真；客户端 SkillMath.FlagMine 同一规则）
    return (o[0], o[3]) if o is not None and o[0] in ('float', 'int') else None


def _mod_series(where, name, v, n, default):
    if v is None:
        return [default] * n
    if _is_num(v):
        return [float(v)] * n
    if isinstance(v, (list, tuple)) and len(v) == n and all(_is_num(x) for x in v):
        return [float(x) for x in v]
    raise SpecError('%s 的 %s 必须是一个数或 %d 个数（每级一个），实际为 %r' % (where, name, n, v))


def check_mods(where, mods, max_level, kinds_of_skill, resources=None):
    """校验并规范化觉醒的修正表。kinds_of_skill(技能 SID) -> {节点名: 原语种类}，不是 @skill 时返回 None；
    resources：可用的资源 id 集合（None = 不核对）。返回 [{target, id, param, add[], mul[], type, min, max}]。"""
    if mods is None:
        return []
    if not isinstance(mods, (list, tuple)):
        raise SpecError('%s 的 mods 必须是修正项列表' % where)
    out = []
    for i, m in enumerate(mods):
        w = '%s 的 mods[%d]' % (where, i)
        if not isinstance(m, dict) or 'param' not in m or (('skill' in m) == ('resource' in m)):
            raise SpecError('%s 必须是 {"skill": SID 或 "resource": id, "param": …, "add" / "mul": …}' % w)
        extra = sorted(set(m) - set(['skill', 'resource', 'param', 'add', 'mul']))
        if extra:
            raise SpecError('%s 有不认识的键 %s' % (w, ', '.join(extra)))
        if 'add' not in m and 'mul' not in m:
            raise SpecError('%s 至少要写 add 或 mul' % w)
        sParam = m['param']
        if not isinstance(sParam, str):
            raise SpecError('%s 的 param 必须是字符串' % w)
        if 'skill' in m:
            sid = m['skill']
            if not isinstance(sid, int) or isinstance(sid, bool):
                raise SpecError('%s 的 skill 必须是技能 SID' % w)
            kinds = kinds_of_skill(sid)
            if kinds is None:
                raise SpecError('%s 的技能 %r 不是 @skill 声明的技能' % (w, sid))
            spec = mod_param_spec(sParam, kinds)
            if spec is None:
                raise SpecError('%s：技能 %d 没有可修正的数值参数 %r（"节点名.参数"，或 %s，或 aim.<参数>；节点：%s）'
                                % (w, sid, sParam, ' / '.join(sorted(SKILL_MOD_PARAMS)), ' / '.join(sorted(kinds))))
            sTarget, oId = 'skill', sid
        else:
            oId = m['resource']
            if not isinstance(oId, str) or (resources is not None and oId not in resources):
                raise SpecError('%s 的资源 %r 没有声明' % (w, oId))
            spec = RESOURCE_MOD_PARAMS.get(sParam)
            if spec is None:
                raise SpecError('%s：资源只能修正 %s' % (w, ' / '.join(sorted(RESOURCE_MOD_PARAMS))))
            sTarget = 'resource'
        lAdd = _mod_series(w, 'add', m.get('add'), max_level, 0.0)
        lMul = _mod_series(w, 'mul', m.get('mul'), max_level, 1.0)
        if any(x < 0 for x in lMul):
            raise SpecError('%s 的 mul 不能是负数' % w)
        out.append({'target': sTarget, 'id': oId, 'param': sParam, 'add': lAdd, 'mul': lMul,
                    'type': spec[0], 'min': float(spec[1][0]), 'max': float(spec[1][1])})
    return out


def mod_totals(entries):
    """entries：[(修正项, 等级 1..)]（等级 <= 0 的跳过）-> {(target, id, param): [add, mul, type, min, max]}。"""
    out = {}
    for m, lvl in entries:
        if lvl <= 0:
            continue
        k = min(lvl, len(m['add'])) - 1
        key = (m['target'], m['id'], m['param'])
        t = out.get(key)
        if t is None:
            t = out[key] = [0.0, 1.0, m['type'], m['min'], m['max']]
        t[0] += m['add'][k]
        t[1] *= m['mul'][k]
    return out


def mod_value(value, total):
    """total = mod_totals 的一项（None 表示没有修正）：基础值 × mul + add，夹到范围，整数参数取整。"""
    if total is None:
        return value
    add, mul, typ, lo, hi = total
    v = float(value) * mul + add
    if v < lo:
        v = lo
    if v > hi:
        v = hi
    if typ == 'int':
        return int(round(v))
    if typ == 'bool':
        return v >= 0.5
    return v


# ---- 武器技能：@skill(kind="shoot" | "charge" | "continuous") 与 @weapon(template=...)（docs/weapon_fire.md） ----
# 输入、射速、弹药、换弹、开镜交给原版：武器行 ItemSkillInfo[槽].HitSkillType 选原版射击方式类（客户端 SkillSlotBase.createAttInfo），
# 它按住 / 松开时调 SkillManager.InitSkill(技能号)；技能本身（这里生成的节点图）只管"一次射击"的表现与命中。
SKILL_KINDS = ('active', 'shoot', 'charge', 'continuous')
WEAPON_KINDS = ('shoot', 'charge', 'continuous')
# 客户端 createAttInfo 认得的全部 HitSkillType（IDA SkillSlotBase$$createAttInfo 的字符串分支；写错得到 null：武器能拿起但开不了火）。
# TRIGGER_ALLBULLET 有常量与类，但工厂里没有这一支，不在内
TRIGGERS = ('TRIGGER_SINGLE', 'TRIGGER_AUTO', 'TRIGGER_CLICKAUTO', 'TRIGGER_CONTINUE', 'TRIGGER_AUTO_CONTINUE', 'TRIGGER_CAN_BREAK_SHOOT',
            'TRIGGER_SINGLE_CHARGE', 'TRIGGER_AUTO_CHARGE', 'TRIGGER_DOWN_UP', 'TRIGGER_UP_FIRE', 'TRIGGER_DOWN_SAVE', 'TRIGGER_FLYSWORD',
            'TRIGGER_AUTOFIRE', 'TRIGGER_QTEATT', 'TRIGGER_DUALBLADES', 'TRIGGER_TWICE_AUTO', 'TRIGGER_TWICE_SINGLE')
# 平台的从零武器技能能配的射击方式：每按一次（或按住时按射速重复）调一次 InitSkill 的那些。
# 其余（DOWN_SAVE / FLYSWORD / QTEATT / DUALBLADES / TWICE_* / AUTOFIRE / CAN_BREAK_SHOOT）带专属组件或特例，暂不开放
KIND_TRIGGERS = {
    'shoot': ('TRIGGER_SINGLE', 'TRIGGER_AUTO', 'TRIGGER_CLICKAUTO', 'TRIGGER_UP_FIRE', 'TRIGGER_DOWN_UP'),
    'charge': ('TRIGGER_SINGLE_CHARGE', 'TRIGGER_AUTO_CHARGE'),          # ASSingleChargeShoot / ASAutoChargeShoot：松开时通知 ChargeCartoon
    'continuous': ('TRIGGER_CONTINUE', 'TRIGGER_AUTO_CONTINUE'),          # ASContinueShoot：按住期间一个技能对象，松开写 ShootEnd
}
KIND_PF_TYPE = {'shoot': 'PF_TYPE_SHOOT', 'charge': 'PF_TYPE_CHARGE', 'continuous': 'PF_TYPE_CONSHOOT'}   # attackdata.PerformType / 逻辑层 m_PFType
KIND_BASE = {'shoot': 'CPerform', 'charge': 'CChargePerform', 'continuous': 'CContinuousPerform'}          # cl_perform.attack 里的基类
KIND_FIRST_NODE = {'charge': 'Charge', 'continuous': 'Beam'}     # 这两种的第一个节点必须是它（也只能是第一个节点）
WEAPON_CHECK_FORBID = 1001          # FORBID_ATTACK：开火的禁止类型（原版武器技能 m_CheckForbid / attackdata.FobidType）
WEAPON_FORBID_RULE = 0
MAX_TRAJECTORY = 30                 # per_trajectory 每次最多建几条节点链（两层同值）
# 武器技能里不许写的 @skill 参数（输入、冷却归原版射击方式类与武器的 AttSpeed）：名字 -> 视为没写时的值
WEAPON_FORBIDDEN_META = {'key': None, 'cooldown': None, 'hold': False, 'charge_time': 1.0, 'charges': 1, 'interval': 0.0, 'cost': None,
                         'aim': None, 'blocking': True, 'cancel_by': None, 'hold_move_scale': 1.0, 'icon': None}
# W("属性")：节点参数绑定到武器属性。名字 -> 客户端 STR_ENUM.INFO_PROP_LIST 的编号（CArgBase.GetSkillItemAttr）；逻辑层读 skill.m_Cache[名字]。
# AttDis 在客户端走 CArgBase.GetWeaponAttDis（原版 Cartoon900201 的取法），逻辑层 cl_action.GetWeaponAttDis = m_Cache['AttDis']
W_ATTRS = {'Pierce': 32, 'BulletSpeed': 20, 'AttDis': 19, 'Radius': 15, 'Trajectory': 28, 'MultipleExplodeCnt': 66}


def visual_ok(v):
    import re
    if not isinstance(v, str):
        return False
    if v == '' or v in GFMOD_VISUALS or (v.startswith('Res/') and len(v) > 4):
        return True
    m = re.match(r'^mod:([A-Za-z0-9_./-]+\.bundle)#([A-Za-z0-9_ .-]+)$', v)
    return bool(m) and '..' not in m.group(1).split('/') and not m.group(1).startswith('/')


def mod_bundle_of(v):
    """'mod:<相对路径>.bundle#<资源名>' -> (相对路径, 资源名)；不是这种写法返回 None。"""
    if not isinstance(v, str) or not v.startswith('mod:') or '#' not in v:
        return None
    sPath, sAsset = v[4:].split('#', 1)
    return sPath, sAsset


def as_w(v):
    """W(...) 的规范形式 {"w": 属性, "scale", "add", "default"}；不是 W 绑定返回 None。运行时的 W 对象带 _gf_w，SDK 解析出来的是 dict。"""
    d = getattr(v, '_gf_w', None)
    if d is None and isinstance(v, dict) and 'w' in v:
        d = v
    return dict(d) if d is not None else None


def check_w(where, name, spec, w):
    """校验一个 W 绑定，返回带好取值规则的 dict：{"w", "scale", "add", "default", "min", "max", "int"}（两层按 w_value 算）。"""
    sType, oDefault, _, oRange = spec
    if sType not in ('float', 'int'):
        raise SpecError('%s 的 %s 不是数值参数，不能绑定武器属性' % (where, name))
    extra = sorted(set(w) - set(['w', 'scale', 'add', 'default']))
    if extra:
        raise SpecError('%s 的 %s = W(...) 有不认识的参数 %s' % (where, name, ', '.join(extra)))
    sAttr = w.get('w')
    if sAttr in W_DERIVED and sAttr not in W_ATTRS:
        raise SpecError('%s 的 %s = W(%r)：能绑定的武器属性只有 %s；%s 是逻辑层的伤害量，只能写在节点的 damage 里（damage = W("%s", scale=…)）'
                        % (where, name, sAttr, ' / '.join(sorted(W_ATTRS)), sAttr, sAttr))
    if sAttr not in W_ATTRS:
        raise SpecError('%s 的 %s = W(%r)：能绑定的武器属性只有 %s' % (where, name, sAttr, ' / '.join(sorted(W_ATTRS))))
    fScale, fAdd, oDef = w.get('scale', 1.0), w.get('add', 0.0), w.get('default')
    for sKey, v in (('scale', fScale), ('add', fAdd)):
        if not _is_num(v):
            raise SpecError('%s 的 %s = W(...) 的 %s 必须是数字' % (where, name, sKey))
    if oDef is not None and not _is_num(oDef):
        raise SpecError('%s 的 %s = W(...) 的 default 必须是数字' % (where, name))
    lo, hi = oRange
    if oDef is None:
        oDef = oDefault if oDefault is not None else lo
    oDef = min(max(float(oDef), lo), hi)
    return {'w': sAttr, 'scale': float(fScale), 'add': float(fAdd), 'default': oDef, 'min': float(lo), 'max': float(hi),
            'int': sType == 'int'}


def w_value(binding, raw):
    """绑定武器属性的参数值：属性值 × scale + add（属性取不到时用 default），夹到参数范围，整数参数四舍六入五成双取整。客户端 SkillMath.WValue 同一公式。"""
    v = binding['default'] if raw is None else float(raw) * binding['scale'] + binding['add']
    v = min(max(v, binding['min']), binding['max'])
    return int(round(v)) if binding['int'] else float(v)


def resolve_w(values, read_attr):
    """values 里的 W 绑定换成数值：read_attr(属性名) -> 数值或 None。返回新的 dict。"""
    out = dict(values)
    for k in sorted(out):
        b = out[k]
        if isinstance(b, dict) and 'w' in b:
            try:
                raw = read_attr(b['w'])
            except Exception:
                raw = None
            out[k] = w_value(b, raw)
    return out


SKILL_CATEGORIES = ('skill', 'career')      # @skill(category=)：career = 算作英雄的主要技能（职业技能、E）；见 runtime/gfmod/_category.py、docs/skill_category.md


def check_category(where, category, kind='active'):
    if category not in SKILL_CATEGORIES:
        raise SpecError('%s 的 category 必须是 %s 之一，写的是 %r' % (where, ' / '.join(SKILL_CATEGORIES), category))
    if kind in WEAPON_KINDS and category != 'skill':
        raise SpecError('%s：category=%r 只用于 kind="active"（武器技能由武器驱动）' % (where, category))
    return category


def check_kind(where, kind):
    if kind not in SKILL_KINDS:
        raise SpecError('%s 的 kind 必须是 %s 之一，实际为 %r' % (where, ' / '.join(SKILL_KINDS), kind))
    return kind


def check_trigger(where, trigger, kind=None):
    """武器槽的 trigger（HitSkillType）：必须是客户端认得的值；槽里放的是平台的武器技能时还要与它的 kind 相配。"""
    if trigger not in TRIGGERS:
        raise SpecError('%s 的 trigger %r 不是客户端认得的射击方式（可用 %s）' % (where, trigger, ' / '.join(TRIGGERS)))
    if kind in KIND_TRIGGERS and trigger not in KIND_TRIGGERS[kind]:
        raise SpecError('%s 的 trigger %s 不能驱动 kind="%s" 的技能（可用 %s）' % (where, trigger, kind, ' / '.join(KIND_TRIGGERS[kind])))
    return trigger


def node_casting(kind, index, host='hero', casting=None):
    """节点 Init 的 casting 参数（两层同值）：英雄技能都是 1（施放期间人处于施法状态）；射击每发是 0（原版 p9002）；
    蓄力 / 持续的第一个节点是 1（原版 p9505 / p9402），其后是 0。怪物技能按节点的 casting 参数（缺省见 MONSTER_CASTING）。"""
    if host == 'monster':
        return 1 if casting else 0
    if kind == 'active':
        return 1
    if kind in ('charge', 'continuous') and index == 0:
        return 1
    return 0


def fan_index(kind):
    """per_trajectory 从哪个节点开始按弹丸数分成多条链：射击从第一个节点；蓄力从 Charge 之后的那个（原版 9505 在松开时按弹丸数建箭）。"""
    return 1 if kind == 'charge' else 0


def trajectory_count(n):
    """弹丸数（游戏的 GetTrajectory）-> 实际建的链数：至少 1 条、至多 MAX_TRAJECTORY 条（两层同一规则）。"""
    try:
        n = int(n)
    except (TypeError, ValueError):
        n = 1
    return max(1, min(MAX_TRAJECTORY, n))


def check_weapon_meta(where, kind, meta):
    """武器技能不许写的 @skill 参数（meta 里没写或等于缺省值才行）。"""
    for sKey in sorted(WEAPON_FORBIDDEN_META):
        v = meta.get(sKey, WEAPON_FORBIDDEN_META[sKey])
        if v != WEAPON_FORBIDDEN_META[sKey]:
            raise SpecError('%s：kind="%s" 的武器技能不能写 %s（输入、冷却由武器的射击方式与 AttSpeed 决定）' % (where, kind, sKey))


def check_weapon_skill(where, kind, meta, nodes, per_trajectory):
    """武器技能（kind != active）的整体规则。meta：@skill 的参数；nodes：[(节点名, 原语, fixed, charge)]。"""
    check_weapon_meta(where, kind, meta)
    if not isinstance(per_trajectory, bool):
        raise SpecError('%s 的 per_trajectory 必须是 True / False' % where)
    sFirst = KIND_FIRST_NODE.get(kind)
    for i, (sName, sKind, dFixed, dCharge) in enumerate(nodes):
        if sKind in ('Charge', 'Beam') and (i != 0 or KIND_FIRST_NODE.get(kind) != sKind):
            raise SpecError('%s 的节点 %s：%s 只能作为 kind="%s" 技能的第一个节点' % (where, sName, sKind, 'charge' if sKind == 'Charge' else 'continuous'))
        if sKind in ('WinkPos', 'JumpCrash', 'JumpAttack'):
            raise SpecError('%s 的节点 %s：武器技能不能用位移原语 %s' % (where, sName, sKind))
        if dCharge and (kind != 'charge' or i == 0):
            raise SpecError('%s 的节点 %s：只有 kind="charge" 技能里 Charge 之后的节点能写 charge（按蓄力等级插值）' % (where, sName))
        if sKind == 'RayCast' and dFixed.get('pellets', 1) != 1 and per_trajectory:
            raise SpecError('%s 的节点 %s：per_trajectory 与 pellets 不能同时用（弹丸数由武器的 Trajectory 决定）' % (where, sName))
    if sFirst is not None and (not nodes or nodes[0][1] != sFirst):
        raise SpecError('%s：kind="%s" 的第一个节点必须是 node.%s' % (where, kind, sFirst))
    if per_trajectory and kind == 'continuous':
        raise SpecError('%s：kind="continuous" 不能用 per_trajectory' % where)
    if per_trajectory and len(nodes) <= fan_index(kind):
        raise SpecError('%s：per_trajectory 需要 Charge 之后还有节点' % where)


def check_active_nodes(where, nodes):
    """英雄技能（kind=active）里不能出现的东西：Charge / Beam 节点、W(...) 绑定。"""
    for sName, sKind, dFixed, dCharge in nodes:
        if sKind in ('Charge', 'Beam'):
            raise SpecError('%s 的节点 %s：%s 只能用在武器技能（kind="%s"）里' % (where, sName, sKind, 'charge' if sKind == 'Charge' else 'continuous'))
        for k in sorted(dFixed):
            if isinstance(dFixed[k], dict) and 'w' in dFixed[k]:
                raise SpecError('%s 的节点 %s：%s = W(...) 只能用在武器技能里（英雄技能没有"当前武器"）' % (where, sName, k))


# ---- @weapon(template=...)：从零生成武器数据，原版武器只当外形 / 动作模板 ----
WEAPON_TEMPLATES = {'rifle': 1002, 'shotgun': 1201, 'hand_cannon': 1205, 'grenade_launcher': 1404, 'beam': 1402, 'bow': 1505,
                    'charge_cannon': 1406}
AMMO_TYPES = {'standard': 4502, 'large': 4503, 'special': 4504}
RELOAD_SKILL = 1003                 # 原版通用的换弹技能（fillbullet/p1003：一个 FillTime 的 Timer）
DUAL_RELOAD_SKILL = 1004
# m_ItemAttr：键 -> 缺省值（None = 必填）。Att 是 100% 武器伤害的基数（WeaponDamage 的 Att 百分比乘它），AttSpeed 是每 100 秒的射击次数
WEAPON_STATS = {'Att': None, 'AttSpeed': None, 'CrazyEff': 20000, 'Trajectory': 100, 'ThumpProb': 0, 'Radius': 0, 'UnwieldTime': 10,
                'WieldTime': 30, 'LuckyHit': 0, 'MultipleExplodeCnt': 0, 'AIAttSpeed': None, 'Pierce': 1, 'BulletSpeed': 150, 'AttDis': 100,
                'ReduceDis': 15, 'MaxReducePercent': 80, 'Accuracy': 0, 'Stability': 0, 'DebuffProb': 0}
FIRE_SLOT_KEYS = ('skill', 'trigger', 'burst', 'burst_interval', 'name')


def check_template(where, template):
    """template：原版武器号（1001–1999）或 WEAPON_TEMPLATES 里的类型名；返回武器号。"""
    if isinstance(template, str):
        if template not in WEAPON_TEMPLATES:
            raise SpecError('%s 的 template %r 不是已知的类型名（可用 %s，或直接写原版武器号）' % (where, template, ' / '.join(sorted(WEAPON_TEMPLATES))))
        return WEAPON_TEMPLATES[template]
    if not isinstance(template, int) or isinstance(template, bool) or not 1001 <= template <= 1999:
        raise SpecError('%s 的 template 必须是原版武器号（1001–1999）或类型名，实际为 %r' % (where, template))
    return template


def check_stats(where, stats):
    """stats -> 完整的 m_ItemAttr（没写的取平台缺省值，不取模板的）。"""
    if not isinstance(stats, dict):
        raise SpecError('%s 的 stats 必须是 {属性: 值}（必填 Att / AttSpeed）' % where)
    for k in sorted(stats):
        if k not in WEAPON_STATS:
            raise SpecError('%s 的 stats 有未知属性 %r（可用 %s）' % (where, k, ' / '.join(sorted(WEAPON_STATS))))
        if not _is_num(stats[k]) or stats[k] < 0:
            raise SpecError('%s 的 stats[%r] 必须是非负数' % (where, k))
    out = {}
    for k in sorted(WEAPON_STATS):
        v = stats.get(k, WEAPON_STATS[k])
        if v is None and k == 'AIAttSpeed':
            v = stats.get('AttSpeed')
        if v is None:
            raise SpecError('%s 的 stats 必须写 %s' % (where, k))
        out[k] = v
    if out['AttSpeed'] <= 0:
        raise SpecError('%s 的 stats.AttSpeed 必须大于 0（每 100 秒的射击次数）' % where)
    if out['Trajectory'] < 100:
        raise SpecError('%s 的 stats.Trajectory 至少 100（100 = 每次一发）' % where)
    return out


def check_ammo(where, ammo):
    """ammo -> {"type": 子弹号, "clip": 弹匣, "reload_time": 秒}。"""
    if not isinstance(ammo, dict):
        raise SpecError('%s 的 ammo 必须是 {"type": standard|large|special, "clip": 弹匣, "reload_time": 秒}' % where)
    extra = sorted(set(ammo) - set(['type', 'clip', 'reload_time']))
    if extra:
        raise SpecError('%s 的 ammo 有不认识的键 %s' % (where, ', '.join(extra)))
    sType = ammo.get('type', 'standard')
    iType = AMMO_TYPES.get(sType, sType)
    if iType not in AMMO_TYPES.values():
        raise SpecError('%s 的 ammo.type 必须是 %s（或子弹号 4502/4503/4504）' % (where, ' / '.join(sorted(AMMO_TYPES))))
    iClip = ammo.get('clip')
    if not isinstance(iClip, int) or isinstance(iClip, bool) or not 1 <= iClip <= 999:
        raise SpecError('%s 的 ammo.clip 必须是 1–999 的整数' % where)
    fReload = ammo.get('reload_time', 1.5)
    if not _is_num(fReload) or not 0.1 <= fReload <= 20:
        raise SpecError('%s 的 ammo.reload_time 必须是 [0.1, 20] 秒' % where)
    return {'type': iType, 'clip': iClip, 'reload_time': float(fReload)}


def check_fire(where, fire, kind_of_skill):
    """fire={槽: {"skill", "trigger", "burst", "burst_interval", "name"}} -> 规范化的槽表。kind_of_skill(SID) -> 平台技能的 kind 或 None（原版技能）。"""
    if not isinstance(fire, dict) or not fire:
        raise SpecError('%s 的 fire 必须是非空的 {槽号: {"skill": SID, "trigger": …}}' % where)
    out = {}
    for iSlot in sorted(fire):
        w = '%s 的 fire[%r]' % (where, iSlot)
        if not isinstance(iSlot, int) or isinstance(iSlot, bool) or not 0 <= iSlot <= 3:
            raise SpecError('%s：槽号必须是 0–3 的整数' % w)
        d = fire[iSlot]
        if not isinstance(d, dict) or 'skill' not in d or 'trigger' not in d:
            raise SpecError('%s 必须是 {"skill": SID, "trigger": "TRIGGER_…"}' % w)
        extra = sorted(set(d) - set(FIRE_SLOT_KEYS))
        if extra:
            raise SpecError('%s 有不认识的键 %s' % (w, ', '.join(extra)))
        iSkill = d['skill']
        if not isinstance(iSkill, int) or isinstance(iSkill, bool):
            raise SpecError('%s 的 skill 必须是技能 SID' % w)
        sKind = kind_of_skill(iSkill)
        if sKind == 'active':
            raise SpecError('%s：技能 %d 是英雄技能（kind="active"），武器槽要用 kind="shoot" / "charge" / "continuous" 的 @skill' % (w, iSkill))
        sTrigger = check_trigger(w, d['trigger'], sKind)
        iBurst = d.get('burst', 1)
        if not isinstance(iBurst, int) or isinstance(iBurst, bool) or not 1 <= iBurst <= 20:
            raise SpecError('%s 的 burst 必须是 1–20 的整数（连发数）' % w)
        fGap = d.get('burst_interval', 0.0)
        if not _is_num(fGap) or not 0 <= fGap <= 5:
            raise SpecError('%s 的 burst_interval 必须是 [0, 5] 秒' % w)
        sName = d.get('name', '')
        if not isinstance(sName, str):
            raise SpecError('%s 的 name 必须是字符串（射击模式名）' % w)
        out[iSlot] = {'skill': iSkill, 'trigger': sTrigger, 'burst': iBurst, 'burst_interval': float(fGap), 'name': sName}
    return out


def burst_cd(burst_interval):
    """连发间隔（秒）-> 客户端 ItemSkillInfo.ContCD（1/100 秒）与逻辑层 AttPerform 的 RepeatCold（= ContCD × 25，原版 1002：8 / 200、5 / 125）。"""
    iCont = int(round(burst_interval * 100))
    return iCont, iCont * 25


# ---- 按主武器的输出结算伤害：节点 damage 的声明式写法与推导量 W("ShotDamage") / W("DPS")（docs/skill_from_scratch.md "命中按什么结算"） ----
# damage 还可以写成 {"kind": "weapon" | "skill", "base": "att" | "shot" | "dps" | "skill", "scale": 倍数, "fallback": 倍数}，
# 或简写 W("Att" | "ShotDamage" | "DPS", scale=倍数)（= {"kind": "weapon", "base": …, "scale": …}）。这时作者在 Hit 里写 cls.deal(skill)（或 cls.deal(skill, 倍率)），
# 不写 Hit 时平台在每次命中自动结算：这一下 = 底数 × scale ×（霰弹）1 / 声明的弹丸数 × 距离衰减 × 倍率。
#   base：att = 武器一发子弹的伤害（物品属性 Att：等级成长 + 铭刻 / 秘卷的属性修正，原版 WeaponDamage 100% 的底数）；shot = 一枪（Att × 弹道数）；
#         dps = 每秒输出（一枪 × 每秒枪数，射速按逻辑层原版公式）；skill = 技能自己的 Att（m_BaseAttrData）。
#   fallback：没有可用的主武器（没拿、基础武器位、不造成伤害的武器、形态开始时那把已不在）时，底数 = 技能自己的 Att × fallback。
#   推导量只在逻辑层算（伤害只在逻辑层结算），所以只能写在 damage 里：绑到客户端也用的节点参数上两层就不是同一个值了，校验时拦下。
DAMAGE_KINDS = ('skill', 'weapon')
DAMAGE_BASES = ('att', 'shot', 'dps', 'skill')
WEAPON_BASES = ('att', 'shot', 'dps')
W_DERIVED = {'Att': 'att', 'ShotDamage': 'shot', 'DPS': 'dps'}      # 推导量（W 写法）-> base
BASE_KEY = {'att': 'Att', 'shot': 'ShotDamage', 'dps': 'DPS'}       # base -> weapon_output 的键
DAMAGE_KEYS = ('kind', 'base', 'scale', 'fallback')
DAMAGE_SCALE_MAX = 1000.0
GAME_FRAME = 25             # 逻辑层每秒帧数（cl_only.GAME_FRAME）
GAME_FRAME_TIME = 4         # 每帧 1/100 秒数（cl_only.GAME_FRAME_TIME = 100 // GAME_FRAME）


def check_damage(where, v):
    """节点的 damage：'skill' / 'weapon'（原有写法，伤害数由作者给）原样返回；声明式写法返回 {"kind", "base", "scale", "fallback"}。"""
    if isinstance(v, str):
        if v not in DAMAGE_KINDS:
            raise SpecError('%s 的 damage 必须是 %s 之一，或 {"kind", "base", "scale"}，实际为 %r' % (where, ' / '.join(DAMAGE_KINDS), v))
        return v
    w = as_w(v)
    if w is not None:
        sAttr = w.get('w')
        if sAttr not in W_DERIVED:
            raise SpecError('%s 的 damage = W(%r)：伤害只能按 %s 定量' % (where, sAttr, ' / '.join('W("%s")' % k for k in sorted(W_DERIVED))))
        for sKey in ('add', 'default'):
            if w.get(sKey) not in (None, 0, 0.0):
                raise SpecError('%s 的 damage = W(...) 不能写 %s（没有主武器时的底数用 {"base": …, "fallback": 倍数}）' % (where, sKey))
        v = {'kind': 'weapon', 'base': W_DERIVED[sAttr], 'scale': w.get('scale', 1.0)}
    if not isinstance(v, dict):
        raise SpecError('%s 的 damage 必须是 %s、{"kind", "base", "scale", "fallback"} 或 W("DPS", scale=…)，实际为 %r'
                        % (where, ' / '.join(DAMAGE_KINDS), v))
    extra = sorted(set(v) - set(DAMAGE_KEYS))
    if extra:
        raise SpecError('%s 的 damage 有不认识的键 %s（可用 %s）' % (where, ', '.join(map(str, extra)), ' / '.join(DAMAGE_KEYS)))
    sKind = v.get('kind', 'weapon')
    if sKind not in DAMAGE_KINDS:
        raise SpecError('%s 的 damage.kind 必须是 %s 之一，实际为 %r' % (where, ' / '.join(DAMAGE_KINDS), sKind))
    sBase = v.get('base')
    if sBase not in DAMAGE_BASES:
        raise SpecError('%s 的 damage.base 必须是 %s 之一，实际为 %r' % (where, ' / '.join(DAMAGE_BASES), sBase))
    out = {'kind': sKind, 'base': sBase}
    for sKey, bOpen in (('scale', True), ('fallback', False)):
        x = v.get(sKey, 1.0)
        if not _is_num(x) or x < 0 or (bOpen and x == 0) or x > DAMAGE_SCALE_MAX:
            raise SpecError('%s 的 damage.%s 必须是 %s0, %g] 内的数，实际为 %r' % (where, sKey, '(' if bOpen else '[', DAMAGE_SCALE_MAX, x))
        out[sKey] = float(x)
    return out


def damage_spec(v):
    """声明式 damage（dict）；字符串写法返回 None。"""
    return v if isinstance(v, dict) else None


def damage_kind(v):
    """命中怎么结算：'skill'（PerformDamage）/ 'weapon'（WeaponDamage）。"""
    return v.get('kind', 'weapon') if isinstance(v, dict) else (v or 'skill')


def damage_from_weapon(v):
    """伤害数按主武器的输出定量（声明式，base = att / shot / dps）。"""
    return isinstance(v, dict) and v.get('base') in WEAPON_BASES


def damage_uses_weapon(v):
    """技能缓存要不要带上主武器（m_UseCurWeapon）：按武器伤害结算，或按武器输出定量。"""
    return damage_kind(v) == 'weapon' or damage_from_weapon(v)


def weapon_output(att, trajectory, att_speed, repeat_cnt=1, repeat_cold=0):
    """武器的输出（游戏内部伤害数）；不造成伤害（Att 或 AttSpeed 不大于 0）时返回 None。都是逻辑层原版的量：
    Att：一发子弹的伤害（WeaponDamage {'Att': 100} 的底数，cl_formula.GetDamWeaponAttrExtEffect）；
    Trajectory：每枪的弹道数 = Trajectory / 100（整数部分 + 小数部分掷"额外一发"，cl_action.CalTrajectory，这里取期望）；
    射速：CPerformComponent.GetSteadyAttCDNoFire —— 连发外每发 100 × (10000 // (AttSpeed × GAME_FRAME_TIME))，连发内 RepeatCold（都是 1/100 帧）；
    一轮 = 连发外一次 + (RepeatCnt - 1) 次连发内，打 RepeatCnt 发。返回 {"Att", "Trajectory", "ShotDamage", "ShotsPerSecond", "DPS"}。"""
    if not _is_num(att) or not _is_num(att_speed) or att <= 0 or att_speed <= 0:
        return None
    fPellets = max(float(trajectory or 0), 100.0) / 100.0
    iSteady = max(100, 100 * (10000 // (int(att_speed) * GAME_FRAME_TIME)))     # 10000 // x 为 0（射速极高）时按一帧一发封顶
    iRepeat = int(repeat_cnt) if _is_num(repeat_cnt) and repeat_cnt > 1 else 1
    iCycle = iSteady + (iRepeat - 1) * max(0, int(repeat_cold or 0))
    fShots = iRepeat * GAME_FRAME * 100.0 / iCycle
    fShot = float(att) * fPellets
    return {'Att': float(att), 'Trajectory': fPellets, 'ShotDamage': fShot, 'ShotsPerSecond': fShots, 'DPS': fShot * fShots}


# ---- 怪物技能：@skill(host="monster")（docs/skill_from_scratch.md「怪物技能」） ----
# 同一套节点声明，由怪物 AI 施放（CAgent.Attack -> cl_war.UsePerform），没有客户端节点数据 -> CSkill.Init 定为服务器校验（CRT_CHECK_SERVER），
# 逻辑层节点在 InitSuccess 里直接调 EnableCtrl（-> 各原语的 InitTraceServer，原版 monsterpf/p21011 / p21211 / p7107 同一写法）。
SKILL_HOSTS = ('hero', 'monster')
MONSTER_SKILL_SID_MIN = 46000      # 原版没有用到的号段（网络里技能号 2 字节），与英雄技能 9001–9999 分开
MONSTER_SKILL_SID_MAX = 49999
# 规划中的 @skill(host="triggered")（服务器发起的技能，docs/passive_and_state.md「fx.cast」）：先占住号段，未实现。
# 原规划 35000–37999 已被平台生成的被动占用（运行时 _ai，effects.GENERATED_PASSIVE_SID_RANGE），改到原版没有技能号的 42000–43999（原版 40076–44001 整段空）
TRIGGERED_SKILL_SID_MIN = 42000
TRIGGERED_SKILL_SID_MAX = 43999
MONSTER_FORBID_RULE = 0            # 原版怪物技能都是 0
MONSTER_CHECK_FORBID = 1018        # FORBID_MONSTERPF（cl_perform.monsterpf.CPerform 自带）
MONSTER_CACHE_ATTR = ('DebuffProb',)     # 原版怪物技能的 m_CacheAttr；键必须在 m_BaseAttrData 里
GAME_GRAVITY = 18.0                # 逻辑层场景重力（cl_only.GAME_GRAVITY = -18）：物理弹的净加速度 = (0, -18, 0) + vAccelerate
WARN_EFFECT = 1001                 # mapeffect 1001 = Res/Effects/Prefabs/monster_new/Monster_warning/warningground（原版 7107 / 7138 / 7159 的落点警示）
WARN_NATIVE_RADIUS = 3.0           # 推断：原版用 1001 时都不缩放，对应的范围是 3 / 3 / 6 米；按 3 米当预制体自己的半径换算 vScale（未实机核对）
MONSTER_ONLY_PRIMITIVES = ('MonsterDash',)
MONSTER_PRIMITIVES = ('Timer', 'DirectPos', 'RayCast', 'Projectile', 'MonsterDash')
MONSTER_PRIMITIVE_REASON = {       # 怪物技能不能用的原语与原因
    'JumpCrash': '它没有服务器分支（JumpCrashCartoon 只认客户端数据）',
    'Custom': '自定义节点的命中由施放者的客户端（C# 插件）上报，怪物技能没有施放者客户端',
    'WinkPos': '它是英雄的冲刺（要客户端数据与冲刺校验），怪物冲锋用 node.MonsterDash',
    'JumpAttack': '本轮不支持（英雄的三维冲刺）',
    'Charge': '本轮不支持（武器蓄力）',
    'Beam': '本轮不支持（武器持续光束）',
}
# 每个原语在怪物技能里可写的参数（PRIMITIVES 里其余的参数只对英雄本机客户端有意义：准星、悬停、俯视、霰弹……）
MONSTER_PARAMS = {
    'Timer': ('time', 'times'),
    'DirectPos': ('radius', 'shape', 'inner', 'near', 'angle', 'height', 'target', 'damage', 'pierce_static', 'explosion', 'multiple_explode'),
    'RayCast': ('distance', 'radius', 'pierce', 'target', 'damage', 'speed', 'visual', 'trail', 'color', 'size', 'trail_time'),
    'Projectile': ('speed', 'gravity', 'radius', 'bounces', 'bounce', 'fuse', 'hit_over', 'pierce', 'inner_radius', 'target', 'damage',
                   'carrier', 'visual', 'trail', 'color', 'size', 'trail_time'),
    'MonsterDash': tuple(sorted(PRIMITIVES['MonsterDash'])),
}
MONSTER_EXTRA = {'Projectile': {'lob': ('bool', False, False, None)}}    # lob：按 speed（水平速度）与 gravity 算抛物线，落在 toward 点（cl_action.CrtArgSetParabolaSpeed）
# 位置词：怪物节点的 at（起点 / 中心）与 toward（终点 / 方向）
POSITIONS = ('self', 'target', 'aim', 'cast_target', 'target_ground', 'front', 'muzzle', 'prev_end')
# self -> CrtArgSelfPos（脚下 + 0.1）；target -> CrtArgTargetPos（目标脚下）；aim -> CrtArgMissingPos(0)（目标胸口 + 命中率偏差，弹道用它）；
# cast_target -> CrtArgSkillEndPos（AI 施放时记下的目标点）；target_ground -> CrtArgTargetGroundPos（目标正下方的地面）；
# front / muzzle -> CrtArgMonsterMuzzlePos（脚下 + 按朝向旋转的 offset，乘怪物 Scale；不是模型骨骼）；prev_end -> GetEndPositionInCrt(上一个节点)
OFFSET_POSITIONS = ('front', 'muzzle')
MONSTER_DEFAULT_OFFSET = {'muzzle': (0.0, 1.2, 0.8), 'front': (0.0, 0.0, 1.5)}    # offset 没写时：muzzle 是出手点，front 是身前的地面
MONSTER_AT = {'Timer': None, 'DirectPos': 'self', 'RayCast': 'muzzle', 'Projectile': 'muzzle', 'MonsterDash': 'self'}
MONSTER_TOWARD = {'Timer': None, 'DirectPos': 'target', 'RayCast': 'aim', 'Projectile': 'aim', 'MonsterDash': 'target'}
MONSTER_CASTING = {'Timer': True, 'DirectPos': True, 'MonsterDash': True, 'RayCast': False, 'Projectile': False}   # 原版 p7107：计时 / 范围 1，飞行物 0
MONSTER_POS_PARAMS = ('at', 'toward', 'offset', 'casting')
SECTOR_SHAPES = ('sector', 'arc', 'cone')
# 怪物技能不能写的 @skill 参数（输入、蓄力、资源、技能之间的阻塞都是英雄的）：名字 -> 视为没写时的值
MONSTER_FORBIDDEN_META = {'key': None, 'hold': False, 'charge_time': 1.0, 'interval': 0.0, 'cost': None, 'aim': None, 'blocking': True,
                          'cancel_by': None, 'hold_move_scale': 1.0, 'category': 'skill', 'kind': 'active'}
# 只用于怪物技能的 @skill 参数：英雄技能里必须是缺省值（英雄技能的产物保持不变）
MONSTER_ONLY_META = {'range': None, 'interruptible': True, 'backswing': 0.0, 'repeat_from': None}
MAX_RANGE = 100.0
MAX_BACKSWING = 5.0

# 怪物技能的表现步骤：每个客户端都执行（for 缺省 all）。只对本机英雄有意义的步骤（hand_anim / fov / weapon_* / hitstop / jump / tracer）不能用；
# camera_shake 只能是 for="near"（离怪物 range 米内的英雄震屏）
MONSTER_STEP_FOR = ('all',)
MONSTER_ONLY_STEPS = ('monster_anim', 'telegraph')
TELEGRAPH_SHAPES = ('circle', 'sector', 'rect')
MONSTER_STEPS = {
    'effect': {'path': ('fx', 'explosion', None), 'at': ('enum', 'end', ('self', 'end')), 'time': ('float', 2.0, (0.1, 10.0)),
               'scale': ('float', 1.0, (0.1, 10.0)), 'for': ('enum', 'all', MONSTER_STEP_FOR)},
    'sound': dict({'path': ('sound', 'sound_explosion', None), 'at': ('enum', 'end', ('self', 'end')), 'for': ('enum', 'all', MONSTER_STEP_FOR)},
                  **SOUND_MOD_PARAMS),
    'camera_shake': dict(STEPS['camera_shake'], **{'for': ('enum', 'near', ('near',)), 'range': ('float', 12.0, (1.0, 60.0))}),
    # 施放怪物的 Animator：trigger = SetTrigger(名字)，state = CrossFade(状态, fade 秒, layer 层)；二选一（名字由 @monster 的骨架词表核对；
    # 自带 controller 的怪物按资源包 controller 核对，layer 没写时 SDK 取状态所在的层）
    'monster_anim': {'trigger': ('name', '', None), 'state': ('name', '', None), 'fade': ('float', 0.1, (0.0, 2.0)),
                     'layer': ('int', 0, (0, 31)), 'for': ('enum', 'all', MONSTER_STEP_FOR)},
    # 地面警示：circle（radius）/ sector（radius + 全角 angle）/ rect（length × width，从中心朝前铺）；at = node（节点的 Start，朝 End）/ self（怪物脚下，朝怪物朝向）；
    # time = 秒，None = 节点时长（只用于 Timer 节点）
    'telegraph': {'shape': ('enum', 'circle', TELEGRAPH_SHAPES), 'radius': ('float', 3.0, (0.1, 40.0)), 'angle': ('float', 90.0, (1.0, 360.0)),
                  'length': ('float', 6.0, (0.1, 60.0)), 'width': ('float', 2.0, (0.1, 40.0)), 'at': ('enum', 'node', ('node', 'self')),
                  'time': ('opt_float', None, (0.05, 30.0)), 'color': ('color', '#ff3b2f', None), 'for': ('enum', 'all', MONSTER_STEP_FOR)},
}
TELEGRAPH_NODE_KINDS = ('Timer', 'DirectPos', 'MonsterDash')   # 节点数据里有 Start / End（at="node" 能定位）的原语


def _monster_step(where, step, raw, node_kind):
    """怪物步骤规范化之后的额外规则（check_show 调）。"""
    sDo = step['do']
    if sDo == 'monster_anim':
        bTrig, bState = bool(step.get('trigger')), bool(step.get('state'))
        if bTrig == bState:
            raise SpecError('%s：步骤 monster_anim 要写 trigger（SetTrigger 名）或 state（Animator 状态名）之一，且只能写一个' % where)
        if bTrig:
            for sKey in ('fade', 'layer'):
                if sKey in raw:
                    raise SpecError('%s：步骤 monster_anim 的 %s 只用于 state（trigger 是 SetTrigger，没有淡入，也不分层）' % (where, sKey))
            return {'do': sDo, 'trigger': step['trigger'], 'delay': step['delay'], 'for': step['for']}
        dOut = {'do': sDo, 'state': step['state'], 'fade': step['fade'], 'delay': step['delay'], 'for': step['for']}
        if 'layer' in raw:          # 没写不出现（加载器按 0 层），自带 controller 的怪物由 SDK 按状态所在的层补上
            dOut['layer'] = step['layer']
        return dOut
    if sDo == 'telegraph':
        if step['at'] == 'node' and node_kind not in TELEGRAPH_NODE_KINDS:
            raise SpecError('%s：telegraph 的 at="node" 只用于 %s 节点（节点数据里有 Start / End）；技能级时间线与其它节点用 at="self"'
                            % (where, ' / '.join(TELEGRAPH_NODE_KINDS)))
        if step['time'] is None and node_kind != 'Timer':
            raise SpecError('%s：telegraph 要写 time（秒）；只有 Timer 节点里可以不写（= 节点时长）' % where)
    return step


def check_host(where, host):
    if host not in SKILL_HOSTS:
        raise SpecError('%s 的 host 必须是 %s 之一，实际为 %r' % (where, ' / '.join(SKILL_HOSTS), host))
    return host


def check_range(where, value):
    """range=米 或 (最近, 最远)：AI 在这个距离内才放（m_BaseAttrData['AttDistance'] = 最远）。返回 (最近, 最远)。"""
    if _is_num(value):
        lo, hi = 0, value
    elif isinstance(value, (list, tuple)) and len(value) == 2 and all(_is_num(x) for x in value):
        lo, hi = value
    else:
        raise SpecError('%s 的 range 必须是米数或 (最近, 最远)，实际为 %r' % (where, value))
    if not 0 < hi <= MAX_RANGE or not 0 <= lo < hi:
        raise SpecError('%s 的 range 必须满足 0 <= 最近 < 最远 <= %s，实际为 %r' % (where, MAX_RANGE, value))
    return lo, hi


def check_skill_host_meta(where, host, meta):
    """按 host 校验 @skill 参数：怪物技能不能写英雄的输入 / 蓄力 / 资源 / 阻塞参数，必须写 range；英雄技能不能写怪物专用参数。
    返回怪物专用参数的规范值 {"range": (lo, hi) 或 None, "interruptible", "backswing", "repeat_from"}。"""
    if host != 'monster':
        for sKey in sorted(MONSTER_ONLY_META):
            if meta.get(sKey, MONSTER_ONLY_META[sKey]) != MONSTER_ONLY_META[sKey]:
                raise SpecError('%s：%s 只用于 @skill(host="monster")' % (where, sKey))
        return dict(MONSTER_ONLY_META)
    for sKey in sorted(MONSTER_FORBIDDEN_META):
        v = meta.get(sKey, MONSTER_FORBIDDEN_META[sKey])
        if v != MONSTER_FORBIDDEN_META[sKey] and not (sKey == 'cancel_by' and v == []):
            raise SpecError('%s：host="monster" 的技能不能写 %s（由怪物 AI 施放：没有按键、蓄力、资源与技能之间的阻塞）' % (where, sKey))
    if meta.get('range') is None:
        raise SpecError('%s：host="monster" 的技能必须写 range（米，或 (最近, 最远)：AI 在这个距离内才放）' % where)
    tRange = check_range(where, meta['range'])
    bInt = meta.get('interruptible', True)
    if not isinstance(bInt, bool):
        raise SpecError('%s 的 interruptible 必须是 True / False' % where)
    fBack = meta.get('backswing', 0.0)
    if not _is_num(fBack) or not 0 <= fBack <= MAX_BACKSWING:
        raise SpecError('%s 的 backswing 必须是 [0, %s] 内的秒数（最后一个节点结束后的后摇）' % (where, MAX_BACKSWING))
    sRepeat = meta.get('repeat_from')
    if sRepeat is not None and not isinstance(sRepeat, str):
        raise SpecError('%s 的 repeat_from 必须是节点类名' % where)
    return {'range': tRange, 'interruptible': bInt, 'backswing': float(fBack), 'repeat_from': sRepeat}


def check_monster_primitive(where, kind):
    if kind in MONSTER_PRIMITIVE_REASON:
        raise SpecError('%s：host="monster" 的技能不能用 node.%s（%s）' % (where, kind, MONSTER_PRIMITIVE_REASON[kind]))
    if kind not in MONSTER_PRIMITIVES and kind not in RESERVED_PRIMITIVES:
        raise SpecError('%s：未知的节点原语 %r（怪物技能可用 %s）' % (where, kind, ' / '.join(MONSTER_PRIMITIVES)))


def node_param_names(kind, host='hero', where='node'):
    """收集节点类属性时认得的参数名（不认得的报"没有参数"；认得但这个 host 不能写的由 check_node 报具体原因）。
    怪物技能先查原语能不能用（不然先报出来的是"没有参数"）。"""
    s = set(PRIMITIVES.get(kind, {})) | set(NODE_COMMON)
    if host == 'monster':
        check_monster_primitive(where, kind)
        s |= set(MONSTER_POS_PARAMS) | set(MONSTER_EXTRA.get(kind, {}))
    return s


def _check_offset(where, v):
    if not isinstance(v, (list, tuple)) or len(v) != 3 or not all(_is_num(x) for x in v):
        raise SpecError('%s 的 offset 必须是 (右, 上, 前) 三个米数，实际为 %r' % (where, v))
    for x in v:
        if not -20.0 <= x <= 20.0:
            raise SpecError('%s 的 offset 每一项必须在 [-20, 20] 米内，实际为 %r' % (where, v))
    return [float(x) for x in v]


def check_monster_node(where, kind, params, charge):
    """怪物技能节点：参数表 = MONSTER_PARAMS[kind] + when + at / toward / offset / casting（+ Projectile 的 lob）。返回 (fixed, {})。"""
    if kind in RESERVED_PRIMITIVES:
        raise SpecError('%s：节点原语 %s 是预留的，尚未实现' % (where, kind))
    check_monster_primitive(where, kind)
    if charge is not None:
        raise SpecError('%s：host="monster" 的节点不能写 charge（怪物技能没有蓄力）' % where)
    params = dict(params or {})
    dSpec = dict((k, PRIMITIVES[kind][k]) for k in MONSTER_PARAMS[kind])
    dSpec.update(NODE_COMMON)
    dSpec.update(MONSTER_EXTRA.get(kind, {}))
    dFixed = {}
    for sName in sorted(params):
        if sName in MONSTER_POS_PARAMS:
            continue
        if sName not in dSpec:
            if sName in PRIMITIVES.get(kind, {}):
                raise SpecError('%s：host="monster" 的节点不能写 %s（只对英雄本机的客户端有意义；位置用 at / toward / offset）' % (where, sName))
            raise SpecError('%s 没有参数 %r（怪物技能 %s 的参数：%s）' % (where, sName, kind, ' / '.join(sorted(set(dSpec) | set(MONSTER_POS_PARAMS)))))
        if sName == 'damage':
            oDamage = check_damage(where, params[sName])
            if damage_from_weapon(oDamage):
                raise SpecError('%s 的 damage 不能按主武器的输出定量（base=%r）：怪物没有主武器；用 base="skill"（怪物自己的 Att）'
                                % (where, oDamage['base']))
            dFixed[sName] = oDamage
            continue
        if as_w(params[sName]) is not None:
            raise SpecError('%s 的 %s = W(...) 只能用在武器技能里' % (where, sName))
        dFixed[sName] = _check_value(where, sName, dSpec[sName], params[sName])
    for sName in sorted(dSpec):
        if sName not in dFixed:
            oDefault = dSpec[sName][1]
            if oDefault is None:
                raise SpecError('%s 缺少参数 %s' % (where, sName))
            dFixed[sName] = oDefault
    if kind == 'Projectile' and not dFixed['carrier'].startswith('Res/'):
        raise SpecError('%s 的 carrier 必须是 Res/ 开头的原版预制体路径（要带刚体与 GrenadeTrigger），实际为 %r' % (where, dFixed['carrier']))
    # 位置
    sAt = params.get('at', MONSTER_AT[kind])
    sToward = params.get('toward', MONSTER_TOWARD[kind])
    for sName, v in (('at', sAt), ('toward', sToward)):
        if v is None and kind == 'Timer':
            continue
        if v not in POSITIONS:
            raise SpecError('%s 的 %s 必须是 %s 之一，实际为 %r' % (where, sName, ' / '.join(POSITIONS), v))
    if kind == 'MonsterDash' and sAt != 'self':
        raise SpecError('%s：MonsterDash 从怪物自己的位置出发，at 只能是 "self"' % where)
    if kind == 'DirectPos' and dFixed['shape'] in SECTOR_SHAPES and sAt == sToward:
        raise SpecError('%s：%s 形状的方向是 at -> toward，两个不能是同一个位置（%r）' % (where, dFixed['shape'], sAt))
    if 'offset' in params:
        if sAt not in OFFSET_POSITIONS:
            raise SpecError('%s 的 offset 只用于 at="front" / "muzzle"（按怪物朝向旋转的出手点），at 是 %r' % (where, sAt))
        lOffset = _check_offset(where, params['offset'])
    else:
        lOffset = list(MONSTER_DEFAULT_OFFSET.get(sAt, (0.0, 0.0, 0.0)))
    bCasting = params.get('casting', MONSTER_CASTING[kind])
    if not isinstance(bCasting, bool):
        raise SpecError('%s 的 casting 必须是 True / False（True：节点期间怪物处于施法中，AI 等它）' % where)
    dFixed.update({'at': sAt, 'toward': sToward, 'offset': lOffset, 'casting': bCasting})
    return dFixed, {}


def check_monster_nodes(where, nodes, repeat_from):
    """怪物技能的节点之间的规则。nodes：[(节点名, 原语, fixed)]。返回 repeat_from 的节点序号（None = 不重复）。"""
    for i, (sName, sKind, dFixed) in enumerate(nodes):
        for sKey in ('at', 'toward'):
            if dFixed.get(sKey) != 'prev_end':
                continue
            if i == 0:
                raise SpecError('%s 的第一个节点 %s 不能写 %s="prev_end"（它前面没有节点）' % (where, sName, sKey))
            sPrevName, sPrevKind, dPrev = nodes[i - 1]
            if sPrevKind == 'Timer' and dPrev.get('at') is None and dPrev.get('toward') is None:
                raise SpecError('%s 的节点 %s 写了 %s="prev_end"，但上一个节点 %s 是没有 at / toward 的 Timer（没有终点）' % (where, sName, sKey, sPrevName))
    if repeat_from is None:
        return None
    lNames = [n[0] for n in nodes]
    if repeat_from not in lNames:
        raise SpecError('%s 的 repeat_from=%r 不是本技能的节点（节点：%s）' % (where, repeat_from, ' / '.join(lNames)))
    return lNames.index(repeat_from)


def monster_offset(offset):
    """作者的 offset (右, 上, 前) -> 原版 GetMonsterMuzzlePos 的偏移：朝向 (0, 0, -1) 时不旋转，所以前 = -Z；Unity 是左手系，
    面朝 -Z 时右手边是 -X（推导，未实机核对左右）。"""
    return (-float(offset[0]), float(offset[1]), -float(offset[2]))


def monster_accel(gravity):
    """怪物物理弹的 vAccelerate：逻辑层刚体的净加速度 = (0, -GAME_GRAVITY, 0) + vAccelerate（原版 p7138 直飞写 (0, 18, 0)、
    p7107 净 -9 写 (0, 9, 0)），作者的 gravity 是净下落加速度，所以 vAccelerate = (0, 18 - gravity, 0)。"""
    return (0.0, GAME_GRAVITY - float(gravity), 0.0)


# ---- 文本的语言回退（{语言: 文本} 选哪一条）：SDK、运行时与加载器 LangFallback 同一条链（platform_spec.json 的 lang 节）----
# 语言代号 = 游戏文本表的后缀（客户端 TableData.normaltextdata_<代号>；加载器 ClientTables.CurrentLanguage 按它认当前语言）
LANG_CODES = ('SimpleCN', 'TraditionCN', 'English', 'Japanese', 'Korean', 'French', 'German', 'Indonesian', 'Italian', 'Polish',
              'Portuguese', 'Russian', 'Spanish', 'Thai', 'Turkish', 'Vietnamese')
LANG_REGIONAL = {'TraditionCN': 'SimpleCN'}      # 当前语言没有时先试的近亲语言（繁中玩家看简中比看英文好）
LANG_NEUTRAL = ('default', '')                   # 不分语言的写法（字符串写成的文本在产物里是这两个键之一）
LANG_TAIL = ('English', 'SimpleCN')              # 之后的通用回退；mod.json 的 language_fallback 可以换掉这一段
LANG_COMMON = ('SimpleCN', 'English')            # SDK 构建时对缺了这些语言的文本给提示（不报错）


def lang_chain(lang, tail=None):
    """按顺序要试的键：当前语言 -> 近亲语言（TraditionCN -> SimpleCN）-> default / "" -> tail（缺省 English -> SimpleCN）。
    之后取第一个可用的由调用方做（pick_text）。加载器 LangFallback.Chain 同一规则。"""
    lang = lang or None             # 读不到当前语言（None / 空串）时从不分语言的键开始
    out = []
    for k in [lang, LANG_REGIONAL.get(lang)] + list(LANG_NEUTRAL) + list(LANG_TAIL if tail is None else tail):
        if k is not None and k not in out:
            out.append(k)
    return out


def pick_text(texts, lang, tail=None):
    """{语言: 文本} 按 lang_chain 选一条：空串 / None 当作没有；链上都没有时取第一个非空的，再没有取第一个不是 None 的；texts 不是 dict 时原样返回。"""
    if not isinstance(texts, dict):
        return texts
    for k in lang_chain(lang, tail):
        v = texts.get(k)
        if v is not None and v != '':
            return v
    for v in texts.values():
        if v is not None and v != '':
            return v
    for v in texts.values():
        if v is not None:
            return v
    return None


def check_language_fallback(value):
    """mod.json 的 language_fallback：语言代号的列表（换掉通用回退 English -> SimpleCN 那一段）。返回规范化后的列表，写错抛 SpecError。"""
    if not isinstance(value, (list, tuple)) or not value or not all(isinstance(x, str) for x in value):
        raise SpecError('language_fallback 必须是语言代号的非空列表（可用 %s）' % ' / '.join(LANG_CODES))
    bad = [x for x in value if x not in LANG_CODES]
    if bad:
        raise SpecError('language_fallback 里有不认识的语言 %s（可用 %s）' % (', '.join(bad), ' / '.join(LANG_CODES)))
    if len(set(value)) != len(value):
        raise SpecError('language_fallback 里有重复的语言')
    return list(value)
