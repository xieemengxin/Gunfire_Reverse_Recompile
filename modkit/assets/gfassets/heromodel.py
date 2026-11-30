"""英雄源模型构建：自动改绑或保留作者骨架，复用 Unity 手 / 身体入口与统一材质管线。"""
from __future__ import annotations

import copy
import json
import math
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile

from . import glb, handskel, paths, rebind, skelmap, submeshes
from .rigmath import matrix_quaternion
from gfmod_sdk import shaders as SH

SCRIPT = Path(__file__).parent / "templates" / "blender_model.py"
MODKIT = Path(__file__).resolve().parents[2]


def read(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1, allow_nan=False)


def body_nodes(template):
    nodes = []
    for b in template:
        parent = "" if b["parent"] is None or b["parent"] < 0 else nodes[b["parent"]]["path"]
        nodes.append({"name": b["name"], "path": (parent + "/" if parent else "") + b["name"], "parent": parent,
                      "position": list(b["pos"]), "rotation": list(b["rot"]), "scale": list(b["scale"]), "bone": True})
    return nodes


def prepare(snapshot, template_nodes, config, view):
    """统一纯数据入口：先查映射，再变形网格 / 合并权重 / 改骨轴；不读取任何具体示例。"""
    source = skelmap.Rig(snapshot["nodes"])
    sm = skelmap.require_valid(skelmap.resolve(source, config["skeleton"], view, snapshot.get("human_bones")))
    target_nodes = copy.deepcopy([n for n in template_nodes if n.get("bone", True)])
    target = skelmap.Rig(target_nodes)
    tm = skelmap.require_valid(skelmap.resolve(target, {"preset": "biped", "map": {}}, view))
    if view == "fpp":
        scale = skelmap.arm_scale(sm, tm, config["fpp"]["scale"])["scale"]
    else:
        target_nodes = rebind.proportioned_template(source, sm, target, tm)
        target = skelmap.Rig(target_nodes)
        tm = skelmap.require_valid(skelmap.resolve(target, {"preset": "biped", "map": {}}, view))
        scale = 1.0
    affines = rebind.role_affines(source, sm, target, tm, scale)
    plan = rebind.weight_plan(source, sm, tm, affines, config["fpp"]["little"] if view == "fpp" else None)
    meshes, reports = [], []
    for mesh in snapshot["meshes"]:
        result, report = rebind.transform_mesh(mesh, plan, affines, list(target.by_path))
        meshes.append(result)
        reports.append(dict(report, name=mesh["name"]))
    drivers = {row["target"]: row["source"] for row in affines.values()}
    # 模板根是外观资源内部的节点，不是内容 SID；不改英雄 / 模型 / 技能编号。
    root = target.find("Bip001")
    if len(root) != 1:
        raise rebind.RebindError("模板缺少唯一 Bip001 重心根")
    hips = sm["mapping"]["hips"]["path"]
    actions = {}
    for name, action in snapshot["actions"].items():
        frames = []
        for row in action["frames"]:
            local = rebind.sample_pose(source, target, drivers, row, root[0], hips, scale) if hips else rebind.retarget_rotations(source, target, drivers, row)
            frames.append(handskel.world_matrices(target.nodes, local))
        actions[name] = dict(action, frames=frames)
    materials = normalize_materials(snapshot["materials"])
    result = {"format": 1, "fps": 60 if view == "fpp" else 30, "nodes": target.nodes, "meshes": meshes,
              "materials": materials, "actions": actions}
    report = {"view": view, "source_bones": sm["bones"], "target_bones": tm["bones"], "scale": scale,
              "mapping": sm, "meshes": reports, "actions": list(actions), "extra_bones_preserved": False,
              "normalized": snapshot.get("normalized", {})}
    return result, report


def normalize_materials(materials):
    materials = copy.deepcopy(materials)
    for mat in materials:
        mat.setdefault("shader", SH.DEFAULT_SHADER)
        shader = mat["shader"]
        if not isinstance(shader, str) or not shader or (not shader.startswith(SH.MOD_PREFIX) and SH.game_shader(shader) is None):
            raise rebind.RebindError("materials.%s.shader 不是游戏 shader 或注册的 mod shader" % mat["name"])
    return materials


