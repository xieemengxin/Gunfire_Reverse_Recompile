"""从实际手臂包套原版武器动作，CPU 预览 / 诊断；灰色作者、蓝色原版叠图，不是实机材质。

  python3 -m gfassets.handrig_preview <运行时模型目录> --career <Career> --weapons 1202,1002 -o <空输出目录>
"""
from __future__ import annotations

import argparse
import copy
import json
import math
from pathlib import Path

import numpy as np

from . import animclip, animsource, fpp_raster as rd, glb, handrig, handskel, herocheck_body as hc, hierarchy, meshdata, retarget as rt, skelmap
from .posepreview import skin_positions
from gfmod_sdk.handrig import resource as validate_resource


def raw_component(source, role, node, kind):
    return next((pair for pair in source.components[role][node['path']] if pair[1].type.name == kind), None)


def game_mesh(source, role, node, component):
    sf, obj = raw_component(source, role, node, 'SkinnedMeshRenderer')
    msf, mesh = source.reader.store.resolve(sf, obj.read_typetree()['m_Mesh'])
    return meshdata.from_unity_mesh(mesh.read())


def home_rig(home):
    """只取模板骨子树，坐标相对 Home；不把武器根 / Home 的位置再次叠到手上。"""
    bip = next((n for n in home['children'] if n['name'] == 'Bip001'), None)
    if bip is None:
        raise ValueError('原版预制体没有 Home/Bip001，不走英雄换手入口: ' + home['path'])
    prefix = home['path'] + '/'
    def bone_nodes(n):
        # Prop 下可以挂同名的特效池节点；它们不是手臂模板，不参与唯一骨路径契约。
        if not handskel.is_bone(n['name']):return
        yield n
        for child in n['children']:yield from bone_nodes(child)
    return skelmap.Rig([dict(n['local'], path=n['path'][len(prefix):], name=n['name'],
                             parent=n['path'][len(prefix):].rsplit('/', 1)[0] if '/' in n['path'][len(prefix):] else '', bone=True)
                        for n in bone_nodes(bip)])


def read_skin(model, career):
    doc = json.loads((Path(model) / 'model.json').read_text(encoding='utf-8'))
    entry = [b for b in doc['bundles'] if 'hand' in b['prefabs'] and (Path(model) / b['file']).is_file()][-1]
    if 'hand_rig' not in entry:
        raise ValueError('生效的技能手不是 retarget 模式')
    validate_resource(entry['hand_rig'])
    pf = hc.read_prefab(str(Path(model) / entry['file']), entry['prefabs']['hand'])
    smrs = [s for s in pf['smrs'] if s['node'] in ['hero_fpp_%s_A_%s' % (career, side) for side in ('L', 'R')]]
    if len(smrs) != 2:
        raise ValueError('技能手必须有自己 Career 的左右两个直接子 renderer')
    profile = entry['hand_rig']['profile']
    return profile, smrs


def author_meshes(profile, smrs, result):
    matrices = {n['path']: glb.mat_trs(v['position'], v['rotation'], [1, 1, 1]) for n, v in zip(profile['nodes'], result['world'])}
    return [(s['node'][-1], s['mesh'], skin_positions(s['mesh'], [matrices[p] for p in s['bones']])) for s in smrs]


def native_meshes(source):
    root = source.trees['native'];out = []
    for node in hierarchy.walk(root):
        if node['name'] not in ('hero_fpp_101_A_L', 'hero_fpp_101_A_R'):
            continue
        c = next(c for c in node['components'] if c['type'] == 'SkinnedMeshRenderer')
        out.append((node['name'][-1], game_mesh(source, 'native', node, c), [p.rsplit('/', 1)[-1] for p in c['bones']]))
    return out


def skin_native(meshes, rig, world):
    by_name = {n['name']: world[n['path']] for n in rig.nodes}
    return [(side, md, skin_positions(md, [by_name[name] for name in bones])) for side, md, bones in meshes]


def weapon_meshes(source,home):
    out=[]
    def visit(n,active=True):
        active=active and n['active']
        if not active:return
        if not n['name'].startswith('hero_fpp_'):
            for c in n['components']:
                if c['type']=='SkinnedMeshRenderer' and c.get('mesh_key') and c.get('enabled',True):
                    out.append((game_mesh(source,'weapon',n,c),c['bones'],n['path']))
                elif c['type']=='MeshFilter' and c.get('mesh_key') and any(r['type']=='MeshRenderer' and r.get('enabled',True) for r in n['components']):
                    sf,obj=raw_component(source,'weapon',n,'MeshFilter')
                    _,mesh=source.reader.store.resolve(sf,obj.read_typetree()['m_Mesh'])
                    out.append((meshdata.from_unity_mesh(mesh.read()),None,n['path']))
        for child in n['children']:visit(child,active)
    visit(home)
    return out


