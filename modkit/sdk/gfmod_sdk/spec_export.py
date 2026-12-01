"""平台规格的单一数据源：从 Python 侧的权威定义导出 platform_spec.json，再由它生成加载器的 Spec.g.cs。

    python3 -m gfmod_sdk.spec_export            # 重新生成 data/platform_spec.json 与 modkit/loader/Spec.g.cs（加载器 build.sh 每次构建先跑）
    python3 -m gfmod_sdk.spec_export --check    # 只核对两份生成物是否落后于权威定义（落后时退出码 1）

规则（modkit/skills/gfmod-platform-dev/SKILL.md「单一数据源」）：
  * 新增 / 修改规格只改权威来源（下面每一节的 _source），再跑生成；生成物入库，sdk/tests/test_platform_spec.py 核对新鲜度并逐项比对各处副本；
  * 只在 C# 里用、Python 侧没有定义的常量（层掩码等）登记在本文件的 CLIENT_AUTHORITY 里，它就是权威值；
  * 加载器原来手抄的集合改为引用 Spec.g.cs（Spec.<节>.<名字>），不再另抄一份。
"""
import json
import os
import sys
from collections import OrderedDict

from . import build as B
from . import effects as E
from . import extract as X
from . import monsterkind as MK
from . import monstermodel as MM
from . import skillspec as S
from . import uispec as U

FORMAT = 1
SDK_DIR = os.path.dirname(os.path.abspath(__file__))
MODKIT = os.path.normpath(os.path.join(SDK_DIR, "..", ".."))
JSON_PATH = os.path.join(SDK_DIR, "data", "platform_spec.json")
CS_PATH = os.path.join(MODKIT, "loader", "Spec.g.cs")

# 只在客户端（C#）用到的常量：Python 侧没有定义，这里就是权威值（依据写在旁边）
CLIENT_AUTHORITY = OrderedDict([
    ("_source", "spec_export.CLIENT_AUTHORITY（只在客户端用的常量，这里是权威值）"),
    # 游戏的落地 / 场景掩码：层 0 / 24 / 30 / 31（客户端 SkillBolt.CArgBase.GetGroundPos 0x181318de0 同一个掩码）；落点指示器、离地高度、怪物技能贴地、路径安全共用
    ("scene_mask", 0xC1000001),
    # 原版右键是开镜的技能号：HeroAttackCtrl.SightSkillSID = 9999、IronSightSkillSID = 9997（HeroAttackCtrl..cctor 0x1811d6ec0）；
    # WeaponShotBaseLogic.OnSecondarySkillDown 0x18140a3a0 按当前武器 ItemSkillInfo[0].SecondaryHitSkill 是不是它们决定开镜还是放武器技能
    ("sight_skills", [9999, 9997]),
    # RayCast 节点的命中掩码：游戏 RayCastCartoon.UpdateCheckRay 在半径为 0 时用的（层 0/4/11/12/16/20/30/31：场景、怪物）
    ("ray_mask", 0xC0111811),
])


def _range(r):
    lo, hi = r
    return [int(lo), int(hi)]


