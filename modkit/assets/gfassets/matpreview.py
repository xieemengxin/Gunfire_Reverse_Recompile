"""离线材质预览：按游戏角色 shader 前向 pass 的公式（data468 D3D11 反汇编，modkit/docs/character_shader_interface.md 第 2 节）
在近似的大厅 / 局内光照下软件光栅化渲染模型，和原版英雄（101 的同角色预制体）并排出一张图——不进游戏就能看出发白、发黑、过亮。

用法：
  python3 -m gfassets.matpreview <资源包> <预制体名> -o <预览.png> [--entry <model.json 的包条目 JSON>] [--vanilla 101_show_home|none]
  gfmod build --preview-materials：每个英雄模型的展示 / 队友预制体各出一张（<产物>/<mod id>/preview/）

近似程度（写清楚，别拿它当实机截图）：
  - 公式照抄：底色 × _Color；金属度 / 光滑度（打包贴图 _OcclusionMap 的 R / A，或 _Metallic / _Glossiness 浮点）；遮蔽 G 按 _OcclusionStrength；
    漫反射 = 底色 ×（0.96 − 0.96 × 金属度）；高光颜色 = lerp(0.04, 底色, 金属度)；主光半兰伯特（dot × 0.5 + 0.5）× _MainLightIntensity；
    高光项 r² / (d² · max(0.1, LoH²) · (4r + 2))（r = 粗糙度²，Unity BRDF2）；环境反射 × _ReflectionRatio × 遮蔽 × lerp(高光色, 掠射项, (1 − NoV)⁴) / (r² + 1)；
    自发光 = 底色 × B 遮罩 × _EmissionColor.b（_EMISSION）；_EnableShield × _EdgeColor ×（1 + 边缘）。
  - 光照是近似的：大厅 = 一盏 0.2 的方向光 + 暖色主光 + 冷色补光（场景里是点光源，位置读不到，这里当方向光）+ 半球环境光 + 常数环境反射；
    局内 = 白色方向光 1.0 + 环境光。环境光的球谐与反射探针用常数近似，阴影、雾、后处理（泛光、色调映射）都没有，输出直接夹到 [0, 1] 再按 sRGB 编码。
  - 着色法线同游戏：M1/Character 取切线、TempCharacter 取顶点色（原版网格在这里存平滑过的法线），mod 网格的这个通道不像法线时按加载器同样写平滑法线。
  - 模型取绑定姿势的网格（不播动画），正交投影，前后各一张；法线贴图、描边、溶解不画。
  所以亮度的相对关系（我们 vs 原版）可信，绝对亮度与实机不同。
"""
from __future__ import annotations

import argparse
import json
import math
import os
from typing import Dict, List, Optional, Tuple

import numpy as np

from . import herocheck

PRESETS = {
    # 方向（指向光源）、颜色 × 强度
    "lobby": {"lights": [((0.2, 0.8, 0.6), (0.78, 0.77, 0.77), 0.2), ((-0.6, 0.4, 0.7), (1.0, 0.57, 0.22), 1.6), ((0.7, 0.2, 0.6), (0.88, 0.96, 1.0), 0.7)],
              "sky": (0.32, 0.25, 0.2), "ground": (0.12, 0.08, 0.06), "env": (0.35, 0.28, 0.22), "main_ratio": 1.0},
    "ingame": {"lights": [((0.3, 0.8, 0.5), (1.0, 0.98, 0.95), 1.0)],
               "sky": (0.45, 0.47, 0.52), "ground": (0.2, 0.19, 0.18), "env": (0.5, 0.5, 0.52), "main_ratio": 1.0},
}
W, H = 220, 330


# ---------------------------------------------------------------- 材质：从包里读成着色参数（与加载器 ModMaterials 的缺省规范化同规则）

