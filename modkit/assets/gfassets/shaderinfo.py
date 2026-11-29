"""资源包里 Shader 对象的接口：属性表、关键字、pass（LightMode）、编译平台与 Unity 版本。

用途：
  - 游戏 shader 名字表（SDK 构建期校验 model.json 的 shader / materials 写的名字、加载器按名字从游戏资源包取 shader）；
  - 游戏角色 shader 的接口清单（`modkit/docs/character_shader_interface.md`）；
  - mod 自带 shader 的匹配检查（gfmod_sdk.shadercheck 读 mod 包里的 shader，与游戏特效会写的参数 / 关键字比对）。

读法：Shader 的序列化形式 m_ParsedForm（2018.4）：
  m_PropInfo.m_Props[]                      属性（m_Type 0 Color / 1 Vector / 2 Float / 3 Range / 4 Texture，m_DefTexture.m_TexDim 2 = 2D）
  m_SubShaders[].m_Passes[].m_State         pass 名与 tags（LIGHTMODE）；渲染状态里绑到属性上的项（Blend [_SrcBlend] 之类）
  m_Passes[].m_NameIndices + progXxx.m_SubPrograms[].m_KeywordIndices
                                            编译出来的变体用到的关键字（shader_feature 没被任何材质用到的变体在打包时会被剥掉，所以这里只有真正编进包里的关键字）
  platforms                                 编译平台（4 = Direct3D 11，游戏的 Windows 版用它）

命令行：
  python3 -m gfassets.shaderinfo dump <资源包> [--name <shader 名>]... [-o out.json]   读任意资源包（游戏包自动去前缀）
  python3 -m gfassets.shaderinfo table [-o game_shaders.json]                         按本地游戏资源包索引生成游戏 shader 表
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from typing import Dict, Iterable, List, Optional

PROP_TYPES = {0: "Color", 1: "Vector", 2: "Float", 3: "Range", 4: "Texture"}
PLATFORM_D3D11 = 4
TEX_DIMS = {1: "Any", 2: "2D", 3: "3D", 4: "Cube", 5: "2DArray", 6: "CubeArray"}

# 游戏的 MaterialCtrl.Awake 按 shader 名收材质（白名单，IDA 0x180733C90，见 modkit/docs/character_shader_interface.md）：
# 只有用这些 shader 的材质才吃受击闪白 / 描边 / 溶解 / 元素状态等角色特效。
CHARACTER_SHADERS = (
    "Lightweight Render Pipeline/M1/Character",
    "Lightweight Render Pipeline/M1/TempCharacter",
    "Lightweight Render Pipeline/M1/Scene",
    "Lightweight Render Pipeline/M1/CharacterOverlayContour",
    "Shader Graphs/M1FresnelShield",
)


def _open(path: str):
    """游戏资源包（50 字节前缀）与普通 UnityFS 包都能读。"""
    import UnityPy

    from .bundle import PREFIX_MAGIC, strip_prefix
    with open(path, "rb") as f:
        data = f.read()
    if data[:len(PREFIX_MAGIC)] == PREFIX_MAGIC:
        data = strip_prefix(data)
    return UnityPy.load(data)


def unity_versions(env) -> List[str]:
    out = set()

    def walk(f):
        v = getattr(f, "unity_version", None)
        m = re.search(r"\d+\.\d+\.\d+[abfpx]\d+", str(v or ""))
        if m:
            out.add(m.group(0))
        files = getattr(f, "files", None)
        if isinstance(files, dict):
            for sub in files.values():
                walk(sub)
    for f in env.files.values():
        walk(f)
    return sorted(out)


def _bindings(d, path: str = "") -> Dict[str, str]:
    """pass 的渲染状态里绑到属性上的项（Blend [_SrcBlend] / ZWrite [_ZWrite] / Stencil Ref [_OutLineRef] ...），雾的内置量不算。"""
    out: Dict[str, str] = {}
    if isinstance(d, dict):
        if "val" in d and "name" in d:
            if d["name"] != "<noninit>" and not str(d["name"]).startswith("unity_"):
                out[path] = d["name"]
            return out
        for k, v in d.items():
            if k in ("m_Tags", "m_Name", "m_LOD"):
                continue
            out.update(_bindings(v, path + "." + k if path else k))
    return out


def shader_info(tree: dict) -> dict:
    """Shader 的 typetree -> 接口描述。"""
    pf = tree["m_ParsedForm"]
    props = []
    for p in pf["m_PropInfo"]["m_Props"]:
        e = {"name": p["m_Name"], "type": PROP_TYPES.get(p["m_Type"], str(p["m_Type"])), "flags": p["m_Flags"],
             "default": [round(float(p["m_DefValue[%d]" % i]), 6) for i in range(4)]}
        if p["m_Type"] == 4:
            e["texture"] = p["m_DefTexture"]["m_DefaultName"].strip()
            e["dim"] = TEX_DIMS.get(p["m_DefTexture"]["m_TexDim"], str(p["m_DefTexture"]["m_TexDim"]))
        if p.get("m_Attributes"):
            e["attributes"] = list(p["m_Attributes"])
        if p.get("m_Description") and p["m_Description"] != p["m_Name"]:
            e["description"] = p["m_Description"]
        props.append(e)
    passes, keywords, variants = [], set(), 0
    subshaders = []
    for ss in pf["m_SubShaders"]:
        subshaders.append({k: v for k, v in (ss.get("m_Tags") or {}).get("tags", [])})
        for ps in ss["m_Passes"]:
            names = {i: n for n, i in ps.get("m_NameIndices", [])}
            pk = set()
            for prog in ("progVertex", "progFragment", "progGeometry", "progHull", "progDomain"):
                sps = (ps.get(prog) or {}).get("m_SubPrograms", [])
                if prog == "progFragment":
                    variants += len(sps)
                for sp in sps:
                    for k in sp.get("m_KeywordIndices", []):
                        if k in names:
                            pk.add(names[k])
            st = ps.get("m_State") or {}
            tags = {k: v for k, v in (st.get("m_Tags") or {}).get("tags", [])}
            passes.append({"name": st.get("m_Name", "") or ps.get("m_Name", ""), "lightmode": tags.get("LIGHTMODE", ""),
                           "use_pass": ps.get("m_UseName", "") or "", "keywords": sorted(pk), "state": _bindings(st)})
            keywords |= pk
    return {"name": pf["m_Name"], "properties": props, "keywords": sorted(keywords), "passes": passes,
            "subshader_tags": subshaders, "fallback": pf.get("m_FallbackName", ""),
            "platforms": list(tree.get("platforms", [])), "fragment_variants": variants}


def read_shaders(path: str, names: Optional[Iterable[str]] = None) -> dict:
    """资源包 -> {"unity_version": [...], "shaders": {名字: 接口 + asset（container 路径，没有为 None）}}。"""
    env = _open(path)
    want = set(names) if names else None
    asset_of: Dict[int, str] = {}
    for o in env.objects:
        if o.type.name == "AssetBundle":
            ab = o.read_typetree()
            for cpath, info in ab.get("m_Container", []):
                asset_of[info["asset"]["m_PathID"]] = cpath
    out = {}
    for o in env.objects:
        if o.type.name != "Shader":
            continue
        tree = o.read_typetree()
        name = tree["m_ParsedForm"]["m_Name"]
        if want is not None and name not in want:
            continue
        info = shader_info(tree)
        info["asset"] = asset_of.get(o.path_id)
        if name in out and out[name].get("asset") and not info["asset"]:
            continue                                   # 同名的两个（UI/M1Default）：留有 container 路径的
        out[name] = info
    return {"unity_version": unity_versions(env), "shaders": out}


# ---------------------------------------------------------------- 游戏 shader 表
def game_table(index_path: Optional[str] = None) -> dict:
    """按游戏资源包索引找出含 .shader / .shadergraph 的包，读出每个 shader 的位置；角色类（CHARACTER_SHADERS）带完整接口。"""
    from . import paths
    from .index import Index
    ix = Index.load(index_path or paths.INDEX_PATH)
    bundles = sorted(n for n, r in ix.doc["bundles"].items()
                     if any(c.endswith((".shader", ".shadergraph")) for c in r.get("container", ())))
    table = {"format": 1, "source": "gfassets.shaderinfo table", "unity_version": None, "character": list(CHARACTER_SHADERS),
             "shaders": {}}
    for b in bundles:
        doc = read_shaders(os.path.join(ix.doc["bundles_dir"], b))
        table["unity_version"] = table["unity_version"] or (doc["unity_version"] or [None])[0]
        for name, info in sorted(doc["shaders"].items()):
            if not info["asset"]:
                continue                               # 没有 container 路径的（被依赖带进来的 Hidden/...）按路径取不到
            e = {"bundle": b, "asset": info["asset"]}
            if name in CHARACTER_SHADERS:
                e.update({k: info[k] for k in ("properties", "keywords", "passes", "subshader_tags", "fallback", "platforms")})
            table["shaders"][name] = e
    missing = [n for n in CHARACTER_SHADERS if n not in table["shaders"]]
    if missing:
        raise ValueError("游戏资源包里找不到角色 shader：%s" % ", ".join(missing))
    return table


# ---------------------------------------------------------------- 替身 shader
_FLAG_ATTRS = ((1, "HideInInspector"), (2, "PerRendererData"), (4, "NoScaleOffset"), (8, "Normal"), (16, "HDR"), (32, "Gamma"))


def _num(v: float) -> str:
    return ("%.6f" % v).rstrip("0").rstrip(".") if v != int(v) else str(int(v))


def placeholder_source(name: str, info: dict) -> str:
    """游戏 shader 的替身（Unity 工程里用）：同名、属性表与游戏一致（名字、类型、缺省值、特性），pass 只画贴图。
    作者工程里的材质只保存替身声明过的属性，所以替身照抄游戏的属性表：自发光 / 金属度 / 遮蔽等贴图与数值才能随材质带进包里。"""
    lines = ["// 由 gfassets.shaderinfo placeholder 按游戏资源包里的同名 shader 生成（属性表照抄）：只用来在作者工程里建材质，",
             "// 打包时进单独的包并丢弃，游戏加载时按名字换回真 shader。不要手改，重新生成：",
             "//   python3 -m gfassets.shaderinfo placeholder \"%s\" -o <本文件>" % name,
             'Shader "%s"' % name, "{", "    Properties", "    {"]
    for p in info["properties"]:
        attrs = ["[%s]" % a for a in p.get("attributes", [])]
        attrs += ["[%s]" % a for bit, a in _FLAG_ATTRS if p["flags"] & bit]
        d = p["default"]
        desc = (p.get("description") or p["name"]).replace('"', "'")
        if p["type"] in ("Color", "Vector"):
            decl = '%s ("%s", %s) = (%s)' % (p["name"], desc, p["type"], ",".join(_num(x) for x in d))
        elif p["type"] == "Float":
            decl = '%s ("%s", Float) = %s' % (p["name"], desc, _num(d[0]))
        elif p["type"] == "Range":
            decl = '%s ("%s", Range(%s, %s)) = %s' % (p["name"], desc, _num(d[1]), _num(d[2]), _num(d[0]))
        else:
            dim = {"2D": "2D", "3D": "3D", "Cube": "Cube", "2DArray": "2DArray", "CubeArray": "CubeArray"}.get(p.get("dim"), "2D")
            decl = '%s ("%s", %s) = "%s" {}' % (p["name"], desc, dim, p.get("texture") or "white")
        lines.append("        " + " ".join(attrs + [decl]))
    lines += ["    }", "    SubShader", "    {", '        Tags { "RenderType"="Opaque" }', "        Pass", "        {",
              "            CGPROGRAM", "            #pragma vertex vert", "            #pragma fragment frag",
              '            #include "UnityCG.cginc"',
              "            sampler2D _MainTex; float4 _MainTex_ST; fixed4 _Color;",
              "            struct v2f { float4 pos : SV_POSITION; float2 uv : TEXCOORD0; };",
              "            v2f vert (appdata_base v) { v2f o; o.pos = UnityObjectToClipPos(v.vertex); o.uv = TRANSFORM_TEX(v.texcoord, _MainTex); return o; }",
              "            fixed4 frag (v2f i) : SV_Target { return tex2D(_MainTex, i.uv) * _Color; }",
              "            ENDCG", "        }", "    }", "}", ""]
    if not any(p["name"] == "_MainTex" for p in info["properties"]):
        lines = [l.replace("tex2D(_MainTex, i.uv) * _Color", "fixed4(1, 1, 1, 1)").replace(
            "sampler2D _MainTex; float4 _MainTex_ST; fixed4 _Color;", "").replace("TRANSFORM_TEX(v.texcoord, _MainTex)", "v.texcoord.xy")
            for l in lines]
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m gfassets.shaderinfo", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("dump")
    d.add_argument("bundle")
    d.add_argument("--name", action="append")
    d.add_argument("-o", "--out")
    t = sub.add_parser("table")
    t.add_argument("-o", "--out")
    t.add_argument("--index", default=None)
    ph = sub.add_parser("placeholder", help="按游戏 shader 表生成替身 shader（Unity 工程 Assets/Shaders/Placeholders/）")
    ph.add_argument("name")
    ph.add_argument("-o", "--out", required=True)
    ph.add_argument("--table", default=None, help="游戏 shader 表（缺省 modkit/sdk/gfmod_sdk/data/game_shaders.json）")
    args = ap.parse_args(argv)
    if args.cmd == "placeholder":
        tp = args.table or os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                                        "sdk", "gfmod_sdk", "data", "game_shaders.json")
        with open(tp, encoding="utf-8") as f:
            info = json.load(f)["shaders"].get(args.name)
        if not info or "properties" not in info:
            raise SystemExit("%s 不是游戏 shader 表里带属性表的角色 shader" % args.name)
        with open(args.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(placeholder_source(args.name, info))
        print("替身 %s -> %s（%d 个属性）" % (args.name, args.out, len(info["properties"])))
        return 0
    doc = read_shaders(args.bundle, args.name) if args.cmd == "dump" else game_table(args.index)
    text = json.dumps(doc, ensure_ascii=False, indent=1)
    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(text + "\n")
        print("%d 个 shader -> %s" % (len(doc["shaders"]), args.out))
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
