# gfmod：mod 作者的公开接口与引导入口。
import importlib
import sys
import traceback

from . import _apply
from . import _act
from . import _level
from . import _map
from . import _monster
from . import _hero
from . import _hooks
from . import _insert
from . import _log
from . import _netcheck
from . import _registry
from . import _skill
from . import _mode
from . import _wdamage          # 节点伤害按主武器输出（声明式 damage）：施放那一刻手持的主武器（形态内也是，切枪后下一发就按新的）
from . import _resource
from . import ui          # mod 自定义界面（from gfmod import ui）
from . import csharp      # 与本 mod 的 C# 插件通信（from gfmod import csharp）
from . import _fx as fx
from ._hooks import on_game_end, on_game_start, wrap
from ._skill import W
from ._effect import A, every, on

__all__ = ['weapon', 'patch_weapon', 'attack', 'skill', 'mode', 'hero', 'awaken', 'grade', 'awaken_level', 'mode_of', 'resource_value', 'resource_add', 'node', 'fx', 'charge', 'monster', 'level', 'act', 'game_map', 'on_game_start', 'on_game_end', 'wrap',
           'passive', 'state', 'on', 'every', 'A', 'grant', 'revoke', 'ui', 'csharp']
__all__ += ['W']        # 武器技能的节点参数绑定到武器属性（gfmod.W，docs/weapon_fire.md）


def _mod_id_of(cls):
    lParts = cls.__module__.split('.')
    if len(lParts) < 2 or lParts[0] != 'gfmods':
        raise ValueError('gfmod: class %r is not inside a gfmods.<id> package (module %r)'
                         % (cls.__name__, cls.__module__))
    return lParts[1]


def weapon(sid, base=None, name=None, desc=None, effects=None, model=None, inscribable=None, start_inscriptions=None, tags=None,
           template=None, fire=None, stats=None, ammo=None, drop=None, fundamental=None):
    # 新武器只有从零的一种：template= 必填（原版武器只当外形 / 动作 / 准星 / 开镜的模板）。base=（复制一把原版武器换号）已删除，写了就报错；参数留在原位只为报这个错
    # effects：命中特效照抄哪把武器的行（缺省照抄模板的），只有客户端用，逻辑层忽略
    # model：模型目录（外观），声明了就使用自己的外形号（= sid）；目录内容只有客户端用
    # inscribable：基础武器（fundamental=True，初始武器位）可带铭刻、被工匠升级 / 蚀刻（缺省不放开，与熔炉一样）
    # start_inscriptions：开局铭刻条数（0-6）；缺省沿用游戏对"此刻新造的武器"的规则。只在 inscribable=True 时有意义
    # tags：铭刻 / 强化适用的分类标签（缺省沿用模板的 m_ClassifyTag；也可直接在类体里写 m_ClassifyTag）
    # template：原版武器（号或类型名 rifle / hand_cannon / …）只当外形、动作、准星、开镜的模板；
    #   fire={槽: {"skill", "trigger", "burst", "burst_interval", "name"}}（必填）、stats={m_ItemAttr}（必填 Att / AttSpeed，其余取平台缺省、不取模板）、
    #   ammo={"type", "clip", "reload_time"}（缺省沿用模板的弹匣与换弹）。见 docs/weapon_fire.md
    # drop：进不进掉落池（武器箱 / 商店 / 按类型掉落）；缺省不进（写 drop=True 才进）
    # fundamental：template 武器做成基础武器（初始武器位，可当 @hero(start_weapon=)）：类型、组件结构与类别字段照原版 1202，外形 / 动作仍取模板
    _apply.check_no_weapon_base(sid, base)

    def deco(cls):
        _registry.declare('weapon', _mod_id_of(cls), sid, None, cls,
                          {'name': name, 'desc': desc, 'model': model,
                           'inscribable': inscribable, 'start_inscriptions': start_inscriptions, 'tags': tags,
                           'template': template, 'fire': fire, 'stats': stats, 'ammo': ammo, 'drop': drop, 'fundamental': fundamental})
        return cls
    return deco


def patch_weapon(sid, name=None, desc=None, skills=None, effects=None):
    # 就地修改游戏原有的武器（不登记新 SID）；多个声明按顺序叠加。desc / effects 只有客户端用
    def deco(cls):
        _registry.declare('patch_weapon', _mod_id_of(cls), sid, None, cls,
                          {'name': name, 'desc': desc, 'skills': skills, 'effects': effects})
        return cls
    return deco


ATTACK_REMOVED = ('gfmod.attack (@attack: a copy of a game skill under a new sid) has been removed; write the skill from scratch with '
                  '@skill(sid, name=..., ...) - hero skills kind="active", weapon skills kind="shoot" / "charge" / "continuous", monster skills host="monster"; '
                  'see modkit/docs/skill_from_scratch.md and modkit/docs/weapon_fire.md')


