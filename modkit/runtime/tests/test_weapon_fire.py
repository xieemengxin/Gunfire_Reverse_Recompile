# 武器技能：@skill(kind="shoot" / "charge" / "continuous")、W(...)、per_trajectory、Projectile / Charge / Beam、@weapon(template=...)
import importlib

import pytest

from test_skill import FakeSkill, apply, module


def declare_fire(game, sid=9701, kind='shoot', nodes=None, attrs=None, mod='alpha', **meta):
    gm = game.gfmod
    body = {'__module__': 'gfmods.%s.x' % mod}
    body.update(attrs or {})
    for sName, sKind, dBody in (nodes if nodes is not None else [('Bullet', 'RayCast', {})]):
        body[sName] = type(sName, (getattr(gm.node, sKind),), dict(dBody, __module__='gfmods.%s.x' % mod))
    cls = type('Fire%d' % sid, (object,), body)
    dMeta = {'key': None, 'name': {'SimpleCN': '射击%d' % sid}, 'desc': None, 'icon': None, 'cooldown': None, 'hold': False,
             'charge_time': 1.0, 'kind': kind}
    dMeta.update(meta)
    gm._registry.declare('skill', mod, sid, None, cls, dMeta)
    return cls


def declare_template_weapon(game, sid=1951, template=1002, fire=None, stats=None, ammo=None, mod='alpha', attrs=None, **meta):
    body = {'__module__': 'gfmods.%s.x' % mod}
    body.update(attrs or {})
    cls = type('Gun%d' % sid, (object,), body)
    dMeta = {'name': {'SimpleCN': '新枪'}, 'template': template, 'fire': fire if fire is not None else {0: {'skill': 9701, 'trigger': 'TRIGGER_AUTO'}},
             'stats': stats if stats is not None else {'Att': 20000, 'AttSpeed': 300}, 'ammo': ammo}
    dMeta.update(meta)
    game.gfmod._registry.declare('weapon', mod, sid, meta.pop('base', None), cls, dMeta)
    return cls


class ChainSkill(FakeSkill):
    """GetCurCartoon 返回正在 InitSuccess 的节点（真游戏在 DelayInit / Update 里设好），测试按需改 cur。"""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.cur = {}

    def GetCurCartoon(self):
        return self.cur


def apply_err(game):
    try:
        apply(game)
    except ValueError as e:
        return [str(e)]
    return []


def calls(game, name):
    return [c for c in importlib.import_module('cl_action').g_Calls if c[0] == name]


# ---- 基类与字段 ----

def test_shoot_perform_fields(game):
    declare_fire(game)
    apply(game)
    oCls = game.cl_perform.GetPerformModule(9701)
    attack = importlib.import_module('cl_perform.attack')
    assert oCls.__mro__[1] is attack.CPerform and oCls.m_PFType == attack.PF_TYPE_SHOOT
    assert oCls.m_CheckForbid == 1001 and oCls.m_ForbidRule == 0 and oCls.m_BulletUse == 1
    assert oCls.m_BaseAttrData == {'ColdTime': 0, 'AttDistance': 0, 'ChargeTime': 0}
    assert not hasattr(oCls, 'CanUse') or oCls.CanUse is attack.CPerform.CanUse       # 不参与 @skill 之间的阻塞
    assert module(game, 9701).GetSkillCacheIndex() == []


@pytest.mark.parametrize('kind,base', [('charge', 'CChargePerform'), ('continuous', 'CContinuousPerform')])
def test_charge_and_continuous_bases(game, kind, base):
    first = ('Hold', 'Charge', {}) if kind == 'charge' else ('Ray', 'Beam', {})
    nodes = [first] + ([('Arrow', 'Projectile', {})] if kind == 'charge' else [])
    declare_fire(game, kind=kind, nodes=nodes)
    apply(game)
    attack = importlib.import_module('cl_perform.attack')
    assert game.cl_perform.GetPerformModule(9701).__mro__[1] is getattr(attack, base)