class Mat:
    def __init__(self):
        self.albedo = None          # HxWx3 float（sRGB 解码后的线性值）或 None（纯色）
        self.color = np.ones(4)
        self.packed = None          # HxWx4 float：R 金属 G 遮蔽 B 自发光 A 光滑
        self.metallic, self.smoothness = 0.0, 0.5
        self.gloss_scale, self.occ_strength = 1.0, 1.0
        self.main_light, self.reflection = 1.0, 1.0
        self.emission_on, self.emission = False, 0.0
        self.shield, self.edge, self.edge_ratio = 0.0, np.array([0, 1.2, 6.0]), 2.0
        self.name = ""


def _srgb_to_linear(c):
    c = np.asarray(c, dtype=np.float32)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def _linear_to_srgb(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1 / 2.4) - 0.055)


def _tex_array(tex_obj) -> Optional[np.ndarray]:
    """贴图 -> HxWx4 float（行 0 = v 0）。m_ColorSpace = 1（sRGB 导入）的 RGB 按 sRGB 解码，A 总是线性——和 GPU 采样一致（游戏是 Linear 色彩空间，
    globalgamemanagers 的 m_ActiveColorSpace = 1；原版身体的 _c 与打包贴图 _s 都是 sRGB 导入）。"""
    try:
        tt = tex_obj.read_typetree()
        img = tex_obj.read().image.convert("RGBA")
    except Exception:
        return None
    a = np.asarray(img, dtype=np.float32)[::-1] / 255.0
    if tt.get("m_ColorSpace", 1) == 1:
        a[..., :3] = _srgb_to_linear(a[..., :3])
    return np.ascontiguousarray(a)


def material_from_tree(resolve, sf, mt: dict, entry: Optional[dict] = None, rules: Optional[dict] = None, owner: str = "hero") -> Mat:
    """材质 typetree -> 着色参数。resolve(sf, pptr) -> (sf, obj)；entry 是 model.json 的包条目（material_props / normalize 生效）；
    owner 是 hero / weapon / monster（光照档位的缺省只对英雄生效，同加载器 MaterialDecl.VanillaLighting）。"""
    rules = rules or herocheck.MATERIAL_RULES
    m = Mat()
    m.name = mt.get("m_Name", "")
    sp = mt.get("m_SavedProperties") or {}
    fl = dict(sp.get("m_Floats") or [])
    co = {k: np.array([v.get(c, 0.0) for c in "rgba"]) for k, v in (sp.get("m_Colors") or [])}
    tex = {k: v for k, v in (sp.get("m_TexEnvs") or []) if (v.get("m_Texture") or {}).get("m_PathID")}
    kws = set(str(mt.get("m_ShaderKeywords") or "").split())
    entry = entry or {}
    props = dict((entry.get("material_props") or {}).get("*") or {}, **((entry.get("material_props") or {}).get(m.name) or {}))
    for k, v in props.items():
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            fl[k] = v
        elif isinstance(v, list) and len(v) == 4:
            co[k] = np.array(v, dtype=np.float32)
    for k, on in (props.get("keywords") or {}).items():
        (kws.add if on else kws.discard)(k)
    nz = entry.get("normalize") or {}
    if "_MainTex" in tex:
        r = resolve(sf, tex["_MainTex"]["m_Texture"])
        m.albedo = _tex_array(r[1]) if r else None
    m.color = co.get("_Color", np.ones(4))
    own_packed = "_OcclusionMap" in tex
    packed = tex.get("_OcclusionMap") or tex.get("_MetallicGlossMap")
    if packed is not None:
        r = resolve(sf, packed["m_Texture"])
        m.packed = _tex_array(r[1]) if r else None
        if m.packed is not None and "_OcclusionMap" not in tex:
            fl["_OcclusionStrength"] = 0.0           # 加载器：只有 _MetallicGlossMap 时接过去、遮蔽强度 0
    if m.packed is None and nz.get("pbr_defaults", rules["defaults"]["pbr_defaults"]):
        prof = props.get("profile")
        vals = None
        if prof and prof != "auto":
            vals = rules["profiles"].get(prof)
        if vals is None:
            n = m.name.lower()
            for p, names in rules["profiles"]["names"].items():
                if any(x in n for x in names):
                    vals = rules["profiles"][p]
                    break
        vals = vals or rules["profiles"]["default"]
        for k, v in vals.items():
            if k not in props:
                fl[k] = v
    lighting = nz.get("lighting") or (rules["defaults"]["lighting"] if owner in rules["lighting_vanilla"]["owners"] else "keep")
    if lighting == "vanilla":
        for k, v in rules["lighting_vanilla"]["floats"].items():
            if k not in props:
                fl[k] = v
    m.metallic, m.smoothness = fl.get("_Metallic", 0.0), fl.get("_Glossiness", 0.5)
    m.gloss_scale, m.occ_strength = fl.get("_GlossMapScale", 1.0), fl.get("_OcclusionStrength", 1.0)
    m.main_light, m.reflection = fl.get("_MainLightIntensity", 1.0), fl.get("_ReflectionRatio", 1.0)
    m.emission_on = "_EMISSION" in kws and own_packed and m.packed is not None     # 加载器：没有作者的打包贴图时关掉 _EMISSION
    m.emission = float(co.get("_EmissionColor", np.zeros(4))[2])
    m.shield = 0.0 if nz.get("shield_off", rules["defaults"]["shield_off"]) and "_EnableShield" not in props else fl.get("_EnableShield", 0.0)
    m.edge, m.edge_ratio = co.get("_EdgeColor", np.array([0, 1.2, 6.0, 0]))[:3], fl.get("_EdgeRatio", 2.0)
    return m


