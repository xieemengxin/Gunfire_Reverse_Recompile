#!/usr/bin/env python3
"""生成 Unity 工程里用的"脚本桩"：与游戏同名同命名空间、同序列化字段（顺序/名字/类型）的空壳类。

输入：typedump 导出的 types_all.json + Il2CppDumper 的 dump.cs（见 build_dummy.sh）
输出：每个顶层类型一个 .cs，放进 Unity 2018.4 工程 Assets/ 即可编译。

用法：
  python3 gen_stubs.py [--types types_all.json] [--dump dump.cs] [-o 输出目录]
                       [--roots A,B,...] [--expand-refs]
默认路径取 modkit/dev/build/stubs/work/ 下 build_dummy.sh 的产物；默认输出 modkit/dev/build/stubs/out/。
--roots 默认是武器预制体上常见的脚本（见 DEFAULT_ROOTS）。
--expand-refs：被字段引用到、但不是 root 的游戏组件类，默认只生成"空壳"（保持基类链，不含字段），
               加此开关则展开它们的序列化字段并继续追下去（闭包会明显变大）。
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from typing import Dict, List, Set

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from stubmodel import CS_KEYWORD, ENGINE_BASES, Kind, TypeDB, is_engine_asm  # noqa: E402

MODKIT = os.path.dirname(os.path.dirname(HERE))
WORK = os.path.join(MODKIT, "dev", "build", "stubs", "work")
OUT = os.path.join(MODKIT, "dev", "build", "stubs", "out")

DEFAULT_ROOTS = [
    "WeaponNormalCtrl", "WeaponMotionCtrl", "AnimCtrl", "MaterialCtrl", "CameraSettingByGun",
    "M1WeaponAnimations", "MagicBullet", "LightCtrl", "KeepRotationCtrl",
    "WeaponAnimatorController", "DynamicBone",
    # 12 把武器（1001..1412）的预制体上还出现过的脚本，均已用真实数据验证
    "AnimationMaterialCtrl", "ParticleCtrl", "TrailRendererCtrl", "MaterialList", "WeaponAmmoAnimCtrl",
    "WeaponBulClolorCtrl", "WeaponBulRatioCtr", "WeaponDissolveCtrl", "WeaponEffectCtrl", "WeaponPartRotation",
    "Weapon1315_View", "AkEvent", "AkGameObj",
    # 英雄预制体：技能手（SkillHandController）、大厅 / 赛季页的身体（AniHeroRandomStateCtrl），见 docs/hero_from_scratch.md
    "SkillHandController", "AniHeroRandomStateCtrl",
    # 地图场景的预制体引用（docs/map_format.md）；以前单独用 --roots 生成，放进缺省清单免得 sync_stubs.sh 把它当多余的删掉
    "ScenePrefabComponent",
    # 怪物预制体（docs/monster_modeling.md）：受击晃动（缺了会空引用）、破绽、动作音效、约束、布娃娃；都用原版 2101 的实例核对过
    # （verify_layout.py --weapons "" --dirs res/characters/monsters/common/2101）
    "HitedShakeCtrl", "HeadShakeCtrl", "FlawInfo", "TransformAnimationMusicCtrl", "M1PositionConstraint", "M1RotationConstraint",
    "RandomPoint", "RagdollCtrl",
]

CS_KEYWORDS = set("""abstract as base bool break byte case catch char checked class const continue decimal default delegate do
double else enum event explicit extern false finally fixed float for foreach goto if implicit in int interface internal is lock
long namespace new null object operator out override params private protected public readonly ref return sbyte sealed short
sizeof stackalloc static string struct switch this throw true try typeof uint ulong unchecked unsafe ushort using virtual void
volatile while""".split())


def ident(n: str) -> str:
    return "@" + n if n in CS_KEYWORDS else n


class Gen:
    def __init__(self, db: TypeDB, expand_refs: bool):
        self.db = db
        self.expand_refs = expand_refs
        self.needed: Dict[str, dict] = {}      # 全名 -> typedef（需要生成的游戏类型）
        self.full_fields: Set[str] = set()     # 需要展开字段的类型
        self.engine_asms: Dict[str, Set[str]] = {}
        self.queue: List[str] = []

    # ------------------------------------------------------------ 收集
    def need(self, td: dict, expand: bool):
        full = td["full"]
        if td["decl"]:  # 嵌套类型：外层类型一并需要（作为壳）
            outer = self.db.by_full.get(td["decl"])
            if outer is not None:
                self.need(outer, False)
        new = full not in self.needed
        self.needed[full] = td
        if expand and full not in self.full_fields:
            self.full_fields.add(full)
            new = True
        if new:
            self.queue.append(full)

    def note_engine(self, td: dict):
        self.engine_asms.setdefault(td["asm"], set()).add(td["full"])

    def collect_kind(self, k: Kind):
        if k.tag == "array":
            self.collect_kind(k.elem)
        elif k.tag == "enum" and self.db.is_game(k.td):
            self.need(k.td, True)
        elif k.tag == "enum":
            self.note_engine(k.td)
        elif k.tag == "inline":
            if self.db.is_game(k.td):
                self.need(k.td, True)
            else:
                self.note_engine(k.td)
        elif k.tag == "obj":
            if self.db.is_game(k.td):
                self.need(k.td, self.expand_refs)
            else:
                self.note_engine(k.td)
        elif k.tag == "special":
            pass

    def run(self, roots: List[str]):
        for r in roots:
            td = self.db.find_class(r)
            if td is None:
                raise SystemExit("找不到类型 %s" % r)
            self.need(td, True)
        while self.queue:
            full = self.queue.pop()
            td = self.needed[full]
            # 基类链（游戏自有的基类全部生成并展开字段：基类字段在前，布局依赖它）
            base = self.db.base_of(td)
            if base is not None and base["full"] not in ENGINE_BASES:
                if self.db.is_game(base):
                    self.need(base, full in self.full_fields)
                else:
                    self.note_engine(base)
            if full in self.full_fields and not td["enum"]:
                for _, k, _f in self.db.serialized_fields(td):
                    self.collect_kind(k)

    # ------------------------------------------------------------ C# 输出
    def cs_name(self, td: dict) -> str:
        n = td["full"].replace("/", ".")
        return re.sub(r"`\d+", "", n)

    def cs_type(self, spec: dict) -> str:
        if "arr" in spec:
            return self.cs_type(spec["e"]) + "[]"
        n = spec["n"]
        if n in CS_KEYWORD:
            return CS_KEYWORD[n]
        if n == "System.Collections.Generic.List`1":
            return "System.Collections.Generic.List<%s>" % self.cs_type(spec["g"][0])
        td = self.db.resolve(spec)
        if td is None:
            raise SystemExit("无法解析类型 " + n)
        return self.cs_name(td)

    def render_type(self, td: dict, indent: str) -> List[str]:
        full = td["full"]
        L: List[str] = []
        name = td["name"]
        if td["enum"]:
            under = "int"
            for f in td["fields"]:
                if f["name"] == "value__":
                    under = CS_KEYWORD[f["type"]["n"]]
            L.append("%spublic enum %s%s" % (indent, ident(name), "" if under == "int" else " : " + under))
            L.append(indent + "{")
            for f in td["fields"]:
                if f["literal"]:
                    L.append("%s    %s = %s," % (indent, ident(f["name"]), f["const"]))
            L.append(indent + "}")
            return L
        expanded = full in self.full_fields
        if td["valuetype"]:
            L.append(indent + "[System.Serializable]")
            L.append("%spublic struct %s" % (indent, ident(name)))
        else:
            kind = "class"
            mods = "public "
            if td["abstract"] and td["sealed"]:
                mods += "static "
            elif td["abstract"]:
                mods += "abstract "
            if not self.db.is_unity_object(td):
                L.append(indent + "[System.Serializable]")
            base = self.db.base_of(td)
            bs = ""
            if base is not None and base["full"] not in ("System.Object",):
                bs = " : " + self.cs_name(base)
            L.append("%s%s%s %s%s" % (indent, mods, kind, ident(name), bs))
        L.append(indent + "{")
        if not expanded:
            L.append("%s    // GFStub：仅作为引用目标生成，未展开序列化字段（用 --expand-refs 或把它加入 --roots）" % indent)
        else:
            for fname, k, f in self.db.serialized_fields_own(td, (td["full"],)):
                t = self.cs_type(f["type"])
                if f["public"]:
                    L.append("%s    public %s %s;" % (indent, t, ident(fname)))
                else:
                    L.append("%s    [UnityEngine.SerializeField] private %s %s;" % (indent, t, ident(fname)))
        for nested in self.nested_of(full):
            L.append("")
            L.extend(self.render_type(nested, indent + "    "))
        L.append(indent + "}")
        return L

    def nested_of(self, full: str) -> List[dict]:
        return sorted((t for f, t in self.needed.items() if t["decl"] == full), key=lambda t: t["name"])

    def emit(self, out: str) -> List[str]:
        os.makedirs(out, exist_ok=True)
        for dp, _, fs in os.walk(out):
            for f in fs:
                if f.endswith(".cs"):
                    os.remove(os.path.join(dp, f))
        written = []
        for full, td in sorted(self.needed.items()):
            if td["decl"]:
                continue
            ns = td["ns"]
            L = ["// <auto-generated> gen_stubs.py：游戏《枪火重生》脚本桩，只含 Unity 序列化字段（顺序/名字/类型与游戏一致）。",
                 "// 不要手工改字段；类名、命名空间、字段顺序都是序列化契约。", "#pragma warning disable 0649, 0169, 0414, 0108"]
            ind = ""
            if ns:
                L.append("namespace %s" % ns)
                L.append("{")
                ind = "    "
            L.extend(self.render_type(td, ind))
            if ns:
                L.append("}")
            d = os.path.join(out, *ns.split(".")) if ns else out
            os.makedirs(d, exist_ok=True)
            p = os.path.join(d, re.sub(r"`\d+", "", td["name"]) + ".cs")
            with open(p, "w", encoding="utf8", newline="\n") as f:
                f.write("\n".join(L) + "\n")
            written.append(p)
        return written


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--types", default=os.path.join(WORK, "types_all.json"))
    ap.add_argument("--dump", default=os.path.join(WORK, "dump", "dump.cs"))
    ap.add_argument("-o", "--out", default=OUT)
    ap.add_argument("--roots", default=",".join(DEFAULT_ROOTS))
    ap.add_argument("--expand-refs", action="store_true")
    a = ap.parse_args()
    db = TypeDB(a.types, a.dump)
    g = Gen(db, a.expand_refs)
    g.run([r for r in a.roots.split(",") if r])
    files = g.emit(a.out)
    print("生成 %d 个文件（%d 个类型）-> %s" % (len(files), len(g.needed), a.out))
    for asm, names in sorted(g.engine_asms.items()):
        print("  引擎类型 %s: %s" % (asm, ", ".join(sorted(n.split(".")[-1] for n in names))[:200]))
    for w in sorted(set(db.warnings)):
        print("  ! " + w)


if __name__ == "__main__":
    main()