def attack(*args, **kwargs):
    # 克隆原版技能的 @attack 已删除（派生技能在客户端借原版技能的号、委托与表行）：写了就报错，指向从零的 @skill
    raise ValueError(ATTACK_REMOVED)


def hero(sid, base=None, name=None, desc=None, start_weapon=None, extra_skills=None, modes=None, keys=None,
         career=None, shape=None, model=None, slots=None, attrs=None, defend='shield', career_skills=None, trees=None, passives=None,
         default_mode=None):
    # 新增英雄：从零的英雄（自己的 SID / Career / 模型号，不借任何原版英雄，见 modkit/docs/hero_from_scratch.md）。sid 取 500–999；
    # career 缺省 = sid、shape（模型号）缺省 = sid + 10000；
    # slots={"Career": @skill, "Throw": @skill} 必填（客户端选人 / 技能面板按这两个键取表行；逻辑层 m_HeroPerform['Career'] 指向前者）；
    # attrs={属性: 值} 覆盖 205 同款的属性模板（HPMax / ShieldMax / MoveSpeed …）；defend = shield / armor / none；
    # start_weapon：开局武器，缺省熔炉 1202，必须是基础武器类型（原版 1202 或基础武器类型的 @weapon）；
    # model = 英雄模型目录（kind: hero 的 model.json，只有客户端用）；career_skills = 算作"职业技能"的 @skill
    # （遗物 / 天赋"全部职业技能"类加成与"使用职业技能时"触发会认它们）；
    # trees=[{"name": …, "desc": …}, …]：觉醒树 1–3 的名字与说明（只有客户端用；觉醒用 @awaken(tree=) 归到某棵树）。
    # extra_skills：额外的主动技能，只能是 @skill 声明的技能：[9081, {"skill": 9082}, {"key": "Z", "skill": 9083}]。键缺省取 @skill 的 key，写了就按这个英雄改键；
    # 逻辑层把技能加进英雄的技能列表，按键、技能栏由加载器负责（见 docs/skill_from_scratch.md）
    # modes：挂上的形态（@mode 的 id）；keys：形态外的按键覆盖（{键: @skill SID 或 None}，None 表示只吃掉这个原版键，如 Q）。
    # 形态的 enter 技能、形态内按键的技能、keys 里的技能都自动加进英雄的技能列表。desc 只有客户端用（选人界面的简介）
    # default_mode：缺省形态（常驻形态，必须在 modes 里）：进入场景后、复活后自动进入，死亡 / 离场时退出；没有 enter 的形态只能这样用。
    # passives：英雄常驻的 @passive（进英雄的 m_PerformList，建英雄时由游戏 AddPerform 并启用）
    # base=：克隆原版英雄的写法（顶替原版英雄的号）已删除，写了就报错并指向从零的写法。
    _hero.check_no_base(sid, base)

    def deco(cls):
        if name is None:
            raise ValueError('hero %r: name is required' % (sid,))
        dMeta = {'name': name, 'desc': desc, 'start_weapon': start_weapon, 'extra_skills': extra_skills, 'modes': modes, 'keys': keys,
                 'passives': passives, 'career': career, 'shape': shape, 'model': model, 'slots': slots, 'attrs': attrs, 'defend': defend,
                 'career_skills': career_skills, 'trees': trees, 'default_mode': default_mode}
        _registry.declare('hero', _mod_id_of(cls), sid, None, cls, dMeta)
        return cls
    return deco


# node.WinkPos / node.DirectPos / node.Timer …：@skill 的节点原语（节点类继承它们）。
node = _skill.NodeApi()