# ---------------------------------------------------------------- 光栅化

def rasterize(pos, nrm, uv, tris, mat_ids, flip: bool):
    """正交投影、z 缓冲，返回每像素的 (掩码, 法线, uv, 材质号)。flip = 从背面看。"""
    p = pos.copy()
    n = nrm.copy()
    if flip:
        p[:, 0], p[:, 2] = -p[:, 0], -p[:, 2]
        n[:, 0], n[:, 2] = -n[:, 0], -n[:, 2]
    lo, hi = p.min(0), p.max(0)
    scale = 0.92 * min(W / max(hi[0] - lo[0], 1e-6), H / max(hi[1] - lo[1], 1e-6))
    sx = (p[:, 0] - (lo[0] + hi[0]) / 2) * scale + W / 2
    sy = H / 2 - (p[:, 1] - (lo[1] + hi[1]) / 2) * scale
    sz = p[:, 2]
    depth = np.full((H, W), -np.inf, np.float32)
    nbuf = np.zeros((H, W, 3), np.float32)
    ubuf = np.zeros((H, W, 2), np.float32)
    mbuf = np.full((H, W), -1, np.int32)
    for t, mid in zip(tris, mat_ids):
        a, b, c = t
        x0, x1 = int(max(0, math.floor(min(sx[a], sx[b], sx[c])))), int(min(W - 1, math.ceil(max(sx[a], sx[b], sx[c]))))
        y0, y1 = int(max(0, math.floor(min(sy[a], sy[b], sy[c])))), int(min(H - 1, math.ceil(max(sy[a], sy[b], sy[c]))))
        if x0 > x1 or y0 > y1:
            continue
        den = (sy[b] - sy[c]) * (sx[a] - sx[c]) + (sx[c] - sx[b]) * (sy[a] - sy[c])
        if abs(den) < 1e-9:
            continue
        xs, ys = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
        w0 = ((sy[b] - sy[c]) * (xs - sx[c]) + (sx[c] - sx[b]) * (ys - sy[c])) / den
        w1 = ((sy[c] - sy[a]) * (xs - sx[c]) + (sx[a] - sx[c]) * (ys - sy[c])) / den
        w2 = 1 - w0 - w1
        inside = (w0 >= 0) & (w1 >= 0) & (w2 >= 0)
        if not inside.any():
            continue
        z = w0 * sz[a] + w1 * sz[b] + w2 * sz[c]
        sub = depth[y0:y1 + 1, x0:x1 + 1]
        win = inside & (z > sub)
        if not win.any():
            continue
        sub[win] = z[win]
        for buf, attr in ((nbuf, n), (ubuf, uv)):
            v = w0[..., None] * attr[a] + w1[..., None] * attr[b] + w2[..., None] * attr[c]
            buf[y0:y1 + 1, x0:x1 + 1][win] = v[win]
        mbuf[y0:y1 + 1, x0:x1 + 1][win] = mid
    return mbuf >= 0, nbuf, ubuf, mbuf


