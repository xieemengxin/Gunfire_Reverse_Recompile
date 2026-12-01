"""怪物 FBX 构建计划（不需要 Unity）；真实导入与读包在 Windows 验收。"""
import pytest
from gfassets import monsterbuild as mb, monstercheck


def inputs():
    model = {'bundle': {'prefabs': {'body':'body'},'file':'test.bundle'}, 'body':{'physx':[.4,2], 'navmesh':[.3,1.8]}}
    spec = {'fbx':'source.fbx','clips':[{'role':r, 'name':r,'first':i*15,'last':i*15+10}
                                        for i,r in enumerate(('move','idle','die','hit','skill'))],
            'hits':[{'tag':'Monster_Weakness','center':[0,1,0],'radius':.2,'height':.4}],
            'materials':[{'name':'Skin','texture':'base.png','textures':[{'slot':'_OcclusionMap','file':'packed.png'}]}]}
    return spec,model


def test_authority_and_explicit_inputs():
    spec,model=inputs()
    s, files=mb.plan(spec,model)
    assert files == ['base.png','packed.png','source.fbx']
    assert {p['name']:p['type'] for p in s['params']} == monstercheck.PARAMS
    assert s['physx']==[.4,2] and s['navmesh']==[.3,1.8] and s['prefab']=='body'


@pytest.mark.parametrize('change', [
    lambda s:s.update(fbx='../secret.fbx'), lambda s:s['materials'][0].update(texture='Editor.cs'),
    lambda s:s['clips'][1].update(role='move'), lambda s:s['clips'][0].update(first=10,last=10),
    lambda s:s['clips'][0].update(name='idle'), lambda s:s['hits'][0].update(tag='Unknown'),
    lambda s:s['hits'][0].update(height=.1),
])
def test_invalid_description(change):
    s,m=inputs(); change(s)
    with pytest.raises(ValueError):mb.plan(s,m)
