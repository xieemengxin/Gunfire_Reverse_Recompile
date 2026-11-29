"""寺庙院落的布局数据（Unity 世界坐标，米，y 向上；地图 60 x 80，原点在西南角，+z 向北）。
build_scene.py 读这张表生成：视觉网格（.gfvm）、碰撞（boxes / meshes）、map.json。改这里再重跑 build_scene.py 即可迭代。

分区（从南到北）：
  入口广场 z 0..14（出生点在 (30, 3)，山门 gate 在 z≈10，门洞 3.3m）
  壕沟 z 14..28.75（深 2.74m，东西贯通到围墙；只有中间一座拱桥，桥面 3.3m 宽、拱高 1.26m）
  中庭 z 28.75..56（中间大佛塔 + 小塔 / 缸 / 碑 / 货箱作掩体；两侧各一座偏殿 = 绕行的环）
  大殿台基 z 56..80、高 3.5m：正面台阶（x 25..35，7m 进深、26.6 度）、两侧各一条坡道（x 0..4.6 / 55.4..60，z 41..56，13 度，窄道）
  大殿在台基北端，门朝南。
"""
W, D = 60.0, 80.0                # 地图范围
PY = 3.5                         # 台基高度
DITCH = (14.0, 28.75)            # 壕沟 z 范围
DITCH_BED = -2.743               # 壕沟底（= 拱桥模型的底面，桥面两端与地面齐平）
STAIR_X = (25.0, 35.0)
LANE_W = 4.6                     # 坡道宽（含到围墙内侧）
LANE_Z = (41.0, 56.0)
BRIDGE_X = 30.0
STONE = 'T_Podium_04_DCZ'        # 石砖地面
BRICK = 'T_Podium_02_c01_DCZ'    # 砖墙面
WOOD = 'T_Platform_Ground_c01_DCZ'

# 模型缺省碰撞（贴合渲染网格，gfmaps.fitcol；局部坐标、未缩放，按摆放的缩放 / 旋转变换）：
#   ('fitbox', parts)  建筑：每部分 dict(y=(下, 上), step, cell, fill)；地面层 = 人身体够得到的高度（只有墙 / 柱，门洞与柱间是空的），
#                       中段 = 檐 / 墙上部（高于人头顶），屋顶 = 粗格子整块填实
#   ('fitprism', dict(step, cell, fill, max_verts))  实心摆件：每层每个连通块的凸包棱柱，合成一个三角网格（每个模型一个 OBJ，实例共用）
#   'box'（整体盒，只给本来就是长方体的件）、None（不碰）
def _bld(ground_top, roof_y, mid=True):
    parts = [dict(y=(0.5, ground_top), cell=0.25)]
    if roof_y > ground_top:
        parts.append(dict(y=(ground_top, roof_y), cell=0.25))
    parts.append(dict(y=(roof_y, None), step=2.5, cell=0.5, fill=True))
    return ('fitbox', parts)


COLLIDERS = {
    'hall': _bld(3.0, 4.4), 'sidehall': _bld(3.8, 3.9), 'gate': _bld(2.5, 3.4),
    'stupa_big': ('fitprism', dict(step=0.5, cell=0.25, max_verts=12)), 'stupa_tall': ('fitprism', dict(step=0.5, cell=0.15)),
    'stupa3': ('fitprism', dict(step=0.5, cell=0.15)), 'stupa3b': ('fitprism', dict(step=0.5, cell=0.15)),
    'stupa4': ('fitprism', dict(step=0.5, cell=0.15)), 'stupa4b': ('fitprism', dict(step=0.5, cell=0.15)),
    'lion': ('fitprism', dict(step=0.4, cell=0.1)), 'lantern': ('fitprism', dict(step=0.4, cell=0.1)),
    'sutra_pillar': ('fitprism', dict(step=0.5, cell=0.12)), 'vat': ('fitprism', dict(step=0.3, cell=0.15)),
    'censer': ('fitprism', dict(step=0.2, cell=0.08)), 'bell': ('fitprism', dict(step=0.5, cell=0.12, fill=False)),
    'drum': ('fitprism', dict(step=0.5, cell=0.15)), 'incense_table': ('fitprism', dict(step=0.2, cell=0.1, fill=False)),
    'buddha': ('fitprism', dict(step=0.4, cell=0.15, max_verts=12)), 'buddha_mile': ('fitprism', dict(step=0.4, cell=0.12)),
    'buddha_lusena': ('fitprism', dict(step=0.4, cell=0.15, max_verts=12)), 'venerable': ('fitprism', dict(step=0.6, cell=0.15)),
    'tomb_a': ('fitprism', dict(step=0.4, cell=0.08)), 'tomb_b': ('fitprism', dict(step=0.4, cell=0.08)), 'crate': 'box',
    'stage': ('fitprism', dict(step=0.3, cell=0.15)), 'pillar': ('fitprism', dict(step=0.5, cell=0.1)),
}

