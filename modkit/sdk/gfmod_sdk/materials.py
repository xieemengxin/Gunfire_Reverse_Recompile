"""mod 模型材质的声明与规则（英雄 model.json 的包条目、武器 / 怪物 model.json 的 bundle 共用）。

规则只有一份：data/material_rules.json（加载器编进 GFMod.Loader.dll，离线核对 gfassets.herocheck 也读它）。
声明（SDK 校验后原样写进 client.json，加载器 MaterialDecl 读）：
  "outline_width": 0.004 | {"<角色>": 0.004, ...}       描边外扩的世界米数，0 = 不画；不写时技能手 0.004（原版第一人称），其余不动
  "material_props": {"*" | "<材质名>": {"<属性>": 数 | [r, g, b, a], "keywords": {"<关键字>": true|false}, "render": "opaque"|"cutout"|"transparent"}}
                                                        属性名按目标 shader 的属性表（data/game_shaders.json）核对，数 -> Float / Range，四元数组 -> Color / Vector
  "effect_textures": "game" | "keep"                    game（缺省）：_FresnelAniTex 等效果贴图空着时补游戏原版材质用的那张
  "normalize": {"shield_off": true | false}             true（缺省）：_EnableShield 写 0（原版材质全是 0，游戏在护盾时才打开；非 0 = 常亮剪影）
"""
import json
import os

from . import shaders as SH

RULES_PATH = os.path.join(SH.DATA_DIR, "material_rules.json")
DECL_KEYS = ("outline_width", "material_props", "effect_textures", "normalize")
RENDER_MODES = ("opaque", "cutout", "transparent")
EFFECT_MODES = ("game", "keep")
NORMALIZE_KEYS = ("shield_off",)
OUTLINE_MAX = 1.0             # M1/Character 的 _OutlineWidth 是 Range(0, 1)
# 武器 / 怪物没声明 shader 时，加载器用模板的主 shader（武器 M1/TempCharacter、怪物 M1/Character）：属性名按两者的并集核对
TEMPLATE_SHADERS = ("Lightweight Render Pipeline/M1/Character", "Lightweight Render Pipeline/M1/TempCharacter")
TEMPLATE = "<模板的主 shader>"

_rules = None


class DeclError(ValueError):
    pass


def rules():
    global _rules
    if _rules is None:
        with open(RULES_PATH, encoding="utf-8") as f:
            _rules = json.load(f)
    return _rules


def hand_outline():
    return rules()["defaults"]["hand_outline_width"]


def property_moves():
    return [(m["from"], m["to"], m["texture"]) for m in rules()["property_moves"]]


def shader_props(name):
    """游戏 shader 的属性表 {属性名: 类型}；不认识的 shader（没有属性表的游戏 shader、mod 自带的）返回 None。
    TEMPLATE（武器 / 怪物没声明 shader，用模板的）：两种模板 shader 属性表的并集。"""
    if name == TEMPLATE:
        out = {}
        for t in TEMPLATE_SHADERS:
            out.update(shader_props(t) or {})
        return out
    g = SH.game_shader(name)
    if not g or not g.get("properties"):
        return None
    return {p["name"]: p["type"] for p in g["properties"]}


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and v not in (float("inf"), float("-inf"))


def _check_prop(where, key, prop, value, targets):
    """一个覆盖属性：类型按值区分，属性名在每个认识的目标 shader 里都要有、类型要对。"""
    if _num(value):
        want, kinds = "数", ("Float", "Range")
    elif isinstance(value, list) and len(value) == 4 and all(_num(x) for x in value):
        want, kinds = "4 个数的数组", ("Color", "Vector")
    else:
        raise DeclError("%s 的 material_props[%r].%s 必须是数（Float / Range）或 4 个数的数组（Color / Vector）；贴图在 materials 的 textures 里换"
                        % (where, key, prop))
    for t in targets:
        props = shader_props(t)
        if props is None:
            continue
        if prop not in props:
            near = sorted(p for p in props if p.lower().strip("_") in prop.lower() or prop.lower().strip("_") in p.lower())[:3]
            raise DeclError("%s 的 material_props[%r]：shader %s 没有属性 %s%s" % (where, key, t, prop, "（是不是 %s）" % " / ".join(near) if near else ""))
        if props[prop] not in kinds:
            raise DeclError("%s 的 material_props[%r].%s 是 %s 属性，值不能是%s" % (where, key, prop, props[prop], want))


