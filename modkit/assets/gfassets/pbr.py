"""构建期的 PBR 贴图转换：任意常见来源的贴图 -> 游戏角色 shader 的槽（只依赖 Pillow，构建描述交给 Unity 之前跑）。

游戏角色 shader（M1/Character、M1/TempCharacter）的前向 pass 只采样两张贴图（data468 反汇编，modkit/docs/character_shader_interface.md）：
  _MainTex      底色（sRGB）
  _OcclusionMap 打包贴图（线性）：R 金属度、G 遮蔽、B 自发光遮罩、A 光滑度；关键字 _METALLICSPECGLOSSMAP + _OCCLUSIONMAP（自发光另开 _EMISSION）
  （TempCharacter 另有 _BumpMap 法线；M1/Character 没有法线贴图槽）
_MetallicGlossMap / _EmissionMap 不被采样：原版材质把同一张打包贴图同时接在 _OcclusionMap 与 _MetallicGlossMap 上。
规则（槽名 / 通道 / 关键字）读 sdk/gfmod_sdk/data/material_rules.json 的 packed_map，与加载器同一份。

支持的来源（按构建描述里的槽名或文件名识别，大小写、下划线不敏感）：
  底色    _MainTex _BaseMap _BaseColorMap _BaseColor _Albedo _AlbedoMap _Diffuse _DiffuseMap _MainTexture _Color / 文件名 basecolor albedo diffuse color col _c
  金属度  _Metallic _Metalness _MetallicMap / metallic metalness metal _m
  粗糙度  _Roughness _RoughnessMap / roughness rough _r        （取反成光滑度）
  光滑度  _Smoothness _Glossiness _Gloss _GlossMap / smoothness gloss glossiness
  高光    _Specular _SpecGlossMap _SpecularMap / specular spec  （高光工作流：亮度当光滑度的近似、金属度 0，给提示）
  法线    _BumpMap _NormalMap _Normal _Bump / normal nrm _n      （OpenGL 约定；DirectX 的绿通道取反：声明 normal_green 或文件名带 dx / directx）
  遮蔽    _OcclusionMap _AO _Occlusion _AmbientOcclusion / ao occlusion
  自发光  _EmissionMap _Emission _Emissive _EmissiveColorMap / emission emissive glow _e   （转成 B 遮罩：亮度归一化；颜色取底色，给提示）
  打包    _MetallicGlossMap（Unity：R 金属、A 光滑）、_ORM / orm（R 遮蔽 G 粗糙 B 金属）、_MRA / mra（R 金属 G 粗糙 B 遮蔽）、_MaskMap / mask（HDRP：R 金属 G 遮蔽 A 光滑）

用法：
  python3 -m gfassets.pbr convert <构建描述.json> [--shader character|tempcharacter]   就地改写 materials[]（技能手 _build.json 或身体规格 body.json），打包贴图写在描述旁边
  python3 -m gfassets.pbr inspect <构建描述.json>                                       只列出每个材质识别到的来源与会做的转换
"""
from __future__ import annotations

import argparse
import json
import os
import re
from typing import Dict, List, Optional, Tuple

RULES_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "sdk", "gfmod_sdk", "data", "material_rules.json")

def _load_rules() -> dict:
    with open(RULES_PATH, encoding="utf-8") as f:
        return json.load(f)


_RULES = _load_rules()
# 来源 -> 规范的种类（material_rules.json 的 pbr_sources）。槽名 / 文件名都先规范化（小写、去掉 _ - 空格 .）再匹配
SLOT_KINDS = _RULES["pbr_sources"]["kinds"]
FILE_SUFFIX = _RULES["pbr_sources"]["file_suffix"]


def rules() -> dict:
    return _RULES


def _norm(s: str) -> str:
    return re.sub(r"[_\-\s.]", "", s.lower())


