"""平台规格的单一数据源（gfmod_sdk/spec_export.py -> data/platform_spec.json -> loader/Spec.g.cs）：
1. 两份生成物不落后于权威定义；
2. 每一项规格在各处（加载器 C# 源码、运行时、SDK、离线工具、Unity 工程）的副本与规格逐项双向比对。
   加载器里已改为引用 Spec.g.cs 的（`= Spec.<节>.<名字>`）按引用解析；还手写着的按字面量解析。
新增一处副本：在 COPIES 里登记；新增规格：改权威来源、重新生成，再在这里登记它的副本。
"""
import ast
import json
import os
import re

import pytest

from gfmod_sdk import spec_export
from gfmod_sdk import skillspec as S

MODKIT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SPEC = spec_export.load_json()


def read(rel):
    with open(os.path.join(MODKIT, rel), encoding="utf-8") as f:
        return f.read()


# ---- 生成物的新鲜度 ----

def test_platform_spec_json_is_fresh():
    js, _ = spec_export.outputs()
    assert read(os.path.relpath(spec_export.JSON_PATH, MODKIT)) == js, "platform_spec.json 落后于权威定义：运行 python3 -m gfmod_sdk.spec_export"


def test_spec_g_cs_is_fresh():
    want = spec_export.to_csharp(spec_export.load_json())
    assert read(os.path.relpath(spec_export.CS_PATH, MODKIT)) == want, "loader/Spec.g.cs 落后于 platform_spec.json：运行 python3 -m gfmod_sdk.spec_export"


def test_loader_build_regenerates_spec():
    sh = read("loader/build.sh")
    assert "gfmod_sdk.spec_export" in sh and sh.index("gfmod_sdk.spec_export") < sh.index("dotnet build")


# ---- C# 源码的解析（只认本仓库的写法：数组 / 字典初始化器、const、= Spec.X.Y 引用） ----

def _spec_ref(sec, name):
    """Spec.<节>.<名字> -> json 里的值（名字按生成器同一规则 snake -> Pascal 反查；号段节是 <名字>Min / <名字>Max）。"""
    p = spec_export._pascal
    key = next(k for k in SPEC if p(k) == sec)
    body = SPEC[key]
    names = {p(k): k for k in body if not k.startswith("_")}
    if key == "ranges":
        return body[names[name[:-3]]][0 if name.endswith("Min") else 1]
    return body[names[name]]


def _match_brace(src, i):
    depth = 0
    for j in range(i, len(src)):
        if src[j] == "{":
            depth += 1
        elif src[j] == "}":
            depth -= 1
            if depth == 0:
                return j
    raise ValueError("括号不配对")


def _scalar(t):
    t = t.strip()
    m = re.match(r"^Spec\.(\w+)\.(\w+)$", t)
    if m:
        return _spec_ref(*m.groups())
    m = re.match(r"^unchecked\(\(int\)(0x[0-9A-Fa-f]+)\)$", t)
    if m:
        return int(m.group(1), 16)
    if re.match(r"^0x[0-9A-Fa-f]+$", t):
        return int(t, 16)
    if re.match(r"^-?\d+$", t):
        return int(t)
    if re.match(r"^-?[\d.]+(e-?\d+)?[fd]?$", t):
        return float(t.rstrip("fd"))
    if t in ("true", "false"):
        return t == "true"
    if t.startswith('"'):
        return json.loads(t)
    if t.startswith("(") and t.endswith(")"):
        return [_scalar(x) for x in _split(t[1:-1])]
    if t.startswith("new[]") or t.startswith("{"):
        inner = t[t.index("{") + 1:t.rindex("}")]
        return [_scalar(x) for x in _split(inner)]
    raise ValueError("不认识的 C# 值 %r" % t)


def _split(s):
    out, depth, cur, q = [], 0, "", False
    for ch in s:
        if ch == '"':
            q = not q
        if not q and ch in "({[":
            depth += 1
        if not q and ch in ")}]":
            depth -= 1
        if not q and ch == "," and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    if cur.strip():
        out.append(cur)
    return [x for x in (o.strip() for o in out) if x]


