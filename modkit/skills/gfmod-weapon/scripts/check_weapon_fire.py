# 示例（文档性质，不属于平台 API）：武器技能（@skill(kind=...)）与 template 武器的自检。
# 运行：gfmod run modkit/skills/gfmod-weapon/scripts/check_weapon_fire.py --game <游戏目录>
# 不在对局里也能跑（打印登记）：每把 mod 武器的模板、开火槽（技能 / 连发数 / 连发间隔）、弹匣；槽里每个技能的 kind、基类与 m_PFType、
# per_trajectory 与技能缓存（EXTRATRAJECTORY）、节点图（原语、参数，W(...) 绑定写成 W(属性 ×scale +add)）。
# 在对局里再打印本地英雄手里的武器：SID、各 W 能绑定的属性的当前值（QueryAttr，含铭刻 / 秘卷修正）、槽里技能每个 W 参数此刻会取到的值
# （与客户端 SkillMath.Value / 逻辑层 _skill.node_values_of 同一公式；觉醒修正另见 check_awakens.py）。只读。
import cl_framegame
import cl_item

from gfmod import _apply, _registry, _skill
from gfmod import _skillspec as S


def local_hero():
    lGames = cl_framegame.GetAllGame()
    if not lGames:
        return None
    oGame = cl_framegame.GetGame(max(lGames))
    lPlayers = sorted(oGame.GetRealPlayers())
    return oGame.m_WarMgr.GetHeroByPlayer(lPlayers[0]) if lPlayers else None


def show_param(v):
    if isinstance(v, dict) and 'w' in v:
        return 'W(%s x%s %+g, 缺省 %s, 范围 %s–%s%s)' % (v['w'], v['scale'], v['add'], v['default'], v['min'], v['max'], ', 整数' if v['int'] else '')
    return repr(v)


def print_skill(iSID, sIndent):
    dDecl = _skill.find_decl(iSID)
    if dDecl is None:
        print('%s技能 %d：不是 @skill（原版或 @attack 技能）' % (sIndent, iSID))
        return None
    dSpec = _skill.collect(dDecl)
    dInfo = _skill.inspect_skill(iSID)
    print('%s技能 %d kind=%s pf_type=%s 基类=%s per_trajectory=%s cache_index=%s bullet_use=%s check_forbid=%s'
          % (sIndent, iSID, dSpec['kind'], dInfo.get('pf_type'), dInfo.get('module'), dSpec['per_trajectory'], dInfo.get('cache_index'),
             dInfo.get('bullet_use'), dInfo.get('check_forbid')))
    for i, n in enumerate(dSpec['nodes']):
        print('%s  节点 %d %s（%s，节点号 %d，casting=%d）' % (sIndent, i, n['name'], n['kind'], S.node_id(i), S.node_casting(dSpec['kind'], i)))
        for k in sorted(n['fixed']):
            print('%s    %s = %s' % (sIndent, k, show_param(n['fixed'][k])))
        for k in sorted(n['charge']):
            print('%s    %s = 蓄力 %s' % (sIndent, k, n['charge'][k]))
    return dSpec


for dW in _registry.declarations('weapon'):
    iSid = dW['sid']
    dInfo = _apply.inspect_weapon(iSid)
    print('武器 %d：%s base=%s template=%s 外形=%s 弹匣=%s' % (iSid, dInfo.get('name'), dW.get('base'), dInfo.get('template'), dInfo.get('shape'),
                                                   dInfo.get('bullet')))
    oCls = cl_item.GetItemCls(iSid)
    dAtt = oCls.m_ComponentAttr.get('Perform', {}).get('AttPerform', {}) if oCls else {}
    for iSlot in sorted(dAtt):
        t = dAtt[iSlot]
        print('  槽 %d：技能 %d 连发 %d 连发间隔 %s（RepeatCold，= ContCD × 25）' % (iSlot, t[0], t[1], t[2]))
        print_skill(t[0], '    ')

oHero = local_hero()
if oHero is None:
    print('不在对局中：进入关卡、拿起 mod 武器后再跑一次可以看手里武器的属性与 W 取值')
else:
    oWeapon = oHero.CurWeapon() if hasattr(oHero, 'CurWeapon') else None
    if oWeapon is None:
        print('本地英雄手里没有武器')
    else:
        iSid = oWeapon.m_SID
        dAttr = {}
        for sAttr in sorted(S.W_ATTRS):
            try:
                dAttr[sAttr] = oWeapon.QueryAttr(sAttr)
            except Exception as e:
                dAttr[sAttr] = 'err %r' % e
        print('手里的武器 %d（物品 id %s）：%s' % (iSid, oWeapon.m_ID, ' '.join('%s=%s' % kv for kv in sorted(dAttr.items()))))
        oCls = cl_item.GetItemCls(iSid)
        dAtt = oCls.m_ComponentAttr.get('Perform', {}).get('AttPerform', {}) if oCls else {}
        for iSlot in sorted(dAtt):
            dDecl = _skill.find_decl(dAtt[iSlot][0])
            if dDecl is None:
                continue
            for n in _skill.collect(dDecl)['nodes']:
                dNow = S.resolve_w(n['fixed'], lambda a: dAttr.get(a) if isinstance(dAttr.get(a), (int, float)) else None)
                lOut = ['%s=%s' % (k, dNow[k]) for k in sorted(n['fixed']) if isinstance(n['fixed'][k], dict) and 'w' in n['fixed'][k]]
                if lOut:
                    print('  槽 %d 技能 %d 节点 %s：%s' % (iSlot, dDecl['sid'], n['name'], ' '.join(lOut)))