# 旧做法（整体盒 / 按高度切片的叠盒），只给 col_report.py 做前后对比
OLD_COLLIDERS = {
    'hall': 'box', 'sidehall': 'box', 'gate': ('clusters', 3.5, 1.2),
    'stupa_big': ('slices', 4), 'stupa_tall': ('slices', 3), 'stupa3': ('slices', 3), 'stupa3b': ('slices', 2),
    'stupa4': ('slices', 3), 'stupa4b': ('slices', 2),
    'lion': 'box', 'lantern': ('slices', 2), 'sutra_pillar': ('slices', 2), 'vat': 'box', 'censer': 'box', 'bell': 'box',
    'drum': 'box', 'incense_table': 'box', 'buddha': ('slices', 3), 'buddha_mile': ('slices', 3), 'buddha_lusena': ('slices', 3),
    'venerable': ('slices', 2), 'tomb_a': 'box', 'tomb_b': 'box', 'crate': 'box', 'stage': 'box', 'pillar': 'box',
}


def mirror_x(x):
    return W - x


items = []


def add(**kw):
    items.append(kw)


def sym(**kw):
    """左右对称地各加一份（at/from/to 的 x 取 W - x，yaw 取 -yaw）。"""
    add(**kw)
    m = dict(kw)
    for k in ('at',):
        if k in m:
            a = list(m[k]); a[0] = W - a[0]; m[k] = a
    if 'rect' in m:
        r = m['rect']; m['rect'] = [W - r[2], r[1], W - r[0], r[3]]
    if 'yaw' in m:
        m['yaw'] = -m['yaw']
    if 'name' in m:
        m['name'] = m['name'] + '_e'
        kw['name'] = kw['name'] + '_w'
        items[-1]['name'] = kw['name']
    add(**m)


# ---------------------------------------------------------------------------------------------- 地面与基础
add(t='ground', name='plaza', rect=[0, 0, W, DITCH[0]], y=0.0, tex=STONE, tile=4.0)
add(t='ground', name='court', rect=[0, DITCH[1], W, LANE_Z[1]], y=0.0, tex=STONE, tile=4.0, front_wall=False)
add(t='platform', name='platform', rect=[0, LANE_Z[1], W, D], y=PY, tex=WOOD, face_tex=BRICK,
    faces=[[LANE_W, STAIR_X[0]], [STAIR_X[1], W - LANE_W]])
add(t='ditch', name='ditch', z=DITCH, bed=DITCH_BED, water=-1.9, tex=BRICK)

# ---------------------------------------------------------------------------------------------- 围墙（四周）
add(t='run', name='wall_s', m='wall_red_win', frm=[0, -0.25], to=[W, -0.25], y=0.0, step=5.0, face=(0, 1), col=('wall', 6.0, 1.0), col_in=0.25)
add(t='run', name='wall_n', m='wall_red_win', frm=[0, D + 0.25], to=[W, D + 0.25], y=0.0, step=5.0, face=(0, -1), col=('wall', 6.0, 1.0), col_in=0.25)
add(t='run', name='wall_w', m='wall_red', frm=[-0.25, 0], to=[-0.25, D], y=0.0, step=5.0, face=(1, 0), col=('wall', 6.0, 1.0), col_in=0.25)
add(t='run', name='wall_e', m='wall_red', frm=[W + 0.25, 0], to=[W + 0.25, D], y=0.0, step=5.0, face=(-1, 0), col=('wall', 6.0, 1.0), col_in=0.25)
add(t='airwalls_outer', height=30.0)