def cs_defs(rel, name):
    """C# 文件里名为 name 的字段 / 常量定义的值（可能有多处，如两个类各有一个 GroundMask）。"""
    src = read(rel)
    vals = []
    for m in re.finditer(r"\b%s\s*=(?!=)\s*" % re.escape(name), src):
        stmt_start = max(src.rfind(";", 0, m.start()), src.rfind("{", 0, m.start()), src.rfind("}", 0, m.start()))
        head = src[stmt_start + 1:m.start()]
        if not re.search(r"\b(const|static readonly)\b", head):
            continue
        i = m.end()
        if src.startswith("new(", i) or src.startswith("new Dictionary", i):
            b = src.index("{", i)
            body = src[b + 1:_match_brace(src, b)]
            d = {}
            for e in _split(body):
                k, v = re.match(r'^\["([^"]*)"\]\s*=\s*(.*)$', e, re.S).groups()
                d[k] = _scalar(v)
            vals.append(d)
        elif src[i] == "{":
            vals.append([_scalar(x) for x in _split(src[i + 1:_match_brace(src, i)])])
        else:
            j = i
            depth = 0
            while src[j] not in ",;" or depth:
                depth += src[j] in "(" and 1 or src[j] in ")" and -1 or 0
                j += 1
            vals.append(_scalar(src[i:j]))
    assert vals, "%s 里找不到 %s 的定义" % (rel, name)
    return vals


def cs_def(rel, name):
    vals = cs_defs(rel, name)
    assert len(vals) == 1, "%s 里 %s 有 %d 处定义" % (rel, name, len(vals))
    return vals[0]


def _py_value(node):
    # S.<名字>：引用 _skillspec / skillspec（两份逐字相同）里的规格
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "S":
        return getattr(S, node.attr)
    return ast.literal_eval(node)


def py_const(rel, name):
    """Python 源码里模块级常量的值（AST，不导入模块：运行时的模块依赖游戏）。字面量，或对 _skillspec 的引用 S.<名字>。"""
    tree = ast.parse(read(rel))
    for n in tree.body:
        if isinstance(n, ast.Assign):
            for t in n.targets:
                if isinstance(t, ast.Name) and t.id == name:
                    return _py_value(n.value)
                if isinstance(t, ast.Tuple) and name in [e.id for e in t.elts if isinstance(e, ast.Name)]:
                    idx = [e.id for e in t.elts].index(name)
                    return _py_value(n.value.elts[idx]) if isinstance(n.value, ast.Tuple) else ast.literal_eval(n.value)[idx]
    raise AssertionError("%s 里找不到常量 %s" % (rel, name))


def same(a, b):
    """双向比对：集合类按成员（两边各自多的都报），字典按键与值，数按值。"""
    if isinstance(a, dict) or isinstance(b, dict):
        assert isinstance(a, dict) and isinstance(b, dict), (a, b)
        assert set(a) == set(b), ("只在一边的键", sorted(set(a) - set(b)), sorted(set(b) - set(a)))
        for k in a:
            same(a[k], b[k])
        return
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        if len(a) == len(b) and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in list(a) + list(b)):
            assert [float(x) for x in a] == [float(x) for x in b], (a, b)       # 数对（尺寸、锚点、号段）：按位置
            return
        assert set(map(str, a)) == set(map(str, b)), ("只在一边的成员", sorted(set(map(str, a)) - set(map(str, b))), sorted(set(map(str, b)) - set(map(str, a))))
        return
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        assert abs(float(a) - float(b)) < 1e-6, (a, b)
        return
    assert a == b, (a, b)


def at(path):
    v = SPEC
    for k in path.split("."):
        v = v[k]
    return v


# ---- 各处副本 ----
# (规格路径, 副本的取法)；副本取法：("cs", 文件, 名字) / ("py", 文件, 名字) / 任意函数
SKILL = "loader/SkillModel.cs"
SCANNER = "loader/ModScanner.cs"
MONSTER = "loader/MonsterSkill.cs"
UIM = "loader/ModUiModel.cs"
XH = "loader/CrosshairModel.cs"
PREVIEW = "skills/gfmod-ui/scripts/preview_screen.py"


def _range_pair(lo, hi):
    return lambda: [lo(), hi()]


