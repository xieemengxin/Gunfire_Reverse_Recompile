"""Blender（5.x，-b --factory-startup）：把 mixamo 的 Y Bot 改绑到 Biped 命名的骨架上，写成构建规格目录（bodyspec）。

做法（"模板的局部坐标系 + 自己的骨长"，modkit/dev/build/research_shell/body/NOTES.md §3.3，原型 scripts/bl_rebind.py）：
  1. 读模板（gfassets.herobody template 的 template.json，Unity 坐标）：骨架默认局部变换 = 绑定姿势。
  2. Y Bot 逐骨（父先子后）把"本骨 -> 子关节"的方向对齐模板对应两关节的连线；手另对齐侧向轴（食指根 -> 小指根
     对模板 Finger1 -> Finger3）。把这个姿势烘进网格。
  3. 新骨架：每根 Biped 骨的局部旋转 = 模板的，位置 = Y Bot 对应关节（摆好姿势之后）；没有对应关节的
     （All_Root、Footsteps、Prop、Twist、Nub）按模板局部偏移 × 骨盆高度比放。
  4. 顶点组按对应表改名并合并（没有对应的沿父链找），每顶点取前 4 个权重。
  5. 网格、权重换到 Unity 坐标写成 mesh.bin，骨架写 body.json（局部 TRS 原样，不走 FBX：FBX 往返会改骨的朝向）。
坐标：Unity -> Blender：p_b = M3·p_u，R_b = M3·R_u·M3ᵀ，M3 = [[-1,0,0],[0,0,-1],[0,1,0]]（镜像，三角形绕序要反）。

Y Bot 是第三方素材（mixamo），当不可信数据：由 build_body.sh 拷进单独的工作目录再读；产物不入库（见 README_body.md）。
用法：Blender -b --factory-startup -P bl_ybot_rebind.py -- <ybot.fbx> <template.json> <输出目录> [名字]
"""
import json
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Matrix

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bodyspec as bs  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:]
YBOT, TPL, OUT = argv[:3]
NAME = argv[3] if len(argv) > 3 else "pugilist"
M3 = np.array([[-1, 0, 0], [0, 0, -1], [0, 1, 0]], float)
COLORS = [(0.24, 0.25, 0.28), (0.98, 0.47, 0.08)]      # Alpha_Surface 深灰、Alpha_Joints 橙


def qmat(q):
    x, y, z, w = q
    n = math.sqrt(x * x + y * y + z * z + w * w) or 1
    x, y, z, w = x / n, y / n, z / n, w / n
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def mat4(R, t):
    M = Matrix.Identity(4)
    for i in range(3):
        for j in range(3):
            M[i][j] = float(R[i, j])
        M[i][3] = float(t[i])
    return M


def rot_between(a, b):
    a = a / np.linalg.norm(a)
    b = b / np.linalg.norm(b)
    v = np.cross(a, b)
    c = float(np.dot(a, b))
    if c < -0.999999:
        axis = np.cross(a, [1, 0, 0]) if abs(a[0]) < 0.9 else np.cross(a, [0, 1, 0])
        axis /= np.linalg.norm(axis)
        return 2 * np.outer(axis, axis) - np.eye(3)
    vx = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + vx + vx @ vx * (1 / (1 + c))


# ------------------------------------------------------------------ 模板（Unity 空间）
T = json.load(open(TPL, encoding="utf-8"))
nodes = T["skeleton"]
byname = {n["name"]: i for i, n in enumerate(nodes)}
Rw = [None] * len(nodes)
Pw = [None] * len(nodes)
for i, n in enumerate(nodes):
    R = qmat(n["rot"])
    p = np.asarray(n["pos"], float)
    if n["parent"] is None:
        Rw[i], Pw[i] = R, p
    else:
        Rw[i] = Rw[n["parent"]] @ R
        Pw[i] = Pw[n["parent"]] + Rw[n["parent"]] @ p
TP = {n["name"]: M3 @ Pw[i] for i, n in enumerate(nodes)}          # 模板关节位置（Blender）
has = byname.__contains__
three_seg = has("Bip001 L Finger02")