def pose_weapons(meshes,home,local):
    world=hc.world_matrices(home,local,home['path']);out=[]
    for md,bones,node in meshes:
        if bones:
            vertices=skin_positions(md,[world[p] for p in bones])
        else:
            m=np.array(world[node]).reshape(4,4);vertices=np.array(md['positions']) @ m[:3,:3].T+m[:3,3]
        out.append(('weapon',md,vertices))
    return out


def bbox_metrics(points, matrix, bounds):
    """实际模板 rootBone 空间包围盒；超出量不是直接的“会被剔除”判据。"""
    center = np.array([bounds['m_Center'][k] for k in 'xyz'])
    extent = np.array([bounds['m_Extent'][k] for k in 'xyz'])
    inverse = np.array(glb.mat_inv(matrix)).reshape(4, 4)
    local = points @ inverse[:3, :3].T + inverse[:3, 3]
    excess = np.maximum(np.abs(local-center)-extent, 0)
    corners = np.array([center + extent*np.array([x,y,z]) for x in (-1,1) for y in (-1,1) for z in (-1,1)])
    m = np.array(matrix).reshape(4,4);corners = corners @ m[:3,:3].T + m[:3,3]
    lo, hi = corners.min(0), corners.max(0)
    corners = np.array([[x,y,z] for x in (lo[0],hi[0]) for y in (lo[1],hi[1]) for z in (lo[2],hi[2])])
    f = math.tan(math.radians(rd.FOV)/2);aspect=16/9
    planes = [corners[:,2]-rd.NEAR, corners[:,2]*f-corners[:,1], corners[:,2]*f+corners[:,1],
              corners[:,2]*f*aspect-corners[:,0],corners[:,2]*f*aspect+corners[:,0]]
    return {'max_excess':float(excess.max()), 'outside_vertices':int((excess.max(1)>1e-5).sum()),
            'box_outside_frustum':any(bool((p<0).all()) for p in planes)}


def draw(meshes, color, width=320, height=180, frame=None):
    frame = rd.Frame(width,height) if frame is None else frame
    for _, md, vertices in meshes:
        uv = np.array(md['uv0'])
        for sub in md['submeshes']:
            indices = np.array(sub,dtype=int).reshape(-1,3)
            frame.draw(vertices[indices], uv[indices], color=color)
    return frame


def tip_selection(meshes, bone_names, target, current, parent):
    """末节骨主导的真实网格末端顶点；没有这份几何证据就报告缺失，不拿关节冒充指尖。"""
    axis = rt.unit(rt.sub(current,parent));found=[]
    for mi, ((_, md, positions), names) in enumerate(zip(meshes,bone_names)):
        if not md['bone_indices']:
            continue
        ids=[i for i,n in enumerate(names) if n == target]
        if not ids:
            continue
        indices=np.array(md['bone_indices']);weights=np.array(md['bone_weights'])
        mask=np.isin(indices,ids)
        selected=np.flatnonzero((weights*mask).sum(1)>.5)
        if not len(selected):
            continue
        projection=positions[selected] @ np.array(axis)
        end=selected[projection>=projection.max()-max(float(np.ptp(projection))*.02,1e-5)]
        found.extend((mi,int(i)) for i in end)
    return found