def _sample(img: np.ndarray, uv: np.ndarray) -> np.ndarray:
    h, w = img.shape[:2]
    x = np.clip(((uv[:, 0] % 1.0) * w).astype(int), 0, w - 1)
    y = np.clip(((uv[:, 1] % 1.0) * h).astype(int), 0, h - 1)
    return img[y, x]


def shade(mask, nbuf, ubuf, mbuf, mats: List[Mat], preset: dict) -> np.ndarray:
    """按前向 pass 公式着色（近似光照），返回 HxWx3 的 sRGB 图（背景灰）。"""
    out = np.full((H, W, 3), 0.18, np.float32)
    view = np.array([0.0, 0.0, 1.0])
    for mid, m in enumerate(mats):
        sel = mask & (mbuf == mid)
        if not sel.any():
            continue
        n = nbuf[sel]
        n = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-6)
        uv = ubuf[sel]
        albedo = (_sample(m.albedo, uv)[:, :3] if m.albedo is not None else np.ones((len(n), 3))) * _srgb_to_linear(m.color[:3])
        if m.packed is not None:
            pk = _sample(m.packed, uv)
            metal, occ_raw, emask, smooth = pk[:, 0], pk[:, 1], pk[:, 2], pk[:, 3] * m.gloss_scale
            occ = 1 - m.occ_strength + occ_raw * m.occ_strength
        else:
            metal = np.full(len(n), m.metallic)
            smooth = np.full(len(n), m.smoothness)
            occ, emask = np.ones(len(n)), np.zeros(len(n))
        one_minus_refl = 0.96 - 0.96 * metal
        diffuse = albedo * one_minus_refl[:, None]
        spec = 0.04 + (albedo - 0.04) * metal[:, None]
        perceptual = 1 - smooth
        rough = np.maximum(perceptual * perceptual, 0.002)
        r2 = rough * rough
        nov = np.clip(n @ view, 0, 1)
        grazing = np.clip(smooth + (1 - one_minus_refl), 0, 1)
        fres = (1 - nov) ** 4
        # 环境：半球环境光 + 常数反射
        up = n[:, 1] * 0.5 + 0.5
        sh = np.outer(1 - up, preset["ground"]) + np.outer(up, preset["sky"])
        env = np.array(preset["env"]) * m.reflection
        color = sh * occ[:, None] * diffuse
        color += (env * occ[:, None]) * (spec + (grazing[:, None] - spec) * fres[:, None]) / (r2[:, None] + 1)
        for d, lc, li in preset["lights"]:
            L = np.array(d, dtype=np.float32)
            L /= np.linalg.norm(L)
            half = (L + view) / np.linalg.norm(L + view)
            ndl = np.clip(n @ L * 0.5 + 0.5, 0, 1)           # 半兰伯特
            noh = np.clip(n @ half, 0, 1)
            loh = max(float(L @ half), 0.0)
            dd = noh * noh * (r2 - 1) + 1.00001
            st = r2 / (dd * dd * max(0.1, loh * loh) * (4 * rough + 2))
            radiance = np.array(lc) * li * m.main_light * preset["main_ratio"]
            color += (diffuse + spec * st[:, None]) * (radiance * ndl[:, None])
        if m.emission_on:
            color += albedo * (emask * m.emission)[:, None]
        if m.shield:
            rim = 1 + np.clip((1 - nov) * m.edge_ratio, 0, 1)
            color += m.edge * (rim * m.shield)[:, None]
        out[sel] = color
    return _linear_to_srgb(out)


