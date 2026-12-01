"""将怪物单时间轴 FBX 构建描述准备成 Unity 输入；只复制描述显式引用的数据文件。"""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import re
import shutil

from . import monstercheck as contract


def _name(v):
    if not isinstance(v, str) or not re.fullmatch(r'[A-Za-z0-9_-]+', v):
        raise ValueError("只允许字母、数字、下划线和短横线：%r" % v)
    return v


def plan(spec, model):
    """游戏尺寸和地址来自 model.json，参数类型、层名、部位名来自预制体核对器。"""
    data = dict(spec)
    if 'motion' in model or set(model['bundle']['prefabs']) != {'body'}:
        raise ValueError('此构建器只生成从零模型的一个 body 角色')
    data['prefab'] = _name(model['bundle']['prefabs']['body'])
    if data['prefab'] != data['prefab'].lower():
        raise ValueError('资源地址须为小写')
    data['physx'], data['navmesh'] = model['body']['physx'], model['body']['navmesh']
    data['params'] = [dict(name=k, type=v) for k, v in contract.PARAMS.items()]
    data.update(hitLayer=contract.HIT_LAYER, moveLayer=contract.MOVE_LAYER, aimLayer=contract.AIM_LAYER,
                resetState=contract.RESET_STATE, hpNode=contract.HP_NODE)
    names = {_name(c['name']) for c in data['clips']}
    roles = Counter(c['role'] for c in data['clips'])
    if (names & {contract.RESET_STATE} or len(names) != len(data['clips']) or
            any(roles[k] != 1 for k in ('idle', 'move', 'hit', 'die')) or set(roles)-{'idle','move','hit','die','skill'}):
        raise ValueError('动作名须唯一；idle / move / hit / die 各一个，skill 可多个')
    for c in data['clips']:
        if not 0 <= c['first'] < c['last']:
            raise ValueError('动作帧范围无效：' + c['name'])
    if not data['hits']:
        raise ValueError('至少需要一个命中胶囊')
    for h in data['hits']:
        if (h['tag'] not in contract.HIT_PART_TAGS or not 0 < 2*h['radius'] <= h['height']
                or len(h['center']) != 3 or not all(map(math.isfinite, h['center']))):
            raise ValueError('部位 tag / 胶囊尺寸或中心无效：%r' % h)
    name = model['bundle']['file']
    if not re.fullmatch(r'[a-z0-9_-]+\.bundle', name):
        raise ValueError('包名须为小写的 <名字>.bundle')
    data['bundle'] = name
    files = [(data['fbx'], {'.fbx'})]
    for mat in data['materials']:
        _name(mat['name'])
        files += [(f, {'.png', '.tga'}) for f in [mat['texture']] + [t['file'] for t in mat.get('textures', [])]]
    for f, ext in files:
        p = Path(f)
        if p.suffix.lower() not in ext or f != p.name:
            raise ValueError('只接受同目录的数据文件：%r' % f)
        _name(p.stem)
    return data, sorted({f for f,_ in files})


def prepare(spec_dir, model_file, dest):
    read = lambda p: json.loads(p.read_text(encoding='utf-8'))
    data, files = plan(read(spec_dir/'monster.json'), read(model_file))
    dest.mkdir()
    for name in files:
        if (spec_dir/name).is_symlink():
            raise ValueError('输入不能是符号链接：' + name)
        shutil.copyfile(spec_dir/name, dest/name)
    (dest/'spec.json').write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    return data['bundle']


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for key in ('spec_dir','model_json','dest'):
        p.add_argument(key, type=Path)
    a = p.parse_args()
    print(prepare(a.spec_dir,a.model_json,a.dest))