def skill(sid, key=None, name=None, cooldown=None, desc=None, icon=None, hold=False, charge_time=1.0, charges=1, interval=0.0, cost=None, aim=None,
          blocking=True, cancel_by=None, hold_move_scale=1.0, kind='active', category='skill', host='hero', range=None, interruptible=True,
          backswing=0.0, repeat_from=None, bounds_check=False, gauges=None, timeout='auto', hold_exclusive='refuse'):
    # 从零实现的主动技能（不克隆原版技能）。sid 取 9001–9999 的空号；key：作为额外技能时的按键（Unity KeyCode 名，不能用 W/A/S/D/E/Q/R/F；
    # 只经 @mode / @hero(keys=...) 绑定的技能可以不写）；name、cooldown 必填；
    # cooldown：冷却秒数（换算成 m_BaseAttrData['ColdTime']，类体可覆盖）；hold=True：按住蓄力、松开释放，charge_time 秒蓄满；
    # charges：充能格数（MaxCover，一格冷却完接着下一格，每格 cooldown 秒）；interval：两次使用的最小间隔（UseInterval，秒）。
    # aim：落点指示器 {"max_range", "shape": "circle"|"sector", "radius", "angle", "tap", "tap_time"}（只有客户端用）：按住瞄准、松开释放，落点交给 JumpAttack(toward="mark")。
    # blocking：放出后阻塞其它 mod 技能多久（True = 直到本技能结束；False = 不阻塞；秒数 = 前 N 秒阻塞，之后按别的技能会打断本技能、走 Halt 收尾）；
    # cancel_by：任何时候都能打断本技能的技能 SID 列表。两层同一规则：客户端按下时判断并先 Halt 旧技能，逻辑层 CanUse 复核、Action 里收掉旧技能。
    # hold_move_scale：按住蓄力 / 瞄准期间移动速度乘的倍数（1 = 不减速；aim 技能也可写 aim={"move_scale": …}，两个都写时取 aim 的）；只有客户端用。
    # cost：花费的资源 {"rage": "full" | 数量}（@resource；不够时放不出，放出时扣除，full = 要求满、扣到 0）。
    # icon：技能栏图标（mod 目录里的 PNG，只有客户端用）；desc 只有客户端用。
    # 类体：m_* 是 CPerform 属性（m_BaseAttrData 与缺省值合并）；内部类是节点（按声明顺序编号、依次运行）；show 是表现时间线（只有客户端用）。
    # kind：active（英雄技能，缺省）/ shoot / charge / continuous（武器技能：给 @weapon 的槽用，原版射击方式类按 HitSkillType 驱动，
    #   不能写 key / cooldown / hold / aim 等；类体可写 per_trajectory = True 按武器弹丸数建多条节点链；节点参数可写 W("属性")）。见 docs/weapon_fire.md
    # category：skill（缺省：普通英雄技能，吃"技能伤害"类加成）/ career（算作英雄的主要技能（职业技能、E）：秘卷 / 祝福里改"主要技能"次数、冷却、
    #   "使用主要技能时"触发的效果对它生效；见 docs/skill_category.md）。只用于 kind="active"
    # host：hero（缺省，英雄施放、客户端校验）/ monster（怪物 AI 施放、服务器校验；sid 取 46000–49999，见 docs/skill_from_scratch.md「怪物技能」）。
    #   怪物技能只写 sid / name / cooldown / charges / desc / icon 与下面四个（key / hold / aim / cost / blocking / cancel_by / category / kind 不能写）：
    #   range：米或 (最近, 最远)，AI 在这个距离内才放（m_BaseAttrData['AttDistance'] = 最远），必填；interruptible=False：施放期间免重击 / 免眩晕；
    #   backswing：节点链走完后的后摇（秒）；repeat_from：节点类名，按 AI 给的连发次数（BallisticType）从这个节点再走几遍
    # bounds_check：True = 受控位移（WinkPos / JumpAttack / JumpCrash 节点、对英雄的 fx.launch / knockback）照常受逻辑层场景边界检查；
    #   缺省 False：位移期间跳过（场景盒顶可能只比最高的墙高一点），结束时人不在场景盒内就拉回路径上最后一个在盒内的点。节点也可单独写 bounds_check = True
    # gauges：仪表量 {"名字": {"from": "height" | "charge", "curve": [[x, y], ...]}}：客户端按同一条曲线预测着显示（形态准星读它），
    #   逻辑层结算时 gfmod.gauge(skill, "名字") / cls.gauge(skill, "名字") 算出同一个数（height = 技能放出那一刻的离地高度）
    # timeout：技能一直没收到 End / Halt 时两层在多少秒后收尾。"auto"（缺省）= max(节点算出的最长时长 + 2, 20)；秒数 = 就在那时（[1, 120]）。
    #   时长由按住决定的武器技能（continuous、不自动发射的 charge）auto 时不超时，跟着技能对象。节点最长超过 120 秒又没写 timeout= 时报错
    # hold_exclusive：正在按住这个技能（蓄力 / 瞄准）时又按下另一个按住类技能：refuse（缺省）拒绝新的；replace 取消这次按住、换成新的（只有客户端用）
    def deco(cls):
        _registry.declare('skill', _mod_id_of(cls), sid, None, cls,
                          {'key': key, 'name': name, 'desc': desc, 'icon': icon, 'cooldown': cooldown, 'hold': hold, 'charge_time': charge_time,
                           'charges': charges, 'interval': interval, 'cost': cost, 'aim': aim, 'blocking': blocking, 'cancel_by': cancel_by,
                           'hold_move_scale': hold_move_scale, 'kind': kind, 'category': category, 'host': host, 'range': range,
                           'interruptible': interruptible, 'backswing': backswing, 'repeat_from': repeat_from, 'bounds_check': bounds_check,
                           'gauges': gauges, 'timeout': timeout, 'hold_exclusive': hold_exclusive})
        return cls
    return deco