def tips(profile, smrs, original, rig, template_world):
    rest=[]
    for n in profile['nodes']:
        parent=n['parent'];p=n['position'];q=n['rotation']
        if parent>=0:
            p=rt.add(rest[parent]['position'],rt.qrot(rest[parent]['rotation'],p));q=rt.qmul(rest[parent]['rotation'],q)
        rest.append({'position':p,'rotation':q})
    own=author_meshes(profile,smrs,{'world':rest});native=skin_native(original,rig,template_world)
    own_names=[[p for p in s['bones']] for s in smrs]
    by_tpl={}
    for d in profile['drivers']:
        by_tpl.setdefault(profile['templates'][d['template']],[]).append(d['bone'])
    output=[];missing=[]
    for d in profile['drivers']:
        name=profile['templates'][d['template']]
        role=next((r for r,a in skelmap.SPEC['presets']['biped'].items() if r.endswith('3') and name in a),None)
        if role is None:
            continue
        parent_role=skelmap.SPEC['roles'][role]['parent']
        aliases=skelmap.SPEC['presets']['biped'][parent_role]
        parent_candidates=[i for n in aliases for i in by_tpl.get(n,[]) if profile['nodes'][d['bone']]['path'].startswith(profile['nodes'][i]['path']+'/')]
        if not parent_candidates:
            missing.append(name);continue
        parent=max(parent_candidates,key=lambda i:len(profile['nodes'][i]['path']))
        target=profile['nodes'][d['bone']]['path']
        own_tip=tip_selection(own,own_names,target,rest[d['bone']]['position'],rest[parent]['position'])
        npth=rig.find(name)[0];ppth=next(p for a in aliases for p in rig.find(a))
        p=lambda matrix:[matrix[i] for i in (3,7,11)]
        native_tip=tip_selection(native,[m[2] for m in original],name,p(template_world[npth]),p(template_world[ppth]))
        if own_tip and native_tip:
            output.append((name,own_tip,native_tip))
        else:
            missing.append(name)
    return output,missing


def tip_errors(selections, own, native):
    errors={}
    for name, a, b in selections:
        pa=np.mean([own[m][2][i] for m,i in a],axis=0);pb=np.mean([native[m][2][i] for m,i in b],axis=0)
        errors[name]=max(errors.get(name,0),float(np.linalg.norm(pa-pb)))
    return errors


