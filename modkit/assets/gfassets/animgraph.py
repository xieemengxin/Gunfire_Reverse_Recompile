"""第一人称构建描述的 controller 图：原版解码与作者输入校验；引擎胶水只按已校验图创建。"""
import math

from .herocheck_body import PTYPE

# Unity AnimatorConditionMode；编译出的数值由 Unity 编辑器入口转成引擎自己的枚举。
CONDITION_MODES = {1: 'If', 2: 'IfNot', 3: 'Greater', 4: 'Less', 6: 'Equals', 7: 'NotEqual'}


def validate(controller):
    names={s['name'] for s in controller['states']}
    parameters={}
    def number(value, where):
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value):
            raise ValueError(where+' 必须是有限数')
        return value
    for p in controller.get('parameters',[]):
        if not isinstance(p,dict) or set(p)!={'name','type','default'} or not isinstance(p['name'],str) or not p['name']:
            raise ValueError('controller.parameters 必须提供 name/type/default')
        kind=p['type']
        if isinstance(kind,bool) or not isinstance(kind,int) or kind not in PTYPE or p['name'] in parameters:
            raise ValueError('controller.parameters 参数名重复或类型无效')
        value=p['default']
        if kind in (4,9):
            if not isinstance(value,bool): raise ValueError('Bool / Trigger 的 default 必须是布尔值')
        else:
            number(value,'parameter.default')
            if kind==3 and not isinstance(value,int): raise ValueError('Int 的 default 必须是整数')
        parameters[p['name']]=kind
    for s in controller['states']:
        if 'trigger' in s:
            if s['trigger'] in parameters and parameters[s['trigger']]!=9:
                raise ValueError('state.trigger 与同名参数类型冲突')
            parameters[s['trigger']]=9
    for t in controller.get('transitions',[]):
        if not isinstance(t,dict) or set(t)!={'from','to','conditions','has_exit','exit_time','duration','offset','fixed','self','interruption','ordered'}:
            raise ValueError('controller.transitions 字段不完整或含未知字段')
        if (t['from'] is not None and t['from'] not in names) or t['to'] not in names:
            raise ValueError('controller.transitions 引用了未知状态')
        for key in ('has_exit','fixed','self','ordered'):
            if not isinstance(t[key],bool): raise ValueError('transition.'+key+' 必须是布尔值')
        for key in ('exit_time','duration','offset'):
            if number(t[key],'transition.'+key)<0: raise ValueError('transition.'+key+' 必须不小于零')
        if isinstance(t['interruption'],bool) or not isinstance(t['interruption'],int) or t['interruption'] not in range(5):
            raise ValueError('transition.interruption 必须是 Unity TransitionInterruptionSource')
        if not isinstance(t['conditions'],list): raise ValueError('transition.conditions 必须是数组')
        for c in t['conditions']:
            if not isinstance(c,dict) or set(c)!={'parameter','mode','threshold'} or c['parameter'] not in parameters:
                raise ValueError('transition.condition 缺字段或参数不存在')
            if isinstance(c['mode'],bool) or not isinstance(c['mode'],int) or c['mode'] not in CONDITION_MODES:
                raise ValueError('transition.condition.mode 无效')
            number(c['threshold'],'condition.threshold')
            if (c['mode'] in (1,2)) != (parameters[c['parameter']] in (4,9)):
                raise ValueError('transition.condition.mode 与参数类型不符')
    return controller


def controller_graph(tree, states, parameters):
    """解码同一层的状态跳转；不把“clip 不循环”误当成“播完自动回缺省”。"""
    unwrap=lambda v:v.get('data',v)
    tos={int(k):v for k,v in tree['m_TOS']}
    controller=tree['m_Controller'];transitions=[];defaults=[]
    def edge(value, origin, names):
        t=unwrap(value);destination=t['m_DestinationState']
        if not 0<=destination<len(names):
            raise ValueError('原版 controller 使用了暂不支持的子状态机跳转')
        conditions=[{'mode':unwrap(v)['m_ConditionMode'],'parameter':tos[unwrap(v)['m_EventID']],
                     'threshold':unwrap(v)['m_EventThreshold']} for v in t['m_ConditionConstantArray']]
        return {'from':origin,'to':names[destination],'conditions':conditions,'has_exit':t['m_HasExitTime'],
                'exit_time':t['m_ExitTime'],'duration':t['m_TransitionDuration'],'offset':t['m_TransitionOffset'],
                'fixed':t['m_HasFixedDuration'],'self':t['m_CanTransitionToSelf'],
                'interruption':t['m_InterruptionSource'],'ordered':t['m_OrderedInterruption']}
    for layer in controller['m_LayerArray']:
        sm=unwrap(controller['m_StateMachineArray'][unwrap(layer)['m_StateMachineIndex']])
        rows=[unwrap(v) for v in sm['m_StateConstantArray']];names=[tos[v['m_NameID']] for v in rows]
        defaults.append(names[sm['m_DefaultState']])
        for name,row in zip(names,rows):
            transitions.extend(edge(v,name,names) for v in row['m_TransitionConstantArray'])
        transitions.extend(edge(v,None,names) for v in sm['m_AnyStateTransitionConstantArray'])
    return {'states':states,'defaults':defaults,'transitions':transitions,
            'parameters':[dict(name=k,**v) for k,v in parameters.items()]}
