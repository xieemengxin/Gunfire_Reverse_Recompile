"""保留 FPP 作者骨架的编译配置与纯 Python 解算；C# HandRigPose 使用相同数据 / 公式。"""
from __future__ import annotations

import copy

from . import handskel, rebind, retarget as rt, rigsource, skelmap
from .rigmath import qaxis


def euler_xyz(value):
    # 与 Unity Quaternion.Euler 一样，先 Z 再 X 再 Y。
    return rt.qmul(qaxis([0, 1, 0], value[1]), rt.qmul(qaxis([1, 0, 0], value[0]), qaxis([0, 0, 1], value[2])))


def compile_profile(source, sm, template, tm, config):
    drivers = rebind.rotation_drivers(source, sm, template, tm, config["little"])
    names = list(dict.fromkeys(template.by_path[d["template"]]["name"] for d in drivers.values()))
    ti = {name: i for i, name in enumerate(names)}
    paths = [n["path"] for n in source.nodes]
    ni = {p: i for i, p in enumerate(paths)}
    profile = {"format": 1, "templates": names, "stretch": config["ik"]["stretch"], "hinge": skelmap.SPEC["fpp"]["hinge"],
               "nodes": [{"path": p, "parent": ni[n["parent"]] if n["parent"] else -1, "position": n["position"], "rotation": n["rotation"]}
                         for n in source.nodes for p in [n["path"]]],
               "drivers": [{"bone": ni[p], "template": ti[template.by_path[d["template"]]["name"]], "offset": d["rotation"], "translate": d["role"] in skelmap.SPEC["fpp"]["translate_roles"]}
                           for p, d in drivers.items()], "arms": [], "twists": []}
    for side in ("l", "r"):
        p = [sm["mapping"][side + "_" + part]["path"] for part in ("upper_arm", "lower_arm", "hand")]
        t = [tm["mapping"][side + "_" + part]["path"] for part in ("upper_arm", "lower_arm", "hand")]
        segments = [rt.sub(source.position[p[i + 1]], source.position[p[i]]) for i in (0, 1)]
        offsets = config["offsets"][side.upper()]
        finger_bones = []
        for path, driver in drivers.items():
            role = driver['role']
            while role and role != side+'_hand':
                role = skelmap.SPEC['roles'][role]['parent']
            if role == side+'_hand' and path != p[2]:
                finger_bones.append(ni[path])
        profile["arms"].append({"fingers": finger_bones, "side": side.upper(), "bones": [ni[x] for x in p], "templates": [ti[template.by_path[x]["name"]] for x in t],
                                "lengths": [rt.length(v) for v in segments],
                                "axes": [rt.unit(rt.qrot(rt.qinv(source.rotation[p[i]]), segments[i])) for i in (0, 1)],
                                "position": offsets["pos"], "rotation": euler_xyz(offsets["rot"])})
    for path, driver in drivers.items():
        role = driver['role']
        if role.endswith('_arm_twist'):
            parent_role = skelmap.SPEC['roles'][role]['anchor']
            anchor = sm['mapping'][parent_role]['path']
            offset = rt.qrot(rt.qinv(source.rotation[anchor]), rt.sub(source.position[path], source.position[anchor]))
            profile['twists'].append({'bone':ni[path], 'anchor':ni[anchor], 'offset':offset})
    return profile


