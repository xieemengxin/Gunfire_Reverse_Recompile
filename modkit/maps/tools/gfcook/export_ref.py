"""把原版 .pxsc 里的网格拆成 (输入文件, 期望 cooked 流) 对和 manifest，供 gfcook 对照。
用法：python3 export_ref.py <输出目录> <x.pxsc> [...]
输入的三角网格按"原始三角形顺序"还原（cooked 流里的重映射表：cooked 第 i 个三角形 = 原第 remap[i] 个）。
"""
import os
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from gfmaps.pxscene import PxScene, decode_tmesh, decode_convex  # noqa: E402


def mesh_input(sd):
    verts, tris, info = decode_tmesh(sd)
    remap = info['remap']
    # cooking 会删退化 / 重复三角形，所以 remap 的最大值可能大于 cooked 三角形数；空位用退化三角形 (0,0,0) 填回去
    n = (max(remap) + 1) if remap else len(tris)
    orig = [(0, 0, 0)] * n
    for i, t in enumerate(tris):
        orig[remap[i] if remap else i] = t
    b = struct.pack('<II', len(verts), len(orig))
    b += b''.join(struct.pack('<3f', *v) for v in verts)
    b += b''.join(struct.pack('<3I', *t) for t in orig)
    return b


def convex_input(sd):
    verts, faces = decode_convex(sd)
    return struct.pack('<I', len(verts)) + b''.join(struct.pack('<3f', *v) for v in verts)


def main():
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    man = []
    for p in sys.argv[2:]:
        name = os.path.basename(p).split('.')[0]
        s = PxScene.load(p)
        for kind, prefabs, enc in (('mesh', s.tmesh_prefabs, mesh_input), ('convex', s.convex_prefabs, convex_input)):
            for k, sd in prefabs.items():
                base = '%s_%s%d' % (name, kind[0], k)
                open(os.path.join(out, base + '.in'), 'wb').write(enc(sd))
                open(os.path.join(out, base + '.exp'), 'wb').write(sd)
                man.append((kind, base))
    with open(os.path.join(out, 'items.txt'), 'w') as f:
        for kind, base in man:
            f.write('%s %s %s\n' % (kind, base, base))
    print(len(man), 'items')


if __name__ == '__main__':
    main()