def mode(id, enter=None, keys=None, exit_key=None, forbid=None, show=None, crosshair=None):
    # 英雄的形态（姿态）。enter：进入 / 退出的切换技能（@skill；形态外按它的键进入，形态内按 exit_key 退出）；
    # 不写 enter = 没有切换技能，只能作英雄的缺省形态（@hero(default_mode=id)），这时不能写 exit_key；
    # keys：形态内的按键 -> 技能（{键: SID} 或 {键: {"skill": SID, "fallback": "swallow"|"vanilla"}}，键可以是原版键 Mouse0 / Mouse1 / E / Q / LeftShift / F / R）；
    # forbid：形态内禁止的原版操作（fire / reload / switch_weapon / aim / weapon_skill / grenade / dash / jump / drop_weapon）；show：enter / exit 的表现时间线。
    # crosshair：形态内的准星（只有客户端用，构建时逐项校验后写进 client.json），例如 {"style": "ring", "skill": 9091, "segments": "charges"}。
    # 英雄用 @hero(modes=[id]) 挂上；死亡、换关时自动退出（缺省形态在进场 / 复活后自动重新进入）。
    def deco(cls):
        _registry.declare('mode', _mod_id_of(cls), id, None, cls,
                          {'enter': enter, 'keys': keys, 'exit_key': exit_key, 'forbid': forbid, 'show': show, 'crosshair': crosshair})
        return cls
    return deco


def resource(id, max, gain=None, only_in_mode=None, decay=0.0, decay_delay=3.0, reset_on_death=True, name=None):
    # 英雄的资源条（逻辑层权威，客户端技能栏显示）。gain：{"damage": 每点伤害加多少, "kill": 每次击杀加多少}；only_in_mode：只在这个形态内增长；
    # decay：最后一次增长 decay_delay 秒后每秒减少多少；reset_on_death：死亡清零；name：显示名（只有客户端用）。
    # 技能用 @skill(cost={id: "full" | 数量}) 花费。英雄的形态里有 only_in_mode、或英雄的技能里有花费它的，英雄就有这个资源。
    def deco(cls):
        _registry.declare('resource', _mod_id_of(cls), id, None, cls,
                          {'max': max, 'gain': gain, 'only_in_mode': only_in_mode, 'decay': decay, 'decay_delay': decay_delay,
                           'reset_on_death': reset_on_death, 'name': name})
        return cls
    return deco


def awaken(sid, hero, name=None, desc=None, icon=None, max_level=1, weight=10, tree=1, desc_max=None):
    # 英雄专属觉醒（局内拿金杯时三选一的升级）。从零生成觉醒模块（CTalent），不克隆原版觉醒。sid 取 18500–19999 的空号（被动号段，与 @grade / @passive 共用）；
    # hero：本 mod 的 @hero（觉醒按它的 Career 归属）；max_level：最多几级（1–5，再次抽到同一个就升一级）；weight：金杯三选一里的相对权重；
    # tree：归到英雄 trees= 的第几棵树（1–3）；name / desc / icon 只有客户端用（desc 可写 {语言: [每级一条]}）。
    # 类体：mods = [{"skill": SID, "param": "节点名.参数" | cooldown | charges | charge_time | hold_move_scale | aim.<参数>,
    #                "mul": 每级倍数 | [..], "add": 每级加量 | [..]}, {"resource": id, "param": "gain", "mul": …}]
    #   对本英雄 @skill / @resource 的参数做修正（值 = 基础 × mul + add，夹到参数范围；两层同一公式，客户端经广播得到等级）；
    # attrs = [{"attr": "HPMax", "add": 每级加值 | [..], "pct": 每级百分比 | [..]}]：英雄属性（随这一级生效、升级时换成新一级的值）；
    # on_gain(cls, hero, level)：classmethod，获得 / 升级时在逻辑层调用（自由代码）。技能回调里用 awaken_level(skill 或 hero, sid) 查等级。
    # desc_max（只给 max_level=3）：满级多出的效果说明 {语言: 文本}；SDK 把它作为单独一行"满级：…"渲染进每一级的说明（不到满级时标"3 级解锁"），
    #   效果本身在回调里按 awaken_level(...) >= 3 写。只有客户端用。
    def deco(cls):
        _registry.declare('awaken', _mod_id_of(cls), sid, None, cls,
                          {'hero': hero, 'name': name, 'desc': desc, 'icon': icon, 'max_level': max_level, 'weight': weight, 'tree': tree,
                           'desc_max': desc_max})
        return cls
    return deco


