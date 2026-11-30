import copy

import pytest
from gfassets import animgraph, handrig


def edge(origin,target,condition=None,exit=False):
    return {'from':origin,'to':target,'conditions':[] if condition is None else [{'parameter':condition,'mode':1,'threshold':0}],
            'has_exit':exit,'exit_time':.8,'duration':.25,'offset':.03,'fixed':True,'self':True,'interruption':0,'ordered':True}


def graph():
    return {'defaults':['native_default'],'states':[],
            'parameters':[{'name':n,'type':9,'default':False} for n in ['Charge','Shoot','Throw']],
            'transitions':[edge(None,'Charge','Charge'),edge('Charge','Shoot','Shoot'),edge('Shoot','native_default',exit=True),
                           edge(None,'Throw','Throw'),edge('Throw','native_default',exit=True)]}


def description():
    return {'controller':{'default':'Hidden','states':[{'name':'Hidden'}]},'renderers':[{'name':'hero_fpp_540_A_L'},{'name':'hero_fpp_540_A_R'},{'name':'Accessory'}]}


def test_imported_hold_does_not_automatically_exit_just_because_clip_is_not_looped():
    desc=description()
    handrig.add_imported_states(desc,[{'name':n,'take':n,'loop':False,'speed':1} for n in ['Charge','Shoot','Throw']],540,graph())
    animgraph.validate(desc['controller'])
    charge=next(s for s in desc['controller']['states'] if s['name']=='Charge')
    assert 'next' not in charge
    transitions=desc['controller']['transitions']
    assert next(t for t in transitions if t['from']=='Charge')==edge('Charge','Shoot','Shoot')
    assert next(t for t in transitions if t['from']=='Shoot')==edge('Shoot','Hidden',exit=True)
    assert charge['renderers']['Accessory'] is False


def test_import_requires_a_closed_state_graph_but_preserves_authored_state_exit():
    with pytest.raises(ValueError,match='依赖未导入'):
        handrig.add_imported_states(description(),[{'name':'Charge','take':'Charge','loop':False,'speed':1}],540,graph())
    desc=description();desc['controller']['states'].append({'name':'Throw','take':'my_throw','next':'Hidden'})
    handrig.add_imported_states(desc,[{'name':'Throw','take':'Throw','loop':False,'speed':1}],540,graph())
    assert desc['controller']['states'][1]['take']=='my_throw'
    assert not any(t['from']=='Throw' for t in desc['controller']['transitions'])


def test_controller_rejects_invalid_parameters_targets_and_transition_types():
    desc=description();g=graph()
    handrig.add_imported_states(desc,[{'name':'Throw','take':'Throw','loop':False,'speed':1}],540,g)
    for mutate in [lambda c:c['parameters'][0].update(type=2),lambda c:c['transitions'][0].update(to='missing'),
                   lambda c:c['transitions'][0].update(duration=-1),lambda c:c['transitions'][0]['conditions'][0].update(parameter='missing'),
                   lambda c:c['transitions'][0]['conditions'][0].update(mode=6)]:
        changed=copy.deepcopy(desc['controller']);mutate(changed)
        with pytest.raises(ValueError):animgraph.validate(changed)