def solve(profile, templates):
    """templates 为配置 templates 顺序的模型空间 position / rotation；不读取引擎或源文件。"""
    rotations = {d["bone"]: rt.qmul(templates[d["template"]]["rotation"], d["offset"]) for d in profile["drivers"]}
    positions = {d["bone"]: templates[d["template"]]["position"] for d in profile["drivers"] if d["translate"]}
    reach = []
    swings = {}
    for arm in profile["arms"]:
        upper, lower, hand = arm["bones"]
        tu, tl, th = [templates[i] for i in arm["templates"]]
        shoulder = tu["position"]
        target = rt.add(th["position"], rt.qrot(th["rotation"], arm["position"]))
        normal = rt.qrot(tl["rotation"], profile["hinge"])
        rest = rt.qrot(rotations[upper], arm["axes"][0])
        ik = rt.two_bone(shoulder, target, *arm["lengths"], normal, rest, profile["stretch"])
        positions.update({upper: shoulder, lower: ik["elbow"], hand: ik["wrist"]})
        for bone, axis, direction in ((upper, arm["axes"][0], rt.sub(ik["elbow"], shoulder)),
                                      (lower, arm["axes"][1], rt.sub(ik["wrist"], ik["elbow"]))):
            base = rotations[bone]
            swings[bone] = rt.between(rt.qrot(base, axis), direction, normal)
            rotations[bone] = rt.qmul(swings[bone], base)
        # 偏移声明在模板手骨空间；同一世界增量作用于掌和映射手指，不能让指骨抵消掌的偏转。
        hand_delta = rt.qmul(th['rotation'], rt.qmul(arm['rotation'], rt.qinv(th['rotation'])))
        rotations[hand] = rt.qmul(hand_delta, rotations[hand])
        for finger in arm['fingers']:
            rotations[finger] = rt.qmul(hand_delta, rotations[finger])
        swings[hand] = hand_delta
        reach.append({"side": arm["side"], "error": ik["error"], "extension": ik["extension"]})
    for twist in profile['twists']:
        bone, anchor = twist['bone'], twist['anchor']
        positions[bone] = rt.add(positions[anchor], rt.qrot(rotations[anchor], twist['offset']))
        rotations[bone] = rt.qmul(swings[anchor], rotations[bone])
    world, local = [], []
    for i, node in enumerate(profile["nodes"]):
        par = node["parent"]
        pp, pq = (world[par]["position"], world[par]["rotation"]) if par >= 0 else ([0, 0, 0], [0, 0, 0, 1])
        pos = positions.get(i, rt.add(pp, rt.qrot(pq, node["position"])))
        q = rotations.get(i, rt.qmul(pq, node["rotation"]))
        world.append({"position": pos, "rotation": rt.qnorm(q)})
        local.append({"position": rt.qrot(rt.qinv(pq), rt.sub(pos, pp)), "rotation": rt.qnorm(rt.qmul(rt.qinv(pq), q)), "scale": [1, 1, 1]})
    return {"world": world, "local": local, "reach": reach}


def prepare(snapshot, template_nodes, config):
    original = skelmap.Rig(snapshot["nodes"])
    sm = skelmap.require_valid(skelmap.resolve(original, config["skeleton"], "fpp", snapshot.get("human_bones")))
    template = skelmap.Rig([n for n in template_nodes if n.get("bone", True)])
    tm = skelmap.require_valid(skelmap.resolve(template, {"preset": "biped", "map": {}}, "fpp"))
    scale = skelmap.arm_scale(sm, tm, config["fpp"]["scale"])
    nodes, rename = [], {}
    # Blender 导入已把缩放烘进源几何；运行时只解刚体姿态，不能让父级非等比缩放形成剪切。
    for n in original.nodes:
        if any(abs(v - 1) > 1e-5 for v in n["scale"]):
            raise ValueError("FPP 源骨 %s 的缩放尚未烘焙" % n["path"])
        name = skelmap.SPEC["namespace"] + n["name"]
        parent = rename[n["parent"]] if n["parent"] else ""
        path = (parent + "/" if parent else "") + name
        rename[n["path"]] = path
        nodes.append(dict(n, name=name, path=path, parent=parent, position=rt.mul(n["position"], scale["scale"])))
    source = skelmap.Rig(nodes)
    renamed_map = copy.deepcopy(sm)
    for d in renamed_map["mapping"].values():
        if d["path"]:
            d["path"] = rename[d["path"]]
    profile = compile_profile(source, renamed_map, template, tm, config["fpp"])
    actions = {name: dict(action, frames=rigsource.action_frames(action, original.nodes, rename, scale["scale"])) for name, action in snapshot["actions"].items()}
    data = {"format": 1, "fps": 60, "nodes": nodes, "meshes": rigsource.meshes(snapshot["meshes"], rename, scale["scale"]),
            "materials": copy.deepcopy(snapshot["materials"]), "actions": actions, "hand_rig": profile}
    report = {"view": "fpp", "mode": "retarget", "source_bones": sm["bones"], "target_bones": sm["bones"],
              "extra_bones_preserved": True, "mapping": sm, "scale": scale["scale"], "calibration": scale}
    return data, report


def template_pose(profile, rig, local):
    world = handskel.world_matrices(rig.nodes, local)
    rotations = {}
    for n in rig.nodes:
        p, parent = n["path"], n["parent"]
        q = local.get(p, {}).get("rotation", n["rotation"])
        rotations[p] = rt.qmul(rotations[parent], q) if parent else q
    result = []
    for name in profile["templates"]:
        matches = rig.find(name)
        if len(matches) != 1:
            raise ValueError("模板动作骨不唯一: " + name)
        p = matches[0];m = world[p]
        result.append({"position": [m[3], m[7], m[11]], "rotation": rotations[p]})
    return result