# ---------------------------------------------------------------- 模型：资源包里的预制体 -> 网格与材质

def load_model(bundle_path: str, prefab: str, entry: Optional[dict] = None, owner: str = "hero"):
    """mod 的资源包：预制体里全部 SkinnedMeshRenderer / MeshRenderer 的网格（绑定姿势）与材质。返回 (pos, nrm, uv, tris, mat_ids, mats)。"""
    from UnityPy.helpers.MeshHelper import MeshHandler
    b = herocheck._Bundle(bundle_path)
    hit = b.find_prefab(prefab)
    if hit is None:
        raise SystemExit("资源包里没有预制体 %s" % prefab)
    root = b.build_tree(*hit)
    return _collect(root, b.resolve, entry, MeshHandler, owner=owner)


def _local_matrix(local: dict) -> np.ndarray:
    x, y, z, w = local["rotation"]
    r = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                  [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                  [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]], dtype=np.float64)
    m = np.eye(4)
    m[:3, :3] = r * np.array(local["scale"])[None, :]
    m[:3, 3] = local["position"]
    return m


def _walk_world(node: dict, parent: np.ndarray):
    """(节点, 相对预制体根的变换)：绑定姿势下蒙皮网格的位置 ≈ 渲染器节点的变换 × 网格顶点（FBX 导入的 Z 轴向上在这里转成 Y 轴向上）。"""
    m = parent @ _local_matrix(node["local"])
    yield node, m
    for c in node["children"]:
        yield from _walk_world(c, m)


def _renderer_shader(resolve, sf, tree, entry, owner) -> str:
    """渲染器第一个材质的 shader 名：原版读材质引用的 shader；mod 的包里替身已丢弃，按 model.json 的声明（缺省 M1/Character）。"""
    mps = tree.get("m_Materials") or []
    mr = resolve(sf, mps[0]) if mps else None
    if mr is None:
        return ""
    mt = mr[1].read_typetree()
    if owner == "vanilla":
        sh = resolve(mr[0], mt.get("m_Shader") or {})
        try:
            return sh[1].read_typetree()["m_ParsedForm"]["m_Name"] if sh else ""
        except Exception:
            return ""
    return herocheck.shader_for(entry, mt.get("m_Name", ""))


def _shading_normals(h, pos, nrm, shader: str):
    """游戏角色 shader 的着色法线（规则 shading_normal）：M1/Character 取切线、TempCharacter 取顶点色；通道不像法线时同加载器写平滑法线。"""
    rules = herocheck.MATERIAL_RULES["shading_normal"]
    ch = rules["channels"].get(shader)
    if ch is None:
        return nrm
    vec = None
    if ch == "tangent" and h.m_Tangents:
        vec = np.array(h.m_Tangents, dtype=np.float32)[:, :3]
    elif ch == "color" and h.m_Colors:
        vec = np.array(h.m_Colors, dtype=np.float32)[:, :3] * 2 - 1
    if vec is not None and len(vec) == len(nrm):
        cos = herocheck.shading_channel_cos(nrm.tolist(), vec.tolist())
        if cos is not None and cos >= rules["keep_if_mean_cos_above"]:
            return vec
    keys = np.round(pos * 1e5).astype(np.int64)
    _, inv = np.unique(keys, axis=0, return_inverse=True)
    inv = inv.reshape(-1)
    n = nrm / np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9)
    acc = np.zeros((inv.max() + 1, 3), np.float64)
    np.add.at(acc, inv, n)
    sm = acc[inv]
    ln = np.linalg.norm(sm, axis=1, keepdims=True)
    return np.where(ln > 1e-6, sm / np.maximum(ln, 1e-9), n).astype(np.float32)