# ------------------------------------------------------------------ 对应表（mixamo -> Biped）
def side_map(s, S):
    m = {"mixamorig:%sShoulder" % s: "Bip001 %s Clavicle" % S, "mixamorig:%sArm" % s: "Bip001 %s UpperArm" % S,
         "mixamorig:%sForeArm" % s: "Bip001 %s Forearm" % S, "mixamorig:%sHand" % s: "Bip001 %s Hand" % S,
         "mixamorig:%sUpLeg" % s: "Bip001 %s Thigh" % S, "mixamorig:%sLeg" % s: "Bip001 %s Calf" % S,
         "mixamorig:%sFoot" % s: "Bip001 %s Foot" % S, "mixamorig:%sToeBase" % s: "Bip001 %s Toe0" % S,
         "mixamorig:%sToe_End" % s: "Bip001 %s Toe0" % S}
    for f, k in (("Thumb", "0"), ("Index", "1"), ("Middle", "2"), ("Ring", "3"), ("Pinky", "3")):
        m["mixamorig:%sHand%s1" % (s, f)] = "Bip001 %s Finger%s" % (S, k)
        if three_seg:
            m["mixamorig:%sHand%s2" % (s, f)] = "Bip001 %s Finger%s1" % (S, k)
            m["mixamorig:%sHand%s3" % (s, f)] = "Bip001 %s Finger%s2" % (S, k)
            m["mixamorig:%sHand%s4" % (s, f)] = "Bip001 %s Finger%s2" % (S, k)
        else:
            for j in (2, 3, 4):
                m["mixamorig:%sHand%s%d" % (s, f, j)] = "Bip001 %s Finger%s1" % (S, k)
    return m


WMAP = {"mixamorig:Hips": "Bip001 Pelvis", "mixamorig:Spine": "Bip001 Spine", "mixamorig:Spine1": "Bip001 Spine",
        "mixamorig:Spine2": "Bip001 Spine1", "mixamorig:Neck": "Bip001 Neck", "mixamorig:Head": "Bip001 Head",
        "mixamorig:HeadTop_End": "Bip001 Head"}
WMAP.update(side_map("Left", "L"))
WMAP.update(side_map("Right", "R"))

JMAP = {"Bip001": "mixamorig:Hips", "Bip001 Pelvis": "mixamorig:Hips", "Bip001 Spine": "mixamorig:Spine",
        "Bip001 Spine1": "mixamorig:Spine2", "Bip001 Neck": "mixamorig:Neck", "Bip001 Head": "mixamorig:Head",
        "Bip001 HeadNub": "mixamorig:HeadTop_End"}
AMAP = {"mixamorig:Spine": ("Bip001 Spine", "Bip001 Spine1"), "mixamorig:Spine1": ("Bip001 Spine", "Bip001 Spine1"),
        "mixamorig:Spine2": ("Bip001 Spine1", "Bip001 Neck"), "mixamorig:Neck": ("Bip001 Neck", "Bip001 Head"),
        "mixamorig:Head": ("Bip001 Head", "Bip001 HeadNub")}
CHILD = {"mixamorig:Spine": "mixamorig:Spine1", "mixamorig:Spine1": "mixamorig:Spine2", "mixamorig:Spine2": "mixamorig:Neck",
         "mixamorig:Neck": "mixamorig:Head", "mixamorig:Head": "mixamorig:HeadTop_End"}
