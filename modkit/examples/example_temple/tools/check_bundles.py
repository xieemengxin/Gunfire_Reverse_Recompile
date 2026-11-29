"""用 UnityPy 自检 Unity 工具打出的两个包（maps/temple/client）并统计：场景结构、ScenePrefabComponent 字段、碰撞体数（对 map.json）、
网格 / 贴图 / 材质 / 渲染器数量与体量。用法：python3 check_bundles.py   （需要 UnityPy）"""
import collections
import json
import os
import sys

import UnityPy

HERE = os.path.dirname(os.path.abspath(__file__))
M = os.path.normpath(os.path.join(HERE, '..', 'maps', 'temple'))
C = os.path.join(M, 'client')
TEX_BPP = {10: 4, 12: 8, 4: 32, 3: 24, 7: 16, 25: 8, 34: 4, 47: 8}      # DXT1=4bpp, DXT5=8, RGBA32=32, RGB24=24 ...


def main():
    ok = True
    desc = json.load(open(os.path.join(M, 'map.json'), encoding='utf-8'))
    env = UnityPy.load(os.path.join(C, 'scene.bundle'))
    objs = list(env.objects)
    kinds = collections.Counter(o.type.name for o in objs)
    print('scene bundle objects:', dict(kinds))
    got = {}
    for o in objs:
        if o.type.name == 'MonoBehaviour':
            tt = o.read_typetree(check_read=False)
            got[tt['PrefabPath']] = tt['AreaID']
    want = {'Res/ArtMapRootPrefab/8000201/Area1': 1, 'Res/ArtMapRootPrefab/8000201/Area99': 99,
            'Res/MapRootPrefab/8000201/AirWall/AirWall': -1, 'Res/SceneEffects/8000201/EffectRoot': -1}
    print('ScenePrefabComponent:', got)
    ok &= got == want and 'Mesh' not in kinds and 'Material' not in kinds
    env = UnityPy.load(os.path.join(C, 'assets.bundle'))
    objs = list(env.objects)
    kinds = collections.Counter(o.type.name for o in objs)
    print('assets bundle objects:', dict(kinds))
    nbox = sum(1 for b in desc['boxes'] if b.get('mode', 'BLOCK') == 'BLOCK')
    nmesh = sum(1 for m in desc['meshes'] if m.get('mode', 'BLOCK') == 'BLOCK')
    nair = sum(1 for b in desc['boxes'] if b.get('mode') == 'AIRWALL')
    print('BoxCollider %d (map.json BLOCK boxes %d + AIRWALL boxes %d), MeshCollider %d (map.json %d)' % (
        kinds['BoxCollider'], nbox, nair, kinds['MeshCollider'], nmesh))
    ok &= kinds['BoxCollider'] == nbox + nair and kinds['MeshCollider'] == nmesh
    ok &= 'MonoBehaviour' not in kinds
    # 渲染器：只有 visuals 里的块（碰撞体的 render:false 没有渲染器）
    print('MeshRenderer %d (visuals in map.json %d)' % (kinds['MeshRenderer'], len(desc['visuals'])))
    ok &= kinds['MeshRenderer'] == len(desc['visuals'])
    tris = verts = 0
    for o in objs:
        if o.type.name == 'Mesh':
            tt = o.read_typetree(check_read=False)
            if tt['m_Name'].startswith('gfmap_vis_'):
                verts += tt['m_VertexData']['m_VertexCount']
                tris += len(tt['m_IndexBuffer']) // (4 if tt['m_IndexFormat'] == 1 else 2) // 3
    print('visual meshes: vertices %d, triangles %d' % (verts, tris))
    texbytes, texn = 0, 0
    for o in objs:
        if o.type.name == 'Texture2D':
            t = o.read()
            texn += 1
            texbytes += int(t.m_CompleteImageSize)
    print('Texture2D %d, compressed size (with mips) %.1f MB' % (texn, texbytes / 2 ** 20))
    shaders = collections.Counter()
    for o in objs:
        if o.type.name == 'Material':
            mm = o.read()
            sh = mm.m_Shader
            shaders[sh.path_id] += 1
    print('Materials %d (shader path ids %s: placeholder shader is not in the bundle)' % (kinds['Material'], dict(shaders)))
    ab = [o for o in objs if o.type.name == 'AssetBundle'][0].read_typetree()
    print('containers:', sorted(k for k, _ in ab['m_Container']))
    print('RESULT', 'OK' if ok else 'PROBLEMS')
    return 0 if ok else 1


sys.exit(main())
