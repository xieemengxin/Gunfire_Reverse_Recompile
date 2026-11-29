"""英雄模型材质的两类 shader（modkit/docs/hero_from_scratch.md 第 7 节）。

1. 游戏 shader（缺省类）：名字必须在游戏 shader 表里（data/game_shaders.json，`python3 -m gfassets.shaderinfo table` 从游戏资源包生成：
   名字 -> 所在的包与包里的资源路径），加载器按表从游戏的资源包里取。不写就是 Lightweight Render Pipeline/M1/Character。
2. mod 自带 shader（注册类）：model.json 里 "shaders": [{"name": "GFMod/<mod id>/...", "file": "<含它的包>"}] 注册，
   名字必须带 GFMod/<mod id>/ 前缀、不得与游戏 shader 同名；构建期读包里这个 shader 的接口，与游戏角色特效会写的参数 / 关键字
   （data/character_shader_interface.json，来源见 modkit/docs/character_shader_interface.md）逐项比对，缺任何一项构建失败。

匹配检查的规则（match）：
  - Unity 版本与游戏的一致（2018.4.36f1），编译平台含 Direct3D 11；
  - 渲染管线：SubShader 的 RenderPipeline tag 若写了必须是 LightweightPipeline；至少一个 LightMode=LightweightForward 的 pass
    （游戏的 LWRP 只画这些 pass；ShadowCaster / DepthOnly / OutLine / HideOutLine 缺了只给提示：没有投影 / 深度 / 描边 / 被遮挡轮廓）；
  - 每个特效会写的属性都要声明且类型一致（Float 与 Range 同类，Color 与 Vector 同类，贴图要 2D）；
  - 每个特效会开关的关键字都要编进包里（multi_compile；shader_feature 的变体没有材质用到时打包会被剥掉，所以要用 multi_compile）；
  - 特效靠改属性生效的渲染状态（半透明改 _SrcBlend / _DstBlend / _ZWrite，描边与透视改模板值）要在对应 pass 里绑到同名属性上。
"""
import json
import os

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
GAME_TABLE_PATH = os.path.join(DATA_DIR, "game_shaders.json")
INTERFACE_PATH = os.path.join(DATA_DIR, "character_shader_interface.json")
DEFAULT_SHADER = "Lightweight Render Pipeline/M1/Character"
MOD_PREFIX = "GFMod/"

_cache = {}


def _load(path):
    if path not in _cache:
        with open(path, encoding="utf-8") as f:
            _cache[path] = json.load(f)
    return _cache[path]


def game_table():
    return _load(GAME_TABLE_PATH)


def interface():
    return _load(INTERFACE_PATH)


def game_shader(name):
    """游戏 shader 表里的一项（{bundle, asset, ...}），不在表里返回 None。"""
    return game_table()["shaders"].get(name)


def mod_prefix(mod_id):
    return "%s%s/" % (MOD_PREFIX, mod_id)


def check_mod_name(name, mod_id):
    """注册的 mod shader 名的问题（None 表示没问题）。"""
    if not isinstance(name, str) or not name:
        return "shader 名必须是非空字符串"
    if game_shader(name) is not None:
        return "%r 是游戏自己的 shader，不能注册（直接在 shader / materials 里写它）" % name
    pre = mod_prefix(mod_id)
    if not name.startswith(pre) or len(name) == len(pre):
        return "mod 自带的 shader 名必须以 %r 开头（例如 %sMyShader）：%r" % (pre, pre, name)
    return None


def suggest(name, registered=()):
    """写错名字时给的提示：大小写不同、拼写相近的候选（最多 3 个）。"""
    import difflib
    names = list(game_table()["shaders"]) + list(registered)
    exact = [n for n in names if n.lower() == str(name).lower()]
    return (exact + [n for n in difflib.get_close_matches(str(name), names, n=3, cutoff=0.75) if n not in exact])[:3]


