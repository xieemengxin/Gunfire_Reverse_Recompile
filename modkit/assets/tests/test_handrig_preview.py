import numpy as np
import pytest

from gfassets import glb, handrig_preview as p


def bounds(center=(0,0,0),extent=(1,1,1)):
    return {'m_Center':dict(zip('xyz',center)),'m_Extent':dict(zip('xyz',extent))}


def test_bounds_excess_is_measured_in_the_actual_root_bone_space():
    m=glb.mat_trs([2,3,4],[0,0,0,1],[1,1,1])
    r=p.bbox_metrics(np.array([[2,3,4],[3.2,3,4]]),m,bounds())
    assert r['max_excess']==pytest.approx(.2)
    assert r['outside_vertices']==1 and not r['box_outside_frustum']


def test_bounds_fully_behind_near_plane_are_outside_even_with_large_x_y():
    r=p.bbox_metrics(np.array([[0,0,-1.]]),glb.IDENTITY,bounds((0,0,-1),(.1,.1,.1)))
    assert r['box_outside_frustum'] is True


def test_fingertips_require_dominant_vertex_weight_and_select_the_mesh_end():
    md={'bone_indices':[[0,1,0,0],[0,1,0,0],[0,1,0,0]],'bone_weights':[[1,0,0,0],[.4,.6,0,0],[1,0,0,0]]}
    m=[('R',md,np.array([[0.,0,0],[5,0,0],[1,0,0]]))]
    assert p.tip_selection(m,[['Tip','Other']],'Tip',[1,0,0],[0,0,0])==[(0,2)]
    assert p.tip_selection(m,[['Tip','Other']],'Missing',[1,0,0],[0,0,0])==[]


def test_template_rig_ignores_duplicate_effect_pool_nodes_under_a_prop():
    def node(name,path,children=None):
        return {'name':name,'path':path,'local':{'position':[0,0,0],'rotation':[0,0,0,1],'scale':[1,1,1]},'children':children or []}
    fx=node('pool','Home/Bip001/Bip001 Prop1/pool',[node('Bip001 effect','Home/Bip001/Bip001 Prop1/pool/Bip001 effect')])
    prop=node('Bip001 Prop1','Home/Bip001/Bip001 Prop1',[fx,fx])
    home=node('Home','Home',[node('Bip001','Home/Bip001',[prop])])
    assert [n['name'] for n in p.home_rig(home).nodes]==['Bip001','Bip001 Prop1']