def kind_of(slot: str, file: str = "") -> Optional[str]:
    """一个贴图的种类：先看槽名，再看文件名（stem 的末段 / 关键词）。认不出返回 None。"""
    n = _norm(slot)
    for kind, names in SLOT_KINDS.items():
        if n in names:
            return kind
    stem = os.path.splitext(os.path.basename(file or ""))[0].lower()
    parts = re.split(r"[_\-\s.]", stem)
    for kind, names in SLOT_KINDS.items():
        if any(p in names for p in parts):
            return kind
    if parts and parts[-1] in FILE_SUFFIX:
        return FILE_SUFFIX[parts[-1]]
    return None


def classify(textures: Dict[str, str]) -> Tuple[Dict[str, str], List[str]]:
    """{槽或名字: 文件} -> ({种类: 文件}, 认不出的槽)。同一种出现两次取先出现的。"""
    out, unknown = {}, []
    for slot, f in textures.items():
        k = kind_of(slot, f)
        if k is None:
            unknown.append(slot)
        elif k not in out:
            out[k] = f
    return out, unknown


def _open(path, mode):
    from PIL import Image
    return Image.open(path).convert(mode)


def _channel(img, idx):
    return img.split()[idx]


def _luma(img):
    return img.convert("L")


def _resize(img, size):
    from PIL import Image
    return img if img.size == size else img.resize(size, Image.BILINEAR)


def _invert(ch):
    from PIL import ImageOps
    return ImageOps.invert(ch)


def _const(size, v):
    from PIL import Image
    return Image.new("L", size, int(round(max(0.0, min(1.0, v)) * 255)))