def _collect(root, resolve, entry, MeshHandler, renderer_filter=None, owner="hero"):
    P, N, U, T, M, mats = [], [], [], [], [], []
    keep = {"normalize": {"pbr_defaults": False, "lighting": "keep", "shield_off": False}}      # 原版材质原样画
    base = 0
    for node, world in _walk_world(root, np.eye(4)):
        if renderer_filter and not renderer_filter(node["name"]):
            continue
        for t, csf, o in node["components"]:
            if t not in ("SkinnedMeshRenderer", "MeshRenderer") or o is None:
                continue
            tree = o.read_typetree()
            ptr = tree.get("m_Mesh")
            sf = csf
            if ptr is None:
                for ty, s2, co in node["components"]:
                    if ty == "MeshFilter":
                        ptr, sf = co.read_typetree().get("m_Mesh"), s2
            r = resolve(sf, ptr) if ptr else None
            if r is None:
                continue
            h = MeshHandler(r[1].read())
            h.process()
            pos = np.array(h.m_Vertices, dtype=np.float32)
            if len(pos) == 0:
                continue
            nrm = np.array(h.m_Normals, dtype=np.float32) if h.m_Normals else np.zeros_like(pos)
            nrm = _shading_normals(h, pos, nrm, _renderer_shader(resolve, csf, tree, entry, owner))
            pos = (pos @ world[:3, :3].T + world[:3, 3]).astype(np.float32)
            nrm = (nrm @ np.linalg.inv(world[:3, :3])).astype(np.float32)
            uv = np.array(h.m_UV0, dtype=np.float32) if h.m_UV0 else np.zeros((len(pos), 2), np.float32)
            subs = h.get_triangles()
            for si, sub in enumerate(subs):
                mps = tree.get("m_Materials") or []
                mr = resolve(csf, mps[min(si, len(mps) - 1)]) if mps else None
                if mr is None:
                    continue
                mt = mr[1].read_typetree()
                if (mt.get("m_CustomRenderQueue") or -1) >= 3000:
                    continue                                    # 半透明的辅助材质（原版 _Alpha 组）不画
                mats.append(material_from_tree(resolve, mr[0], mt, keep if owner == "vanilla" else entry, owner=owner))
                for tri in sub:
                    T.append((tri[0] + base, tri[1] + base, tri[2] + base))
                    M.append(len(mats) - 1)
            P.append(pos); N.append(nrm); U.append(uv)
            base += len(pos)
    if not P:
        raise SystemExit("预制体里没有可画的网格")
    return np.concatenate(P), np.concatenate(N), np.concatenate(U), T, M, mats


class _GameBundles(herocheck._Bundle):
    """游戏资源包（经 gfassets 索引按 CAB 名找依赖包）：resolve 跨包。"""

    def __init__(self):
        from .index import Index
        self.idx = Index.load()
        self.envs = {}
        self.files = []

    def open(self, bname: str):
        if bname not in self.envs:
            from .bundle import open_bundle
            env = open_bundle(os.path.join(self.idx.bundles_dir, bname))
            self.envs[bname] = [sf for sf in env.cabs.values() if hasattr(sf, "objects")]
            self.files.extend(self.envs[bname])
        return self.envs[bname]

    def resolve(self, sf, pptr):
        if not pptr or not pptr.get("m_PathID"):
            return None
        if pptr["m_FileID"] == 0:
            o = sf.objects.get(pptr["m_PathID"])
            return (sf, o) if o is not None else None
        try:
            cab = sf.externals[pptr["m_FileID"] - 1].path.replace("\\", "/").rsplit("/", 1)[-1]
        except IndexError:
            return None
        b2 = self.idx.bundle_of_cab(cab) or self.idx.bundle_of_cab("CAB-" + cab[4:])
        if not b2:
            return None
        for sf2 in self.open(b2):
            if sf2.name.lower() == cab.lower():
                o = sf2.objects.get(pptr["m_PathID"])
                return (sf2, o) if o is not None else None
        return None