# ---------------------------------------------------------------------------------------------- 入口广场
add(t='place', name='gate', m='gate', at=[30, 0, 10.0], yaw=0)
sym(t='place', name='lion', m='lion', at=[25.0, 0, 12.2], yaw=0)
sym(t='place', name='lantern_a', m='lantern', at=[20.0, 0, 4.0])
sym(t='place', name='lantern_b', m='lantern', at=[20.0, 0, 11.0])
sym(t='place', name='vat_p', m='vat', at=[9.0, 0, 8.0])
sym(t='place', name='tomb_p', m='tomb_a', at=[14.5, 0, 6.5], yaw=15)
sym(t='place', name='crate_p1', m='crate', at=[6.5, 0, 3.5], yaw=20)
sym(t='place', name='crate_p2', m='crate', at=[7.9, 0, 3.4], yaw=-8)
sym(t='place', name='crate_p3', m='crate', at=[7.1, 0.81, 3.5], yaw=40)
sym(t='place', name='drum_p', m='drum', at=[14.0, 0, 11.0], yaw=90)
add(t='place', name='stage_p', m='stage', at=[40.5, 0, 4.0], yaw=0, scale=[0.7, 1.0, 0.7])

# ---------------------------------------------------------------------------------------------- 桥与壕沟（栏杆、空气墙）
add(t='bridge', name='bridge', m='bridge', x=BRIDGE_X, z=(DITCH[0] + DITCH[1]) / 2)
add(t='run', name='rail_ditch_s1', m='rail_b', frm=[0.3, DITCH[0] + 0.2], to=[28.0, DITCH[0] + 0.2], y=0.0, step=2.0, face=(0, 1), col=('wall', 1.07, 0.3))
add(t='run', name='rail_ditch_s2', m='rail_b', frm=[32.0, DITCH[0] + 0.2], to=[59.7, DITCH[0] + 0.2], y=0.0, step=2.0, face=(0, 1), col=('wall', 1.07, 0.3))
add(t='run', name='rail_ditch_n1', m='rail_b', frm=[0.3, DITCH[1] - 0.2], to=[28.0, DITCH[1] - 0.2], y=0.0, step=2.0, face=(0, -1), col=('wall', 1.07, 0.3))
add(t='run', name='rail_ditch_n2', m='rail_b', frm=[32.0, DITCH[1] - 0.2], to=[59.7, DITCH[1] - 0.2], y=0.0, step=2.0, face=(0, -1), col=('wall', 1.07, 0.3))

# ---------------------------------------------------------------------------------------------- 中庭
add(t='place', name='stupa_big', m='stupa_big', at=[30, 0, 40.0], yaw=0)
sym(t='place', name='stupa_tall', m='stupa_tall', at=[21.5, 0, 46.5])
add(t='place', name='censer', m='censer', at=[30, 0, 32.0], scale=2.6)
sym(t='place', name='vat_c1', m='vat', at=[20.5, 0, 34.0], yaw=30)
sym(t='place', name='vat_c2', m='vat', at=[23.0, 0, 52.0], yaw=70)
sym(t='place', name='lantern_c1', m='lantern', at=[26.0, 0, 31.5])
sym(t='place', name='lantern_c2', m='lantern', at=[18.5, 0, 52.5])
sym(t='place', name='tomb_c1', m='tomb_a', at=[17.5, 0, 42.0], yaw=-20)
sym(t='place', name='tomb_c2', m='tomb_b', at=[19.0, 0, 38.5], yaw=25)
sym(t='place', name='crate_c1', m='crate', at=[27.0, 0, 51.0], yaw=10)
sym(t='place', name='crate_c2', m='crate', at=[28.4, 0, 51.2], yaw=-5)
sym(t='place', name='stupa3_c', m='stupa3', at=[18.0, 0, 47.5])
sym(t='place', name='bell_c', m='bell', at=[22.0, 0, 31.0], yaw=0)

# 偏殿（每侧一座，可绕行一圈）
sym(t='place', name='sidehall', m='sidehall', at=[10.5, 0, 36.2], yaw=0, scale=[0.55, 0.75, 0.55])
sym(t='place', name='stupa4_y', m='stupa4', at=[11.0, 0, 46.0])
sym(t='place', name='vat_y', m='vat', at=[9.5, 0, 52.0], yaw=10)
sym(t='place', name='sutra_y', m='sutra_pillar', at=[13.5, 0, 42.5])