@pytest.mark.parametrize('meta', [{'cooldown': 3.0}, {'key': 'Z'}, {'hold': True}, {'charges': 2}, {'aim': {'max_range': 10}}])
def test_weapon_kind_rejects_hero_only_params(game, meta):
    declare_fire(game, **meta)
    errs = apply_err(game)
    assert any('9701' in e and 'kind="shoot"' in e for e in errs), errs


def test_charge_kind_needs_charge_first(game):
    declare_fire(game, kind='charge', nodes=[('Arrow', 'Projectile', {})])
    errs = apply_err(game)
    assert any('node.Charge' in e for e in errs), errs


def test_charge_node_not_allowed_in_hero_skill(game):
    declare_fire(game, kind='active', cooldown=5.0, nodes=[('Hold', 'Charge', {})])
    errs = apply_err(game)
    assert any('Charge' in e for e in errs), errs


# ---- W(...) ----

def test_w_binds_weapon_attrs(game):
    W = game.gfmod.W
    declare_fire(game, nodes=[('Bullet', 'RayCast', {'distance': W('AttDis'), 'pierce': W('Pierce'), 'speed': W('BulletSpeed', scale=0.5)})])
    apply(game)
    c0 = module(game, 9701).CCartoon0
    sk = FakeSkill()
    sk.m_Cache.update({'AttDis': 90, 'Pierce': 3, 'BulletSpeed': 150})
    c0.Init(sk, {}, 0, 0)
    cls, args, kw = sk.m_Shown[0]
    assert args == (3, 90.0, 75.0)
    sk2 = FakeSkill()
    sk2.m_Cache.update({'AttDis': 900, 'Pierce': 3, 'BulletSpeed': 150})     # 超出参数范围：夹到 200
    c0.Init(sk2, {}, 0, 0)
    assert sk2.m_Shown[0][1][1] == 200.0


def test_w_default_when_attr_missing(game):
    W = game.gfmod.W
    declare_fire(game, nodes=[('Boom', 'DirectPos', {'radius': W('Radius', default=2.5)})])
    apply(game)
    sk = FakeSkill()
    module(game, 9701).CCartoon0.Init(sk, {}, 0, 0)
    assert sk.m_Shown[0][1][0] == [2.5]


def test_w_then_awaken_modifier_same_pipeline(game, monkeypatch):
    W = game.gfmod.W
    declare_fire(game, nodes=[('Bullet', 'RayCast', {'distance': W('AttDis')})])
    apply(game)
    awaken = importlib.import_module('gfmod._awaken')
    monkeypatch.setattr(awaken, 'adjust_node', lambda hero, sid, node, vals: dict(vals, distance=vals['distance'] * 2))
    sk = FakeSkill()
    sk.m_Cache['AttDis'] = 40
    module(game, 9701).CCartoon0.Init(sk, {}, 0, 0)
    assert sk.m_Shown[0][1][1] == 80.0          # 基础值来自武器属性，再乘觉醒修正


def test_w_rejected_in_hero_skill(game):
    W = game.gfmod.W
    declare_fire(game, kind='active', cooldown=5.0, key='Z', nodes=[('Bullet', 'RayCast', {'distance': W('AttDis')})])
    errs = apply_err(game)
    assert any('W(...)' in e for e in errs), errs


def test_w_unknown_attr(game):
    W = game.gfmod.W
    declare_fire(game, nodes=[('Bullet', 'RayCast', {'distance': W('Att')})])
    errs = apply_err(game)
    assert any('能绑定的武器属性' in e for e in errs), errs


# ---- per_trajectory ----

def test_per_trajectory_builds_one_chain_per_bullet(game):
    declare_fire(game, nodes=[('Bullet', 'RayCast', {}), ('Boom', 'DirectPos', {'center': 'prev_end'})], attrs={'per_trajectory': True})
    apply(game)
    oMod = module(game, 9701)
    assert oMod.GetSkillCacheIndex() == [14]
    sk = ChainSkill()
    sk.m_Cache['Trajectory'] = 300
    mobject = importlib.import_module('cl_perform.cartoon.mobject')
    del mobject.g_Calls[:]
    oMod.Action(sk)
    inits = [(c[0], c[2]['ID']) for c in mobject.g_Calls]
    assert inits == [(oMod.CCartoon0, 0), (oMod.CCartoon0, 1), (oMod.CCartoon0, 2)]       # 同号节点，序号 0..2（节点号 (0<<8)+k）
    # 第 1 条链的子弹结束：建它自己的爆炸（序号按建的次序，LoopID = 链号 1）
    sk.cur = {'ID': 1, 'LoopID': 1}
    del mobject.g_Calls[:]
    oMod.CCartoon0.End(sk)
    assert [(c[0], c[2]['ID']) for c in mobject.g_Calls] == [(oMod.CCartoon1, 256)]