def blender_run(blender, mode, request, work):
    request_file = Path(work) / (mode + "_request.json")
    write(request_file, request)
    log = Path(work) / (mode + "_blender.log")
    with open(log, "w", encoding="utf-8") as f:
        proc = subprocess.run([blender, "-b", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1",
                               "-P", str(SCRIPT), "--", mode, str(request_file)], stdout=f, stderr=subprocess.STDOUT)
    if proc.returncode:
        raise rebind.RebindError("Blender %s 失败（退出码 %d），日志: %s\n%s" % (mode, proc.returncode, log, log.read_text(encoding="utf-8")[-3000:]))


def _copy_material_files(materials, source_dir, output_dir, shaders=()):
    for mi, mat in enumerate(materials):
        textures = mat.get("textures", {})
        if isinstance(textures, list):
            textures = {t["slot"]: t["file"] for t in textures}
            if mat.get("texture"):
                textures["_MainTex"] = mat["texture"]
        renamed = {}
        for slot, rel in textures.items():
            skelmap.declaration.source_path(rel, "materials.%s.textures.%s" % (mat["name"], slot), str(source_dir))
            name = "tex_%d_%s%s" % (mi, re.sub(r"[^a-zA-Z0-9_]", "_", slot), Path(rel).suffix)
            shutil.copyfile(Path(source_dir) / rel, Path(output_dir) / name)
            renamed[slot] = name
        mat.pop("texture", None)
        mat["textures"] = renamed
        for kind in ("floats", "colors"):
            if isinstance(mat.get(kind), list):
                mat[kind] = {v["name"]: v["value"] for v in mat[kind]}
    for rel in shaders:
        skelmap.declaration.source_path(rel, "shader_sources", str(source_dir))
        shutil.copyfile(Path(source_dir) / rel, Path(output_dir) / Path(rel).name)


def hand_description(doc, data, name, career, supplied=None):
    if supplied is not None:
        validate_hand_source(supplied)
        desc = copy.deepcopy(supplied)
    else:
        if career is None:
            raise rebind.RebindError("第一人称构建需要 --career，或 fpp.build 描述中的 career")
        hand = doc.get("hand", {})
        states = hand.get("states", [])
        if not states:
            raise rebind.RebindError("hand.states 不能为空；提供每个状态同名的源动作，或用 fpp.build 的 controller.states 指定 take")
        required = ["hero_fpp_%d_A_%s" % (career, s) for s in ("L", "R")]
        available = {m["name"] for m in data["meshes"]}
        if set(required) != available:
            raise rebind.RebindError("自动构建的源网格须恰好是 %s；额外网格 / 不同名字用 fpp.build.renderers 显式指定" % " / ".join(required))
        desc = {"format": 1, "career": career, "layer": handskel.HAND_LAYER, "renderers": [
                    {"name": mesh["name"], "mesh": mesh["name"], "bones_like": "hero_fpp_101_A_" + ("L" if mesh["name"] == required[0] else "R"),
                     "materials": list(mesh["materials"])} for mesh in data["meshes"]],
                "materials": copy.deepcopy(data["materials"]), "material_ctrl": {"OutLineInfluence": 20, "DefaultAlpha": 1},
                "skill_hand": {"SimLineStart": "SimLineStart", "SimLineMid": "SimLineMid", "ThrowLineStart": "SimLineStart", "ThrowLineMid": "SimLineMid"},
                "controller": {"default": hand.get("default", states[0]), "transition": 0.06,
                               "states": [{"name": st, "take": st, "loop": st in (hand.get("default"), hand.get("form_idle")), "next": None} for st in states]}}
    desc.setdefault("prefab", name + "_hand")
    desc.setdefault("bundle", name + "_hand")
    desc.update(fps=data["fps"], fbx="model.fbx", skeleton="skeleton.json")
    takes = {st.get("take", st["name"]) for st in desc["controller"]["states"]}
    missing = takes - set(data["actions"]) - {"0Rest"}
    if missing:
        raise rebind.RebindError("fpp.build.controller.states 缺源动作: " + ", ".join(sorted(missing)))
    validate_hand_description(doc, data, desc, career)
    return desc


