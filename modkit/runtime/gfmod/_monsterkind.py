# 怪物的种类规则：每只 mod 怪物的种类号（DataSID）就是它自己的 sid，按种类的规则由平台按档位自动登记到自己的号下，破绽由作者声明。
# 同一份内容放在两处：SDK gfmod_sdk/monsterkind.py 与运行时 gfmod/_monsterkind.py（sdk/tests/test_monster_kind.py 核对两份逐字相同）。
# 纯 Python，不导入游戏模块，兼容 Python 3.6（游戏内嵌解释器）；spec_export 把档位名与万分比上限导出给加载器（Spec.MonsterKind）。
#
# 依据：调研 modkit/docs/research/monster_own_kind.md 第 2、4 节。统计取自反编译逻辑层（CL = decompiled_data1_full/clientlogic）：
#   cl_platformdata/pc/__init__.py 里 GetMonsterFlaw 的 g_MonsterFlaw 字面量（:13780 起）、g_MonsterFlawRange（:16520）、g_WeaknessFlawMonster（:16523）、
#   g_MonsterAttrClassify（:8640），与 pc/monsterconfig/c<种类>.py 的 m_FightType；档位按 WARRIOR_BOSS / WARRIOR_ELITE 位（cl_cscommondef/cs_fight.py:81-84）。
#   原版种类 209 个（pc.g_MonsterConfigModule）：普通 149 / 精英 40 / Boss 20。

# ---- 档位 ----
# @monster(tier=...)：普通 / 精英 / Boss，就是 m_FightType 的 WARRIOR_NORMAL / WARRIOR_ELITE / WARRIOR_BOSS 位（客户端 monsterdata 行的 FightType 同值）。
# 不写：随 base= / skeleton= 那只原版怪的 m_FightType（那只怪只用来推断缺省档位，不再是任何种类规则的来源）。
# elite=True / False 是 tier="elite" / "normal" 的兼容写法（两者只写一个）。
TIERS = ('normal', 'elite', 'boss')


class KindError(ValueError):
    pass


def tier_of(iFightType, iBoss, iElite):
    # m_FightType -> 档位名（iBoss / iElite 是游戏的 WARRIOR_BOSS / WARRIOR_ELITE，各自含怪物位，所以按"全部位都在"判断，同 flawcon.py:198）
    if iFightType & iBoss == iBoss:
        return 'boss'
    if iFightType & iElite == iElite:
        return 'elite'
    return 'normal'


def resolve_tier(where, tier, elite):
    """@monster 的 tier= 与 elite=：返回档位名，或 None（没写：随 base / 骨架那只原版怪的档位）。"""
    if tier is not None and elite is not None:
        raise KindError('%s：tier 与 elite 只写一个（elite=True 就是 tier="elite"，elite=False 就是 tier="normal"）' % where)
    if elite is not None:
        if not isinstance(elite, bool):
            raise KindError('%s 的 elite 必须是 True / False（不写 = 同 base / 骨架的档位），得到 %r' % (where, elite))
        return 'elite' if elite else 'normal'
    if tier is None:
        return None
    if tier not in TIERS:
        raise KindError('%s 的 tier 必须是 %s 之一（不写 = 同 base / 骨架的档位），得到 %r' % (where, ' / '.join('"%s"' % t for t in TIERS), tier))
    return tier


# ---- 按档位自动登记的种类规则 ----
# 周目 / 轮回的属性加成分类 g_MonsterAttrClassify[种类号]（cl_monster/monsterattradjust.py:70-71：查不到为 0，只吃缺省档；
# wm3001 第 3 周目的轮回加成对分类 1 / 3 另有曲线，cl_wardata/wm3001.py:1797 起）。取各档位原版的多数值：
#   普通 3（81 / 149；其余 2 有 49、1 有 19）；精英 1（39 / 40）；Boss 1（20 / 20）。
ATTR_CLASS = {'normal': 3, 'elite': 1, 'boss': 1}
# 其余按种类号的规则不用登记：原版的名单 / 字典里查不到自己的号时，游戏按 m_FightType（= 档位）或缺省走，这正是各档位的多数情形：
#   怪物遗物数 m_AssignMonsterType（monsterrelicelement.py:820-828：原版只有 {3165: 'Elite'}，其余按 Boss / 精英 / 超级化 / 普通）；
#   怪物遗物的按种类排除（3 个遗物的名单共 26 个种类，monsterrelicelement.py:739-741）：不排除；
#   无尽 / 重组的初始被动 MonsterInitPerform（endlesselement.py:306-310：'Default' + 4 个指定 Boss）：只拿 'Default'；
#   超级化词条按 m_FightType 与模板的 m_BanPF（monsterspelement.py:83-87,162），不看种类号。

