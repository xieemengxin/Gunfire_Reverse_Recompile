"""FPP 作者骨架完整解算；不读用户素材，不假造实机结果。"""
import copy
import json
from pathlib import Path

import pytest

from gfassets import glb, handrig as h, handskel, retarget as rt, skelmap
from gfassets.rigmath import qaxis
from test_heromodel import snapshot, template_nodes, declaration


def vector():
    return json.loads((Path(__file__).parent / "data/hand_pose_vectors.json").read_text(encoding="utf-8"))


def test_handwritten_both_arms_pose_matches_shared_geometric_expectations():
    data = vector(); profile = data["profile"]
    result = h.solve(profile, data["templates"])
    for got, want in zip(result["world"], data["world_positions"]):
        assert got["position"] == pytest.approx(want, abs=1e-8)
    for reach in result["reach"]:
        assert reach["error"] < 1e-8 and reach["extension"] == 0
    assert result["local"][7]["position"] == pytest.approx([.1, .2, 0], abs=1e-8)


def test_complete_pose_is_equivariant_under_common_translation_and_rotation():
    data = vector(); q = qaxis([1, 2, 3], 73); offset = [2, -3, 4]
    templates = [{"position": rt.add(rt.qrot(q, t["position"]), offset), "rotation": rt.qmul(q, t["rotation"])} for t in data["templates"]]
    result = h.solve(data["profile"], templates)
    for got, want in zip(result["world"], data["world_positions"]):
        assert got["position"] == pytest.approx(rt.add(rt.qrot(q, want), offset), abs=1e-7)


def test_prepare_preserves_custom_hierarchy_and_weights_with_one_uniform_scale():
    source = snapshot(); source["actions"] = {}
    parent = source["nodes"][-1]["path"]
    source["nodes"].append({"name": "Sleeve", "path": parent + "/Sleeve", "parent": parent, "position": [.02, 0, 0],
                            "rotation": [0, 0, 0, 1], "scale": [1, 1, 1], "bone": True})
    source["meshes"][0]["weights"][0] = [[parent + "/Sleeve", 1]]
    config = declaration();config["fpp"]["scale"] = 1.8
    data, report = h.prepare(source, template_nodes(), config)
    assert report["target_bones"] == report["source_bones"] == len(source["nodes"])
    assert len(data["nodes"]) == len(source["nodes"])
    assert all(n["name"].startswith(skelmap.SPEC["namespace"]) for n in data["nodes"])
    assert data["meshes"][0]["positions"][0] == pytest.approx(rt.mul(source["meshes"][0]["positions"][0], 1.8))
    assert data["meshes"][0]["weights"][0][0][0].endswith("gfmod:Sleeve")
    tp = skelmap.Rig(template_nodes())
    result = h.solve(data["hand_rig"], h.template_pose(data["hand_rig"], tp, {}))
    for a in data["hand_rig"]["arms"]:
        positions = [result["world"][i]["position"] for i in a["bones"]]
        for i, length in enumerate(a["lengths"]):
            assert rt.length(rt.sub(positions[i + 1], positions[i])) == pytest.approx(length, abs=1e-8)


def test_offsets_are_in_template_hand_space_and_rotation_does_not_move_the_wrist():
    data = vector();p = data["profile"];p["stretch"] = .5
    p["arms"][1]["position"] = [.03, .02, 0];p["arms"][1]["rotation"] = qaxis([0, 0, 1], 35)
    data["templates"][5]["rotation"] = qaxis([0, 1, 0], 20)
    got = h.solve(p, data["templates"])
    expected = rt.add(data["templates"][5]["position"], rt.qrot(data["templates"][5]["rotation"], [.03, .02, 0]))
    assert got["world"][p["arms"][1]["bones"][2]]["position"] == pytest.approx(expected, abs=1e-8)
    expected_q = rt.qmul(data["templates"][5]["rotation"], p["arms"][1]["rotation"])
    assert abs(rt.dot(got["world"][p["arms"][1]["bones"][2]]["rotation"], expected_q)) == pytest.approx(1, abs=1e-8)


def test_left_skin_rejects_opposite_arm_and_non_author_bones():
    from gfassets import handrig_check
    resource = {'prefab': 'rig', 'profile': vector()['profile']}
    assert handrig_check.skin_paths(resource, ['Body/L/Lower', 'Body/L/Lower/Hand'], 'L') == []
    assert handrig_check.skin_paths(resource, ['Body/R/Lower/Hand'], 'L')
    assert handrig_check.skin_paths(resource, ['Bip001 R Hand'], 'R')