COPIES = [
    # 节点种类、表现步骤、hold 步骤、特效别名、aim 形状、触发方式、W 属性
    ("skill.node_kinds", ("cs", SKILL, "Kinds")),
    ("skill.steps", ("cs", SKILL, "Steps")),
    ("skill.hold_steps", ("cs", SKILL, "HoldSteps")),
    ("skill.fx_aliases", ("cs", SKILL, "FxAliases")),
    ("skill.aim_shapes", ("cs", SKILL, "AimShapes")),
    ("skill.skill_kinds", ("cs", SKILL, "SkillKinds")),
    ("skill.triggers", ("cs", SKILL, "Triggers")),
    ("skill.kind_triggers", ("cs", SKILL, "KindTriggers")),
    ("skill.w_attrs", ("cs", SKILL, "WAttrs")),
    ("skill.max_nodes", ("cs", SKILL, "MaxNodes")),
    ("skill.charge_key", ("cs", SKILL, "ChargeKey")),
    ("skill.air_key", ("cs", SKILL, "AirKey")),
    ("skill.close_events", ("cs", SKILL, "CloseEvents")),
    ("skill.fov_until", ("cs", "loader/PresentOwners.cs", "Names")),
    ("skill.hold_exclusive", ("cs", "loader/PresentOwners.cs", "Exclusive")),
    ("skill.timeout_floor", ("cs", "loader/SkillTimeout.cs", "Floor")),
    ("skill.timeout_slack", ("cs", "loader/SkillTimeout.cs", "Slack")),
    ("skill.max_seconds", ("cs", "loader/SkillTimeout.cs", "MaxSeconds")),
    ("skill.charge_scale", ("cs", SKILL, "ChargeScale")),
    ("skill.max_trajectory", ("cs", SKILL, "MaxTrajectory")),
    ("skill.ray_hitscan", ("cs", SKILL, "RayHitscan")),
    ("skill.ray_hitscan", ("cs", "loader/ModSkills.cs", "RaySpeed")),
    ("skill.ray_hitscan", ("py", "runtime/gfmod/_skill.py", "RAY_SPEED")),
    ("skill.jump_attack_final", ("cs", "loader/ModSkills.cs", "JumpAttackFinal")),
    ("skill.jump_attack_final", ("py", "runtime/gfmod/_skill.py", "JUMPATTACK_FINAL")),
    ("skill.hosts", ("cs", MONSTER, "Hosts")),
    ("skill.displacement_kinds", ("cs", XH, "LandKinds")),
    # 形态准星：常驻样式、空仓反馈、pips 样式的参数表（SDK extract / 运行时 _mode 直接用 skillspec；加载器 CrosshairModel 引用 Spec.Crosshair）
    ("crosshair.styles", ("cs", XH, "Styles")),
    ("crosshair.styles", lambda: list(__import__("gfmod_sdk.extract", fromlist=["x"])._CROSSHAIR_STYLES)),
    ("crosshair.empty_modes", ("cs", XH, "EmptyModes")),
    ("crosshair.empty_modes", lambda: list(__import__("gfmod_sdk.extract", fromlist=["x"])._CROSSHAIR_EMPTY)),
    ("crosshair.pips_max_segments", ("cs", XH, "PipsMaxSegments")),
    ("crosshair.pips_shapes", ("cs", XH, "PipShapes")),
    ("crosshair.pips_groups", ("cs", XH, "PipGroups")),
    ("crosshair.pips_params", ("cs", XH, "PipParams")),
    ("crosshair.pips_colors", ("cs", XH, "PipColors")),
    ("crosshair.pips_auto_colors", ("cs", XH, "PipAutoColors")),
    ("crosshair.pips_empty", ("cs", XH, "PipsEmpty")),
    ("crosshair.pips_hit", ("cs", XH, "PipsHit")),
    # 仪表量
    ("gauge.inputs", ("cs", SKILL, "Inputs")),
    ("gauge.max_gauges", ("cs", SKILL, "MaxGauges")),
    ("gauge.max_points", ("cs", SKILL, "MaxPoints")),
    ("gauge.probe_up", ("cs", SKILL, "ProbeUp")),
    ("gauge.probe_max", ("cs", SKILL, "ProbeMax")),
    # 按键覆盖键、保留键、键名规则
    ("keys.override_keys", ("cs", SKILL, "OverrideKeys")),
    ("keys.reserved", ("cs", SCANNER, "ReservedKeys")),
    ("keys.reserved", ("py", "runtime/gfmod/_hero.py", "EXTRA_KEY_RESERVED")),
    ("keys.reserved", ("py", "sdk/gfmod_sdk/extract.py", "_EXTRA_KEY_RESERVED")),
    ("keys.key_re", ("py", "runtime/gfmod/_hero.py", "EXTRA_KEY_RE")),
    ("keys.key_re", lambda: _scalar(re.search(r'Regex\.IsMatch\(key, (Spec\.Keys\.KeyRe|"[^"]+")\)', read(SCANNER)).group(1))),
    ("keys.key_re", lambda: __import__("gfmod_sdk.extract", fromlist=["x"])._EXTRA_KEY_RE.pattern),
    # 形态禁止表（两层同一张）
    ("mode.forbid", ("cs", SKILL, "ClientForbid")),
    # 怪物技能
    ("monster_skill.node_kinds", ("cs", MONSTER, "NodeKinds")),
    ("monster_skill.only_node_kinds", ("cs", MONSTER, "MonsterNodeKinds")),
    ("monster_skill.only_steps", ("cs", MONSTER, "MonsterSteps")),
    ("monster_skill.telegraph_shapes", ("cs", MONSTER, "TelegraphShapes")),
    ("monster_skill.casting", ("cs", MONSTER, "DefaultCasting")),
    ("monster_skill.shake_range", ("cs", MONSTER, "DefaultShakeRange")),
    ("monster_skill.max_range", ("cs", MONSTER, "MaxRange")),
    ("monster_skill.max_backswing", ("cs", MONSTER, "MaxBackswing")),
    # 号段（加载器 / 运行时 / SDK 各处）
    ("ranges.skill", _range_pair(lambda: cs_def(SKILL, "SidMin"), lambda: cs_def(SKILL, "SidMax"))),
    ("ranges.hero", _range_pair(lambda: cs_def(SCANNER, "HeroSidMin"), lambda: cs_def(SCANNER, "HeroSidMax"))),
    ("ranges.hero", _range_pair(lambda: py_const("runtime/gfmod/_hero.py", "SID_MIN"), lambda: py_const("runtime/gfmod/_hero.py", "SID_MAX"))),
    ("ranges.hero_shape", _range_pair(lambda: cs_def(SCANNER, "HeroShapeMin"), lambda: cs_def(SCANNER, "HeroShapeMax"))),
    ("ranges.hero_career", _range_pair(lambda: cs_def(SCANNER, "HeroCareerMin"), lambda: at("ranges.hero_career")[1])),
    ("ranges.hero_career", _range_pair(lambda: py_const("runtime/gfmod/_hero.py", "CAREER_MIN"), lambda: py_const("runtime/gfmod/_hero.py", "CAREER_MAX"))),
    ("ranges.map", _range_pair(lambda: cs_def(SCANNER, "MapIdMin"), lambda: cs_def(SCANNER, "MapIdMax"))),
    ("ranges.map", _range_pair(lambda: py_const("runtime/gfmod/_map.py", "MAP_ID_MIN"), lambda: py_const("runtime/gfmod/_map.py", "MAP_ID_MAX"))),
    ("ranges.map", lambda: list(__import__("gfmod_sdk.mapbuild", fromlist=["x"]).MAP_ID_RANGE)),
    ("ranges.level", _range_pair(lambda: py_const("runtime/gfmod/_level.py", "LEVEL_ID_MIN"), lambda: py_const("runtime/gfmod/_level.py", "LEVEL_ID_MAX"))),
    ("ranges.state", _range_pair(lambda: cs_def("loader/StateModel.cs", "SidMin"), lambda: cs_def("loader/StateModel.cs", "SidMax"))),
    ("ranges.state", _range_pair(lambda: py_const("runtime/gfmod/_state.py", "SID_MIN"), lambda: py_const("runtime/gfmod/_state.py", "SID_MAX"))),
    ("ranges.passive", _range_pair(lambda: cs_def("loader/AwakenModel.cs", "SidMin"), lambda: cs_def("loader/AwakenModel.cs", "SidMax"))),
    ("ranges.passive", _range_pair(lambda: py_const("runtime/gfmod/_passive.py", "SID_MIN"), lambda: py_const("runtime/gfmod/_passive.py", "SID_MAX"))),
    ("ranges.passive", lambda: [S.AWAKEN_SID_MIN, S.AWAKEN_SID_MAX]),
    ("ranges.monster_skill", lambda: [S.MONSTER_SKILL_SID_MIN, S.MONSTER_SKILL_SID_MAX]),
    ("ranges.monster", _range_pair(lambda: py_const("runtime/gfmod/_monster.py", "SID_MIN"), lambda: py_const("runtime/gfmod/_monster.py", "SID_MAX"))),
    ("ranges.weapon", _range_pair(lambda: py_const("runtime/gfmod/_apply.py", "SID_MIN"), lambda: py_const("runtime/gfmod/_apply.py", "SID_MAX"))),
    ("ranges.generated_passive", _range_pair(lambda: py_const("runtime/gfmod/_ai.py", "GEN_SID_MIN"), lambda: py_const("runtime/gfmod/_ai.py", "GEN_SID_MAX"))),
    ("offsets.hero_shape", ("cs", SCANNER, "HeroShapeOffset")),
    ("offsets.hero_shape", ("py", "runtime/gfmod/_hero.py", "SHAPE_OFFSET")),
    ("offsets.monster_model", ("cs", SCANNER, "MonsterModelOffset")),
    ("offsets.monster_model", ("py", "runtime/gfmod/_monster.py", "MODEL_OFFSET")),
    # 怪物 model.json 的 body：运行时把它们换成 g_ModelDefine 的键（_monster.BODY_DEFINE）
    ("monster_model.body_keys", lambda: [k for k, _ in py_const("runtime/gfmod/_monster.py", "BODY_DEFINE")]),
    # 从零的模型：运行时要求 BODY_DEFINE 的键都在（_monster.scratch_body_missing），与 SDK / 加载器的必填同一组
    ("monster_model.scratch_body_required", lambda: [k for k, _ in py_const("runtime/gfmod/_monster.py", "BODY_DEFINE")]),
    # 状态
    ("effects.state_kinds", lambda: list(py_const("runtime/gfmod/_state.py", "KINDS"))),
    ("effects.state_stacks", lambda: list(py_const("runtime/gfmod/_state.py", "STACKS"))),
    ("effects.max_stacks", ("py", "runtime/gfmod/_state.py", "MAX_STACKS")),
    # 英雄角色名、缺省 shader、展示位
    ("hero.roles", ("cs", "loader/HeroModel.cs", "Roles")),
    ("hero.slots", ("cs", SCANNER, "HeroSlotNames")),
    ("hero.slots", lambda: list(py_const("runtime/gfmod/_hero.py", "SLOT_NAMES")) + [""]),
    ("hero.default_shader", ("cs", "loader/HeroModel.cs", "DefaultShader")),
    ("hero.default_shader", ("cs", "loader/HeroModel.cs", "Character")),
    ("hero.default_shader", ("py", "assets/gfassets/herocheck.py", "DEFAULT_SHADER")),
    ("hero.default_shader", ("cs", "unity/GFModAssets/Assets/Editor/GFModHeroBodyBuild.cs", "CharacterShader")),
    # 地图键
    ("map.keys", lambda: list(__import__("gfmod_sdk.mapbuild", fromlist=["x"])._gfmaps()[0].MAP_KEYS)),
    # 界面：控件缺省尺寸、锚点、颜色、版式常量、通道号
    ("ui.default_size", ("cs", UIM, "DefaultSize")),
    ("ui.default_size", ("py", PREVIEW, "DEFAULT_SIZE")),
    ("ui.anchors", ("cs", UIM, "Anchors")),
    ("ui.anchors", ("py", PREVIEW, "ANCHORS")),
    ("ui.colors", ("cs", UIM, "Named")),
    ("ui.colors", ("py", PREVIEW, "COLORS")),
    ("ui.prefix", ("cs", UIM, "Prefix")),
    ("ui.event_magic", ("cs", UIM, "EventMagic")),
    ("ui.event_bits", ("cs", UIM, "EventBits")),
    ("ui.max_event_words", ("cs", UIM, "MaxEventWords")),
    ("ui.ref_w", ("cs", UIM, "RefW")),
    ("ui.ref_h", ("cs", UIM, "RefH")),
    ("ui.ref_w", ("py", PREVIEW, "REF_W")),
    ("ui.ref_h", ("py", PREVIEW, "REF_H")),
    ("ui.window_padding", ("cs", UIM, "WindowPadding")),
    ("ui.window_title", ("cs", UIM, "WindowTitle")),
    ("ui.tab_header", ("cs", UIM, "TabHeader")),
    ("ui.window_padding", ("py", PREVIEW, "WINDOW_PADDING")),
    ("ui.window_title", ("py", PREVIEW, "WINDOW_TITLE")),
    ("ui.tab_header", ("py", PREVIEW, "TAB_HEADER")),
    ("channels.ui_event", ("cs", UIM, "EventType")),
    ("channels.ui_event", ("py", "runtime/gfmod/_uispec.py", "EVENT_TYPE")),
    ("channels.csharp_event", ("cs", "loader/CSharpPluginsGame.cs", "EventType")),
    ("channels.csharp_event", ("py", "runtime/gfmod/_csharp.py", "EVENT_TYPE")),
    # 只在客户端用的权威值
    ("client.scene_mask", ("cs", SKILL, "SceneMask")),
    ("client.scene_mask", ("cs", "loader/MonsterSkillRun.cs", "GroundMask")),
    ("client.sight_skills", ("cs", SKILL, "SightSkills")),
    ("client.ray_mask", ("cs", "loader/ModSkills.cs", "RayMask")),
]