def _skill():
    return OrderedDict([
        ("_source", "gfmod_sdk/skillspec.py = runtime/gfmod/_skillspec.py（两份逐字相同）"),
        ("max_nodes", S.MAX_NODES),
        ("charge_key", S.CHARGE_KEY),
        ("air_key", S.AIR_KEY),
        ("charge_scale", S.CHARGE_SCALE),
        ("default_forbid_rule", S.DEFAULT_FORBID_RULE),
        ("default_check_forbid", S.DEFAULT_CHECK_FORBID),
        ("weapon_check_forbid", S.WEAPON_CHECK_FORBID),
        ("node_kinds", list(S.PRIMITIVES)),
        ("displacement_kinds", list(S.DISPLACEMENT_KINDS)),
        ("steps", list(S.STEPS) + [s for s in S.MONSTER_ONLY_STEPS if s not in S.STEPS]),   # 加载器认得的全部表现步骤（含怪物技能专用的）
        ("hold_steps", list(S.HOLD_STEPS)),
        ("close_events", list(S.CLOSE_EVENTS)),
        ("fov_until", list(S.FOV_UNTIL)),
        ("hold_exclusive", list(S.HOLD_EXCLUSIVE)),
        ("timeout_floor", float(S.SKILL_TIMEOUT_FLOOR)),
        ("timeout_slack", float(S.SKILL_TIMEOUT_SLACK)),
        ("max_seconds", float(S.SKILL_MAX_SECONDS)),
        ("step_for", list(S.STEP_FOR)),
        ("fx_aliases", OrderedDict(sorted(S.FX_ALIASES.items()))),
        ("aim_shapes", list(S.AIM["shape"][2])),
        ("skill_kinds", list(S.SKILL_KINDS)),
        ("triggers", list(S.TRIGGERS)),
        ("kind_triggers", OrderedDict((k, list(v)) for k, v in S.KIND_TRIGGERS.items())),
        ("kind_first_node", OrderedDict(sorted(S.KIND_FIRST_NODE.items()))),
        ("w_attrs", OrderedDict(S.W_ATTRS.items())),
        ("max_trajectory", S.MAX_TRAJECTORY),
        ("ray_hitscan", float(S.RAY_HITSCAN)),
        ("jump_attack_final", float(S.JUMPATTACK_FINAL)),
        ("hosts", list(S.SKILL_HOSTS)),
    ])


def _gauge():
    return OrderedDict([
        ("_source", "skillspec.GAUGE_*、GROUND_PROBE_*"),
        ("inputs", list(S.GAUGE_INPUTS)),
        ("max_gauges", S.GAUGE_MAX),
        ("max_points", S.GAUGE_MAX_POINTS),
        ("probe_up", float(S.GROUND_PROBE_UP)),
        ("probe_max", float(S.GROUND_PROBE_MAX)),
    ])


def _keys():
    return OrderedDict([
        ("_source", "skillspec.KEY_RESERVED / KEY_RE / OVERRIDE_KEYS / FALLBACKS"),
        ("reserved", list(S.KEY_RESERVED)),
        ("key_re", S.KEY_RE),
        ("override_keys", list(S.OVERRIDE_KEYS)),
        ("fallbacks", list(S.FALLBACKS)),
    ])


def _mode():
    return OrderedDict([
        ("_source", "skillspec.MODE_FORBID / MODE_SHOW_EVENTS（两层同一张禁止表）"),
        ("forbid", OrderedDict((k, list(v)) for k, v in S.MODE_FORBID.items())),
        ("show_events", list(S.MODE_SHOW_EVENTS)),
    ])


def _crosshair():
    return OrderedDict([
        ("_source", "skillspec.CROSSHAIR_* / PIPS_*（形态准星的常驻样式、空仓反馈；pips 样式的参数表：SDK extract、运行时 _mode、加载器 CrosshairModel 同一份校验与缺省值）"),
        ("styles", list(S.CROSSHAIR_STYLES)),
        ("empty_modes", list(S.CROSSHAIR_EMPTY)),
        ("pips_max_segments", S.PIPS_MAX_SEGMENTS),
        ("pips_shapes", list(S.PIPS_SHAPES)),
        ("pips_groups", list(S.PIPS_GROUPS)),
        ("pips_params", OrderedDict((k, [float(x) for x in v]) for k, v in S.PIPS_PARAMS.items())),     # '组.参数' -> [下限, 上限, 缺省]
        ("pips_colors", OrderedDict(S.PIPS_COLORS.items())),
        ("pips_auto_colors", list(S.PIPS_AUTO_COLORS)),
        ("pips_empty", S.PIPS_EMPTY),
        ("pips_hit", S.PIPS_HIT),
    ])