def grade(sid, hero, level, name=None, desc=None):
    # 从零英雄的英雄等级被动（level 1–5 各一条；mod 英雄始终满级，所以全部生效）。sid 取 9001–9999 的空号（与 @skill 共用号段）。
    # 类体同 @awaken（只有一级）：mods（技能 / 资源参数修正）、attrs（英雄属性）、on_gain(cls, hero, level)；name / desc 只有客户端用（等级面板）。
    def deco(cls):
        _registry.declare('grade', _mod_id_of(cls), sid, None, cls, {'hero': hero, 'level': level, 'name': name, 'desc': desc})
        return cls
    return deco


def awaken_level(who, sid):
    # 某个觉醒在这个英雄（或施放这个技能的英雄）身上的等级，0 = 没有
    from . import _awaken
    return _awaken.level_of(who, sid)


def mode_of(who):
    # 英雄（或施放这个技能的英雄、被动 ctx.owner）当前所在的形态 id（@mode），不在形态里为 None
    from . import _awaken, _mode
    return _mode.mode_of(_awaken.hero_of(who))


def resource_value(who, id):
    # 资源（@resource）当前值；who 是英雄对象或技能对象（取施放者）
    from . import _awaken, _resource
    return _resource.value(_awaken.hero_of(who), id)


def resource_add(who, id, amount, why='author'):
    # 给英雄的资源加（负数为减）；夹到 [0, max]，变化时广播给客户端
    from . import _awaken, _resource
    return _resource.add(_awaken.hero_of(who), id, amount, why)


def passive(sid, name=None, desc=None, icon=None, max_level=1, active_while_dead=False):
    # 被动（原生被动 perform，从零生成）。sid 取 18500–19999 的空号（被动号段，与 @awaken / @grade 共用）；name / desc / icon 只有界面显示被动的宿主才用（本轮不进客户端）。
    # 类体：attrs = [A.add("HPMax", 800), A.pct("MoveSpeed", 10), A.dealt(15)]（持有期间的属性修正，可按等级给列表）；
    #   @on("kill", when=lambda ctx: ..., cooldown=秒, chance=0..1) def f(cls, ctx)：事件（词表见 docs/passive_and_state.md）；@every(秒) def t(cls, ctx)：周期；
    #   on_gain / on_lose(cls, hero, level)：classmethod，启用 / 停用时调（与 @awaken 同名同签名）。
    # 挂法：@hero(passives=[sid])，或代码 gfmod.grant(英雄, sid) / gfmod.revoke(英雄, sid)。active_while_dead=False：死亡 / 倒地时停用，复活时重开。
    def deco(cls):
        _registry.declare('passive', _mod_id_of(cls), sid, None, cls,
                          {'name': name, 'desc': desc, 'icon': icon, 'max_level': max_level, 'active_while_dead': active_while_dead})
        return cls
    return deco


def state(sid, name, desc=None, icon=None, kind='buff', duration=None, stack='refresh', max_stacks=1, show=True, die_remove=True,
          dying_remove=False, save=False, tags=None, effect=None, weight=0, broadcast=True, attrs_per_stack=True):
    # 从零定义的状态（游戏的 CState，从零生成）。sid 取 50000–65535；kind：buff / debuff（会被免疫负面挡住）/ special；duration：秒，None = 永久；
    # stack：refresh（单实例，再加刷新时长并 +层）/ extend（再加累加时长）/ replace（顶替）/ keep（已有就不加）/ independent（每次一个实例各自计时）；
    # max_stacks：层数上限（independent 时是实例数上限）；show：下发客户端（statedata 行 / 图标 / 层数）；icon：mod 目录里的 PNG；effect：状态期间挂在身上的现成特效预制体路径；
    # tags：平台标签（fx.dispel 按标签移除）；save：永久状态进局内存档。name / desc / icon / effect / weight 只有客户端用。
    # 类体同 @passive：attrs（attrs_per_stack=True 时按层数倍乘）、@on、@every；钩子 on_enter / on_leave / on_stack(cls, ctx)（ctx.why：expire / removed / died / disabled）。
    def deco(cls):
        _registry.declare('state', _mod_id_of(cls), sid, None, cls,
                          {'name': name, 'desc': desc, 'icon': icon, 'kind': kind, 'duration': duration, 'stack': stack, 'max_stacks': max_stacks,
                           'show': show, 'die_remove': die_remove, 'dying_remove': dying_remove, 'save': save, 'tags': tags, 'effect': effect,
                           'weight': weight, 'broadcast': broadcast, 'attrs_per_stack': attrs_per_stack})
        return cls
    return deco


def grant(who, sid, level=1):
    # 给英雄 / 怪物加一个 @passive（游戏的 AddPerform：建实例、启用；已有则改等级）。返回被动实例
    from . import _passive
    return _passive.grant(who, sid, level)


def revoke(who, sid):
    # 移除 grant 加的被动（RemovePerform：停用撤销全部效果）。返回原来有没有
    from . import _passive
    return _passive.revoke(who, sid)