def validate(entry, where, roles, targets_for):
    """校验并整理一个包的材质声明。roles：这个包里的角色（英雄角色或模板预制体名）；
    targets_for(材质名或 "*") -> 这个材质可能用的目标 shader 名列表（核对属性名）。返回要写进 client.json 的 {键: 值}（没写的键不出现）。"""
    out = {}
    ow = entry.get("outline_width")
    if ow is not None:
        if _num(ow):
            if not 0 <= ow <= OUTLINE_MAX:
                raise DeclError("%s 的 outline_width 必须在 0–%g（描边外扩的世界米数，0 = 不画描边）" % (where, OUTLINE_MAX))
            out["outline_width"] = ow
        elif isinstance(ow, dict) and ow:
            for role, v in ow.items():
                if role not in roles:
                    raise DeclError("%s 的 outline_width 里的角色 %r 不在这个包里（有：%s）" % (where, role, ", ".join(sorted(roles))))
                if not _num(v) or not 0 <= v <= OUTLINE_MAX:
                    raise DeclError("%s 的 outline_width[%r] 必须是 0–%g 的数" % (where, role, OUTLINE_MAX))
            out["outline_width"] = {k: ow[k] for k in sorted(ow)}
        else:
            raise DeclError("%s 的 outline_width 必须是数或 {角色: 数}（不写时技能手按原版第一人称 %g，其余角色不动材质上的值）" % (where, hand_outline()))
    mp = entry.get("material_props")
    if mp is not None:
        if not isinstance(mp, dict) or not mp:
            raise DeclError("%s 的 material_props 必须是 {\"*\" 或材质名: {属性: 值}}" % where)
        norm = {}
        for key in sorted(mp):
            spec = mp[key]
            if not isinstance(key, str) or not key or not isinstance(spec, dict) or not spec:
                raise DeclError("%s 的 material_props[%r] 必须是非空字典" % (where, key))
            targets = targets_for(key)
            item = {}
            for prop in sorted(spec):
                v = spec[prop]
                if prop == "keywords":
                    if not isinstance(v, dict) or not v or not all(isinstance(k, str) and k and isinstance(b, bool) for k, b in v.items()):
                        raise DeclError("%s 的 material_props[%r].keywords 必须是 {关键字: true/false}" % (where, key))
                    item[prop] = {k: v[k] for k in sorted(v)}
                elif prop == "render":
                    if v not in RENDER_MODES:
                        raise DeclError("%s 的 material_props[%r].render 只能是 %s" % (where, key, " / ".join(RENDER_MODES)))
                    item[prop] = v
                else:
                    _check_prop(where, key, prop, v, targets)
                    item[prop] = [float(x) for x in v] if isinstance(v, list) else v
            norm[key] = item
        out["material_props"] = norm
    et = entry.get("effect_textures")
    if et is not None:
        if et not in EFFECT_MODES:
            raise DeclError("%s 的 effect_textures 只能是 \"game\"（缺省：补游戏原版的效果贴图）或 \"keep\"（不补）" % where)
        out["effect_textures"] = et
    nz = entry.get("normalize")
    if nz is not None:
        if not isinstance(nz, dict) or not nz or set(nz) - set(NORMALIZE_KEYS) or not all(isinstance(v, bool) for v in nz.values()):
            raise DeclError("%s 的 normalize 必须是 {\"shield_off\": true/false}" % where)
        out["normalize"] = dict(nz)
    return out