def _monster_skill():
    shake = S.MONSTER_STEPS["camera_shake"]["range"][1]
    return OrderedDict([
        ("_source", "skillspec.MONSTER_*、TELEGRAPH_*、MAX_RANGE / MAX_BACKSWING"),
        ("node_kinds", list(S.MONSTER_PRIMITIVES)),
        ("only_node_kinds", list(S.MONSTER_ONLY_PRIMITIVES)),
        ("only_steps", list(S.MONSTER_ONLY_STEPS)),
        ("telegraph_shapes", list(S.TELEGRAPH_SHAPES)),
        ("casting", OrderedDict((k, bool(S.MONSTER_CASTING[k])) for k in S.MONSTER_PRIMITIVES)),
        ("shake_range", float(shake)),
        ("max_range", float(S.MAX_RANGE)),
        ("max_backswing", float(S.MAX_BACKSWING)),
        ("forbid_rule", S.MONSTER_FORBID_RULE),
        ("check_forbid", S.MONSTER_CHECK_FORBID),
    ])


def _sound():
    return OrderedDict([
        ("_source", "skillspec.SOUND_* / WAV_*（mod 自带的声音：混音器分组表、参数范围、WAV 的格式与上限；SDK 构建期、加载器 WavDecode / SoundRoute / ModAudio 同一份）"),
        ("mixer", S.SOUND_MIXER),
        ("buses", list(S.SOUND_BUSES)),
        ("spaces", list(S.SOUND_SPACES)),
        ("groups", OrderedDict(sorted(S.SOUND_GROUPS.items()))),
        ("param_ranges", OrderedDict((k, [float(x) for x in S.SOUND_MOD_PARAMS[k][2]]) for k in ("volume", "pitch"))),
        ("max_voices", S.SOUND_MAX_VOICES),
        ("wav_rel_re", S.WAV_REL_RE),
        ("wav_pcm_bits", list(S.WAV_PCM_BITS)),
        ("wav_float_bits", list(S.WAV_FLOAT_BITS)),
        ("wav_channels", list(S.WAV_CHANNELS)),
        ("wav_rate_min", S.WAV_RATE_MIN),
        ("wav_rate_max", S.WAV_RATE_MAX),
        ("wav_max_seconds", float(S.WAV_MAX_SECONDS)),
        ("wav_mod_max_mb", S.WAV_MOD_MAX_MB),
    ])


def _monster_model():
    return OrderedDict([
        ("_source", "gfmod_sdk/monstermodel.py（怪物 model.json 的 body / client：键、值域、死亡方式、命中材质；SDK 构建期与加载器扫描同一份）"),
        ("body_keys", list(MM.BODY_KEYS)),
        ("client_keys", list(MM.CLIENT_KEYS)),
        ("limits", OrderedDict((k, [float(lo), float(hi)]) for k, (lo, hi) in MM.LIMITS.items())),
        ("die_types", list(MM.DIE_TYPES)),
        ("metals", list(MM.MODEL_METALS)),
        ("node_name_max", MM.NODE_NAME_MAX),
        # 从零的模型（不写 motion）：角色、路径、必填与不适用的键
        ("scratch_root", MM.SCRATCH_ROOT),
        ("roles", OrderedDict(MM.ROLES.items())),
        ("role_fields", OrderedDict(MM.ROLE_FIELDS.items())),
        ("scratch_required_roles", list(MM.SCRATCH_REQUIRED_ROLES)),
        ("dead_die_types", list(MM.DEAD_DIE_TYPES)),
        ("scratch_body_required", list(MM.SCRATCH_BODY_REQUIRED)),
        ("scratch_client_required", list(MM.SCRATCH_CLIENT_REQUIRED)),
        ("scratch_client_forbidden", list(MM.SCRATCH_CLIENT_FORBIDDEN)),
    ])


def _monster_kind():
    return OrderedDict([
        ("_source", "gfmod_sdk/monsterkind.py = runtime/gfmod/_monsterkind.py（两份逐字相同）：怪物的档位名、破绽万分比的上限（加载器扫描 client.json 的 tier / flaw 按它核对）"),
        ("tiers", list(MK.TIERS)),
        ("ratio_max", MK.RATIO_MAX),
    ])