def convert(textures: Dict[str, str], src_dir: str, out_dir: str, name: str, shader: str = "character",
            normal_green: Optional[str] = None, smoothness: float = 0.5) -> dict:
    """一个材质的转换。textures：{槽或名字: 文件（相对 src_dir）}。返回
    {"textures": {规范槽: 文件（相对 out_dir）}, "floats": {...}, "keywords": [...], "converted": [...], "notes": [...]}。
    没有金属 / 粗糙 / 光滑 / 遮蔽 / 自发光来源时不生成打包贴图（运行时按材质预设写 _Metallic / _Glossiness）。"""
    from PIL import Image
    r = rules()["packed_map"]
    kinds, unknown = classify(textures)
    res = {"textures": {}, "floats": {}, "keywords": [], "converted": [], "notes": []}
    for u in unknown:
        res["notes"].append("材质 %s：认不出贴图 %s（%s）的用途，没有用" % (name, u, textures[u]))
    path = lambda k: os.path.join(src_dir, kinds[k])
    if "base" in kinds:
        res["textures"]["_MainTex"] = kinds["base"]
    else:
        res["notes"].append("材质 %s：没有底色贴图，游戏里是纯 _Color 色（缺省白色）" % name)
    data_kinds = {"metallic", "roughness", "smoothness", "specular", "occlusion", "emission", "metallicgloss", "orm", "mra", "mask"}
    # TempCharacter 只有和打包贴图一起的法线变体（_EMISSION + _METALLICSPECGLOSSMAP + _NORMALMAP + _OCCLUSIONMAP + _RECEIVE_SHADOWS_OFF）：有法线就也出一张打包贴图
    want_packed = bool(kinds.keys() & data_kinds) or (shader == "tempcharacter" and "normal" in kinds)
    if want_packed:
        imgs = {k: _open(path(k), "RGBA") for k in kinds if k in data_kinds}
        sizes = [im.size for im in imgs.values()] or [Image.open(path("normal")).size]
        size = max(sizes, key=lambda s: s[0] * s[1])
        imgs = {k: _resize(im, size) for k, im in imgs.items()}
        metal = rough = smooth = occ = emis = None
        if "metallicgloss" in imgs:
            metal, smooth = _channel(imgs["metallicgloss"], 0), _channel(imgs["metallicgloss"], 3)
            res["converted"].append("%s:_MetallicGlossMap(R 金属 A 光滑)" % name)
        if "mask" in imgs:
            metal, occ, smooth = _channel(imgs["mask"], 0), _channel(imgs["mask"], 1), _channel(imgs["mask"], 3)
            res["converted"].append("%s:MaskMap(R 金属 G 遮蔽 A 光滑)" % name)
        if "orm" in imgs:
            occ, rough, metal = _channel(imgs["orm"], 0), _channel(imgs["orm"], 1), _channel(imgs["orm"], 2)
            res["converted"].append("%s:ORM(R 遮蔽 G 粗糙 B 金属)" % name)
        if "mra" in imgs:
            metal, rough, occ = _channel(imgs["mra"], 0), _channel(imgs["mra"], 1), _channel(imgs["mra"], 2)
            res["converted"].append("%s:MRA(R 金属 G 粗糙 B 遮蔽)" % name)
        if "metallic" in imgs:
            metal = _luma(imgs["metallic"])
            res["converted"].append("%s:metallic->R" % name)
        if "roughness" in imgs:
            rough = _luma(imgs["roughness"])
        if "smoothness" in imgs:
            smooth = _luma(imgs["smoothness"])
            res["converted"].append("%s:smoothness->A" % name)
        if rough is not None and smooth is None:
            smooth = _invert(rough)
            res["converted"].append("%s:roughness->A(1-粗糙)" % name)
        if "specular" in imgs and smooth is None:
            smooth = _luma(imgs["specular"])
            res["converted"].append("%s:specular->A(亮度近似)" % name)
            res["notes"].append("材质 %s：高光工作流的贴图按亮度近似成光滑度、金属度 0；有金属度 / 粗糙度贴图的话用它们更准" % name)
        if "occlusion" in imgs:
            occ = _luma(imgs["occlusion"])
            res["converted"].append("%s:occlusion->G" % name)
        if "emission" in imgs:
            lum = _luma(imgs["emission"])
            hi = max(lum.getextrema()[1], 1)
            emis = lum.point(lambda v: int(round(v * 255.0 / hi)))
            res["converted"].append("%s:emission->B(亮度遮罩)" % name)
            res["notes"].append("材质 %s：游戏角色 shader 的自发光 = 底色 × 遮罩（B 通道）× _EmissionColor.b，自发光贴图自己的颜色不保留" % name)
            res["keywords"].append("_EMISSION")
            res["floats"]["_EmissionColor"] = [1.0, 1.0, 1.0, 1.0]
        packed = Image.merge("RGBA", (metal or _const(size, 0.0), occ or _const(size, 1.0), emis or _const(size, 0.0),
                                       smooth or _const(size, smoothness)))
        fname = "%s_packed.png" % re.sub(r"[^A-Za-z0-9_\-]", "_", name)
        packed.save(os.path.join(out_dir, fname))
        res["textures"][r["slot"]] = fname
        res["textures"][r["mirror_slot"]] = fname
        res["keywords"] = list(r["keywords"]) + res["keywords"]
        res["floats"][r["gloss_scale"]] = 1.0
        res["floats"][r["occlusion_strength"]] = 1.0 if occ is not None else 0.0
    if "normal" in kinds:
        if shader == "tempcharacter":
            nf = kinds["normal"]
            green = normal_green or ("directx" if re.search(r"(^|[_\-.])(dx|directx)([_\-.]|$)", os.path.basename(nf).lower()) else "opengl")
            if green == "directx":
                im = _open(os.path.join(src_dir, nf), "RGB")
                rr, gg, bb = im.split()
                fixed = Image.merge("RGB", (rr, _invert(gg), bb))
                nf = "%s_normal_gl.png" % re.sub(r"[^A-Za-z0-9_\-]", "_", name)
                fixed.save(os.path.join(out_dir, nf))
                res["converted"].append("%s:normal(DirectX->OpenGL 绿通道取反)" % name)
            res["textures"]["_BumpMap"] = nf
            res["keywords"].append("_NORMALMAP")
        else:
            res["notes"].append("材质 %s：M1/Character 没有法线贴图槽（只有 M1/TempCharacter 有），法线贴图不用；细节请烘进底色或网格" % name)
    return res