def validate_hand_source(desc):
    if not isinstance(desc, dict) or not isinstance(desc.get("controller"), dict):
        raise rebind.RebindError("fpp.build.controller 必须是对象")
    states = desc["controller"].get("states")
    if not isinstance(states, list) or not states:
        raise rebind.RebindError("fpp.build.controller.states 必须是非空列表")
    for i, state in enumerate(states):
        if not isinstance(state, dict) or not isinstance(state.get("name"), str) or not state["name"]:
            raise rebind.RebindError("fpp.build.controller.states[%d].name 必须是非空字符串" % i)
        if "take" in state and (not isinstance(state["take"], str) or not state["take"]):
            raise rebind.RebindError("fpp.build.controller.states[%d].take 必须是非空字符串" % i)
    renderers = desc.get("renderers")
    if not isinstance(renderers, list) or not renderers:
        raise rebind.RebindError("fpp.build.renderers 必须是非空列表")
    for i, renderer in enumerate(renderers):
        if not isinstance(renderer, dict) or not all(isinstance(renderer.get(k), str) and renderer[k] for k in ("name", "bones_like")):
            raise rebind.RebindError("fpp.build.renderers[%d] 需要 name 和 bones_like 字符串" % i)
    for name in ("skill_hand", "material_ctrl"):
        if not isinstance(desc.get(name), dict):
            raise rebind.RebindError("fpp.build.%s 必须是对象" % name)


def validate_hand_description(doc, data, desc, career):
    """在送入 Unity 前查角色、材质子网格与状态引用；FBX 导入后的几何仍由 Unity / herocheck 核对。"""
    states = desc["controller"]["states"]
    names = [s["name"] for s in states]
    if not names or len(set(names)) != len(names) or any(not isinstance(n, str) or not n for n in names):
        raise rebind.RebindError("fpp.build.controller.states 必须有不重复的非空状态名")
    default = desc["controller"].get("default", names[0])
    if default not in names:
        raise rebind.RebindError("fpp.build.controller.default 不在 states 中")
    required = set(doc.get("hand", {}).get("states", []))
    if not required <= set(names):
        raise rebind.RebindError("fpp.build.controller.states 缺 hand.states 中的状态: " + ", ".join(sorted(required - set(names))))
    for i, state in enumerate(states):
        if 'speed' in state and (isinstance(state['speed'], bool) or not isinstance(state['speed'], (float, int)) or not math.isfinite(state['speed']) or state['speed'] <= 0):
            raise rebind.RebindError('fpp.build.controller.states[%d].speed 必须是有限正数' % i)
        if 'trigger' in state and (not isinstance(state['trigger'], str) or not state['trigger']):
            raise rebind.RebindError('fpp.build.controller.states[%d].trigger 必须是非空字符串' % i)
        if "loop" in state and not isinstance(state["loop"], bool):
            raise rebind.RebindError("fpp.build.controller.states[%d].loop 必须是布尔值" % i)
        if state.get("next") and state["next"] not in names:
            raise rebind.RebindError("fpp.build.controller.states[%d].next 不在 states 中" % i)
        if "length" in state and (isinstance(state["length"], bool) or not isinstance(state["length"], (float, int))
                                  or not math.isfinite(state["length"]) or state["length"] < 0):
            raise rebind.RebindError("fpp.build.controller.states[%d].length 必须是有限非负数" % i)
    from . import animgraph
    animgraph.validate(desc['controller'])
    triggers = [s['trigger'] for s in states if 'trigger' in s]
    if len(set(triggers)) != len(triggers):
        raise rebind.RebindError('fpp.build.controller.states 的 trigger 必须唯一')
    materials = {m["name"] for m in data["materials"]}
    if not materials or len(materials) != len(data["materials"]):
        raise rebind.RebindError("fpp.build.materials 必须有不重复的材质名")
    renderers = desc["renderers"]
    rnames = [r["name"] for r in renderers]
    if len(set(rnames)) != len(rnames):
        raise rebind.RebindError("fpp.build.renderers 有重复的渲染器名")
    if career is None or not {"hero_fpp_%d_A_%s" % (career, side) for side in ("L", "R")} <= set(rnames):
        raise rebind.RebindError("fpp.build.renderers 必须提供自己 Career 的 hero_fpp_<Career>_A_L/R")
    meshes = {m["name"]: m for m in data["meshes"]}
    for i, renderer in enumerate(renderers):
        mesh_name = renderer.get("mesh", renderer["name"])
        if mesh_name not in meshes:
            raise rebind.RebindError("fpp.build.renderers[%d].mesh 不在源网格里: %s" % (i, mesh_name))
        if renderer["bones_like"] not in ("hero_fpp_101_A_L", "hero_fpp_101_A_R"):
            raise rebind.RebindError("fpp.build.renderers[%d].bones_like 不是模板手的 L/R 渲染器" % i)
        used = renderer.get("materials", [renderer.get("material", data["materials"][0]["name"])])
        if not isinstance(used, list) or not all(m in materials for m in used):
            raise rebind.RebindError("fpp.build.renderers[%d] 引用了未声明的材质" % i)
        if "materials" in renderer and len(used) != len(meshes[mesh_name]["submeshes"]):
            raise rebind.RebindError("fpp.build.renderers[%d].materials 数量与源子网格不一致" % i)