for s, S in (("Left", "L"), ("Right", "R")):
    JMAP.update({"Bip001 %s Clavicle" % S: "mixamorig:%sShoulder" % s, "Bip001 %s UpperArm" % S: "mixamorig:%sArm" % s,
                 "Bip001 %s Forearm" % S: "mixamorig:%sForeArm" % s, "Bip001 %s Hand" % S: "mixamorig:%sHand" % s,
                 "Bip001 %s Thigh" % S: "mixamorig:%sUpLeg" % s, "Bip001 %s Calf" % S: "mixamorig:%sLeg" % s,
                 "Bip001 %s Foot" % S: "mixamorig:%sFoot" % s, "Bip001 %s Toe0" % S: "mixamorig:%sToeBase" % s,
                 "Bip001 %s Toe0Nub" % S: "mixamorig:%sToe_End" % s})
    AMAP.update({"mixamorig:%sShoulder" % s: ("Bip001 %s Clavicle" % S, "Bip001 %s UpperArm" % S),
                 "mixamorig:%sArm" % s: ("Bip001 %s UpperArm" % S, "Bip001 %s Forearm" % S),
                 "mixamorig:%sForeArm" % s: ("Bip001 %s Forearm" % S, "Bip001 %s Hand" % S),
                 "mixamorig:%sHand" % s: ("Bip001 %s Hand" % S, "Bip001 %s Finger2" % S),
                 "mixamorig:%sUpLeg" % s: ("Bip001 %s Thigh" % S, "Bip001 %s Calf" % S),
                 "mixamorig:%sLeg" % s: ("Bip001 %s Calf" % S, "Bip001 %s Foot" % S),
                 "mixamorig:%sFoot" % s: ("Bip001 %s Foot" % S, "Bip001 %s Toe0" % S),
                 "mixamorig:%sToeBase" % s: ("Bip001 %s Toe0" % S, "Bip001 %s Toe0Nub" % S)})
    CHILD.update({"mixamorig:%sShoulder" % s: "mixamorig:%sArm" % s, "mixamorig:%sArm" % s: "mixamorig:%sForeArm" % s,
                  "mixamorig:%sForeArm" % s: "mixamorig:%sHand" % s, "mixamorig:%sHand" % s: "mixamorig:%sHandMiddle1" % s,
                  "mixamorig:%sUpLeg" % s: "mixamorig:%sLeg" % s, "mixamorig:%sLeg" % s: "mixamorig:%sFoot" % s,
                  "mixamorig:%sFoot" % s: "mixamorig:%sToeBase" % s, "mixamorig:%sToeBase" % s: "mixamorig:%sToe_End" % s})
    for f, k in (("Thumb", "0"), ("Index", "1"), ("Middle", "2"), ("Ring", "3"), ("Pinky", "3")):
        AMAP["mixamorig:%sHand%s1" % (s, f)] = ("Bip001 %s Finger%s" % (S, k), "Bip001 %s Finger%s1" % (S, k))
        nxt = ("Bip001 %s Finger%s1" % (S, k), "Bip001 %s Finger%s2" % (S, k) if three_seg else "Bip001 %s Finger%sNub" % (S, k))
        AMAP["mixamorig:%sHand%s2" % (s, f)] = nxt
        AMAP["mixamorig:%sHand%s3" % (s, f)] = (("Bip001 %s Finger%s2" % (S, k), "Bip001 %s Finger%sNub" % (S, k))
                                               if three_seg else nxt)
        for j in (1, 2, 3):
            CHILD["mixamorig:%sHand%s%d" % (s, f, j)] = "mixamorig:%sHand%s%d" % (s, f, j + 1)
    for f, k in (("Thumb", "0"), ("Index", "1"), ("Middle", "2"), ("Ring", "3")):
        JMAP["Bip001 %s Finger%s" % (S, k)] = "mixamorig:%sHand%s1" % (s, f)
        JMAP["Bip001 %s Finger%s1" % (S, k)] = "mixamorig:%sHand%s2" % (s, f)
        if three_seg:
            JMAP["Bip001 %s Finger%s2" % (S, k)] = "mixamorig:%sHand%s3" % (s, f)
        JMAP["Bip001 %s Finger%sNub" % (S, k)] = "mixamorig:%sHand%s4" % (s, f)

# ------------------------------------------------------------------ 1. 导入 Y Bot，摆成模板绑定姿势
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.fbx(filepath=YBOT)
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
meshes = sorted([o for o in bpy.data.objects if o.type == "MESH"], key=lambda o: o.name)
for o in [arm] + meshes:
    bpy.ops.object.select_all(action="DESELECT")
    o.select_set(True)
    bpy.context.view_layer.objects.active = o
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
for a in list(bpy.data.actions):
    bpy.data.actions.remove(a)
arm.animation_data_clear()
bpy.context.view_layer.update()


def world_heads():
    return {pb.name: np.array(arm.matrix_world @ pb.head) for pb in arm.pose.bones}


for name in [b.name for b in arm.data.bones]:          # 父先于子
    if name not in AMAP:
        continue
    t0, t1 = AMAP[name]
    child = CHILD.get(name)
    if not (has(t0) and has(t1)) or child is None or child not in arm.pose.bones:
        continue
    pb = arm.pose.bones[name]
    H = world_heads()
    d_cur = H[child] - H[name]
    d_tgt = TP[t1] - TP[t0]
    Mw = np.array(arm.matrix_world @ pb.matrix)
    Ralign = rot_between(d_cur, d_tgt)
    Rn = Ralign @ Mw[:3, :3]
    if name.endswith("Hand"):
        s = name[len("mixamorig:"):-len("Hand")]
        S = "L" if s == "Left" else "R"
        side_cur = Ralign @ (H["mixamorig:%sHandPinky1" % s] - H["mixamorig:%sHandIndex1" % s])
        side_tgt = TP["Bip001 %s Finger3" % S] - TP["Bip001 %s Finger1" % S]
        ax = d_tgt / np.linalg.norm(d_tgt)
        a = side_cur - ax * np.dot(side_cur, ax)
        b = side_tgt - ax * np.dot(side_tgt, ax)
        if np.linalg.norm(a) > 1e-6 and np.linalg.norm(b) > 1e-6:
            Rn = rot_between(a, b) @ Rn
    pb.matrix = arm.matrix_world.inverted() @ mat4(Rn, Mw[:3, 3])
    bpy.context.view_layer.update()

