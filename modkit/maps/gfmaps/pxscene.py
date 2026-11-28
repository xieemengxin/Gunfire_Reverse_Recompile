"""`.pxsc`（PhysX 场景碰撞数据）读写。

文件布局（小端，确认）：
    u32 ver_len(6 或 7) | SceneVersion(protobuf，ver_len 字节) | u32 body_len | Scene(protobuf)
    SceneVersion{proto_version=104, cook_version(100/140), export_version=104}
    （头一个 u32 其实是 SceneVersion 的字节长度——cook_version=140 需要 2 字节 varint 所以是 7，而不是“版本号”）
proto 定义见 ../proto/PxScene.proto（自 m1logic4.dll 内嵌描述符还原）。

Scene 内含：
  material_prefabs   材质（摩擦/弹性），hashid 为 int64（跨图相同）
  cmesh_prefabs      凸包：sdata = PhysX cooked 流 'NXS\\x01CVXM'
  tmesh_prefabs      三角网格：sdata = PhysX cooked 流 'NXS\\x01MESH'（RTree 中间层）
  areas              区域（"Area1"/"Area99"…），每个区域里分类放 球/胶囊/盒/凸包/三角网格 碰撞体
  eventbox_models    事件盒（触发体）
  tmesh_models       （样本里没出现过）

解析保序保字节：所有 protobuf 字段按原顺序保留，所以读→写逐字节相同。
cooked 流只在需要几何时才解码（decode_tmesh / decode_convex）。
"""
import struct
from . import pb

COLLIDER_FIELDS = {3: 'spheres', 4: 'capsules', 5: 'boxes', 6: 'convex_meshes', 7: 'triangle_meshes'}
TYPE_NAMES = {1: 'SPHERE', 2: 'CAPSULE', 3: 'BOX', 4: 'CONVEX_MESH', 5: 'TRIANGLE_MESH', 6: 'HEIGHT_FIELD'}
MODE_NAMES = {1: 'BLOCK', 2: 'AIRWALL', 3: 'IMPENETRABLE'}


def _v3(raw):
    if raw is None:
        return (0.0, 0.0, 0.0)
    f = pb.decode(raw)
    return tuple(pb.f32(pb.get(f, i, b'\0\0\0\0')) for i in (1, 2, 3))


def _v4(raw):
    if raw is None:
        return (0.0, 0.0, 0.0, 1.0)
    f = pb.decode(raw)
    return tuple(pb.f32(pb.get(f, i, b'\0\0\0\0')) for i in (1, 2, 3, 4))


def enc_v3(v):
    return pb.encode([(i + 1, 5, pb.pf32(x)) for i, x in enumerate(v)])


def enc_v4(v):
    return pb.encode([(i + 1, 5, pb.pf32(x)) for i, x in enumerate(v)])


class Collider:
    """通用碰撞体视图。kind: spheres/capsules/boxes/convex_meshes/triangle_meshes"""

    def __init__(self, kind, fields):
        self.kind = kind
        self.fields = fields
        g = lambda n, d=None: pb.get(fields, n, d)
        self.id = g(1)
        self.type = g(2)
        self.mode = g(3)
        if kind == 'spheres':
            self.radius = pb.f32(g(4)); self.position = _v3(g(5)); self.material = g(6)
        elif kind == 'capsules':
            self.radius = pb.f32(g(4)); self.half_height = pb.f32(g(5)); self.position = _v3(g(6))
            self.orientation = _v4(g(7)); self.material = g(8)
        elif kind == 'boxes':
            self.half_extents = _v3(g(4)); self.position = _v3(g(5)); self.orientation = _v4(g(6))
            self.material = g(7)
        else:  # 凸包 / 三角网格
            self.mesh = g(4); self.position = _v3(g(5)); self.scale = _v3(g(6))
            self.orientation = _v4(g(7)); self.material = g(8)

    def __repr__(self):
        return '<%s id=%s mode=%s %s>' % (self.kind, self.id, MODE_NAMES.get(self.mode), self.position)


class Area:
    def __init__(self, fields):
        self.fields = fields
        self.id = pb.get(fields, 1)
        n = pb.get(fields, 2)
        self.name = n.decode() if n is not None else None
        self.colliders = []
        for no, wt, v in fields:
            if no in COLLIDER_FIELDS:
                self.colliders.append(Collider(COLLIDER_FIELDS[no], pb.decode(v)))
        b = pb.get(fields, 9)
        if b:
            bf = pb.decode(b)
            self.bounds = (_v3(pb.get(bf, 1)), _v3(pb.get(bf, 2)))
        else:
            self.bounds = None