def bundle_declaration(doc, bundle, prefabs, materials):
    """生成已经存在的材质声明协议；shader 注册只更新一处，不让默认 Character 覆盖作者的 shader。"""
    entry = {"file": bundle, "prefabs": prefabs}
    props, shaders = {}, {}
    for mat in materials:
        value = {}
        for field in ("colors", "floats"):
            values = mat.get(field, {})
            value.update({v["name"]: v["value"] for v in values} if isinstance(values, list) else values)
        if value:
            props[mat["name"]] = value
        shader = mat.get("shader", SH.DEFAULT_SHADER)
        if shader != SH.DEFAULT_SHADER:
            shaders[mat["name"]] = shader
        if shader.startswith(SH.MOD_PREFIX):
            existing = [r for registrations in [doc.get("shaders", [])] + [b.get("shaders", []) for b in doc.get("bundles", [])]
                        for r in registrations if r["name"] == shader]
            if len(existing) > 1:
                raise rebind.RebindError("shader 注册重复: " + shader)
            if existing:
                existing[0]["file"] = bundle
            else:
                doc.setdefault("shaders", []).append({"name": shader, "file": bundle})
    if props:
        entry["material_props"] = props
    if shaders:
        entry["materials"] = shaders
    return entry


def hand_skeleton(reference, data, desc):
    """模板层级不裁剪，只压缩渲染器骨表；未用到的 Nub 不能混进武器换手的按名匹配数组。

    1214_Left 等武器没有部分 Nub，原版 ChangeHandSkin 会跳过缺名项；即使权重为零也会导致后续索引错位。
    依据 custom_skeleton.md 调研 §2.1 / §3.1。额外渲染器共用 bones_like 时使用它们的权重并集。
    """
    result = copy.deepcopy(reference)
    meshes = {m["name"]: m for m in data["meshes"]}
    for key, renderer in result["renderers"].items():
        used = {p for r in desc["renderers"] if r["bones_like"] == key
                for row in meshes[r.get("mesh", r["name"])]["weights"] for p, weight in row if weight > 0}
        if used:
            renderer["bones"] = [n["path"] for n in data["nodes"] if n["path"] in used]
    return result