def _ranges():
    return OrderedDict([
        ("_source", "号段：build.*_RANGE、effects.*_RANGE、skillspec.*_SID_MIN / MAX（gfmod-workflow 的号段表由测试核对）"),
        ("weapon", _range(B.WEAPON_SID_RANGE)),
        ("skill", _range(B.SKILL_SID_RANGE)),
        ("monster_skill", _range(B.MONSTER_SKILL_SID_RANGE)),
        ("passive", _range(E.PASSIVE_SID_RANGE)),               # @passive / @awaken / @grade 共用
        ("generated_passive", _range(E.GENERATED_PASSIVE_SID_RANGE)),   # 平台给 skeleton 怪物生成的阶段 / 体型被动（运行时 _ai），不能声明
        ("triggered_skill", _range((S.TRIGGERED_SKILL_SID_MIN, S.TRIGGERED_SKILL_SID_MAX))),   # 规划中的 @skill(host="triggered")（未实现，先占住）
        ("state", _range(E.STATE_SID_RANGE)),
        ("hero", _range(B.HERO_SID_RANGE)),
        ("hero_career", _range(B.HERO_CAREER_RANGE)),
        ("hero_shape", _range(B.HERO_SHAPE_RANGE)),
        ("monster", _range(B.MONSTER_SID_RANGE)),
        ("level", _range(B.LEVEL_ID_RANGE)),
        ("map", _range(B.MAP_ID_RANGE)),
    ])


def _offsets():
    return OrderedDict([
        ("_source", "build.HERO_SHAPE_OFFSET / MONSTER_MODEL_OFFSET"),
        ("hero_shape", B.HERO_SHAPE_OFFSET),          # 英雄模型号缺省 = SID + 它
        ("monster_model", B.MONSTER_MODEL_OFFSET),    # 自带模型的怪物：模型号 = SID + 它
    ])


def _effects():
    return OrderedDict([
        ("_source", "gfmod_sdk/effects.py"),
        ("state_kinds", list(E.KINDS)),
        ("state_stacks", list(E.STACKS)),
        ("max_levels", E.MAX_LEVELS),
        ("max_stacks", E.MAX_STACKS),
        ("event_names", list(E.EVENT_NAMES)),
    ])


def _hero():
    return OrderedDict([
        ("_source", "build.HERO_ROLES / HERO_REQUIRED_ROLES / HERO_DASH_SKILL、shaders.DEFAULT_SHADER、extract.SCRATCH_SLOTS（描边等材质缺省在 data/material_rules.json，加载器编进 dll，不在这里）"),
        ("roles", list(B.HERO_ROLES)),
        ("required_roles", list(B.HERO_REQUIRED_ROLES)),
        ("default_shader", B.HERO_DEFAULT_SHADER),
        ("dash_skill", B.HERO_DASH_SKILL),
        ("slots", list(X.SCRATCH_SLOTS) + [""]),       # 客户端 herodata.Skill 的键：两个必填展示位 + ""（全体英雄共用的冲刺 dash_skill）
    ])


def _map():
    from .mapbuild import _gfmaps
    build_map, _ = _gfmaps()
    return OrderedDict([
        ("_source", "maps/gfmaps/build_map.py MAP_KEYS / BOUNDS_KEYS"),
        ("keys", list(build_map.MAP_KEYS)),
        ("bounds_keys", list(build_map.BOUNDS_KEYS)),
    ])


def _ui():
    return OrderedDict([
        ("_source", "gfmod_sdk/uispec.py = runtime/gfmod/_uispec.py（两份逐字相同）"),
        ("prefix", U.UI_PREFIX),
        ("event_magic", U.EVENT_MAGIC),
        ("event_bits", U.EVENT_BITS),
        ("max_event_words", U.MAX_EVENT_WORDS),
        ("ref_w", float(U.REF_W)),
        ("ref_h", float(U.REF_H)),
        ("window_padding", float(U.WINDOW_PADDING)),
        ("window_title", float(U.WINDOW_TITLE)),
        ("tab_header", float(U.TAB_HEADER)),
        ("default_size", OrderedDict((k, [float(v[0]), float(v[1])]) for k, v in U.DEFAULT_SIZE.items())),
        ("anchors", OrderedDict((k, [float(v[0]), float(v[1])]) for k, v in U.ANCHORS.items())),
        ("colors", OrderedDict(U.COLORS.items())),
    ])


