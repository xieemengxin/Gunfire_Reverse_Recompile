"""只读原版预制体、controller 与动作；FPP / TPP 共用 export_core 的解析和路径反查。"""
from __future__ import annotations

import os
import posixpath
import tempfile

from . import animclip, export_core, paths
from .index import Index


class Reader(export_core.Exporter):
    LOCATORS = False

    def prefab_dirs(self):
        return []

    def export_glbs(self):
        return {}, {}, {}


class Source:
    def __init__(self, reader, trees, components):
        self.reader, self.trees, self.components = reader, trees, components
        candidates = set()
        for tree in trees.values():
            candidates.update(animclip.candidate_paths_from_tree(tree))
        self.clips = {}
        for clip in reader.clip_objs.values():
            animclip.resolve_paths(clip, candidates, reader.avatar_tos)
            if clip.name in self.clips and self.clips[clip.name] is not clip:
                raise ValueError("原版资源有不同的同名 clip，不能按顺序挑选: " + clip.name)
            self.clips[clip.name] = clip
        self.controllers = {v['name']: v for v in reader.controllers.values() if v}
        self.controller_keys = {'%s:%d' % (v['bundle'], v['path_id']): v for v in reader.controllers.values() if v}

    def graph(self, controller_key):
        from .export_hand import state_clips
        from .herocheck_body import _decode_controller
        c = self.controller_keys[controller_key]
        if c['type'] == 'AnimatorOverrideController':
            graph = self.graph(c['base_controller_key'])
            overrides = {r['original']: r['override'] for r in c['overrides'] if r['override']}
            return dict(graph, states=[dict(s, clip=overrides.get(s['clip'], s['clip'])) for s in graph['states']])
        key = next(k for k, v in self.reader.controllers.items() if v is c)
        sf = self.reader.store.cab_sf[key[0].lower()]
        tree = sf.objects[key[1]].read_typetree()
        names = [self.reader.store.name_of(sf, ptr) for ptr in tree['m_AnimationClips']]
        states = state_clips(tree, names)
        from .animgraph import controller_graph
        return controller_graph(tree, states, _decode_controller(tree, [None]*len(names))['params'])

    def effective_clips(self, controller_key):
        def visit(key, stack):
            if key in stack:
                raise ValueError('controller 引用成环: ' + key)
            c = self.controller_keys[key]
            if 'error' in c:
                raise ValueError('controller 解析失败: ' + c['error'])
            if c['type'] == 'AnimatorOverrideController':
                base = visit(c['base_controller_key'], stack | {key})
                overrides = {r['original']: r['override'] for r in c['overrides'] if r['override']}
                return [overrides.get(name, name) for name in base]
            return list(c['clips'])
        return [self.clips[name] for name in dict.fromkeys(visit(controller_key, set())) if name is not None]


def load(resources, workdir=None, model='0', index_path=paths.INDEX_PATH, cache_dir=paths.CACHE_DIR):
    """resources={角色: 资源完整路径}；按实际对象类型取唯一 GameObject，不把同名 controller 当预制体。"""
    idx = Index.load(index_path)
    ex = Reader(str(model), workdir or tempfile.mkdtemp(prefix='gf_animsource_'), idx, cache_dir)
    os.makedirs(ex.ref, exist_ok=True)
    trees, components = {}, {}
    for role, requested in resources.items():
        path = paths.normalize_path(requested)
        candidates = {}
        for norm, raw, bundle in idx.entries_in_dir(posixpath.dirname(path)):
            if norm != path:
                continue
            env = ex.store.load_bundle(bundle)
            sf, pid = ex._lookup_container(env, raw)
            if sf.objects[pid].type.name == 'GameObject':
                candidates[(sf.name, pid)] = (norm, raw, bundle)
        if len(candidates) != 1:
            raise ValueError('资源 %s 对应 %d 个 GameObject，必须唯一' % (requested, len(candidates)))
        result = ex.export_prefab(*next(iter(candidates.values())))
        trees[role] = ex.prefab_trees[result['name']]
        raw = {}
        for (cab, tid), path in ex._cur_paths.items():
            sf = ex.store.cab_sf[cab.lower()]
            tr = sf.objects[tid].read_typetree()
            gsf, go = ex.store.resolve(sf, tr['m_GameObject'])
            raw[path] = [ex.store.resolve(gsf, c['component']) for c in go.read_typetree()['m_Component']]
        components[role] = raw
    return Source(ex, trees, components)