def write_body(data, name, hero_sid, work):
    """现有 GFModHeroBodyBuild 的 mesh.bin / body.json，不另建一套 Unity 网格格式。"""
    work = Path(work)
    paths = [n["path"] for n in data["nodes"]]
    index = {p: i for i, p in enumerate(paths)}
    palette = paths
    if data.get("preserve_skeleton"):
        used = {p for m in data["meshes"] for row in m["weights"] for p, weight in row if weight > 0}
        palette = [p for p in paths if p in used]
    palette_index = {p: i for i, p in enumerate(palette)}
    bones = [{"name": n["name"], "parent": index[n["parent"]] if n["parent"] else -1,
              "pos": n["position"], "rot": n["rotation"], "scale": n["scale"]} for n in data["nodes"]]
    position, normal, uv, bone_index, bone_weight = [], [], [], [], []
    materials = copy.deepcopy(data["materials"])
    mats = {m["name"]: i for i, m in enumerate(materials)}
    subs = [[] for _ in materials]
    for mesh in data["meshes"]:
        base = len(position) // 3
        for v, n, t, weights in zip(mesh["positions"], mesh["normals"], mesh["uv0"], mesh["weights"]):
            position.extend(v); normal.extend(n); uv.extend(t)
            bone_index.extend([palette_index[p] for p, _ in weights] + [0] * (4 - len(weights)))
            bone_weight.extend([w for _, w in weights] + [0.0] * (4 - len(weights)))
        for material, sub in zip(mesh["materials"], mesh["submeshes"]):
            if material not in mats:
                raise rebind.RebindError("网格 %s 引用未声明材质 %s" % (mesh["name"], material))
            subs[mats[material]].extend(base + v for v in sub)
    with open(work / "mesh.bin", "wb") as f:
        for code, values in (("f", position), ("f", normal), ("f", uv), ("i", bone_index), ("f", bone_weight)):
            f.write(struct.pack("<%d%s" % (len(values), code), *values))
        for sub in subs:
            f.write(struct.pack("<%di" % len(sub), *sub))
    world = handskel.world_matrices(data["nodes"])
    hip = next(n for n in data["nodes"] if n["path"] == data["motion_root"]) if data.get("motion_root") else next(n for n in data["nodes"] if n["name"] == "Bip001")
    for mat in materials:
        mat["textures"] = [{"slot": slot, "file": file} for slot, file in mat.get("textures", {}).items()]
        for kind in ("floats", "colors"):
            mat[kind] = [{"name": k, "value": v} for k, v in mat.get(kind, {}).items()]
    body = {"format": 1, "name": name, "variant": "retarget" if data.get("preserve_skeleton") else "rebind", "heroSid": hero_sid, "bones": bones,
            "pelvis_height": world[hip["path"]][7], "materials": materials,
            "mesh": {"file": "mesh.bin", "name": name + "_body", "vertexCount": len(position) // 3,
                     "indexCounts": [len(s) for s in subs], "bones": [data["nodes"][index[p]]["name"] for p in palette], "rootBone": hip["name"]}}
    if data.get("preserve_skeleton"):
        body.update(height=data["height"], motion_root=data["motion_root"], centerBone=data["contract"]["center"])
        write(work / "skeleton_contract.json", data["contract"])
    if data.get("shader_sources"):
        body["shader_sources"] = data["shader_sources"]
    write(work / "body.json", body)
    return body


