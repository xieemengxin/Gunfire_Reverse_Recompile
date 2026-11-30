# `gfmod.fx` 函数索引

签名以 `modkit/runtime/gfmod/_fx.py` 为准（每个函数的 docstring 是完整说明）；这里是一行用途 + 规范正文的位置。
`modkit/sdk/tests/test_skills.py` 断言：下表的每个名字都是 `gfmod._fx` 里的函数，`_fx` 里的每个公开函数要么在表里、要么在测试的"内部辅助"名单里。
数值：**效果函数一律是面板数**（生命 / 护盾 / 伤害），属性修正的 `add` 才是内部单位（×100）。P&S = [passive_and_state.md](../../../docs/passive_and_state.md)，SFS = [skill_from_scratch.md](../../../docs/skill_from_scratch.md)。

| 函数 | 用途 | 正文 |
|---|---|---|
| `launch(skill, victim=None, height=3.0, time=0.9, stun=None, anim=True)` | 击飞（Boss / 霸体 / 免控不吃；打英雄走原版上抛） | SFS「平台效果：击飞」 |
| `knockback(skill, victim=None, dir=None, distance=6.0, time=0.4, lift=0.0, stun=0.3, …, hit_others=None)` | 击退（撞墙伤害 / 晕、`away_from`、`airborne_scale`、撞人 `hit_others`） | SFS「平台效果：击退」 |
| `stun(skill, victim=None, time=0.9, delay=None, style="dizzy", anim=True)` | 击晕（定身 + 头顶星星；缺省等位移 / 浮空结束再晕） | SFS「受控状态」 |
| `airborne(skill_or_victim, victim=None)` | 目标此刻是否在被本平台击飞 | SFS「受控状态」 |
| `is_controlled(who)` | 本平台的控制种类：`'launch'` / `'knockback'` / `'stun'` / None | P&S §1 `fx` |
| `once_per_control(who, key)` | 目标受控且这一段控制里 key 还没触发过 → True | SFS「冷却 / 充能与触发控制」 |
| `warn(skill, at="target", radius=None, time=None)` | 地面警示圈（原版 mapeffect 1001） | SFS「怪物技能」 |
| `invulnerable(skill, time=3.0, full=False, until_skill_end=True)` | 施放者免伤（`full=True` 另免负面状态） | SFS「资源与花费」 |
| `untargetable(skill_or_hero, time=3.0, until_skill_end=True, drop_aggro=True)` | 不可命中 + 怪物不选，结束补回仇恨 | SFS「资源与花费」 |
| `is_untargetable(who)` | 是否处在不可命中里 | 同上 |
| `every_during(skill, seconds, fn, first=None)` | 技能存续期间的周期回调（技能结束 / 打断 / 死亡、`fn` 返回 False 即停） | P&S §1 `fx` |
| `victim(skill)` | 节点 Hit 回调里当前命中的受击者 | SFS「节点原语」 |
| `shield(skill_or_hero, amount)` | 回护盾（面板数，夹到上限） | P&S §1 `fx` |
| `overshield(target, amount, time, source=None, on_expire=None, on_break=None)` | 临时护盾（游戏的过量护盾，到期收回剩余） | P&S §1 `fx` |
| `overshield_left(target, source=None)` | 本平台临时护盾的剩余（按来源） | P&S §1 `fx` |
| `refund_cooldown(skill, seconds, sid=None)` | 剩余冷却减少若干秒 | SFS「冷却 / 充能与触发控制」 |
| `refund_charge(who, sid=None, n=1)` | 返还 n 格充能 | 同上 |
| `advance_recharge(who, sid=None, fraction=0.0)` | 正在恢复的那一格推进一个比例 | 同上 |
| `charges_left(who, sid=None)` | 可用充能格数 | 同上 |
| `internal_cooldown(who, key, seconds)` | 内置冷却：好了返回 True 并开始计时 | 同上 |
| `cooldown_ready(who, key)` | 只查内置冷却好没好 | 同上 |
| `chance(p)` | 按概率返回真假（与 `@on(chance=)` 同一随机源） | 同上 |
| `enemies_near(who, radius, center=None, exclude=())` | 半径内活着的敌人 | 同上 |
| `state(target, sid, time=None, stacks=1, source=None, args=None)` | 加状态（`@state` 或原生状态号：燃烧 20026 …） | P&S §1 `fx` |
| `remove_state(target, sid)` / `state_stacks(target, sid)` / `dispel(target, tag)` | 移除 / 查层数 / 按标签驱散 | P&S §1 `fx` |
| `hit(source, target, amount, element=None)` | 即时技能伤害（击杀归 source） | P&S §1 `fx` |
| `area(source, radius, amount, center=None, element=None, state=None, state_time=None, stacks=1)` | 范围伤害，可顺带加状态 | P&S §1 `fx` |
| `cast(owner, sid, target=None, data=None)` | 以服务器发起的方式放一个原版技能（`@skill` 不支持） | P&S §7 |
| `weapon_damage(skill, pct=100, explosion=False)` | 武器伤害（= `cl_action.WeaponDamage`；武器向铭刻、暴击、幸运一击生效） | [weapon_fire.md](../../../docs/weapon_fire.md)「伤害」 |