def gauge(skill_obj, name):
    # 技能的仪表量（@skill(gauges=)）：按声明的曲线算这次施放的值（height 取技能放出那一刻的离地高度，charge 取蓄力比例）；客户端准星显示的是同一个数
    return _skill.gauge(skill_obj, name)


def charge(skill_obj):
    # 这次施放的蓄力比例 0..1（@skill 的节点回调里用；没有蓄力为 0）
    return _skill.charge_of(skill_obj)


# ai：@monster(skeleton=) 的嵌套类 `class AI(ai.Brain)` 用的声明词汇——ai.use(技能, weight=, dist=(近, 远), repeat=(下限, 上限), when=fn(怪物, 目标))、
# ai.phase(hp_below=0–1, add=[ai.use…], cooldown_scale=, on_enter=fn(怪物))；生成原版 PFAI 与阶段被动（_ai.py）
from . import _ai  # noqa: E402
ai = _ai.Api()
__all__ += ['ai']


def monster(sid, base=None, name=None, model=None, skeleton=None, attrs=None, elite=None, scale=None, exp=None, passives=None, tier=None, flaw=None):
    # 新增怪物。sid 取 40010–49999；种类号（DataSID）就是 sid 自己（不共用任何原版种类号），按种类的规则由平台按档位自动登记到这个号下。
    # 两种形态（base 与 skeleton 二选一，那只原版怪只借模板数值 / 模型 / 动画，并在没写 tier 时决定档位）：
    # * base=<原版怪物 SID>：base 的变体；类体覆盖实例层，嵌套类 Config 覆盖模板层（模板 = base 模板的子类，登记在自己的种类号下）。
    # * skeleton=<原版怪物 SID>：全新种类，只借骨架的模型 / 动画；技能、AI、属性全是自己的：
    #   嵌套类 `class AI(ai.Brain)` 必填（moves / phases / sense / keep_distance / tree，见 gfmod.ai）；attrs={属性: 值}（内部单位，
    #   HPMax / ArmorMax / ShieldMax = 面板 × 100，其余键取骨架第一周目的值）；
    #   scale=体型倍数（1.0 = 原大）；exp=击杀经验（奖励物品 101）。类体里的 m_* 最后覆盖实例层。
    # tier="normal" / "elite" / "boss"：档位（m_FightType 的档位位，客户端同值；按档位自动登记属性分类等），不写随 base / 骨架；
    #   elite=True / False 是 tier="elite" / "normal" 的兼容写法（两者只写一个）。
    # flaw={...}：破绽（处决者 218 的机制，见 _monsterkind）；不写 = 不登记破绽。写了就要写 tier；必填 size、unbalance_prob（精英 / Boss 还有 unbalance_kill_line）。
    # model：模型目录（外观），声明了就使用自己的模型号（= sid + 10000）；目录内容只有客户端用，逻辑层只读其 model.json 的 motion 与 body
    #   （不写 motion 的是从零的模型：体型 g_ModelDefine 整项由 body 生成）
    # passives：怪物常驻的 @passive（进模板的 m_PerformList，建怪时游戏 AddPerform 并启用；两种形态都可以用）
    def deco(cls):
        _registry.declare('monster', _mod_id_of(cls), sid, base, cls,
                          {'name': name, 'model': model, 'skeleton': skeleton, 'attrs': attrs, 'elite': elite, 'scale': scale, 'exp': exp,
                           'passives': passives, 'tier': tier, 'flaw': flaw})
        return cls
    return deco


def _norm_rooms(rooms):
    if not isinstance(rooms, (list, tuple)) or not rooms:
        raise ValueError('gfmod.level: rooms must be a non-empty list of (area, file or {file: weight})')
    lOut = []
    for tRoom in rooms:
        if not isinstance(tRoom, (list, tuple)) or len(tRoom) != 2 or isinstance(tRoom[0], bool) or not isinstance(tRoom[0], int):
            raise ValueError('gfmod.level: each room must be (area:int, file or {file: weight}), got %r' % (tRoom,))
        iArea, oLines = tRoom
        if isinstance(oLines, str):
            oLines = {oLines: 100}
        if not isinstance(oLines, dict) or not oLines:
            raise ValueError('gfmod.level: room %r needs a file path or a non-empty {file: weight}' % (iArea,))
        for sFile, iWeight in oLines.items():
            if not isinstance(sFile, str) or isinstance(iWeight, bool) or not isinstance(iWeight, int) or iWeight < 0:
                raise ValueError('gfmod.level: room %r line %r: weight must be an integer >= 0' % (iArea, sFile))
        if not any(oLines.values()):
            raise ValueError('gfmod.level: room %r: at least one line needs a weight above 0' % (iArea,))
        lOut.append((iArea, dict(oLines)))
    return lOut


