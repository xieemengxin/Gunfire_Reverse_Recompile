"""导出一把武器的资源：预制体层级、网格、贴图、材质、动画清单、图标。只读游戏文件。"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import struct
import sys
import traceback
from typing import Dict, List, Optional, Tuple

from . import bundle as bundle_mod
from . import animclip, glb, hierarchy, locators as locmod, meshdata, paths
from .index import Index

WEAPON_DIR = "res/characters/weapons/%s"
ART_DIR = "arts/artres/characters/weapons/%s"
ICON_ATLAS = "res/atlas/weaponicon/weaponicon"

_SAFE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def safe_name(s: str) -> str:
    return _SAFE.sub("_", s) or "_"


def unique_name(used: Dict[str, str], name: str, digest: str, ext: str) -> str:
    """同名不同内容时加内容哈希后缀；同名同内容复用。used: 文件名 -> digest。"""
    base = safe_name(name)
    fn = base + ext
    if used.get(fn) in (None, digest):
        used[fn] = digest
        return fn
    fn = "%s__%s%s" % (base, digest[:8], ext)
    used[fn] = digest
    return fn


def texture_format_name(fmt) -> str:
    """UnityPy 的 m_TextureFormat 可能是枚举或整数；统一成名字（认不出就给 "TextureFormat(n)"）。"""
    if hasattr(fmt, "name"):
        return fmt.name
    try:
        from UnityPy.enums import TextureFormat

        return TextureFormat(int(fmt)).name
    except Exception:
        return "TextureFormat(%s)" % fmt


SRGB_SLOTS = ("_MainTex", "_EmissionMap")
MODEL_FORMAT = 1


def color_space_srgb(tex) -> Optional[bool]:
    """Texture2D 的色彩空间字段：1 为 sRGB，0 为线性；取不到返回 None。"""
    v = getattr(tex, "m_ColorSpace", None)
    if isinstance(v, bool) or v is None:
        return None
    try:
        v = int(v)
    except (TypeError, ValueError):
        return None
    return {1: True, 0: False}.get(v)


def file_sha1(path: str) -> str:
    with open(path, "rb") as f:
        return hashlib.sha1(f.read()).hexdigest()


def build_model_json(motion: int, materials: List[dict], tex_srgb: Dict[str, Optional[bool]],
                     sha1s: Dict[str, str], icon: Optional[str], meshes: Optional[Dict[str, str]] = None,
                     mesh_origins: Optional[Dict[str, str]] = None,
                     locators: Optional[Dict[str, dict]] = None) -> Tuple[dict, List[str]]:
    """生成 model.json 的内容（格式见 modkit/assets/README.md）。

    materials: 每项含 name 与 texture_files（槽 -> 模型目录内文件名或 None）；
    tex_srgb: 文件 -> 贴图对象的 sRGB 标记（None 表示取不到）；sha1s: 文件 -> 内容 sha1；
    meshes: 网格键 -> 模型目录内的 glb 路径；mesh_origins: glb 路径 -> 导出时内容的 sha1（给了才写入对应键）；
    locators: 定位点名 -> {"mesh", "origin", "targets"}（有才写入）。
    返回 (文档, 问题列表)。
    """
    problems: List[str] = []
    mats: Dict[str, dict] = {}
    slots_of: Dict[str, List[str]] = {}
    for m in materials:
        name = m.get("name")
        slots = {k: v for k, v in sorted((m.get("texture_files") or {}).items()) if v}
        if name in mats:
            problems.append("材质名 %r 重复，model.json 只取第一个" % name)
            continue
        mats[name] = {"textures": slots}
        for slot, f in slots.items():
            slots_of.setdefault(f, []).append(slot)
    texs: Dict[str, dict] = {}
    for f in sorted(slots_of):
        srgb = tex_srgb.get(f)
        if srgb is None:
            srgb = any(sl in SRGB_SLOTS for sl in slots_of[f])
            problems.append("贴图 %s 取不到色彩空间字段，按用途推断为 %s" % (f, "sRGB" if srgb else "线性"))
        texs[f] = {"srgb": srgb, "origin": sha1s[f]}
    if icon:
        texs[icon] = {"srgb": True, "origin": sha1s[icon]}
    doc = {"format": MODEL_FORMAT, "motion": int(motion), "icon": icon or None, "materials": mats, "textures": texs}
    if meshes is not None:
        doc["meshes"] = dict(sorted(meshes.items()))
    if mesh_origins is not None:
        doc["mesh_origins"] = dict(sorted(mesh_origins.items()))
    if locators:
        doc["locators"] = dict(sorted(locators.items()))
    return doc, problems


def vec(d: dict, keys: str) -> List[float]:
    return [float(d[k]) for k in keys]


def parse_mono_header(raw: bytes) -> dict:
    """MonoBehaviour 原始字节头：m_GameObject(12) m_Enabled(1+pad3) m_Script(12) m_Name(string, 对齐4)。

    返回 {"script_ref": (file_id, path_id), "name": str, "data_size": 其后序列化数据的字节数, "total": len}。
    """
    p = 12
    enabled = raw[p]
    p += 4
    fid, pid = struct.unpack_from("<iq", raw, p)
    p += 12
    (n,) = struct.unpack_from("<I", raw, p)
    p += 4
    name = raw[p : p + n].decode("utf-8", "replace")
    p += (n + 3) & ~3
    return {"enabled": bool(enabled), "script_ref": (fid, pid), "name": name, "data_size": len(raw) - p, "total": len(raw)}


class Store:
    """按需把包拷到本地缓存并加载；按 PPtr 跨包解析对象。"""

    def __init__(self, idx: Index, cache_dir: str):
        self.idx = idx
        self.cache = cache_dir
        os.makedirs(cache_dir, exist_ok=True)
        self.envs: Dict[str, object] = {}
        self.cab_sf: Dict[str, object] = {}  # 小写 cab -> SerializedFile
        self.cab_bundle: Dict[str, str] = {}
        self.cab_index = {c.lower(): n for n, r in idx.bundles.items() for c in r.get("cabs", ())}
        self.used: List[str] = []
        self.problems: List[str] = []
        self._names: Dict[tuple, str] = {}

    def problem(self, msg: str):
        if msg not in self.problems:
            self.problems.append(msg)

    def load_bundle(self, name: str):
        if name in self.envs:
            return self.envs[name]
        src = os.path.join(self.idx.bundles_dir, name)
        dst = os.path.join(self.cache, name)
        rec = self.idx.bundles[name]
        if not (os.path.exists(dst) and os.path.getsize(dst) == rec["size"]):
            tmp = dst + ".part"
            shutil.copyfile(src, tmp)
            os.replace(tmp, dst)
        env = bundle_mod.open_bundle(dst)
        self.envs[name] = env
        self.used.append(name)
        for cab, sf in env.cabs.items():
            self.cab_sf[cab.lower()] = sf
            self.cab_bundle[cab.lower()] = name
        return env

    def sf_for_cab(self, cab: str):
        cab = cab.lower()
        if cab not in self.cab_sf:
            b = self.cab_index.get(cab)
            if b is None:
                return None
            self.load_bundle(b)
        return self.cab_sf.get(cab)

    def resolve(self, sf, pptr):
        """PPtr(dict 或对象) -> (sf2, ObjectReader) 或 None。"""
        if pptr is None:
            return None
        if isinstance(pptr, dict):
            fid, pid = pptr["m_FileID"], pptr["m_PathID"]
        else:
            fid, pid = pptr.m_FileID, pptr.m_PathID
        if pid == 0:
            return None
        if fid == 0:
            sf2 = sf
        else:
            try:
                ext = sf.externals[fid - 1]
            except IndexError:
                self.problem("外部引用序号越界: file_id=%d (%s)" % (fid, sf.name))
                return None
            cab = ext.path.replace("\\", "/").rstrip("/").split("/")[-1]
            sf2 = self.sf_for_cab(cab)
            if sf2 is None:
                self.problem("缺失的依赖: %s（被 %s 引用，path_id=%d）" % (ext.path, sf.name, pid))
                return None
        obj = sf2.objects.get(pid)
        if obj is None:
            self.problem("对象不存在: %s path_id=%d" % (sf2.name, pid))
            return None
        return sf2, obj

    def name_of(self, sf, pptr) -> Optional[str]:
        r = self.resolve(sf, pptr)
        if r is None:
            return None
        sf2, o = r
        k = (sf2.name, o.path_id)
        if k not in self._names:
            try:
                self._names[k] = o.peek_name() or ""
            except Exception:
                self._names[k] = ""
        return self._names[k]

    def where(self, sf2) -> str:
        return self.cab_bundle.get(sf2.name.lower(), "?")


def get_tree(o):
    return o.read_typetree()


def default_clip_of(tr: dict, clip_names: List[Optional[str]]) -> Optional[str]:
    """AnimatorController 第 0 层的默认状态播放的 clip 名（状态里只有一个 clip 时；混合树等取不到返回 None）。"""
    d = lambda x: x.get("data", x) if isinstance(x, dict) else x  # noqa: E731
    try:
        ctrl = tr["m_Controller"]
        layer = d(ctrl["m_LayerArray"][0])
        sm = d(ctrl["m_StateMachineArray"][layer["m_StateMachineIndex"]])
        state = d(sm["m_StateConstantArray"][sm["m_DefaultState"]])
        nodes = [d(n) for tree in state["m_BlendTreeConstantArray"] for n in d(tree)["m_NodeArray"]]
        if len(nodes) != 1:
            return None
        return clip_names[nodes[0]["m_ClipID"]]
    except (KeyError, IndexError, TypeError):
        return None


class Exporter:
    def __init__(self, model: str, outdir: str, idx: Index, cache_dir: str):
        self.model = str(model)
        self.out = outdir  # 模型目录本身：model.json、textures/、icon.png 在根下，参考资料在 reference/ 下
        self.ref = os.path.join(outdir, "reference")
        self.idx = idx
        self.store = Store(idx, cache_dir)
        self.tex_used: Dict[str, str] = {}
        self.mesh_used: Dict[str, str] = {}
        self.textures: Dict[tuple, dict] = {}
        self.meshes: Dict[tuple, dict] = {}
        self.materials: Dict[tuple, dict] = {}
        self.controllers: Dict[tuple, dict] = {}
        self.clips: Dict[tuple, dict] = {}
        self.prefabs: List[dict] = []
        self.skinned: Dict[tuple, dict] = {}  # mesh key -> {bones:set}
        self.mesh_data: Dict[tuple, Optional[dict]] = {}   # (cab, path_id) -> MeshData（读失败为 None）
        self.mesh_usages: Dict[str, List[dict]] = {}       # "bundle:pathid" -> 用到它的预制体节点
        self.prefab_trees: Dict[str, dict] = {}            # 预制体名 -> 层级树
        self.clip_objs: Dict[tuple, animclip.Clip] = {}    # clip key -> 解码后的曲线
        self.avatar_tos: Dict[int, str] = {}               # Avatar 的 m_TOS（路径哈希 -> 路径）
        self._tos_scanned: set = set()
        self.locators: Dict[str, dict] = {}                # 定位点名 -> model.json 里的 locators 项
        self.locator_info: Dict[str, dict] = {}            # 定位点名 -> 诊断信息（写进 manifest）

    # ---------------------------------------------------------------- 组件
    def describe_component(self, sf, o) -> Optional[dict]:
        st = self.store
        t = o.type.name
        if t in ("Transform", "RectTransform"):
            return None if t == "Transform" else {"type": t}
        try:
            if t == "MeshFilter":
                tr = get_tree(o)
                return {"type": t, "mesh": st.name_of(sf, tr["m_Mesh"]), **self._mesh_ref(sf, tr["m_Mesh"])}
            if t in ("MeshRenderer", "SkinnedMeshRenderer"):
                return self._renderer(sf, o)
            if t == "Animator":
                tr = get_tree(o)
                return {"type": t, "controller": st.name_of(sf, tr["m_Controller"]), "avatar": st.name_of(sf, tr["m_Avatar"]),
                        "enabled": bool(tr.get("m_Enabled", 1)), **self._note_controller(sf, tr["m_Controller"])}
            if t == "MonoBehaviour":
                return self._mono(sf, o)
            if t == "Animation":
                tr = get_tree(o)
                clips = []
                for c in tr.get("m_Animations", []):
                    n = st.name_of(sf, c)
                    clips.append(n)
                    self._note_clip(sf, c)
                return {"type": t, "clips": clips}
        except Exception as e:
            st.problem("组件解析失败 %s path_id=%d: %s: %s" % (t, o.path_id, type(e).__name__, e))
            return {"type": t, "error": "%s: %s" % (type(e).__name__, e)}
        return {"type": t}

    def _mesh_ref(self, sf, pptr) -> dict:
        r = self.store.resolve(sf, pptr)
        if r is None:
            return {}
        sf2, mo = r
        self._note_mesh(sf2, mo)
        return {"mesh_key": "%s:%d" % (self.store.where(sf2), mo.path_id)}

    def _renderer(self, sf, o) -> dict:
        st = self.store
        tr = get_tree(o)
        d = {"type": o.type.name, "enabled": bool(tr.get("m_Enabled", 1)), "materials": []}
        for m in tr.get("m_Materials", []):
            d["materials"].append(st.name_of(sf, m))
            self._note_material(sf, m)
        if o.type.name == "SkinnedMeshRenderer":
            d["mesh"] = st.name_of(sf, tr["m_Mesh"])
            d.update(self._mesh_ref(sf, tr["m_Mesh"]))
            bones = []
            for b in tr.get("m_Bones", []):
                bones.append(self._transform_path(sf, b))
            d["bones"] = bones
            d["root_bone"] = self._transform_path(sf, tr.get("m_RootBone"))
            r = st.resolve(sf, tr["m_Mesh"])
            if r:
                k = (r[0].name, r[1].path_id)
                self.skinned.setdefault(k, {"bones": bones})
                if k in self.meshes:
                    self.meshes[k]["skinned_bones"] = bones
        return d

    def _transform_path(self, sf, pptr) -> Optional[str]:
        """Transform PPtr -> 从其所属预制体根起的路径（用当前正在导出的预制体的路径表）。"""
        r = self.store.resolve(sf, pptr)
        if r is None:
            return None
        sf2, to = r
        return self._cur_paths.get((sf2.name, to.path_id)) if hasattr(self, "_cur_paths") else None

    def _mono(self, sf, o) -> dict:
        st = self.store
        h = parse_mono_header(o.get_raw_data())
        d = {"type": "MonoBehaviour", "name": h["name"], "enabled": h["enabled"], "data_size": h["data_size"], "script": None}
        r = st.resolve(sf, {"m_FileID": h["script_ref"][0], "m_PathID": h["script_ref"][1]})
        if r:
            tr = get_tree(r[1])
            d["script"] = {"class": tr.get("m_ClassName"), "namespace": tr.get("m_Namespace"), "assembly": tr.get("m_AssemblyName")}
        return d

    # ---------------------------------------------------------------- 材质/贴图/网格
    def _note_mesh(self, sf2, mo):
        k = (sf2.name, mo.path_id)
        if k in self.meshes:
            return
        m = mo.read()
        obj = m.export()
        digest = hashlib.sha1(obj.encode("utf-8")).hexdigest()
        fn = unique_name(self.mesh_used, m.m_Name or "mesh_%d" % mo.path_id, digest, ".obj")
        os.makedirs(os.path.join(self.ref, "meshes"), exist_ok=True)
        with open(os.path.join(self.ref, "meshes", fn), "w", encoding="utf-8") as f:
            f.write(obj)
        try:
            self.mesh_data[k] = meshdata.from_unity_mesh(m)
        except Exception as e:
            self.mesh_data[k] = None
            self.store.problem("网格 %s (path_id=%d) 无法读出顶点数据，没有导出 glb: %s: %s" % (m.m_Name, mo.path_id, type(e).__name__, e))
        self.meshes[k] = {
            "name": m.m_Name, "file": "meshes/" + fn, "bundle": self.store.where(sf2), "path_id": mo.path_id,
            "vertex_count": sum(1 for ln in obj.splitlines() if ln.startswith("v ")),
            "submeshes": len(getattr(m, "m_SubMeshes", []) or []),
            "bindpose_count": len(getattr(m, "m_BindPose", []) or []),
            "skinned_bones": self.skinned.get(k, {}).get("bones"),
        }

    def _note_material(self, sf, pptr):
        st = self.store
        r = st.resolve(sf, pptr)
        if r is None:
            return
        sf2, mo = r
        k = (sf2.name, mo.path_id)
        if k in self.materials:
            return
        self.materials[k] = {}  # 占位防重入
        tr = get_tree(mo)
        props = tr.get("m_SavedProperties", {})
        textures = {}
        tex_files = {}
        tex_meta = {}
        for name, env in props.get("m_TexEnvs", []):
            tname = st.name_of(sf2, env["m_Texture"])
            textures[name] = tname
            tex_files[name] = self._note_texture(sf2, env["m_Texture"])
            tex_meta[name] = {"scale": vec(env["m_Scale"], "xy"), "offset": vec(env["m_Offset"], "xy")}
        sh = self._shader_info(sf2, tr["m_Shader"])
        self.materials[k] = {
            "name": tr["m_Name"], "bundle": st.where(sf2), "path_id": mo.path_id, "shader": sh,
            "textures": textures, "texture_files": tex_files, "texture_transform": tex_meta,
            "floats": {n: float(v) for n, v in props.get("m_Floats", [])},
            "colors": {n: vec(c, "rgba") for n, c in props.get("m_Colors", [])},
            "keywords": tr.get("m_ShaderKeywords"), "render_queue": tr.get("m_CustomRenderQueue"),
        }

    def _shader_info(self, sf, pptr) -> dict:
        st = self.store
        fid = pptr["m_FileID"]
        pid = pptr["m_PathID"]
        ext = None
        if fid and fid - 1 < len(sf.externals):
            ext = sf.externals[fid - 1].path
        info = {"path_id": pid, "external_file": ext}
        r = st.resolve(sf, pptr)
        if r is None:
            info["name"] = None
            return info
        sf2, so = r
        name = None
        try:
            s = so.read()
            pf = getattr(s, "m_ParsedForm", None)
            name = getattr(pf, "m_Name", None) or None
        except Exception as e:
            st.problem("shader 解析失败 path_id=%d: %s" % (pid, e))
        if not name:
            name = so.peek_name() or None
        info["name"] = name
        info["bundle"] = st.where(sf2)
        return info

    def _note_texture(self, sf, pptr):
        """导出一张贴图并返回它的文件名（相对模型目录）；失败或空引用返回 None。"""
        r = self.store.resolve(sf, pptr)
        if r is None:
            return None
        sf2, to = r
        k = (sf2.name, to.path_id)
        if k in self.textures:
            return self.textures[k].get("file")
        self.textures[k] = {}
        try:
            t = to.read()
            img = t.image
            digest = hashlib.sha1(img.tobytes() + str(img.size).encode()).hexdigest()
            fn = unique_name(self.tex_used, t.m_Name or "tex_%d" % to.path_id, digest, ".png")
            os.makedirs(os.path.join(self.out, "textures"), exist_ok=True)
            img.save(os.path.join(self.out, "textures", fn))
            self.textures[k] = {"name": t.m_Name, "file": "textures/" + fn, "width": t.m_Width, "height": t.m_Height,
                                "format": texture_format_name(t.m_TextureFormat),
                                "mip_count": getattr(t, "m_MipCount", None), "bundle": self.store.where(sf2),
                                "path_id": to.path_id, "sha1": digest, "srgb": color_space_srgb(t)}
        except Exception as e:
            self.store.problem("贴图导出失败 path_id=%d: %s: %s" % (to.path_id, type(e).__name__, e))
            self.textures[k] = {"name": to.peek_name(), "error": str(e), "path_id": to.path_id}
        return self.textures[k].get("file")

    # ---------------------------------------------------------------- 动画
    def _note_controller(self, sf, pptr) -> dict:
        st = self.store
        r = st.resolve(sf, pptr)
        if r is None:
            return {}
        sf2, co = r
        k = (sf2.name, co.path_id)
        if k not in self.controllers:
            self.controllers[k] = {}
            try:
                self.controllers[k] = self._controller_info(sf2, co)
            except Exception as e:
                st.problem("AnimatorController 解析失败 path_id=%d: %s: %s" % (co.path_id, type(e).__name__, e))
                self.controllers[k] = {"type": co.type.name, "name": co.peek_name(), "error": str(e)}
        return {"controller_key": "%s:%d" % (st.where(sf2), co.path_id), "controller_type": co.type.name}

    def _controller_info(self, sf, co) -> dict:
        st = self.store
        tr = get_tree(co)
        d = {"type": co.type.name, "name": tr.get("m_Name"), "bundle": st.where(sf), "path_id": co.path_id}
        if co.type.name == "AnimatorOverrideController":
            d["base_controller"] = st.name_of(sf, tr["m_Controller"])
            self._note_controller(sf, tr["m_Controller"])
            base = st.resolve(sf, tr["m_Controller"])
            d["base_controller_key"] = "%s:%d" % (st.where(base[0]), base[1].path_id) if base else None
            ov = []
            for c in tr.get("m_Clips", []):
                ov.append({"original": st.name_of(sf, c["m_OriginalClip"]), "override": st.name_of(sf, c["m_OverrideClip"])})
                self._note_clip(sf, c["m_OriginalClip"])
                self._note_clip(sf, c["m_OverrideClip"])
            d["overrides"] = ov
            if base:
                base_info = self.controllers.get((base[0].name, base[1].path_id)) or {}
                dc = base_info.get("default_clip")
                d["default_clip"] = next((o["override"] for o in ov if o["original"] == dc and o["override"]), dc)
            return d
        clips = []
        for c in tr.get("m_AnimationClips", []):
            clips.append(st.name_of(sf, c))
            self._note_clip(sf, c)
        d["clips"] = clips
        d["layers"] = self._layers(tr)
        d["default_clip"] = default_clip_of(tr, clips)
        return d

    @staticmethod
    def _layers(tr: dict) -> list:
        """层与状态名（m_TOS 把名字哈希还原成字符串）；取不到的部分留空。"""
        tos = {int(h): n for h, n in tr.get("m_TOS", [])}
        ctrl = tr.get("m_Controller", {})
        out = []
        sms = ctrl.get("m_StateMachineArray", [])
        for layer in ctrl.get("m_LayerArray", []):
            ld = layer.get("data", layer)
            entry = {"name": tos.get(ld.get("m_Binding"), None) or tos.get(ld.get("m_NameID"), None), "states": []}
            idx = ld.get("m_StateMachineIndex")
            if idx is not None and 0 <= idx < len(sms):
                for s in sms[idx].get("data", sms[idx]).get("m_StateConstantArray", []):
                    sd = s.get("data", s)
                    entry["states"].append(tos.get(sd.get("m_NameID"), "hash:%s" % sd.get("m_NameID")))
            out.append(entry)
        return out

    def _note_clip(self, sf, pptr):
        st = self.store
        r = st.resolve(sf, pptr)
        if r is None:
            return
        sf2, ao = r
        k = (sf2.name, ao.path_id)
        if k in self.clips:
            return
        self.clips[k] = {}
        try:
            tr = get_tree(ao)
            mc = tr.get("m_MuscleClip", {})
            length = mc.get("m_StopTime")
            self.clips[k] = {"name": tr.get("m_Name"), "legacy": bool(tr.get("m_Legacy")), "length": length,
                             "sample_rate": tr.get("m_SampleRate"), "wrap_mode": tr.get("m_WrapMode"),
                             "bundle": st.where(sf2), "path_id": ao.path_id}
            self._scan_avatars(sf2)
            self.clip_objs[k] = animclip.decode_clip(tr)
        except Exception as e:
            st.problem("AnimationClip 解析失败 path_id=%d: %s: %s" % (ao.path_id, type(e).__name__, e))
            self.clips[k] = {"name": ao.peek_name(), "error": str(e), "path_id": ao.path_id}

    def _scan_avatars(self, sf2):
        if sf2.name in self._tos_scanned:
            return
        self._tos_scanned.add(sf2.name)
        for o in sf2.objects.values():
            if o.type.name == "Avatar":
                for h, p in get_tree(o).get("m_TOS", []):
                    self.avatar_tos[int(h) & 0xFFFFFFFF] = p

    def export_animations(self) -> None:
        """每个 clip 写成 reference/animations/<名>.anim，并把文件名、绑定数、覆盖的路径补进 clip 概况。"""
        adir = os.path.join(self.ref, "animations")
        os.makedirs(adir, exist_ok=True)
        cands = set()
        for tree in self.prefab_trees.values():
            cands.update(animclip.candidate_paths_from_tree(tree))
        used: Dict[str, str] = {}
        for k, clip in self.clip_objs.items():
            info = self.clips.get(k)
            if not info:
                continue
            try:
                animclip.resolve_paths(clip, cands, self.avatar_tos)
                text, skipped = animclip.write_anim(clip)
                fname = unique_name(used, animclip.anim_file_stem(clip.name), str(k[1]), ".anim")
                with open(os.path.join(adir, fname), "w", encoding="utf-8", newline="\n") as f:
                    f.write(text)
                info.update(file="animations/" + fname, **animclip.clip_summary(clip))
                if skipped or clip.unsupported:
                    info["not_exported"] = skipped + clip.unsupported
            except Exception as e:
                self.store.problem("clip %s 导出 .anim 失败: %s: %s" % (clip.name, type(e).__name__, e))

    # ---------------------------------------------------------------- 预制体
    @staticmethod
    def _lookup_container(env, container_path: str):
        """自己读 AssetBundle 对象的 m_Container（不用 env.container：它会为外部引用在当前目录里满盘搜索文件）。"""
        for cab, sf in env.cabs.items():
            for o in sf.objects.values():
                if o.type.name == "AssetBundle":
                    for path, info in get_tree(o)["m_Container"]:
                        if path == container_path:
                            return sf, info["asset"]["m_PathID"]
        raise KeyError("container 中没有 %s" % container_path)

    def export_prefab(self, res_path: str, container_path: str, bundle_name: str) -> dict:
        st = self.store
        env = st.load_bundle(bundle_name)
        sf, root_pid = self._lookup_container(env, container_path)
        root_go = sf.objects[root_pid]
        # 收集该预制体的 GameObject / Transform（沿 Transform 树）
        gos, trs = {}, {}
        key = lambda o: (sf.name, o.path_id)  # noqa: E731
        go_tree = get_tree(root_go)
        root_tid = None
        for c in go_tree["m_Component"]:
            co = sf.objects[c["component"]["m_PathID"]]
            if co.type.name in ("Transform", "RectTransform"):
                root_tid = co.path_id
        comp_objs: Dict[int, object] = {}
        stack = [root_tid]
        while stack:
            tid = stack.pop()
            if tid in trs:
                continue
            to = sf.objects[tid]
            tt = get_tree(to)
            go = sf.objects[tt["m_GameObject"]["m_PathID"]]
            gt = get_tree(go)
            comps = []
            for c in gt["m_Component"]:
                cid = c["component"]["m_PathID"]
                comps.append(cid)
                comp_objs[cid] = sf.objects[cid]
            trs[tid] = {"go": go.path_id, "father": tt["m_Father"]["m_PathID"] or None,
                        "children": [ch["m_PathID"] for ch in tt["m_Children"]],
                        "pos": vec(tt["m_LocalPosition"], "xyz"), "rot": vec(tt["m_LocalRotation"], "xyzw"),
                        "scale": vec(tt["m_LocalScale"], "xyz")}
            gos[go.path_id] = {"name": gt["m_Name"], "active": gt["m_IsActive"], "layer": gt["m_Layer"], "tag": gt["m_Tag"],
                               "components": [c for c in comps if c != tid]}
            stack.extend(trs[tid]["children"])
        paths_ = hierarchy.transform_paths(root_tid, trs, gos)
        self._cur_paths = {(sf.name, tid): p for tid, p in paths_.items()}
        tree = hierarchy.build_hierarchy(root_tid, trs, gos, lambda cid: self.describe_component(sf, comp_objs[cid]))
        doc = {"resource_path": res_path, "container_path": container_path, "bundle": bundle_name, "root_go_path_id": root_go.path_id,
               "node_count": hierarchy.count_nodes(tree), "root": tree}
        name = tree["name"]  # 根节点原大小写（路径是小写的）
        self.prefab_trees[name] = tree
        for node in hierarchy.walk(tree):
            for comp in node["components"]:
                if comp.get("mesh_key"):
                    self.mesh_usages.setdefault(comp["mesh_key"], []).append(
                        {"prefab": name, "node": node["path"], "renderer": comp["type"],
                         "bones": comp.get("bones"), "root_bone": comp.get("root_bone")})
        os.makedirs(os.path.join(self.ref, "prefabs"), exist_ok=True)
        with open(os.path.join(self.ref, "prefabs", safe_name(name) + ".json"), "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
        return {"name": name, "resource_path": res_path, "bundle": bundle_name, "file": "prefabs/%s.json" % safe_name(name),
                "node_count": doc["node_count"], "summary": hierarchy.summarize(tree, 2)}

    # ---------------------------------------------------------------- 网格 glb
    def _idle_clip(self, animator: dict):
        """Animator 的 controller 默认状态播放的 clip（解码后的曲线）；取不到返回 None。"""
        ck = animator.get("controller_key")
        info = next((v for v in self.controllers.values()
                     if v and "%s:%d" % (v.get("bundle"), v.get("path_id")) == ck), None)
        name = info.get("default_clip") if info else None
        return next((c for c in self.clip_objs.values() if c.name == name), None) if name else None

    def export_glbs(self) -> Tuple[Dict[str, str], Dict[str, str], Dict[str, dict]]:
        """每个网格写一个 meshes/<键>.glb。返回 (键 -> glb 相对路径, glb 路径 -> sha1, 键 -> manifest 记录)。

        定位点（muzzle 等）同时写进对应 glb 的 `locator_<名字>` 节点，换算关系存在 self.locators（写进 model.json）。
        """
        self.locators: Dict[str, dict] = {}
        st = self.store
        groups: Dict[str, dict] = {}    # 内容哈希 -> 汇总（同内容的多个对象并成一个）
        for k, rec in self.meshes.items():
            md = self.mesh_data.get(k)
            if not rec or md is None:
                continue
            mkey = "%s:%d" % (rec["bundle"], rec["path_id"])
            g = groups.setdefault(meshdata.digest(md), {"md": md, "name": rec["name"], "mkeys": [], "recs": []})
            g["mkeys"].append(mkey)
            g["recs"].append(rec)
        entries = []
        for dg, g in groups.items():
            usages = [u for mk in g["mkeys"] for u in self.mesh_usages.get(mk, [])]
            g["usages"] = usages
            entries.append({"id": dg, "name": g["name"], "skinned": bool(g["md"]["bones"]),
                            "in_main": any(u["prefab"] == self.model for u in usages),
                            "prefabs": sorted({u["prefab"] for u in usages})})
        keys = meshdata.assign_mesh_keys(entries)
        files: Dict[str, str] = {}
        origins: Dict[str, str] = {}
        records: Dict[str, dict] = {}
        os.makedirs(os.path.join(self.out, "meshes"), exist_ok=True)
        for dg, g in groups.items():
            key = keys[dg]
            md = dict(g["md"])
            skeleton = None
            if md["bones"]:
                # 骨架取自第一人称预制体（名字等于外形号）里的渲染器，没有就取任一用到它的预制体
                skinned_uses = [u for u in g["usages"] if u.get("bones")]
                skinned_uses.sort(key=lambda u: (u["prefab"] != self.model, u["prefab"]))
                use = skinned_uses[0] if skinned_uses else None
                paths_ = list(use["bones"]) if use else []
                if len(paths_) != len(md["bones"]):
                    st.problem("网格 %s：渲染器的骨骼数 %d 与 bindpose 数 %d 不一致，骨骼节点平铺在场景根下"
                               % (key, len(paths_), len(md["bones"])))
                    paths_ = [None] * len(md["bones"])
                    use = None
                if use:
                    skeleton = hierarchy.skeleton_from_prefab(self.prefab_trees[use["prefab"]], paths_)
                names = []
                for i, p in enumerate(paths_):
                    names.append(p.rsplit("/", 1)[-1] if p else "bone_%d" % i)
                md["bones"] = [{"name": n, "bindpose": b["bindpose"]} for n, b in zip(names, md["bones"])]
                if len(set(names)) != len(names):
                    st.problem("网格 %s 的骨骼名有重复（%s），加载时按名字对应骨骼会有歧义" % (key, ", ".join(sorted({n for n in names if names.count(n) > 1}))))
            rel = "meshes/%s.glb" % safe_name(key)
            found = {}
            try:
                found = locmod.compute_mesh_locators(
                    self.prefab_trees, g["usages"], [b["bindpose"] for b in md["bones"]] if md["bones"] else None,
                    self._idle_clip, self.model)
            except Exception as e:
                st.problem("网格 %s 的定位点计算失败: %s: %s" % (key, type(e).__name__, e))
            for lname, loc in found.items():
                if lname in self.locators:
                    st.problem("定位点名 %s 在多张网格里重复，只保留第一张（%s）" % (lname, self.locators[lname]["mesh"]))
                    continue
                if loc["spread"] > 1e-3:
                    st.problem("定位点 %s 在各预制体换到网格空间后相差 %.4f（应基本重合）" % (lname, loc["spread"]))
                r7 = lambda v: [round(x, 7) for x in v]  # noqa: E731
                self.locators[lname] = {
                    "mesh": key, "origin": r7(loc["origin"]),
                    "targets": [{"node": t["node"], "local": r7(t["local"]), "matrix": r7(t["matrix"])} for t in loc["targets"]]}
                self.locator_info[lname] = {"spread": loc["spread"], "targets": [
                    {"node": t["node"], "mesh_position": t["mesh_position"], "pose": t["pose"]} for t in loc["targets"]]}
            data = glb.mesh_to_glb(md, skeleton, {n: self.locators[n]["origin"] for n in found if n in self.locators
                                                  and self.locators[n]["mesh"] == key})
            with open(os.path.join(self.out, rel), "wb") as f:
                f.write(data)
            files[key] = rel
            origins[rel] = hashlib.sha1(data).hexdigest()
            for rec in g["recs"]:
                rec["key"] = key
                rec["glb"] = rel
            records[key] = {"mesh": g["name"], "glb": rel, "skinned": bool(md["bones"]), "vertex_count": len(md["positions"]),
                            "triangle_count": sum(len(s) // 3 for s in md["submeshes"]),
                            "bones": [b["name"] for b in md["bones"]],
                            "usages": [{k: u[k] for k in ("prefab", "node", "renderer")} for u in g["usages"]]}
        return files, origins, dict(sorted(records.items()))

    # ---------------------------------------------------------------- 图标
    def export_icon(self) -> Optional[dict]:
        b = self.idx.path_to_bundle.get(ICON_ATLAS)
        if b is None:
            self.store.problem("索引中没有图标图集 %s" % ICON_ATLAS)
            return None
        env = self.store.load_bundle(b)
        hits = [o for o in env.objects if o.type.name == "Sprite" and o.peek_name() == self.model]
        if not hits:
            self.store.problem("图标图集 %s 中没有名为 %s 的子图" % (b, self.model))
            return None
        s = hits[0].read()
        img = s.image
        img.save(os.path.join(self.out, "icon.png"))
        info = {"file": "icon.png", "bundle": b, "sprite_path_id": hits[0].path_id, "size": list(img.size),
                "sprite_rect": [s.m_Rect.x, s.m_Rect.y, s.m_Rect.width, s.m_Rect.height]}
        if len(hits) > 1:
            self.store.problem("图标图集中有 %d 个名为 %s 的子图，取第一个" % (len(hits), self.model))
        return info

    # ---------------------------------------------------------------- 总控
    def run(self) -> dict:
        m = self.model
        idx = self.idx
        os.makedirs(self.out, exist_ok=True)
        entries = idx.entries_in_dir(WEAPON_DIR % m) + idx.entries_in_dir(ART_DIR % m)
        res_entries = idx.entries_in_dir(WEAPON_DIR % m)
        if not res_entries:
            raise SystemExit("索引里没有 %s 下的资源（先运行 index？外形号是否存在？）" % (WEAPON_DIR % m))
        resources = []
        for norm, raw, b in entries:
            resources.append({"path": norm, "container_path": raw, "bundle": b})
        prefab_results = []
        seen = set()
        for norm, raw, b in res_entries:
            if (norm, b) in seen:
                continue
            seen.add((norm, b))
            try:
                prefab_results.append(self.export_prefab(norm, raw, b))
            except Exception as e:
                self.store.problem("预制体导出失败 %s: %s: %s" % (norm, type(e).__name__, e))
                traceback.print_exc()
        icon = None
        try:
            icon = self.export_icon()
        except Exception as e:
            self.store.problem("图标导出失败: %s: %s" % (type(e).__name__, e))
        return self.write_outputs(resources, prefab_results, icon)

    def write_outputs(self, resources, prefab_results, icon) -> dict:
        st = self.store
        self.export_animations()
        mats = [v for v in self.materials.values() if v]
        with open(os.path.join(self.ref, "materials.json"), "w", encoding="utf-8") as f:
            json.dump({"materials": mats}, f, ensure_ascii=False, indent=1)
        ctrls = [v for v in self.controllers.values() if v]
        clips = [v for v in self.clips.values() if v]
        with open(os.path.join(self.ref, "animations.json"), "w", encoding="utf-8") as f:
            json.dump({"controllers": ctrls, "clips": clips}, f, ensure_ascii=False, indent=1)
        main_bundles = sorted({r["bundle"] for r in resources})
        declared_deps = sorted({d for b in main_bundles for d in self.idx.deps_of(b)}, key=lambda s: (len(s), s))
        icon_file = icon["file"] if icon else None
        files = {f for m in mats for f in (m.get("texture_files") or {}).values() if f}
        tex_srgb = {v["file"]: v.get("srgb") for v in self.textures.values() if v and v.get("file")}
        sha1s = {f: file_sha1(os.path.join(self.out, f)) for f in sorted(files | ({icon_file} if icon_file else set()))}
        mesh_files, mesh_origins, mesh_records = self.export_glbs()
        model_doc, model_problems = build_model_json(int(self.model), mats, tex_srgb, sha1s, icon_file,
                                                     meshes=mesh_files, mesh_origins=mesh_origins, locators=self.locators)
        st.problems.extend(model_problems)
        with open(os.path.join(self.out, "model.json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump(model_doc, f, ensure_ascii=False, indent=2)
            f.write("\n")
        manifest = {
            "model": self.model,
            "bundles_used": sorted(st.used, key=lambda s: (len(s), s)),
            "bundles_dir": self.idx.bundles_dir,
            "declared_dependencies": declared_deps,
            "resources_in_dirs": resources,
            "prefabs": prefab_results,
            "icon": icon,
            "textures": [v for v in self.textures.values() if v],
            "meshes": [v for v in self.meshes.values() if v],
            "mesh_keys": mesh_records,
            "locators": self.locator_info,
            "materials": [{"name": v["name"], "shader": (v["shader"] or {}).get("name"), "file": "materials.json"} for v in mats],
            "controllers": [{"name": v.get("name"), "type": v.get("type"), "bundle": v.get("bundle")} for v in ctrls],
            "clips": [{"name": v.get("name"), "legacy": v.get("legacy"), "length": v.get("length"), "bundle": v.get("bundle")} for v in clips],
            "problems": st.problems,
        }
        with open(os.path.join(self.ref, "manifest.json"), "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=1)
        return manifest


def run(model: str, outdir: str, index_path: str, cache_dir: str) -> int:
    """outdir 就是模型目录本身。"""
    if not os.path.exists(index_path):
        print("没有索引 %s，请先运行 index" % index_path, file=sys.stderr)
        return 1
    idx = Index.load(index_path)
    ex = Exporter(model, outdir, idx, cache_dir)
    man = ex.run()
    print("导出到 %s（参考资料在 reference/）" % ex.out)
    print("  预制体 %d  网格 %d  贴图 %d  材质 %d  controller %d  clip %d  问题 %d" % (
        len(man["prefabs"]), len(man["meshes"]), len(man["textures"]), len(man["materials"]),
        len(man["controllers"]), len(man["clips"]), len(man["problems"])))
    for p in man["problems"]:
        print("  ! " + p)
    return 0
