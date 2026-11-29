"""网格文件读取（OBJ）。

约定（Blender / Maya 等右手系、Y 向上的 OBJ 导出）：文件里的 (x, y, z) 对应 Unity 局部坐标 (-x, y, z)，三角形绕序随之反向
——与 Unity 自己导入 OBJ 的结果一致（Unity 的 OBJ 导入器也取反 X）。Python 侧（碰撞 / 烘焙）与 Unity 工具（GFModMapGen）都按这一约定读，
所以两边的几何一致。从 Unity 场景导出（GFModMapExport）时写出的 OBJ 已按此约定取反，往返不变。
支持 v / f（任意多边形按扇形拆成三角形，负索引与 v/vt/vn 写法）；其余行忽略。
"""


class MeshError(ValueError):
    pass


def load_obj(path):
    """返回 (verts, tris)：verts 为 Unity 局部坐标，tris 为 0 起的索引，绕序已按 Unity 约定。"""
    verts, tris = [], []
    try:
        f = open(path, encoding='utf-8', errors='replace')
    except OSError as e:
        raise MeshError('cannot read mesh file %s: %s' % (path, e))
    with f:
        for ln, line in enumerate(f, 1):
            p = line.split()
            if not p:
                continue
            if p[0] == 'v':
                try:
                    x, y, z = (float(t) for t in p[1:4])
                except (ValueError, IndexError):
                    raise MeshError('%s:%d: bad vertex line' % (path, ln))
                verts.append((-x, y, z))
            elif p[0] == 'f':
                idx = []
                for t in p[1:]:
                    try:
                        i = int(t.split('/')[0])
                    except ValueError:
                        raise MeshError('%s:%d: bad face index %r' % (path, ln, t))
                    i = i - 1 if i > 0 else len(verts) + i
                    if not 0 <= i < len(verts):
                        raise MeshError('%s:%d: face index out of range' % (path, ln))
                    idx.append(i)
                if len(idx) < 3:
                    raise MeshError('%s:%d: face with fewer than 3 vertices' % (path, ln))
                for k in range(1, len(idx) - 1):
                    tris.append((idx[0], idx[k + 1], idx[k]))      # X 取反后绕序反向
    if not verts or not tris:
        raise MeshError('%s: no geometry' % path)
    return verts, tris


def write_obj(path, verts, tris, name='mesh'):
    """load_obj 的逆：把 Unity 局部坐标写成 OBJ（X 取反、绕序反向），load_obj 读回得到同样的 (verts, tris)。"""
    lines = ['o %s' % name]
    for x, y, z in verts:
        lines.append('v %.7g %.7g %.7g' % (-x, y, z))
    for a, b, c in tris:
        lines.append('f %d %d %d' % (a + 1, c + 1, b + 1))
    with open(path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