def test_per_trajectory_counts_hits_per_chain(game):
    declare_fire(game, nodes=[('Bullet', 'RayCast', {}), ('Boom', 'DirectPos', {'when': 'after_hit'})], attrs={'per_trajectory': True})
    apply(game)
    oMod = module(game, 9701)
    sk = ChainSkill()
    sk.m_Cache['Trajectory'] = 200
    oMod.Action(sk)
    mobject = importlib.import_module('cl_perform.cartoon.mobject')
    sk.cur = {'LoopID': 0}
    sk.m_Update['CurVID'] = 5
    oMod.CCartoon0.Hit(sk)                       # 链 0 命中
    del mobject.g_Calls[:]
    sk.cur = {'LoopID': 1}
    oMod.CCartoon0.End(sk)                       # 链 1 没命中：不建爆炸
    assert mobject.g_Calls == []
    sk.cur = {'LoopID': 0}
    oMod.CCartoon0.End(sk)
    assert [c[0] for c in mobject.g_Calls] == [oMod.CCartoon1]


def test_trajectory_count_bounds(game):
    S = importlib.import_module('gfmod._skillspec')
    assert S.trajectory_count(0) == 1 and S.trajectory_count(3) == 3 and S.trajectory_count(99) == S.MAX_TRAJECTORY


def test_shoot_nodes_use_casting_zero(game):
    declare_fire(game)
    apply(game)
    oMod = module(game, 9701)
    seen = []
    orig = oMod.CCartoon0.Init.__func__

    def spy(cls, skill, cartoon, casting=1, index=0, **kw):
        seen.append((casting, index))
        return orig(cls, skill, cartoon, casting, index)
    oMod.CCartoon0.Init = classmethod(spy)
    oMod.Action(ChainSkill())
    assert seen == [(0, 0)]           # 原版 p9002：casting=0


# ---- 节点原语 ----

def test_projectile_logic_args(game):
    declare_fire(game, nodes=[('Shell', 'Projectile', {'speed': 40.0, 'gravity': 12.0, 'radius': 0.3, 'bounces': 2, 'bounce': 0.5,
                                                       'fuse': 2.5, 'pierce': 0})])
    apply(game)
    sk = FakeSkill(net={0: {'SpeedVector': (0.0, 0.0, 40.0)}})
    module(game, 9701).CCartoon0.Init(sk, {}, 0, 0)
    cls, args, kw = sk.m_Shown[0]
    assert args == (0.3, (0.0, 6.0, 0.0), (0.5, 0.5), 250, True, False)      # vAccelerate = (0, 18 - gravity, 0)：逻辑层场景重力 GAME_GRAVITY = -18
    assert kw['pierce'] == 0 and kw['innerRadius'] == 0.0 and kw['hitUnitBounciness'] == (0, 0)


def test_projectile_needs_start_and_speed_vector(game):
    declare_fire(game, nodes=[('Shell', 'Projectile', {})])
    apply(game)
    sk = FakeSkill(net={0: {'Start': (0, 0, 0)}}, complete=False)
    module(game, 9701).CCartoon0.Init(sk, {}, 0, 0)
    assert sk.halted == ['gfmod-nodata']


def test_projectile_bounces_zero_ends_on_scenery(game):
    declare_fire(game, nodes=[('Shell', 'Projectile', {'bounces': 0})])
    apply(game)
    sk = FakeSkill(net={0: {'SpeedVector': (0.0, 0.0, 30.0)}})
    module(game, 9701).CCartoon0.Init(sk, {}, 0, 0)
    assert sk.m_Shown[0][1][5] is True