def _channels():
    return OrderedDict([
        ("_source", "C2GSClientEvent 的类型号：uispec.EVENT_TYPE（界面）、skillspec.CSHARP_EVENT_TYPE（C# 插件上报）；原版只用 1 / 2"),
        ("ui_event", U.EVENT_TYPE),
        ("csharp_event", S.CSHARP_EVENT_TYPE),
    ])


def _lang():
    return OrderedDict([
        ("_source", "skillspec.LANG_*（游戏文本表的语言代号：客户端 TableData.normaltextdata_<代号>，il2cpp.h:1125937 一带）"),
        ("codes", list(S.LANG_CODES)),
        ("regional", OrderedDict(sorted(S.LANG_REGIONAL.items()))),
        ("neutral", list(S.LANG_NEUTRAL)),
        ("tail", list(S.LANG_TAIL)),
        ("common", list(S.LANG_COMMON)),
    ])


def build_spec():
    """从权威定义算出规格（OrderedDict；键序固定，产物稳定）。"""
    return OrderedDict([
        ("format", FORMAT),
        ("_comment", "由 modkit/sdk/gfmod_sdk/spec_export.py 生成，勿手改；改权威来源（各节 _source）后重新生成"),
        ("skill", _skill()),
        ("gauge", _gauge()),
        ("keys", _keys()),
        ("mode", _mode()),
        ("crosshair", _crosshair()),
        ("monster_skill", _monster_skill()),
        ("sound", _sound()),
        ("monster_model", _monster_model()),
        ("monster_kind", _monster_kind()),
        ("ranges", _ranges()),
        ("offsets", _offsets()),
        ("effects", _effects()),
        ("hero", _hero()),
        ("map", _map()),
        ("ui", _ui()),
        ("channels", _channels()),
        ("lang", _lang()),
        ("client", CLIENT_AUTHORITY),
    ])


def to_json(spec):
    return json.dumps(spec, ensure_ascii=False, indent=2) + "\n"


def load_json(path=JSON_PATH):
    with open(path, encoding="utf-8") as f:
        return json.load(f, object_pairs_hook=OrderedDict)


# ---- C# 生成 ----

def _pascal(name):
    return "".join(p[:1].upper() + p[1:] for p in name.split("_") if p)


def _cs_str(s):
    return json.dumps(s, ensure_ascii=False)       # JSON 字符串字面量在 C# 里同样合法（\" \\ \n \uXXXX）


def _cs_int(name, v):
    if name.endswith(("_mask", "_key", "_magic")) or v > 0x7FFFFFFF:
        return "unchecked((int)0x%X)" % v if v > 0x7FFFFFFF else "0x%X" % v
    return str(v)