class PxScene:
    def __init__(self):
        self.version = []   # SceneVersion 字段
        self.fields = []    # Scene 字段（保序）

    @classmethod
    def from_bytes(cls, b):
        s = cls()
        vl = struct.unpack_from('<I', b, 0)[0]
        s.version = pb.decode(b[4:4 + vl])
        bl = struct.unpack_from('<I', b, 4 + vl)[0]
        if 8 + vl + bl != len(b):
            raise ValueError('body_len 与文件长度不符')
        s.fields = pb.decode(b[8 + vl:])
        return s

    @classmethod
    def load(cls, path):
        with open(path, 'rb') as f:
            return cls.from_bytes(f.read())

    def to_bytes(self):
        v = pb.encode(self.version)
        body = pb.encode(self.fields)
        return struct.pack('<I', len(v)) + v + struct.pack('<I', len(body)) + body

    def save(self, path):
        with open(path, 'wb') as f:
            f.write(self.to_bytes())

    # --- 视图 ---
    @property
    def proto_version(self): return pb.get(self.version, 1)
    @property
    def cook_version(self): return pb.get(self.version, 2)
    @property
    def export_version(self): return pb.get(self.version, 3)
    @property
    def scene_name(self):
        n = pb.get(self.fields, 2)
        return n.decode() if n is not None else None

    def _sub(self, no):
        return [pb.decode(v) for n, _, v in self.fields if n == no]

    @property
    def materials(self):
        out = {}
        for f in self._sub(3):
            m = pb.decode(pb.get(f, 3, b''))
            out[pb.get(f, 1)] = dict(hashid=pb.get(f, 2), dynamic_friction=pb.f32(pb.get(m, 1, b'\0\0\0\0')),
                                     static_friction=pb.f32(pb.get(m, 2, b'\0\0\0\0')),
                                     bounciness=pb.f32(pb.get(m, 3, b'\0\0\0\0')))
        return out

    @property
    def convex_prefabs(self):
        return {pb.get(f, 1): pb.get(f, 3) for f in self._sub(4)}

    @property
    def tmesh_prefabs(self):
        return {pb.get(f, 1): pb.get(f, 3) for f in self._sub(5)}

    @property
    def areas(self):
        return [Area(f) for f in self._sub(6)]

    @property
    def event_boxes(self):
        out = []
        for f in self._sub(7):
            out.append(dict(id=pb.get(f, 1), evttype=pb.get(f, 3), evtid=pb.get(f, 4),
                            half_extents=_v3(pb.get(f, 5)), position=_v3(pb.get(f, 6)),
                            orientation=_v4(pb.get(f, 7)), material=pb.get(f, 8)))
        return out


# ---------------------------------------------------------------- cooked 流解码
def decode_tmesh(sd):
    """PhysX 4.0 cooked 三角网格 → (verts, tris, info)。
    布局（样本验证）：'NXS\\x01' 'MESH' u32 version(15) u32 0 | u32 serialFlags | u32 nbV | u32 nbT |
    f32x3*nbV | 索引(8/16/32 位由 flags 决定：4=8bit 8=16bit 否则32bit) | [flags&1: u16 材质/三角] |
    [flags&2: u32 maxIdx + 重映射(<=0xff 用u8, <=0xffff 用u16, 否则u32)] | [flags&16 邻接] | 'RTRE' 中间层 ...
    """
    if sd[:8] != b'NXS\x01MESH':
        raise ValueError('不是 MESH cooked 流')
    ver, zero, flags, nv, nt = struct.unpack_from('<5I', sd, 8)
    o = 28
    verts = list(struct.iter_unpack('<3f', sd[o:o + 12 * nv])); o += 12 * nv
    isz = 1 if flags & 4 else 2 if flags & 8 else 4
    fmt = {1: 'B', 2: 'H', 4: 'I'}[isz]
    idx = struct.unpack_from('<%d%s' % (3 * nt, fmt), sd, o); o += isz * 3 * nt
    tris = [idx[i:i + 3] for i in range(0, len(idx), 3)]
    mats = None
    if flags & 1:
        mats = struct.unpack_from('<%dH' % nt, sd, o); o += 2 * nt
    remap = None
    if flags & 2:
        mx = struct.unpack_from('<I', sd, o)[0]; o += 4
        rs = 1 if mx <= 0xFF else 2 if mx <= 0xFFFF else 4
        remap = struct.unpack_from('<%d%s' % (nt, {1: 'B', 2: 'H', 4: 'I'}[rs]), sd, o); o += rs * nt
    return verts, tris, dict(version=ver, flags=flags, materials=mats, remap=remap, tail_offset=o,
                             midphase=bytes(sd[o:o + 4]))