def test_projectile_carrier_must_be_game_path(game):
    declare_fire(game, nodes=[('Shell', 'Projectile', {'carrier': 'gfmod:orb'})])
    errs = apply_err(game)
    assert any('carrier' in e for e in errs), errs


def test_directpos_explosion_flags(game):
    declare_fire(game, nodes=[('Boom', 'DirectPos', {'explosion': True, 'multiple_explode': True})])
    apply(game)
    sk = FakeSkill()
    module(game, 9701).CCartoon0.Init(sk, {}, 0, 0)
    kw = sk.m_Shown[0][2]
    assert kw['explosion'] is True and kw['multipleExplode'] is True and kw['explosionDelay'] == 10


def test_raycast_speed_and_hero_default_unchanged(game):
    declare_fire(game, nodes=[('Bullet', 'RayCast', {'speed': 120.0})])
    from test_skill import declare_skill
    declare_skill(game, sid=9082, nodes=[('Ray', 'RayCast', {})])
    apply(game)
    sk = FakeSkill()
    module(game, 9701).CCartoon0.Init(sk, {}, 0, 0)
    assert sk.m_Shown[0][1][2] == 120.0
    sk2 = FakeSkill()
    module(game, 9082).CCartoon0.Init(sk2, {}, 1, 0)
    assert sk2.m_Shown[0][1][2] == 500.0        # 英雄技能的 RayCast 缺省仍是命中扫描


def test_charge_records_ratio_and_gates_chain(game):
    declare_fire(game, kind='charge', nodes=[('Hold', 'Charge', {'max_level': 4}),
                                             ('Arrow', 'Projectile', {'speed': 20.0}, )],
                 attrs={'per_trajectory': True})
    apply(game)
    oMod = module(game, 9701)
    c0 = oMod.CCartoon0
    sk = ChainSkill()
    sk.m_Cache['Trajectory'] = 200
    mobject = importlib.import_module('cl_perform.cartoon.mobject')
    del mobject.g_Calls[:]
    oMod.Action(sk)
    assert [c[0] for c in mobject.g_Calls] == [c0]            # Charge 节点只有一个（分叉在它之后）
    assert sk.m_Shown[0][1] == (10, 4, 0, False, True)        # (间隔 1/100 秒, 最大等级, 每级耗弹, 自动结束, 可提前松开)
    c0.OnArrive(sk, {'ChargeLevel': 0, 'MaxChargeLevel': 4})
    del mobject.g_Calls[:]
    c0.End(sk)
    assert mobject.g_Calls == []                             # 0 级松开：原版不射箭
    c0.OnArrive(sk, {'ChargeLevel': 3, 'MaxChargeLevel': 4})
    assert game.gfmod.charge(sk) == 0.75
    c0.End(sk)
    assert [c[0] for c in mobject.g_Calls] == [oMod.CCartoon1, oMod.CCartoon1]     # 按弹丸数分两条链


def test_charge_interpolation_after_charge_node(game):
    declare_fire(game, kind='charge', nodes=[('Hold', 'Charge', {}), ('Arrow', 'Projectile', {'charge': {'speed': [10.0, 50.0]}})])
    apply(game)
    oMod = module(game, 9701)
    sk = ChainSkill()
    oMod.CCartoon0.OnArrive(sk, {'ChargeLevel': 5, 'MaxChargeLevel': 10})
    oMod.CCartoon1.Init(sk, {}, 0, 0)
    assert oMod.CCartoon1.param(sk, 'speed') == 30.0


def test_beam_logic_args(game):
    W = game.gfmod.W
    declare_fire(game, kind='continuous', nodes=[('Ray', 'Beam', {'distance': W('AttDis'), 'pierce': 2})])
    apply(game)
    sk = FakeSkill()
    sk.m_Cache['AttDis'] = 25
    module(game, 9701).CCartoon0.Init(sk, {}, 1, 0)
    cls, args, kw = sk.m_Shown[0]
    assert args == (2, 25.0) and kw['isCostBullet'] is True and kw['UseLineRender'] is True