def build_skeleton(reference, data, desc):
    """技能手保留作者骨并补游戏挂点；静止 rig 预制体只取 profile.nodes，不带同名挂点。"""
    from . import glb
    nodes = data["nodes"]
    source = skelmap.Rig(nodes)
    template_names = data["hand_rig"]["templates"]
    by_template_name = {}
    for d in data["hand_rig"]["drivers"]:
        by_template_name.setdefault(template_names[d["template"]], (source.nodes[d["bone"]]["path"], d['offset']))
    for n in reference["nodes"]:
        if n.get("bone") and n["name"] in by_template_name:
            parent, offset = by_template_name[n["name"]]
            # 空挂点跟作者动作；校准的是轴，不把作者关节拉回模板的绝对位置。
            rotation = rt.qinv(offset)
            node = {"name": n["name"], "path": parent + '/' + n["name"], "parent": parent,
                    "position": [0, 0, 0], "rotation": rotation, "scale": [1, 1, 1], "bone": True}
            nodes.append(node)
            local = glb.mat_trs(node['position'], node['rotation'], node['scale'])
            for action in data['actions'].values():
                for row in action['frames']:
                    row[node['path']] = glb.mat_mul(row[parent], local)
    # 渲染器仍是根的直接子节点，其局部单位变换必须与原版换手一致。
    renderers = copy.deepcopy(reference['renderers'])
    meshes = {m['name']: m for m in data['meshes']}
    for key, renderer in renderers.items():
        selected = [r for r in desc['renderers'] if r['bones_like'] == key]
        used = {p for r in selected for row in meshes[r.get('mesh', r['name'])]['weights'] for p, weight in row if weight > 0}
        renderer['bones'] = [n['path'] for n in source.nodes if n['path'] in used]
        side = key[-1]
        arm = next(a for a in data['hand_rig']['arms'] if a['side'] == side)
        renderer['root_bone'] = source.nodes[arm['bones'][2]]['path']
    result = copy.deepcopy(reference)
    result['nodes'] = nodes + [copy.deepcopy(n) for n in reference['nodes'] if not n.get('bone')]
    result['renderers'] = renderers
    return result


def import_states(data, template_nodes, states, existing, source):
    """可选的原版通用技能手状态；原版 Animator 的状态名和循环 / 速度是唯一来源。"""
    from . import glb
    root=source.trees['native']
    controller=next(c for c in root['components'] if c['type']=='Animator')['controller_key']
    graph=source.graph(controller)
    metadata=graph['states']
    template=skelmap.Rig([n for n in template_nodes if n.get('bone',True)])
    imported=[]
    for name in states:
        matches=[s for s in metadata if s['state']==name and s['clip']]
        if len(matches)!=1:
            raise ValueError('原版技能手没有唯一的状态 %s；可用: %s'%(name,', '.join(s['state'] for s in metadata)))
        info=matches[0]
        take=existing.get(name,{}).get('take',name)
        if take not in data['actions'] and take!='0Rest':
            clip=source.clips[info['clip']]
            frames=[]
            for i in range(max(1,round(clip.length*60))+1):
                result=solve(data['hand_rig'],template_pose(data['hand_rig'],template,handskel.sample_locals(clip,clip.start_time+min(i/60,clip.length))))
                frames.append({n['path']:glb.mat_trs(w['position'],w['rotation'],[1,1,1]) for n,w in zip(data['hand_rig']['nodes'],result['world'])})
            data['actions'][take]={'fps':60,'length':(len(frames)-1)/60,'frames':frames}
        imported.append({'name':name,'take':take,'loop':info['loop'],'speed':info['speed']})
    return imported, graph


def add_imported_states(desc, imported, career, graph):
    import copy
    known={s['name']:s for s in desc['controller']['states']}
    authored=set(known)
    requested={s['name'] for s in imported}
    for info in imported:
        name=info['name']
        if name in known:
            continue
        state=dict(info)
        state['renderers']={r['name']:r['name'] in ('hero_fpp_%s_A_L'%career,'hero_fpp_%s_A_R'%career) for r in desc['renderers']}
        desc['controller']['states'].append(state)
        known[name]=state
    transitions=[]
    for edge in graph['transitions']:
        if edge['from'] is None:
            if edge['to'] not in requested:
                continue
        elif edge['from'] not in requested or edge['from'] in authored:
            continue
        target=edge['to']
        if target in graph['defaults']:
            target=desc['controller']['default']
        elif target not in known:
            raise ValueError('原版状态 %s 依赖未导入的状态 %s，请一并声明 retarget_states 或自行提供'%(edge['from'],target))
        transitions.append(dict(copy.deepcopy(edge),to=target))
    used={c['parameter'] for t in transitions for c in t['conditions']}
    params=desc['controller'].setdefault('parameters',[])
    existing={p['name']:p for p in params}
    for p in graph['parameters']:
        if p['name'] not in used:
            continue
        if p['name'] in existing and p!=existing[p['name']]:
            raise ValueError('构建描述中的参数与原版状态冲突: '+p['name'])
        if p['name'] not in existing:
            params.append(p)
    desc['controller'].setdefault('transitions',[]).extend(transitions)