def decode_convex(sd):
    """PhysX 4.0 cooked 凸包 → (verts, faces[list of vertex-index lists])。
    布局：'NXS\\x01CVXM' u32 13 u32 0 | 'ICE\\x01CLHL' u32 8 | 'ICE\\x01CVHL' u32 8 |
    u32 nbVerts u32 nbEdges u32 nbPolys u32 nbEdgeData(=2*nbEdges) |
    f32x3*nbVerts | HullPolygonData(20B: plane f32x4, vref8 u16, nbVerts u8, minIndex u8)*nbPolys | u8 顶点索引表 ...
    """
    if sd[:8] != b'NXS\x01CVXM':
        raise ValueError('不是 CVXM cooked 流')
    o = 40
    nv, ne, npoly, ned = struct.unpack_from('<4I', sd, o); o += 16
    verts = list(struct.iter_unpack('<3f', sd[o:o + 12 * nv])); o += 12 * nv
    polys = list(struct.iter_unpack('<4fHBB', sd[o:o + 20 * npoly])); o += 20 * npoly
    tot = sum(p[5] for p in polys)
    vd = sd[o:o + tot]
    faces = [list(vd[p[4]:p[4] + p[5]]) for p in polys]
    return verts, faces


def quat_rotate(q, v):
    x, y, z, w = q
    # v' = v + 2*w*(q×v) + 2*q×(q×v)
    cx = y * v[2] - z * v[1]; cy = z * v[0] - x * v[2]; cz = x * v[1] - y * v[0]
    dx = y * cz - z * cy; dy = z * cx - x * cz; dz = x * cy - y * cx
    return (v[0] + 2 * (w * cx + dx), v[1] + 2 * (w * cy + dy), v[2] + 2 * (w * cz + dz))


def to_obj(scene, path, kinds=('boxes', 'convex_meshes', 'triangle_meshes', 'spheres', 'capsules')):
    """把全部碰撞体按世界位姿导出成 OBJ（球/胶囊用包围盒近似）。每个碰撞体一个 object。"""
    tm = {k: decode_tmesh(v) for k, v in scene.tmesh_prefabs.items()}
    cm = {k: decode_convex(v) for k, v in scene.convex_prefabs.items()}
    L, base = [], 1
    BOXF = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    for a in scene.areas:
        for c in a.colliders:
            if c.kind not in kinds:
                continue
            if c.kind == 'boxes':
                h = c.half_extents
                vs = [(sx * h[0], sy * h[1], sz * h[2]) for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]
                # 顺序: index = sx*4+sy*2+sz (sx 最高位)
                vs = [(-h[0] if i & 4 == 0 else h[0], -h[1] if i & 2 == 0 else h[1], -h[2] if i & 1 == 0 else h[2]) for i in range(8)]
                faces = [list(f) for f in BOXF]
                sc = (1, 1, 1)
            elif c.kind == 'triangle_meshes':
                v, t, _ = tm[c.mesh]; vs = v; faces = [list(x) for x in t]; sc = c.scale
            elif c.kind == 'convex_meshes':
                vs, faces = cm[c.mesh]; sc = c.scale
            elif c.kind == 'spheres':
                r = c.radius; vs = [((i >> 2 & 1) * 2 * r - r, (i >> 1 & 1) * 2 * r - r, (i & 1) * 2 * r - r) for i in range(8)]
                faces = [list(f) for f in BOXF]; sc = (1, 1, 1)
            else:
                r, hh = c.radius, c.half_height
                vs = [((i >> 2 & 1) * 2 * (hh + r) - (hh + r), (i >> 1 & 1) * 2 * r - r, (i & 1) * 2 * r - r) for i in range(8)]
                faces = [list(f) for f in BOXF]; sc = (1, 1, 1)
            q = getattr(c, 'orientation', (0, 0, 0, 1))
            L.append('o %s_%s_%s_%s' % (a.name, c.kind, c.id, MODE_NAMES.get(c.mode)))
            for x, y, z in vs:
                p = quat_rotate(q, (x * sc[0], y * sc[1], z * sc[2]))
                L.append('v %.5f %.5f %.5f' % (p[0] + c.position[0], p[1] + c.position[1], p[2] + c.position[2]))
            for f in faces:
                L.append('f ' + ' '.join(str(base + i) for i in f))
            base += len(vs)
    with open(path, 'w') as f:
        f.write('\n'.join(L) + '\n')


if __name__ == '__main__':
    import sys
    s = PxScene.load(sys.argv[1])
    assert s.to_bytes() == open(sys.argv[1], 'rb').read()
    print('roundtrip OK', s.scene_name, s.proto_version, s.cook_version, s.export_version)
    for a in s.areas:
        import collections
        print(a.id, a.name, collections.Counter((c.kind, MODE_NAMES[c.mode]) for c in a.colliders))
    if len(sys.argv) > 2:
        to_obj(s, sys.argv[2])