def test_weapon_damage_helper(game):
    sk = FakeSkill()
    sk.m_Update['CurVID'] = 42
    game.gfmod.fx.weapon_damage(sk, pct=150, explosion=True)
    assert calls(game, 'WeaponDamage')[-1] == ('WeaponDamage', 42, {'Att': 150}, True)
    with pytest.raises(ValueError):
        game.gfmod.fx.weapon_damage(sk, pct=-1)


def test_weapon_shot_does_not_block_hero_skills(game):
    declare_fire(game)
    apply(game)
    sk = ChainSkill()
    module(game, 9701).Action(sk)
    assert importlib.import_module('gfmod._skill').g_Active == {}


# ---- @weapon(template=...) ----

def test_template_weapon_built_from_scratch(game):
    declare_fire(game)
    declare_template_weapon(game, fire={0: {'skill': 9701, 'trigger': 'TRIGGER_AUTO', 'burst': 3, 'burst_interval': 0.08},
                                        1: {'skill': 9701, 'trigger': 'TRIGGER_SINGLE'}},
                            stats={'Att': 22000, 'AttSpeed': 120, 'Trajectory': 300, 'Radius': 3},
                            ammo={'type': 'special', 'clip': 6, 'reload_time': 2.2})
    assert apply_err(game) == []
    oCls = game.cl_item.GetItemCls(1951)
    tpl = game.cl_item.GetItemCls(1002)
    assert tpl not in oCls.__mro__ and oCls.__mro__[1].__name__ == 'CWeaponData'       # 不继承模板的类
    assert oCls.m_ItemAttr['Att'] == 22000 and oCls.m_ItemAttr['Trajectory'] == 300 and oCls.m_ItemAttr['AIAttSpeed'] == 120
    assert oCls.m_ItemAttr['BulletSpeed'] == 150 and 'Fire' not in oCls.m_ComponentAttr       # 平台缺省，不取模板的值 / 组件
    assert oCls.m_ComponentAttr['Perform']['AttPerform'] == {0: (9701, 3, 200, 0), 1: (9701, 1, 0, 0)}
    assert oCls.m_ComponentAttr['Bullet']['MaxBullet'] == 6 and oCls.m_ComponentAttr['Bullet']['BulletType'] == 4504
    assert oCls.m_ComponentAttr['Bullet']['FillTime'] == 220 and oCls.m_ComponentAttr['Bullet']['Fill'] == 1003
    assert oCls.m_Type == tpl.m_Type and oCls.m_ClassifyTag == tpl.m_ClassifyTag and oCls.m_Name == '新枪'
    assert oCls.m_CBFuncAction == {}                 # 模板的特殊机制不带过来
    assert game.gfmod._apply.inspect_weapon(1951)['template'] == 1002


def test_template_by_type_name_and_ammo_from_template(game):
    declare_fire(game)
    declare_template_weapon(game, template='rifle')
    apply(game)
    oCls = game.cl_item.GetItemCls(1951)
    assert oCls.m_ComponentAttr['Bullet'] == game.cl_item.GetItemCls(1002).m_ComponentAttr['Bullet']


@pytest.mark.parametrize('kw,needle', [
    ({'base': 1002}, 'base and template'),
    ({'fire': {0: {'skill': 9701, 'trigger': 'TRIGGER_CONTINUE'}}}, 'kind="shoot"'),
    ({'fire': {0: {'skill': 9701, 'trigger': 'TRIGGER_AUTOMATIC'}}}, '客户端认得'),
    ({'stats': {'AttSpeed': 100}}, 'Att'),
    ({'template': 9999}, 'template'),
])
def test_template_weapon_errors(game, kw, needle):
    declare_fire(game)
    declare_template_weapon(game, **kw)
    errs = apply_err(game)
    assert any(needle in e for e in errs), errs


def test_hero_skill_in_weapon_slot_rejected(game):
    from test_skill import declare_skill
    declare_skill(game, sid=9083)
    declare_template_weapon(game, fire={0: {'skill': 9083, 'trigger': 'TRIGGER_SINGLE'}})
    errs = apply_err(game)
    assert any('英雄技能' in e for e in errs), errs


