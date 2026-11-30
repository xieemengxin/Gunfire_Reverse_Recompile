#!/usr/bin/env python3
"""真实工具链验收：仓库示例网格 -> 任意骨名 / 多余骨 / 多材质 FBX -> build-model -> Unity 包 -> gfmod build。

默认运行真实 Unity 构建（只往配置的 gfmod_unity 目录写工具产物），不用用户素材，不启停游戏。
  python3 modkit/assets/tests/run_skeleton_pipeline.py --out <空目录> [--blender <路径>]
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys

MODKIT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(MODKIT / "assets"), str(MODKIT / "sdk")]
from gfassets import animclip, glb, handskel, herocheck_body as hc, heromodel, retarget as rt, skelmap
from gfassets.herobody_anim import find_blender
from gfmod_sdk.build import build

SOURCE = MODKIT / "examples" / "example_brawler" / "assets" / "pugilist"


def baseline(directory):
    directory.mkdir()
    for kind in ("arms", "body_basic"):
        shutil.copyfile(SOURCE / ("pugilist_%s.bundle" % kind), directory / ("base_%s.bundle" % kind))
    return {"format": 1, "kind": "hero", "bundles": [
        {"file": "base_arms.bundle", "prefabs": {"hand": "pugilist_hand"},
         "materials": {"pugilist_gauntlet": "GFMod/example_brawler/GauntletPulse"},
         "shaders": [{"name": "GFMod/example_brawler/GauntletPulse", "file": "base_arms.bundle"}]},
        {"file": "base_body_basic.bundle", "prefabs": {r: "pugilist_" + r for r in hc.ROLES}}]}


def fixture(view, total):
    is_hand = view == "fpp"
    pf = hc.read_prefab(str(SOURCE / ("pugilist_arms.bundle" if is_hand else "pugilist_body_basic.bundle")),
                        "pugilist_hand" if is_hand else "pugilist_teammate")
    nodes = [dict(n["local"], name=n["name"], path=p, parent=p.rsplit("/", 1)[0] if "/" in p else "", bone=True)
             for p, n in pf["nodes"].items() if n["name"] == "All_Root" or n["name"].startswith("Bip001")]
    original = skelmap.Rig(nodes)
    mapping = skelmap.require_valid(skelmap.resolve(original, {"preset": "biped", "map": {}}, view))
    renamed, remap = [], {}
    for i, n in enumerate(original.nodes):
        name = "Joint_%03d" % i
        parent = remap.get(n["parent"], "")
        path = (parent + "/" if parent else "") + name
        remap[n["path"]] = path
        renamed.append(dict(n, name=name, path=path, parent=parent))
    parent = remap[mapping["mapping"]["r_hand"]["path"]]
    for i in range(total - len(renamed)):
        name = "Aux_%03d" % i
        renamed.append({"name": name, "path": parent + "/" + name, "parent": parent, "position": [0, 0, 0],
                        "rotation": [0, 0, 0, 1], "scale": [1, 1, 1], "bone": True})
    meshes = []
    world = hc.world_matrices(pf["root"])
    for smr in pf["smrs"]:
        if is_hand and not smr["node"].startswith("hero_fpp_"):
            continue
        md = smr["mesh"]
        matrix = world[smr["node"]]
        inverse = glb.mat_inv(matrix)
        weights = [[[remap[smr["bones"][i]], w] for i, w in zip(ids, values) if w > 0]
                   for ids, values in zip(md["bone_indices"], md["bone_weights"])]
        mesh = {"name": smr["node"], "positions": [glb.mat_apply_point(matrix, v) for v in md["positions"]],
                "normals": [rt.unit([sum(inverse[c * 4 + r] * n[c] for c in range(3)) for r in range(3)]) for n in md["normals"]],
                "uv0": md["uv0"], "weights": weights, "submeshes": md["submeshes"], "materials": ["skin"]}
        if is_hand and mesh["name"].endswith("_L"):
            sub = mesh["submeshes"][0]
            cut = len(sub) // 6 * 3
            mesh["submeshes"] = [sub[:cut], sub[cut:]]
            mesh["materials"] = ["skin", "cloth"]
        meshes.append(mesh)
    actions = {}
    if is_hand:
        clips = pf["animators"][0]["controller"]["clips"]
        for state, source in (("Idle", "FormIdle"), ("Fire", "CannonFire")):
            clip = next(c for c in clips if c.name.endswith("_" + source))
            animclip.resolve_paths(clip, pf["nodes"])
            duration = .2 if state == "Idle" else .25
            frames = []
            for i in range(round(duration * 60) + 1):
                t = 0 if state == "Idle" else i / 60
                values = {remap[p]: v for p, v in handskel.sample_locals(clip, t).items() if p in remap}
                frames.append(handskel.world_matrices(renamed, values))
            actions[state] = {"fps": 60, "length": duration, "frames": frames}
    data = {"format": 1, "nodes": renamed, "meshes": meshes, "fps": 60 if is_hand else 30, "actions": actions,
            "materials": [{"name": "skin", "textures": {}, "colors": {"_Color": [.3, .3, .3, 1]}}]}
    if is_hand:
        data["materials"].append({"name": "cloth", "textures": {}, "colors": {"_Color": [.15, .2, .2, 1]}})
    source_map = {role: remap[e["path"]].rsplit("/", 1)[-1] for role, e in mapping["mapping"].items() if e["path"]}
    return data, source_map, pf


def hand_states():
    names = ["Hidden", "Enter", "FormIdle", "CannonFire", "ChargeStart", "ChargeLoop", "Punch", "Uppercut", "SlamRaise",
             "SlamHold", "SlamLand", "UltRise", "UltHover", "UltDive", "UltLand", "Exit"]
    return {"states": names, "default": "Hidden", "form_idle": "FormIdle"}


def published_probe(model, out):
    mod = out / "mod"
    (mod / "logic").mkdir(parents=True)
    shutil.copytree(model, mod / "assets" / "avatar")
    heromodel.write(mod / "mod.json", {"id": "example_brawler", "name": "骨架管线验收", "version": "0.1.0"})
    (mod / "logic" / "probe.py").write_text('''from gfmod import hero, node, skill
@skill(9090, "X", "检查一", 0.5)
class One:
    class Wait(node.Timer):
        time = 0.2
@skill(9084, "V", "检查二", 0.5)
class Two:
    class Wait(node.Timer):
        time = 0.2
@hero(sid=599, career=540, name="骨架验收", slots={"Career": 9090, "Throw": 9084}, model="assets/avatar")
class Probe:
    pass
''', encoding="utf-8")
    build(str(mod), str(out / "published"))
    client = heromodel.read(out / "published" / "example_brawler" / "client.json")
    hero = client["heroes"][0]
    assert hero["sid"] == 599 and hero["career"] == 540 and hero["shape"] == 10599
    assert not {"skeleton", "fpp", "tpp"} & set(hero["model"])


def run(out, blender, tpp_mode="rebind", feet="none", fpp_mode="rebind", native_states=False, empty_slots=False):
    for view, total, target_count in (("fpp", 132, 68), ("tpp", 389, 61)):
        case = out / view; case.mkdir()
        source = case / "source"
        doc = baseline(source)
        data, mapping, original = fixture(view, total)
        if view == 'fpp' and empty_slots:
            left=next(m for m in data['meshes'] if m['name'].endswith('_L'))
            right=next(m for m in data['meshes'] if m['name'].endswith('_R'))
            left['materials'].insert(1,'source_aux');left['submeshes'].insert(1,[])
            tri=right['submeshes'][0];cut=len(tri)//6*3
            right['submeshes']=[tri[:cut],tri[cut:]];right['materials']=['skin','source_aux']
            data['materials'].append({'name':'source_aux','textures':{},'colors':{'_Color':[.25,.25,.25,1]}})
        doc.update(skeleton={"source": "source.fbx", "preset": "auto", "map": mapping}, fpp={"mode": "template"}, tpp={"mode": "template"})
        doc[view] = {"mode": tpp_mode if view == "tpp" else fpp_mode, "build": "build.json"}
        if view == "tpp":
            doc[view]["feet"] = feet
            target_count = total if tpp_mode == "retarget" else target_count
        if view == "fpp":
            target_count = total if fpp_mode == "retarget" else target_count
            if native_states:
                doc[view]["retarget_states"] = ["Throw", "SKill", "52009_charge", "52009_shoot"]
            data["materials"][1]["shader"] = "GFMod/example_brawler/GauntletPulse"
            shutil.copyfile(MODKIT / "examples" / "example_brawler" / "tools" / "shaders" / "GauntletPulse.shader", source / "pulse.shader")
            doc["hand"] = {"states": ["Hidden", "Idle", "Fire"], "default": "Hidden", "form_idle": "Idle"}
            renderers = [{"name": m["name"], "mesh": m["name"], "materials": m["materials"], "bones_like": "hero_fpp_101_A_" + m["name"][-1]} for m in data["meshes"]]
            desc = {"career": 540, "renderers": renderers, "materials": data["materials"], "shader_sources": ["pulse.shader"], "skill_hand": {}, "material_ctrl": {},
                    "controller": {"default": "Hidden", "states": [
                        {"name": "Hidden", "take": "0Rest", "loop": True, "renderers": {r["name"]: 0 for r in renderers}},
                        {"name": "Idle", "take": "Idle", "loop": True, "renderers": {r["name"]: 1 for r in renderers}},
                        {"name": "Fire", "take": "Fire", "loop": False, "next": "Idle", "renderers": {r["name"]: 1 for r in renderers}}]}}
        else:
            doc["hand"] = hand_states()
            desc = {"materials": data["materials"]}
        heromodel.write(source / "model.json", doc)
        heromodel.write(source / "build.json", desc)
        heromodel.write(case / "source_data.json", data)
        print("==", view, total, "source bones", flush=True)
        heromodel.blender_run(blender, "export", {"data": str(case / "source_data.json"), "output": str(source / "source.fbx")}, case)
        result = heromodel.build_model(source, case / "built", name="pipeline_" + view, career=540, hero_sid=599, blender=blender)
        report = heromodel.read(case / "built" / "build_report.json")["views"][0]
        if view == "fpp" and empty_slots:
            assert report["empty_submeshes"] == [{"mesh": "hero_fpp_540_A_L", "removed": [1]}]
        assert report["source_bones"] == total and report["target_bones"] == target_count
        pf = hc.read_prefab(str(case / "built" / ("pipeline_%s_%s.bundle" % (view, "hand" if view == "fpp" else "body"))),
                            "pipeline_%s_%s" % (view, "hand" if view == "fpp" else "teammate"))
        if view == "fpp":
            clips = {c.name: c for c in pf["animators"][0]["controller"]["clips"]}
            for state, loop in (("Hidden", True), ("Idle", True), ("Fire", False)):
                clip = clips["pipeline_fpp_hand_" + state]
                assert bool(clip.settings["m_LoopTime"]) == loop, (state, clip.settings)
            if native_states:
                params = pf["animators"][0]["controller"]["params"]
                assert all(params[n]["type"] == 9 for n in doc[view]["retarget_states"])
            left = next(s for s in pf["smrs"] if s["node"].endswith("_L"))
            assert len(left["materials"]) == len(left["mesh"]["submeshes"]) == 2
            for smr in pf["smrs"]:
                used = {i for ids, values in zip(smr["mesh"]["bone_indices"], smr["mesh"]["bone_weights"]) for i, weight in zip(ids, values) if weight > 0}
                assert len(used) == len(smr["bones"])
            result_doc = heromodel.read(case / "built" / "model.json")
            registrations = [r for b in result_doc["bundles"] for r in b.get("shaders", [])] + result_doc.get("shaders", [])
            assert [r for r in registrations if r["name"] == "GFMod/example_brawler/GauntletPulse"] == [
                {"name": "GFMod/example_brawler/GauntletPulse", "file": "pipeline_fpp_hand.bundle"}]
            assert result_doc["bundles"][-1]["materials"] == {"cloth": "GFMod/example_brawler/GauntletPulse"}
        else:
            import numpy as np
            before = np.array([v for m in data["meshes"] for v in m["positions"]])
            world = hc.world_matrices(pf["root"])
            after = np.array([glb.mat_apply_point(world[m["node"]], v) for m in pf["smrs"] for v in m["mesh"]["positions"]])
            assert .8 < (after[:, 1].max() - after[:, 1].min()) / (before[:, 1].max() - before[:, 1].min()) < 1.2
            if tpp_mode == "retarget":
                assert len(pf["skeleton_contract"]["author_nodes"]) == total
                assert all(p.rsplit("/", 1)[-1].startswith("gfmod:") for s in pf["smrs"] for p in s["bones"])
        published_probe(case / "built", case)
        heromodel.write(case / "result.json", dict(result, source_bones=total, target_bones=target_count, sdk_build=True))
        print(view, "PASSED", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", required=True)
    p.add_argument("--blender")
    p.add_argument("--empty-slots", action="store_true")
    p.add_argument("--native-states", action="store_true")
    p.add_argument("--fpp-mode", choices=("rebind", "retarget"), default="rebind")
    p.add_argument("--tpp-mode", choices=("rebind", "retarget"), default="rebind")
    p.add_argument("--feet", choices=("none", "plant"), default="none")
    args = p.parse_args()
    out = Path(args.out).resolve()
    if out.exists() and any(out.iterdir()):
        p.error("输出目录必须为空")
    out.mkdir(parents=True, exist_ok=True)
    os.environ["GFMOD_STRICT_FEATURES"] = "1"
    run(out, find_blender(args.blender), args.tpp_mode, args.feet, args.fpp_mode, args.native_states, args.empty_slots)
    print("ALL SKELETON PIPELINES PASSED")