def test_biped_hinge_axis_chooses_the_native_elbow_not_its_mirror():
    # 原版骨向 -X、肘绕局部 +Z 弯曲；n×目标方向须使用 -Z 才落在模板肘的一侧。
    shoulder=[0,0,0];elbow=[-.6,0,0]
    forearm=qaxis([0,0,1],60)
    wrist=rt.add(elbow,rt.qrot(forearm,[-.4,0,0]))
    normal=rt.qrot(forearm,skelmap.SPEC['fpp']['hinge'])
    got=rt.two_bone(shoulder,wrist,.6,.4,normal,[-1,0,0])
    assert got['elbow']==pytest.approx(elbow,abs=1e-8)


def test_twist_sibling_inherits_ik_swing_and_cannot_belong_to_the_opposite_skin():
    from gfassets import handrig_check
    data=vector();result=h.solve(data['profile'],data['templates'])
    assert rt.qrot(result['world'][9]['rotation'],[1,0,0])==pytest.approx([12/13,-5/13,0],abs=1e-8)
    assert handrig_check.skin_paths({'profile':data['profile']},['Body/RUpperTwist'],'L')


def test_twist_at_the_wrist_uses_its_forearm_axis_not_a_zero_length_tail():
    source=snapshot();source['actions']={}
    hand=next(n for n in source['nodes'] if n['name']=='RightHand')
    source['nodes'].append(dict(hand,name='WristRoll',path=hand['parent']+'/WristRoll'))
    config=declaration();config['skeleton']['map']['r_lower_arm_twist']='WristRoll'
    target=template_nodes()
    forearm=next(n for n in target if n['name']=='Bip001 R Forearm')
    target.append(dict(forearm,name='Bip001 R ForeTwist',path=forearm['parent']+'/Bip001 R ForeTwist'))
    data,report=h.prepare(source,target,config)
    twist=next(t for t in data['hand_rig']['twists'] if data['hand_rig']['nodes'][t['bone']]['path'].endswith('gfmod:WristRoll'))
    result=h.solve(data['hand_rig'],h.template_pose(data['hand_rig'],skelmap.Rig(target),{}))
    arm=next(a for a in data['hand_rig']['arms'] if a['side']=='R')
    assert result['world'][twist['bone']]['position']==pytest.approx(result['world'][arm['bones'][2]]['position'],abs=1e-8)


def test_hand_offset_uses_template_axes_and_carries_driven_fingers():
    d=vector();p=d['profile'];arm=p['arms'][1];hand=arm['bones'][2]
    offset=qaxis([1,0,0],30)
    next(x for x in p['drivers'] if x['bone']==hand)['offset']=offset
    p['nodes'].append({'path':p['nodes'][hand]['path']+'/Finger','parent':hand,'position':[.1,0,0],'rotation':[0,0,0,1]})
    finger=len(p['nodes'])-1;template=len(p['templates']);p['templates'].append('RFinger')
    p['drivers'].append({'bone':finger,'template':template,'offset':offset,'translate':False});arm['fingers']=[finger]
    th=qaxis([0,1,0],20);tf=rt.qmul(th,qaxis([0,0,1],40));rot=qaxis([0,0,1],35)
    arm['rotation']=rot;d['templates'][arm['templates'][2]]['rotation']=th
    d['templates'].append({'position':[2.7,.4,0],'rotation':tf})
    result=h.solve(p,d['templates'])
    want=rt.qmul(rt.qmul(th,rot),offset)
    assert abs(rt.dot(result['world'][hand]['rotation'],want))==pytest.approx(1,abs=1e-8)
    delta=rt.qmul(th,rt.qmul(rot,rt.qinv(th)))
    want=rt.qmul(delta,rt.qmul(tf,offset))
    assert abs(rt.dot(result['world'][finger]['rotation'],want))==pytest.approx(1,abs=1e-8)


def test_skill_hand_alias_uses_the_calibrated_inverse_offset_for_an_a_pose():
    from gfassets import bodyretarget
    source=snapshot();source['actions']={}
    next(n for n in source['nodes'] if n['name']=='RightArm')['rotation']=qaxis([0,0,1],35)
    target=template_nodes();data,_=h.prepare(source,target,declaration())
    reference={'nodes':target,'renderers':{k:{'node':k,'root_bone':'unused','bones':[]} for k in ('hero_fpp_101_A_L','hero_fpp_101_A_R')}}
    h.build_skeleton(reference,data,{'renderers':[{'name':'hero_fpp_540_A_R','mesh':'hands','bones_like':'hero_fpp_101_A_R'}]})
    template=skelmap.Rig(target)
    result=h.solve(data['hand_rig'],h.template_pose(data['hand_rig'],template,{}))
    local={n['path']:v for n,v in zip(data['hand_rig']['nodes'],result['local'])}
    rotations=bodyretarget.world_rotations(skelmap.Rig(data['nodes']),local)
    alias=next(n['path'] for n in data['nodes'] if n['name']=='Bip001 R Hand')
    assert abs(rt.dot(rotations[alias],template.rotation[template.find('Bip001 R Hand')[0]]))==pytest.approx(1,abs=1e-8)