# ---- 示例 mod：源码原样执行，SDK 提取的节点图与运行时生成的一致 ----

def test_example_ricochet_boots_and_matches_sdk(game, finder_mod, tmp_path):
    import os
    import sys
    import types
    from test_boot import add_mods, session
    modkit = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    src = os.path.join(modkit, 'examples', 'example_ricochet', 'logic', 'ricochet.py')
    with open(src, encoding='utf-8') as f:
        files = {'ricochet.py': f.read()}
    # 假游戏里没有烈焰弹丸（1205）：按真游戏的样子补一把当模板
    weapondata = importlib.import_module('cl_platformdata.pc.weapon.weapondata')
    tpl = types.ModuleType('cl_platformdata.pc.weapon.i1205')
    tpl.CItem = type('CItem', (weapondata.CWeaponData,), {'m_SID': 1205, 'm_Shape': 1205, 'm_Type': 2, 'm_ClassifyTag': (2, 4),
                                                         'm_ComponentAttr': {'Bullet': {'BulletType': 4503, 'MaxBullet': 6}, 'Hold': {'X': 1}}})
    game.cl_item.g_ItemModule[1205] = tpl
    mods = add_mods(tmp_path, finder_mod, [('example_ricochet', files)])
    st = game.gfmod._boot(session(mods))
    assert st['ok'], st['error']
    assert st['weapons'] == [1951, 1952] and sorted(st['skills']) == [9861, 9862, 9863]
    cannon = game.cl_item.GetItemCls(1951)
    assert cannon.m_Shape == 1205 and cannon.m_ComponentAttr['Perform']['AttPerform'] == {0: (9861, 1, 0, 0)}
    assert cannon.m_ComponentAttr['Hold'] == {'X': 1} and cannon.m_ComponentAttr['Bullet']['BulletType'] == 4504
    gun = game.cl_item.GetItemCls(1952)
    assert gun.m_ComponentAttr['Perform']['AttPerform'] == {0: (9862, 1, 0, 0), 1: (9863, 3, 200, 0)} and gun.m_ItemAttr['Trajectory'] == 300
    attack = importlib.import_module('cl_perform.attack')
    for sid in (9861, 9862, 9863):
        assert game.cl_perform.GetPerformModule(sid).m_PFType == attack.PF_TYPE_SHOOT
        assert st['inspect_skills'][str(sid)]['kind'] == 'shoot'
    assert module(game, 9862).GetSkillCacheIndex() == [14] and module(game, 9861).GetSkillCacheIndex() == []
    sys.path.insert(0, os.path.join(modkit, 'sdk'))
    try:
        extract = importlib.import_module('gfmod_sdk.extract')
        decls = [d for d in extract.read_declarations(src) if d['kind'] == 'skill']
    finally:
        sys.path.remove(os.path.join(modkit, 'sdk'))
    for d in decls:
        for n, c in zip(d['nodes'], importlib.import_module('gfmod._skill').node_classes(module(game, d['sid']))):
            assert c._gf_fixed == n['params'] and c._gf_kind == n['kind']      # 两层参数（含 W 绑定）同一份
    # 回弹炮一发：弹体 -> 引信 / 命中后爆炸，伤害走 WeaponDamage（爆炸那一下按爆炸结算）
    oMod = module(game, 9861)
    sk = ChainSkill(net={0: {'SpeedVector': (0.0, 0.0, 32.0)}})
    sk.m_Cache.update({'BulletSpeed': 32, 'Radius': 3, 'AttDis': 90})
    oMod.Action(sk)
    assert sk.m_Shown[0][1][0] == 0.18
    sk.m_Update['CurVID'] = 9
    oMod.CCartoon0.Hit(sk)
    oMod.CCartoon0.End(sk)
    oMod.CCartoon1.Hit(sk)
    assert [c[2:] for c in calls(game, 'WeaponDamage')[-2:]] == [({'Att': 40}, False), ({'Att': 100}, True)]
    assert sk.m_Shown[1][1][0] == [3.0] and sk.m_Shown[1][2]['explosion'] is True