def _get(copy):
    if callable(copy):
        return copy()
    kind, rel, name = copy
    if kind == "cs":
        return cs_def(rel, name)
    return py_const(rel, name)


def _id(c):
    path, copy = c
    return "%s<-%s" % (path, "%s:%s" % (os.path.basename(copy[1]), copy[2]) if isinstance(copy, tuple) else getattr(copy, "__name__", "fn"))


@pytest.mark.parametrize("path,copy", COPIES, ids=[_id(c) for c in COPIES])
def test_copy_matches_spec(path, copy):
    same(at(path), _get(copy))


def test_scene_mask_every_copy():
    # SkillAim.cs 里两个类各有一个 GroundMask
    for v in cs_defs("loader/SkillAim.cs", "GroundMask"):
        same(at("client.scene_mask"), v)


def test_ids_table_lists_every_range():
    """gfmod-workflow 的号段总表列出规格里的每个号段；号段之间（同一个技能号命名空间里的）不重叠。"""
    doc = read("skills/gfmod-workflow/reference/ids.md")
    for name, (lo, hi) in ((k, v) for k, v in SPEC["ranges"].items() if not k.startswith("_")):
        assert "%d–%d" % (lo, hi) in doc, name
    perform = ["skill", "monster_skill", "passive", "generated_passive", "triggered_skill"]     # 都是逻辑层的 perform 号
    spans = sorted((SPEC["ranges"][k][0], SPEC["ranges"][k][1], k) for k in perform)
    for (a0, a1, an), (b0, b1, bn) in zip(spans, spans[1:]):
        assert a1 < b0, "号段重叠：%s %s" % (an, bn)


