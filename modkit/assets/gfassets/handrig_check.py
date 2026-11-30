"""自定义 FPP 包的离线契约：独立静止 rig、作者蒙皮路径、左右手归属。"""
from . import herocheck as hc, retarget as rt
from gfmod_sdk import handrig


def check(bundle, skill_root, resource):
    handrig.resource(resource)
    errors = []
    hit = bundle.find_prefab(resource['prefab'])
    if hit is None:
        return ['包内没有静止骨架预制体 ' + resource['prefab']]
    root = bundle.build_tree(*hit)
    local = root['local']
    if any(abs(v) > 1e-5 for v in local['position']) or abs(rt.dot(local['rotation'], [0, 0, 0, 1])) < 1-1e-5 \
            or any(abs(v-1) > 1e-5 for v in local['scale']):
        errors.append('静止 rig 预制体根必须是单位变换')
    actual = {n['path']: n for n in hc._walk(root)}
    skill_nodes = {n['path']: n for n in hc._walk(skill_root)}
    wanted = resource['profile']['nodes']
    if set(actual) != {''} | {n['path'] for n in wanted}:
        errors.append('静止骨架的节点清单与驱动表不一致')
    for node in hc._walk(root):
        if node['components']:
            errors.append('静止骨架不能含 Animator / renderer / 脚本组件: ' + node['path'])
        if node['layer'] != hc.handskel.HAND_LAYER:
            errors.append('静止骨架节点不在第一人称层: ' + node['path'])
    for n in wanted:
        for label, table in (('静止骨架', actual), ('技能手', skill_nodes)):
            if n['path'] not in table:
                errors.append(label + '缺作者骨 ' + n['path']);continue
            local = table[n['path']]['local']
            if max(abs(a-b) for a,b in zip(local['position'], n['position'])) > 2e-3 or min(local['scale']) < .9999 or max(local['scale']) > 1.0001 \
                    or abs(rt.dot(local['rotation'], n['rotation'])) < 1-1e-5:
                errors.append(label + '作者骨的静止变换与驱动表不一致: ' + n['path'])
    return errors


def skin_paths(resource, bone_paths, side):
    from .skelmap import SPEC
    profile = resource['profile']
    semantic={bone:arm['side'] for arm in profile['arms'] for bone in arm['bones']}
    for d in profile['drivers']:
        name=profile['templates'][d['template']]
        role=next((r for r,aliases in SPEC['presets']['biped'].items() if name in aliases),None)
        if role is not None:
            semantic[d['bone']]=role[0].upper() if role.startswith(('l_','r_')) else None
    for t in profile['twists']:
        semantic[t['bone']]=semantic[t['anchor']]
    sides={}
    for i,n in enumerate(profile['nodes']):
        inherited=sides[profile['nodes'][n['parent']]['path']] if n['parent']>=0 else None
        sides[n['path']]=semantic.get(i,inherited)
    errors=[]
    for path in bone_paths:
        if path not in sides:
            errors.append('蒙皮骨不在作者静止 rig 中: '+str(path))
        elif sides[path] is not None and sides[path]!=side:
            errors.append('%s 手网格不能引用另一侧手臂骨: %s'%(side,path))
    return errors