# 台阶（中庭 -> 台基）：z 49..56 升 3.5m，台阶两侧石栏
add(t='stairs', name='stairs_front', rect=[STAIR_X[0], 49.0, STAIR_X[1], LANE_Z[1]], y0=0.0, y1=PY, dir='+z', steps=14, tex=STONE)
add(t='run', name='rail_stair_w', m='rail_b', frm=[STAIR_X[0] - 0.2, 49.0], to=[STAIR_X[0] - 0.2, 53.0], y=0.0, step=2.0, face=(-1, 0), col=('wall', 1.07, 0.3))
add(t='run', name='rail_stair_e', m='rail_b', frm=[STAIR_X[1] + 0.2, 49.0], to=[STAIR_X[1] + 0.2, 53.0], y=0.0, step=2.0, face=(1, 0), col=('wall', 1.07, 0.3))

# 侧面坡道（窄道）：从 z=41 升到台基
add(t='lane', name='lane_w', x0=0.0, x1=LANE_W, wall_x=LANE_W, wall_dir=1, z0=LANE_Z[0], z1=LANE_Z[1], y1=PY, tex=STONE)
add(t='lane', name='lane_e', x0=W - LANE_W, x1=W, wall_x=W - LANE_W, wall_dir=-1, z0=LANE_Z[0], z1=LANE_Z[1], y1=PY, tex=STONE)

# ---------------------------------------------------------------------------------------------- 台基（y = PY）
add(t='place', name='hall', m='hall', at=[30, PY, 71.4], yaw=180, scale=[1.0, 0.9, 0.8])
sym(t='place', name='venerable', m='venerable', at=[23.2, PY, 58.0])
sym(t='place', name='buddha_mile', m='buddha_mile', at=[13.0, PY, 66.0], yaw=170)
sym(t='place', name='buddha', m='buddha', at=[10.0, PY, 74.5], yaw=180, scale=0.8)
sym(t='place', name='incense', m='incense_table', at=[26.0, PY, 62.0])
sym(t='place', name='vat_h', m='vat', at=[17.0, PY, 60.5], yaw=45)
sym(t='place', name='stupa4_h', m='stupa4b', at=[39.0, PY, 59.5])
sym(t='place', name='lantern_h', m='lantern', at=[14.0, PY, 63.0])
sym(t='place', name='bell_h', m='bell', at=[6.5, PY, 60.0], yaw=90)
sym(t='place', name='crate_h1', m='crate', at=[18.0, PY, 72.0], yaw=15)
sym(t='place', name='crate_h2', m='crate', at=[19.4, PY, 72.2], yaw=-10)
sym(t='place', name='sutra_h', m='sutra_pillar', at=[8.0, PY, 67.0])
sym(t='place', name='lusena', m='buddha_lusena', at=[8.5, PY, 77.0], yaw=180, scale=0.9)
# 台基前沿石栏（台阶口与坡道口留空）
add(t='run', name='rail_plat_w', m='rail_b', frm=[LANE_W + 0.3, LANE_Z[1] + 0.25], to=[STAIR_X[0] - 0.1, LANE_Z[1] + 0.25], y=PY, step=2.0, face=(0, -1), col=('wall', 1.07, 0.3))
add(t='run', name='rail_plat_e', m='rail_b', frm=[STAIR_X[1] + 0.1, LANE_Z[1] + 0.25], to=[W - LANE_W - 0.3, LANE_Z[1] + 0.25], y=PY, step=2.0, face=(0, -1), col=('wall', 1.07, 0.3))

# ---------------------------------------------------------------------------------------------- 玩家出生点 / 刷怪区信息（供 make_level 与校验使用；不影响地图）
# 自检用的探测点：必须在导航主连通块上（出生点可达）
PROBES = {'hall_center': [30.0, PY, 72.5], 'hall_door': [30.0, PY, 67.6], 'gate_doorway': [30.0, 0.0, 10.0],
          'sidehall_w_inside': [10.5, 0.0, 36.2], 'sidehall_e_inside': [49.5, 0.0, 36.2], 'bridge_mid': [30.0, 1.2, 21.4]}
SPAWNS = [[28.5, 0.0, 3.0], [31.5, 0.0, 3.0], [28.5, 0.0, 5.2], [31.5, 0.0, 5.2]]
