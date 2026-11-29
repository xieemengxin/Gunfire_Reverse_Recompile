"""从打好的身体资源包里读出队友预制体的骨架、网格（bindpose / 权重）与 controller 里的 clip，按 clip 摆姿势做蒙皮，
交给 Blender 渲正面 / 侧面，拼成联系表。看的是包里真正的数据（Unity 生成的 bindpose、导入后的 clip）。

用法：python3 body_preview.py <包> <输出目录> [--tag basic] [--name pugilist] [--blender <Blender 可执行文件>]
输出：<输出目录>/<tag>_stand.png（绑定姿势 + 持枪站立，正 / 侧）、<tag>_poses.png（跑、步枪站立、倒地、濒死、结算、待机）、
      <tag>_selecthome.png（选人预制体按它自己的根变换与默认 clip 摆放，正 / 侧 / 俯视；地上红十字是根原点，蓝箭头是根的 +Z）。
渲染开了背面剔除：三角形绕序错了会直接看到缺面。
队友骨架上套的 clip 名是 <名字>_<角色>_<键>（各角色的站位修正在 All_Root 曲线里，见 gfassets.herobody.ROLE_SPECS）。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
MODKIT = os.path.abspath(os.path.join(HERE, "../../.."))
sys.path.insert(0, os.path.join(MODKIT, "assets"))
from gfassets import animclip, herocheck_body as hc  # noqa: E402

# (标签, 角色, 键, 时刻)；键为 None 表示绑定姿势
STAND = [("rest", None, None, 0.0), ("pistol_stand", "teammate", "pistol_stand", 0.0),
         ("pistol_stand t=1.0", "teammate", "pistol_stand", 1.0)]
POSES = [("ar_stand", "teammate", "ar_stand", 0.0), ("pistol_run_f t=0.25", "teammate", "pistol_run_f", 0.25),
         ("ar_run_f t=0.5", "teammate", "ar_run_f", 0.5), ("melee_stand", "teammate", "melee_stand", 0.0),
         ("down end", "teammate", "down", 1.0), ("dying", "teammate", "dying", 0.0), ("crawl_f t=0.5", "teammate", "crawl_f", 0.5),
         ("help_loop", "teammate", "help_loop", 0.0), ("idle (lobby)", "body", "idle", 0.0),
         ("show_win (no All_Root)", "show", "show_win", 0.0)]
SELECT_TIMES = (0.0, 0.8)


def all_clips(bundle: str, name: str) -> dict:
    out = {}
    for role in hc.ROLES:
        pf = hc.read_prefab(bundle, "%s_%s" % (name, role))
        for an in pf["animators"]:
            for c in (an["controller"] or {}).get("clips", []):
                out[c.name] = c
    return out


def palette_sampler(bundle: str, pf: dict):
    """SMR 第 0 个材质的 _MainTex -> (u, v) 取色函数。"""
    import UnityPy
    env = UnityPy.load(bundle)
    objs = {o.path_id: o for o in env.objects}
    mid = pf["smrs"][0]["materials"][0]
    mt = objs[mid].read_typetree()
    tex = None
    for k, v in mt["m_SavedProperties"]["m_TexEnvs"]:
        if k == "_MainTex" and v["m_Texture"]["m_PathID"]:
            tex = objs[v["m_Texture"]["m_PathID"]].read().image.convert("RGB")
    if tex is None:
        return lambda u, v: (0.7, 0.7, 0.7)
    w, h = tex.size

    def f(u, v):
        x = min(w - 1, max(0, int(u * w)))
        y = min(h - 1, max(0, int((1 - v) * h)))
        return tuple(c / 255.0 for c in tex.getpixel((x, y)))
    return f


def pose_mesh(pf: dict, clip, t: float, color_of, keep_root: bool = False) -> dict:
    """keep_root：保留预制体根（与 Animator 节点）自己的变换，看它在父节点里的实际摆放；否则根放在原点。"""
    base = pf["animators"][0]["node"]
    ov = {}
    if clip is not None:
        rel = [p if base == "" else p[len(base) + 1:] for p in pf["nodes"] if p and (base == "" or p.startswith(base + "/"))]
        table = {zlib.crc32(p.encode("utf-8")) & 0xFFFFFFFF: p for p in rel}
        for c in clip.curves:
            p = table.get(c.path_hash)
            if p is None or c.type_id != animclip.TYPE_TRANSFORM:
                continue
            v = animclip.sample_curve(c, t)
            ov.setdefault(p, {})[c.kind] = v
    root = dict(pf["root"])
    if not keep_root:
        root["local"] = {"position": [0, 0, 0], "rotation": [0, 0, 0, 1], "scale": [1, 1, 1]}
    W = hc.world_matrices(root, ov, base)
    smr = pf["smrs"][0]
    md = smr["mesh"]
    skin = [hc.mat_mul(W[b], bp["bindpose"]) for b, bp in zip(smr["bones"], md["bones"])]
    verts = []
    for p, bi, bw in zip(md["positions"], md["bone_indices"], md["bone_weights"]):
        acc = [0.0, 0.0, 0.0]
        for i, w in zip(bi, bw):
            if w <= 0:
                continue
            q = hc.mat_apply(skin[i], p)
            acc = [acc[0] + w * q[0], acc[1] + w * q[1], acc[2] + w * q[2]]
        verts.append([-acc[0], -acc[2], acc[1]])        # Unity -> Blender：p_b = (-x, -z, y)（镜像，绕序要反）
    faces, cols = [], []
    uv = md["uv0"] or [(0.5, 0.5)] * len(verts)
    for sub in md["submeshes"]:
        for i in range(0, len(sub), 3):
            a, b, c = sub[i:i + 3]
            faces.append([a, c, b])
            cols.append(color_of(*uv[a]))
    zs = [v[2] for v in verts]
    return {"verts": verts, "faces": faces, "colors": cols, "zmin": min(zs), "zmax": max(zs)}


def tiles_sheet(jobs, work, sheet, out_png):
    from PIL import Image, ImageDraw
    tiles = [(j["label"], v, os.path.join(work, "%02d_%s.png" % (i, v))) for i, j in enumerate(jobs) if j["sheet"] == sheet
             for v in j.get("views", ("front", "side"))]
    if not tiles:
        return
    ims = [Image.open(p).convert("RGB") for _, _, p in tiles]
    tw, th = ims[0].size
    cols = 6 if len(tiles) > 6 else len(tiles)
    rows = (len(tiles) + cols - 1) // cols
    S = Image.new("RGB", (tw * cols, (th + 22) * rows), (255, 255, 255))
    d = ImageDraw.Draw(S)
    for k, ((label, view, _), im) in enumerate(zip(tiles, ims)):
        x, y = (k % cols) * tw, (k // cols) * (th + 22)
        S.paste(im, (x, y + 22))
        d.text((x + 6, y + 4), "%s  %s" % (label, view), fill=(0, 0, 0))
    S.save(out_png)
    print("联系表 ->", out_png)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("bundle")
    ap.add_argument("out")
    ap.add_argument("--tag", default="body")
    ap.add_argument("--name", default="pugilist")
    ap.add_argument("--blender", default="/Applications/Blender.app/Contents/MacOS/Blender")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    pf = hc.read_prefab(a.bundle, "%s_teammate" % a.name)
    clips = all_clips(a.bundle, a.name)
    color_of = palette_sampler(a.bundle, pf)
    work = os.path.join(a.out, "_work_%s" % a.tag)
    os.makedirs(work, exist_ok=True)
    jobs = []
    root_hash = zlib.crc32(b"All_Root") & 0xFFFFFFFF
    for sheet, items in (("stand", STAND), ("poses", POSES)):
        for label, role, key, t in items:
            clip = None
            if key is not None:
                cname = "%s_%s_%s" % (a.name, role, key)
                clip = clips.get(cname)
                if clip is None:
                    print("没有 clip %s，跳过" % cname)
                    continue
                if role == "show":      # 结算 clip 用 All_Root 把角色摆到结算场景里，套到队友骨架上预览时去掉这一条
                    clip = animclip.Clip(name=clip.name, curves=[c for c in clip.curves if c.path_hash != root_hash],
                                         start_time=clip.start_time, stop_time=clip.stop_time)
            m = pose_mesh(pf, clip, t, color_of)
            m.update(label=label, sheet=sheet)
            jobs.append(m)
            print("%-28s 高 %.3f..%.3f" % (label, m["zmin"], m["zmax"]))
    # 选人预制体：按它自己的根变换与默认 clip 摆放；站位数值也打印出来
    sel = hc.read_prefab(a.bundle, "%s_selecthome" % a.name)
    sclip = hc.default_clip(sel["animators"][0])
    for t in SELECT_TIMES:
        m = pose_mesh(sel, sclip, t, color_of, keep_root=True)
        feet, yaw = hc.prefab_stance(sel, t)
        m.update(label="selecthome t=%.1f" % t, sheet="select", views=("front", "side", "top"), marker=True)
        jobs.append(m)
        print("selecthome t=%.1f 根 %s %s，脚点 (%.3f, %.3f, %.3f)，头朝向 yaw %.1f°" % (
            t, sel["root"]["local"]["position"], sel["root"]["local"]["rotation"], feet[0], feet[1], feet[2], yaw))
    jpath = os.path.join(work, "poses.json")
    with open(jpath, "w") as f:
        json.dump({"poses": jobs}, f)
    log = os.path.join(work, "blender.log")
    with open(log, "w") as lf:
        r = subprocess.run([a.blender, "-b", "--factory-startup", "-P", os.path.join(HERE, "bl_render_body.py"), "--",
                            jpath, work], stdout=lf, stderr=subprocess.STDOUT)
    if r.returncode != 0:
        raise SystemExit("Blender 渲染失败，看 %s" % log)
    for sheet, fname in (("stand", "stand"), ("poses", "poses"), ("select", "selecthome")):
        tiles_sheet(jobs, work, sheet, os.path.join(a.out, "%s_%s.png" % (a.tag, fname)))


if __name__ == "__main__":
    main()