def test_hero_body_roles_in_tools():
    body = [r for r in at("hero.roles") if r != "hand"]
    same(body, list(py_const("assets/gfassets/herocheck_body.py", "ROLES")))
    unity = read("unity/GFModAssets/Assets/Editor/GFModHeroBodyBuild.cs")
    m = re.search(r"foreach \(var role in new\[\] \{([^}]*)\}\)", unity)
    same(body, [json.loads(x.strip()) for x in m.group(1).split(",")])


def test_every_spec_item_has_a_copy_or_none():
    """规格里的每一项要么在 COPIES / 本文件的专门测试里核对了各处副本，要么登记为没有副本
    （只在 SDK / 运行时同一份文件里用，或加载器直接写 Spec.<节>.<名字> 使用，不另起名字）。"""
    covered = {p for p, _ in COPIES} | {"client.scene_mask", "hero.roles", "lang.codes", "lang.regional", "lang.neutral", "lang.tail", "lang.common"}
    no_copy = {"skill.default_forbid_rule", "skill.default_check_forbid", "skill.weapon_check_forbid", "skill.step_for", "skill.kind_first_node",
               "keys.fallbacks", "mode.show_events", "monster_skill.forbid_rule", "monster_skill.check_forbid", "ranges.monster_skill",
               "ranges.triggered_skill", "effects.max_levels", "effects.event_names", "hero.required_roles", "hero.dash_skill", "map.bounds_keys",
               # 怪物 model.json 的 client 与值域：加载器扫描直接用 Spec.MonsterModel.*（MonsterModelSpec.cs）
               "monster_model.client_keys", "monster_model.limits", "monster_model.die_types", "monster_model.metals", "monster_model.node_name_max",
               # 从零的怪物模型：加载器直接用 Spec.MonsterModel.*（MonsterModelSpec.Check / ScratchPath / RoleOf）；功能表 maps 里的角色名由 test_monster_model 核对
               "monster_model.scratch_root", "monster_model.roles", "monster_model.role_fields", "monster_model.scratch_required_roles",
               "monster_model.dead_die_types", "monster_model.scratch_client_required", "monster_model.scratch_client_forbidden"}
    # mod 自带的声音：SDK（skillspec / wav.py）直接用 S.SOUND_* / WAV_*，加载器直接写 Spec.Sound.*（WavDecode / SoundRoute / ModAudio），没有手抄的副本
    no_copy |= {"sound." + k for k in SPEC["sound"] if not k.startswith("_")}
    # 怪物的档位与破绽：SDK / 运行时是同一份 monsterkind（逐字相同，test_monster_kind 核对），加载器直接写 Spec.MonsterKind.*（MonsterKind.cs）
    no_copy |= {"monster_kind.tiers", "monster_kind.ratio_max"}
    missing = []
    for sec, body in SPEC.items():
        if not isinstance(body, dict):
            continue
        for k in body:
            if k.startswith("_"):
                continue
            p = "%s.%s" % (sec, k)
            if p not in covered and p not in no_copy:
                missing.append(p)
    assert missing == []


