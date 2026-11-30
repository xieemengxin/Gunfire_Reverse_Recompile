"""运行时 FPP 驱动表的入口校验。源作者只写骨骼 map，此表由 build-model 编译。"""
import math


class RigError(ValueError):
    pass


def _object(value, keys, where):
    if not isinstance(value, dict) or set(value) != set(keys):
        raise RigError("%s 必须恰好包含 %s" % (where, ', '.join(keys)))


def _array(value, where, count=None):
    if not isinstance(value, list) or (count is not None and len(value) != count):
        raise RigError("%s 必须是%s数组" % (where, str(count) + ' 项的' if count is not None else ''))
    return value


def _number(value, where):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise RigError("%s 必须是有限数" % where)
    return value


def _vector(value, count, where, nonzero=False):
    v = _array(value, where, count)
    for n in v:
        _number(n, where)
    if nonzero and sum(n * n for n in v) <= 1e-12:
        raise RigError("%s 不可为零" % where)
    return v


def _index(value, count, where, low=0):
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value < count:
        raise RigError("%s 索引越界" % where)
    return value


def validate(profile, where="hand_rig.profile"):
    _object(profile, ('format', 'templates', 'nodes', 'drivers', 'arms', 'stretch', 'hinge', 'twists'), where)
    if profile['format'] != 1 or isinstance(profile['format'], bool):
        raise RigError("%s.format 必须为 1" % where)
    if _number(profile['stretch'], where + '.stretch') < 0:
        raise RigError("%s.stretch 必须不小于零" % where)
    _vector(profile['hinge'], 3, where + '.hinge', True)
    templates = _array(profile['templates'], where + '.templates')
    if not templates or any(not isinstance(n, str) or not n or '/' in n for n in templates) or len(set(templates)) != len(templates):
        raise RigError("%s.templates 必须是不重复的模板骨名" % where)
    nodes = _array(profile['nodes'], where + '.nodes')
    if not nodes:
        raise RigError("%s.nodes 不可为空" % where)
    paths = set()
    for i, n in enumerate(nodes):
        w = where + '.nodes[%d]' % i
        _object(n, ('path', 'parent', 'position', 'rotation'), w)
        p = n['path']; parent = _index(n['parent'], i, w + '.parent', -1)
        if not isinstance(p, str) or not p or '\\' in p or any(s in ('', '.', '..') for s in p.split('/')) or p in paths:
            raise RigError("%s.path 不是唯一合法路径" % w)
        actual_parent = p.rsplit('/', 1)[0] if '/' in p else ''
        if (nodes[parent]['path'] if parent >= 0 else '') != actual_parent:
            raise RigError("%s.parent 与路径不一致" % w)
        paths.add(p);_vector(n['position'], 3, w + '.position');_vector(n['rotation'], 4, w + '.rotation', True)
    by_bone = {}
    for i, d in enumerate(_array(profile['drivers'], where + '.drivers')):
        w = where + '.drivers[%d]' % i
        _object(d, ('bone', 'template', 'offset', 'translate'), w)
        if not isinstance(d['translate'], bool):
            raise RigError('%s.translate 必须是布尔值' % w)
        bone = _index(d['bone'], len(nodes), w + '.bone')
        _index(d['template'], len(templates), w + '.template');_vector(d['offset'], 4, w + '.offset', True)
        if bone in by_bone:
            raise RigError("%s.bone 驱动骨重复" % w)
        by_bone[bone] = d
    sides, used, finger_bones = set(), set(), set()
    def ancestor(a, b):
        p = nodes[b]['parent']
        while p >= 0:
            if p == a:
                return True
            p = nodes[p]['parent']
        return False
    for i, a in enumerate(_array(profile['arms'], where + '.arms', 2)):
        w = where + '.arms[%d]' % i
        _object(a, ('side', 'bones', 'templates', 'lengths', 'axes', 'position', 'rotation', 'fingers'), w)
        if a['side'] not in ('L', 'R') or a['side'] in sides:
            raise RigError("%s.side 必须是不重复的 L / R" % w)
        sides.add(a['side'])
        bones = [_index(n, len(nodes), w + '.bones') for n in _array(a['bones'], w + '.bones', 3)]
        ts = [_index(n, len(templates), w + '.templates') for n in _array(a['templates'], w + '.templates', 3)]
        if not ancestor(bones[0], bones[1]) or not ancestor(bones[1], bones[2]):
            raise RigError("%s.bones 必须是上臂 / 前臂 / 手腕祖先链" % w)
        for b, t in zip(bones, ts):
            if b in used or b not in by_bone or by_bone[b]['template'] != t:
                raise RigError("%s.bones 重复、没有驱动或模板不一致" % w)
            used.add(b)
        if any(n <= 0 for n in _vector(a['lengths'], 2, w + '.lengths')):
            raise RigError("%s.lengths 必须大于零" % w)
        for axis in _array(a['axes'], w + '.axes', 2):
            _vector(axis, 3, w + '.axes', True)
        _vector(a['position'], 3, w + '.position');_vector(a['rotation'], 4, w + '.rotation', True)
        for f in _array(a['fingers'], w + '.fingers'):
            _index(f, len(nodes), w + '.fingers')
            if f in finger_bones or f not in by_bone or not ancestor(bones[2], f):
                raise RigError(w + '.fingers 必须是手骨下不重复的已驱动指骨')
            finger_bones.add(f)
    if finger_bones & used:
        raise RigError(where + '.fingers 不能引用主臂关节')
    twist_bones = set()
    for i, t in enumerate(_array(profile['twists'], where + '.twists')):
        w = where + '.twists[%d]' % i
        _object(t, ('bone', 'anchor', 'offset'), w)
        bone = _index(t['bone'], len(nodes), w + '.bone')
        anchor = _index(t['anchor'], len(nodes), w + '.anchor')
        if bone not in by_bone or bone in used or bone in finger_bones or bone in twist_bones or anchor not in used:
            raise RigError(w + ' 必须由臂关节锚定、引用独立且已映射的扭转骨')
        _vector(t['offset'], 3, w + '.offset')
        twist_bones.add(bone)
    return profile


def resource(value, where='hand_rig'):
    _object(value, ('prefab', 'profile'), where)
    if not isinstance(value['prefab'], str) or not value['prefab']:
        raise RigError("%s.prefab 必须是非空预制体名" % where)
    validate(value['profile'], where + '.profile')
    return value
