"""从打好的技能手资源包里读出预制体、网格、clip、贴图，做 FK 与蒙皮（离线，UnityPy + numpy）。

联系表（arms_sheet.py bundle）与核对脚本（arms_check.py）共用。需要 modkit/assets 在 sys.path 上（gfassets）。
"""
import numpy as np

from gfassets import animclip, handskel, herocheck, meshdata
from gfassets.export_hand import state_clips

TYPE_SMR = 137


class HandBundle:
    def __init__(self, path, prefab):
        b = herocheck._Bundle(path)
        hit = b.find_prefab(prefab)
        if hit is None:
            raise SystemExit("资源包 %s 里没有预制体 %s" % (path, prefab))
        self.b = b
        sf, go = hit
        self.root = b.build_tree(sf, go)
        self.tid_path = self.root["_tid_path"]
        self.nodes = herocheck._nodes_table(self.root)
        self.paths = [n["path"] for n in self.nodes]
        self.smrs = []
        self._mat_tex = None
        for n in herocheck._walk(self.root):
            for t, csf, o in n["components"]:
                if t == "SkinnedMeshRenderer":
                    self.smrs.append(self._smr(n["path"], csf, o))
        anim = [(csf, o) for t, csf, o in self.root["components"] if t == "Animator"][0]
        ctr_ref = b.resolve(anim[0], anim[1].read_typetree()["m_Controller"])
        ctr = ctr_ref[1].read_typetree()
        refs = [b.resolve(ctr_ref[0], p) for p in ctr["m_AnimationClips"]]
        names = [r[1].peek_name() for r in refs]
        self.clips = {}
        cands = sorted(set(self.paths))
        for r in refs:
            c = animclip.decode_clip(r[1].read_typetree())
            animclip.resolve_paths(c, cands)
            self.clips[c.name] = c
        self.states = [(s["state"], s["clip"]) for s in state_clips(ctr, names)]

    def _smr(self, path, sf, o):
        t = o.read_typetree()
        bones = []
        for p in t["m_Bones"]:
            r = self.b.resolve(sf, p)
            bones.append(self.tid_path[(r[0].name, r[1].path_id)])
        mr = self.b.resolve(sf, t["m_Mesh"])
        md = meshdata.from_unity_mesh(mr[1].read())
        tris = np.array([i for sm in md["submeshes"] for i in sm], int).reshape(-1, 3)
        if self._mat_tex is None and t["m_Materials"]:
            mat = self.b.resolve(sf, t["m_Materials"][0])
            if mat:
                for name, env in mat[1].read_typetree()["m_SavedProperties"]["m_TexEnvs"]:
                    if name == "_MainTex":
                        tr = self.b.resolve(mat[0], env["m_Texture"])
                        if tr:
                            self._mat_tex = tr[1].read().image
        return {"path": path, "name": path.rsplit("/", 1)[-1], "enabled": bool(t.get("m_Enabled", 1)), "bones": bones,
                "pos": np.array(md["positions"]), "uv": np.array(md["uv0"]) if md["uv0"] else None, "tris": tris,
                "bi": np.array(md["bone_indices"]), "bw": np.array(md["bone_weights"]),
                "bind": [np.array(x["bindpose"]).reshape(4, 4) for x in md["bones"]]}

    def texture(self):
        if self._mat_tex is None:
            return None
        return np.asarray(self._mat_tex.convert("RGB"), np.float32) / 255.0

    def state_clips(self):
        return [(s, self.clips[c]) for s, c in self.states]

    def pose(self, clip, t):
        """-> ({路径: 4x4 numpy 世界矩阵（根 = ""）}, {渲染器路径: 是否显示})。"""
        W = handskel.world_matrices(self.nodes, handskel.sample_locals(clip, t))
        out = {p: np.array(m).reshape(4, 4) for p, m in W.items()}
        out[""] = np.eye(4)
        enabled = {}
        for c in clip.curves:
            if c.type_id == TYPE_SMR and animclip.float_attribute_name(c.attribute) == "m_Enabled" and c.path is not None:
                enabled[c.path] = animclip.sample_curve(c, t)[0] > 0.5
        return out, enabled

    def skin(self, smr, W):
        mats = np.array([W[b] @ bp for b, bp in zip(smr["bones"], smr["bind"])])        # [B,4,4]
        P = np.concatenate([smr["pos"], np.ones((len(smr["pos"]), 1))], 1)
        acc = np.zeros((len(P), 3))
        for k in range(smr["bi"].shape[1]):
            w = smr["bw"][:, k]
            M = mats[smr["bi"][:, k]]
            acc += w[:, None] * np.einsum("nij,nj->ni", M, P)[:, :3]
        return acc

    def node_world(self, W, name):
        p = next(n["path"] for n in self.nodes if n["name"] == name)
        return W[p]
