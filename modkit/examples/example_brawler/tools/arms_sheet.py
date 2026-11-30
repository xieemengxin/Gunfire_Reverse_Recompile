"""拳师技能手动作的联系表：第一人称机位（相机在原点朝 +z、竖直 FOV 45、近裁面 0.1、16:9）每个状态渲染若干帧拼图。

两种来源：
  python3 arms_sheet.py design <skeleton.json> <poses.json> <输出目录> [--tex 贴图.png]
      直接用 arms_anim / arms_mesh 的设计数据（不经 Blender / Unity，改参数时快速看）
  python3 arms_sheet.py bundle <pugilist_arms.bundle> <输出目录> [--prefab pugilist_hand]
      从打好的资源包读预制体、网格、clip、贴图（UnityPy），按 clip 做 FK + 蒙皮，并按 clip 里的 m_Enabled 曲线决定显示哪块网格
输出 sheet_<n>.png（每张 4 个状态，每个状态一行 6 帧；帧上标状态名与时刻）。
"""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "../../..", "assets")))
from gfassets import fpp_raster as RD  # noqa: E402

FRAMES = 6
W, H = 320, 180
PER_SHEET = 4
CELL_COLORS = {"armor": (0.2, 0.22, 0.25), "armor_mid": (0.4, 0.42, 0.45), "glow": (1, 0.5, 0.1), "glove": (0.12, 0.1, 0.09),
               "cloth": (0.15, 0.18, 0.28), "rubber": (0.08,) * 3, "bore": (0.02,) * 3, "bolt": (0.6, 0.5, 0.3),
               "plate": (0.3, 0.32, 0.35), "glow_dim": (0.6, 0.3, 0.1)}


def frame_times(length, n=FRAMES):
    return [length * i / (n - 1) for i in range(n)] if length > 0 else [0.0] * n


def sheet(rows, out_dir):
    """rows: [(状态名, [(t, img)])] -> 若干张 sheet png。"""
    from PIL import Image

    os.makedirs(out_dir, exist_ok=True)
    files = []
    for k in range(0, len(rows), PER_SHEET):
        chunk = rows[k:k + PER_SHEET]
        canvas = np.zeros((H * len(chunk), W * FRAMES, 3), np.uint8)
        for r, (name, frames) in enumerate(chunk):
            for c, (t, img) in enumerate(frames):
                img = RD.label(img, "%s  t=%.3f" % (name, t))
                canvas[r * H:(r + 1) * H, c * W:(c + 1) * W] = img
            canvas[r * H, :] = 90
        for c in range(1, FRAMES):
            canvas[:, c * W] = 90
        p = os.path.join(out_dir, "sheet_%d.png" % (k // PER_SHEET + 1))
        Image.fromarray(canvas).save(p)
        files.append(p)
    return files


def triangles(faces, uvs, V):
    T, U = [], []
    for f, uv in zip(faces, uvs):
        for i in range(1, len(f) - 1):
            T.append([V[f[0]], V[f[i]], V[f[i + 1]]])
            U.append([uv[0], uv[i], uv[i + 1]])
    return np.array(T), np.array(U)


# ---------------------------------------------------------------- 设计数据
def design_rows(skel_path, poses_path, tex_path=None):
    import arms_anim as A
    import arms_mesh as M
    import arms_rig as R

    sk = R.Skeleton.load(skel_path, poses_path)
    meshes = M.build_meshes(sk)
    tex = load_tex(tex_path)
    poser = R.Poser(sk, "ready")
    rows = []
    for st in A.STATES:
        en = A.renderers_for(st)
        frames = []
        for t in frame_times(st["length"]):
            if st.get("hidden"):
                Wm = sk.world(sk.poses["hide"])
            else:
                _, Wm, _ = poser.pose(A.targets_at(st, t), A.curls_for(st))
            fr = RD.Frame(W, H)
            for m in meshes:
                if en.get(m["name"], 1) == 0:
                    continue
                V = M.skin(sk, m, Wm)
                if tex is not None:
                    tri, uv = triangles(m["faces"], m["uvs"], V)
                    fr.draw(tri, uv, tex)
                else:
                    for f, c in zip(m["faces"], m["cells"]):
                        tri, _ = triangles([f], [[(0, 0)] * len(f)], V)
                        fr.draw(tri, color=CELL_COLORS[c])
            frames.append((t, fr.image()))
        rows.append((st["name"], frames))
    return rows


def load_tex(path):
    if not path:
        return None
    from PIL import Image

    return np.asarray(Image.open(path).convert("RGB"), np.float32) / 255.0


# ---------------------------------------------------------------- 资源包
def bundle_rows(bundle_path, prefab="pugilist_hand"):
    import handbundle as HB

    hb = HB.HandBundle(bundle_path, prefab)
    tex = hb.texture()
    rows = []
    for state, clip in hb.state_clips():
        frames = []
        for t in frame_times(clip.length):
            Wm, enabled = hb.pose(clip, t)
            fr = RD.Frame(W, H)
            for smr in hb.smrs:
                if not enabled.get(smr["path"], smr["enabled"]):
                    continue
                V = hb.skin(smr, Wm)
                tri = V[smr["tris"]]
                uv = smr["uv"][smr["tris"]] if smr["uv"] is not None else None
                fr.draw(tri, uv, tex)
            frames.append((t, fr.image()))
        rows.append((state, frames))
    return rows


def main(argv):
    if not argv or argv[0] not in ("design", "bundle"):
        print(__doc__)
        return 2
    tex = None
    if "--tex" in argv:
        i = argv.index("--tex")
        tex = argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
    prefab = "pugilist_hand"
    if "--prefab" in argv:
        i = argv.index("--prefab")
        prefab = argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
    if argv[0] == "design":
        rows = design_rows(argv[1], argv[2], tex)
        out = argv[3]
    else:
        sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "assets"))
        rows = bundle_rows(argv[1], prefab)
        out = argv[2]
    for p in sheet(rows, out):
        print(p)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