def run(model,career,weapons,out,frames=6,title='actual bundle CPU pose preview / not in-game',render=True):
    from PIL import Image,ImageDraw
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    profile,smrs=read_skin(model,career)
    native_source=animsource.load({'native':'res/characters/hero/101/101'},str(out/'reference_native'))
    original=native_meshes(native_source)
    reports=[];parity=[]
    for sid in weapons:
        source=animsource.load({'weapon':'res/characters/weapons/%d/%d'%(sid,sid)},str(out/('reference_%d'%sid)))
        root=source.trees['weapon']
        for side in [n for n in root['children'] if n['name'].endswith(('_Right','_Left'))]:
            home=next((n for n in side['children'] if n['name']=='Home'),None)
            if home is None:
                reports.append({'weapon':sid,'side':side['name'],'unsupported':'原版没有 Home，不挂英雄手'});continue
            if not any(n['name']=='Bip001' for n in home['children']):
                reports.append({'weapon':sid,'side':side['name'],'unsupported':'原版没有 Home/Bip001，不挂英雄手'});continue
            rig=home_rig(home)
            controller=next(c for c in side['components'] if c['type']=='Animator')['controller_key']
            targets={}
            for hand in ('L','R'):
                node=next(n for n in home['children'] if n['name']=='hero_fpp_101_A_'+hand)
                sf,obj=raw_component(source,'weapon',node,'SkinnedMeshRenderer')
                c=next(c for c in node['components'] if c['type']=='SkinnedMeshRenderer')
                targets[hand]=(obj.read_typetree()['m_AABB'],c['root_bone'].rsplit('/',1)[-1])
            selections,missing=tips(profile,smrs,original,rig,rig.world)
            camera_home=copy.deepcopy(home)
            camera_home['local']={'position':[0,0,0],'rotation':[0,0,0,1],'scale':[1,1,1]}
            gun_meshes=weapon_meshes(source,home)
            rows=[]
            for clip in source.effective_clips(controller):
                if not any(c.type_id==animclip.TYPE_TRANSFORM and c.path in rig.by_path for c in clip.curves):
                    reports.append({'weapon':sid,'side':side['name'],'clip':clip.name,'non_hand_clip':True})
                    continue
                metrics={'weapon':sid,'side':side['name'],'clip':clip.name,'mesh_samples':0,'pose_samples':0,'wrist_error':0,'extension':0,'elbow_position_difference':0,
                         'bbox_excess':0,'potential_cull_samples':0,'visible_nearcut_triangles':0,'fingertips':{},'tip_without_geometry':missing}
                pictures=[]
                previous=None
                metrics['max_joint_step_deg']=0
                for i in range(max(1,math.ceil(clip.length*60))+1):
                    time=clip.start_time+min(i/60,clip.length)
                    numeric_inputs=handrig.template_pose(profile,rig,handskel.sample_locals(clip,time))
                    numeric=handrig.solve(profile,numeric_inputs)
                    for arm in profile['arms']:
                        actual=numeric['world'][arm['bones'][1]]['position']
                        target=numeric_inputs[arm['templates'][1]]['position']
                        metrics['elbow_position_difference']=max(metrics['elbow_position_difference'],rt.length(rt.sub(actual,target)))
                    metrics['pose_samples']+=1
                    metrics['wrist_error']=max(metrics['wrist_error'],max(r['error'] for r in numeric['reach']))
                    metrics['extension']=max(metrics['extension'],max(r['extension'] for r in numeric['reach']))
                    if previous:
                        step=max(math.degrees(2*math.acos(min(1,abs(rt.dot(a['rotation'],b['rotation']))))) for a,b in zip(previous,numeric['local']))
                        metrics['max_joint_step_deg']=max(metrics['max_joint_step_deg'],step)
                    previous=numeric['local']
                for i in range(frames):
                    t=clip.start_time+clip.length*i/max(frames-1,1)
                    local=handskel.sample_locals(clip,t)
                    inputs=handrig.template_pose(profile,rig,local);result=handrig.solve(profile,inputs)
                    world=handskel.world_matrices(rig.nodes,local)
                    own=author_meshes(profile,smrs,result);native=skin_native(original,rig,world)
                    ours=draw(own,(.72,.72,.72));overlay=draw(native,(.18,.6,.95))
                    picture=draw(pose_weapons(gun_meshes,camera_home,local),(.35,.38,.4))
                    draw(own,(.72,.72,.72),frame=picture)
                    image=picture.image();mask=np.isfinite(overlay.z)
                    image[mask]=(image[mask]*.65+overlay.image()[mask]*.35).astype(np.uint8)
                    for hand,md,vertices in own:
                        bound,bname=targets[hand];b=bbox_metrics(vertices,world[rig.find(bname)[0]],bound)
                        metrics['bbox_excess']=max(metrics['bbox_excess'],b['max_excess'])
                        if b['box_outside_frustum']:
                            visible=draw([(hand,md,vertices)],(.72,.72,.72))
                            metrics['potential_cull_samples']+=int(np.isfinite(visible.z).any())
                    for k,v in tip_errors(selections,own,native).items():
                        metrics['fingertips'][k]=max(metrics['fingertips'].get(k,0),v)
                    metrics['mesh_samples']+=1
                    metrics['wrist_error']=max(metrics['wrist_error'],max(r['error'] for r in result['reach']))
                    metrics['extension']=max(metrics['extension'],max(r['extension'] for r in result['reach']))
                    metrics['visible_nearcut_triangles']+=ours.nearcut
                    parity.append({'label':'%d/%s/%s/%.6f'%(sid,side['name'],clip.name,t),'templates':inputs,'world':result['world']})
                    if render:
                        pictures.append(rd.label(image,'%s t=%.3f'%(clip.name,t)))
                reports.append(metrics)
                if render:
                    rows.append(pictures)
            if render:
                sheet=Image.new('RGB',(320*frames,180*len(rows)+28),(25,27,30))
                for r,pictures in enumerate(rows):
                    for c,picture in enumerate(pictures):sheet.paste(Image.fromarray(picture),(320*c,28+180*r))
                ImageDraw.Draw(sheet).text((6,8),title+' / grey=author blue=101 overlay',fill='white')
                sheet.save(out/('%d_%s.png'%(sid,side['name'].rsplit('_',1)[-1])))
        (out/'report.json').write_text(json.dumps({'format':1,'complete':False,'camera':skelmap.SPEC['fpp']['camera'],'reports':reports},ensure_ascii=False,indent=1),encoding='utf-8')
        print('weapon',sid,'done',flush=True)
    (out/'report.json').write_text(json.dumps({'format':1,'complete':True,'camera':skelmap.SPEC['fpp']['camera'],'reports':reports},ensure_ascii=False,indent=1),encoding='utf-8')
    (out/'parity.json').write_text(json.dumps({'profile':profile,'cases':parity},ensure_ascii=False),encoding='utf-8')
    return reports


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('model');p.add_argument('--career',type=int,required=True)
    p.add_argument('--weapons',default='1202,1002');p.add_argument('-o','--out',required=True);p.add_argument('--frames',type=int,default=6)
    p.add_argument('--title',default='actual bundle CPU pose preview / not in-game');p.add_argument('--no-render',action='store_true')
    a=p.parse_args(argv)
    if a.frames<2:p.error('--frames 至少为 2')
    run(a.model,a.career,[int(x) for x in a.weapons.split(',')],a.out,a.frames,a.title,not a.no_render)


if __name__=='__main__':main()