# ---------------------------------------------------------------- 匹配检查
_TYPE_CLASS = {"Float": "scalar", "Range": "scalar", "Color": "vector", "Vector": "vector", "Texture": "texture"}
_STATE_NAMES = {"rtBlend0.srcBlend": "Blend 源", "rtBlend0.destBlend": "Blend 目标", "zWrite": "ZWrite", "zTest": "ZTest", "culling": "Cull",
                "stencilRef": "Stencil Ref", "stencilReadMask": "Stencil ReadMask", "stencilWriteMask": "Stencil WriteMask",
                "stencilOp.zFail": "Stencil ZFail", "stencilOp.comp": "Stencil Comp"}


def compatible(want, have, dim=None):
    if _TYPE_CLASS.get(want) != _TYPE_CLASS.get(have):
        return False
    return want != "Texture" or dim in (None, "2D", "Any")


def match(info, unity_versions, iface=None):
    """mod shader 的接口（gfassets.shaderinfo.shader_info 的结果）与游戏角色特效的接口比对。返回 (错误, 提示)。"""
    iface = iface or interface()
    errs, warns = [], []
    want_ver = iface["unity_version"]
    if want_ver not in (unity_versions or []):
        errs.append("编译用的 Unity 版本 %s，游戏是 %s（必须用 GFModAssets 工程，Unity %s）"
                    % ("/".join(unity_versions or ["未知"]), want_ver, want_ver))
    if iface["platform"] not in info.get("platforms", []):
        errs.append("没有编译 Direct3D 11 版本（platforms=%s；目标平台要是 StandaloneWindows64）" % info.get("platforms"))
    if not info.get("fragment_variants"):
        errs.append("包里没有编译出来的片元程序（shader 编译失败？看 Unity 日志）")
    rp = iface["render_pipeline"]
    for tags in info.get("subshader_tags", []):
        v = tags.get("RenderPipeline")
        if v is not None and v != rp["tag"]:
            errs.append("SubShader 的 RenderPipeline tag 是 %r，游戏的渲染管线是 %r" % (v, rp["tag"]))
    modes = {p.get("lightmode", "") for p in info.get("passes", [])}
    for m in rp["required_lightmodes"]:
        if m not in modes:
            errs.append("没有 LightMode=%s 的 pass：游戏的渲染管线不会画它（这个 pass 画角色本身）" % m)
    for m, what in sorted(rp["optional_lightmodes"].items()):
        if m not in modes:
            warns.append("没有 LightMode=%s 的 pass：%s" % (m, what))
    props = {p["name"]: p for p in info.get("properties", [])}
    kws = set(info.get("keywords", []))
    for eff in iface["effects"]:
        miss = []
        for pname, ptype in sorted(eff.get("properties", {}).items()):
            p = props.get(pname)
            if p is None:
                miss.append("属性 %s（%s）" % (pname, ptype))
            elif not compatible(ptype, p["type"], p.get("dim")):
                miss.append("属性 %s 类型是 %s%s，要 %s" % (pname, p["type"], "(%s)" % p["dim"] if p.get("dim") else "", ptype))
        for k in eff.get("keywords", []):
            if k not in kws:
                miss.append("关键字 %s（要用 multi_compile 编进包里）" % k)
        for mode, binds in sorted(eff.get("pass_state", {}).items()):
            for p in [p for p in info.get("passes", []) if p.get("lightmode") == mode]:   # 没有这个 pass 的由上面的 pass 规则管
                for key, prop in sorted(binds.items()):
                    if (p.get("state") or {}).get(key) != prop:
                        miss.append("LightMode=%s 的 pass 渲染状态 %s 没绑到 [%s]" % (mode, _STATE_NAMES.get(key, key), prop))
        if miss:
            errs.append("影响「%s」（%s）：缺 %s" % (eff["name"], eff["source"], "；".join(miss)))
    return errs, warns


def read_bundle_shader(path, name):
    """读 mod 包里的 shader 接口（需要仓库里的 modkit/assets/gfassets 与 UnityPy）。返回 (接口或 None, Unity 版本列表)。"""
    import sys
    assets = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "assets"))
    if os.path.isdir(os.path.join(assets, "gfassets")) and assets not in sys.path:
        sys.path.insert(0, assets)
    from gfassets import shaderinfo
    doc = shaderinfo.read_shaders(path, [name])
    return doc["shaders"].get(name), doc["unity_version"]