# ---- 破绽（英雄 218 处决者独有的机制，CL cl_container/flawcon.py；容器只给 218 建，cl_hero/__init__.py:2008-2009）----
# 缺省不登记（两张表都不写：与原版 27 个没有破绽行的种类同一状态，其中 1028 / 2045 / 2207 等 21 个出现在主线 w3001）。
# 作者写 flaw={...} 才登记，两张表同写：g_MonsterFlaw[种类号] 的参数行 + g_MonsterFlawRange 的范围成员（只进范围不写参数行，
# GetFlawMaxCount 直接下标会 KeyError，flawcon.py:688-695）；弱点 / 共享 / 免处决是另三张名单的成员。写了 flaw 就要写 tier（或 elite）：缺省与必填按档位定。
# 参数：(作者键, 游戏常量名（cl_commondefines/cd_other.py:262-277）, 值的种类)。单位与游戏表相同：
#   time = 0.01 秒（逻辑层 Time2Frame(t) = t // 4，cl_only.py:17-30）；ratio = 万分比（斩杀线：剩余 (血 + 护盾 + 护甲) / 上限 × 10000 <= 它可处决，flawcon.py:731-733）；
#   count = 正整数；size = 正整数（破绽的大小，原表的数，随包发给客户端 flawcon.py:374-375；原版 35–900，与模型体型挂钩）；flag = True / False（存 1 / 0）。
FLAW_PARAMS = (
    ('cold_time', 'FLAW_COLDTIME', 'time'),                                  # 一个破绽消失后多久再出（flawcon.py:377-378）
    ('effect_time', 'FLAW_EFFECTTIME', 'time'),                              # 一个破绽持续多久（:379-380）
    ('hit_times', 'FLAW_HITTIMES', 'count'),                                 # 打几下破掉（:488）
    ('max_count', 'FLAW_MAXCOUNT', 'count'),                                 # 同时最多几个（:688-695）
    ('lock_max_count', 'FLAW_LOCKMAXCOUNT', 'flag'),                         # 同时个数不吃英雄的加成（:690）
    ('size', 'FLAW_SIZE', 'size'),
    ('kill_line', 'FLAW_KILLLINE', 'ratio'),                                 # 斩杀线（:704-712）
    ('max_kill_line', 'FLAW_MAXKILLLINE', 'ratio'),                          # 斩杀线上限；客户端 monsterflawdata.KillLineUpLimit 同值
    ('unbalance_prob', 'FLAW_UNBALANCE_PROB', 'ratio'),                      # 打中破绽时失衡的概率（:499-517）
    ('unbalance_cold_time', 'FLAW_UNBALANCE_COLDTIME', 'time'),              # 两次失衡的间隔（:697-702）
    ('unbalance_effect_time', 'FLAW_UNBALANCE_EFFECTTIME', 'time'),          # 失衡持续多久（:514）
    ('unbalance_immobilize_time', 'FLAW_UNBALANCE_IMMOBILIZETIME', 'time'),  # 失衡时定身多久（cl_newformula.py:3216）
    ('unbalance_kill_line', 'FLAW_UNBALANCE_KILLLINE', 'ratio'),             # 失衡时的斩杀线（:704-706）
)
FLAW_FLAGS = ('weakness', 'share', 'execute_immune')     # 弱点破绽 g_WeaknessFlawMonster / 多只同种共享破绽数 g_ShareFlawCountMonster / 免处决 g_ImmuneExecuteMonster
FLAW_KEYS = tuple(k for k, _, _ in FLAW_PARAMS) + ('range',) + FLAW_FLAGS
RATIO_MAX = 10000
RANGE_ALL = 99            # flawcon.RANGE_INFINITE（flawcon.py:20）：全图，一进场就出破绽（:203）；其它值是英雄身上触发球的半径（米，:90-101）
RANGE_MAX = 98