def level(id, map, rooms, layer=None, slot=None, weight=100, exclusive=False, like=None, info=None, topology=None, name=None, insert_before=None):
    # 在现有地图上新增关卡，并放进第 layer 幕、第 slot 个关序的关卡池；或 insert_before=k：在原第 k 关之前插入一个只含这一关的新关序。线路 / levelinfo 是 mod 目录里的 JSON 文件
    sMod = _mod_id_of_module(sys._getframe(1).f_globals.get('__name__', ''))
    if slot is not None and insert_before is not None:
        raise ValueError('gfmod.level: give exactly one of slot= (add to a pool) or insert_before= (insert a new level slot), or neither (level used by gfmod.act)')
    if layer is None and (slot is not None or insert_before is not None):
        raise ValueError('gfmod.level: slot= / insert_before= need layer=')
    if layer is not None and slot is None and insert_before is None:
        raise ValueError('gfmod.level: give exactly one of slot= (add to a pool) or insert_before= (insert a new level slot)')
    for sKey, oVal in (('id', id), ('map', map), ('weight', weight)) + ((('layer', layer),) if layer is not None else ()) + \
            ((('slot', slot),) if slot is not None else ()) + \
            ((('insert_before', insert_before),) if insert_before is not None else ()):
        if isinstance(oVal, bool) or not isinstance(oVal, int):
            raise ValueError('gfmod.level: %s must be an integer, got %r' % (sKey, oVal))
    if weight <= 0:
        raise ValueError('gfmod.level: weight must be above 0')
    dMeta = {'map': map, 'rooms': _norm_rooms(rooms), 'layer': layer, 'slot': slot, 'weight': weight,
             'exclusive': bool(exclusive), 'like': like, 'info': info, 'topology': topology, 'name': name, 'insert_before': insert_before}
    _registry.declare('level', sMod, id, None, None, dMeta)


def game_map(id, dir):
    # mod 自带的新地图。dir 是源码里的地图目录（map.json 等），打包后变成产物里的 maps/<id>/；运行时据此登记资源并提供 mapinfo
    sMod = _mod_id_of_module(sys._getframe(1).f_globals.get('__name__', ''))
    if isinstance(id, bool) or not isinstance(id, int):
        raise ValueError('gfmod.game_map: id must be an integer, got %r' % (id,))
    if not isinstance(dir, str) or not dir:
        raise ValueError('gfmod.game_map: dir must be a non-empty string, got %r' % (dir,))
    _registry.declare('game_map', sMod, id, None, None, {'dir': dir})


def act(id, after, like, hall, slots, boss, name=None, grade_offset=0, require_unlocked=True):
    # 新增一整幕：after=原版第几幕之后（0 = 第 1 幕之前；"end" = 这名玩家能打到的最后一幕之后），like=各项按层配置沿用哪一幕，slots=每个关序的候选关。
    # require_unlocked=True（缺省）：前一幕（原版第 after 幕）这名玩家已解锁才进这一幕；False：在最大层数之外也能进，路上锁着的原版层跳过、不解锁
    sMod = _mod_id_of_module(sys._getframe(1).f_globals.get('__name__', ''))
    for sKey, oVal in (('like', like), ('hall', hall), ('boss', boss), ('grade_offset', grade_offset)):
        if isinstance(oVal, bool) or not isinstance(oVal, int):
            raise ValueError('gfmod.act: %s must be an integer, got %r' % (sKey, oVal))
    if not isinstance(slots, (list, tuple)):
        raise ValueError('gfmod.act: slots must be a list (one entry per fight slot)')
    if not isinstance(require_unlocked, bool):
        raise ValueError('gfmod.act: require_unlocked must be True / False, got %r' % (require_unlocked,))
    _registry.declare('act', sMod, id, None, None, {'after': after, 'like': like, 'hall': hall, 'slots': list(slots), 'boss': boss,
                                                    'name': name, 'grade_offset': grade_offset, 'require_unlocked': require_unlocked})


def _mod_id_of_module(sModule):
    lParts = sModule.split('.')
    if len(lParts) < 2 or lParts[0] != 'gfmods':
        raise ValueError('gfmod: level() must be called from a module inside a gfmods.<id> package (module %r)' % sModule)
    return lParts[1]


def _purge_mod_modules():
    for sName in list(sys.modules):
        if sName.startswith('gfmods.'):
            del sys.modules[sName]


