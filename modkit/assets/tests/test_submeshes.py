import pytest
from gfassets import submeshes


def test_removes_empty_slots_in_order_and_keeps_renderer_override_correspondence():
    m={'name':'left','materials':['a','unused','b'],'submeshes':[[0,1,2],[],[3,4,5]]}
    r={'name':'target','mesh':'left','materials':['red','empty_override','blue']}
    report=submeshes.drop_empty([m],[r])
    assert m['materials']==['a','b'] and m['submeshes']==[[0,1,2],[3,4,5]]
    assert r['materials']==['red','blue'] and report==[{'mesh':'left','removed':[1]}]


def test_nonempty_slots_and_single_material_renderer_semantics_are_preserved():
    m={'name':'left','materials':['a','b'],'submeshes':[[0,1,2],[3,4,5]]}
    r={'name':'target','mesh':'left','material':'one'}
    assert submeshes.drop_empty([m],[r])==[]
    assert r=={'name':'target','mesh':'left','material':'one'} and m['materials']==['a','b']


def test_rejects_invalid_count_or_no_geometry_instead_of_hiding_errors():
    with pytest.raises(ValueError,match='没有三角形'):
        submeshes.drop_empty([{'name':'empty','materials':['a'],'submeshes':[[]]}])
    with pytest.raises(ValueError,match='materials 数量'):
        submeshes.drop_empty([{'name':'m','materials':['a','b'],'submeshes':[[0,1,2],[]]}],[{'name':'m','materials':['a']}])