# 各档位的缺省 = 原版该档位有破绽行的种类的多数值（普通 131 / 精英 38 / Boss 13 行；括号是占比）：
FLAW_DEFAULTS = {
    'normal': {'cold_time': 300, 'effect_time': 450, 'hit_times': 6, 'max_count': 1,              # 131 / 131
               'lock_max_count': False,                                                           # 0：109 / 131
               'kill_line': 3000,                                                                 # 98 / 131（另 5000：18、750：15）
               'max_kill_line': 10000,                                                            # 117 / 131（另 5000：14）
               'unbalance_cold_time': 350, 'unbalance_effect_time': 450, 'unbalance_immobilize_time': 450,   # 各 117 / 131（另 550 / 400 / 400：14）
               'unbalance_kill_line': 10000,                                                      # 116 / 131（另 15 行是公式）
               'range': 45,                                                                       # 117 / 131（另 14 在全图）
               'weakness': True, 'share': False, 'execute_immune': False},                        # 弱点 182 / 182；共享只有 3906、免处决只有 3926
    'elite': {'cold_time': 300, 'effect_time': 450, 'hit_times': 6, 'max_count': 1, 'lock_max_count': False,   # 38 / 38
              'kill_line': 750,                                                                   # 38 / 38
              'max_kill_line': 5000,                                                              # 20 / 38（另 10000：18）
              'unbalance_cold_time': 550, 'unbalance_effect_time': 400, 'unbalance_immobilize_time': 400,   # 38 / 38
              'range': RANGE_ALL,                                                                 # 38 / 38
              'weakness': True, 'share': False, 'execute_immune': False},
    'boss': {'cold_time': 300, 'effect_time': 450, 'hit_times': 6, 'max_count': 1, 'lock_max_count': False,    # 13 / 13（effect_time 450：9，475：4）
             'kill_line': 500,                                                                    # 12 / 13
             'max_kill_line': 3333,                                                               # 12 / 13
             'unbalance_cold_time': 550, 'unbalance_effect_time': 350,                            # 13 / 13
             'unbalance_immobilize_time': 150,                                                    # 11 / 13（另 0：2）
             'range': RANGE_ALL,                                                                  # 13 / 13
             'weakness': True, 'share': False, 'execute_immune': False},
}
# 必填：size 没有能代表多数的值（各档位 24 / 13 / 9 种取值，与模型体型挂钩）；原版用公式的两项要作者写数字，平台不留游戏公式的副本——
#   unbalance_prob：普通 113 / 131、精英 38 / 38、Boss 13 / 13 是公式（另 18 个普通种类写 3000）；
#   unbalance_kill_line：精英 / Boss 全部是公式（= 斩杀线 × 2，cl_newformula.Func585）；普通 116 / 131 写 10000，作缺省。
#   公式原文与各项分布见 modkit/docs/monster_tables.md「破绽」。
FLAW_REQUIRED = {'normal': ('size', 'unbalance_prob'),
                 'elite': ('size', 'unbalance_prob', 'unbalance_kill_line'),
                 'boss': ('size', 'unbalance_prob', 'unbalance_kill_line')}


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _check_value(where, key, kind, v):
    if kind == 'flag':
        if not isinstance(v, bool):
            raise KindError('%s：flaw 的 %s 必须是 True / False，得到 %r' % (where, key, v))
        return v
    if not _is_int(v):
        raise KindError('%s：flaw 的 %s 必须是整数（%s），得到 %r' % (where, key, _UNIT[kind], v))
    if kind == 'time' and v < 0:
        raise KindError('%s：flaw 的 %s 不能是负数（%s），得到 %r' % (where, key, _UNIT[kind], v))
    if kind in ('count', 'size') and v < 1:
        raise KindError('%s：flaw 的 %s 必须 >= 1，得到 %r' % (where, key, v))
    if kind == 'ratio' and not 0 <= v <= RATIO_MAX:
        raise KindError('%s：flaw 的 %s 必须是 0–%d 的万分比，得到 %r' % (where, key, RATIO_MAX, v))
    return v