def _result(session):
    dState = _registry.state()
    _log.write('boot ok=%s mods=%s weapons=%s skills=%s heroes=%s monsters=%s levels=%s maps=%s%s' % (
        dState['ok'], dState['mods'], dState['weapons'], dState['skills'], dState['heroes'], dState['monsters'], dState['levels'], dState['maps'],
        ('\n' + dState['error']) if dState['error'] else ''))
    dState['fingerprint'] = session.get('fingerprint')
    dState['hook_errors'] = list(_hooks.g_Errors)
    dState['wraps'] = ['%s.%s' % (t[0], t[1]) for t in _hooks.g_Wraps]
    try:
        dState['level_inserts'] = _insert.report()
    except Exception:
        dState['level_inserts'] = {}
        dState['inspect_error'] = traceback.format_exc()
    dState['inspect'] = {}
    try:
        for iSID in dState['weapons']:
            dState['inspect'][str(iSID)] = _apply.inspect_weapon(iSID)
    except Exception:
        dState['inspect_error'] = traceback.format_exc()
    dState['inspect_patches'] = {}
    try:
        for iSID in dState['patches']:
            dState['inspect_patches'][str(iSID)] = _apply.inspect_patch(iSID)
    except Exception:
        dState['inspect_error'] = traceback.format_exc()
    dState['inspect_monsters'] = {}
    try:
        for iSID in dState['monsters']:
            dState['inspect_monsters'][str(iSID)] = _monster.inspect_monster(iSID)
    except Exception:
        dState['inspect_error'] = traceback.format_exc()
    dState['inspect_levels'] = {}
    try:
        for iID in dState['levels']:
            dState['inspect_levels'][str(iID)] = _level.inspect_level(iID)
    except Exception:
        dState['inspect_error'] = traceback.format_exc()
    dState['inspect_maps'] = {}
    try:
        for iID in dState['maps']:
            dState['inspect_maps'][str(iID)] = _map.inspect_map(iID)
    except Exception:
        dState['inspect_error'] = traceback.format_exc()
    try:
        dState['act_layers'] = _act.report()
    except Exception:
        dState['act_layers'] = {}
        dState['inspect_error'] = traceback.format_exc()
    dState['inspect_acts'] = {}
    try:
        for sID in dState['acts']:
            dState['inspect_acts'][str(sID)] = _act.inspect_act(sID)
    except Exception:
        dState['inspect_error'] = traceback.format_exc()
    dState['inspect_heroes'] = {}
    try:
        for iSID in dState['heroes']:
            dState['inspect_heroes'][str(iSID)] = _hero.inspect_hero(iSID)
    except Exception:
        dState['inspect_error'] = traceback.format_exc()
    dState['inspect_skills'] = {}
    try:
        for iSID in dState['skills']:
            dState['inspect_skills'][str(iSID)] = _skill.inspect_skill(iSID)
    except Exception:
        dState['inspect_error'] = traceback.format_exc()
    dState['inspect_modes'] = {}
    try:
        for sId in dState['modes']:
            dState['inspect_modes'][sId] = _mode.inspect_mode(sId)
    except Exception:
        dState['inspect_error'] = traceback.format_exc()
    dState['inspect_resources'] = {}
    try:
        for sId in dState['resources']:
            dState['inspect_resources'][sId] = _resource.inspect_resource(sId)
    except Exception:
        dState['inspect_error'] = traceback.format_exc()
    dState['inspect_passives'] = {}
    dState['inspect_states'] = {}
    try:
        from . import _passive, _state
        for iSID in [d['sid'] for d in _registry.declarations('passive')]:
            dState['inspect_passives'][str(iSID)] = _passive.inspect_passive(iSID)
        for iSID in [d['sid'] for d in _registry.declarations('state')]:
            dState['inspect_states'][str(iSID)] = _state.inspect_state(iSID)
    except Exception:
        dState['inspect_error'] = traceback.format_exc()
    return dState


def _boot(session):
    _log.configure(session.get('report_path'))
    _registry.clear()
    _registry.set_status(True, '')
    _purge_mod_modules()
    lLoaded = []
    try:
        for dMod in session['mods']:
            for sMod in dMod['modules']:
                importlib.import_module('gfmods.%s.%s' % (dMod['id'], sMod))
            lLoaded.append(dMod['id'])
    except Exception:
        sErr = traceback.format_exc()
        _registry.clear()
        _purge_mod_modules()
        _apply.begin_round()      # 整套不启用：上一次改过的原版内容也还原
        _map.restore_resources()
        _registry.set_status(False, sErr)
        return _result(session)
    _registry.set_loaded_mods(lLoaded)
    _registry.set_mod_dirs(session['mods'])
    _netcheck.configure(session.get('fingerprint'), session['mods'], session.get('loader_version'), session.get('runtime_hash'))
    try:
        _registry.apply()
        _hooks.install_game_hooks()
    except Exception:
        sErr = traceback.format_exc()
        _apply.restore_patches()  # 整套不启用：本轮已经改到原版内容上的补丁撤回
        _map.restore_resources()
        _registry.set_status(False, sErr)
    return _result(session)