def load_vanilla(role_path: str = "res/characters/hero/101/101_show_home"):
    """原版英雄（游戏资源包，需要 gfassets 索引）：只画渲染器名以 hero_body_ 开头、不透明的那些（同 mat-diff 选的对照）。"""
    from UnityPy.helpers.MeshHelper import MeshHandler
    g = _GameBundles()
    bname = g.idx.bundle_for(role_path)
    if not bname:
        raise SystemExit("索引里没有 %s（先跑 python3 -m gfassets index）" % role_path)
    g.open(bname)
    hit = None
    for addr, (sf, ptr) in g.container().items():
        if addr == role_path.lower() or addr.endswith(role_path.lower() + ".prefab"):
            hit = g.resolve(sf, ptr)
    if hit is None:
        raise SystemExit("包 %s 里没有 %s" % (bname, role_path))
    root = g.build_tree(*hit)
    return _collect(root, g.resolve, None, MeshHandler, renderer_filter=lambda n: n.startswith("hero_body_"), owner="vanilla")


# ---------------------------------------------------------------- 出图

def render_sheet(models: List[Tuple[str, tuple]], out_png: str):
    """models: [(标题, (pos, nrm, uv, tris, mat_ids, mats))]。行 = 光照（大厅 / 局内），列 = 每个模型的正面 / 背面。"""
    from PIL import Image, ImageDraw
    cols = []
    for title, (pos, nrm, uv, tris, mids, mats) in models:
        # Unity：Y 轴向上、角色朝 +Z；镜头在 +Z 看向 -Z，屏幕向右是 -X
        p = np.stack([-pos[:, 0], pos[:, 1], pos[:, 2]], 1)
        nn = np.stack([-nrm[:, 0], nrm[:, 1], nrm[:, 2]], 1)
        for flip in (True, False):                  # 预制体朝 -Z（原版 101 与 mod 的预制体一样）：翻过来的是正面
            buf = rasterize(p, nn, uv, tris, mids, flip)
            cols.append((title + (" front" if flip else " back"), buf, mats))
    sheet = Image.new("RGB", (W * len(cols), H * len(PRESETS) + 20 * len(PRESETS)), (40, 40, 40))
    draw = ImageDraw.Draw(sheet)
    for ri, (pname, preset) in enumerate(PRESETS.items()):
        for ci, (title, (mask, nbuf, ubuf, mbuf), mats) in enumerate(cols):
            img = shade(mask, nbuf, ubuf, mbuf, mats, preset)
            sheet.paste(Image.fromarray((img * 255).astype(np.uint8)), (ci * W, ri * (H + 20) + 20))
            draw.text((ci * W + 4, ri * (H + 20) + 4), "%s / %s" % (pname, title), fill=(230, 230, 230))
    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    sheet.save(out_png)
    return out_png


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m gfassets.matpreview")
    ap.add_argument("bundle")
    ap.add_argument("prefab")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--entry", help="model.json 里这个包条目的 JSON（material_props / normalize 生效）")
    ap.add_argument("--vanilla", default="res/characters/hero/101/101_show_home", help="并排的原版预制体路径；none 表示不画")
    a = ap.parse_args(argv)
    entry = json.loads(a.entry) if a.entry else None
    models = [("mod " + a.prefab, load_model(a.bundle, a.prefab, entry))]          # 图上的字只用 ASCII（缺省字体没有中文）
    if a.vanilla != "none":
        try:
            models.append(("vanilla " + a.vanilla.rsplit("/", 1)[-1], load_vanilla(a.vanilla)))
        except (SystemExit, Exception) as e:
            print("原版模型读不了（%s），只画 mod 的" % e)
    print(render_sheet(models, a.out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