_UNIT = {'time': '0.01 秒', 'count': '正整数', 'size': '原表的数，原版 35–900', 'ratio': '万分比 0–%d' % RATIO_MAX}


def resolve_flaw(where, flaw, tier):
    """@monster 的 flaw= -> None（不登记破绽）或 {'params': {作者键: 值}, 'range': 半径或 RANGE_ALL, 'weakness', 'share', 'execute_immune'}。
    tier 是 resolve_tier 的结果（写了 flaw 就必须显式写档位）。没写的项取该档位的缺省（FLAW_DEFAULTS），必填项见 FLAW_REQUIRED。"""
    if flaw is None:
        return None
    if not isinstance(flaw, dict):
        raise KindError('%s 的 flaw 必须是 {键: 值} 字典（可用：%s），不登记破绽就不写' % (where, ' / '.join(FLAW_KEYS)))
    if tier is None:
        raise KindError('%s：写了 flaw 就要写 tier（"normal" / "elite" / "boss"）：破绽各项的缺省与必填按档位定' % where)
    for k in flaw:
        if k not in FLAW_KEYS:
            raise KindError('%s 的 flaw 没有键 %r（可用：%s）' % (where, k, ' / '.join(FLAW_KEYS)))
    lMissing = [k for k in FLAW_REQUIRED[tier] if k not in flaw]
    if lMissing:
        raise KindError('%s 的 flaw 缺少 %s（档位 %s 必填：size 与模型体型挂钩；原版用公式的 unbalance_prob%s 要写数字）'
                        % (where, ' / '.join(lMissing), tier, '' if tier == 'normal' else ' / unbalance_kill_line'))
    dDefault = FLAW_DEFAULTS[tier]
    dParams = {}
    for sKey, _, sKind in FLAW_PARAMS:
        dParams[sKey] = _check_value(where, sKey, sKind, flaw[sKey]) if sKey in flaw else dDefault[sKey]
    oRange = flaw.get('range', dDefault['range'])
    if oRange == 'all':
        oRange = RANGE_ALL
    elif 'range' in flaw and (not _is_int(oRange) or not 1 <= oRange <= RANGE_MAX):
        raise KindError('%s：flaw 的 range 必须是 1–%d 的整数（米：英雄多远内开始出破绽）或 "all"（全图），得到 %r' % (where, RANGE_MAX, oRange))
    dOut = {'params': dParams, 'range': oRange}
    for sKey in FLAW_FLAGS:
        dOut[sKey] = _check_value(where, sKey, 'flag', flaw[sKey]) if sKey in flaw else dDefault[sKey]
    return dOut


def flaw_row(dFlaw, fnConst):
    """逻辑层 g_MonsterFlaw[种类号] 的一行：{游戏常量的值: 数}。fnConst(常量名) 取 cl_commondefines 里的值。"""
    dRow = {}
    for sKey, sConst, sKind in FLAW_PARAMS:
        v = dFlaw['params'][sKey]
        dRow[fnConst(sConst)] = int(v) if sKind == 'flag' else v
    return dRow


def client_flaw(dFlaw):
    """客户端 monsterflawdata[种类号] 用到的两项（client.json monsters[].flaw）：与逻辑层同一份声明（原版两层逐项相等，调研 1.2）。"""
    if dFlaw is None:
        return None
    return {'max_kill_line': dFlaw['params']['max_kill_line'], 'execute_immune': dFlaw['execute_immune']}


def kind_rules(tier, flaw):
    """按档位自动登记的规则 + 声明的破绽（resolve_flaw 的结果）。tier 是这只怪最终的档位（运行时由模板的 m_FightType 经 tier_of 得出）。"""
    return {'tier': tier, 'attr_class': ATTR_CLASS[tier], 'flaw': flaw}
