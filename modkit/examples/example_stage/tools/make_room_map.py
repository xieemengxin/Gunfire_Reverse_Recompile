"""生成示例地图 maps/room 的源文件：map.json 与网格 meshes/ramp_platform.obj。
用法：python3 modkit/examples/example_stage/tools/make_room_map.py
房间 28.8m x 28.8m（4x4 个导航瓦片）+ 三个掩体盒子 + 一个"斜坡 + 高台"网格（东南角：坡从 x=15 的地面爬到 x=21 的 2m 高台，台面 x 21..28.2、z 1..5）。
导航用烘焙（nav.mode = "bake"，调用游戏自带的 RecastTool64.dll）；pxsc 里的三角网格由 PhysX 4.0 cooking 得到。
这两步需要外部工具，所以逻辑层文件做成"预构建"入库（map.json 的 prebuilt），重新生成用 tools/make_prebuilt.py。
map.json 本身就是源文件，可以直接手改。
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..", "..", "maps")))
from gfmaps import meshio  # noqa: E402
from gfmaps.build_map import room  # noqa: E402


def solid(verts, quads):
    """verts + 四边形面（外法线按右手 / 逆时针给），拆成三角形；绕序按 Unity 约定（Unity 里 cross(b-a, c-a) 为外法线）。"""
    tris = []
    for q in quads:
        tris.append((q[0], q[1], q[2]))
        tris.append((q[0], q[2], q[3]))
    return verts, tris


def ramp_platform():
    # 局部坐标 = 世界坐标。底面 y=0（贴着地面），坡 + 台面是一个整体的凸多面体棱柱（轮廓：x-y 平面上的五边形，沿 z 拉伸）
    z0, z1 = 1.0, 5.0
    prof = [(15.0, 0.0), (28.2, 0.0), (28.2, 2.0), (21.0, 2.0)]      # 逆时针（从 +z 看）：坡脚、台底东、台顶东、台顶西（坡顶）
    v = [(x, y, z0) for x, y in prof] + [(x, y, z1) for x, y in prof]
    n = len(prof)
    tris = []
    # 两个端面（z0 面法线 -z，z1 面法线 +z）；按"cross(b-a,c-a) 朝外"校正
    def add(a, b, c, out):
        A, B, C = v[a], v[b], v[c]
        ab = (B[0] - A[0], B[1] - A[1], B[2] - A[2]); ac = (C[0] - A[0], C[1] - A[1], C[2] - A[2])
        cr = (ab[1] * ac[2] - ab[2] * ac[1], ab[2] * ac[0] - ab[0] * ac[2], ab[0] * ac[1] - ab[1] * ac[0])
        tris.append((a, b, c) if sum(cr[i] * out[i] for i in range(3)) > 0 else (a, c, b))
    for k in range(1, n - 1):
        add(0, k, k + 1, (0, 0, -1))
        add(n, n + k, n + k + 1, (0, 0, 1))
    for i in range(n):
        j = (i + 1) % n
        (x0, y0), (x1, y1) = prof[i], prof[j]
        out = (y1 - y0, -(x1 - x0), 0)          # 逆时针轮廓的外法线（x-y 平面）
        add(i, j, n + j, out)
        add(i, n + j, n + i, out)
    return v, tris


boxes = room([0, 0, 28.8, 28.8], y=0.0, wall_height=4.0, wall_thickness=1.0, area=1, name="room")
boxes += [
    {"name": "cover_a", "kind": "cover", "area": 1, "center": [10.0, 1.0, 14.4], "size": [4.0, 2.0, 4.0]},
    {"name": "cover_b", "kind": "cover", "area": 1, "center": [18.0, 1.0, 9.0], "size": [3.0, 2.0, 6.0]},
    {"name": "cover_c", "kind": "cover", "area": 1, "center": [20.0, 1.0, 21.0], "size": [6.0, 2.0, 2.0], "rotation": [0, 90, 0]},
]
desc = {
    "format": 1,
    "name": {"SimpleCN": "试炼房间", "English": "Trial Room"},
    "like": 1230111,                       # 客户端各表（后处理、小地图、背景音……）克隆这张原版地图的行
    "areas": [1, 99],
    "nav": {"mode": "bake", "areas": {"99": [0, -1, 0, 28.8, 5, 28.8]}},
    "prebuilt": "logic",                   # 预构建的 pxsc + 导航所在目录（make_prebuilt.py 生成）
    "boxes": boxes,
    "meshes": [{"name": "ramp_platform", "file": "meshes/ramp_platform.obj", "area": 1, "kind": "cover"}],
    "scene": {},                           # 空 = 用默认的光照与雾（取自原版小场景）；可写 colors / light_color / fog_color 等，见 docs/map_format.md
}
out = os.path.join(HERE, "..", "maps", "room")
os.makedirs(os.path.join(out, "meshes"), exist_ok=True)
v, t = ramp_platform()
meshio.write_obj(os.path.join(out, "meshes", "ramp_platform.obj"), v, t, "ramp_platform")
with open(os.path.join(out, "map.json"), "w", encoding="utf-8") as f:
    json.dump(desc, f, ensure_ascii=False, indent=2)
    f.write("\n")
print("wrote", os.path.normpath(out))