def _cs_num(v):
    r = repr(float(v))
    return r if ("." in r or "e" in r) else r + ".0"


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _member(section, name, v):
    cs = _pascal(name)
    if section == "ranges":
        lo, hi = v
        return ["public const int %sMin = %d, %sMax = %d;" % (cs, lo, cs, hi)]
    if isinstance(v, bool):
        return ["public const bool %s = %s;" % (cs, "true" if v else "false")]
    if _is_int(v):
        return ["public const int %s = %s;" % (cs, _cs_int(name, v))]
    if isinstance(v, float):
        return ["public const double %s = %s;" % (cs, _cs_num(v))]
    if isinstance(v, str):
        return ["public const string %s = %s;" % (cs, _cs_str(v))]
    if isinstance(v, list):
        if all(isinstance(x, str) for x in v):
            return ["public static readonly string[] %s = { %s };" % (cs, ", ".join(_cs_str(x) for x in v))]
        if all(_is_int(x) for x in v):
            return ["public static readonly int[] %s = { %s };" % (cs, ", ".join(str(x) for x in v))]
        raise ValueError("%s.%s：不支持的列表 %r" % (section, name, v))
    if isinstance(v, dict):
        vals = list(v.values())
        if all(isinstance(x, str) for x in vals):
            typ, fmt = "string", _cs_str
        elif all(isinstance(x, bool) for x in vals):
            typ, fmt = "bool", (lambda x: "true" if x else "false")
        elif all(_is_int(x) for x in vals):
            typ, fmt = "int", str
        elif all(isinstance(x, list) and all(_is_int(i) for i in x) for x in vals):
            typ, fmt = "int[]", (lambda x: "new[] { %s }" % ", ".join(str(i) for i in x))
        elif all(isinstance(x, list) and all(isinstance(i, str) for i in x) for x in vals):
            typ, fmt = "string[]", (lambda x: "new[] { %s }" % ", ".join(_cs_str(i) for i in x))
        elif all(isinstance(x, list) and len(x) == 2 and all(isinstance(i, float) for i in x) for x in vals):
            typ, fmt = "(double X, double Y)", (lambda x: "(%s, %s)" % (_cs_num(x[0]), _cs_num(x[1])))
        elif all(isinstance(x, list) and len(x) == 3 and all(isinstance(i, float) for i in x) for x in vals):
            # 参数表：[下限, 上限, 缺省]
            typ, fmt = "(double Lo, double Hi, double Default)", (lambda x: "(%s, %s, %s)" % (_cs_num(x[0]), _cs_num(x[1]), _cs_num(x[2])))
        else:
            raise ValueError("%s.%s：不支持的字典 %r" % (section, name, v))
        out = ["public static readonly Dictionary<string, %s> %s = new(StringComparer.Ordinal)" % (typ, cs), "{"]
        out += ["    [%s] = %s," % (_cs_str(k), fmt(x)) for k, x in v.items()]
        out.append("};")
        return out
    raise ValueError("%s.%s：不支持的值 %r" % (section, name, v))


def to_csharp(spec):
    lines = [
        "// <auto-generated>",
        "// 由 modkit/sdk/gfmod_sdk/spec_export.py 从 sdk/gfmod_sdk/data/platform_spec.json 生成，勿手改。",
        "// 改规格：改权威来源（json 各节的 _source），再跑 python3 -m gfmod_sdk.spec_export（加载器 build.sh 每次构建先跑）。",
        "// </auto-generated>",
        "using System;",
        "using System.Collections.Generic;",
        "",
        "namespace GFMod.Loader;",
        "",
        "public static class Spec",
        "{",
        "    public const int Format = %d;" % spec["format"],
    ]
    for section, body in spec.items():
        if not isinstance(body, dict):
            continue
        lines.append("")
        if "_source" in body:
            lines.append("    /// <summary>%s</summary>" % body["_source"].replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
        lines.append("    public static class %s" % _pascal(section))
        lines.append("    {")
        for name, v in body.items():
            if name.startswith("_"):
                continue
            lines += ["        " + l for l in _member(section, name, v)]
        lines.append("    }")
    lines.append("}")
    return "\n".join(lines) + "\n"


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return None


def outputs():
    """(json 文本, C# 文本)：都从权威定义现算。"""
    spec = build_spec()
    text = to_json(spec)
    return text, to_csharp(json.loads(text, object_pairs_hook=OrderedDict))


def stale():
    """落后于权威定义的生成物路径列表（空 = 都是新的）。"""
    js, cs = outputs()
    return [p for p, want in ((JSON_PATH, js), (CS_PATH, cs)) if _read(p) != want]


def write():
    js, cs = outputs()
    changed = []
    for path, text in ((JSON_PATH, js), (CS_PATH, cs)):
        if _read(path) != text:
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            changed.append(path)
    return changed


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "--check":
        bad = stale()
        for p in bad:
            print("规格生成物落后于权威定义: %s（运行 python3 -m gfmod_sdk.spec_export 重新生成）" % os.path.relpath(p, MODKIT))
        return 1 if bad else 0
    for p in write():
        print("已更新 %s" % os.path.relpath(p, MODKIT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