posed = world_heads()
for o in meshes:                                         # 姿势烘进网格
    bpy.ops.object.select_all(action="DESELECT")
    o.select_set(True)
    bpy.context.view_layer.objects.active = o
    for m in o.modifiers:
        if m.type == "ARMATURE":
            bpy.ops.object.modifier_apply(modifier=m.name)
    o.parent = None

# ------------------------------------------------------------------ 2. 新骨架（Unity 局部 TRS）
heads = {}
for n in nodes:
    nm = n["name"]
    if nm in JMAP and JMAP[nm] in posed:
        heads[nm] = posed[JMAP[nm]]
k_body = float(posed["mixamorig:Hips"][2] / TP["Bip001 Pelvis"][2])
for i, n in enumerate(nodes):
    nm = n["name"]
    if nm in heads:
        continue
    if n["parent"] is None:
        heads[nm] = np.zeros(3)
        continue
    p = n["parent"]
    heads[nm] = heads[nodes[p]["name"]] + (M3 @ (Rw[p] @ np.asarray(n["pos"], float))) * k_body
bones = []
for i, n in enumerate(nodes):
    nm = n["name"]
    p = n["parent"]
    if p is None:
        lp = M3.T @ heads[nm]
    else:
        lp = Rw[p].T @ (M3.T @ (heads[nm] - heads[nodes[p]["name"]]))
    scale = [(-1.0 if v < 0 else 1.0) if abs(abs(v) - 1) < 1e-4 else float(v) for v in n["scale"]]
    bones.append({"name": nm, "parent": -1 if p is None else p, "pos": [round(float(v), 6) for v in lp],
                  "rot": [float(v) for v in n["rot"]], "scale": scale})
W = bs.world_transforms(bones)
err = max(float(np.linalg.norm(np.array(W[i][0]) - M3.T @ heads[n["name"]])) for i, n in enumerate(nodes))
if err > 1e-4:
    raise SystemExit("骨架换算误差 %.6f" % err)
pelvis = W[byname["Bip001"]][0][1]

# ------------------------------------------------------------------ 3. 权重改名 / 合并 + 4. 写规格
mesh_bones = [b["name"] for b in bones if b["name"] != "All_Root"]
bidx = {n: i for i, n in enumerate(mesh_bones)}
ydata = {b.name: b for b in arm.data.bones}


def target(src):
    dst = WMAP.get(src)
    b = ydata.get(src)
    while dst is None and b is not None:
        b = b.parent
        dst = WMAP.get(b.name) if b is not None else None
    return dst or "Bip001 Pelvis"


_, _, _, uvs = bs.palette_texture(COLORS)
mb = bs.MeshBuilder()
used = set()
for ci, o in enumerate(meshes):
    me = o.data
    me.calc_loop_triangles()
    groups = {g.index: g.name for g in o.vertex_groups}
    color = 1 if "Joint" in o.name else 0
    base = mb.vertex_count
    for v in me.vertices:
        acc = {}
        for g in v.groups:
            if g.weight <= 0:
                continue
            d = target(groups[g.group])
            acc[d] = acc.get(d, 0.0) + g.weight
        used.update(acc)
        p = M3.T @ np.array(o.matrix_world @ v.co)
        nrm = M3.T @ np.array((o.matrix_world.to_3x3() @ v.normal).normalized())
        mb.vertex(list(p), list(nrm), uvs[color], [(bidx[k], w) for k, w in acc.items()] or [(bidx["Bip001 Pelvis"], 1.0)])
    for t in me.loop_triangles:
        a, b, c = t.vertices
        mb.tri(base + a, base + c, base + b)        # 镜像换系，绕序反过来
tex = NAME + "_body_ybot.png"
w, h, rgba, _ = bs.palette_texture(COLORS)
body = {"format": 1, "name": NAME, "variant": "ybot", "template": T["model"], "pelvis_height": pelvis, "k": k_body,
        "bones": bones, "mesh": {"name": NAME + "_body", "bones": mesh_bones, "rootBone": "Bip001"},
        "materials": [{"name": NAME + "_body", "texture": tex}], "weights_used": sorted(used)}
path = bs.write_spec(OUT, body, mb, {tex: (w, h, rgba)})
ys = [p[1] for p in mb.pos]
print("ybot: %d 骨, %d 顶点, %d 三角形, 用到 %d 根骨, 骨盆高 %.3f (k=%.3f), 网格高 %.3f..%.3f -> %s"
      % (len(bones), mb.vertex_count, len(mb.idx) // 3, len(used), pelvis, k_body, min(ys), max(ys), path))