def unity_build(view, work, name, output, bundle):
    """只运行现有编辑器入口；测试机路径由既有 GFMOD_UNITY_* 环境配置提供。"""
    host = os.environ.get("GFMOD_UNITY_HOST", "CFT-Win")
    share = Path(os.environ.get("GFMOD_UNITY_SMB", "/Volumes/192.168.100.249/gfmod_unity"))
    remote = os.environ.get("GFMOD_UNITY_WIN", "G:\\gfmod_unity")
    unity = os.environ.get("GFMOD_UNITY_EXE", "G:\\Program Files\\Unity\\Editor\\Unity.exe")
    import uuid
    job = "model_" + name + "_" + view + "_" + uuid.uuid4().hex[:10]
    project = share / job
    shutil.copytree(MODKIT / "unity" / "GFModAssets", project, ignore=shutil.ignore_patterns("Library", "Temp", "Logs", "obj", "GFModHero*Gen"))
    source = project / "Assets" / "GFModModelSource"
    shutil.copytree(work, source)
    rp = remote + "\\" + job
    if view == "fpp":
        method = "GFModHeroHandBuild.Run"
        args = '-gfmodHandJson "Assets/GFModModelSource/hand_build.json"'
    else:
        method = "GFModHeroBodyBuild.Run"
        args = '-gfmodBodySpec "%s\\Assets\\GFModModelSource" -gfmodName "%s"' % (rp, bundle)
    cmd = 'cd /d "%s" && "%s" -batchmode -nographics -quit -projectPath "%s" -executeMethod %s %s -gfmodOut "%s\\out" -logFile "%s\\unity.log"' % (rp, unity, rp, method, args, rp, rp)
    proc = subprocess.run(["ssh", "-o", "BatchMode=yes", host, cmd], capture_output=True, text=True)
    # SMB 对刚写出的日志有缓存；构建进程退出后经 ssh 读真实文件，不加延时 / 重试。
    log_read = subprocess.run(["ssh", "-o", "BatchMode=yes", host, 'type "%s\\unity.log"' % rp], capture_output=True, text=True)
    if log_read.returncode:
        raise rebind.RebindError("无法读取 Unity 构建日志: " + log_read.stderr)
    log = log_read.stdout
    (Path(work) / "unity.log").write_text(log, encoding="utf-8")
    if proc.returncode or method.split(".")[0] + " OK" not in log:
        cause = "\n".join(line for line in log.splitlines() if "FAILED" in line or "error CS" in line or "Exception:" in line)
        raise rebind.RebindError("Unity %s 构建失败，远端日志 %s\\unity.log\n%s\n%s" % (view, rp, cause, log[-1200:]))
    shutil.copyfile(project / "out" / bundle, Path(output) / bundle)
    return bundle