# ---- 武器组件：实机武器箱里 template 武器创建时抛 AttributeError（铭刻组件构造时要手持组件，Hold 排在了 Inscription 后面） ----

def test_template_components_in_game_order_and_create(game):
    from test_inscribe import FakeGame as InsGame
    declare_fire(game)
    declare_template_weapon(game)
    apply(game)
    oCls = game.cl_item.GetItemCls(1951)
    assert list(oCls.m_ComponentAttr) == ['Enhance', 'Bullet', 'Perform', 'Hold', 'Snipe', 'Inscription']      # 原版 115 把武器的次序
    assert oCls.m_ComponentAttr['Hold'] == game.cl_item.GetItemCls(1002).m_ComponentAttr['Hold']             # 手持移速取模板
    item = oCls.Create(InsGame(), 0, 1)              # 照真游戏 _InitComponent 的次序逐个建组件，铭刻组件构造时查 Hold
    assert item.GetComponent('Inscription') is not None and item.GetComponent('Hold') is not None


def test_template_without_hold_gets_default_components(game):
    import types
    weapondata = importlib.import_module('cl_platformdata.pc.weapon.weapondata')
    tpl = types.ModuleType('cl_platformdata.pc.weapon.i1205')
    tpl.CItem = type('CItem', (weapondata.CWeaponData,), {'m_SID': 1205, 'm_Type': 2, 'm_ComponentAttr': {'Inscription': {}, 'Bullet': {'BulletType': 4503}}})
    game.cl_item.g_ItemModule[1205] = tpl
    declare_fire(game)
    declare_template_weapon(game, template=1205)
    apply(game)
    comp = game.cl_item.GetItemCls(1951).m_ComponentAttr
    assert list(comp) == ['Enhance', 'Bullet', 'Perform', 'Hold', 'Snipe', 'Inscription'] and comp['Hold']['HoldAction'] is None


@pytest.mark.parametrize('comp,needle', [
    ({'Inscription': {}, 'Hold': {}}, 'created before'),
    ({'Inscription': {}}, 'created before'),
    ({'Bullet': {}}, 'missing'),
])
def test_check_components(game, comp, needle):
    with pytest.raises(ValueError, match=needle):
        game.gfmod._apply.check_components(1951, comp, ('Bullet', 'Perform') if needle == 'missing' else ())


def test_bad_component_order_fails_whole_mod(game):
    # base 武器的类体把 Inscription 写在了没有 Hold 的组件表里：整轮回滚，武器不进任何表（不会出现在武器箱里）
    import types
    weapondata = importlib.import_module('cl_platformdata.pc.weapon.weapondata')
    base = types.ModuleType('cl_platformdata.pc.weapon.i1205')
    base.CItem = type('CItem', (weapondata.CWeaponData,), {'m_SID': 1205, 'm_Type': 2, 'm_ComponentAttr': {'Bullet': {'BulletType': 4503}}})
    game.cl_item.g_ItemModule[1205] = base
    cls = type('Bad', (object,), {'__module__': 'gfmods.alpha.x', 'm_ComponentAttr': {'Inscription': {}}})
    game.gfmod._registry.declare('weapon', 'alpha', 1953, 1205, cls, {'name': 'bad'})
    errs = apply_err(game)
    assert any('created before' in e for e in errs), errs
    assert 1953 not in game.pc.g_WeaponPut and game.cl_item.GetItemCls(1953) is None


@pytest.mark.parametrize('drop,expect', [(None, False), (True, True), (False, False)])
def test_template_weapon_drop_pool_only_when_declared(game, drop, expect):
    declare_fire(game)
    declare_template_weapon(game, drop=drop)
    apply(game)
    assert (1951 in game.pc.g_WeaponPut) is expect and (1951 in game.pc.g_WeaponInternalPut) is expect
    assert 1951 in game.pc.g_WeaponUnlock and game.pc.g_ItemPath[1951] == 'weapon'


def test_base_weapon_still_drops_by_default(game):
    from test_registry import declare_weapon
    declare_weapon(game, sid=1901)
    apply(game)
    assert 1901 in game.pc.g_WeaponPut