# ---------------------------------------------------------------- 构建描述（技能手 _build.json 的 materials[].textures 是字典；身体规格 body.json 的 texture + textures[{slot, file}]）

def _desc_materials(d: dict):
    mats = d.get("materials") or ([d["material"]] if d.get("material") else [])
    for m in mats:
        if isinstance(m.get("textures"), dict) or "texture" not in m and not isinstance(m.get("textures"), list):
            yield m, "dict"
        else:
            yield m, "list"


def _get_textures(m: dict, form: str) -> Dict[str, str]:
    if form == "dict":
        return dict(m.get("textures") or {})
    t = {}
    if m.get("texture"):
        t["_MainTex"] = m["texture"]
    for x in m.get("textures") or []:
        t[x["slot"]] = x["file"]
    return t


def _set(m: dict, form: str, res: dict):
    if form == "dict":
        m["textures"] = dict(res["textures"])
        floats = dict(m.get("floats") or {})
        colors = dict(m.get("colors") or {})
        for k, v in res["floats"].items():
            (colors if isinstance(v, list) else floats)[k] = v
        m["floats"], m["colors"] = floats, colors
        m["keywords"] = sorted(set(m.get("keywords") or []) | set(res["keywords"]))
    else:
        t = dict(res["textures"])
        m["texture"] = t.pop("_MainTex", m.get("texture"))
        m["textures"] = [{"slot": k, "file": v} for k, v in sorted(t.items())]
        fl = {x["name"]: x["value"] for x in m.get("floats") or []}
        co = {x["name"]: x["value"] for x in m.get("colors") or []}
        for k, v in res["floats"].items():
            (co if isinstance(v, list) else fl)[k] = v
        m["floats"] = [{"name": k, "value": v} for k, v in sorted(fl.items())]
        m["colors"] = [{"name": k, "value": v} for k, v in sorted(co.items())]
        m["keywords"] = sorted(set(m.get("keywords") or []) | set(res["keywords"]))


def convert_desc(path: str, shader: str = "character", normal_green: Optional[str] = None, write: bool = True) -> List[dict]:
    """就地改写构建描述里每个材质的贴图槽（打包贴图写在描述旁边）。返回每个材质的转换结果。"""
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    base = os.path.dirname(os.path.abspath(path))
    out = []
    for m, form in _desc_materials(d):
        if str(m.get("shader", "")).startswith("GFMod/"):
            continue                          # 注册的 mod 自带 shader：作者自己的属性，不转
        tex = _get_textures(m, form)
        sh = shader
        if "TempCharacter" in str(m.get("shader", "")):
            sh = "tempcharacter"
        res = convert(tex, base, base, m.get("name", "material"), shader=sh, normal_green=normal_green or m.get("normal_green"))
        res["name"] = m.get("name")
        out.append(res)
        if write:
            _set(m, form, res)
    if write:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m gfassets.pbr")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for c in ("convert", "inspect"):
        p = sub.add_parser(c)
        p.add_argument("desc")
        p.add_argument("--shader", choices=("character", "tempcharacter"), default="character")
        p.add_argument("--normal-green", choices=("opengl", "directx"))
    a = ap.parse_args(argv)
    results = convert_desc(a.desc, a.shader, a.normal_green, write=a.cmd == "convert")
    for r in results:
        print("材质 %s：%s" % (r["name"], ", ".join("%s=%s" % kv for kv in sorted(r["textures"].items()))))
        for c in r["converted"]:
            print("  转换 " + c)
        if r["keywords"]:
            print("  关键字 " + " ".join(r["keywords"]))
        for n in r["notes"]:
            print("  提示 " + n)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