def build_model(model_dir, output, name=None, career=None, hero_sid=0, blender=None, prepare_only=False):
    from . import bodyretarget, handrig, export_hand, herobody, herobody_anim, humanoid, pbr
    model_dir, output = Path(model_dir).resolve(), Path(output).resolve()
    doc = read(model_dir / "model.json")
    if doc.get("format") != 1 or doc.get("kind") != "hero":
        raise rebind.RebindError("model.json 必须是 format=1、kind=hero")
    config = skelmap.declaration.parse(doc, model_dir=str(model_dir))
    if config is None:
        raise rebind.RebindError("model.json 没有 skeleton 声明")
    name = name or model_dir.name
    if not re.fullmatch(r"[a-z][a-z0-9_]*", name):
        raise rebind.RebindError("--name 必须是小写字母开头的字母 / 数字 / 下划线")
    if output.exists() and any(output.iterdir()):
        raise rebind.RebindError("输出目录必须为空: " + str(output))
    views = [v for v in ("fpp", "tpp") if config[v]["mode"] != "template"]
    if not views:
        raise rebind.RebindError("至少一个视图需声明 mode=rebind 或 retarget")
    for view in views:
        if view == "fpp" and config[view]["mode"] == "rebind":
            unavailable = set(doc.get("fpp", {})) & {"ik", "offsets", "retarget_states"}
            if unavailable:
                raise rebind.RebindError("fpp.%s 是运行时 retarget 参数，当前 rebind 不使用它" % sorted(unavailable)[0])
        elif config["tpp"]["feet"] != "none" and config["tpp"]["mode"] != "retarget":
            raise rebind.RebindError("tpp.feet=%s 尚未实现" % config["tpp"]["feet"])
    if "anim" in config["skeleton"]["extra_bones"].values() and any(config[v]["mode"] == "rebind" for v in views):
        raise rebind.RebindError("skeleton.extra_bones 的 anim 需要保留作者骨架；rebind 会合并额外骨权重，不能保留它的动画")
    blender = herobody_anim.find_blender(blender)
    output.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="gfmod_model_"))
    result_doc = {k: copy.deepcopy(v) for k, v in doc.items() if k not in ("skeleton", "fpp", "tpp")}
    # 仅复制模型清单已声明的包 / 图标，不把源 FBX、源贴图或构建缓存混入分发目录。
    for entry in doc.get("bundles", []):
        skelmap.declaration.source_path(entry["file"], "bundles.file")
        src = model_dir / entry["file"]
        if src.is_file():
            dst = output / entry["file"]; dst.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(src, dst)
    for value in doc.get("icons", {}).values():
        for rel in value if isinstance(value, list) else [value]:
            skelmap.declaration.source_path(rel, "icons", str(model_dir))
            dst = output / rel; dst.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(model_dir / rel, dst)
    reports = []
    for view in views:
        stage = work / view; stage.mkdir()
        declared = read(model_dir / config[view]["build"]) if "build" in config[view] else None
        if view == "fpp":
            if declared is not None:
                validate_hand_source(declared)
            if declared is not None and career is None:
                career = declared.get("career")
            reference_dir = work / "reference_hand"
            if export_hand.run("101", str(reference_dir), paths.INDEX_PATH, paths.CACHE_DIR) != 0:
                raise rebind.RebindError("导出 101 技能手模板失败")
            reference = read(reference_dir / "skeleton.json")
            template_nodes = reference["nodes"]
            takes = [s.get("take", s["name"]) for s in declared["controller"]["states"]] if declared else doc.get("hand", {}).get("states", [])
        else:
            tpl = herobody.load_template(workdir=str(work / "reference_body"))
            template_nodes = body_nodes(tpl.skeleton())
            takes = list(herobody.CLIP_KEYS) + [r + "." + k for r, v in herobody.ROLE_SPECS.items() for k in v["keys"]]
        snapshot_path = stage / "source_snapshot.json"
        blender_run(blender, "inspect", {"source": str(model_dir / config[view].get("source", config["skeleton"]["source"])),
                                        "output": str(snapshot_path), "output_dir": str(stage), "model_dir": str(model_dir),
                                        "actions": takes, "fps": 60 if view == "fpp" else 30, "declared_materials": declared is not None,
                                        "preserve_animation_trs": config[view]["mode"] == "retarget"}, stage)
        snapshot = read(snapshot_path)
        removed_submeshes = submeshes.drop_empty(snapshot["meshes"], declared["renderers"] if view == "fpp" and declared else ())
        native = humanoid.read(model_dir / config[view].get("source", config["skeleton"]["source"]),
                               skelmap.declaration.map_for_view(config["skeleton"]["map"], view))
        if native:
            snapshot["human_bones"] = native
        if declared is not None:
            materials = copy.deepcopy(declared.get("materials", [declared["material"]] if "material" in declared else []))
            _copy_material_files(materials, (model_dir / config[view]["build"]).parent, stage, declared.get("shader_sources", []))
            snapshot["materials"] = materials
        profile = None
        if view == "fpp" and config[view]["mode"] == "retarget":
            data, report = handrig.prepare(snapshot, template_nodes, config)
            data["materials"] = normalize_materials(data["materials"])
        elif view == "tpp" and config[view]["mode"] == "retarget":
            data, report, profile = bodyretarget.prepare(snapshot, template_nodes, config)
            data["materials"] = normalize_materials(data["materials"])
        else:
            data, report = prepare(snapshot, template_nodes, config, view)
        if declared and declared.get("shader_sources"):
            data["shader_sources"] = [Path(f).name for f in declared["shader_sources"]]
        report["empty_submeshes"] = removed_submeshes
        reports.append(report)
        if view == "fpp":
            imported = []
            if config['fpp']['retarget_states']:
                from . import animsource
                native_source = animsource.load({'native':'res/characters/hero/101/101'}, str(stage / 'native_states'))
                existing = {s['name']:s for s in declared['controller']['states']} if declared else {}
                imported, native_graph = handrig.import_states(data, template_nodes, config['fpp']['retarget_states'], existing, native_source)
                report['imported_states'] = imported
            desc = hand_description(doc, data, name, career, declared)
            if imported:
                handrig.add_imported_states(desc, imported, career, native_graph)
            validate_hand_description(doc, data, desc, career)
            if imported:
                result_doc['hand']['states'] = list(dict.fromkeys(result_doc['hand']['states'] + [s['name'] for s in imported]))
            if declared:
                desc["materials"] = data["materials"]
                if "shader_sources" in desc:
                    desc["shader_sources"] = [Path(f).name for f in desc["shader_sources"]]
            if "hand_rig" in data:
                desc["hand_rig"] = {"prefab": name + "_rig", "profile": data["hand_rig"]}
                skeleton = handrig.build_skeleton(reference, data, desc)
            else:
                skeleton = hand_skeleton(reference, data, desc)
            write(stage / "converted.json", data)
            blender_run(blender, "export", {"data": str(stage / "converted.json"), "output": str(stage / "model.fbx")}, stage)
            write(stage / "skeleton.json", skeleton)
            write(stage / "hand_build.json", desc)
            pbr.convert_desc(str(stage / "hand_build.json"))
            prefabs = {"hand": desc["prefab"]}
            built_description = read(stage / "hand_build.json")
            bundle_name = desc["bundle"] + ".bundle"
        else:
            body = write_body(data, name, hero_sid, stage)
            write(stage / "layout.json", {"layout": tpl.layout()})
            overrides = {}
            if profile is not None:
                overrides = profile.author_actions(snapshot["actions"])
            for key, action in data["actions"].items():
                frames = []
                for row in action["frames"]:
                    local = {}
                    for n in data["nodes"]:
                        m = glb.mat_mul(glb.mat_inv(row[n["parent"]]), row[n["path"]]) if n["parent"] else row[n["path"]]
                        rotation_matrix = list(m)
                        for r in range(3):
                            for c in range(3):
                                rotation_matrix[r * 4 + c] /= n["scale"][c]
                        local[n["path"]] = [m[3], m[7], m[11]] + matrix_quaternion(rotation_matrix)
                    frames.append(local)
                overrides[key] = (herobody_anim.clip_from_samples(key, data["fps"], frames), "source:" + key)
            compiled = None
            if profile is not None:
                compiled = {key: profile.compile_clip(tpl.clips[pattern.format(m=tpl.model)], config["tpp"]["feet"])
                            for key, pattern in herobody.CLIP_KEYS.items() if pattern.format(m=tpl.model) in tpl.clips}
                report["clips"] = profile.clip_reports
            herobody.write_clips(tpl, body, str(stage / "clips"), prefix=name, overrides=overrides,
                                compiled=compiled, preserve_overrides=profile is not None)
            pbr.convert_desc(str(stage / "body.json"))
            prefabs = {r: name + "_" + r for r in herobody.ROLE_PREFABS}
            built_description = read(stage / "body.json")
            bundle_name = name + "_body.bundle"
        if not prepare_only:
            if not re.fullmatch(r"[a-z0-9_.-]+\.bundle", bundle_name):
                raise rebind.RebindError("资源包文件名只能含小写字母、数字、下划线、点、连字符")
            bundle = unity_build(view, stage, name, output, bundle_name)
            used_materials = built_description["materials"]
            if view == "fpp":
                first = used_materials[0]["name"]
                used = {name for renderer in desc["renderers"] for name in renderer.get("materials", [renderer.get("material", first)])}
                used_materials = [m for m in used_materials if m["name"] in used]
            entry = bundle_declaration(result_doc, bundle, prefabs, used_materials)
            if view == "fpp" and "hand_rig" in desc:
                entry["hand_rig"] = desc["hand_rig"]
            result_doc.setdefault("bundles", []).append(entry)
    write(output / "build_report.json", {"format": 1, "views": reports})
    if prepare_only:
        shutil.copytree(work, output / "prepared")
    else:
        write(output / "model.json", result_doc)
        from . import herocheck
        errors = herocheck.check_hero_model(str(output), result_doc, career)
        if errors:
            raise rebind.RebindError("生成模型未通过离线核对:\n" + "\n".join(errors))
    return {"output": str(output), "work": str(work), "views": views, "prepared": prepare_only}