# ---- 语言回退：SDK / 运行时（skillspec 同一份）、离线预览、加载器（loader.tests/LangTests.cs）同一组期望 ----
LANG_CASES = [
    ("TraditionCN", None, ["TraditionCN", "SimpleCN", "default", "", "English"]),
    ("Japanese", None, ["Japanese", "default", "", "English", "SimpleCN"]),
    (None, None, ["default", "", "English", "SimpleCN"]),
    ("", None, ["default", "", "English", "SimpleCN"]),
    ("English", ["Japanese"], ["English", "default", "", "Japanese"]),
]


@pytest.mark.parametrize("lang,tail,want", LANG_CASES)
def test_lang_chain(lang, tail, want):
    assert S.lang_chain(lang, tail) == want
    assert '"%s"' % ",".join(k or "''" for k in want) in read("loader.tests/LangTests.cs")      # 加载器的测试断言同一条链


def test_lang_spec_matches_preview():
    import importlib.util
    spec = importlib.util.spec_from_file_location("preview_screen", os.path.join(MODKIT, PREVIEW))
    pv = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pv)
    same(at("lang.regional"), pv.LANG_REGIONAL)
    same(at("lang.neutral"), list(pv.LANG_NEUTRAL))
    same(at("lang.tail"), list(pv.LANG_TAIL))
    for lang, tail, want in LANG_CASES:
        if tail is None:
            assert pv.lang_chain(lang) == want
    texts = {"SimpleCN": "简", "English": "En"}
    assert pv.text_of(texts, "TraditionCN") == S.pick_text(texts, "TraditionCN") == "简"
    assert pv.text_of(texts, "German") == S.pick_text(texts, "German") == "En"
    assert pv.text_of({"English": "", "Korean": "k"}, "English") == S.pick_text({"English": "", "Korean": "k"}, "English") == "k"


def test_language_fallback_in_mod_json(tmp_path):
    from gfmod_sdk import modmeta
    from gfmod_sdk.errors import BuildError
    modmeta.validate({"language_fallback": ["Japanese", "English"]}, str(tmp_path))
    for bad in (["Klingon"], [], "English", ["English", "English"]):
        with pytest.raises(BuildError, match="language_fallback"):
            modmeta.validate({"language_fallback": bad}, str(tmp_path))


def test_lang_notes_only_hint():
    from gfmod_sdk import modmeta
    client = {"skills": [{"name": {"SimpleCN": "崩拳"}}, {"name": {"SimpleCN": "a", "English": "b"}}, {"name": {"default": "plain"}}],
              "states": [{"desc": {"English": "x"}}]}
    notes = modmeta.lang_notes({"name": {"SimpleCN": "名"}}, client)
    assert len(notes) == 2
    assert notes[0].startswith("1 条文本没有 SimpleCN") and "states[0].desc" in notes[0]
    assert notes[1].startswith("2 条文本没有 English") and "mod.json.name" in notes[1] and "skills[0].name" in notes[1]
    assert modmeta.lang_notes({}, {"skills": [{"name": {"default": "x"}}]}) == []
