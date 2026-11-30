"""从实际身体包解码动作并 CPU 蒙皮 / 预览；没有 GPU 的主机也能检查动作。

  python3 -m gfassets.posepreview <包> <预制体前缀> -o <联系表.png> [--title <来源标记>]
复用 matpreview 的材质规则与近似着色；不是实机画面，不画阴影 / 描边 / 法线贴图。
"""
from __future__ import annotations

import argparse
import numpy as np

from . import animclip, herocheck, herocheck_body as hc, matpreview as mp


def _skin_matrices(mesh, bone_world):
    bind = np.array([b["bindpose"] for b in mesh["bones"]], dtype=np.float64).reshape(-1, 4, 4)
    return np.asarray(bone_world).reshape(-1, 4, 4) @ bind


def _skin_positions(mesh, matrices):
    ids = np.array(mesh["bone_indices"], dtype=np.int32)
    weights = np.array(mesh["bone_weights"], dtype=np.float64)
    v = np.concatenate([np.array(mesh["positions"]), np.ones((len(ids), 1))], axis=1)
    return (np.einsum("nabc,nc->nab", matrices[ids], v) * weights[:, :, None]).sum(axis=1)[:, :3]


def skin_positions(mesh, bone_world):
    # 原版武器会用零缩放折叠弹壳 / 特效骨；只求位置不该为了未使用的法线去求奇异矩阵的逆。
    return _skin_positions(mesh, _skin_matrices(mesh, bone_world))


def skin_mesh(mesh, bone_world):
    matrices = _skin_matrices(mesh, bone_world)
    position = _skin_positions(mesh, matrices)
    ids = np.array(mesh["bone_indices"], dtype=np.int32)
    weights = np.array(mesh["bone_weights"], dtype=np.float64)
    normals = np.array(mesh["normals"])
    normal_matrices = np.linalg.inv(matrices[:, :3, :3]).transpose(0, 2, 1)
    normal = (np.einsum("nabc,nc->nab", normal_matrices[ids], normals) * weights[:, :, None]).sum(axis=1)
    return position, normal


def posed_model(bundle, prefab, key, time, entry=None):
    pf = hc.read_prefab(bundle, prefab)
    an = pf["animators"][0]
    clips = an["controller"]["clips"]
    clip = next(c for c in clips if c.name == key or c.name.endswith("_" + key))
    base = an["node"]
    paths = [p[len(base) + 1:] if base else p for p in pf["nodes"] if not base or p.startswith(base + "/")]
    animclip.resolve_paths(clip, paths)
    overrides = {}
    for c in clip.curves:
        if c.type_id == animclip.TYPE_TRANSFORM and c.path is not None:
            overrides.setdefault(c.path, {})[c.kind] = animclip.sample_curve(c, time)
    world = hc.world_matrices(pf["root"], overrides, base)
    raw = herocheck._Bundle(bundle)
    objects = {o.path_id: (sf, o) for sf in raw.files for o in sf.objects.values()}
    p, n, u, tris, mids, materials = [], [], [], [], [], []
    offset = 0
    for smr in pf["smrs"]:
        mesh = smr["mesh"]
        position, normal = skin_mesh(mesh, [world[b] for b in smr["bones"]])
        p.append(position); n.append(normal); u.append(np.array(mesh["uv0"]))
        for i, sub in enumerate(mesh["submeshes"]):
            sf, obj = objects[smr["materials"][i]]
            material = mp.material_from_tree(raw.resolve, sf, obj.read_typetree(), entry)
            materials.append(material)
            rows = np.array(sub, dtype=np.int32).reshape(-1, 3) + offset
            tris.extend(rows.tolist()); mids.extend([len(materials) - 1] * len(rows))
        offset += len(position)
    return np.concatenate(p), np.concatenate(n), np.concatenate(u), tris, mids, materials


def weapon_model(sid):
    """按游戏的第一子节点规则取 TPP 武器；保留预制体局部变换，不编造握把坐标。"""
    from UnityPy.helpers.MeshHelper import MeshHandler
    game = mp._GameBundles()
    path = "res/characters/weapons/%d/%d_tpp" % (sid, sid)
    bname = game.idx.bundle_for(path)
    if bname is None:
        raise ValueError("索引没有武器 TPP: " + path)
    game.open(bname)
    hit = game.find_prefab(path)
    if hit is None:
        raise ValueError("武器 TPP 预制体不存在: " + path)
    root = game.build_tree(*hit)
    child = root["children"][0]
    return mp._collect(child, game.resolve, None, MeshHandler, owner="vanilla")


def attach_weapon(model, weapon, matrix):
    pos, normal, uv, tris, mids, mats = model
    wp, wn, wu, wt, wm, wmat = weapon
    matrix = np.array(matrix).reshape(4, 4)
    wp = wp @ matrix[:3, :3].T + matrix[:3, 3]
    wn = wn @ np.linalg.inv(matrix[:3, :3])
    return np.concatenate([pos, wp]), np.concatenate([normal, wn]), np.concatenate([uv, wu]), \
        list(tris) + (np.array(wt) + len(pos)).tolist(), list(mids) + [m + len(mats) for m in wm], list(mats) + list(wmat)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("bundle")
    p.add_argument("prefix")
    p.add_argument("-o", "--out", required=True)
    p.add_argument("--title", default="built bundle / CPU preview")
    p.add_argument("--weapon", type=int, help="把原版 TPP 武器按 Prop1 真实挂到手上")
    args = p.parse_args(argv)
    jobs = [("teammate", "pistol_stand", 0), ("teammate", "pistol_run_f", .25), ("teammate", "ar_stand", 0),
            ("teammate", "dying", 0), ("body", "idle", 0), ("show", "show_win", 0)]
    models = []
    weapon = weapon_model(args.weapon) if args.weapon is not None else None
    for role, key, time in jobs:
        model = posed_model(args.bundle, args.prefix + "_" + role, key, time)
        if weapon is not None and role == "teammate" and key != "dying":
            pf = hc.read_prefab(args.bundle, args.prefix + "_" + role)
            clip = next(c for c in pf["animators"][0]["controller"]["clips"] if c.name.endswith("_" + key))
            animclip.resolve_paths(clip, pf["nodes"])
            overrides = {c.path: {} for c in clip.curves if c.path is not None}
            for c in clip.curves:
                if c.type_id == animclip.TYPE_TRANSFORM and c.path is not None:
                    overrides[c.path][c.kind] = animclip.sample_curve(c, time)
            world = hc.world_matrices(pf["root"], overrides)
            prop = hc.find_by_name(pf["root"], "Bip001 Prop1")
            model = attach_weapon(model, weapon, world[prop["path"]])
        if not np.isfinite(model[0]).all() or not np.isfinite(model[1]).all():
            raise ValueError("姿态 %s 出现非有限数" % key)
        models.append((key, model))
        print(key, "bounds", model[0].min(axis=0).tolist(), model[0].max(axis=0).tolist())
    from PIL import Image, ImageDraw
    mp.render_sheet(models, args.out)
    image = Image.open(args.out)
    labeled = Image.new("RGB", (image.width, image.height + 28), (30, 30, 30))
    labeled.paste(image, (0, 28))
    ImageDraw.Draw(labeled).text((8, 7), args.title, fill=(240, 240, 240))
    labeled.save(args.out)
    print(args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
